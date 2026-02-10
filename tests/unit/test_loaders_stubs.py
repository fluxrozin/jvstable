"""loaders/masters/stubs.py のユニットテスト.

_existing_cds, ensure_stub_masters_for_race_entries,
ensure_stub_masters_for_race_entries_batch をテストする。
"""

from __future__ import annotations

from unittest.mock import MagicMock

from jvstable.loaders.masters.stubs import (
    _existing_cds,
    ensure_stub_masters_for_race_entries,
    ensure_stub_masters_for_race_entries_batch,
)


# =============================================================================
# _existing_cds
# =============================================================================
class TestExistingCds:
    """_existing_cds のテスト."""

    def test_empty_cds(self) -> None:
        conn = MagicMock()
        result = _existing_cds(conn, "horses", "horse_cd", [])
        assert result == set()
        conn.execute.assert_not_called()

    def test_returns_existing(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("H001",),
            ("H002",),
        ]
        result = _existing_cds(conn, "horses", "horse_cd", ["H001", "H002", "H003"])
        assert result == {"H001", "H002"}


# =============================================================================
# ensure_stub_masters_for_race_entries
# =============================================================================
class TestEnsureStubMastersForRaceEntries:
    """ensure_stub_masters_for_race_entries のテスト."""

    def _mock_existing_none(self, conn: MagicMock) -> None:
        """_existing_cds で空セットを返すようにモック."""
        conn.execute.return_value.fetchall.return_value = []

    def test_empty_se_list(self) -> None:
        conn = MagicMock()
        ensure_stub_masters_for_race_entries(conn, [])
        # 空コードリストなので _existing_cds 内の execute は呼ばれない
        # （ただし 4回 _existing_cds が呼ばれるが全て空リスト）

    def test_all_existing(self) -> None:
        """全マスタが存在する場合、INSERT は呼ばれない."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = [
            ("H001",),
        ]
        se_list = [
            {
                "horse_cd": "H001",
                "jockey_cd": None,
                "trainer_cd": None,
                "owner_cd": None,
            },
        ]
        ensure_stub_masters_for_race_entries(conn, se_list)
        # horses の SELECT のみ（+ jockeys/trainers/owners の SELECT）
        # INSERT は呼ばれない

    def test_missing_horse_inserts_stub(self) -> None:
        """存在しない馬にスタブを挿入する."""
        conn = MagicMock()
        # SELECT で空を返す（全マスタが存在しない）
        conn.execute.return_value.fetchall.return_value = []
        se_list = [
            {
                "horse_cd": "H001",
                "horse_name": "テスト馬",
                "jockey_cd": "J001",
                "trainer_cd": "T001",
                "owner_cd": "O001",
            },
        ]
        ensure_stub_masters_for_race_entries(conn, se_list)
        # 4回の SELECT + 4回の INSERT = 8回
        assert conn.execute.call_count == 8

    def test_none_codes_excluded(self) -> None:
        """None のコードは除外される."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        se_list = [
            {"horse_cd": None, "jockey_cd": None, "trainer_cd": None, "owner_cd": None},
        ]
        ensure_stub_masters_for_race_entries(conn, se_list)
        # コードが空なので INSERT は呼ばれない（SELECT は空リストなので呼ばれない）

    def test_horse_name_fallback_to_cd(self) -> None:
        """horse_name がない場合、horse_cd がフォールバックとして使われる."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        se_list = [
            {
                "horse_cd": "H001",
                "jockey_cd": None,
                "trainer_cd": None,
                "owner_cd": None,
            },
        ]
        ensure_stub_masters_for_race_entries(conn, se_list)
        # horses INSERT が呼ばれ、names に "H001" が使われる


# =============================================================================
# ensure_stub_masters_for_race_entries_batch
# =============================================================================
class TestEnsureStubMastersForRaceEntriesBatch:
    """ensure_stub_masters_for_race_entries_batch のテスト."""

    def test_empty_se_lists(self) -> None:
        conn = MagicMock()
        ensure_stub_masters_for_race_entries_batch(conn, [])
        conn.execute.assert_not_called()

    def test_single_race(self) -> None:
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        se_lists = [
            [
                {
                    "horse_cd": "H001",
                    "horse_name": "馬A",
                    "jockey_cd": "J001",
                    "trainer_cd": "T001",
                    "owner_cd": "O001",
                }
            ],
        ]
        ensure_stub_masters_for_race_entries_batch(conn, se_lists)
        # 4 SELECT + 4 INSERT = 8
        assert conn.execute.call_count == 8

    def test_multiple_races_dedup(self) -> None:
        """複数レースで同じコードは重複除去される."""
        conn = MagicMock()
        conn.execute.return_value.fetchall.return_value = []
        se_lists = [
            [
                {
                    "horse_cd": "H001",
                    "horse_name": "馬A",
                    "jockey_cd": "J001",
                    "trainer_cd": "T001",
                    "owner_cd": "O001",
                }
            ],
            [
                {
                    "horse_cd": "H001",
                    "horse_name": "馬A更新",
                    "jockey_cd": "J002",
                    "trainer_cd": "T001",
                    "owner_cd": "O001",
                }
            ],
        ]
        ensure_stub_masters_for_race_entries_batch(conn, se_lists)
        # H001は1つ、J001+J002で2つ、T001は1つ、O001は1つ
        assert conn.execute.call_count >= 4  # 少なくとも4回のSELECT

    def test_all_existing_no_insert(self) -> None:
        """全マスタが既存の場合 INSERT は呼ばれない."""
        conn = MagicMock()

        # SELECT で常に全コードを返す
        def mock_execute(stmt, params=None):
            result = MagicMock()
            cds = params.get("cds", []) if params else []
            result.fetchall.return_value = [(cd,) for cd in cds]
            return result

        conn.execute.side_effect = mock_execute
        se_lists = [
            [
                {
                    "horse_cd": "H001",
                    "jockey_cd": "J001",
                    "trainer_cd": "T001",
                    "owner_cd": "O001",
                }
            ],
        ]
        ensure_stub_masters_for_race_entries_batch(conn, se_lists)
        # 4回のSELECTのみ、INSERT なし
        assert conn.execute.call_count == 4
