import hashlib
import json
from uuid import UUID

import bcrypt
import pyseto
from pyseto import Key

from ip_hub.domain.enums import UserRole
from ip_hub.domain.errors import AuthError


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def _key(secret: str) -> Key:
    return Key.new(version=4, purpose="local", key=hashlib.sha256(secret.encode()).digest())


def issue_token(secret: str, user_id: UUID, org_id: UUID, role: UserRole, ttl_seconds: int) -> str:
    payload = {"sub": str(user_id), "org": str(org_id), "role": role.value}
    return pyseto.encode(_key(secret), payload, serializer=json, exp=ttl_seconds).decode()


def read_token(secret: str, token: str) -> dict[str, str]:
    try:
        decoded = pyseto.decode(_key(secret), token, deserializer=json)
    except (pyseto.PysetoError, ValueError, KeyError) as exc:
        raise AuthError("Недействительный или просроченный токен") from exc
    payload = decoded.payload
    if not isinstance(payload, dict) or not {"sub", "org", "role"} <= payload.keys():
        raise AuthError("Недействительный токен")
    return payload
