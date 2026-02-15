"""ビュー・MV 再設計: data_division フィルタ追加・CURRENT_DATE 依存 MV 廃止.

再設計書: docs/database/33_view_mv_redesign.md

全 MV に data_division IN ('7','6') ベースライン条件を追加するため、
既存の MV・ビュー・プロシージャを DROP する。
新しい定義は apply-views（schemas/views.sql）で再作成する。

適用後の手順:
  1. uv run alembic upgrade head
  2. uv run jvstable apply-views
  3. uv run jvstable refresh-statistics

Revision ID: 001
Revises:
Create Date: 2026-02-15
"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "001"
down_revision = None
branch_labels = None
depends_on = None

# ---------------------------------------------------------------------------
# 廃止対象の MV（CURRENT_DATE 依存）
# ---------------------------------------------------------------------------
_DEPRECATED_MVS = [
    "mv_horse_statistics_recent",
    "mv_jockey_statistics_period",
]

# ---------------------------------------------------------------------------
# リビルド対象の MV（ベースライン条件変更のため DROP → apply-views で再作成）
# ---------------------------------------------------------------------------
_REBUILD_MVS = [
    "mv_ml_features",
    "mv_horse_statistics",
    "mv_jockey_statistics",
    "mv_trainer_statistics",
    "mv_jockey_trainer_statistics",
    "mv_jockey_course_statistics",
    "mv_broodmare_sire_statistics",
    "mv_sire_statistics",
    "mv_horse_course_statistics",
    "mv_trainer_course_statistics",
    "mv_sire_course_statistics",
]

# ---------------------------------------------------------------------------
# 廃止対象のビュー
# ---------------------------------------------------------------------------
_DROP_VIEWS = [
    "v_ml_entry_all_features",
]


def upgrade() -> None:
    """旧 MV・ビュー・プロシージャを DROP する.

    新しい定義は apply-views で再作成する。
    """
    # Phase 1: 旧ビューの DROP（MV に依存するため先に削除）
    for view_name in _DROP_VIEWS:
        op.execute(f"DROP VIEW IF EXISTS {view_name} CASCADE")

    # Phase 2: 廃止 MV の DROP
    for mv_name in _DEPRECATED_MVS:
        op.execute(f"DROP MATERIALIZED VIEW IF EXISTS {mv_name} CASCADE")

    # Phase 3: リビルド対象 MV の DROP（CASCADE でインデックスも削除）
    for mv_name in _REBUILD_MVS:
        op.execute(f"DROP MATERIALIZED VIEW IF EXISTS {mv_name} CASCADE")

    # Phase 4: 旧プロシージャの DROP（新定義は apply-views で再作成）
    op.execute("DROP PROCEDURE IF EXISTS refresh_all_statistics()")

    # Phase 5: 旧関数の DROP（念のため）
    op.execute("DROP FUNCTION IF EXISTS fn_horse_recent_stats(varchar, date, int)")
    op.execute("DROP FUNCTION IF EXISTS fn_jockey_recent_stats(varchar, date, int)")


def downgrade() -> None:
    """ロールバック: 旧 MV・ビュー・プロシージャを DROP する.

    旧定義は旧バージョンの views.sql で再作成する必要がある。
    手順: downgrade 後に旧 views.sql を apply-views で適用すること。
    """
    # 新しいビュー・関数を DROP
    op.execute("DROP VIEW IF EXISTS v_ml_entry_all_features_legacy CASCADE")
    op.execute("DROP VIEW IF EXISTS v_ml_train_dataset CASCADE")
    op.execute("DROP VIEW IF EXISTS v_ml_features CASCADE")
    op.execute("DROP FUNCTION IF EXISTS fn_horse_recent_stats(varchar, date, int)")
    op.execute("DROP FUNCTION IF EXISTS fn_jockey_recent_stats(varchar, date, int)")

    # リビルド対象 MV を DROP（旧 views.sql で再作成するため）
    for mv_name in _REBUILD_MVS:
        op.execute(f"DROP MATERIALIZED VIEW IF EXISTS {mv_name} CASCADE")

    # プロシージャを DROP（旧定義で再作成するため）
    op.execute("DROP PROCEDURE IF EXISTS refresh_all_statistics()")
