"""存股操作模組的協調層：把 0511 app.py 裡混在一起的 Streamlit 畫面邏輯
拆成純函式，對應 Phase 1 規格書的 /position/* 回應格式。
"""
from __future__ import annotations

import pandas as pd

from app.position import data, notifier, strategy
from app.position.rules_config import (
    DCA_AMOUNT,
    RULE_RATIOS,
    RULE_SEVERITY,
    RULES,
    SYMBOL_NAMES,
)

# 009811 是 DCA 專用部位，不納入交易再平衡——與 0511 app.py 的 us_weights 一致
EFF_US_W = {"00757.TW": 1.0}
N_CONFIRM = 3


def _compute_confirmed_rules(ind: dict) -> pd.DataFrame:
    df_conf = ind["df"].copy()
    df_conf["MA60"] = df_conf["Close"].rolling(60, min_periods=1).mean()
    df_conf["High52W"] = df_conf["Close"].rolling(252, min_periods=1).max()
    df_conf["DD"] = (df_conf["Close"] - df_conf["High52W"]) / df_conf["High52W"] * 100
    df_conf["AbvMA"] = df_conf["Close"] > df_conf["MA200"]
    df_conf["AbvMA60"] = df_conf["Close"] > df_conf["MA60"]
    df_conf["RawRule"] = df_conf.apply(
        lambda r: strategy.get_current_rule(bool(r["AbvMA"]), float(r["DD"])), axis=1
    )
    df_conf["ConfRule"] = strategy.apply_confirmation_filter(
        df_conf["RawRule"], N_CONFIRM, above_60ma=df_conf["AbvMA60"]
    )
    return df_conf


def _find_trigger_date(df_conf: pd.DataFrame, target_rule: str) -> str | None:
    if target_rule == notifier.get_deepest_rule():
        saved = notifier.get_deepest_rule_date()
        if saved:
            return saved
    prev_r, trig_dt = None, None
    for dt, r in df_conf["ConfRule"].items():
        if r == target_rule and prev_r != target_rule:
            trig_dt = dt
        prev_r = r
    return trig_dt.strftime("%Y-%m-%d") if trig_dt is not None else None


def _compute_holding(rule_key: str, df_conf: pd.DataFrame) -> dict:
    deepest = notifier.get_deepest_rule()

    if rule_key == "bull":
        held_rule = deepest or notifier.get_last_non_bull_rule()
        if held_rule:
            return {
                "mode": "held",
                "trigger_date": _find_trigger_date(df_conf, held_rule),
                "allocation": strategy.build_target_allocation(held_rule, EFF_US_W),
            }
        return {"mode": "none", "trigger_date": None, "allocation": {}}

    curr_sev = RULE_SEVERITY.get(rule_key, 0)
    deepest_sev = RULE_SEVERITY.get(deepest or rule_key, 0)
    is_recover = bool(deepest) and deepest_sev > curr_sev

    if is_recover:
        return {
            "mode": "held",
            "trigger_date": _find_trigger_date(df_conf, deepest),
            "allocation": strategy.build_target_allocation(deepest, EFF_US_W),
        }
    return {
        "mode": "rebalance_target",
        "trigger_date": None,
        "allocation": strategy.build_target_allocation(rule_key, EFF_US_W),
    }


