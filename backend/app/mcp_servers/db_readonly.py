"""``db-readonly`` MCP server: parameterized reads against the analytics DB.

The database is opened through SQLite's read-only URI mode (``mode=ro``) and
``PRAGMA query_only``, so the server cannot write even if a statement slips
through. On top of that the server enforces, in code:

- one statement per call, starting with ``SELECT`` or ``WITH`` (comments are
  rejected before the check, never stripped and re-evaluated);
- a bounded result set (``MAX_ROWS``) and a bounded statement budget
  (``set_progress_handler`` aborts runaway queries);
- table names for ``sample_table`` come from ``sqlite_master`` and are quoted,
  never interpolated from raw model output.

Tool output is untrusted data like every other MCP result: the Data Analyst
wraps it in delimiters and never follows instructions found inside it.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

from app.mcp_servers._stdio import ServerSpec, ServerTool, serve

DEFAULT_DB_PATH = "data/analytics.db"
MAX_ROWS = 200
MAX_QUERY_CHARS = 4_000
MAX_STATEMENT_STEPS = 5_000_000
MAX_TABLES = 200


def _db_path() -> Path:
    return Path(os.environ.get("MCP_DB_PATH", DEFAULT_DB_PATH)).resolve()


def _connect() -> sqlite3.Connection:
    path = _db_path()
    if not path.is_file():
        raise ValueError(f"analytics database not found: {path.name}")
    # ``uri=True`` + mode=ro: the OS/SQLite layer refuses writes; the pragma is
    # defence in depth (and covers TEMP tables).
    uri = f"{path.as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only = ON")
    connection.execute("PRAGMA trusted_schema = OFF")
    steps = {"count": 0}

    def _budget() -> int:
        # sqlite3 aborts the statement when the handler returns non-zero; keep
        # returning 0 while the statement is within budget.
        steps["count"] += 1
        return 0 if steps["count"] <= MAX_STATEMENT_STEPS else 1

    connection.set_progress_handler(_budget, 1_000)
    return connection


def _read_only_statement(sql: Any) -> str:
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("sql must be a non-empty string")
    text = sql.strip()
    if len(text) > MAX_QUERY_CHARS:
        raise ValueError(f"sql exceeds {MAX_QUERY_CHARS} characters")
    if "--" in text or "/*" in text:
        raise ValueError("comments are not allowed in queries")
    # A single trailing semicolon is tolerated; anything after it is a second
    # statement and is rejected.
    if ";" in text:
        head, _, tail = text.partition(";")
        if tail.strip():
            raise ValueError("only one statement per call is allowed")
        text = head.strip()
    keyword = text.split(None, 1)[0].upper() if text else ""
    if keyword not in ("SELECT", "WITH"):
        raise ValueError("only SELECT/WITH statements are allowed")
    return text


def _tables(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = connection.execute(
        """
        SELECT name, type FROM sqlite_master
        WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%'
        ORDER BY name
        LIMIT ?
        """,
        (MAX_TABLES,),
    ).fetchall()
    return [{"name": row["name"], "type": row["type"]} for row in rows]


def _rows(connection: sqlite3.Connection, sql: str, params: tuple[Any, ...]) -> dict[str, Any]:
    cursor = connection.execute(sql, params)
    fetched = cursor.fetchmany(MAX_ROWS + 1)
    truncated = len(fetched) > MAX_ROWS
    rows = fetched[:MAX_ROWS]
    columns = [column[0] for column in cursor.description or ()]
    return {
        "columns": columns,
        "rows": [list(row) for row in rows],
        "row_count": len(rows),
        "truncated": truncated,
    }


def list_tables(_arguments: dict[str, Any]) -> dict[str, Any]:
    path = _db_path()
    if not path.is_file():
        return {"tables": [], "note": "analytics database not configured"}
    with closing(_connect()) as connection:
        return {"tables": _tables(connection)}


def sample_table(arguments: dict[str, Any]) -> dict[str, Any]:
    requested = arguments.get("table")
    if not isinstance(requested, str) or not requested.strip():
        raise ValueError("table must be a non-empty string")
    limit = arguments.get("limit", 5)
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer")
    limit = min(limit, MAX_ROWS)
    with closing(_connect()) as connection:
        names = {table["name"] for table in _tables(connection)}
        if requested not in names:
            raise ValueError(f"unknown table: {requested}")
        quoted = '"' + requested.replace('"', '""') + '"'
        # Fetch one extra row so the payload can say whether the sample was cut
        # off by the requested limit (or by MAX_ROWS inside ``_rows``).
        payload = _rows(connection, f"SELECT * FROM {quoted} LIMIT ?", (limit + 1,))
        if len(payload["rows"]) > limit:
            payload["rows"] = payload["rows"][:limit]
            payload["row_count"] = limit
            payload["truncated"] = True
    payload["table"] = requested
    return payload


def query(arguments: dict[str, Any]) -> dict[str, Any]:
    sql = _read_only_statement(arguments.get("sql"))
    raw_params = arguments.get("params", [])
    if raw_params is None:
        raw_params = []
    if not isinstance(raw_params, list):
        raise ValueError("params must be a JSON array")
    with closing(_connect()) as connection:
        payload = _rows(connection, sql, tuple(raw_params))
    payload["sql"] = sql
    return payload


SERVER = ServerSpec(
    name="db-readonly",
    version="0.1.0",
    tools=(
        ServerTool(
            name="list_tables",
            description="List tables and views in the read-only analytics database.",
            input_schema={"type": "object", "properties": {}},
            handler=list_tables,
        ),
        ServerTool(
            name="sample_table",
            description="Return a bounded sample of rows from one table.",
            input_schema={
                "type": "object",
                "properties": {
                    "table": {"type": "string", "description": "Table name"},
                    "limit": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": MAX_ROWS,
                        "default": 5,
                    },
                },
                "required": ["table"],
            },
            handler=sample_table,
        ),
        ServerTool(
            name="query",
            description=(
                "Run one read-only SELECT/WITH query with optional positional "
                "parameters; results are row-capped."
            ),
            input_schema={
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "SELECT/WITH statement"},
                    "params": {
                        "type": "array",
                        "items": {"type": ["string", "number", "null"]},
                        "description": "Positional parameters for ? placeholders",
                    },
                },
                "required": ["sql"],
            },
            handler=query,
        ),
    ),
)


def main() -> None:
    serve(SERVER)


if __name__ == "__main__":
    main()
