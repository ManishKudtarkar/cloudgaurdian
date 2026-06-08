"""
User management CRUD routes for CloudGuardian AI.

GET    /api/v1/users          – List all users     (admin only)
POST   /api/v1/users          – Create a user      (admin only)
GET    /api/v1/users/{id}     – Get user by ID     (admin or self)
DELETE /api/v1/users/{id}     – Deactivate a user  (admin only)
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr, Field

from app.auth.dependencies import TokenData, get_current_user, require_role

router = APIRouter(prefix="/users", tags=["Users"])

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

VALID_ROLES = {"admin", "sre", "devops", "viewer"}


# ---------------------------------------------------------------------------
# In-memory user store (substitute with DB in production)
# ---------------------------------------------------------------------------
_users_db: dict[str, dict] = {
    "usr_001": {
        "id": "usr_001",
        "username": "admin",
        "email": "admin@cloudguardian.ai",
        "full_name": "Platform Admin",
        "role": "admin",
        "hashed_password": pwd_context.hash("admin123"),
        "is_active": True,
        "created_at": datetime(2024, 1, 1, tzinfo=timezone.utc).isoformat(),
    },
    "usr_002": {
        "id": "usr_002",
        "username": "sre_lead",
        "email": "sre@cloudguardian.ai",
        "full_name": "SRE Lead",
        "role": "sre",
        "hashed_password": pwd_context.hash("srepass1"),
        "is_active": True,
        "created_at": datetime(2024, 1, 2, tzinfo=timezone.utc).isoformat(),
    },
}


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------

class UserOut(BaseModel):
    id: str
    username: str
    email: str
    full_name: str | None = None
    role: str
    is_active: bool
    created_at: str


class UserCreate(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: EmailStr
    full_name: str | None = Field(default=None, max_length=128)
    role: str = Field(default="viewer")
    password: str = Field(..., min_length=8, max_length=128)


class UsersListResponse(BaseModel):
    total: int
    users: list[UserOut]


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=UsersListResponse,
    summary="List all platform users",
    dependencies=[Depends(require_role("admin"))],
)
async def list_users(
    active_only: bool = Query(default=False, description="Filter to active users only"),
    role: str | None = Query(default=None, description="Filter by role"),
) -> UsersListResponse:
    users = list(_users_db.values())

    if active_only:
        users = [u for u in users if u["is_active"]]
    if role:
        if role not in VALID_ROLES:
            raise HTTPException(status_code=400, detail=f"Invalid role filter. Valid: {sorted(VALID_ROLES)}")
        users = [u for u in users if u["role"] == role]

    return UsersListResponse(
        total=len(users),
        users=[UserOut(**u) for u in users],
    )


@router.post(
    "",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new platform user",
    dependencies=[Depends(require_role("admin"))],
)
async def create_user(body: UserCreate) -> UserOut:
    # Validate role
    if body.role not in VALID_ROLES:
        raise HTTPException(status_code=400, detail=f"Invalid role. Valid roles: {sorted(VALID_ROLES)}")

    # Check for duplicate username / email
    for u in _users_db.values():
        if u["username"] == body.username:
            raise HTTPException(status_code=409, detail="Username already exists.")
        if u["email"] == body.email:
            raise HTTPException(status_code=409, detail="Email already registered.")

    new_id = f"usr_{uuid.uuid4().hex[:8]}"
    new_user = {
        "id": new_id,
        "username": body.username,
        "email": body.email,
        "full_name": body.full_name,
        "role": body.role,
        "hashed_password": pwd_context.hash(body.password),
        "is_active": True,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    _users_db[new_id] = new_user
    return UserOut(**new_user)


@router.get(
    "/{user_id}",
    response_model=UserOut,
    summary="Get a user by ID",
)
async def get_user(
    user_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> UserOut:
    # Admins can see anyone; other roles can only see themselves
    if current_user.role != "admin" and current_user.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only view your own profile.",
        )

    user = _users_db.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")

    return UserOut(**user)


@router.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Deactivate (soft-delete) a user",
    dependencies=[Depends(require_role("admin"))],
)
async def delete_user(
    user_id: str,
    current_user: Annotated[TokenData, Depends(get_current_user)],
) -> None:
    if user_id == current_user.user_id:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")

    user = _users_db.get(user_id)
    if not user:
        raise HTTPException(status_code=404, detail=f"User '{user_id}' not found.")

    _users_db[user_id]["is_active"] = False
