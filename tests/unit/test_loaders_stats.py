"""loaders.stats の単体テスト.

race_entry_stats テーブルへの CK レコード UPSERT 処理をテストする。
"""

from __future__ import annotations

import json
from datetime import date
from unittest.mock import MagicMock


from jvstable.loaders.stats import (
    _ALL_DATA_COLUMNS,
    _COPY_UPSERT_SQL,
    _FK_FILTER_SQL,
    _JSONB_COLUMNS,
    _SCALAR_COLUMNS,
    _STAGING_DDL,
    _UPSERT_SQL,
    _VARCHAR_COLUMNS,
    _escape_copy_val,
    _jsonb,
    _normalize_row,
    _race_date_from_parsed,
    _upsert_copy,
    _upsert_text,
    upsert_race_entry_stats,
    upsert_race_entry_stats_batch,
)


# ------------------------------------------------------------------
# テスト用ヘルパー
# ------------------------------------------------------------------


def _make_race_id_dict(
    *,
    year: str = "2025",
    month_day: str = "0601",
    jyo_cd: str = "05",
    kaiji: str = "3",
    nichiji: str = "2",
    race_num: str = "11",
) -> dict[str, str]:
    """テスト用の race_id 辞書を作成する."""
    return {
        "year": year,
        "month_day": month_day,
        "jyo_cd": jyo_cd,
        "kaiji": kaiji,
        "nichiji": nichiji,
        "race_num": race_num,
    }


def _make_parsed(
    *,
    race_id_dict: dict[str, str] | None = None,
    horse_cd: str = "2021104567",
    jockey_cd: str = "01234",
    trainer_cd: str = "01111",
    owner_cd: str = "012345",
    breeder_cd: str = "99999",
    horse_prize_flat: int = 5000,
) -> dict:
    """テスト用の最小限パース済み CK レコードを作成する."""
    if race_id_dict is None:
        race_id_dict = _make_race_id_dict()
    return {
        "race_id": race_id_dict,
        "horse_cd": horse_cd,
        "jockey_cd": jockey_cd,
        "trainer_cd": trainer_cd,
        "owner_cd": owner_cd,
        "breeder_cd": breeder_cd,
        "horse_prize_flat": horse_prize_flat,
        "horse_finish_total": [10, 5, 3, 2],
    }


def _make_mock_conn(*, fk_skipped: int = 0, inserted: int = 1) -> MagicMock:
    """_upsert_copy 用のモック Connection を作成する.

    copy_expert 対応のドライバを模倣する。
    """
    conn = MagicMock()

    # conn.execute() の戻り値を呼び出し順に制御
    # 1: DDL, 2: TRUNCATE, 3: FK filter DELETE, 4: INSERT ON CONFLICT
    fk_result = MagicMock()
    fk_result.rowcount = fk_skipped
    insert_result = MagicMock()
    insert_result.rowcount = inserted
    conn.execute.side_effect = [
        None,  # CREATE TEMP TABLE
        None,  # TRUNCATE
        fk_result,  # DELETE (FK filter)
        insert_result,  # INSERT ON CONFLICT
    ]

    # psycopg2 互換のモック
    raw_cur = MagicMock()
    raw_cur.copy_expert = MagicMock()
    raw_conn = MagicMock()
    raw_conn.cursor.return_value = raw_cur
    conn.connection.dbapi_connection = raw_conn

    return conn


# ------------------------------------------------------------------
# _race_date_from_parsed
# ------------------------------------------------------------------


