import time
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.config import settings
from app.platform_core.state_store import SessionState, sessions

ISSUER = "meridian-demo"
AUDIENCE = "servicing"
bearer = HTTPBearer(auto_error=False)


def claims(s):
    return dict(
        iss=ISSUER,
        aud=AUDIENCE,
        sub=s.principal_id,
        sid=s.session_id,
        tid=s.tenant_id,
        cid=s.customer_id,
        workflow=s.workflow_id,
        account=s.active_account_id,
        exp=s.expires_at,
        operator=s.operator,
    )


def issue(s: SessionState) -> str:
    return jwt.encode(claims(s), settings.jwt_secret, algorithm="HS256")


def authenticate(token: str) -> SessionState:
    try:
        data = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=["HS256"],
            audience=AUDIENCE,
            issuer=ISSUER,
            options={"require": ["exp", "sub", "sid"]},
        )
        s = sessions.get(data["sid"])
        if s and not s.retired and s.expires_at > time.time() and data == claims(s):
            return s
    except (jwt.InvalidTokenError, TypeError, KeyError):
        pass
    raise HTTPException(401, "Session expired or invalid")


async def current_session(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
) -> SessionState:
    if not credentials:
        raise HTTPException(401, "Sign in to the demo first")
    return authenticate(credentials.credentials)


async def operator_session(s: SessionState = Depends(current_session)) -> SessionState:
    if not s.operator or not settings.allow_operator:
        raise HTTPException(403, "Demo operator access required")
    return s
