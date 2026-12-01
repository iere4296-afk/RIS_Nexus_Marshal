from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import get_db
from app.models.iam import RoleAssignment, User

PBKDF2_ITERATIONS = 240_000

bearer = HTTPBearer(auto_error=False)

ROLE_SCOPES: dict[str, set[str]] = {
    "CEO": {"dashboard", "reports", "bookings", "students", "exams", "schedule", "linguists",
            "centres", "operations", "devices", "recordings", "qa", "results", "analytics",
            "investigations", "finance", "notifications", "assistant", "admin", "audit",
            "migration", "portal"},
    "RIS_MANAGER": {"dashboard", "reports", "bookings", "students", "exams", "schedule",
                    "linguists", "centres", "operations", "devices", "recordings", "qa",
                    "results", "analytics", "investigations", "notifications", "audit",
                    "portal"},
    "OPERATOR": {"dashboard", "bookings", "students", "exams", "schedule", "operations",
                 "devices", "recordings", "notifications", "centres"},
    "FINANCE": {"dashboard", "reports", "finance", "notifications", "audit", "students",
                "linguists"},
    "ADMIN": {"dashboard", "admin", "audit", "notifications", "migration", "bookings",
              "students", "exams", "linguists", "centres", "devices", "results", "qa",
              "finance", "investigations"},
    "QA_REVIEWER": {"dashboard", "recordings", "qa", "notifications", "students"},
    "LINGUIST": {"portal", "notifications"},
}

READ_ONLY_ROLES = {"CEO"}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt_hex, dk_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


def create_access_token(user: User, roles: list[str]) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "roles": roles,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_minutes),
        "iss": "ris-nexus",
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Authentication required") from None
    try:
        payload = jwt.decode(
            credentials.credentials, settings.jwt_secret,
            algorithms=[settings.jwt_algorithm], options={"require": ["exp", "sub"]},
        )
    except JWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid token: {exc}") from exc
    user = db.get(User, uuid.UUID(payload["sub"]))
    if user is None or not user.active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User inactive or unknown") from None
    request.state.user = user
    request.state.roles = payload.get("roles", [])
    return user


def user_roles(db: Session, user_id: uuid.UUID) -> list[str]:
    rows = db.execute(
        select(RoleAssignment.role_code).where(RoleAssignment.user_id == user_id)
    ).scalars().all()
    return sorted(set(rows))


def require_scope(scope: str):
    def dependency(
        request: Request,
        user: User = Depends(get_current_user),
    ):
        roles = getattr(request.state, "roles", None)
        if roles is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "No roles in token")
        allowed = set()
        for r in roles:
            allowed |= ROLE_SCOPES.get(r, set())
        if scope not in allowed:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Role(s) {roles} lack permission for '{scope}'",
            )
        return user

    return dependency


def require_roles(*allowed: str):
    def dependency(request: Request, user: User = Depends(get_current_user)) -> User:
        roles = getattr(request.state, "roles", [])
        if not set(roles) & set(allowed):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"Requires one of {sorted(allowed)}, have {roles}"
            )
        return user

    return dependency
