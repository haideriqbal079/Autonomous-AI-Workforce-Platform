"""The in-repo ``db-readonly`` MCP server: read-only guarantees and caps."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from app.mcp_servers import db_readonly

pytestmark = pytest.mark.unit


@pytest.fixture
def analytics_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "analytics.db"
    connection = sqlite3.connect(path)
    connection.execute("CREATE TABLE sales (region TEXT, revenue REAL)")
    connection.executemany(
        "INSERT INTO sales VALUES (?, ?)",
        [(f"r{index}", float(index)) for index in range(205)],
    )
    connection.execute("CREATE VIEW high AS SELECT * FROM sales WHERE revenue > 100")
    connection.commit()
    connection.close()
    monkeypatch.setenv("MCP_DB_PATH", str(path))
    return path


def test_list_tables_includes_tables_and_views(analytics_db: Path) -> None:
    payload = db_readonly.list_tables({})
    assert payload["tables"] == [
        {"name": "high", "type": "view"},
        {"name": "sales", "type": "table"},
    ]


def test_list_tables_without_database_is_not_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_DB_PATH", str(tmp_path / "missing.db"))
    assert db_readonly.list_tables({}) == {
        "tables": [],
        "note": "analytics database not configured",
    }


def test_sample_table_is_bounded_and_quoted(analytics_db: Path) -> None:
    payload = db_readonly.sample_table({"table": "sales", "limit": 3})
    assert payload["table"] == "sales"
    assert payload["row_count"] == 3
    # The table has more rows, so the sample really was truncated.
    assert payload["truncated"] is True
    assert payload["columns"] == ["region", "revenue"]
    assert payload["rows"][0] == ["r0", 0.0]


def test_sample_table_caps_the_requested_limit(analytics_db: Path) -> None:
    payload = db_readonly.sample_table({"table": "sales", "limit": 10_000})
    assert payload["row_count"] == db_readonly.MAX_ROWS
    assert payload["truncated"] is True


def test_sample_table_rejects_unknown_tables(analytics_db: Path) -> None:
    with pytest.raises(ValueError, match="unknown table"):
        db_readonly.sample_table({"table": "sqlite_master"})


def test_query_supports_parameters_and_ctes(analytics_db: Path) -> None:
    payload = db_readonly.query(
        {
            "sql": "WITH totals AS (SELECT region, revenue FROM sales WHERE revenue >= ?) "
            "SELECT region FROM totals ORDER BY revenue",
            "params": [200],
        }
    )
    assert payload["columns"] == ["region"]
    assert payload["rows"][0][0] == "r200"
    assert payload["row_count"] == 5
    assert payload["truncated"] is False


def test_query_tolerates_one_trailing_semicolon(analytics_db: Path) -> None:
    payload = db_readonly.query({"sql": "SELECT COUNT(*) AS n FROM sales;"})
    assert payload["rows"] == [[205]]


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM sales",
        "UPDATE sales SET revenue = 0",
        "INSERT INTO sales VALUES ('x', 1)",
        "PRAGMA writable_schema = ON",
        "SELECT 1; DELETE FROM sales",
        "SELECT 1 -- trailing comment",
        "SELECT /* block */ 1",
        "SELECT " + "1" * 5_000,
        "",
    ],
)
def test_query_rejects_writes_comments_multi_statements_and_oversize(
    analytics_db: Path, sql: str
) -> None:
    with pytest.raises(ValueError):
        db_readonly.query({"sql": sql})


def test_query_budget_aborts_runaway_statements(
    analytics_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The progress handler's return value is inverted from the C API's "continue"
    # flag: non-zero aborts. A zero budget must stop the very first checkpoint.
    monkeypatch.setattr(db_readonly, "MAX_STATEMENT_STEPS", 0)
    with pytest.raises(sqlite3.OperationalError, match="interrupted"):
        db_readonly.query({"sql": "SELECT * FROM sales"})


def test_query_requires_a_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_DB_PATH", str(tmp_path / "missing.db"))
    with pytest.raises(ValueError, match="not found"):
        db_readonly.query({"sql": "SELECT 1"})
