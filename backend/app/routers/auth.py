import re
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from app.core.database import get_db
from app.core.limiter import limiter
from app.core.security import (hash_password, verify_password, create_access_token,
                               get_current_user)
from app.models.user import User
from app.models.partners import Customer
from app.schemas import SignupIn, ProfileUpdate, ChangePasswordIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_public(u: User) -> dict:
    return {
        "id": u.id, "name": u.name, "login_id": u.login_id, "email": u.email,
        "role": u.role, "position": u.position, "department": getattr(u, "department", ""),
        "address": u.address, "mobile": u.mobile, "photo": u.photo,
        "status": getattr(u, "status", "Active"),
        "last_login": u.last_login.isoformat() if getattr(u, "last_login", None) else None,
    }


def _auto_login_id(name: str, db: Session) -> str:
    slug = re.sub(r"[^a-z0-9]", "", name.lower().replace(" ", ""))[:12]
    if len(slug) < 6:
        slug = (slug + "user00")[:6]
    # ensure uniqueness
    base, n = slug, 1
    while db.query(User).filter(User.login_id == slug).first():
        slug = (base[:10] + str(n).zfill(2))[:12]
        n += 1
    return slug


@router.post("/signup", status_code=201)
@limiter.limit("10/minute")
def signup(request: Request, body: SignupIn, db: Session = Depends(get_db)):
    # Auto-generate login_id from name when not provided
    login_id = body.login_id if body.login_id else _auto_login_id(body.name, db)
    if not (6 <= len(login_id) <= 20):
        raise HTTPException(400, "Login Id must be 6-20 characters")
    if db.query(User).filter(User.login_id == login_id).first():
        raise HTTPException(400, "Login Id already exists")
    if db.query(User).filter(User.email == body.email).first():
        raise HTTPException(400, "Email already exists")
    u = User(name=body.name, login_id=login_id, email=body.email,
             password_hash=hash_password(body.password), role="Customer",
             position=body.position, department=getattr(body, "department", ""),
             status="Pending", token_version=1)
    db.add(u)
    db.flush()
    # Auto-create/link a Customer record for this self-registered user
    db.add(Customer(name=u.name, email=u.email, user_id=u.id))
    db.commit()
    db.refresh(u)
    return {
        "message": "Account created and pending administrator approval.",
        "user": _user_public(u),
    }


@router.post("/login")
@limiter.limit("20/minute")
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    u = (db.query(User).filter(User.login_id == form.username).first()
         or db.query(User).filter(User.email == form.username).first())
    if not u or not verify_password(form.password, u.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid Login Id or Password")
    user_status = getattr(u, "status", "Active")
    if user_status == "Pending":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is pending administrator approval")
    if user_status != "Active":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Account is inactive")
    u.last_login = datetime.now(timezone.utc)
    db.commit()
    token = create_access_token(u.id, u.role, getattr(u, "token_version", 1))
    return {"access_token": token, "token_type": "bearer", "user": _user_public(u)}


@router.post("/logout")
def logout(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.token_version = getattr(user, "token_version", 1) + 1
    db.commit()
    return {"detail": "Logged out"}


@router.post("/change-password")
def change_password(body: ChangePasswordIn, user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(body.new_password)
    user.token_version = getattr(user, "token_version", 1) + 1
    db.commit()
    token = create_access_token(user.id, user.role, user.token_version)
    return {"detail": "Password updated", "access_token": token, "token_type": "bearer"}


@router.get("/me")
def me(user: User = Depends(get_current_user)):
    return _user_public(user)


@router.put("/me")
def update_me(body: ProfileUpdate, user: User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    # Email never changes; Position only by Admin (spec: User login detail management)
    if body.name is not None: user.name = body.name
    if body.address is not None: user.address = body.address
    if body.mobile is not None: user.mobile = body.mobile
    if body.photo is not None: user.photo = body.photo
    if body.position is not None:
        if user.role not in ("Admin", "System Administrator"):
            raise HTTPException(403, "Position is read-only; only an administrator can change it")
        user.position = body.position
    db.commit(); db.refresh(user)
    return _user_public(user)
