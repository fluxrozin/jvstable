"""レースレコード（RA/SE）ハンドラ.

実装は _handlers.py に残存（テストがモジュールレベル属性をパッチしているため）。
テストリファクタリング（Phase 9-11）完了後にこちらへ実装を移行する。
"""

from jvstable.orchestration.phases._handlers import (
    _race_in_date_range,
    handle_race_record,
)

__all__ = ["_race_in_date_range", "handle_race_record"]
