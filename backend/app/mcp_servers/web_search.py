"""``web-search`` MCP server: query results and safe Wikipedia article text.

Uses the public Wikipedia search API so the first server needs no credentials
and returns stable, attributable URLs. The tool surface is deliberately tiny
(``search``); adding a provider is a server change, never an agent change.
Network access is confined to this child process.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, unquote, urlsplit

import httpx

from app.mcp_servers._stdio import ServerSpec, ServerTool, serve

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "autonomous-ai-workforce/0.1 (research tool)"
MAX_RESULTS = 10
MAX_PAGE_BYTES = 256_000
MAX_EXTRACT_CHARS = 40_000
_HTML_TAG = re.compile(r"<[^>]+>")


def search(arguments: dict[str, Any]) -> dict[str, Any]:
    query = str(arguments.get("query", "")).strip()
    if not query:
        raise ValueError("query must be a non-empty string")
    limit = int(arguments.get("limit", 5))
    if not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"limit must be between 1 and {MAX_RESULTS}")
    try:
        with httpx.Client(
            timeout=10.0, follow_redirects=True, headers={"User-Agent": USER_AGENT}
        ) as client:
            response = client.get(
                WIKIPEDIA_API,
                params={
                    "action": "query",
                    "list": "search",
                    "srsearch": query,
                    "srlimit": limit,
                    "srprop": "snippet",
                    "format": "json",
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Wikipedia search failed: {type(exc).__name__}") from None
    return _parse_search_payload(payload, query)


def fetch_page(
    arguments: dict[str, Any], *, client_factory: Callable[..., httpx.Client] = httpx.Client
) -> dict[str, Any]:
    """Fetch plain text for a Wikipedia article; arbitrary hosts are rejected."""
    url = arguments.get("url")
    if not isinstance(url, str):
        raise ValueError("url must be a Wikipedia article URL")
    title = wikipedia_title(url)
    try:
        with client_factory(
            timeout=10.0, follow_redirects=False, headers={"User-Agent": USER_AGENT}
        ) as client:
            with client.stream(
                "GET",
                WIKIPEDIA_API,
                params={
                    "action": "query",
                    "prop": "extracts",
                    "explaintext": 1,
                    "exsectionformat": "plain",
                    "redirects": 1,
                    "titles": title,
                    "format": "json",
                },
            ) as response:
                response.raise_for_status()
                if "application/json" not in response.headers.get("content-type", ""):
                    raise RuntimeError("Wikipedia returned an unexpected content type")
                chunks: list[bytes] = []
                byte_count = 0
                for chunk in response.iter_bytes():
                    byte_count += len(chunk)
                    if byte_count > MAX_PAGE_BYTES:
                        raise RuntimeError("Wikipedia page response exceeds the size limit")
                    chunks.append(chunk)
        payload = json.loads(b"".join(chunks))
    except httpx.HTTPError as exc:
        raise RuntimeError(f"Wikipedia page fetch failed: {type(exc).__name__}") from None
    return _parse_page_payload(payload, title)


def wikipedia_title(url: str) -> str:
    """Accept only canonical HTTPS article URLs on the fixed Wikipedia host."""
    if len(url) > 2048:
        raise ValueError("url exceeds the length limit")
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "en.wikipedia.org"
        or parsed.port not in (None, 443)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or not parsed.path.startswith("/wiki/")
    ):
        raise ValueError("only HTTPS Wikipedia article URLs are allowed")
    title = unquote(parsed.path[len("/wiki/") :]).replace("_", " ").strip()
    if not title or len(title) > 512 or "/" in title or title in {".", ".."}:
        raise ValueError("invalid Wikipedia article path")
    return title


def _parse_page_payload(payload: Any, title: str) -> dict[str, Any]:
    pages = payload.get("query", {}).get("pages", {}) if isinstance(payload, dict) else {}
    page: dict[str, Any] = next(iter(pages.values()), {}) if isinstance(pages, dict) else {}
    extract = page.get("extract", "") if isinstance(page, dict) else ""
    if not isinstance(extract, str) or not extract.strip():
        raise ValueError(f"Wikipedia article {title!r} was not found or has no text")
    return {
        "title": str(page.get("title", title)),
        "url": f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
        "content": extract[:MAX_EXTRACT_CHARS],
        "truncated": len(extract) > MAX_EXTRACT_CHARS,
    }


def _parse_search_payload(payload: Any, query: str) -> dict[str, Any]:
    """Normalize the provider response; malformed rows are skipped, not fatal."""
    rows = payload.get("query", {}).get("search", []) if isinstance(payload, dict) else []
    results: list[dict[str, str]] = []
    for row in rows if isinstance(rows, list) else []:
        title = str(row.get("title", "")).strip()
        if not title:
            continue
        snippet = html.unescape(_HTML_TAG.sub("", str(row.get("snippet", "")))).strip()
        results.append(
            {
                "title": title,
                "snippet": snippet,
                "url": f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
            }
        )
    return {"query": query, "results": results}


SERVER = ServerSpec(
    name="web-search",
    version="0.1.0",
    tools=(
        ServerTool(
            name="search",
            description="Search the web and return titles, snippets and URLs.",
            input_schema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query"},
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_RESULTS,
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
            handler=search,
        ),
        ServerTool(
            name="fetch",
            description=(
                "Fetch bounded plain text for a Wikipedia article returned by search. "
                "Only HTTPS en.wikipedia.org article URLs are accepted."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Canonical HTTPS Wikipedia article URL",
                    }
                },
                "required": ["url"],
            },
            handler=fetch_page,
        ),
    ),
)


def main() -> None:
    serve(SERVER)


if __name__ == "__main__":
    main()
