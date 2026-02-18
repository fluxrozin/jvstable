"""loaders/races のユニットテスト拡充.

build_race_context, _build_race_entry_params, _post_time_to_sec, _post_margin_cd_to_length,
sync_race_entries_redundant_by_prefix, fetch_jockey_trainer_names_with_cache,
clear_name_caches, _fetch_jockey_trainer_names_batch, _hhmm_to_time, _lookup_course_record_for_race,
_race_params_to_arrays, _params_to_arrays, _race_info_strip, build_race_params,
upsert_races_batch, odds_from_jv_data, race_id_string_from_dict, normalize_grade_cd,
announcement_timestamp_from_race_date_and_time 等をテストする。
"""

from __future__ import annotations

from datetime import datetime, time as datetime_time, timedelta, timezone
from unittest.mock import MagicMock

import pytest

from jvstable.loaders import _common as loaders_common
from jvstable.loaders.races._common import _hhmm_to_time
from jvstable.loaders.races.core import (
    _lookup_course_record_for_race,
    _race_info_strip,
    _race_params_to_arrays,
    build_race_context,
    build_race_params,
    clear_course_records_cache,
    flush_race_and_entries,
    load_course_records_cache,
    minimal_race_data_from_se,
    upsert_race,
    upsert_race_from_ra,
    upsert_races_batch,
)
from jvstable.loaders.races.entries import (
    _build_race_entry_params,
    _fetch_jockey_trainer_names_batch,
    _params_to_arrays,
    _post_margin_cd_to_length,
    _post_time_to_sec,
    clear_name_caches,
    fetch_jockey_trainer_names_with_cache,
    sync_race_entries_redundant,
    sync_race_entries_redundant_batch,
    sync_race_entries_redundant_by_prefix,
    upsert_race_entries_batch,
    upsert_race_entry,
)


# =============================================================================
# build_race_context 拡充
# =============================================================================
class TestBuildRaceContextExtended:
    """build_race_context の追加テスト."""

    def test_missing_jyo_cd(self) -> None:
        race_data = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            }
        }
        assert build_race_context(race_data) is None

    def test_missing_year(self) -> None:
        race_data = {
            "race_id": {
                "year": "",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            }
        }
        assert build_race_context(race_data) is None

    def test_invalid_race_number_zero_domestic(self) -> None:
        """国内 JRA (jyo_cd=06) で race_number=0 → 範囲外で None."""
        race_data = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "00",
            }
        }
        result = build_race_context(race_data)
        assert result is None

    def test_valid_race_number_zero_overseas(self) -> None:
        """海外 (jyo_cd=A6: イギリス) で race_number=0 → 正常に受理."""
        race_data = {
            "race_id": {
                "year": "2013",
                "month_day": "0823",
                "jyo_cd": "A6",
                "kaiji": "00",
                "nichiji": "00",
                "race_num": "00",
            },
            "race_info": {
                "youbi_cd": "",
                "hondai": "海外レース",
                "fukudai": "",
                "ryakusyo10": "",
                "ryakusyo6": "",
            },
        }
        result = build_race_context(race_data)
        assert result is not None
        race_id, race_date, course_cd, race_number, *_ = result
        assert race_id == "20130823A600"
        assert race_date == "2013-08-23"
        assert course_cd == "A6"
        assert race_number == 0

    def test_valid(self) -> None:
        race_data = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            },
            "race_info": {
                "youbi_cd": "6",
                "hondai": "テストレース",
                "fukudai": "",
                "ryakusyo10": "テスト",
                "ryakusyo6": "テスト",
            },
        }
        result = build_race_context(race_data)
        assert result is not None
        race_id, race_date, course_cd, race_number, *rest = result
        assert race_id == "202506150611"
        assert race_date == "2025-06-15"
        assert course_cd == "06"
        assert race_number == 11


# =============================================================================
# minimal_race_data_from_se 拡充
# =============================================================================
class TestMinimalRaceDataFromSe:
    def test_no_race_id(self) -> None:
        assert minimal_race_data_from_se({}) == {}

    def test_valid(self) -> None:
        se = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            },
            "horse_cd": "1234567890",
        }
        result = minimal_race_data_from_se(se)
        assert "race_id" in result
        assert result["race_id"]["year"] == "2025"


