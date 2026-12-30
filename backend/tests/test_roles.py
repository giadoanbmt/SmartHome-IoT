import pytest

from tests.conftest import create_device

MUTATING = [
    ("POST", "/api/devices/esp32-01/commands/fan", {"on": True}),
    ("PUT", "/api/devices/esp32-01/config", {}),
    ("POST", "/api/alerts/1/ack", None),
    ("POST", "/api/alerts/test-notification", None),
    ("PUT", "/api/alert-rules/gas_high", {"enabled": False}),
]
READS = [
    "/api/auth/me",
    "/api/devices",
    "/api/devices/esp32-01",
    "/api/devices/esp32-01/readings",
    "/api/devices/esp32-01/events",
    "/api/devices/esp32-01/commands",
    "/api/devices/esp32-01/config",
    "/api/alerts",
    "/api/alert-rules",
]


@pytest.mark.parametrize(("method", "url", "body"), MUTATING)
async def test_mutating_routes_admin_only(app, client, viewer_headers, method, url, body):
    await create_device(app)
    r = await client.request(method, url, json=body, headers=viewer_headers)
    assert r.status_code == 403, r.text
    r = await client.request(method, url, json=body)
    assert r.status_code == 401


@pytest.mark.parametrize("url", READS)
async def test_reads_require_auth(app, client, url):
    await create_device(app)
    assert (await client.get(url)).status_code == 401
