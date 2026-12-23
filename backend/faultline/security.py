import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from .db import Session, User


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    return salt.hex() + ":" + digest.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, expected = stored.split(":")
        actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1)
        return hmac.compare_digest(actual.hex(), expected)
    except (ValueError, TypeError):
        return False


def secret():
    key = os.getenv("FAULTLINE_SECRET", "")
    if len(key) < 32:
        raise RuntimeError("FAULTLINE_SECRET must contain at least 32 characters")
    return key


def token(user):
    return jwt.encode({"sub": user.id, "exp": datetime.now(timezone.utc) + timedelta(minutes=30),
                       "iss": "faultline", "aud": "faultline-api"}, secret(), algorithm="HS256")


bearer = HTTPBearer(auto_error=False)


def current_user(credentials: HTTPAuthorizationCredentials = Depends(bearer)):
    if not credentials:
        raise HTTPException(401, "Authentication required")
    try:
        claims = jwt.decode(credentials.credentials, secret(), algorithms=["HS256"],
                            issuer="faultline", audience="faultline-api")
        with Session() as db:
            user = db.get(User, claims["sub"])
            if user:
                return user
    except (jwt.InvalidTokenError, KeyError):
        pass
    raise HTTPException(401, "Invalid token")


def operator(user=Depends(current_user)):
    if user.role != "operator":
        raise HTTPException(403, "Operator role required")
    return user
