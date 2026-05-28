"""Persistent storage for the Substack session cookie."""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path


SESSION_FILE = "session.json"
COOKIE_NAME = "substack.sid"


def session_path() -> Path:
    base = os.environ.get("SUBSTACK_MCP_CONFIG_DIR")
    if base:
        return Path(base).expanduser() / SESSION_FILE
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return root / "substack-mcp" / SESSION_FILE


@dataclass
class Session:
    cookie: str
    email: str | None = None

    @classmethod
    def load(cls) -> "Session | None":
        path = session_path()
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text())
        except (OSError, json.JSONDecodeError):
            return None
        cookie = data.get("cookie")
        if not cookie:
            return None
        return cls(cookie=cookie, email=data.get("email"))

    def save(self) -> Path:
        path = session_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2))
        try:
            path.chmod(0o600)
        except OSError:
            pass
        return path


def clear() -> bool:
    path = session_path()
    if path.exists():
        path.unlink()
        return True
    return False