class TestRaceDateFromParsed:
    """_race_date_from_parsed のテスト."""

    def test_valid_date(self) -> None:
        """正常な日付を返す."""
        parsed = {"race_id": {"year": "2025", "month_day": "0601"}}
        assert _race_date_from_parsed(parsed) == date(2025, 6, 1)

    def test_leap_year(self) -> None:
        """閏年の日付を正しく処理する."""
        parsed = {"race_id": {"year": "2024", "month_day": "0229"}}
        assert _race_date_from_parsed(parsed) == date(2024, 2, 29)

    def test_none_when_no_race_id(self) -> None:
        """race_id が無い場合は None を返す."""
        assert _race_date_from_parsed({}) is None
        assert _race_date_from_parsed({"race_id": None}) is None

    def test_none_when_missing_year(self) -> None:
        """year が欠けている場合は None を返す."""
        parsed = {"race_id": {"month_day": "0601"}}
        assert _race_date_from_parsed(parsed) is None

    def test_none_when_missing_month_day(self) -> None:
        """month_day が欠けている場合は None を返す."""
        parsed = {"race_id": {"year": "2025"}}
        assert _race_date_from_parsed(parsed) is None

    def test_none_when_year_wrong_length(self) -> None:
        """year が 4 桁でない場合は None を返す."""
        parsed = {"race_id": {"year": "25", "month_day": "0601"}}
        assert _race_date_from_parsed(parsed) is None

    def test_none_when_month_day_wrong_length(self) -> None:
        """month_day が 4 桁でない場合は None を返す."""
        parsed = {"race_id": {"year": "2025", "month_day": "601"}}
        assert _race_date_from_parsed(parsed) is None

    def test_none_when_invalid_date(self) -> None:
        """不正な日付（例: 2月30日）は None を返す."""
        parsed = {"race_id": {"year": "2025", "month_day": "0230"}}
        assert _race_date_from_parsed(parsed) is None

    def test_none_when_month_day_is_zero(self) -> None:
        """month_day が 0000 の場合は None を返す."""
        parsed = {"race_id": {"year": "2025", "month_day": "0000"}}
        assert _race_date_from_parsed(parsed) is None

    def test_none_when_empty_year(self) -> None:
        """year が空文字の場合は None を返す."""
        parsed = {"race_id": {"year": "", "month_day": "0601"}}
        assert _race_date_from_parsed(parsed) is None


# ------------------------------------------------------------------
# _jsonb
# ------------------------------------------------------------------


class TestJsonb:
    """_jsonb のテスト."""

    def test_none_returns_none(self) -> None:
        """None は None を返す."""
        assert _jsonb(None) is None

    def test_list_returns_json_string(self) -> None:
        """リストは JSON 文字列を返す."""
        result = _jsonb([10, 5, 3, 2])
        assert result == "[10,5,3,2]"

    def test_empty_list(self) -> None:
        """空リストは "[]" を返す."""
        assert _jsonb([]) == "[]"

    def test_nested_list(self) -> None:
        """ネストされたリストもシリアライズされる."""
        result = _jsonb([[1, 2], [3, 4]])
        assert result is not None
        parsed = json.loads(result)
        assert parsed == [[1, 2], [3, 4]]

    def test_dict_value(self) -> None:
        """辞書も JSON 文字列に変換される."""
        result = _jsonb({"key": "value"})
        assert result is not None
        assert json.loads(result) == {"key": "value"}


# ------------------------------------------------------------------
# _normalize_row
# ------------------------------------------------------------------


