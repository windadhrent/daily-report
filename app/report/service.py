"""晨報模組的協調層：抓資料 → 組成 Phase 1 規格書定義的 JSON → 存快取 →
（refresh 流程才會做）發布到 GitHub Pages / Gmail / LINE。

/report/latest 只讀 data/report_latest.json，不現抓——現抓是分鐘級的
Playwright 流程，手機打開 App 不能等這個，見 Phase 1 規格書「實作前提」第 1 點。
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from app.config import DATA_DIR
from app.report import fetchers, publish, render, strategy

LATEST_FILE = DATA_DIR / "report_latest.json"
HISTORY_FILE = DATA_DIR / "report_history.json"


def _build_markets(raw_list: list[dict | None]) -> list[dict]:
    out = []
    for m, d in zip(fetchers.MARKETS_FULL, raw_list):
        if d is None:
            out.append({
                "name": m["name"], "symbol": m["symbol"], "chart_url": m["chart"],
                "price": None, "change": None, "change_pct": None,
                "ma5": None, "ma20": None, "ma200": None, "signal": None,
            })
            continue
        out.append({
            "name": m["name"], "symbol": m["symbol"], "chart_url": m["chart"],
            "price": d["price"], "change": d["change"], "change_pct": d["change_pct"],
            "ma5": d["ma5"], "ma20": d["ma20"], "ma200": d["ma200"],
            "signal": {"short": d["short"], "medium": d["medium"], "long": d["long"]},
        })
    return out


def _build_8zz(zz: dict | None) -> dict | None:
    if not zz:
        return None
    return {
        "win_rate": zz.get("winRate"), "wins": zz.get("wins"), "losses": zz.get("losses"),
        "ongoing": zz.get("ongoing"), "avg_return": zz.get("avgReturn"),
        "total": zz.get("total"), "update_time": zz.get("updateTime"),
    }


def build_report_data(progress=lambda msg: None) -> dict:
    progress("抓取指數資料...")
    all_data = fetchers.fetch_all_markets_full()

    progress("抓取台股漲跌幅族群（CMoney）...")
    gainers, losers = fetchers.fetch_cmoney_sectors()

    progress("抓取美股族群資料...")
    us_sectors = fetchers.fetch_us_sectors()

    progress("抓取財經新聞...")
    news = fetchers.fetch_news()

    progress("計算操作建議...")
    strat = strategy.get_strategy(all_data[0] if all_data else None)

    progress("抓取外資散戶期貨資料（wantgoo）...")
    wg = fetchers.fetch_wantgoo_data()

    progress("抓取 8zz 反指標戰績...")
    zz = fetchers.fetch_8zz_data()

    progress("抓取 FB 近3則貼文...")
    fb_posts = fetchers.fetch_fb_posts()

    data = {
        "generated_at": datetime.now().astimezone().isoformat(),
        "markets": _build_markets(all_data),
        "markets_raw": all_data,  # 給 render.build_html 用，不對外曝露在 API 回應裡
        "strategy": strat,
        "wantgoo": wg,
        "sectors": {
            "tw_top": gainers[:5],
            "tw_bottom": losers[:5],
            "us_top": us_sectors[:5],
            "us_bottom": list(reversed(us_sectors[-5:])) if len(us_sectors) >= 5 else [],
        },
        "contrarian_8zz": _build_8zz(zz),
        "fb_posts": [{"url": p.get("url"), "time": p.get("time"), "text": p.get("text")} for p in fb_posts],
        "news": news,
    }
    return data


def _public_view(data: dict) -> dict:
    """拿掉不對外曝露的內部欄位（markets_raw 只給 render.build_html 用）。"""
    return {k: v for k, v in data.items() if k != "markets_raw"}


def get_latest() -> dict | None:
    if not LATEST_FILE.exists():
        return None
    with open(LATEST_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def get_history(limit: int = 30) -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        items = json.load(f)
    return items[:limit]


def _append_history(file_date: str) -> None:
    """file_date 是檔名用的 %Y%m%d（跟 morning_report_YYYYMMDD.html 一致），
    對外的 "date" 欄位另外轉成跟其他模組一致的 YYYY-MM-DD，見 Phase 1 規格書
    的 /report/history 範例。"""
    from app.config import GITHUB_PAGES_URL

    date_str = f"{file_date[:4]}-{file_date[4:6]}-{file_date[6:]}"
    items = get_history(limit=10_000)
    items = [i for i in items if i["date"] != date_str]
    items.insert(0, {"date": date_str, "url": f"{GITHUB_PAGES_URL}morning_report_{file_date}.html"})
    with open(HISTORY_FILE, "w", encoding="utf-8") as f:
        json.dump(items, f, ensure_ascii=False, indent=2)


def refresh_and_publish(progress=lambda msg: None, job_id: str | None = None) -> dict:
    """對應排程（run_report.bat）與 POST /report/refresh 觸發的完整流程：
    抓資料 → 存快取給 /report/latest 讀 → 發布到 GitHub Pages / Gmail / LINE。
    """
    data = build_report_data(progress)

    with open(LATEST_FILE, "w", encoding="utf-8") as f:
        json.dump(_public_view(data), f, ensure_ascii=False, indent=2)

    progress("產生 HTML...")
    html_content = render.build_html(data)
    date_str = datetime.now().strftime("%Y%m%d")

    progress("上傳至 GitHub Pages...")
    publish.push_to_github(html_content)
    publish.archive_to_github(html_content, date_str)
    _append_history(date_str)

    _track_fb_health(data["fb_posts"])

    progress("發送 Gmail...")
    publish.send_gmail(html_content)

    from app.settings import notify_store

    if notify_store.is_enabled("report"):
        progress("發送 LINE 通知...")
        from app.config import GITHUB_PAGES_URL

        today = datetime.now().strftime("%Y/%m/%d")
        publish.send_line_notify(f"\n【每日投資晨報】{today}\n{GITHUB_PAGES_URL}")

    return _public_view(data)


FB_HEALTH_FILE = DATA_DIR / "fb_health.json"


def _track_fb_health(fb_posts: list) -> None:
    """給設定頁的 facebook_cookies 健康檢查用：cookie 過期後 get_fb_posts()
    只會靜默回傳空陣列，晨報照常產生但 FB 貼文區塊悄悄消失，不會有任何警示。
    這裡額外記錄「連續幾次抓到空結果」，讓設定頁能主動示警，而不是等你自己
    發現晨報少了那一塊。見設定頁規格書「先盤點」段落。
    """
    health = {"last_successful_fetch": None, "consecutive_failures": 0}
    if FB_HEALTH_FILE.exists():
        with open(FB_HEALTH_FILE, "r", encoding="utf-8") as f:
            health = json.load(f)

    if fb_posts:
        health["last_successful_fetch"] = datetime.now().astimezone().isoformat()
        health["consecutive_failures"] = 0
    else:
        health["consecutive_failures"] = health.get("consecutive_failures", 0) + 1

    with open(FB_HEALTH_FILE, "w", encoding="utf-8") as f:
        json.dump(health, f, ensure_ascii=False, indent=2)
