import json
from datetime import datetime

from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from PIL import Image

from .mongo_client import diseases_col, users_col, history_col
from .auth_utils import hash_password, verify_password, generate_token, get_user_from_request
from .model_loader import predict_disease
from .gradcam import generate_gradcam


# ─────────────────────────────────────────────────────────────────────────────
# HELPER
# ─────────────────────────────────────────────────────────────────────────────

def _parse_body(request):
    try:
        return json.loads(request.body), None
    except json.JSONDecodeError:
        return None, JsonResponse({"message": "Invalid JSON"}, status=400)


# ─────────────────────────────────────────────────────────────────────────────
# AUTH
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def register(request):
    if request.method != "POST":
        return JsonResponse({"message": "Method not allowed"}, status=405)
    data, err = _parse_body(request)
    if err:
        return err

    name     = data.get("name", "").strip()
    email    = data.get("email", "").strip().lower()
    phone    = data.get("phone", "").strip()
    password = data.get("password", "")

    if not all([name, email, phone, password]):
        return JsonResponse({"message": "All fields are required"}, status=400)
    if users_col.find_one({"email": email}):
        return JsonResponse({"message": "Email already registered"}, status=409)

    users_col.insert_one({
        "name": name, "email": email, "phone": phone,
        "password": hash_password(password),
        "role": "user", "is_active": True,
        "created_at": datetime.utcnow(),
    })
    return JsonResponse({"success": True, "message": "Account created successfully"}, status=201)


@csrf_exempt
def login(request):
    if request.method != "POST":
        return JsonResponse({"message": "Method not allowed"}, status=405)
    data, err = _parse_body(request)
    if err:
        return err

    email    = data.get("email", "").strip().lower()
    password = data.get("password", "")

    if not email or not password:
        return JsonResponse({"message": "Email and password required"}, status=400)

    user = users_col.find_one({"email": email})
    if not user or not verify_password(password, user["password"]):
        return JsonResponse({"message": "Invalid email or password"}, status=401)
    if not user.get("is_active", True):
        return JsonResponse({"message": "Account deactivated"}, status=403)

    token = generate_token(user["email"], user["name"], user.get("role", "user"))
    return JsonResponse({
        "token": token,
        "name":  user["name"],
        "email": user["email"],
        "role":  user.get("role", "user"),
    })


@csrf_exempt
def forgot_password(request):
    if request.method != "POST":
        return JsonResponse({"message": "Method not allowed"}, status=405)
    data, err = _parse_body(request)
    if err:
        return err

    email    = data.get("email", "").strip().lower()
    new_pass = data.get("newPassword", "")
    if not email or not new_pass:
        return JsonResponse({"message": "Email and newPassword required"}, status=400)

    result = users_col.update_one({"email": email}, {"$set": {"password": hash_password(new_pass)}})
    if result.matched_count == 0:
        return JsonResponse({"message": "No account found"}, status=404)
    return JsonResponse({"success": True, "message": "Password updated"})


@csrf_exempt
def get_profile(request):
    user_data = get_user_from_request(request)
    if not user_data:
        return JsonResponse({"message": "Unauthorized"}, status=401)
    user = users_col.find_one({"email": user_data["email"]}, {"_id": 0, "password": 0})
    if not user:
        return JsonResponse({"message": "User not found"}, status=404)
    return JsonResponse(user)