class TestNormalizeRow:
    """_normalize_row のテスト."""

    def test_valid_record(self) -> None:
        """正常なレコードを正規化する."""
        parsed = _make_parsed()
        row = _normalize_row(parsed)
        assert row is not None
        assert row["race_id"] == "202506010511"
        assert row["horse_cd"] == "2021104567"
        assert row["race_date"] == date(2025, 6, 1)

    def test_none_when_no_race_id(self) -> None:
        """race_id が無い場合は None を返す."""
        parsed = _make_parsed()
        parsed["race_id"] = None
        assert _normalize_row(parsed) is None

    def test_none_when_empty_race_id(self) -> None:
        """race_id が空辞書の場合は None を返す."""
        parsed = _make_parsed()
        parsed["race_id"] = {}
        assert _normalize_row(parsed) is None

    def test_none_when_no_horse_cd(self) -> None:
        """horse_cd が無い場合は None を返す."""
        parsed = _make_parsed(horse_cd="")
        assert _normalize_row(parsed) is None

    def test_none_when_horse_cd_is_none(self) -> None:
        """horse_cd が None の場合は None を返す."""
        parsed = _make_parsed()
        parsed["horse_cd"] = None
        assert _normalize_row(parsed) is None

    def test_none_when_invalid_date(self) -> None:
        """日付が不正な場合は None を返す."""
        parsed = _make_parsed(
            race_id_dict=_make_race_id_dict(month_day="1301"),
        )
        assert _normalize_row(parsed) is None

    def test_horse_cd_stripped(self) -> None:
        """horse_cd の前後空白を除去する."""
        parsed = _make_parsed(horse_cd=" 2021104567 ")
        row = _normalize_row(parsed)
        assert row is not None
        assert row["horse_cd"] == "2021104567"

    def test_scalar_columns_mapped(self) -> None:
        """スカラーカラムがマッピングされる."""
        parsed = _make_parsed(horse_prize_flat=5000)
        row = _normalize_row(parsed)
        assert row is not None
        assert row["horse_prize_flat"] == 5000

    def test_missing_scalar_columns_are_none(self) -> None:
        """存在しないスカラーカラムは None にマッピングされる."""
        parsed = _make_parsed()
        row = _normalize_row(parsed)
        assert row is not None
        # 明示的に設定していないスカラーカラムは None
        assert row["horse_prize_steeple"] is None

    def test_varchar_columns_stripped(self) -> None:
        """VARCHAR カラムの前後空白を除去する."""
        parsed = _make_parsed(jockey_cd=" 01234 ", trainer_cd=" 01111 ")
        row = _normalize_row(parsed)
        assert row is not None
        assert row["jockey_cd"] == "01234"
        assert row["trainer_cd"] == "01111"

    def test_varchar_none_stays_none(self) -> None:
        """VARCHAR カラムが None の場合は None のままになる."""
        parsed = _make_parsed()
        parsed["jockey_cd"] = None
        row = _normalize_row(parsed)
        assert row is not None
        assert row["jockey_cd"] is None

    def test_jsonb_columns_serialized(self) -> None:
        """JSONB カラムは JSON 文字列に変換される."""
        parsed = _make_parsed()
        parsed["horse_finish_total"] = [10, 5, 3, 2]
        row = _normalize_row(parsed)
        assert row is not None
        assert row["horse_finish_total"] == "[10,5,3,2]"

    def test_jsonb_columns_none_stays_none(self) -> None:
        """JSONB カラムが未設定の場合は None のまま."""
        parsed = _make_parsed()
        row = _normalize_row(parsed)
        assert row is not None
        # 設定していない JSONB カラム
        assert row["horse_finish_jra"] is None


# ------------------------------------------------------------------
# _escape_copy_val
# ------------------------------------------------------------------


class TestEscapeCopyVal:
    """_escape_copy_val のテスト."""

    def test_plain_text(self) -> None:
        """通常テキストはそのまま返す."""
        assert _escape_copy_val("hello") == "hello"

    def test_backslash(self) -> None:
        r"""バックスラッシュを \\\\  にエスケープする."""
        assert _escape_copy_val("a\\b") == "a\\\\b"

    def test_tab(self) -> None:
        """タブ文字を \\t にエスケープする."""
        assert _escape_copy_val("a\tb") == "a\\tb"

    def test_newline(self) -> None:
        """改行文字を \\n にエスケープする."""
        assert _escape_copy_val("a\nb") == "a\\nb"

    def test_carriage_return(self) -> None:
        """キャリッジリターンを \\r にエスケープする."""
        assert _escape_copy_val("a\rb") == "a\\rb"

    def test_combined_special_chars(self) -> None:
        """複数の特殊文字を一括でエスケープする."""
        result = _escape_copy_val("a\\\t\n\rb")
        assert result == "a\\\\\\t\\n\\rb"

    def test_empty_string(self) -> None:
        """空文字はそのまま返す."""
        assert _escape_copy_val("") == ""


