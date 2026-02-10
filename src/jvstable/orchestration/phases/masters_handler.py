"""マスタレコード（BR/BN/KS/CH/UM/RC）ハンドラ.

実装は _handlers.py に残存（テストがモジュールレベル属性をパッチしているため）。
テストリファクタリング（Phase 9-11）完了後にこちらへ実装を移行する。
"""

from jvstable.orchestration.phases._handlers import handle_master_record

__all__ = ["handle_master_record"]
