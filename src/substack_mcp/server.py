"""MCP server exposing Substack reading tools to Claude over stdio."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import client
from .session import Session


mcp = FastMCP("substack")


def _require_session() -> Session:
    session = Session.load()
    if session is None:
        raise client.AuthRequired(
            "No saved Substack session. Run `substack-mcp login` in a terminal "
            "to authenticate, then restart the MCP server."
        )
    return session


@mcp.tool()
def whoami() -> dict[str, Any]:
    """Return the currently authenticated Substack user (if any)."""
    return client.whoami(_require_session())


@mcp.tool()
def list_subscriptions() -> list[dict[str, Any]]:
    """List the publications the authenticated user subscribes to.

    Includes both free and paid subscriptions. Use the `hostname` or `url`
    of an entry as the `publication` argument for other tools.
    """
    return [asdict(p) for p in client.list_subscriptions(_require_session())]


@mcp.tool()
def list_recent_posts(limit: int = 25) -> list[dict[str, Any]]:
    """Recent posts from across your Substack subscriptions (your inbox feed).

    Args:
        limit: Maximum number of posts to return (default 25).
    """
    return [asdict(p) for p in client.list_recent_posts(_require_session(), limit=limit)]


@mcp.tool()
def list_publication_posts(
    publication: str, limit: int = 12, offset: int = 0
) -> list[dict[str, Any]]:
    """List posts from a single publication's archive.

    Args:
        publication: Hostname (e.g. `astralcodexten.com`), subdomain
            (e.g. `astralcodexten`), or a full URL to the publication.
        limit: Maximum posts to return.
        offset: Pagination offset.
    """
    return [
        asdict(p)
        for p in client.list_publication_posts(
            _require_session(), publication, limit=limit, offset=offset
        )
    ]


@mcp.tool()
def search_posts(
    query: str, publication: str | None = None, limit: int = 12
) -> list[dict[str, Any]]:
    """Search for posts by keyword.

    Args:
        query: Search string.
        publication: Optional — restrict the search to a single publication
            (hostname, subdomain, or URL). Without it, searches Substack globally.
        limit: Maximum posts to return.
    """
    return [
        asdict(p)
        for p in client.search_posts(
            _require_session(), query, publication=publication, limit=limit
        )
    ]


@mcp.tool()
def get_post(url: str) -> dict[str, Any]:
    """Fetch the full text of a Substack post.

    For paid posts you subscribe to, this returns the full body using your
    saved session cookie. For paid posts you don't subscribe to, the body
    will be truncated to the public preview.

    Args:
        url: The post's canonical URL, e.g. `https://example.substack.com/p/my-post`.
    """
    return asdict(client.get_post(_require_session(), url))


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
