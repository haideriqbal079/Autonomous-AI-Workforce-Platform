import httpx
import pytest

from app.mcp_servers.web_search import (
    MAX_EXTRACT_CHARS,
    _parse_page_payload,
    fetch_page,
    wikipedia_title,
)


@pytest.mark.parametrize(
    "url,title",
    [
        ("https://en.wikipedia.org/wiki/Artificial_intelligence", "Artificial intelligence"),
        ("https://en.wikipedia.org/wiki/AI_(disambiguation)", "AI (disambiguation)"),
    ],
)
def test_wikipedia_title_accepts_canonical_article_urls(url: str, title: str) -> None:
    assert wikipedia_title(url) == title


@pytest.mark.parametrize(
    "url",
    [
        "http://en.wikipedia.org/wiki/Article",
        "https://en.wikipedia.org.evil.example/wiki/Article",
        "https://127.0.0.1/wiki/Article",
        "https://user@en.wikipedia.org/wiki/Article",
        "https://en.wikipedia.org/wiki/Article?redirect=https://evil.example",
        "https://en.wikipedia.org/wiki/%2F..%2Fprivate",
    ],
)
def test_wikipedia_title_rejects_noncanonical_or_unsafe_urls(url: str) -> None:
    with pytest.raises(ValueError):
        wikipedia_title(url)


def test_page_parser_returns_bounded_plain_text() -> None:
    text = "x" * (MAX_EXTRACT_CHARS + 10)
    result = _parse_page_payload(
        {"query": {"pages": {"42": {"title": "Example", "extract": text}}}},
        "Example",
    )
    assert result["title"] == "Example"
    assert result["content"] == "x" * MAX_EXTRACT_CHARS
    assert result["truncated"] is True


def test_page_parser_rejects_missing_pages() -> None:
    with pytest.raises(ValueError, match="not found"):
        _parse_page_payload({"query": {"pages": {"-1": {"missing": True}}}}, "Missing")


def test_fetch_page_uses_fixed_wikipedia_api_and_returns_text() -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"query": {"pages": {"42": {"title": "Example", "extract": "Plain text"}}}},
        )
    )

    result = fetch_page(
        {"url": "https://en.wikipedia.org/wiki/Example"},
        client_factory=lambda **kwargs: httpx.Client(transport=transport, **kwargs),
    )

    assert result["title"] == "Example"
    assert result["content"] == "Plain text"
    assert result["truncated"] is False


def test_fetch_page_surfaces_http_failures_as_tool_errors() -> None:
    transport = httpx.MockTransport(lambda _request: httpx.Response(503))
    with pytest.raises(RuntimeError, match="Wikipedia page fetch failed"):
        fetch_page(
            {"url": "https://en.wikipedia.org/wiki/Example"},
            client_factory=lambda **kwargs: httpx.Client(transport=transport, **kwargs),
        )
