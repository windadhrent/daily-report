"""共用 Jinja2 樣板環境。頁面路由直接呼叫各模組的 service 函式拿資料，
不透過 HTTP 自己呼自己的 API——同一個行程內沒有理由多繞一層網路。
"""
from __future__ import annotations

from pathlib import Path

from fastapi.templating import Jinja2Templates

WEB_DIR = Path(__file__).resolve().parent.parent.parent / "web"
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))