# ------------------------------------------------------------------
# カラム定義・SQL 構造のテスト
# ------------------------------------------------------------------


class TestColumnDefinitions:
    """カラム定義の構造テスト."""

    def test_all_data_columns_starts_with_pk(self) -> None:
        """_ALL_DATA_COLUMNS は race_id, horse_cd, race_date で始まる."""
        assert _ALL_DATA_COLUMNS[:3] == ["race_id", "horse_cd", "race_date"]

    def test_all_data_columns_contains_scalars(self) -> None:
        """_ALL_DATA_COLUMNS にスカラーカラムが含まれる."""
        for col in _SCALAR_COLUMNS:
            assert col in _ALL_DATA_COLUMNS, f"{col} が _ALL_DATA_COLUMNS に無い"

    def test_all_data_columns_contains_varchars(self) -> None:
        """_ALL_DATA_COLUMNS に VARCHAR カラムが含まれる."""
        for col in _VARCHAR_COLUMNS:
            assert col in _ALL_DATA_COLUMNS, f"{col} が _ALL_DATA_COLUMNS に無い"

    def test_all_data_columns_contains_jsonb(self) -> None:
        """_ALL_DATA_COLUMNS に JSONB カラムが含まれる."""
        for col in _JSONB_COLUMNS:
            assert col in _ALL_DATA_COLUMNS, f"{col} が _ALL_DATA_COLUMNS に無い"

    def test_all_data_columns_no_duplicates(self) -> None:
        """_ALL_DATA_COLUMNS に重複カラムが無い."""
        assert len(_ALL_DATA_COLUMNS) == len(set(_ALL_DATA_COLUMNS))

    def test_varchar_columns(self) -> None:
        """VARCHAR カラムは jockey_cd, trainer_cd, owner_cd, breeder_cd."""
        assert set(_VARCHAR_COLUMNS) == {
            "jockey_cd",
            "trainer_cd",
            "owner_cd",
            "breeder_cd",
        }

    def test_jsonb_columns_not_empty(self) -> None:
        """JSONB カラムが 1 つ以上存在する."""
        assert len(_JSONB_COLUMNS) > 0

    def test_jsonb_columns_include_horse_finish(self) -> None:
        """JSONB カラムに horse_finish_total, horse_finish_jra が含まれる."""
        assert "horse_finish_total" in _JSONB_COLUMNS
        assert "horse_finish_jra" in _JSONB_COLUMNS

    def test_jsonb_columns_include_venue_surface(self) -> None:
        """JSONB カラムに場所×馬場のカラムが含まれる."""
        assert "horse_finish_tokyo_turf" in _JSONB_COLUMNS
        assert "horse_finish_hanshin_dirt" in _JSONB_COLUMNS

    def test_jsonb_columns_include_jockey_trainer_sections(self) -> None:
        """JSONB カラムに騎手・調教師セクションのカラムが含まれる."""
        assert "jockey_year_finish_turf" in _JSONB_COLUMNS
        assert "trainer_career_finish_dirt" in _JSONB_COLUMNS

    def test_jsonb_columns_include_owner_breeder(self) -> None:
        """JSONB カラムに馬主・生産者セクションのカラムが含まれる."""
        assert "owner_year_finish" in _JSONB_COLUMNS
        assert "breeder_career_finish" in _JSONB_COLUMNS


