"""テンプレート設定."""

import unicodedata

from fastapi.templating import Jinja2Templates

# テンプレート設定
templates = Jinja2Templates(directory="src/jvstable/admin_ui/templates")


def _normalize_race_name(value: str) -> str:
    """レース名の全角英数字・記号を半角に変換する.

    - 全角英数字 → 半角英数字（NFKC正規化）
    - 全角ピリオド（．）→ 半角ピリオド + 半角スペース
    - 全角カンマ（，）→ 半角カンマ + 半角スペース
    - 全角括弧等はそのまま保持する
    """
    if not value:
        return value
    # 全角ピリオド・カンマを先に置換（NFKC で半角化される前にスペース付きにする）
    result = value.replace("\uff0e", ". ").replace("\uff0c", ", ")
    # NFKC で全角英数字→半角英数字に変換
    result = unicodedata.normalize("NFKC", result)
    return result


templates.env.filters["normalize_race_name"] = _normalize_race_name
