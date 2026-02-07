"""race_entries_extra に discourse_evaluation カラムを追加.

Revision ID: 004_discourse_evaluation
Revises: 003_race_name_netkeiba
Create Date: 2026-02-07

関係者談話に基づく評価（談話評価）を保存するためのカラムを追加する。
netkeiba 等のスクレイピングで取得した評価を格納する。
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "004_discourse_evaluation"
down_revision: Union[str, None] = "003_race_name_netkeiba"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """race_entries_extra テーブルに discourse_evaluation カラムを追加."""
    op.add_column(
        "race_entries_extra",
        sa.Column(
            "discourse_evaluation",
            sa.VARCHAR(20),
            nullable=True,
            comment="談話評価（関係者談話に基づく評価）",
        ),
    )


def downgrade() -> None:
    """discourse_evaluation カラムを削除."""
    op.drop_column("race_entries_extra", "discourse_evaluation")
