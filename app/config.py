"""環境變數集中管理。所有密鑰一律從環境變數讀取，不寫死在程式碼裡。

本機開發時建立一份 .env（可參考 .env.example），uvicorn 啟動前會自動載入。
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)

load_dotenv(BASE_DIR / ".env")


def _env(key: str, default: str = "") -> str:
    return os.environ.get(key, default)


# ── App 自身的認證 ──────────────────────────────────────────────────────────────
API_KEY = _env("APP_API_KEY")  # 手機端呼叫本 API 時帶的 X-API-Key

# ── LINE Bot（晨報／存股規則切換／美股研究 共用同一組） ──────────────────────────
LINE_CHANNEL_TOKEN = _env("LINE_CHANNEL_TOKEN")
LINE_USER_ID = _env("LINE_USER_ID")

# ── 晨報：GitHub Pages 部署 ──────────────────────────────────────────────────────
GITHUB_TOKEN = _env("GITHUB_TOKEN")
GITHUB_REPO = _env("GITHUB_REPO", "windadhrent/morning-report")
GITHUB_PAGES_URL = _env("GITHUB_PAGES_URL", "https://windadhrent.github.io/morning-report/")

# ── 晨報：Gmail 寄送（沿用既有 App Password 方式） ──────────────────────────────
GMAIL_SENDER = _env("GMAIL_SENDER")
GMAIL_APP_PASSWORD = _env("GMAIL_APP_PASSWORD")
GMAIL_RECIPIENTS = [r for r in _env("GMAIL_RECIPIENTS", GMAIL_SENDER).split(",") if r]

# ── 存股操作 ─────────────────────────────────────────────────────────────────────
TAIEX_SYMBOL = "^TWII"
DCA_AMOUNT = int(_env("DCA_AMOUNT", "10000"))  # TWD/month

# ── 美股研究：Gemini（深度解析／產業鏈定位／同族群市占） ─────────────────────────
GEMINI_API_KEY = _env("GEMINI_API_KEY")
GEMINI_MODEL = _env("GEMINI_MODEL", "gemini-2.5-flash")
