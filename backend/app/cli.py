"""User management.

  uv run python -m app.cli create-user <username> [--role admin|viewer]
  uv run python -m app.cli set-password <username>
  uv run python -m app.cli deactivate <username>

Passwords are prompted (hidden); pass --password-stdin to read one line from stdin instead.
"""

import argparse
import asyncio
import getpass
import sys

from sqlalchemy import select

from app.config import get_settings
from app.db import Database
from app.models import User
from app.security import MIN_PASSWORD_LENGTH, hash_password


def read_password(from_stdin: bool) -> str:
    if from_stdin:
        pw = sys.stdin.readline().rstrip("\n")
    else:
        pw = getpass.getpass("Password: ")
        if getpass.getpass("Repeat password: ") != pw:
            sys.exit("passwords do not match")
    if len(pw) < MIN_PASSWORD_LENGTH:
        sys.exit(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    return pw


async def run(args: argparse.Namespace) -> None:
    db = Database(get_settings().database_url)
    try:
        async with db.sessionmaker() as s, s.begin():
            user = await s.scalar(select(User).where(User.username == args.username))
            if args.cmd == "create-user":
                if user:
                    sys.exit(f"user {args.username!r} already exists")
                pw = read_password(args.password_stdin)
                s.add(User(username=args.username, password_hash=hash_password(pw), role=args.role))
                print(f"created {args.role} {args.username!r}")
                return
            if user is None:
                sys.exit(f"user {args.username!r} not found")
            if args.cmd == "set-password":
                user.password_hash = hash_password(read_password(args.password_stdin))
                user.is_active = True
                print(f"password updated for {args.username!r}")
            elif args.cmd == "deactivate":
                user.is_active = False
                print(f"deactivated {args.username!r}")
    finally:
        await db.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("--role", choices=["admin", "viewer"], default="viewer")
    c.add_argument("--password-stdin", action="store_true")
    sp = sub.add_parser("set-password")
    sp.add_argument("username")
    sp.add_argument("--password-stdin", action="store_true")
    d = sub.add_parser("deactivate")
    d.add_argument("username")
    d.set_defaults(password_stdin=False)
    asyncio.run(run(p.parse_args()))


if __name__ == "__main__":
    main()
