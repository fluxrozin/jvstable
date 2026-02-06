"""テンプレート設定."""

from fastapi.templating import Jinja2Templates

# テンプレート設定
templates = Jinja2Templates(directory="src/jvstable/admin_ui/templates")