def get_summary() -> dict:
    df_raw = data.fetch_taiex()
    ind = data.compute_indicators(df_raw)
    df_conf = _compute_confirmed_rules(ind)
    rule_key = df_conf["ConfRule"].iloc[-1]
    rule_info = RULES[rule_key]

    changed, direction, prev_rule_key = notifier.track_rule_change(rule_key)
    if changed:
        notifier.check_and_notify(rule_key, prev_rule_key, direction, ind)

    abs_dd = abs(ind["drawdown_pct"])
    checks = [
        {"label": "價格跌破年線（規則一）", "triggered": not ind["above_200ma"], "threshold": None},
        {"label": "回撤 ≥ 20%（規則二）", "triggered": abs_dd >= 20, "threshold": 20.0},
        {"label": "回撤 ≥ 30%（規則三）", "triggered": abs_dd >= 30, "threshold": 30.0},
        {"label": "回撤 ≥ 40%（規則四）", "triggered": abs_dd >= 40, "threshold": 40.0},
    ]

    return {
        "as_of": df_raw.index[-1].strftime("%Y-%m-%d"),
        "taiex": {
            "price": ind["price"], "ma200": ind["ma200"], "high_52w": ind["high_52w"],
            "drawdown_pct": ind["drawdown_pct"], "above_200ma": ind["above_200ma"],
        },
        "rule": {
            "key": rule_key, "label": rule_info["label"], "desc": rule_info["desc"],
            "color": rule_info["color"], "special_action": rule_info.get("special_action"),
        },
        "checks": checks,
        "holding": _compute_holding(rule_key, df_conf),
    }


def get_chart(range_days: int = 150) -> dict:
    df_raw = data.fetch_taiex()
    ind = data.compute_indicators(df_raw)
    df_chart = df_raw.iloc[-range_days:].copy()
    ma200_series = df_chart["Close"].rolling(200, min_periods=1).mean()

    candles = [
        {
            "date": idx.strftime("%Y-%m-%d"),
            "open": float(row["Open"]), "high": float(row["High"]),
            "low": float(row["Low"]), "close": float(row["Close"]),
            "volume": int(row["Volume"]),
        }
        for idx, row in df_chart.iterrows()
    ]
    ma200 = [
        {"date": idx.strftime("%Y-%m-%d"), "value": float(v)}
        for idx, v in ma200_series.items()
    ]
    return {"candles": candles, "ma200": ma200, "high_52w": ind["high_52w"]}


def get_dca() -> dict:
    df_raw = data.fetch_taiex()
    ind = data.compute_indicators(df_raw)
    df_conf = _compute_confirmed_rules(ind)
    rule_key = df_conf["ConfRule"].iloc[-1]
    etf_px = data.fetch_etf_prices()

    dca_rows = strategy.get_dca_instruction(rule_key, etf_px, EFF_US_W, DCA_AMOUNT)
    instructions = [
        {
            "symbol": row["symbol"], "name": SYMBOL_NAMES.get(row["symbol"], row["symbol"]),
            "amount": row["amount"], "units": row["units"], "shares": row["shares"], "price": row["price"],
        }
        for row in dca_rows
    ]
    special_note = None
    if rule_key == "rule4":
        special_note = "規則四：DCA 改為 台灣正2（00675L）+ 統一FANG+（00757）各 50%；出清全部 006208"

    return {"budget_twd": DCA_AMOUNT, "instructions": instructions, "special_note": special_note}


def get_rules_table() -> list[dict]:
    ref = []
    for key, r in RULES.items():
        ratio = RULE_RATIOS[key]
        if key == "bull":
            action_timing = "只做 DCA，不調整交易部位"
        elif key == "rule1":
            action_timing = "▶ 多頭後首次觸發 → 再平衡（新循環開始）"
        else:
            action_timing = "▶ 首次突破本循環最深記錄 → 再平衡；恢復途中 → 維持最深持倉，不調整"

        ref.append({
            "key": key,
            "label": r["label"],
            "desc": r["desc"],
            "action_timing": action_timing,
            "trading_allocation": None if key == "bull" else {
                "00675L.TW": ratio["leverage"], "00757.TW": ratio["us"], "CASH": ratio["cash"],
            },
            "dca_allocation": {
                "006208.TW": "全數出清" if key == "rule4" else "每月 DCA 50%",
                "009811.TW": "停止，改 DCA 00675L+00757 各50%" if key == "rule4" else "每月 DCA 50%",
            },
        })
    return ref


