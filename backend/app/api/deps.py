from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.models import User
from app.security import InvalidToken, decode_token
from app.services.commands import CommandService
from app.services.hub import Hub

_bearer = HTTPBearer(auto_error=False)


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.db.sessionmaker() as session:
        yield session


def get_commands(request: Request) -> CommandService:
    return request.app.state.commands


def get_hub(request: Request) -> Hub:
    return request.app.state.hub


SessionDep = Annotated[AsyncSession, Depends(get_session)]
SettingsDep = Annotated[Settings, Depends(get_settings)]

_UNAUTHORIZED = HTTPException(
    status.HTTP_401_UNAUTHORIZED, detail="not_authenticated", headers={"WWW-Authenticate": "Bearer"}
)


async def load_active_user(session: AsyncSession, user_id: int) -> User | None:
    user = await session.get(User, user_id)
    return user if user is not None and user.is_active else None


async def current_user(
    session: SessionDep,
    settings: SettingsDep,
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if creds is None:
        raise _UNAUTHORIZED
    try:
        user_id, _ = decode_token(creds.credentials, settings)
    except InvalidToken:
        raise _UNAUTHORIZED from None
    # Re-read the user on every request so deactivation / role changes apply immediately.
    user = await load_active_user(session, user_id)
    if user is None:
        raise _UNAUTHORIZED
    return user


async def require_admin(user: Annotated[User, Depends(current_user)]) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="admin_required")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
