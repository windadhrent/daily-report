"""存股規則引擎。移植自 0511 strategy.py，拿掉沒被任何畫面呼叫的
compute_rebalance()（見 Phase 1 規格書「實作前提」第 3 點——兩邊 app.py
都沒接這個函式，是沒完成的功能，不遷移）。
"""
from __future__ import annotations

import pandas as pd

from app.position.rules_config import (
    DCA_AMOUNT,
    RULE_RATIOS,
    US_EQUITY_POOL,
    US_EQUITY_RULE4,
)

LOT_SIZE = 1000  # 台股 1 張 = 1000 股，yfinance 報的是每股價格


# ── State detection ───────────────────────────────────────────────────────────

def get_current_rule(above_200ma: bool, drawdown_pct: float) -> str:
    """Drawdown rules take priority over the 200MA rule.
    drawdown_pct is negative (e.g. -25 means 25% below peak)."""
    abs_dd = abs(drawdown_pct)
    if abs_dd >= 40:
        return "rule4"
    if abs_dd >= 30:
        return "rule3"
    if abs_dd >= 20:
        return "rule2"
    if not above_200ma:
        return "rule1"
    return "bull"


def apply_confirmation_filter(raw_rules: "pd.Series", n_confirm: int = 3,
                               above_60ma: "pd.Series | None" = None) -> "pd.Series":
    """只有 bull→rule1（跌破 200MA）需要連續 n_confirm 日確認，且同時需跌破 60MA。
    其餘所有規則切換（回撤觸發 rule2/3/4 及任何返多頭）均為單日生效。"""
    confirmed = []
    current = raw_rules.iloc[0]
    for i in range(len(raw_rules)):
        candidate = raw_rules.iloc[i]
        if current == "bull" and candidate == "rule1":
            if i >= n_confirm - 1:
                window = raw_rules.iloc[i - n_confirm + 1: i + 1]
                if window.nunique() == 1:
                    if above_60ma is None or not bool(above_60ma.iloc[i]):
                        current = candidate
        else:
            current = candidate
        confirmed.append(current)
    return pd.Series(confirmed, index=raw_rules.index)


# ── Target allocation builder ─────────────────────────────────────────────────

def build_target_allocation(rule_key: str,
                             us_weights: dict[str, float] | None = None) -> dict[str, float]:
    """Return {symbol: weight} that sums to 1.0. CASH is included as a symbol."""
    if rule_key == "bull":
        return {"006208.TW": 0.50, "009811.TW": 0.50, "CASH": 0.00}

    ratios = RULE_RATIOS[rule_key]
    alloc_lev = ratios["leverage"]
    alloc_us = ratios["us"]
    alloc_csh = ratios["cash"]

    result: dict[str, float] = {"00675L.TW": alloc_lev}

    if rule_key == "rule4":
        result[US_EQUITY_RULE4] = alloc_us
    else:
        if us_weights is None:
            n = len(US_EQUITY_POOL)
            us_weights = {s: 1 / n for s in US_EQUITY_POOL}
        for sym, w in us_weights.items():
            result[sym] = alloc_us * w

    result["CASH"] = alloc_csh
    return result


# ── DCA instruction ───────────────────────────────────────────────────────────

def get_dca_instruction(rule_key: str,
                         prices: dict[str, float],
                         us_weights: dict[str, float] | None = None,
                         dca_amount: float = DCA_AMOUNT) -> list[dict]:
    """DCA 永遠是 006208 + 009811 各 50%，與市場規則無關。
    唯一例外：規則四觸發時改為 00675L + 00757 各 50%（同時出清 006208）。"""
    if rule_key == "rule4":
        dca_alloc = {"00675L.TW": 0.5, "00757.TW": 0.5}
    else:
        dca_alloc = {"006208.TW": 0.5, "009811.TW": 0.5}

    result = []
    for sym, w in dca_alloc.items():
        amount = dca_amount * w
        price = prices.get(sym, 0)
        price_per_lot = price * LOT_SIZE
        zhang = int(amount / price_per_lot) if price_per_lot > 0 else 0
        shares = int(amount / price) if price > 0 else 0
        result.append({"symbol": sym, "amount": amount, "price": price, "units": zhang, "shares": shares})

    return result
