"""``web-search`` MCP server: query → result snippets + canonical URLs.

Uses the public Wikipedia search API so the first server needs no credentials
and returns stable, attributable URLs. The tool surface is deliberately tiny
(``search``); adding a provider is a server change, never an agent change.
Network access is confined to this child process.
"""

from __future__ import annotations

import html
import re
from typing import Any
from urllib.parse import quote

import httpx

from app.mcp_servers._stdio import ServerSpec, ServerTool, serve

WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
USER_AGENT = "autonomous-ai-workforce/0.1 (research tool)"
MAX_RESULTS = 10
_HTML_TAG = re.compile(r"<[^>]+>")


def search(arguments: dict[str, Any]) -> dict[str, Any]:
    query = str(arguments.get("query", "")).strip()
    if not query:
        raise ValueError("query must be a non-empty string")
    limit = int(arguments.get("limit", 5))
    if not 1 <= limit <= MAX_RESULTS:
        raise ValueError(f"limit must be between 1 and {MAX_RESULTS}")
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
    return _parse_search_payload(payload, query)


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
    ),
)


def main() -> None:
    serve(SERVER)


if __name__ == "__main__":
    main()
