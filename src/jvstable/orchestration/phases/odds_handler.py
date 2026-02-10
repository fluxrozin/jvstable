"""オッズレコード（O1〜O4, HR, H1, H6）ハンドラ.

実装は _handlers.py に残存（テストがモジュールレベル属性をパッチしているため）。
テストリファクタリング（Phase 9-11）完了後にこちらへ実装を移行する。
"""

from jvstable.orchestration.phases._handlers import handle_odds_record

__all__ = ["handle_odds_record"]
