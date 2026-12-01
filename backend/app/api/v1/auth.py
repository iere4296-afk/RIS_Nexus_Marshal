from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import (
    create_access_token,
    get_current_user,
    user_roles,
    verify_password,
)
from app.models.iam import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    roles: list[str]
    email: str
    full_name: str


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.execute(select(User).where(User.email == body.email)).scalar_one_or_none()
    if user is None or not user.active or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid credentials")
    roles = user_roles(db, user.id)
    return TokenResponse(
        access_token=create_access_token(user, roles),
        roles=roles,
        email=user.email,
        full_name=user.full_name,
    )


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "roles": user_roles(db, user.id),
        "linguist_id": str(user.linguist_id) if user.linguist_id else None,
    }
