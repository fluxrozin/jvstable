"""data_division monotonic merge ヘルパーの単体テスト."""

from __future__ import annotations

import pytest

from jvstable.loaders.data_division import (
    data_division_rank,
    merge_data_division,
    sql_merge_data_division,
    sql_race_entries_upsert_set_clause,
)


class TestDataDivisionRank:
    def test_jra_progression(self) -> None:
        """JRA 中央区分 1〜7 は昇順ランクである."""
        assert data_division_rank("1") < data_division_rank("2")
        assert data_division_rank("2") < data_division_rank("7")

    def test_unknown_returns_zero(self) -> None:
        """未知・NULL は 0 ランクである."""
        assert data_division_rank(None) == 0
        assert data_division_rank("X") == 0


class TestMergeDataDivision:
    def test_upgrade(self) -> None:
        """低区分から高区分へは昇格する."""
        assert merge_data_division("2", "7") == "7"

    def test_downgrade_blocked(self) -> None:
        """高区分から低区分へのダウングレードは拒否する."""
        assert merge_data_division("7", "2") == "7"

    def test_same_rank_allows_update(self) -> None:
        """同 rank（訂正）は許可する."""
        assert merge_data_division("7", "7") == "7"

    def test_administrative_override(self) -> None:
        """中止・削除は常に反映する."""
        assert merge_data_division("7", "9") == "9"
        assert merge_data_division("7", "0") == "0"

    @pytest.mark.parametrize(
        ("existing", "incoming", "expected"),
        [
            (None, "2", "2"),
            ("3", None, "3"),
        ],
    )
    def test_null_handling(
        self, existing: str | None, incoming: str | None, expected: str | None
    ) -> None:
        """NULL 片方のみの場合は非 NULL を採用する."""
        assert merge_data_division(existing, incoming) == expected


class TestSqlFragments:
    def test_merge_sql_contains_rank_case(self) -> None:
        """生成 SQL に rank CASE と monotonic 条件が含まれる."""
        sql = sql_merge_data_division("races")
        assert "WHEN '7' THEN 7" in sql
        assert "WHEN EXCLUDED.data_division IN ('0', '9')" in sql
        assert "ELSE races.data_division" in sql

    def test_upsert_set_clause_uses_merge(self) -> None:
        """race_entries UPSERT SET に merge 式が使われる."""
        clause = sql_race_entries_upsert_set_clause("race_entries")
        assert "data_division = CASE" in clause
        assert "post_final_position = CASE" in clause
