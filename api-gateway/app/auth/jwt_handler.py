"""
JWT creation, decoding, and validation for CloudGuardian AI.
Uses HS256 algorithm with a 3600-second expiry by default.
Secret is loaded from the JWT_SECRET_KEY environment variable.
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from dotenv import load_dotenv
from jose import JWTError, jwt
from fastapi import HTTPException, status

load_dotenv()

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

SECRET_KEY: str = os.getenv("JWT_SECRET_KEY", "change-me-in-production-secret-key-32chars")
ALGORITHM: str = "HS256"
ACCESS_TOKEN_EXPIRE_SECONDS: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_SECONDS", "3600"))

# Raise loudly at import time if the key is the default in a production context
_is_production = os.getenv("ENVIRONMENT", "development").lower() == "production"
if _is_production and SECRET_KEY == "change-me-in-production-secret-key-32chars":
    raise RuntimeError(
        "JWT_SECRET_KEY environment variable must be set to a strong secret in production."
    )


# ---------------------------------------------------------------------------
# Token helpers
# ---------------------------------------------------------------------------

def create_access_token(
    subject: str,
    extra_claims: dict[str, Any] | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """
    Create a signed JWT access token.

    Args:
        subject: The token subject (typically user ID or username).
        extra_claims: Additional claims to embed in the payload (e.g. roles, email).
        expires_delta: Custom expiry duration. Defaults to ACCESS_TOKEN_EXPIRE_SECONDS.

    Returns:
        Encoded JWT string.
    """
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(seconds=ACCESS_TOKEN_EXPIRE_SECONDS))

    payload: dict[str, Any] = {
        "sub": subject,
        "iat": now,
        "exp": expire,
        "type": "access",
    }

    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """
    Decode and validate a JWT access token.

    Args:
        token: The raw JWT string (without 'Bearer ' prefix).

    Returns:
        Decoded payload dictionary.

    Raises:
        HTTPException 401 if the token is invalid, expired, or malformed.
    """
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Could not validate credentials: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    # Ensure this is an access token, not a refresh token
    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


def verify_token_field(payload: dict[str, Any], field: str, expected: Any) -> bool:
    """Check that a specific field in the payload matches the expected value."""
    return payload.get(field) == expected
