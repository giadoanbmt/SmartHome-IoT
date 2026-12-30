"""Fill and check infra/.env and backend/.env for local development. Run it yourself from the repo root:

  python3 tools/fill_env.py            fill EMPTY values, add missing required keys, then report problems
  python3 tools/fill_env.py --repair   additionally overwrite values that are inconsistent (listed by the report)

- Secrets are random (secrets.token_urlsafe) and are never printed: only key names are shown.
- Values shared by both files (MQTT backend user/password, DB settings) are kept identical.
- Keys it does not know (e.g. TELEGRAM_*) are left empty and reported.
"""

import argparse
import os
import re
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

ROOT = Path(__file__).resolve().parent.parent
FILES = {"infra": ROOT / "infra" / ".env", "backend": ROOT / "backend" / ".env"}
LINE = re.compile(r"^(\s*(?:export\s+)?)([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")

REQUIRED = {
    "infra": [
        "MQTT_BACKEND_USER", "MQTT_BACKEND_PASSWORD", "MQTT_DEVICE_USER", "MQTT_DEVICE_PASSWORD",
        "MQTT_BIND", "POSTGRES_DB", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_PORT",
    ],
    "backend": [
        "DATABASE_URL", "MQTT_HOST", "MQTT_PORT", "MQTT_BACKEND_USER", "MQTT_BACKEND_PASSWORD", "JWT_SECRET",
    ],
}
FIXED = {"MQTT_BACKEND_USER": "backend", "MQTT_DEVICE_USER": "esp32-01"}  # required by infra/mosquitto/acl
DEFAULTS = {
    **FIXED,
    "MQTT_BIND": "0.0.0.0",
    "MQTT_HOST": "localhost",
    "MQTT_PORT": "1883",
    "MQTT_ENABLED": "true",
    "POSTGRES_DB": "smarthome",
    "POSTGRES_USER": "smarthome",
    "POSTGRES_PORT": "5432",
    "JWT_EXPIRE_MINUTES": "720",
    "CORS_ORIGINS": '["http://localhost:5173"]',
    "COMMAND_TIMEOUT_S": "5",
}
GENERATED = {"MQTT_BACKEND_PASSWORD": 24, "MQTT_DEVICE_PASSWORD": 24, "POSTGRES_PASSWORD": 24, "JWT_SECRET": 48}
SHARED = ["MQTT_BACKEND_USER", "MQTT_BACKEND_PASSWORD"]


def parse(path: Path) -> tuple[list[str], dict[str, str]]:
    lines = path.read_text().splitlines()
    values = {}
    for line in lines:
        m = LINE.match(line)
        if m and not line.lstrip().startswith("#"):
            values[m.group(2)] = m.group(3).strip("\"'")
    return lines, values


def database_url(v: dict[str, str]) -> str:
    return "postgresql+asyncpg://{u}:{p}@localhost:{port}/{db}".format(
        u=quote(v["POSTGRES_USER"], safe=""), p=quote(v["POSTGRES_PASSWORD"], safe=""),
        port=v["POSTGRES_PORT"], db=v["POSTGRES_DB"],
    )


def db_url_matches(url: str, infra: dict[str, str]) -> bool:
    try:
        u = urlsplit(url)
        return (
            u.scheme == "postgresql+asyncpg"
            and unquote(u.username or "") == infra.get("POSTGRES_USER")
            and unquote(u.password or "") == infra.get("POSTGRES_PASSWORD")
            and str(u.port or 5432) == infra.get("POSTGRES_PORT", "5432")
            and u.path.lstrip("/") == infra.get("POSTGRES_DB")
        )
    except ValueError:
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--repair", action="store_true", help="overwrite inconsistent values")
    repair = ap.parse_args().repair

    missing = [str(p) for p in FILES.values() if not p.is_file()]
    if missing:
        sys.exit("not found: " + ", ".join(missing))
    parsed = {name: parse(path) for name, path in FILES.items()}

    # Pool of values: infra/.env is the source of truth for shared keys, then backend/.env,
    # then defaults, then fresh random secrets.
    pool: dict[str, str] = {}
    for name in ("backend", "infra"):
        pool.update({k: v for k, v in parsed[name][1].items() if v})
    for key, default in DEFAULTS.items():
        pool.setdefault(key, default)
    for key, size in GENERATED.items():
        pool.setdefault(key, secrets.token_urlsafe(size))
    if repair:
        pool.update(FIXED)
    infra_view = {k: pool[k] for k in REQUIRED["infra"]}
    pool["DATABASE_URL"] = (
        parsed["backend"][1]["DATABASE_URL"]
        if parsed["backend"][1].get("DATABASE_URL") and not repair
        else database_url(infra_view)
    )

    final: dict[str, dict[str, str]] = {}
    for name, path in FILES.items():
        lines, values = parsed[name]
        changed, left_empty, out, seen = [], [], [], set()
        for line in lines:
            m = LINE.match(line)
            if m and not line.lstrip().startswith("#"):
                key = m.group(2)
                seen.add(key)
                overwrite = repair and key in pool and values[key] != pool[key] and (
                    key in FIXED or key in SHARED or key == "DATABASE_URL"
                )
                if (not values[key] or overwrite) and key in pool:
                    line = f"{m.group(1)}{key}={pool[key]}"
                    values[key] = pool[key]
                    changed.append(key)
                elif not values[key]:
                    left_empty.append(key)
            out.append(line)
        added = [k for k in REQUIRED[name] if k not in seen]
        for key in added:
            out.append(f"{key}={pool[key]}")
            values[key] = pool[key]
        if changed or added:
            path.write_text("\n".join(out) + "\n")
        os.chmod(path, 0o600)
        final[name] = values
        rel = path.relative_to(ROOT)
        print(f"{rel}: set {', '.join(changed) or 'nothing'}; added {', '.join(added) or 'nothing'}")
        if left_empty:
            print(f"  left empty (fill by hand if needed): {', '.join(left_empty)}")

    # ---- consistency report (key names only) ----
    problems = []
    for key, expected in FIXED.items():
        for name in ("infra", "backend"):
            if key in final[name] and final[name][key] != expected:
                problems.append(f"{name}/.env {key} must be '{expected}' (ACL in infra/mosquitto/acl)")
    for key in SHARED:
        if final["infra"].get(key) != final["backend"].get(key):
            problems.append(f"{key} differs between infra/.env and backend/.env")
    if not db_url_matches(final["backend"].get("DATABASE_URL", ""), final["infra"]):
        problems.append("backend/.env DATABASE_URL does not match POSTGRES_* in infra/.env")
    if len(final["backend"].get("JWT_SECRET", "")) < 32:
        problems.append("backend/.env JWT_SECRET is shorter than 32 characters")

    print()
    if problems:
        print("PROBLEMS:")
        for p in problems:
            print(f"  - {p}")
        print("Run `python3 tools/fill_env.py --repair` to fix them (it overwrites only the keys listed).")
        sys.exit(1)
    print("OK: both files are complete and consistent.")
    print("ESP32: copy MQTT_DEVICE_PASSWORD from infra/.env into firmware/include/secrets.h.")


if __name__ == "__main__":
    main()
