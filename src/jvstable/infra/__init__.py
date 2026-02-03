"""外部システムとの接続を担当するインフラストラクチャ層.

このパッケージには、外部API、COM、HTTP等への接続を行うモジュールを配置する。
差し替え可能にしたいもの、テスト時にモックしたいものをここに集約する。

依存の方向:
    infra/ → core/（必要なら）
    他のレイヤーから infra/ への依存は許可される
"""

from jvstable.infra.jra_api import JRAVanAPI

__all__ = [
    "JRAVanAPI",
]
