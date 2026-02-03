"""ベースライン（現行 init.sql 相当のスキーマ状態）.

Revision ID: baseline_001
Revises:
Create Date: 2025-02-03

既存DBは init-db または手動でこのスキーマになっている想定。
新規環境は init-db（schemas/init.sql）で作成し、本リビジョンを stamp する。
以降のリビジョン（002_...）で ALTER 等を追加する。
"""

from typing import Sequence, Union

# revision identifiers, used by Alembic.
revision: str = "baseline_001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """現行スキーマは init-db（init.sql）で作成するため、ここでは何もしない。"""
    pass


def downgrade() -> None:
    """ベースラインの downgrade は行わない。"""
    pass
