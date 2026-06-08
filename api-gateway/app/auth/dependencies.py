"""
FastAPI dependencies for authentication and role-based access control.

Usage:
    @router.get("/admin-only")
    async def admin_endpoint(user: TokenData = Depends(require_role("admin"))):
        ...

    @router.get("/any-authenticated")
    async def protected(user: TokenData = Depends(get_current_user)):
        ...
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.auth.jwt_handler import decode_access_token

# ---------------------------------------------------------------------------
# Bearer token extractor – returns 401 automatically if header is absent
# ---------------------------------------------------------------------------
bearer_scheme = HTTPBearer(auto_error=True)


# ---------------------------------------------------------------------------
# Pydantic model for the data embedded in the JWT payload
# ---------------------------------------------------------------------------
class TokenData(BaseModel):
    user_id: str
    username: str
    email: str
    role: str
    # Allowed roles for the platform
    # admin  – full access
    # sre    – monitoring, incidents, remediation, AI features
    # devops – monitoring, incidents, remediation
    # viewer – read-only access


VALID_ROLES = {"admin", "sre", "devops", "viewer"}

# Role hierarchy: each key can access everything its listed values can
ROLE_HIERARCHY: dict[str, set[str]] = {
    "admin":  {"admin", "sre", "devops", "viewer"},
    "sre":    {"sre",   "devops", "viewer"},
    "devops": {"devops", "viewer"},
    "viewer": {"viewer"},
}


# ---------------------------------------------------------------------------
# Core dependency: get_current_user
# ---------------------------------------------------------------------------
async def get_current_user(
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
) -> TokenData:
    """
    Decode the Bearer JWT and return the embedded user data.

    Raises:
        HTTPException 401 – token is missing, malformed, or expired.
        HTTPException 403 – token is valid but lacks required role fields.
    """
    payload = decode_access_token(credentials.credentials)

    # Validate required claims are present
    required = ("sub", "username", "email", "role")
    missing = [k for k in required if k not in payload]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token is missing required claims: {missing}",
            headers={"WWW-Authenticate": "Bearer"},
        )

    role = payload.get("role", "")
    if role not in VALID_ROLES:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Unknown role '{role}' in token.",
        )

    return TokenData(
        user_id=payload["sub"],
        username=payload["username"],
        email=payload["email"],
        role=role,
    )


# ---------------------------------------------------------------------------
# Role-based dependency factory
# ---------------------------------------------------------------------------
def require_role(*allowed_roles: str):
    """
    Returns a FastAPI dependency that enforces role-based access.

    Roles are hierarchical: an admin can access any admin/sre/devops/viewer
    endpoint. Usage:

        Depends(require_role("admin", "sre"))
    """
    allowed_set = set(allowed_roles)

    async def _check(current_user: Annotated[TokenData, Depends(get_current_user)]) -> TokenData:
        # The user's role hierarchy (what it can impersonate)
        accessible_roles = ROLE_HIERARCHY.get(current_user.role, {current_user.role})

        if not accessible_roles.intersection(allowed_set):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=(
                    f"Access denied. Required role(s): {sorted(allowed_set)}. "
                    f"Your role: '{current_user.role}'."
                ),
            )
        return current_user

    return _check


# ---------------------------------------------------------------------------
# Convenience pre-built dependencies
# ---------------------------------------------------------------------------
RequireAdmin  = Depends(require_role("admin"))
RequireSRE    = Depends(require_role("admin", "sre"))
RequireDevOps = Depends(require_role("admin", "sre", "devops"))
RequireViewer = Depends(require_role("admin", "sre", "devops", "viewer"))
