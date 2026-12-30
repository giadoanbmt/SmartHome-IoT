from datetime import UTC, datetime, timedelta

import jwt
from pwdlib import PasswordHash

from app.config import Settings

_hasher = PasswordHash.recommended()  # argon2id
# Verified against when the username does not exist, so response time does not reveal valid usernames.
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-real-password")
ALGORITHM = "HS256"
MIN_PASSWORD_LENGTH = 8


class InvalidToken(Exception):
    pass


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    if password_hash is None:
        _hasher.verify(password, _DUMMY_HASH)
        return False
    return _hasher.verify(password, password_hash)


def create_token(user_id: int, settings: Settings) -> tuple[str, datetime]:
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=settings.jwt_expire_minutes)
    token = jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": exp, "typ": "access"},
        settings.jwt_secret,
        algorithm=ALGORITHM,
    )
    return token, exp


def decode_token(token: str, settings: Settings) -> tuple[int, datetime]:
    """Returns (user_id, expires_at). Raises InvalidToken."""
    try:
        claims = jwt.decode(
            token, settings.jwt_secret, algorithms=[ALGORITHM], options={"require": ["sub", "exp", "iat"]}
        )
        if claims.get("typ") != "access":
            raise InvalidToken("wrong token type")
        return int(claims["sub"]), datetime.fromtimestamp(claims["exp"], UTC)
    except (jwt.PyJWTError, ValueError) as e:
        raise InvalidToken(str(e)) from e
