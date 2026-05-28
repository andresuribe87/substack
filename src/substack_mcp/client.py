"""HTTP client for Substack's private web API.

These endpoints are not officially documented; they are the same ones the
substack.com web app uses. They can change without notice.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from .session import COOKIE_NAME, Session


USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=10.0)


class SubstackError(RuntimeError):
    """Raised when a Substack request fails in a user-actionable way."""


class AuthRequired(SubstackError):
    """Raised when a request needs a logged-in session but none is configured."""


@dataclass
class Publication:
    id: int | None
    name: str
    hostname: str
    subdomain: str | None
    url: str


@dataclass
class PostSummary:
    id: int | None
    title: str
    subtitle: str | None
    publication: str | None
    url: str
    slug: str | None
    published_at: str | None
    is_paid: bool
    audience: str | None


@dataclass
class Post:
    id: int | None
    title: str
    subtitle: str | None
    publication: str | None
    url: str
    slug: str | None
    published_at: str | None
    is_paid: bool
    audience: str | None
    body_text: str
    body_html: str
    truncated: bool


def _client(session: Session | None, *, base_url: str | None = None) -> httpx.Client:
    cookies = {}
    if session:
        cookies[COOKIE_NAME] = session.cookie
    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/plain, */*",
    }
    return httpx.Client(
        base_url=base_url or "https://substack.com",
        cookies=cookies,
        headers=headers,
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
    )


def _check(response: httpx.Response) -> Any:
    if response.status_code in (401, 403):
        raise AuthRequired(
            f"Substack returned {response.status_code} for {response.request.url}. "
            "Your session cookie is missing or expired — re-run `substack-mcp login`."
        )
    if response.status_code >= 400:
        snippet = response.text[:200].replace("\n", " ")
        raise SubstackError(
            f"Substack request failed: {response.status_code} {response.request.url} — {snippet}"
        )
    ctype = response.headers.get("content-type", "")
    if "application/json" not in ctype:
        snippet = response.text[:200].replace("\n", " ")
        raise SubstackError(
            f"Expected JSON from {response.request.url}, got {ctype!r}: {snippet}"
        )
    return response.json()


# ---- Auth -----------------------------------------------------------------


def request_magic_link(email: str) -> None:
    """Ask Substack to email a magic sign-in link."""
    with _client(None) as http:
        resp = http.post(
            "/api/v1/email-login",
            json={"email": email, "captcha_response": None, "for_pub": None, "redirect": "/"},
        )
        if resp.status_code >= 400:
            snippet = resp.text[:200].replace("\n", " ")
            raise SubstackError(
                f"email-login failed: {resp.status_code} — {snippet}. "
                "Substack may have changed the endpoint, or the email isn't recognized."
            )


def consume_magic_link(magic_link_url: str) -> str:
    """Follow a magic-link URL and return the resulting `substack.sid` cookie."""
    parsed = urlparse(magic_link_url)
    if not parsed.scheme or "substack.com" not in (parsed.hostname or ""):
        raise SubstackError(
            f"That doesn't look like a Substack magic link: {magic_link_url!r}"
        )
    with httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=DEFAULT_TIMEOUT,
        follow_redirects=True,
    ) as http:
        resp = http.get(magic_link_url)
        if resp.status_code >= 400:
            raise SubstackError(
                f"Magic link returned {resp.status_code}. "
                "It may have expired or already been used."
            )
        cookie = resp.cookies.get(COOKIE_NAME)
        if not cookie:
            # The cookie may have been set on a redirect hop; httpx merges those
            # into resp.cookies. If still empty, log what we did see.
            seen = sorted(c.name for c in resp.cookies.jar)
            raise SubstackError(
                "Magic link did not yield a substack.sid cookie. "
                f"Cookies seen: {seen!r}"
            )
        return cookie


def whoami(session: Session) -> dict[str, Any]:
    with _client(session) as http:
        resp = http.get("/api/v1/me")
        return _check(resp)


# ---- Subscriptions & feed -------------------------------------------------


def list_subscriptions(session: Session) -> list[Publication]:
    with _client(session) as http:
        data = _check(http.get("/api/v1/subscriptions"))
    pubs: list[Publication] = []
    # The endpoint historically returns either a list or {"subscriptions": [...]}.
    raw = data if isinstance(data, list) else data.get("subscriptions", [])
    for item in raw:
        pub = item.get("publication") if isinstance(item, dict) else None
        pub = pub or item
        if not isinstance(pub, dict):
            continue
        hostname = pub.get("hostname") or pub.get("custom_domain") or ""
        subdomain = pub.get("subdomain")
        if not hostname and subdomain:
            hostname = f"{subdomain}.substack.com"
        if not hostname:
            continue
        pubs.append(
            Publication(
                id=pub.get("id"),
                name=pub.get("name") or pub.get("publication_name") or hostname,
                hostname=hostname,
                subdomain=subdomain,
                url=f"https://{hostname}",
            )
        )
    return pubs


def list_recent_posts(session: Session, limit: int = 25) -> list[PostSummary]:
    """Recent posts across the user's subscriptions (the 'inbox' feed)."""
    with _client(session) as http:
        # Substack has used a few variants here; try the most stable one first.
        data: Any = None
        last_err: Exception | None = None
        for path in (
            f"/api/v1/reader/posts?type=newsletter&limit={limit}&offset=0",
            f"/api/v1/inbox?limit={limit}&offset=0",
            f"/api/v1/reader/posts?limit={limit}&offset=0",
        ):
            try:
                data = _check(http.get(path))
                break
            except AuthRequired:
                raise
            except SubstackError as exc:
                last_err = exc
                continue
        if data is None:
            raise last_err or SubstackError("No reader feed endpoint responded.")
    posts_raw = data.get("posts") if isinstance(data, dict) else data
    if not isinstance(posts_raw, list):
        return []
    return [_summary_from_dict(p) for p in posts_raw if isinstance(p, dict)]