# ─────────────────────────────────────────────────────────────────────────────
# DISEASE DETECTION  ← main endpoint
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def detect_disease(request):
    if request.method != "POST":
        return JsonResponse({"error": "Method not allowed"}, status=405)
    if not request.FILES.get("image"):
        return JsonResponse({"error": "No image uploaded. POST with field 'image'."}, status=400)

    try:
        pil_img = Image.open(request.FILES["image"])
    except Exception as e:
        return JsonResponse({"error": f"Invalid image: {e}"}, status=400)

    # Keep a copy before any resize for Grad-CAM
    img_for_gradcam = pil_img.copy()

    # Run model
    disease_name, confidence, class_index, keras_model = predict_disease(pil_img)
    confidence_percent = round(confidence * 100, 2)

    # LOW CONFIDENCE FILTER (FIX NON-LEAF ISSUE)
    if confidence < 0.60:
        return JsonResponse({
            "error": "low_confidence",
            "confidence": confidence_percent,
            "message": "This image does not appear to be a valid plant leaf. Try a clearer leaf image."
        }, status=200)
    # Look up rich disease data from MongoDB
    disease = diseases_col.find_one({"name": disease_name}, {"_id": 0})
    if not disease:
        return JsonResponse({"error": f"'{disease_name}' not in database."}, status=404)

    # Generate Grad-CAM heatmap (green box around disease region)
    gradcam_b64 = generate_gradcam(img_for_gradcam, keras_model, class_index)
    if not gradcam_b64:
        print("[WARNING] Grad-CAM not generated")
    # Save to detection history if user is logged in
    user_data = get_user_from_request(request)
    if user_data:
        history_col.insert_one({
            "user_email":   user_data["email"],
            "disease_name": disease_name,
            "plant_name":   disease.get("plant_name", ""),
            "confidence":   confidence_percent,
            "detected_at":  datetime.utcnow(),
        })

    return JsonResponse({
        # ── Core result ──────────────────────────────────────────────────────
        "name":         disease.get("name"),
        "plant_name":   disease.get("plant_name"),
        "description":  disease.get("description"),
        "severity":     disease.get("severity"),
        "symptoms":     disease.get("symptoms"),
        "treatment":    disease.get("treatment"),
        "prevention":   disease.get("prevention"),
        "confidence":   confidence_percent,
        # ── Grad-CAM image (base64 JPEG, shows disease bounding box) ─────────
        "gradcam_image": gradcam_b64,
    })


# ─────────────────────────────────────────────────────────────────────────────
# DASHBOARDS
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def user_dashboard(request):
    user_data = get_user_from_request(request)
    if not user_data:
        return JsonResponse({"message": "Unauthorized"}, status=401)

    history = list(
        history_col.find({"user_email": user_data["email"]}, {"_id": 0})
        .sort("detected_at", -1).limit(10)
    )
    for h in history:
        if isinstance(h.get("detected_at"), datetime):
            h["detected_at"] = h["detected_at"].strftime("%Y-%m-%d %H:%M")

    return JsonResponse({
        "name":           user_data["name"],
        "total_scans":    history_col.count_documents({"user_email": user_data["email"]}),
        "recent_history": history,
    })


@csrf_exempt
def admin_dashboard(request):
    user_data = get_user_from_request(request)
    if not user_data:
        return JsonResponse({"message": "Unauthorized"}, status=401)
    if user_data.get("role") != "admin":
        return JsonResponse({"message": "Admin access required"}, status=403)

    recent = list(
        history_col.find({}, {"_id": 0}).sort("detected_at", -1).limit(20)
    )
    for r in recent:
        if isinstance(r.get("detected_at"), datetime):
            r["detected_at"] = r["detected_at"].strftime("%Y-%m-%d %H:%M")

    return JsonResponse({
        "total_users":    users_col.count_documents({"role": "user"}),
        "total_scans":    history_col.count_documents({}),
        "total_diseases": diseases_col.count_documents({}),
        "recent_scans":   recent,
    })


# ─────────────────────────────────────────────────────────────────────────────
# ENCYCLOPEDIA
# ─────────────────────────────────────────────────────────────────────────────

@csrf_exempt
def get_diseases(request):
    diseases = list(diseases_col.find({}, {"_id": 0}).sort("plant_name", 1))
    return JsonResponse({"diseases": diseases})


@csrf_exempt
def get_disease_detail(request, disease_name):
    disease = diseases_col.find_one({"name": disease_name}, {"_id": 0})
    if not disease:
        return JsonResponse({"error": "Not found"}, status=404)
    return JsonResponse(disease)
