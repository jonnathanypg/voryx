from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db.database import get_db
from app.db.models import User
from app.services.auth import (
    create_access_token,
    generate_api_key,
    get_current_user,
    hash_password,
    verify_password,
)

router = APIRouter(prefix="/v1/auth", tags=["Auth"])
settings = get_settings()


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str
    password: str
    locale: str = "es"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AikrofySettingsRequest(BaseModel):
    aikrofy_api_url: str | None = None
    aikrofy_api_key: str | None = None
    locale: str | None = None


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


def _set_session_cookie(response: Response, token: str) -> None:
    cookie_kwargs = {
        "key": "voryx_session",
        "value": token,
        "httponly": True,
        "samesite": "lax",
        "secure": settings.app_env == "production",
        "max_age": settings.jwt_expire_minutes * 60,
    }
    if settings.cookie_domain:
        cookie_kwargs["domain"] = settings.cookie_domain
    response.set_cookie(**cookie_kwargs)


SUPERADMIN_EMAIL = "jonnathanp@weblifetech.com"


@router.post("/register")
async def register(payload: RegisterRequest, response: Response, db: AsyncSession = Depends(get_db)):
    email_low = payload.email.lower().strip()
    exists = await db.execute(select(User).where(User.email == email_low))
    if exists.scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")

    user = User(
        email=email_low,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="superadmin" if email_low == SUPERADMIN_EMAIL else "member",
        locale=payload.locale if payload.locale in ("es", "en") else "es",
        api_key=generate_api_key(),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(user.id, user.email)
    _set_session_cookie(response, token)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "role": user.role,
            "locale": user.locale,
            "api_key": user.api_key,
        },
    }


@router.post("/login")
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    res = await db.execute(select(User).where(User.email == payload.email.lower()))
    user = res.scalar_one_or_none()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token = create_access_token(user.id, user.email)
    _set_session_cookie(response, token)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "locale": user.locale,
            "api_key": user.api_key,
            "aikrofy_api_url": user.aikrofy_api_url,
        },
    }


@router.get("/me")
async def me(user: User = Depends(get_current_user)):
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "locale": user.locale,
        "api_key": user.api_key,
        "aikrofy_api_url": user.aikrofy_api_url,
        "has_aikrofy_key": bool(user.aikrofy_api_key),
    }


@router.put("/settings")
async def update_settings(
    payload: AikrofySettingsRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if payload.aikrofy_api_url is not None:
        user.aikrofy_api_url = payload.aikrofy_api_url.strip() or None
    if payload.aikrofy_api_key is not None:
        user.aikrofy_api_key = payload.aikrofy_api_key.strip() or None
    if payload.locale in ("es", "en"):
        user.locale = payload.locale
    await db.commit()
    return {"status": "updated"}


@router.post("/forgot-password")
async def forgot_password(payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)):
    """Generate a 30-min signed reset token and email it from voryx@weblifetech.com."""
    from datetime import datetime, timedelta, timezone
    import jwt
    from app.services.email_sender import send_password_reset_email

    email_low = payload.email.lower().strip()
    user = (await db.execute(select(User).where(User.email == email_low))).scalar_one_or_none()
    if user:
        expire = datetime.now(timezone.utc) + timedelta(minutes=30)
        reset_token = jwt.encode(
            {"sub": user.id, "purpose": "password_reset", "exp": expire},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        reset_link = f"{settings.frontend_url.rstrip('/')}/reset-password?token={reset_token}"
        sent = await send_password_reset_email(user.email, reset_link, locale=user.locale or "es")
        if not sent and settings.debug:
            return {"status": "ok", "dev_reset_link": reset_link}
    return {"status": "ok"}


@router.post("/reset-password")
async def reset_password(payload: ResetPasswordRequest, db: AsyncSession = Depends(get_db)):
    """Verify reset token and update password."""
    import jwt
    from jwt.exceptions import PyJWTError

    if len(payload.new_password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
    try:
        data = jwt.decode(payload.token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        if data.get("purpose") != "password_reset" or not data.get("sub"):
            raise HTTPException(status_code=400, detail="Invalid reset token")
        user_id = data["sub"]
    except PyJWTError:
        raise HTTPException(status_code=400, detail="Invalid or expired reset token")

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    user.hashed_password = hash_password(payload.new_password)
    await db.commit()
    return {"status": "password_updated"}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie("voryx_session")
    return {"status": "logged_out"}
