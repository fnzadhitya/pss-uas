from datetime import datetime, timedelta, timezone as dt_timezone
from typing import Iterable, Optional

import jwt
from django.conf import settings
from ninja.errors import HttpError
from ninja.security import HttpBearer

from core.models import User


def create_access_token(user: User) -> str:
    now = datetime.now(dt_timezone.utc)
    expire = now + timedelta(minutes=settings.JWT_ACCESS_EXPIRE_MINUTES)
    payload = {
        "user_id": user.id,
        "username": user.username,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm="HS256")


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HttpError(401, "Token sudah kedaluwarsa.")
    except jwt.InvalidTokenError:
        raise HttpError(401, "Token tidak valid.")


class JWTAuth(HttpBearer):
    def authenticate(self, request, token: str) -> Optional[User]:
        payload = decode_access_token(token)
        user_id = payload.get("user_id")
        if not user_id:
            raise HttpError(401, "Payload token tidak valid.")

        user = User.objects.filter(id=user_id, is_active=True).first()
        if not user:
            raise HttpError(401, "Pengguna tidak ditemukan atau tidak aktif.")

        return user


class RoleJWTAuth(JWTAuth):
    def __init__(self, allowed_roles: Iterable[str]):
        super().__init__()
        self.allowed_roles = set(allowed_roles)

    def authenticate(self, request, token: str) -> Optional[User]:
        user = super().authenticate(request, token)
        if user and user.role not in self.allowed_roles:
            raise HttpError(
                403,
                "Akses ditolak. Role Anda tidak memiliki izin untuk aksi ini.",
            )
        return user


jwt_auth = JWTAuth()
staff_auth = RoleJWTAuth(allowed_roles=(User.Role.OWNER, User.Role.KASIR))
owner_only_auth = RoleJWTAuth(allowed_roles=(User.Role.OWNER,))
