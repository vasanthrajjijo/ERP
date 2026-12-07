from datetime import datetime, timedelta, timezone
import jwt
from passlib.hash import pbkdf2_sha256
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from .config import settings
from .database import get_db

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def hash_password(p: str) -> str:
    return pbkdf2_sha256.hash(p)


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return pbkdf2_sha256.verify(plain, hashed)
    except Exception:
        return False


def create_access_token(subject: str, role: str, token_version: int = 1) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {"sub": str(subject), "role": role, "tv": token_version, "exp": expire}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    from app.models.user import User
    cred_exc = HTTPException(status.HTTP_401_UNAUTHORIZED, "Could not validate credentials")
    if not token:
        raise cred_exc
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        user_id = payload.get("sub")
        token_ver = payload.get("tv")
        if user_id is None or token_ver is None:
            raise cred_exc
    except jwt.PyJWTError:
        raise cred_exc
    user = db.get(User, int(user_id))
    if not user:
        raise cred_exc
    if token_ver != getattr(user, "token_version", 1):
        raise cred_exc
    if getattr(user, "status", "Active") != "Active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is inactive")
    return user


def require_roles(*roles: str):
    def checker(user=Depends(get_current_user)):
        if roles and user.role not in roles and user.role not in ("Admin", "System Administrator"):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient permissions")
        return user
    return checker
