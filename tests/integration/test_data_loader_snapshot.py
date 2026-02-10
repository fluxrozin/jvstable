"""DataLoader の出力スナップショットテスト（ゴールデンテスト）.

現在の動作を固定し、リファクタリング時の挙動変更を検知する。
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import text

from jvstable.data_loader import DataLoader
from jvstable.infra.database import init_database_schema
from tests.helpers import make_mock_api

from .test_data_loader_integration import (
    _build_ra_fixture,
    _build_se_fixture,
)


def _normalize_result(result: dict | None) -> dict | None:
    """比較用に elapsed_sec を固定する."""
    if result is None:
        return result
    out = dict(result)
    out["elapsed_sec"] = 0.0
    return out


@pytest.mark.integration
def test_load_race_data_output_snapshot(db_engine) -> None:
    """load_race_data(phase=races) の出力がスナップショットと一致する."""
    init_database_schema(db_engine)
    with db_engine.connect() as conn:
        conn.execute(
            text(
                "TRUNCATE race_entries, races, horses, jockeys, trainers, "
                "owners, breeders RESTART IDENTITY CASCADE"
            )
        )
        conn.commit()

    ra = _build_ra_fixture()
    se1 = _build_se_fixture(horse_number=1, horse_cd="1111111111")
    se2 = _build_se_fixture(horse_number=2, horse_cd="2222222222")
    mock_api = make_mock_api(ra, [se1, se2])

    loader = DataLoader(db_engine=db_engine, jra_api=mock_api)
    result = loader.load_race_data(
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 7),
        phase="races",
    )

    snapshot_path = (
        Path(__file__).resolve().parent / "snapshots" / "load_race_data_output.json"
    )
    expected = json.loads(snapshot_path.read_text(encoding="utf-8"))

    normalized = _normalize_result(result)
    assert normalized == expected, (
        f"出力がスナップショットと一致しない。\n"
        f"actual:   {json.dumps(normalized, ensure_ascii=False, indent=2)}\n"
        f"expected: {json.dumps(expected, ensure_ascii=False, indent=2)}"
    )
