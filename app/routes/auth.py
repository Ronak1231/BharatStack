from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import User
from app.routes.deps import current_user
from app.security import create_token, hash_password, validate_password, verify_password
from app.services.ratelimit import RateLimiter, client_ip, enforce

router = APIRouter(prefix="/api", tags=["auth"])
login_limiter = RateLimiter(10, 60)
_DUMMY_HASH = hash_password("dummy-password")


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=72)

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        return validate_password(value)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    enforce(login_limiter, client_ip(request))
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)  # constant-ish time
    if not user or not ok:
        raise HTTPException(401, "Wrong email or password")
    return {"token": create_token(user.id, user.role, user.tenant_id), "role": user.role,
            "tenant_id": user.tenant_id, "email": user.email}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return {"id": user.id, "email": user.email, "role": user.role, "tenant_id": user.tenant_id}
