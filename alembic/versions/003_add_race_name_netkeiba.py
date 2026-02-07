"""races に race_name_netkeiba カラムを追加.

Revision ID: 003_race_name_netkeiba
Revises: 002_odds_anomaly
Create Date: 2026-02-07

netkeiba 由来のレース名を保存するためのカラムを追加する。
全角12文字程度を想定し VARCHAR(24) で定義する。
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "003_race_name_netkeiba"
down_revision: Union[str, None] = "002_odds_anomaly"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """races テーブルに race_name_netkeiba カラムを追加."""
    op.add_column(
        "races",
        sa.Column(
            "race_name_netkeiba",
            sa.VARCHAR(24),
            nullable=True,
            comment="netkeiba由来レース名（全角12文字）",
        ),
    )


def downgrade() -> None:
    """race_name_netkeiba カラムを削除."""
    op.drop_column("races", "race_name_netkeiba")
