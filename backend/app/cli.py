"""Operational CLI (run from ``backend/``): ``python -m app.cli <command>``.

User management must work before the first login exists, so it cannot go
through the HTTP API. Passwords are never accepted as command-line arguments
(they would leak into shell history and process listings): use
``--password-stdin`` (preferred) or ``--password-env NAME`` (default
``USER_PASSWORD``); an interactive TTY prompts with hidden input.

Examples::

    python -m app.cli create-user --email admin@example.com --role admin --password-stdin
    python -m app.cli list-users
    python -m app.cli set-role --email dev@example.com --role developer
    python -m app.cli set-active --email dev@example.com --inactive
    python -m app.cli reset-password --email dev@example.com --password-stdin
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import sys

from app.core.config import get_settings
from app.core.permissions import ROLES
from app.core.security import PasswordPolicyError
from app.db.models import User
from app.db.repositories.users import UserRepository
from app.db.session import dispose_engine, get_session_factory, init_engine
from app.services.auth import (
    AuthService,
    LastAdminProtectionError,
    UserConflictError,
    UserNotFoundError,
)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create-user", help="create a user (first admin bootstrap)")
    create.add_argument("--email", required=True)
    create.add_argument("--role", required=True, choices=ROLES)
    _add_password_flags(create)

    listing = sub.add_parser("list-users", help="list users")
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)

    role = sub.add_parser("set-role", help="change a user's role")
    role.add_argument("--email", required=True)
    role.add_argument("--role", required=True, choices=ROLES)

    active = sub.add_parser("set-active", help="activate or deactivate a user")
    active.add_argument("--email", required=True)
    group = active.add_mutually_exclusive_group(required=True)
    group.add_argument("--active", dest="is_active", action="store_true")
    group.add_argument("--inactive", dest="is_active", action="store_false")
    active.set_defaults(is_active=None)

    reset = sub.add_parser("reset-password", help="set a user's password")
    reset.add_argument("--email", required=True)
    _add_password_flags(reset)

    return parser


def _add_password_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--password-stdin",
        action="store_true",
        help="read the password from the first line of stdin",
    )
    parser.add_argument(
        "--password-env",
        default="USER_PASSWORD",
        help="environment variable holding the password (default: USER_PASSWORD)",
    )


def _read_password(args: argparse.Namespace) -> str:
    if args.password_stdin:
        value = sys.stdin.readline()
        if not value:
            raise SystemExit("no password on stdin")
        return value.rstrip("\r\n")
    env_name = args.password_env
    if env_name and os.environ.get(env_name):
        return os.environ[env_name]
    if sys.stdin.isatty():
        return getpass.getpass("Password: ")
    raise SystemExit(
        f"no password provided: use --password-stdin or set {env_name or 'USER_PASSWORD'}"
    )


async def _find_user_by_email(email: str) -> User:
    async with get_session_factory()() as session:
        user = await UserRepository(session).get_by_email(email)
    if user is None:
        raise UserNotFoundError(f"user {email.strip().lower()} not found")
    return user


async def _run(args: argparse.Namespace) -> int:
    service = AuthService()
    if args.command == "create-user":
        user = await service.create_user(
            email=args.email,
            password=_read_password(args),
            role=args.role,
            actor="cli",
        )
        print(f"created {user.email} ({user.role}) id={user.id}")
        return 0

    if args.command == "list-users":
        users, total = await service.list_users(limit=args.limit, offset=args.offset)
        for user in users:
            state = "active" if user.is_active else "inactive"
            print(f"{user.id}  {user.email:<40}  {user.role:<10}  {state}")
        print(f"{total} user(s)")
        return 0

    if args.command == "set-role":
        target = await _find_user_by_email(args.email)
        user = await service.update_user(
            target.id, role=args.role, actor="cli"
        )
        print(f"{user.email} is now {user.role}")
        return 0

    if args.command == "set-active":
        target = await _find_user_by_email(args.email)
        user = await service.update_user(
            target.id, is_active=args.is_active, actor="cli"
        )
        print(f"{user.email} is now {'active' if user.is_active else 'inactive'}")
        return 0

    if args.command == "reset-password":
        target = await _find_user_by_email(args.email)
        await service.reset_password(
            target.id, password=_read_password(args), actor="cli"
        )
        print(f"password updated for {target.email}")
        return 0

    raise SystemExit(f"unknown command {args.command!r}")


async def _main(args: argparse.Namespace) -> int:
    """Run one command with the engine created and disposed on the same loop.

    asyncpg connections are bound to the loop that created them, so the engine
    must not be initialized before ``asyncio.run`` or disposed in a second loop.
    """
    init_engine()
    try:
        return await _run(args)
    finally:
        await dispose_engine()


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if sys.platform == "win32":
        # asyncpg cannot use the default ProactorEventLoop (mirrors conftest).
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    get_settings()  # surface configuration errors before touching the database
    try:
        return asyncio.run(_main(args))
    except (UserConflictError, UserNotFoundError, LastAdminProtectionError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except PasswordPolicyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