def list_publication_posts(
    session: Session | None,
    publication: str,
    limit: int = 12,
    offset: int = 0,
) -> list[PostSummary]:
    hostname = _resolve_hostname(publication)
    with _client(session, base_url=f"https://{hostname}") as http:
        data = _check(
            http.get(f"/api/v1/archive?sort=new&search=&offset={offset}&limit={limit}")
        )
    posts = data if isinstance(data, list) else data.get("posts", [])
    return [_summary_from_dict(p, publication_hint=hostname) for p in posts]


def search_posts(
    session: Session | None,
    query: str,
    publication: str | None = None,
    limit: int = 12,
) -> list[PostSummary]:
    if publication:
        hostname = _resolve_hostname(publication)
        with _client(session, base_url=f"https://{hostname}") as http:
            data = _check(
                http.get(
                    f"/api/v1/archive?sort=new&search={query}&offset=0&limit={limit}"
                )
            )
        posts = data if isinstance(data, list) else data.get("posts", [])
        return [_summary_from_dict(p, publication_hint=hostname) for p in posts]

    # Global search across Substack.
    with _client(session) as http:
        data = _check(
            http.get(f"/api/v1/search/posts?query={query}&limit={limit}&offset=0")
        )
    posts = data.get("posts", []) if isinstance(data, dict) else data
    return [_summary_from_dict(p) for p in posts]


# ---- Single post ----------------------------------------------------------


def get_post(session: Session | None, url: str) -> Post:
    hostname, slug = _parse_post_url(url)
    with _client(session, base_url=f"https://{hostname}") as http:
        data = _check(http.get(f"/api/v1/posts/{slug}"))
    post = data.get("post") if isinstance(data, dict) and "post" in data else data
    if not isinstance(post, dict):
        raise SubstackError(f"Unexpected payload for {url!r}")
    summary = _summary_from_dict(post, publication_hint=hostname)
    body_html = post.get("body_html") or ""
    truncated = bool(post.get("audience") == "only_paid" and not body_html)
    if not body_html and post.get("body"):
        body_html = post["body"]
    body_text = _html_to_text(body_html)
    return Post(
        id=summary.id,
        title=summary.title,
        subtitle=summary.subtitle,
        publication=summary.publication,
        url=summary.url,
        slug=summary.slug,
        published_at=summary.published_at,
        is_paid=summary.is_paid,
        audience=summary.audience,
        body_text=body_text,
        body_html=body_html,
        truncated=truncated,
    )


# ---- Helpers --------------------------------------------------------------


_SLUG_RE = re.compile(r"^/p/([^/?#]+)")


def _parse_post_url(url: str) -> tuple[str, str]:
    parsed = urlparse(url)
    if not parsed.hostname:
        raise SubstackError(f"Invalid post URL: {url!r}")
    match = _SLUG_RE.match(parsed.path or "")
    if not match:
        raise SubstackError(
            f"URL does not look like a Substack post (expected `/p/<slug>`): {url!r}"
        )
    return parsed.hostname, match.group(1)


def _resolve_hostname(publication: str) -> str:
    if "://" in publication:
        host = urlparse(publication).hostname
        if host:
            return host
    if "." in publication:
        return publication
    return f"{publication}.substack.com"


def _summary_from_dict(p: dict[str, Any], publication_hint: str | None = None) -> PostSummary:
    canonical = p.get("canonical_url") or p.get("url") or ""
    pub = p.get("publication") if isinstance(p.get("publication"), dict) else None
    pub_name = (pub or {}).get("name") if pub else p.get("publication_name")
    if not canonical:
        slug = p.get("slug")
        host = (pub or {}).get("hostname") or publication_hint
        if slug and host:
            canonical = f"https://{host}/p/{slug}"
    audience = p.get("audience")
    return PostSummary(
        id=p.get("id"),
        title=p.get("title") or "(untitled)",
        subtitle=p.get("subtitle"),
        publication=pub_name or publication_hint,
        url=canonical,
        slug=p.get("slug"),
        published_at=p.get("post_date") or p.get("published_at"),
        is_paid=audience in ("only_paid", "founding") or bool(p.get("is_subscribers_only")),
        audience=audience,
    )


_BLOCK_TAGS = {
    "p", "div", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
    "blockquote", "pre", "tr", "section", "article", "figure", "figcaption", "hr",
}


def _html_to_text(html: str) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    # Insert a newline before each block-level tag so block boundaries survive
    # the get_text() flatten, but inline tags don't introduce line breaks.
    for tag in soup.find_all(_BLOCK_TAGS):
        tag.insert_before("\n")
    text = soup.get_text()
    # Collapse intra-line whitespace, then collapse blank-line runs.
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    cleaned: list[str] = []
    blank = 0
    for line in lines:
        if line:
            cleaned.append(line)
            blank = 0
        else:
            blank += 1
            if blank <= 1:
                cleaned.append("")
    return "\n".join(cleaned).strip()
