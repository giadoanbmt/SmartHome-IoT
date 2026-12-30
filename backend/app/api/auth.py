from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep, SettingsDep
from app.models import User
from app.schemas import LoginIn, TokenOut, UserOut
from app.security import create_token, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, request: Request, session: SessionDep, settings: SettingsDep) -> TokenOut:
    throttle = request.app.state.login_throttle
    # Behind Caddy this is the real client address (uvicorn --forwarded-allow-ips, see backend/Dockerfile).
    ip = request.client.host if request.client else "unknown"
    user = await session.scalar(select(User).where(User.username == body.username))
    # No await between the check, the (synchronous) hash verification and the bookkeeping, so concurrent
    # attempts cannot slip past the limit; throttled requests are rejected before the expensive Argon2 work.
    wait = throttle.retry_after(ip, body.username)
    if wait is not None:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, detail="too_many_attempts", headers={"Retry-After": str(wait)}
        )
    # Always run a hash verification so unknown usernames take as long as wrong passwords.
    valid = verify_password(body.password, user.password_hash if user else None)
    if not valid or user is None or not user.is_active:
        throttle.record_failure(ip, body.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid_credentials")
    throttle.record_success(body.username)
    token, exp = create_token(user.id, settings)
    return TokenOut(access_token=token, expires_at=exp, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> User:
    return user
