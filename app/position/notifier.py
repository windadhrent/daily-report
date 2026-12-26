"""存股規則切換狀態追蹤與 LINE 推播。

以 0520 的 lib/trading_notifier.py 為準，不是 0511 的 notifier.py——0511
用 LINE `broadcast` 端點（推給所有加這個 Bot 的人），0520 用 `push` 端點指定
LINE_USER_ID（只推給你自己），這才是跟晨報模組一致、正確的做法。詳見
Phase 1 規格書「實作前提」第 3 點。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import requests

from app import config
from app.config import DATA_DIR
from app.position.rules_config import RULES, RULE_SEVERITY

STATE_FILE: Path = DATA_DIR / "position_state.json"
NOTIFY_SETTINGS_FILE: Path = DATA_DIR / "position_notify_settings.json"


def load_state() -> dict:
    if STATE_FILE.exists():
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"last_rule": None, "last_non_bull_rule": None, "deepest_rule": None, "deepest_rule_date": None}


def save_state(state: dict) -> None:
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def get_last_non_bull_rule() -> str | None:
    return load_state().get("last_non_bull_rule")


def get_deepest_rule() -> str | None:
    return load_state().get("deepest_rule")


def get_deepest_rule_date() -> str | None:
    return load_state().get("deepest_rule_date")


# ── 推播開關（對應 Phase 1 規格書 POST /position/notify-toggle）───────────────

def get_notify_enabled() -> bool:
    if NOTIFY_SETTINGS_FILE.exists():
        with open(NOTIFY_SETTINGS_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("enabled", True)
    return True


def set_notify_enabled(enabled: bool) -> None:
    with open(NOTIFY_SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump({"enabled": enabled}, f, ensure_ascii=False, indent=2)


def _send_line(message: str) -> bool:
    if not config.LINE_CHANNEL_TOKEN:
        return False
    try:
        r = requests.post(
            "https://api.line.me/v2/bot/message/push",
            headers={"Authorization": f"Bearer {config.LINE_CHANNEL_TOKEN}", "Content-Type": "application/json"},
            json={"to": config.LINE_USER_ID, "messages": [{"type": "text", "text": message}]},
            timeout=10,
        )
        return r.status_code == 200
    except Exception:
        return False


def track_rule_change(current_rule: str) -> tuple[bool, str, str | None]:
    """更新持久狀態，回傳 (changed, direction, prev_rule)。
    direction: "deepen"（加深/新循環）| "recover"（恢復）| "same"（未變）。"""
    state = load_state()
    prev_rule = state.get("last_rule")
    if prev_rule == current_rule:
        return False, "same", prev_rule

    prev_sev = RULE_SEVERITY.get(prev_rule or "bull", 0)
    curr_sev = RULE_SEVERITY.get(current_rule, 0)
    direction = "deepen" if curr_sev > prev_sev else "recover"

    today = date.today().isoformat()
    if (prev_rule == "bull" or prev_rule is None) and current_rule != "bull":
        # 從多頭掉進任何規則都是新的一輪（急跌可能跳過規則一直接到規則二～四），不能沿用上一輪的最深規則
        state["deepest_rule"] = current_rule
        state["deepest_rule_date"] = today
        direction = "deepen"
    elif direction == "deepen":
        deepest = state.get("deepest_rule")
        deepest_sev = RULE_SEVERITY.get(deepest or "bull", 0)
        if curr_sev > deepest_sev:
            state["deepest_rule"] = current_rule
            state["deepest_rule_date"] = today

    if prev_rule and prev_rule != "bull":
        state["last_non_bull_rule"] = prev_rule
    state["last_rule"] = current_rule
    save_state(state)
    return True, direction, prev_rule


def check_and_notify(current_rule: str, prev_rule: str | None, direction: str, indicators: dict) -> bool:
    if direction == "same" or not get_notify_enabled():
        return False
    state = load_state()
    rule_info = RULES[current_rule]
    prev_label = RULES[prev_rule]["label"] if prev_rule and prev_rule in RULES else "—"
    deepest = state.get("deepest_rule") or current_rule
    action_line = (f"▶ 請再平衡至{rule_info['label']}配置"
                   if direction == "deepen"
                   else f"▶ 維持{RULES[deepest]['label']}持倉，不調整")

    msg = (
        f"[存股操作 再平衡警示]\n"
        f"{prev_label} → {rule_info['label']}\n"
        f"條件：{rule_info['desc']}\n\n"
        f"TAIEX：{indicators['price']:,.0f}\n"
        f"200MA：{indicators['ma200']:,.0f}\n"
        f"52W高點：{indicators['high_52w']:,.0f}\n"
        f"回撤：{indicators['drawdown_pct']:.1f}%\n\n"
        f"{action_line}"
    )
    if direction == "deepen" and "special_action" in rule_info:
        msg += f"\n\n⚠ {rule_info['special_action']}"
    _send_line(msg)
    return True
