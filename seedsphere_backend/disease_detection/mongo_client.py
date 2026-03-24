"""
mongo_client.py
---------------
Single pymongo connection shared across all views.
Import db collections anywhere:

    from disease_detection.mongo_client import diseases_col, users_col, history_col
"""
import pymongo
from django.conf import settings

_client = pymongo.MongoClient(
    host=settings.MONGO_HOST,
    port=settings.MONGO_PORT,
    username=settings.MONGO_USER,
    password=settings.MONGO_PASSWORD,
    authSource=settings.MONGO_AUTH_SOURCE,
)

db = _client[settings.MONGO_DB]

diseases_col = db["diseases"]
users_col    = db["users"]
history_col  = db["detection_history"]

# Create indexes once at startup
try:
    users_col.create_index("email", unique=True)
    diseases_col.create_index("name", unique=True)
    history_col.create_index("user_email")
except Exception:
    pass  # Indexes already exist — safe to ignore
