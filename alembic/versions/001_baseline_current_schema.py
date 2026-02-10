"""ベースライン（現行 init.sql 相当のスキーマ状態）.

Revision ID: baseline_001
Revises:
Create Date: 2026-02-10

既存DBは init-db または手動でこのスキーマになっている想定。
新規環境は init-db（schemas/init.sql）で作成し、本リビジョンを stamp する。
以降のリビジョン（002_...）で ALTER 等を追加する。

スカッシュ履歴（このベースラインに統合済み）:
- 002_add_odds_anomaly_column: race_entries.odds_anomaly 追加
- 003_add_race_name_netkeiba: races.race_name_netkeiba 追加
- 004_add_discourse_evaluation: race_entries_extra.discourse_evaluation 追加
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