class TestSqlStructure:
    """生成される SQL 文の構造テスト."""

    def test_upsert_sql_contains_on_conflict(self) -> None:
        """UPSERT SQL に ON CONFLICT 句が含まれる."""
        assert "ON CONFLICT (race_id, horse_cd, race_date)" in _UPSERT_SQL

    def test_upsert_sql_contains_do_update(self) -> None:
        """UPSERT SQL に DO UPDATE SET が含まれる."""
        assert "DO UPDATE SET" in _UPSERT_SQL

    def test_upsert_sql_contains_updated_at(self) -> None:
        """UPSERT SQL に updated_at の更新が含まれる."""
        assert "updated_at = CURRENT_TIMESTAMP" in _UPSERT_SQL

    def test_copy_upsert_sql_selects_from_staging(self) -> None:
        """COPY UPSERT SQL がステージングテーブルから SELECT する."""
        assert "FROM _stats_staging s" in _COPY_UPSERT_SQL

    def test_copy_upsert_sql_contains_on_conflict(self) -> None:
        """COPY UPSERT SQL に ON CONFLICT 句が含まれる."""
        assert "ON CONFLICT (race_id, horse_cd, race_date)" in _COPY_UPSERT_SQL

    def test_staging_ddl_creates_temp_table(self) -> None:
        """ステージング DDL が CREATE TEMP TABLE を含む."""
        assert "CREATE TEMP TABLE IF NOT EXISTS _stats_staging" in _STAGING_DDL

    def test_staging_ddl_on_commit_drop(self) -> None:
        """ステージング DDL が ON COMMIT DROP を含む."""
        assert "ON COMMIT DROP" in _STAGING_DDL

    def test_staging_ddl_has_date_type(self) -> None:
        """ステージング DDL に DATE 型が含まれる."""
        assert "race_date DATE" in _STAGING_DDL

    def test_staging_ddl_has_jsonb_type(self) -> None:
        """ステージング DDL に JSONB 型が含まれる."""
        assert "JSONB" in _STAGING_DDL

    def test_staging_ddl_has_bigint_type(self) -> None:
        """ステージング DDL に BIGINT 型が含まれる."""
        assert "BIGINT" in _STAGING_DDL

    def test_fk_filter_sql_deletes_non_existing_races(self) -> None:
        """FK フィルタ SQL が races に存在しない行を削除する."""
        assert "DELETE FROM _stats_staging" in _FK_FILTER_SQL
        assert "NOT EXISTS" in _FK_FILTER_SQL
        assert "races" in _FK_FILTER_SQL


# ------------------------------------------------------------------
# _upsert_text
# ------------------------------------------------------------------


class TestUpsertText:
    """_upsert_text のテスト."""

    def test_empty_rows_returns_zero(self) -> None:
        """空リストのとき 0 を返す."""
        conn = MagicMock()
        assert _upsert_text(conn, []) == 0
        conn.execute.assert_not_called()

    def test_calls_execute_with_rows(self) -> None:
        """行がある場合は execute を呼び出す."""
        conn = MagicMock()
        rows = [{"race_id": "R1", "horse_cd": "H1", "race_date": date(2025, 1, 1)}]
        result = _upsert_text(conn, rows)
        assert result == 1
        conn.execute.assert_called_once()

    def test_returns_row_count(self) -> None:
        """渡した行数を返す."""
        conn = MagicMock()
        rows = [
            {"race_id": f"R{i}", "horse_cd": f"H{i}", "race_date": date(2025, 1, 1)}
            for i in range(5)
        ]
        result = _upsert_text(conn, rows)
        assert result == 5


# ------------------------------------------------------------------
# _upsert_copy
# ------------------------------------------------------------------


