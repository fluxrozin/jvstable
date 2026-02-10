"""jvlink-bridge.exe プロセスライフサイクル管理.

実装は jra_api.py に残存（テストがモジュールレベル属性をパッチしているため）。
テストリファクタリング（Phase 9-11）完了後にこちらへ実装を移行する。
"""

from jvstable.infra.jra_api import BridgeProcessManager

__all__ = ["BridgeProcessManager"]
