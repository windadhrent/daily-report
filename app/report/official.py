"""外資散戶期貨觀察：證交所、期交所公開資料（取代玩股網）。

欄位和原本 fetch_wantgoo_data 相同，頁面不用改。抓不到的區塊就不放，不拿舊資料頂替。
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

TAIFEX = "https://openapi.taifex.com.tw/v1/"
FINMIND = ("https://api.finmindtrade.com/api/v4/data?dataset=TaiwanFuturesInstitutionalInvestors"
           "&data_id=TX&start_date={a}&end_date={b}")
URLS = {
    "inst": "https://www.twse.com.tw/rwd/zh/fund/BFI82U?response=json&type=day",
    "margin": "https://www.twse.com.tw/rwd/zh/marginTrading/MI_MARGN?response=json&selectType=MS",
    "pc": TAIFEX + "PutCallRatio",
    "fut": TAIFEX + "MarketDataOfMajorInstitutionalTradersDetailsOfFuturesContractsBytheDate",
    "daily": TAIFEX + "DailyMarketReportFut",
}


def _n(text) -> float:
    return float(str(text).replace(",", ""))


def _get(url: str):
    for last in (False, True):
        try:
            r = requests.get(url, timeout=30)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as exc:
            if last:
                print("抓取失敗", url.split("?")[0], type(exc).__name__, flush=True)
    return None


def inst(raw) -> dict:
    net = {r[0]: _n(r[3]) / 1e8 for r in raw["data"]}
    return {"foreign": round(net["外資及陸資(不含外資自營商)"] + net.get("外資自營商", 0), 2),
            "trust": round(net["投信"], 2),
            "dealer": round(sum(v for k, v in net.items() if k.startswith("自營商")), 2),
            "total": round(net["合計"], 2)}


def margin(raw) -> dict:
    row = next(r for r in raw["tables"][0]["data"] if r[0].startswith("融資金額"))
    prev, cur = _n(row[4]) / 1e5, _n(row[5]) / 1e5  # 仟元 → 億
    return {"balance": round(cur, 2), "change": round(cur - prev, 2)}


def _slash(d: str) -> str:
    return f"{d[:4]}/{d[4:6]}/{d[6:]}"


def pc_ratio(raw) -> dict:
    r = max(raw, key=lambda x: x["Date"])
    return {"date": _slash(r["Date"]), "ratio": _n(r["PutCallOIRatio%"])}


def futures(raw, days: list[str], history: dict) -> list[dict]:
    """外資臺股期貨未平倉。官方只給最新一天，所以每天記進 history，最多列 5 天。
    days 是近期交易日；前一個交易日沒記到時，增減就留空，不跨日硬算。"""
    row = next(r for r in raw if r["ContractCode"] == "臺股期貨" and r["Item"].startswith("外資"))
    history[row["Date"]] = [int(_n(row["OpenInterest(Long)"])), int(_n(row["OpenInterest(Short)"]))]
    for old in sorted(history)[:-10]:
        del history[old]
    out = []
    for d in sorted(history, reverse=True)[:5]:
        lo, sh = history[d]
        earlier = [x for x in days if x < d]
        prev = history.get(max(earlier)) if earlier else None
        lc, sc = (lo - prev[0], sh - prev[1]) if prev else (None, None)
        out.append({"date": _slash(d), "long": lo, "long_chg": lc, "short": sh, "short_chg": sc,
                    "net": lo - sh, "net_chg": lc - sc if prev else None})
    return out


def retail(fut, daily, name: str, code: str) -> dict:
    """散戶＝全市場未平倉扣掉三大法人；多空比＝（多－空）÷全市場未平倉。"""
    rows = [r for r in fut if r["ContractCode"] == name]
    ois = [r for r in daily if r["Contract"] == code and r["TradingSession"] == "一般"
           and "/" not in r["ContractMonth(Week)"] and r["OpenInterest"] not in ("", "-")]
    if len(rows) != 3 or not ois or {r["Date"] for r in rows} != {r["Date"] for r in ois}:
        raise ValueError("兩份資料日期不同或不完整")
    oi = sum(int(_n(r["OpenInterest"])) for r in ois)
    lo = oi - sum(int(_n(r["OpenInterest(Long)"])) for r in rows)
    sh = oi - sum(int(_n(r["OpenInterest(Short)"])) for r in rows)
    return {"long": lo, "short": sh, "ratio": round((lo - sh) / oi * 100, 2)}


def lacking(days: list[str], history: dict) -> list[str]:
    """表格 5 天加上算增減要用的前一天，哪幾個交易日還沒有。最新一天由期交所提供，不算。"""
    return [d for d in sorted(days, reverse=True)[1:6] if d not in history]


def backfill(rows: list[dict], need: list[str], history: dict) -> None:
    """期交所公開資料只給最新一天，漏掉的交易日用 FinMind 補；已經有的不覆蓋。"""
    for r in rows:
        d = r["date"].replace("-", "")
        if d in need and r["institutional_investors"].startswith("外資"):
            history[d] = [int(r["long_open_interest_balance_volume"]), int(r["short_open_interest_balance_volume"])]


def build(raw: dict, history: dict) -> dict:
    days = [r["Date"] for r in raw.get("pc") or []]
    jobs = {
        "three_inst": lambda: inst(raw["inst"]),
        "margin": lambda: margin(raw["margin"]),
        "pc_ratio": lambda: pc_ratio(raw["pc"]),
        "futures": lambda: futures(raw["fut"], days, history),
        "retail_wmt": lambda: retail(raw["fut"], raw["daily"], "小型臺指期貨", "MTX"),
        "retail_wtm": lambda: retail(raw["fut"], raw["daily"], "微型臺指期貨", "TMF"),
    }
    out = {}
    for key, fn in jobs.items():
        try:
            out[key] = fn()
        except (KeyError, IndexError, TypeError, ValueError, StopIteration) as exc:
            print("沒有資料", key, type(exc).__name__, exc, flush=True)
    return out


def fetch(history_file: Path) -> dict:
    with ThreadPoolExecutor(len(URLS)) as ex:
        raw = dict(zip(URLS, ex.map(_get, URLS.values())))
    try:
        history = json.loads(history_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        history = {}
    need = lacking([r["Date"] for r in raw["pc"] or []], history)
    if need:
        a, b = min(need), max(need)
        got = _get(FINMIND.format(a=f"{a[:4]}-{a[4:6]}-{a[6:]}", b=f"{b[:4]}-{b[4:6]}-{b[6:]}")) or {}
        try:
            backfill(got.get("data") or [], need, history)
        except (KeyError, TypeError, ValueError) as exc:
            print("補不到前幾天", type(exc).__name__, flush=True)
    out = build(raw, history)
    history_file.parent.mkdir(exist_ok=True)
    history_file.write_text(json.dumps(history), encoding="utf-8")
    return out
