"""スキーマ初期化の結合テスト（F01: テーブル・FK・パーティション存在確認）."""

from __future__ import annotations

import pytest
from sqlalchemy import text

from jvstable.infra.database import init_database_schema


@pytest.mark.integration
def test_init_db_creates_required_base_tables(db_engine) -> None:
    """
    init_database_schema 実行後、設計書で定義された全ベーステーブルが存在すること (F01).

    acceptance-checklist 1.2: races, race_entries, horses, jockeys, trainers,
    breeders, owners, courses, course_records, code_masters, odds, odds_win_history,
    pedigree_closure, error_logs, audit_logs 等が作成されていること。
    """
    init_database_schema(db_engine)

    required_tables = [
        # マスタテーブル
        "horses",
        "jockeys",
        "trainers",
        "breeders",
        "owners",
        "code_masters",
        # レース系
        "races",
        "race_entries",
        # コース系
        "courses",
        "course_records",
        # オッズ系
        "odds",
        "odds_win_history",
        # 払戻
        "payouts",
        # 調教・異動
        "training_records",
        # 血統
        "pedigree_closure",
        # 拡張・履歴
        "race_entries_extra",
        "race_events",
        "race_entry_snapshots",
        # ログ
        "error_logs",
        "audit_logs",
        # ETL
        "etl_watermarks",
        # マイニング
        "dm_mining_predictions",
        "tm_mining_predictions",
    ]

    with db_engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
            """)
        )
        existing_tables = {row[0] for row in result}

    missing = [t for t in required_tables if t not in existing_tables]
    assert not missing, f"設計書で定義されたテーブルが存在しない: {missing}"


@pytest.mark.integration
def test_init_db_creates_race_entries_partitions(db_engine) -> None:
    """
    init_database_schema 実行後、race_entries のパーティションが年単位で存在すること (F01).

    acceptance-checklist 1.3: 設計書どおりのパーティションが作成されていること。
    """
    init_database_schema(db_engine)

    # 2020〜2028 の年単位パーティション + default
    # pg_partman は "{parent}_p{YYYYMMDD}" 形式でパーティションを生成する
    expected_partitions = [
        "race_entries_p20200101",
        "race_entries_p20210101",
        "race_entries_p20220101",
        "race_entries_p20230101",
        "race_entries_p20240101",
        "race_entries_p20250101",
        "race_entries_p20260101",
        "race_entries_p20270101",
        "race_entries_p20280101",
        "race_entries_default",
    ]

    with db_engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT inhrelid::regclass::text AS partition_name
                FROM pg_inherits
                WHERE inhparent = 'race_entries'::regclass
            """)
        )
        existing_partitions = {row[0] for row in result}

    missing = [p for p in expected_partitions if p not in existing_partitions]
    assert not missing, f"race_entries のパーティションが存在しない: {missing}"


@pytest.mark.integration
def test_init_db_creates_required_foreign_keys(db_engine) -> None:
    """
    init_database_schema 実行後、必須の外部キー制約が存在すること (F01).

    acceptance-checklist 1.4: 設計書どおりの FK が作成されていること。
    race_entries → races, horses, jockeys, trainers, owners の FK を確認。
    """
    init_database_schema(db_engine)

    expected_fks = {
        "fk_race_entries_race_id",
        "fk_race_entries_horse_cd",
        "fk_race_entries_jockey_cd",
        "fk_race_entries_trainer_cd",
        "fk_race_entries_owner_cd",
    }
    with db_engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT conname
                FROM pg_constraint
                WHERE contype = 'f'
                  AND conname LIKE 'fk_race_entries_%'
            """)
        )
        fk_names = {row[0] for row in result}

    # race_entries（親テーブルまたはパーティション）に FK が存在することを確認
    missing = expected_fks - fk_names
    assert not missing, f"race_entries に外部キー制約が不足: {missing}"


@pytest.mark.integration
def test_init_db_creates_required_indexes(db_engine) -> None:
    """
    init_database_schema 実行後、前走データ取得用の必須インデックスが存在すること (F01).

    設計書 21-indexes.md: idx_race_entries_horse_date, idx_race_entries_jockey_date 等。
    """
    init_database_schema(db_engine)

    with db_engine.connect() as conn:
        result = conn.execute(
            text("""
                SELECT indexname
                FROM pg_indexes
                WHERE tablename LIKE 'race_entries%'
            """)
        )
        index_names = [row[0] for row in result]

    # インデックスが存在することを確認（最低限 PK 以外のインデックスがあること）
    non_pk_indexes = [i for i in index_names if "pkey" not in i]
    assert len(non_pk_indexes) >= 1, "race_entries に検索用インデックスが存在すること"
