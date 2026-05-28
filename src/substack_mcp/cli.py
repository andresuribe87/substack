"""Command-line entrypoint for substack-mcp."""

from __future__ import annotations

import argparse
import getpass
import sys

from . import client, session as session_mod
from .session import Session


def _cmd_login(args: argparse.Namespace) -> int:
    email = args.email or input("Substack email: ").strip()
    if not email:
        print("No email provided.", file=sys.stderr)
        return 2

    print(f"Requesting magic link for {email}...")
    try:
        client.request_magic_link(email)
    except client.SubstackError as exc:
        print(f"Failed to request magic link: {exc}", file=sys.stderr)
        return 1

    print(
        "\nCheck your inbox for an email from Substack with a sign-in link.\n"
        "Right-click → 'Copy link address' (don't click it), then paste the\n"
        "URL below and press Enter.\n"
    )
    magic_link = getpass.getpass("Magic link URL (hidden): ").strip() if args.hidden else input("Magic link URL: ").strip()
    if not magic_link:
        print("No magic link provided.", file=sys.stderr)
        return 2

    try:
        cookie = client.consume_magic_link(magic_link)
    except client.SubstackError as exc:
        print(f"Failed to consume magic link: {exc}", file=sys.stderr)
        return 1

    sess = Session(cookie=cookie, email=email)
    path = sess.save()
    print(f"\nSaved session cookie to {path}")

    try:
        me = client.whoami(sess)
    except client.SubstackError as exc:
        print(
            f"Warning: session saved but `/api/v1/me` failed: {exc}",
            file=sys.stderr,
        )
        return 0
    name = me.get("name") or me.get("user", {}).get("name") if isinstance(me, dict) else None
    print(f"Signed in{f' as {name}' if name else ''}.")
    return 0


def _cmd_logout(_: argparse.Namespace) -> int:
    if session_mod.clear():
        print("Cleared saved session.")
        return 0
    print("No saved session to clear.")
    return 0


def _cmd_whoami(_: argparse.Namespace) -> int:
    sess = Session.load()
    if not sess:
        print("No saved session. Run `substack-mcp login`.", file=sys.stderr)
        return 1
    try:
        me = client.whoami(sess)
    except client.SubstackError as exc:
        print(f"whoami failed: {exc}", file=sys.stderr)
        return 1
    import json

    print(json.dumps(me, indent=2))
    return 0


def _cmd_serve(_: argparse.Namespace) -> int:
    from .server import main as serve_main

    serve_main()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="substack-mcp",
        description="Local MCP connector for reading your Substack subscriptions.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_login = sub.add_parser("login", help="Interactively authenticate via magic link.")
    p_login.add_argument("--email", help="Email address to send the magic link to.")
    p_login.add_argument(
        "--hidden",
        action="store_true",
        help="Read the magic link from a hidden prompt (does not echo).",
    )
    p_login.set_defaults(func=_cmd_login)

    p_logout = sub.add_parser("logout", help="Forget the saved session cookie.")
    p_logout.set_defaults(func=_cmd_logout)

    p_who = sub.add_parser("whoami", help="Print the current Substack identity.")
    p_who.set_defaults(func=_cmd_whoami)

    p_serve = sub.add_parser("serve", help="Run the MCP server over stdio.")
    p_serve.set_defaults(func=_cmd_serve)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
