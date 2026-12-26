"""存股規則靜態設定。移植自 0511/0520 的 config.py（兩邊內容等價，見 Phase 1
規格書「實作前提」第 3 點），去掉 Streamlit secrets 讀取，改讀 app.config。
"""
from __future__ import annotations

from app.config import DCA_AMOUNT, TAIEX_SYMBOL

PORTFOLIO_SYMBOLS = ["006208.TW", "00675L.TW", "00757.TW", "009811.TW"]

SYMBOL_NAMES = {
    "006208.TW": "富邦台50",
    "00675L.TW": "台灣正2",
    "00757.TW": "統一FANG+",
    "009811.TW": "統一美國50",
    "CASH": "現金 (TWD)",
}

# Rules state machine（台股配色：多頭紅、空頭綠）
RULES = {
    "bull": {
        "label": "多頭",
        "desc": "多頭市場 — 價格站上年線（200MA）連續 3 日",
        "color": "#c62828",
        "vrect_opacity": 0.12,
        "drawdown_threshold": None,
        "requires_below_200ma": False,
    },
    "rule1": {
        "label": "規則一",
        "desc": "趨勢轉弱 — 價格同時跌破 200MA 與 60MA，連續 3 日",
        "color": "#66bb6a",
        "vrect_opacity": 0.18,
        "drawdown_threshold": None,
        "requires_below_200ma": True,
    },
    "rule2": {
        "label": "規則二",
        "desc": "修正盤 — 從高點回撤 ≥ 20%（單日生效）",
        "color": "#388e3c",
        "vrect_opacity": 0.30,
        "drawdown_threshold": 20.0,
    },
    "rule3": {
        "label": "規則三",
        "desc": "空頭市場 — 從高點回撤 ≥ 30%（單日生效）",
        "color": "#1b5e20",
        "vrect_opacity": 0.45,
        "drawdown_threshold": 30.0,
    },
    "rule4": {
        "label": "規則四",
        "desc": "恐慌殺盤 — 從高點回撤 ≥ 40%（單日生效）",
        "color": "#00c853",
        "vrect_opacity": 0.60,
        "drawdown_threshold": 40.0,
        "special_action": "出清全部 006208 → 買入 00675L；美股目標鎖定 00757",
    },
}

RULE_RATIOS = {
    "bull": {"leverage": 0.00, "us": 0.00, "cash": 0.00},
    "rule1": {"leverage": 0.20, "us": 0.20, "cash": 0.60},
    "rule2": {"leverage": 0.30, "us": 0.30, "cash": 0.40},
    "rule3": {"leverage": 0.40, "us": 0.40, "cash": 0.20},
    "rule4": {"leverage": 0.50, "us": 0.50, "cash": 0.00},
}

# US equity symbol for trading position (Rules 1-3); Rule 4 = same
# 009811 is DCA-only — never in trading/rebalancing targets
US_EQUITY_POOL = ["00757.TW"]
US_EQUITY_RULE4 = "00757.TW"

# Rule severity: higher = deeper / more defensive
RULE_SEVERITY = {"bull": 0, "rule1": 1, "rule2": 2, "rule3": 3, "rule4": 4}

__all__ = [
    "TAIEX_SYMBOL", "DCA_AMOUNT", "PORTFOLIO_SYMBOLS", "SYMBOL_NAMES",
    "RULES", "RULE_RATIOS", "US_EQUITY_POOL", "US_EQUITY_RULE4", "RULE_SEVERITY",
]
