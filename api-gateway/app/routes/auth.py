"""
Authentication routes for CloudGuardian AI.

POST /api/v1/auth/login  – Validate credentials, return JWT
GET  /api/v1/auth/me     – Return current user info from token
"""

from __future__ import annotations

import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field

from app.auth.dependencies import TokenData, get_current_user
from app.auth.jwt_handler import create_access_token, ACCESS_TOKEN_EXPIRE_SECONDS

router = APIRouter(prefix="/auth", tags=["Authentication"])

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ---------------------------------------------------------------------------
# Demo user store – replace with DB lookup in production
# ---------------------------------------------------------------------------
# Passwords are bcrypt hashes. The plain text here is for reference only.
# admin123 / srepass1 / devopsok / viewonly
_DEMO_USERS: list[dict] = [
    {
        "id": "usr_001",
        "username": "admin",
        "email": "admin@cloudguardian.ai",
        "hashed_password": pwd_context.hash("admin123"),
        "role": "admin",
        "full_name": "Platform Admin",
        "is_active": True,
    },
    {
        "id": "usr_002",
        "username": "sre_lead",
        "email": "sre@cloudguardian.ai",
        "hashed_password": pwd_context.hash("srepass1"),
        "role": "sre",
        "full_name": "SRE Lead",
        "is_active": True,
    },
    {
        "id": "usr_003",
        "username": "devops_eng",
        "email": "devops@cloudguardian.ai",
        "hashed_password": pwd_context.hash("devopsok"),
        "role": "devops",
        "full_name": "DevOps Engineer",
        "is_active": True,
    },
    {
        "id": "usr_004",
        "username": "viewer",
        "email": "viewer@cloudguardian.ai",
        "hashed_password": pwd_context.hash("viewonly"),
        "role": "viewer",
        "full_name": "Read-Only User",
        "is_active": True,
    },
]


def _get_user_by_username(username: str) -> dict | None:
    return next((u for u in _DEMO_USERS if u["username"] == username), None)


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64, examples=["admin"])
    password: str = Field(..., min_length=1, max_length=128, examples=["admin123"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int = ACCESS_TOKEN_EXPIRE_SECONDS
    user_id: str
    username: str
    role: str


class UserProfileResponse(BaseModel):
    user_id: str
    username: str
    email: str
    role: str
    full_name: str | None = None


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Authenticate and receive a JWT access token",
    status_code=status.HTTP_200_OK,
)
async def login(body: LoginRequest) -> TokenResponse:
    """
    Validate username + password and return a signed JWT.
    The token embeds user_id, username, email, and role as custom claims.
    """
    user = _get_user_by_username(body.username)

    # Use constant-time comparison to mitigate timing attacks
    if not user or not pwd_context.verify(body.password, user["hashed_password"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user["is_active"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is disabled. Contact your administrator.",
        )

    token = create_access_token(
        subject=user["id"],
        extra_claims={
            "username": user["username"],
            "email":    user["email"],
            "role":     user["role"],
        },
    )

    return TokenResponse(
        access_token=token,
        user_id=user["id"],
        username=user["username"],
        role=user["role"],
    )


@router.get(
    "/me",
    response_model=UserProfileResponse,
    summary="Return the profile of the currently authenticated user",
)
async def get_me(
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> UserProfileResponse:
    """
    Decode the Bearer token and return the embedded user information.
    No database round-trip required – data is sourced from JWT claims.
    """
    # Optionally enrich with full_name from store
    user = _get_user_by_username(current_user.username)
    full_name = user["full_name"] if user else None

    return UserProfileResponse(
        user_id=current_user.user_id,
        username=current_user.username,
        email=current_user.email,
        role=current_user.role,
        full_name=full_name,
    )
