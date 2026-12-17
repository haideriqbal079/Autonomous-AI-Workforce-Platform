import logging

from app.core.logging import QueryTokenRedactionFilter


def test_uvicorn_request_logs_redact_websocket_query_tokens() -> None:
    record = logging.LogRecord(
        name="uvicorn.error",
        level=logging.INFO,
        pathname="server.py",
        lineno=1,
        msg='WebSocket /api/workflows/id/events?token=%s [accepted]',
        args=("header.payload.signature",),
        exc_info=None,
    )

    assert QueryTokenRedactionFilter().filter(record)
    formatted = record.getMessage()
    assert "header.payload.signature" not in formatted
    assert "token=[REDACTED]" in formatted