def get_backtest(year: int, use_filter: bool) -> dict:
    df_raw = data.fetch_taiex()
    df_bt = df_raw.copy()
    df_bt["MA200"] = df_bt["Close"].rolling(200, min_periods=1).mean()
    df_bt["MA60"] = df_bt["Close"].rolling(60, min_periods=1).mean()
    df_bt["High52W"] = df_bt["Close"].rolling(252, min_periods=1).max()
    df_bt["DD"] = (df_bt["Close"] - df_bt["High52W"]) / df_bt["High52W"] * 100
    df_bt["AboveMA"] = df_bt["Close"] > df_bt["MA200"]
    df_bt["AboveMA60"] = df_bt["Close"] > df_bt["MA60"]
    df_bt["Rule"] = df_bt.apply(
        lambda r: strategy.get_current_rule(bool(r["AboveMA"]), float(r["DD"])), axis=1
    )

    # 3 日確認和「本輪最深規則」要用整段資料一路算下來，再切出這一年；
    # 先切年份再算，每年第一天確認天數和最深倉位都會被歸零
    df_bt["FilteredRule"] = strategy.apply_confirmation_filter(
        df_bt["Rule"], n_confirm=3, above_60ma=df_bt["AboveMA60"]
    )
    df_show = df_bt[df_bt.index.year == year].copy()
    if df_show.empty:
        return {"year": year, "use_filter": use_filter,
                "transition_count": {"raw": 0, "filtered": 0}, "transitions": [], "rule_bands": []}
    active_rule_col = "FilteredRule" if use_filter else "Rule"

    def _count_transitions(series: pd.Series) -> list[dict]:
        rows, prev = [], None
        cycle_deepest = series.iloc[0]
        for dt, r in series.items():
            if r != prev:
                if prev is not None:
                    deepest_sev = RULE_SEVERITY.get(cycle_deepest, 0)
                    curr_sev = RULE_SEVERITY.get(r, 0)
                    if prev == "bull":  # 從多頭掉進任何規則（含急跌直接到規則二～四）都是新的一輪
                        cycle_deepest, is_deepen = r, True
                    elif curr_sev > deepest_sev:
                        cycle_deepest, is_deepen = r, True
                    else:
                        is_deepen = False

                    ratio = RULE_RATIOS.get(r, {})
                    if is_deepen and r != "bull":
                        action = "▶ 再平衡"
                        allocation = (f"00675L {ratio.get('leverage', 0) * 100:.0f}% / "
                                      f"00757 {ratio.get('us', 0) * 100:.0f}% / "
                                      f"現金 {ratio.get('cash', 0) * 100:.0f}%")
                    elif r == "bull":
                        action, allocation = "↑ 返多頭", "維持持倉"
                    else:
                        action, allocation = "↓ 恢復中", "維持持倉"

                    rows.append({
                        "date": dt.strftime("%Y-%m-%d"),
                        "from": prev, "to": r,
                        "taiex": float(df_bt.loc[dt, "Close"]),
                        "drawdown_pct": float(df_bt.loc[dt, "DD"]),
                        "action": action,
                        "allocation": allocation,
                    })
                prev = r
        return [x for x in rows if x["date"][:4] == str(year)]

    raw_trans = _count_transitions(df_bt["Rule"])
    filtered_trans = _count_transitions(df_bt["FilteredRule"])
    active_trans = filtered_trans if use_filter else raw_trans

    bands = []
    run_start = df_show.index[0]
    run_key = df_show[active_rule_col].iloc[0]
    for dt, r in df_show[active_rule_col].items():
        if r != run_key:
            bands.append({"start": run_start.strftime("%Y-%m-%d"), "end": dt.strftime("%Y-%m-%d"), "rule": run_key})
            run_start, run_key = dt, r
    bands.append({
        "start": run_start.strftime("%Y-%m-%d"),
        "end": df_show.index[-1].strftime("%Y-%m-%d"),
        "rule": run_key,
    })

    return {
        "year": year, "use_filter": use_filter,
        "transition_count": {"raw": len(raw_trans), "filtered": len(filtered_trans)},
        "transitions": active_trans,
        "rule_bands": bands,
    }
