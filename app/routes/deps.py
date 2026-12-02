from fastapi import Depends, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Tenant, User
from app.security import decode_token

bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer),
                 db: Session = Depends(get_db)) -> User:
    payload = decode_token(creds.credentials) if creds else None
    user = db.get(User, payload["sub"]) if payload else None
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


def require_super(user: User = Depends(current_user)) -> User:
    if user.role != "super_admin":
        raise HTTPException(403, "Super admin only")
    return user


def require_editor(user: User = Depends(current_user)) -> User:
    if user.role == "reviewer":
        raise HTTPException(403, "Read-only reviewer account cannot modify data")
    return user


def tenant_ctx(tenant_id: str | None = Query(None), user: User = Depends(current_user),
               db: Session = Depends(get_db)) -> Tenant:
    """Tenant admins and reviewers are pinned to their own tenant; super admins pick one with ?tenant_id=."""
    tid = user.tenant_id if user.role in ("tenant_admin", "reviewer") else tenant_id
    if not tid:
        raise HTTPException(400, "tenant_id is required")
    tenant = db.get(Tenant, tid)
    if not tenant:
        raise HTTPException(404, "Tenant not found")
    return tenant
