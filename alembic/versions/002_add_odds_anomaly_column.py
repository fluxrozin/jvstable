"""race_entries に odds_anomaly カラムを追加.

Revision ID: 002_odds_anomaly
Revises: baseline_001
Create Date: 2026-02-05

オッズ異常検知結果を保存するためのカラムを追加する。
- 'drop': 急落（60分前→30分前で-50%以上）
- 'surge': 急騰（60分前→30分前で+100%以上）
- NULL: 正常（異常なし）
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002_odds_anomaly"
down_revision: Union[str, None] = "baseline_001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """race_entries テーブルに odds_anomaly カラムを追加."""
    op.add_column(
        "race_entries",
        sa.Column(
            "odds_anomaly",
            sa.VARCHAR(10),
            nullable=True,
            comment="オッズ異常検知結果（'drop':急落, 'surge':急騰, NULL:正常）",
        ),
    )


def downgrade() -> None:
    """odds_anomaly カラムを削除."""
    op.drop_column("race_entries", "odds_anomaly")
