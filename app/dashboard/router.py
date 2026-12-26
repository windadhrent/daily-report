"""晨報＋存股合併的橫式整頁（給電腦大螢幕看，康和自動交易網頁的按鈕連到這裡）。

只新增，不改原本的晨報／存股頁：資料一律呼叫既有的 report/position service。
K 線的 200MA 用完整 5 年資料算（原本 position.get_chart 只拿最後 150 天去滾，
前段其實不是 200 日均線），規則底色用跟目前規則同一套的 3 日確認結果。
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Body, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse

from app.jobs.queue import create_job, get_job
from app.pages.templates import templates

router = APIRouter()

CHART_DAYS = 150
NOTES = [
    ("持倉繼承", "往下加深、第一次碰到更深的規則 → 再平衡到該規則配置；反彈恢復途中 → 維持本輪最深的倉位，不調整。"
                 "回到多頭後再跌破 200MA 觸發規則一 → 新的一輪，重新再平衡到規則一配置。"),
    ("時間濾波", "多頭 → 規則一需連續 3 個交易日跌破 200MA 且同時跌破 60MA 才確認；規則二／三／四及所有返多頭都是單日生效。"),
    ("DCA 部位獨立", "006208／009811 只做每月定期定額，不參與再平衡；唯一例外是規則四改變 DCA 標的。"),
]


def _latest_file():
    from app.config import DATA_DIR
    return DATA_DIR / "dashboard_latest.json"


def _report() -> dict | None:
    """這頁自己的晨報資料和原本晨報（report_latest.json）哪個新就用哪個。"""
    from app.report import service as report_service

    try:
        full = report_service.get_latest()
    except Exception:  # noqa: BLE001 — 壞檔就當沒有，頁面其他部分照常
        full = None
    light = None
    try:
        light = json.loads(_latest_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass

    def when(d):  # 沒時區的當台北時間，才能和有時區的比
        try:
            t = datetime.fromisoformat(d["generated_at"])
        except (KeyError, TypeError, ValueError):
            return None
        return t if t.tzinfo else t.replace(tzinfo=timezone(timedelta(hours=8)))
    cands = [(when(d), d) for d in (full, light) if isinstance(d, dict)]
    cands = [c for c in cands if c[0]]
    if not cands:
        return None
    return max(cands, key=lambda c: c[0])[1]


def refresh_light(progress=lambda msg: None) -> dict:
    """只抓這頁有顯示的：大盤指數與 MA 多空、資金水位、外資散戶期貨、台股族群。
    不抓新聞、FB、8zz、美股族群，也不發布 GitHub Pages／Gmail／LINE（那是原本晨報頁的完整流程）。"""
    from app.cache import cache
    from app.config import BASE_DIR
    from app.report import fetchers, official, strategy
    from app.report import service as report_service

    for fn in (fetchers.fetch_market_full, fetchers.fetch_all_markets_full,
               fetchers.fetch_cmoney_sectors):
        cache.clear_prefix(fn.cache_prefix)  # 按重新整理就要真的重抓，不吃 15 分～1 小時的快取

    progress("抓取指數資料…")
    markets = fetchers.fetch_all_markets_full()
    progress("抓取台股族群漲跌（CMoney）…")
    gainers, losers = fetchers.fetch_cmoney_sectors()
    progress("抓取外資散戶期貨資料（證交所、期交所）…")
    wantgoo = official.fetch(BASE_DIR / "state" / "futures_history.json")
    data = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "markets": report_service._build_markets(markets),
        "strategy": strategy.get_strategy(markets[0] if markets else None),
        "wantgoo": wantgoo,
        "sectors": {"tw_top": gainers[:5], "tw_bottom": losers[:5]},
    }
    _latest_file().parent.mkdir(parents=True, exist_ok=True)
    tmp = _latest_file().with_suffix(".part")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(_latest_file())
    return {"ok": True}


def _label(key: str) -> str:
    from app.position.rules_config import RULES
    return RULES.get(key, {}).get("label", key)


def _chart() -> dict:
    from app.position import data, service

    ind = data.compute_indicators(data.fetch_taiex())
    df = service._compute_confirmed_rules(ind).iloc[-CHART_DAYS:]
    candles = [[i.strftime("%Y-%m-%d"), round(r.Open), round(r.High), round(r.Low), round(r.Close)]
               for i, r in df.iterrows()]
    ma200 = [None if v != v else round(v) for v in df["MA200"]]
    bands, start, key = [], 0, df["ConfRule"].iloc[0]
    for n, r in enumerate(df["ConfRule"]):
        if r != key:
            bands.append([start, n - 1, key])
            start, key = n, r
    bands.append([start, len(df) - 1, key])
    return {"candles": candles, "ma200": ma200, "high_52w": round(ind["high_52w"]), "bands": bands}


def _backtest(year: int, use_filter: bool) -> dict:
    from app.position import service

    bt = service.get_backtest(year=year, use_filter=use_filter)
    rows = [{
        "date": t["date"], "from": _label(t["from"]), "to": _label(t["to"]),
        "taiex": round(t["taiex"]), "dd": round(t["drawdown_pct"], 1),
        "action": t["action"], "allocation": t["allocation"],
    } for t in bt["transitions"]]
    return {"year": year, "filter": use_filter, "raw": bt["transition_count"]["raw"],
            "filtered": bt["transition_count"]["filtered"], "rows": rows}


def _rules() -> list[dict]:
    from app.position import service

    out = []
    for r in service.get_rules_table():
        a = r["trading_allocation"]
        out.append({
            "key": r["key"], "label": r["label"], "desc": r["desc"],
            "alloc": None if a is None else [round(a["00675L.TW"] * 100), round(a["00757.TW"] * 100), round(a["CASH"] * 100)],
            "dca": "出清 006208；改 DCA 00675L＋00757 各 50%" if r["key"] == "rule4" else "006208／009811 每月各 50%",
        })
    return out


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    from app.position import notifier
    from app.position import service as position_service
    from app.position.rules_config import RULES
    from app.report import service as report_service

    report = _report()
    history = report_service.get_history(limit=30)
    year = datetime.now().year - 1
    position, error = None, None
    try:
        summary = position_service.get_summary()
        position = {
            "summary": summary,
            "dca": position_service.get_dca(),
            "chart": _chart(),
            "backtest": _backtest(year, True),
        }
    except Exception as exc:  # noqa: BLE001 — Yahoo 限速等，頁面其他部分照常顯示
        error = str(exc)
    return templates.TemplateResponse(request, "dashboard.html", {
        "report": report, "history": history, "position": position, "error": error,
        "rules": _rules(), "notes": NOTES, "rule_colors": {k: v["color"] for k, v in RULES.items()},
        "rule_labels": {k: v["label"] for k, v in RULES.items()},
        "years": list(range(datetime.now().year, datetime.now().year - 5, -1)), "year": year,
        "notify": notifier.get_notify_enabled(),
        "chart_json": json.dumps(position["chart"] if position else None),
    })


@router.get("/dashboard/backtest")
def dashboard_backtest(year: int = Query(...), filter: bool = Query(True)):
    try:
        return _backtest(year, filter)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=503)


@router.post("/dashboard/refresh")
def dashboard_refresh():
    job_id = create_job("d", lambda progress, job_id: refresh_light(progress))
    return {"job_id": job_id}


@router.get("/dashboard/refresh/{job_id}")
def dashboard_refresh_status(job_id: str):
    job = get_job(job_id)
    if job is None:
        return JSONResponse({"status": "missing"}, status_code=404)
    return {"status": job["status"], "message": job["progress_message"], "error": job["error"]}


@router.post("/dashboard/notify")
def dashboard_notify(enabled: bool = Body(..., embed=True)):
    from app.position import notifier

    notifier.set_notify_enabled(enabled)
    return {"enabled": enabled}