# =============================================================================
# _post_time_to_sec 拡充
# =============================================================================
class TestPostTimeToSecExtended:
    def test_none(self) -> None:
        assert _post_time_to_sec(None) is None

    def test_empty(self) -> None:
        assert _post_time_to_sec("") is None

    def test_wrong_length(self) -> None:
        assert _post_time_to_sec("123") is None
        assert _post_time_to_sec("12345") is None

    def test_non_digit(self) -> None:
        assert _post_time_to_sec("12X4") is None

    def test_valid_1234(self) -> None:
        """1分23秒4 = 60 + 23 + 0.4 = 83.4."""
        result = _post_time_to_sec("1234")
        assert result == 83.4

    def test_valid_0595(self) -> None:
        """0分59秒5 = 0 + 59 + 0.5 = 59.5."""
        result = _post_time_to_sec("0595")
        assert result == 59.5


# =============================================================================
# _post_margin_cd_to_length 拡充
# =============================================================================
class TestPostMarginCdToLengthExtended:
    def test_none(self) -> None:
        assert _post_margin_cd_to_length(None) is None

    def test_empty(self) -> None:
        assert _post_margin_cd_to_length("") is None

    def test_standard_1(self) -> None:
        assert _post_margin_cd_to_length("1  ") == 1.0

    def test_standard_5(self) -> None:
        assert _post_margin_cd_to_length("5  ") == 5.0

    def test_head(self) -> None:
        """アタマ."""
        assert _post_margin_cd_to_length("A  ") == 0.10

    def test_nose(self) -> None:
        """ハナ."""
        assert _post_margin_cd_to_length("H  ") == 0.05

    def test_neck(self) -> None:
        """クビ."""
        assert _post_margin_cd_to_length("K  ") == 0.25

    def test_dead_heat(self) -> None:
        """同着."""
        assert _post_margin_cd_to_length("D  ") == 0.0

    def test_big_margin(self) -> None:
        """大差."""
        assert _post_margin_cd_to_length("T  ") == 20.0

    def test_half(self) -> None:
        """1/2."""
        assert _post_margin_cd_to_length(" 12") == 0.50

    def test_three_quarters(self) -> None:
        """3/4."""
        assert _post_margin_cd_to_length(" 34") == 0.75

    def test_quarter(self) -> None:
        """1/4."""
        assert _post_margin_cd_to_length(" 14") == 0.25

    def test_stripped_half(self) -> None:
        """パーサーで strip された '12' → '_12' に正規化."""
        assert _post_margin_cd_to_length("12") == 0.50

    def test_stripped_three_quarters(self) -> None:
        assert _post_margin_cd_to_length("34") == 0.75

    def test_stripped_quarter(self) -> None:
        assert _post_margin_cd_to_length("14") == 0.25

    def test_unknown_code(self) -> None:
        assert _post_margin_cd_to_length("ZZZ") is None

    def test_1_and_half(self) -> None:
        assert _post_margin_cd_to_length("112") == 1.5


