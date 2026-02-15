"""race_entries.odds_anomaly を VARCHAR(10) から JSONB に変更.

6点キャプチャ（0B41 時系列オッズ）対応により、
単純な 'drop'/'surge' 文字列から多次元特徴量を格納する JSONB に拡張する。

既存の VARCHAR 値は {"type": "<value>"} 形式に変換される。

Revision ID: 002
Revises: 001
Create Date: 2026-02-15
"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """odds_anomaly を VARCHAR(10) → JSONB に変換する."""
    # race_entries はパーティションテーブルのため、
    # ALTER COLUMN TYPE は親テーブルに対して実行すれば全子テーブルに伝播する
    op.execute("""
        ALTER TABLE race_entries
        ALTER COLUMN odds_anomaly TYPE JSONB
        USING CASE
            WHEN odds_anomaly IS NOT NULL
            THEN jsonb_build_object('type', odds_anomaly::text)
            ELSE NULL
        END
    """)


def downgrade() -> None:
    """odds_anomaly を JSONB → VARCHAR(10) に戻す."""
    op.execute("""
        ALTER TABLE race_entries
        ALTER COLUMN odds_anomaly TYPE VARCHAR(10)
        USING (odds_anomaly->>'type')::VARCHAR(10)
    """)
