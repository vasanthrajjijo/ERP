"""
RBAC permission engine with TTL cache.

ROLE_PERMISSION_CACHE is populated from the roles/permissions tables and refreshed
automatically after _CACHE_TTL_SECONDS so multi-worker deployments stay consistent.
"""
import time
from fastapi import Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.security import get_current_user

ROLE_PERMISSION_CACHE: dict[str, set[str]] = {}
_CACHE_TTL_SECONDS: float = 30.0
_CACHE_LOADED_AT: float = 0.0


def invalidate_permission_cache() -> None:
    global _CACHE_LOADED_AT
    ROLE_PERMISSION_CACHE.clear()
    _CACHE_LOADED_AT = 0.0


def build_permission_cache(db: Session) -> None:
    global _CACHE_LOADED_AT
    from app.models.rbac import Role, Permission, RolePermission
    ROLE_PERMISSION_CACHE.clear()
    roles = db.query(Role).all()
    for role in roles:
        rp_rows = db.query(RolePermission).filter(RolePermission.role_id == role.id).all()
        perm_ids = {rp.permission_id for rp in rp_rows}
        if perm_ids:
            perms = db.query(Permission).filter(Permission.id.in_(perm_ids)).all()
        else:
            perms = []
        ROLE_PERMISSION_CACHE[role.name] = {f"{p.module}:{p.action}" for p in perms}
    _CACHE_LOADED_AT = time.monotonic()


def _ensure_fresh_cache(db: Session, role_name: str) -> None:
    now = time.monotonic()
    if (
        _CACHE_LOADED_AT == 0.0
        or (now - _CACHE_LOADED_AT) > _CACHE_TTL_SECONDS
        or role_name not in ROLE_PERMISSION_CACHE
    ):
        build_permission_cache(db)


def check_permission(user, db: Session, module: str, action: str):
    if user.role in ("Admin", "System Administrator"):
        return user
    perm_key = f"{module}:{action}"
    _ensure_fresh_cache(db, user.role)
    role_perms = ROLE_PERMISSION_CACHE.get(user.role, set())
    if perm_key not in role_perms:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"Permission denied: {perm_key}",
        )
    return user


def require_permission(module: str, action: str):
    def checker(user=Depends(get_current_user), db: Session = Depends(get_db)):
        return check_permission(user, db, module, action)
    return checker
