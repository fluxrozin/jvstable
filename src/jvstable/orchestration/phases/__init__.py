"""フェーズ別レコードハンドラパッケージ.

ETL 処理の _read_and_save_data から phase 別のハンドラロジックを分離する。
- PhaseContext: フェーズごとのバッファと状態を管理
- handle_*: レコード種別ごとのハンドラ関数
"""

from jvstable.orchestration.phases._context import PhaseContext
from jvstable.orchestration.phases._handlers import (
    handle_courses_record,
    handle_master_record,
    handle_mining_record,
    handle_odds_record,
    handle_race_record,
    handle_training_record,
)

__all__ = [
    "PhaseContext",
    "handle_courses_record",
    "handle_master_record",
    "handle_mining_record",
    "handle_odds_record",
    "handle_race_record",
    "handle_training_record",
]
