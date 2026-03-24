import jwt
import bcrypt
from datetime import datetime, timedelta
from django.conf import settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def generate_token(email: str, name: str, role: str) -> str:
    payload = {
        "email": email,
        "name":  name,
        "role":  role,
        "exp":   datetime.utcnow() + timedelta(hours=settings.JWT_EXPIRY_HOURS),
        "iat":   datetime.utcnow(),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


def get_user_from_request(request):
    """Returns decoded JWT payload dict or None."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Bearer "):
        return None
    try:
        return jwt.decode(header.split(" ", 1)[1], settings.JWT_SECRET, algorithms=["HS256"])
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None
