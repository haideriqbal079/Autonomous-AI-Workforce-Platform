"""Dataset upload validation: names, CSV shape and limits (no database)."""

from __future__ import annotations

import pytest

from app.services.datasets import (
    DatasetValidationError,
    _clean_filename,
    _csv_stats,
)

pytestmark = pytest.mark.unit


class TestFilename:
    def test_accepts_plain_csv_names(self) -> None:
        assert _clean_filename(" sales-2026.csv ") == "sales-2026.csv"

    @pytest.mark.parametrize(
        "name",
        [
            "",
            "   ",
            "data.txt",
            "data.csv.bak",
            "../data.csv",
            "sub/data.csv",
            "sub\\data.csv",
            ".",
            "..",
            "x" * 253 + ".csv",
        ],
    )
    def test_rejects_unsafe_or_unsupported_names(self, name: str) -> None:
        with pytest.raises(DatasetValidationError):
            _clean_filename(name)


class TestCsvStats:
    def test_counts_rows_and_columns(self) -> None:
        assert _csv_stats("region,revenue\nnorth,30\nsouth,10\n") == (2, 2)

    def test_skips_blank_rows(self) -> None:
        assert _csv_stats("a,b\n1,2\n,\n\n3,4\n") == (2, 2)

    def test_quoted_newlines_do_not_inflate_rows(self) -> None:
        assert _csv_stats('name,note\n"multi\nline",ok\n') == (1, 2)

    def test_rejects_missing_header(self) -> None:
        with pytest.raises(DatasetValidationError, match="header"):
            _csv_stats("")

    def test_rejects_ragged_rows(self) -> None:
        with pytest.raises(DatasetValidationError, match="same number of columns"):
            _csv_stats("a,b\n1,2\n3\n")