class TestUpsertCopy:
    """_upsert_copy のテスト."""

    def test_empty_rows_returns_zero(self) -> None:
        """空リストのとき (0, 0) を返す."""
        conn = MagicMock()
        assert _upsert_copy(conn, []) == (0, 0)

    def test_returns_inserted_and_fk_skipped(self) -> None:
        """正常な行で inserted/fk_skipped を返す."""
        conn = _make_mock_conn(fk_skipped=2, inserted=3)
        parsed = _make_parsed()
        row = _normalize_row(parsed)
        assert row is not None
        result = _upsert_copy(conn, [row])
        assert result == (3, 2)

    def test_calls_staging_ddl_and_truncate(self) -> None:
        """ステージングテーブルの DDL と TRUNCATE を実行する."""
        conn = _make_mock_conn()
        row = _normalize_row(_make_parsed())
        assert row is not None
        _upsert_copy(conn, [row])

        # 4 回 execute が呼ばれる: DDL, TRUNCATE, FK filter, INSERT
        assert conn.execute.call_count == 4

    def test_copy_expert_called(self) -> None:
        """copy_expert が呼ばれることを確認する."""
        conn = _make_mock_conn()
        row = _normalize_row(_make_parsed())
        assert row is not None
        _upsert_copy(conn, [row])

        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        raw_cur.copy_expert.assert_called_once()

    def test_fallback_to_text_when_no_copy_expert(self) -> None:
        """copy_expert が無い場合は text() にフォールバックする."""
        conn = MagicMock()
        # execute の side_effect をリセット（text フォールバック用）
        conn.execute.return_value = None

        # close は必要（finally で呼ばれる）だが copy_expert は無い
        raw_cur = MagicMock()
        del raw_cur.copy_expert  # hasattr(raw_cur, "copy_expert") を False にする
        raw_conn = MagicMock()
        raw_conn.cursor.return_value = raw_cur
        conn.connection.dbapi_connection = raw_conn

        row = _normalize_row(_make_parsed())
        assert row is not None
        result = _upsert_copy(conn, [row])
        # text フォールバック: (1, 0) が返る
        assert result == (1, 0)

    def test_fallback_to_text_when_no_cursor(self) -> None:
        """cursor() が無い場合は text() にフォールバックする."""
        conn = MagicMock()
        conn.execute.return_value = None

        raw_conn = MagicMock(spec=[])  # cursor 属性なし
        conn.connection.dbapi_connection = raw_conn

        row = _normalize_row(_make_parsed())
        assert row is not None
        result = _upsert_copy(conn, [row])
        assert result == (1, 0)

    def test_rows_sorted_by_date_raceid_horsecd(self) -> None:
        """行が (race_date, race_id, horse_cd) 順にソートされる."""
        conn = _make_mock_conn(inserted=2)
        row1 = _normalize_row(
            _make_parsed(
                race_id_dict=_make_race_id_dict(month_day="0602"),
                horse_cd="H002",
            )
        )
        row2 = _normalize_row(
            _make_parsed(
                race_id_dict=_make_race_id_dict(month_day="0601"),
                horse_cd="H001",
            )
        )
        assert row1 is not None and row2 is not None
        _upsert_copy(conn, [row1, row2])

        # copy_expert に渡された TSV の内容を確認
        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        assert len(lines) == 2
        # 日付が早い方 (0601) が先に来る
        assert "2025-06-01" in lines[0]
        assert "2025-06-02" in lines[1]