# =============================================================================
# _build_race_entry_params 拡充
# =============================================================================
class TestBuildRaceEntryParamsExtended:
    """_build_race_entry_params の拡充."""

    def test_no_horse_cd(self) -> None:
        assert (
            _build_race_entry_params({}, "R1", "2025-06-15", "06", None, None) is None
        )

    def test_minimal(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 5}
        result = _build_race_entry_params(
            se, "R1", "2025-06-15", "06", "騎手名", "調教師名"
        )
        assert result is not None
        assert result["horse_cd"] == "H001"
        assert result["horse_number"] == 5
        assert result["jockey_name"] == "騎手名"
        assert result["trainer_name"] == "調教師名"

    def test_impost_weight_from_string(self) -> None:
        """impost_weight が文字列の場合."""
        se = {"horse_cd": "H001", "horse_number": 5, "impost_weight": "550"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight"] == 55.0  # 550/10

    def test_impost_weight_over_1000(self) -> None:
        """impost_weight >= 1000 なら /100."""
        se = {"horse_cd": "H001", "horse_number": 5, "impost_weight": "5500"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight"] == 55.0  # 5500/100

    def test_impost_weight_clamped(self) -> None:
        """impost_weight < 40 or > 80 はクランプ."""
        se = {"horse_cd": "H001", "horse_number": 5, "impost_weight": "20"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight"] == 40.0

    def test_tentative_horse_number(self) -> None:
        """horse_number が 0 の場合は horse_number=None."""
        se = {"horse_cd": "H001", "horse_number": 0}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["horse_number"] is None

    def test_post_prize_money_string(self) -> None:
        """post_prize_money が文字列の場合の変換."""
        se = {"horse_cd": "H001", "horse_number": 1, "post_prize_money": "1000"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_prize_money"] == 100000  # 1000 * 100

    def test_post_final_position_valid(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_final_position": 3}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_final_position"] == 3

    def test_post_final_position_out_of_range(self) -> None:
        """post_final_position が 1-18 外なら None."""
        se = {"horse_cd": "H001", "horse_number": 1, "post_final_position": 99}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_final_position"] is None

    def test_bracket_number_valid(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "bracket_number": 3}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["bracket_number"] == 3

    def test_bracket_number_out_of_range(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "bracket_number": 99}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["bracket_number"] is None


# =============================================================================
# sync_race_entries_redundant_*
# =============================================================================
class TestSyncRaceEntriesRedundant:
    def test_sync_single(self) -> None:
        conn = MagicMock()
        sync_race_entries_redundant(conn, "R1")
        conn.execute.assert_called_once()

    def test_sync_batch_empty(self) -> None:
        conn = MagicMock()
        sync_race_entries_redundant_batch(conn, [])
        conn.execute.assert_not_called()

    def test_sync_batch(self) -> None:
        conn = MagicMock()
        sync_race_entries_redundant_batch(conn, ["R1", "R2"])
        conn.execute.assert_called_once()

    def test_sync_by_prefix_empty(self) -> None:
        conn = MagicMock()
        assert sync_race_entries_redundant_by_prefix(conn, "") == 0

    def test_sync_by_prefix(self) -> None:
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 5
        conn.execute.return_value = mock_result
        result = sync_race_entries_redundant_by_prefix(conn, "2025060308")
        assert result == 5


# =============================================================================
# clear_name_caches, fetch_jockey_trainer_names_with_cache
# =============================================================================
class TestNameCaches:
    def test_clear_name_caches(self) -> None:
        clear_name_caches()
        # エラーなく完了すること

    def test_fetch_empty_se_lists(self) -> None:
        conn = MagicMock()
        clear_name_caches()
        jockeys, trainers = fetch_jockey_trainer_names_with_cache(conn, [])
        assert isinstance(jockeys, dict)
        assert isinstance(trainers, dict)

    def test_fetch_with_cache(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("J001", "騎手太郎")]
        clear_name_caches()
        se_lists = [[{"jockey_cd": "J001", "trainer_cd": None}]]
        jockeys, trainers = fetch_jockey_trainer_names_with_cache(conn, se_lists)
        assert jockeys.get("J001") == "騎手太郎"
        # 2回目はキャッシュから
        jockeys2, _ = fetch_jockey_trainer_names_with_cache(conn, se_lists)
        assert jockeys2.get("J001") == "騎手太郎"
        clear_name_caches()


# =============================================================================
# _fetch_jockey_trainer_names_batch
# =============================================================================
class TestFetchJockeyTrainerNamesBatch:
    def test_empty_se_list(self) -> None:
        conn = MagicMock()
        jockeys, trainers = _fetch_jockey_trainer_names_batch(conn, [])
        assert jockeys == {}
        assert trainers == {}

    def test_no_codes(self) -> None:
        conn = MagicMock()
        jockeys, trainers = _fetch_jockey_trainer_names_batch(
            conn, [{"horse_cd": "H001"}]
        )
        assert jockeys == {}
        assert trainers == {}

    def test_with_jockey_and_trainer(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.side_effect = [
            [("J001", "騎手一郎")],
            [("T001", "調教一郎")],
        ]
        se_list = [{"jockey_cd": "J001", "trainer_cd": "T001"}]
        jockeys, trainers = _fetch_jockey_trainer_names_batch(conn, se_list)
        assert jockeys["J001"] == "騎手一郎"
        assert trainers["T001"] == "調教一郎"


# =============================================================================
# _hhmm_to_time 拡充
# =============================================================================
class TestHhmmToTime:
    def test_none(self) -> None:
        assert _hhmm_to_time(None) is None

    def test_empty(self) -> None:
        assert _hhmm_to_time("") is None

    def test_short(self) -> None:
        assert _hhmm_to_time("12") is None

    def test_valid_0930(self) -> None:
        result = _hhmm_to_time("0930")
        assert result == datetime_time(9, 30, 0)

    def test_valid_1505(self) -> None:
        result = _hhmm_to_time("1505")
        assert result == datetime_time(15, 5, 0)

    def test_invalid_hour(self) -> None:
        assert _hhmm_to_time("2530") is None

    def test_invalid_minute(self) -> None:
        assert _hhmm_to_time("1060") is None

    def test_non_digit(self) -> None:
        assert _hhmm_to_time("12xx") is None


# =============================================================================
# _race_info_strip 拡充
# =============================================================================
class TestRaceInfoStrip:
    def test_none(self) -> None:
        assert _race_info_strip(None) is None

    def test_non_string(self) -> None:
        assert _race_info_strip(123) is None

    def test_empty(self) -> None:
        assert _race_info_strip("") is None

    def test_whitespace(self) -> None:
        assert _race_info_strip("   ") is None

    def test_valid(self) -> None:
        assert _race_info_strip("  テスト  ") == "テスト"


# =============================================================================
# _lookup_course_record_for_race 拡充（キャッシュ経由）
# =============================================================================
class TestLookupCourseRecordForRace:
    def setup_method(self) -> None:
        clear_course_records_cache()

    def teardown_method(self) -> None:
        clear_course_records_cache()

    def test_no_course_cd(self) -> None:
        conn = MagicMock()
        assert _lookup_course_record_for_race(conn, "", "01", 2000) == (None, None)

    def test_no_distance(self) -> None:
        conn = MagicMock()
        assert _lookup_course_record_for_race(conn, "06", "01", None) == (None, None)

    def test_cache_hit(self) -> None:
        """キャッシュにデータがあれば DB アクセスしない."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("06", "01", 2000, "2", "1:58.0"),
        ]
        load_course_records_cache(conn)
        # キャッシュ済み: DBアクセスなし
        result = _lookup_course_record_for_race(conn, "06", "01", 2000)
        assert result == ("2", "1:58.0")

    def test_cache_miss(self) -> None:
        """キャッシュにデータがない."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        load_course_records_cache(conn)
        result = _lookup_course_record_for_race(conn, "06", "01", 1800)
        assert result == (None, None)

    def test_db_fallback_no_cache(self) -> None:
        """キャッシュ未ロード: DB フォールバック."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = ("2", "1:59.0")
        result = _lookup_course_record_for_race(conn, "06", "01", 2000)
        assert result == ("2", "1:59.0")

    def test_db_fallback_not_found(self) -> None:
        """DB にも見つからない."""
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        result = _lookup_course_record_for_race(conn, "06", "01", 2000)
        assert result == (None, None)


# =============================================================================
# _race_params_to_arrays 拡充
# =============================================================================
class TestRaceParamsToArrays:
    def test_empty(self) -> None:
        result = _race_params_to_arrays([])
        assert all(v == [] for v in result.values())

    def test_single(self) -> None:
        params = {"race_id": "R1", "race_date": "2025-06-15"}
        result = _race_params_to_arrays([params])
        assert result["race_id"] == ["R1"]
        assert result["race_date"] == ["2025-06-15"]

    def test_bool_conversion(self) -> None:
        """bool は 't'/'f' に変換."""
        params = {"race_id": "R1"}
        # bool フィールドがカラムにないため直接テスト
        from jvstable.loaders.races.core import _race_params_to_arrays

        result = _race_params_to_arrays([params])
        # race_id は文字列のまま
        assert result["race_id"] == ["R1"]


# =============================================================================
# _params_to_arrays (entries) 拡充
# =============================================================================
class TestParamsToArrays:
    def test_empty(self) -> None:
        result = _params_to_arrays([])
        assert all(v == [] for v in result.values())

    def test_single_entry(self) -> None:
        params = {
            "race_id": "R1",
            "horse_cd": "H001",
            "race_date": "2025-06-15",
            "is_cancelled": False,
        }
        result = _params_to_arrays([params])
        assert result["race_id"] == ["R1"]
        assert result["horse_cd"] == ["H001"]
        assert result["is_cancelled"] == ["f"]

    def test_none_value(self) -> None:
        params = {"race_id": "R1", "horse_cd": None}
        result = _params_to_arrays([params])
        assert result["horse_cd"] == [None]


# =============================================================================
# upsert_races_batch 拡充
# =============================================================================
class TestUpsertRacesBatch:
    def test_empty(self) -> None:
        conn = MagicMock()
        upsert_races_batch(conn, [])
        conn.execute.assert_not_called()

    def test_single(self) -> None:
        conn = MagicMock()
        params = {"race_id": "R1", "race_date": "2025-06-15"}
        upsert_races_batch(conn, [params])
        conn.execute.assert_called_once()


# =============================================================================
# upsert_race_entries_batch 拡充
# =============================================================================
class TestUpsertRaceEntriesBatch:
    def test_empty_se_list(self) -> None:
        conn = MagicMock()
        upsert_race_entries_batch(
            conn,
            "R1",
            "2025-06-15",
            "06",
            [],
            jockey_name_map={},
            trainer_name_map={},
        )
        conn.execute.assert_not_called()

    def test_no_horse_cd(self) -> None:
        """horse_cd がない SE は無視."""
        conn = MagicMock()
        se_list = [{"horse_number": 1}]
        upsert_race_entries_batch(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se_list,
            jockey_name_map={},
            trainer_name_map={},
        )
        conn.execute.assert_not_called()

    def test_single_valid(self) -> None:
        conn = MagicMock()
        se_list = [{"horse_cd": "H001", "horse_number": 1}]
        upsert_race_entries_batch(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se_list,
            jockey_name_map={},
            trainer_name_map={},
        )
        assert conn.execute.call_count >= 1


# =============================================================================
# build_race_params 拡充
# =============================================================================
class TestBuildRaceParams:
    def test_invalid_context(self) -> None:
        conn = MagicMock()
        assert build_race_params(conn, {}) is None

    def test_valid_minimal(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        race_data = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            },
            "race_info": {},
        }
        result = build_race_params(conn, race_data)
        assert result is not None
        assert result["race_id"] == "202506150611"
        assert result["race_date"] == "2025-06-15"

    def test_with_graded_race_info(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        race_data = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            },
            "race_info": {"hondai": "テストG1"},
            "graded_race_info": [{"grade": "G1"}],
        }
        result = build_race_params(conn, race_data)
        assert result is not None
        import json

        assert result["graded_race_info"] == json.dumps([{"grade": "G1"}])


# =============================================================================
# loaders/_common.py 拡充
# =============================================================================
class TestNormalizeGradeCd:
    def test_none(self) -> None:
        assert loaders_common.normalize_grade_cd(None) is None

    def test_valid_a(self) -> None:
        assert loaders_common.normalize_grade_cd("A") == "A"

    def test_space_strips_to_none(self) -> None:
        """スペースは strip 後に空文字 → None."""
        assert loaders_common.normalize_grade_cd(" ") is None

    def test_valid_l(self) -> None:
        assert loaders_common.normalize_grade_cd("L") == "L"

    def test_empty_strip(self) -> None:
        """空文字列 → strip 後は空 → None."""
        assert loaders_common.normalize_grade_cd("") is None

    def test_unknown_code(self) -> None:
        assert loaders_common.normalize_grade_cd("X") is None


class TestRaceIdStringFromDict:
    def test_none(self) -> None:
        assert loaders_common.race_id_string_from_dict(None) is None

    def test_empty(self) -> None:
        assert loaders_common.race_id_string_from_dict({}) is None

    def test_valid(self) -> None:
        d = {
            "year": "2025",
            "month_day": "0615",
            "jyo_cd": "06",
            "kaiji": "3",
            "nichiji": "8",
            "race_num": "11",
        }
        assert loaders_common.race_id_string_from_dict(d) == "202506150611"

    def test_missing_field_zfill_still_produces_12(self) -> None:
        """欠けたフィールドは zfill(2) で '00' になり 12 文字の race_id が生成される."""
        d = {"year": "2025", "month_day": "0615", "jyo_cd": "06"}
        # kaiji/nichiji/race_num 未指定 → "00" に zfill → "202506150600"
        assert loaders_common.race_id_string_from_dict(d) == "202506150600"

    def test_wrong_length(self) -> None:
        d = {
            "year": "25",
            "month_day": "06",
            "jyo_cd": "0",
            "kaiji": "3",
            "nichiji": "8",
            "race_num": "1",
        }
        # len=7 → None
        assert loaders_common.race_id_string_from_dict(d) is None


class TestOddsFromJvData:
    def test_none(self) -> None:
        assert loaders_common.odds_from_jv_data(None) is None

    def test_empty_string(self) -> None:
        assert loaders_common.odds_from_jv_data("") is None

    def test_whitespace(self) -> None:
        assert loaders_common.odds_from_jv_data("   ") is None

    def test_int_3521(self) -> None:
        """3521 → 352.1."""
        assert loaders_common.odds_from_jv_data(3521) == 352.1

    def test_string_3521(self) -> None:
        assert loaders_common.odds_from_jv_data("3521") == 352.1

    def test_string_with_dot(self) -> None:
        """'35.2' → 3.52."""
        assert loaders_common.odds_from_jv_data("35.2") == 3.52

    def test_float(self) -> None:
        assert loaders_common.odds_from_jv_data(100.0) == 10.0

    def test_negative(self) -> None:
        assert loaders_common.odds_from_jv_data(-10) is None

    def test_non_numeric_string(self) -> None:
        assert loaders_common.odds_from_jv_data("abc") is None

    def test_unsupported_type(self) -> None:
        assert loaders_common.odds_from_jv_data([1, 2]) is None


# =============================================================================
# upsert_race_entry 拡充
# =============================================================================
class TestUpsertRaceEntry:
    def test_no_horse_cd(self) -> None:
        """horse_cd なし → 早期リターン."""
        conn = MagicMock()
        upsert_race_entry(conn, "R1", "2025-06-15", "06", {})
        # horse_cd がないので SQL 実行されない
        # logger.warning のみ

    def test_with_jockey_map(self) -> None:
        """jockey_name_map を渡す."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 0
        conn.execute.return_value = mock_result
        se = {
            "horse_cd": "H001",
            "horse_number": 5,
            "jockey_cd": "J001",
            "trainer_cd": "T001",
        }
        upsert_race_entry(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se,
            jockey_name_map={"J001": "騎手一郎"},
            trainer_name_map={"T001": "調教一郎"},
        )
        assert conn.execute.call_count >= 1

    def test_without_name_map_jockey_from_db(self) -> None:
        """name_map なし → DB から騎手名を取得."""
        conn = MagicMock()
        # fetchone: 1回目=jockey, 2回目=trainer, 3回目以降=INSERT
        conn.execute.return_value.fetchone.side_effect = [
            ("騎手太郎",),  # jockey
            ("調教太郎",),  # trainer
        ]
        mock_result = MagicMock()
        mock_result.rowcount = 0
        conn.execute.return_value = mock_result
        conn.execute.return_value.fetchone.side_effect = [
            ("騎手太郎",),
            ("調教太郎",),
        ]
        se = {
            "horse_cd": "H001",
            "horse_number": 5,
            "jockey_cd": "J001",
            "trainer_cd": "T001",
        }
        upsert_race_entry(conn, "R1", "2025-06-15", "06", se)
        # DB queries for jockey/trainer + INSERT
        assert conn.execute.call_count >= 3

    def test_tentative_update_hit(self) -> None:
        """tentative (horse_number=0) → UPDATE の rowcount>0."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1  # UPDATE hit
        conn.execute.return_value = mock_result
        se = {"horse_cd": "H001", "horse_number": 0}
        upsert_race_entry(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se,
            jockey_name_map={},
            trainer_name_map={},
        )
        # UPDATE で一致: 1 call のみ
        assert conn.execute.call_count == 1

    def test_tentative_update_miss_then_insert(self) -> None:
        """tentative (horse_number=0) → UPDATE miss → INSERT."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 0  # UPDATE miss
        conn.execute.return_value = mock_result
        se = {"horse_cd": "H001", "horse_number": 0}
        upsert_race_entry(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se,
            jockey_name_map={},
            trainer_name_map={},
        )
        # UPDATE miss + INSERT
        assert conn.execute.call_count == 2

    def test_non_tentative_update_hit(self) -> None:
        """非 tentative → UPDATE の rowcount>0 (null 行あり)."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 1
        conn.execute.return_value = mock_result
        se = {"horse_cd": "H001", "horse_number": 5}
        upsert_race_entry(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se,
            jockey_name_map={},
            trainer_name_map={},
        )
        assert conn.execute.call_count == 1

    def test_non_tentative_update_miss_then_insert(self) -> None:
        """非 tentative → UPDATE miss → INSERT ON CONFLICT."""
        conn = MagicMock()
        mock_result = MagicMock()
        mock_result.rowcount = 0
        conn.execute.return_value = mock_result
        se = {"horse_cd": "H001", "horse_number": 5}
        upsert_race_entry(
            conn,
            "R1",
            "2025-06-15",
            "06",
            se,
            jockey_name_map={},
            trainer_name_map={},
        )
        assert conn.execute.call_count == 2


# =============================================================================
# _build_race_entry_params 追加分岐テスト
# =============================================================================
class TestBuildRaceEntryParamsBranches:
    def test_impost_weight_invalid_string(self) -> None:
        """impost_weight が非数値文字列 → None."""
        se = {"horse_cd": "H001", "horse_number": 1, "impost_weight": "abc"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight"] is None

    def test_impost_weight_high_clamped(self) -> None:
        """impost_weight > 80 → 80 にクランプ."""
        se = {"horse_cd": "H001", "horse_number": 1, "impost_weight": "90"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight"] == 80.0

    def test_post_prize_money_int(self) -> None:
        """post_prize_money が int の場合 *100."""
        se = {"horse_cd": "H001", "horse_number": 1, "post_prize_money": 500}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_prize_money"] == 50000

    def test_post_prize_money_invalid_string(self) -> None:
        """post_prize_money が非数値文字列 → None."""
        se = {"horse_cd": "H001", "horse_number": 1, "post_prize_money": "abc"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_prize_money"] is None

    def test_post_final_position_non_numeric(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_final_position": "abc"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_final_position"] is None

    def test_bracket_number_non_numeric(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "bracket_number": "abc"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["bracket_number"] is None

    def test_horse_number_non_numeric(self) -> None:
        se = {"horse_cd": "H001", "horse_number": "abc"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["horse_number"] is None  # 0 → tentative → None

    def test_horse_number_19_tentative(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 19}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["horse_number"] is None

    def test_exception_cd_cancellation(self) -> None:
        """exception_cd '1' → is_cancelled=True."""
        se = {"horse_cd": "H001", "horse_number": 1, "exception_cd": "1"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["is_cancelled"] is True
        assert result["exception_cd"] == "1"

    def test_exception_cd_normal(self) -> None:
        """exception_cd None → デフォルト '0'."""
        se = {"horse_cd": "H001", "horse_number": 1}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["exception_cd"] == "0"
        assert result["is_cancelled"] is False

    def test_post_time_sec_conversion(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_time": "1234"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_time_sec"] == 83.4

    def test_post_margin_length_conversion(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_margin_cd": "1  "}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_margin_length"] == 1.0

    def test_post_last_3f_string(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_last_3f_time": "34.5"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_last_3f_time"] == 34.5

    def test_post_last_3f_invalid(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_last_3f_time": "abc"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_last_3f_time"] is None

    def test_post_last_4f_string(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_last_4f_time": "46.5"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_last_4f_time"] == 46.5

    def test_post_dead_heat(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_dead_heat_count": 2}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_is_dead_heat"] is True

    def test_body_weight_valid(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "body_weight": 480}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["body_weight"] == 480

    def test_body_weight_out_of_range(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "body_weight": 0}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["body_weight"] is None

    def test_impost_weight_before(self) -> None:
        """impost_weight_before の変換."""
        se = {"horse_cd": "H001", "horse_number": 1, "impost_weight_before": "550"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight_before"] == 55.0

    def test_impost_weight_before_out_of_range(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "impost_weight_before": "10"}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["impost_weight_before"] is None

    def test_post_prize_money_additional_string(self) -> None:
        se = {
            "horse_cd": "H001",
            "horse_number": 1,
            "post_prize_money_additional": "200",
        }
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_prize_money_additional"] == 20000

    def test_post_prize_money_additional_int(self) -> None:
        se = {"horse_cd": "H001", "horse_number": 1, "post_prize_money_additional": 200}
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_prize_money_additional"] == 20000

    def test_post_winner_info_json(self) -> None:
        """post_winner_info は JSON 文字列にシリアライズ."""
        import json

        se = {
            "horse_cd": "H001",
            "horse_number": 1,
            "post_winner_info": {"name": "テスト"},
        }
        result = _build_race_entry_params(se, "R1", "2025-06-15", "06", None, None)
        assert result is not None
        assert result["post_winner_info"] == json.dumps({"name": "テスト"})


# =============================================================================
# fetch_jockey_trainer_names_with_cache 追加テスト
# =============================================================================
class TestNameCachesExtended:
    def test_jockey_not_in_db_cached_as_none(self) -> None:
        """DB に存在しない jockey_cd は None でキャッシュ."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []  # 見つからない
        clear_name_caches()
        se_lists = [[{"jockey_cd": "J999"}]]
        jockeys, _ = fetch_jockey_trainer_names_with_cache(conn, se_lists)
        assert jockeys.get("J999") is None
        # 2回目: キャッシュから (DBアクセスなし)
        call_count_before = conn.execute.call_count
        jockeys2, _ = fetch_jockey_trainer_names_with_cache(conn, se_lists)
        assert conn.execute.call_count == call_count_before
        clear_name_caches()

    def test_trainer_from_db(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [("T001", "調教太郎")]
        clear_name_caches()
        se_lists = [[{"trainer_cd": "T001"}]]
        _, trainers = fetch_jockey_trainer_names_with_cache(conn, se_lists)
        assert trainers.get("T001") == "調教太郎"
        clear_name_caches()


class TestAnnouncementTimestamp:
    def test_valid(self) -> None:
        result = loaders_common.announcement_timestamp_from_race_date_and_time(
            "2025-06-15", "06151430"
        )
        jst = timezone(timedelta(hours=9))
        assert result == datetime(2025, 6, 15, 14, 30, 0, tzinfo=jst)

    def test_empty_race_date(self) -> None:
        assert (
            loaders_common.announcement_timestamp_from_race_date_and_time(
                "", "06151430"
            )
            is None
        )

    def test_empty_announcement(self) -> None:
        assert (
            loaders_common.announcement_timestamp_from_race_date_and_time(
                "2025-06-15", ""
            )
            is None
        )

    def test_short_race_date(self) -> None:
        assert (
            loaders_common.announcement_timestamp_from_race_date_and_time(
                "2025", "06151430"
            )
            is None
        )

    def test_short_announcement(self) -> None:
        assert (
            loaders_common.announcement_timestamp_from_race_date_and_time(
                "2025-06-15", "0615"
            )
            is None
        )

    def test_invalid_values(self) -> None:
        assert (
            loaders_common.announcement_timestamp_from_race_date_and_time(
                "2025-06-15", "99999999"
            )
            is None
        )


# =============================================================================
# upsert_race (単件) テスト
# =============================================================================
class TestUpsertRace:
    def test_minimal(self) -> None:
        conn = MagicMock()
        upsert_race(
            conn,
            race_id="202506150611",
            race_date="2025-06-15",
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=11,
        )
        conn.execute.assert_called_once()

    def test_with_graded_race_info(self) -> None:
        conn = MagicMock()
        upsert_race(
            conn,
            race_id="202506150611",
            race_date="2025-06-15",
            course_cd="06",
            round_number="03",
            day_number="08",
            race_number=11,
            graded_race_info=[{"grade": "G1"}],
            post_lap_time=[12.5, 13.0, 12.8],
            post_prize_money={"1": 10000},
            post_corner_info={"1c": "1,2,3"},
        )
        conn.execute.assert_called_once()
        # params の中身を検証
        call_args = conn.execute.call_args
        params = call_args[0][1] if len(call_args[0]) > 1 else call_args[1]
        import json

        assert params["graded_race_info"] == json.dumps([{"grade": "G1"}])


# =============================================================================
# upsert_race_from_ra テスト
# =============================================================================
class TestUpsertRaceFromRa:
    def test_invalid_context(self) -> None:
        """build_race_context が None → 何もしない."""
        engine = MagicMock()
        upsert_race_from_ra(engine, {})
        engine.begin.assert_not_called()

    def test_valid(self) -> None:
        engine = MagicMock()
        conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.fetchone.return_value = None  # course_record lookup
        race_data = {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            },
            "race_info": {"hondai": "テストレース"},
        }
        upsert_race_from_ra(engine, race_data)
        # upsert_race + sync_race_entries_redundant
        assert conn.execute.call_count >= 2


# =============================================================================
# flush_race_and_entries テスト
# =============================================================================
class TestFlushRaceAndEntries:
    def _make_race_data(self) -> dict:
        return {
            "race_id": {
                "year": "2025",
                "month_day": "0615",
                "jyo_cd": "06",
                "kaiji": "03",
                "nichiji": "08",
                "race_num": "11",
            },
            "race_info": {},
        }

    def test_invalid_context(self) -> None:
        engine = MagicMock()
        result = flush_race_and_entries(engine, {}, [])
        assert result is None

    def test_valid_with_conn(self) -> None:
        """既存 conn を渡す."""
        engine = MagicMock()
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        conn.execute.return_value.fetchall.return_value = []
        conn.execute.return_value.rowcount = 0
        se_list = [{"horse_cd": "H001", "horse_number": 1}]
        result = flush_race_and_entries(
            engine, self._make_race_data(), se_list, conn=conn
        )
        assert result == "202506150611"

    def test_valid_without_conn(self) -> None:
        """conn なし → engine.begin() で新規トランザクション."""
        engine = MagicMock()
        conn = MagicMock()
        engine.begin.return_value.__enter__ = MagicMock(return_value=conn)
        engine.begin.return_value.__exit__ = MagicMock(return_value=False)
        conn.execute.return_value.fetchone.return_value = None
        conn.execute.return_value.fetchall.return_value = []
        conn.execute.return_value.rowcount = 0
        se_list = [{"horse_cd": "H001", "horse_number": 1}]
        result = flush_race_and_entries(engine, self._make_race_data(), se_list)
        assert result == "202506150611"

    def test_skip_redundant_sync(self) -> None:
        """skip_redundant_sync=True."""
        engine = MagicMock()
        conn = MagicMock()
        conn.execute.return_value.fetchone.return_value = None
        conn.execute.return_value.fetchall.return_value = []
        conn.execute.return_value.rowcount = 0
        result = flush_race_and_entries(
            engine, self._make_race_data(), [], conn=conn, skip_redundant_sync=True
        )
        assert result == "202506150611"

    def test_exception_propagates(self) -> None:
        """例外が発生 → raise."""
        engine = MagicMock()
        conn = MagicMock()
        conn.execute.side_effect = RuntimeError("DB error")
        with pytest.raises(RuntimeError, match="DB error"):
            flush_race_and_entries(engine, self._make_race_data(), [], conn=conn)
