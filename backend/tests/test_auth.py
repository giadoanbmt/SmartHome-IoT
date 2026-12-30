from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import update

from app.models import User
from tests.conftest import auth_headers, create_device, create_user


async def test_login_and_me(app, client):
    await create_user(app, "alice", role="admin")
    r = await client.post("/api/auth/login", json={"username": "alice", "password": "password-123"})
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert body["user"] == {"id": 1, "username": "alice", "role": "admin"}
    assert "password_hash" not in r.text

    me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["username"] == "alice"


async def test_wrong_password_and_unknown_user_look_the_same(app, client):
    await create_user(app, "alice")
    wrong = await client.post("/api/auth/login", json={"username": "alice", "password": "nope-nope"})
    unknown = await client.post("/api/auth/login", json={"username": "bob", "password": "nope-nope"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "invalid_credentials"}


async def test_inactive_user_cannot_login(app, client):
    await create_user(app, "alice", active=False)
    r = await client.post("/api/auth/login", json={"username": "alice", "password": "password-123"})
    assert r.status_code == 401


async def test_token_rejected_after_deactivation(app, client):
    await create_user(app, "alice")
    headers = await auth_headers(client, "alice")
    async with app.state.db.sessionmaker() as s, s.begin():
        await s.execute(update(User).where(User.username == "alice").values(is_active=False))
    r = await client.get("/api/auth/me", headers=headers)
    assert r.status_code == 401


def _token(secret: str, **overrides) -> str:
    now = datetime.now(UTC)
    claims = {"sub": "1", "iat": now, "exp": now + timedelta(minutes=5), "typ": "access", **overrides}
    return jwt.encode(claims, secret, algorithm="HS256")


async def test_bad_tokens_are_rejected(app, client, settings):
    await create_user(app, "alice")
    bad = {
        "missing": None,
        "garbage": "not-a-jwt",
        "expired": _token(settings.jwt_secret, exp=datetime.now(UTC) - timedelta(seconds=1)),
        "other_secret": _token("another-secret-" + "y" * 32),
        "wrong_type": _token(settings.jwt_secret, typ="refresh"),
        "unknown_user": _token(settings.jwt_secret, sub="999"),
        "alg_none": jwt.encode(
            {"sub": "1", "exp": 9999999999, "iat": 1, "typ": "access"}, None, algorithm="none"
        ),
    }
    for name, token in bad.items():
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        r = await client.get("/api/devices", headers=headers)
        assert r.status_code == 401, name
        assert r.headers.get("www-authenticate") == "Bearer", name


async def test_viewer_can_read_but_not_command(app, client, viewer_headers, publisher):
    await create_device(app)
    assert (await client.get("/api/devices", headers=viewer_headers)).status_code == 200
    r = await client.post("/api/devices/esp32-01/commands/relay", json={"on": True}, headers=viewer_headers)
    assert r.status_code == 403
    assert r.json()["detail"] == "admin_required"
    assert publisher.sent == []


async def test_health_needs_no_auth(client):
    r = await client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "db": True, "mqtt": True}


async def _login(client, username, password):
    return await client.post(
        "/api/auth/login",
        json={"username": username, "password": password},
    )


async def test_user_throttled_after_failures_and_before_argon2(app, client, monkeypatch):
    await create_user(app, "alice")
    for _ in range(5):
        assert (await _login(client, "alice", "wrong-pass")).status_code == 401
    calls = []
    import app.api.auth as auth_mod

    real = auth_mod.verify_password
    monkeypatch.setattr(auth_mod, "verify_password", lambda *a: calls.append(1) or real(*a))
    r = await _login(client, "alice", "password-123")  # correct password, still locked
    assert r.status_code == 429
    assert r.json() == {"detail": "too_many_attempts"}
    assert 1 <= int(r.headers["retry-after"]) <= 900
    assert calls == []  # rejected before any hash work


async def test_success_resets_user_counter(app, client):
    await create_user(app, "alice")
    for _ in range(4):
        await _login(client, "alice", "wrong-pass")
    assert (await _login(client, "alice", "password-123")).status_code == 200
    for _ in range(4):
        assert (await _login(client, "alice", "wrong-pass")).status_code == 401


async def test_ip_throttle_across_usernames(app, client):
    for i in range(20):
        assert (await _login(client, f"ghost{i}", "wrong-pass")).status_code == 401
    r = await _login(client, "another", "wrong-pass")
    assert r.status_code == 429 and "retry-after" in r.headers


async def test_window_expiry():
    from app.services.login_throttle import LoginThrottle

    t = [0.0]
    th = LoginThrottle(2, 10, 100, clock=lambda: t[0])
    th.record_failure("1.1.1.1", "Bob")
    th.record_failure("1.1.1.1", "bob ")
    assert th.retry_after("1.1.1.1", "BOB") == 100
    t[0] = 60
    assert th.retry_after("1.1.1.1", "bob") == 40
    t[0] = 101
    assert th.retry_after("1.1.1.1", "bob") is None