class TestUpsertCopyDeduplication:
    """_upsert_copy の重複排除ロジックのテスト.

    ON CONFLICT DO UPDATE は同一コマンド内で同一行を2回更新できないため、
    Python 側で事前に重複を排除する。後勝ち（最後の値）を採用する。
    """

    def test_no_duplicates_passes_all_rows(self) -> None:
        """重複が無い場合は全行を処理する."""
        conn = _make_mock_conn(inserted=3)
        rows = [
            _normalize_row(
                _make_parsed(
                    race_id_dict=_make_race_id_dict(race_num=str(i + 1)),
                    horse_cd=f"H{i:03d}",
                )
            )
            for i in range(3)
        ]
        assert all(r is not None for r in rows)
        _upsert_copy(conn, rows)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        assert len(lines) == 3

    def test_duplicate_keys_deduplicated(self) -> None:
        """同一キーの重複行は排除され、後勝ちの値が採用される."""
        conn = _make_mock_conn(inserted=1)

        # 同一キー（同じ race_id, horse_cd, race_date）で異なる値
        row_first = _normalize_row(_make_parsed(horse_prize_flat=1000))
        row_last = _normalize_row(_make_parsed(horse_prize_flat=9999))
        assert row_first is not None and row_last is not None
        _upsert_copy(conn, [row_first, row_last])

        # 1 行だけ copy_expert に渡される
        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        assert len(lines) == 1

        # 後勝ちの値（9999）が採用される
        assert "9999" in lines[0]
        assert "1000" not in lines[0]

    def test_multiple_duplicate_groups(self) -> None:
        """複数の重複グループが正しく処理される."""
        conn = _make_mock_conn(inserted=2)

        # グループ A: 同一キー 2 件
        row_a1 = _normalize_row(_make_parsed(horse_cd="HA", horse_prize_flat=100))
        row_a2 = _normalize_row(_make_parsed(horse_cd="HA", horse_prize_flat=200))
        # グループ B: 同一キー 3 件
        row_b1 = _normalize_row(_make_parsed(horse_cd="HB", horse_prize_flat=300))
        row_b2 = _normalize_row(_make_parsed(horse_cd="HB", horse_prize_flat=400))
        row_b3 = _normalize_row(_make_parsed(horse_cd="HB", horse_prize_flat=500))
        rows = [row_a1, row_a2, row_b1, row_b2, row_b3]
        assert all(r is not None for r in rows)
        _upsert_copy(conn, rows)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]

        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        # 2 グループ → 2 行
        assert len(lines) == 2

        # 各グループの後勝ち値が採用される
        all_text = buf.getvalue()
        assert "200" in all_text  # グループ A の後勝ち
        assert "500" in all_text  # グループ B の後勝ち

    def test_single_row_no_dedup_needed(self) -> None:
        """1 行のみの場合は重複排除不要."""
        conn = _make_mock_conn(inserted=1)
        row = _normalize_row(_make_parsed())
        assert row is not None
        _upsert_copy(conn, [row])

        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        assert len(lines) == 1

    def test_duplicate_with_different_dates_not_deduplicated(self) -> None:
        """同一 horse_cd でも日付が異なれば別レコードとして扱う."""
        conn = _make_mock_conn(inserted=2)

        row1 = _normalize_row(
            _make_parsed(
                race_id_dict=_make_race_id_dict(month_day="0601"),
                horse_cd="HA",
            )
        )
        row2 = _normalize_row(
            _make_parsed(
                race_id_dict=_make_race_id_dict(month_day="0608"),
                horse_cd="HA",
            )
        )
        assert row1 is not None and row2 is not None
        _upsert_copy(conn, [row1, row2])

        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        assert len(lines) == 2

    def test_duplicate_with_different_race_id_not_deduplicated(self) -> None:
        """同一 horse_cd + 日付でも race_id が異なれば別レコード."""
        conn = _make_mock_conn(inserted=2)

        row1 = _normalize_row(
            _make_parsed(
                race_id_dict=_make_race_id_dict(race_num="01"),
                horse_cd="HA",
            )
        )
        row2 = _normalize_row(
            _make_parsed(
                race_id_dict=_make_race_id_dict(race_num="02"),
                horse_cd="HA",
            )
        )
        assert row1 is not None and row2 is not None
        _upsert_copy(conn, [row1, row2])

        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        buf = raw_cur.copy_expert.call_args[0][1]
        lines = buf.getvalue().strip().split("\n")
        assert len(lines) == 2


# ------------------------------------------------------------------
# upsert_race_entry_stats（単件 API）
# ------------------------------------------------------------------


class TestUpsertRaceEntryStats:
    """upsert_race_entry_stats のテスト."""

    def test_valid_record_calls_execute(self) -> None:
        """有効なレコードは execute を呼ぶ."""
        conn = MagicMock()
        parsed = _make_parsed()
        result = upsert_race_entry_stats(conn, parsed)
        assert result is True
        conn.execute.assert_called_once()

    def test_invalid_record_returns_false(self) -> None:
        """無効なレコードは execute を呼ばず False を返す."""
        conn = MagicMock()
        # horse_cd が空
        parsed = _make_parsed(horse_cd="")
        result = upsert_race_entry_stats(conn, parsed)
        assert result is False
        conn.execute.assert_not_called()

    def test_missing_race_id_returns_false(self) -> None:
        """race_id が無いレコードは False を返す."""
        conn = MagicMock()
        parsed = _make_parsed()
        parsed["race_id"] = None
        result = upsert_race_entry_stats(conn, parsed)
        assert result is False
        conn.execute.assert_not_called()


# ------------------------------------------------------------------
# upsert_race_entry_stats_batch（バッチ API）
# ------------------------------------------------------------------


class TestUpsertRaceEntryStatsBatch:
    """upsert_race_entry_stats_batch のテスト."""

    def test_empty_records_returns_zero(self) -> None:
        """空リストのとき (0, 0) を返す."""
        conn = MagicMock()
        assert upsert_race_entry_stats_batch(conn, []) == (0, 0)

    def test_all_invalid_records_returns_zero(self) -> None:
        """全レコードが無効な場合は (0, 0) を返す."""
        conn = MagicMock()
        records = [
            {"horse_cd": ""},  # race_id 無し
            {},  # 全部無し
        ]
        assert upsert_race_entry_stats_batch(conn, records) == (0, 0)

    def test_single_record_uses_text_strategy(self) -> None:
        """1 件のみの場合は text 戦略を使用する."""
        conn = MagicMock()
        records = [_make_parsed()]
        result = upsert_race_entry_stats_batch(conn, records)
        # text 戦略は行数を返す
        assert result == (1, 0)
        conn.execute.assert_called_once()

    def test_multiple_records_use_copy_strategy(self) -> None:
        """2 件以上の場合はデフォルトで COPY 戦略を使用する."""
        conn = _make_mock_conn(inserted=2)
        records = [
            _make_parsed(horse_cd="H1"),
            _make_parsed(horse_cd="H2"),
        ]
        result = upsert_race_entry_stats_batch(conn, records)
        assert result == (2, 0)
        # copy_expert が呼ばれている
        raw_cur = conn.connection.dbapi_connection.cursor.return_value
        raw_cur.copy_expert.assert_called_once()

    def test_use_copy_false_forces_text(self) -> None:
        """use_copy=False で text 戦略を強制する."""
        conn = MagicMock()
        records = [
            _make_parsed(horse_cd="H1"),
            _make_parsed(horse_cd="H2"),
        ]
        result = upsert_race_entry_stats_batch(conn, records, use_copy=False)
        assert result == (2, 0)
        conn.execute.assert_called_once()

    def test_mixed_valid_invalid_records(self) -> None:
        """有効・無効混在のレコードは有効なもののみ処理する."""
        conn = MagicMock()
        records = [
            _make_parsed(horse_cd="H1"),  # 有効
            {"horse_cd": ""},  # 無効
            _make_parsed(horse_cd="H2"),  # 有効
        ]
        # 有効 2 件 → COPY 戦略が使われる (len > 1)
        # _make_mock_conn でモックする
        conn = _make_mock_conn(inserted=2)
        result = upsert_race_entry_stats_batch(conn, records)
        assert result == (2, 0)

    def test_single_valid_among_invalids_uses_text(self) -> None:
        """有効が 1 件のみの場合は text 戦略を使用する."""
        conn = MagicMock()
        records = [
            {"horse_cd": ""},  # 無効
            _make_parsed(horse_cd="H1"),  # 有効
            {},  # 無効
        ]
        result = upsert_race_entry_stats_batch(conn, records)
        assert result == (1, 0)
        conn.execute.assert_called_once()
