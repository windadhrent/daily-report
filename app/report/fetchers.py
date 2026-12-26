"""晨報資料抓取層。

移植自 20260520 Financial Tracking App/lib/market.py——那一版已經把每個
資料來源包了分層 TTL 快取（指數15分鐘、法人/族群/FB/8zz 1小時、新聞30分
鐘），比 0510 generate_report.py 的無快取批次寫法更適合當 API 後端的資料層，
詳見 Phase 1 規格書「實作前提」第 3 點。這裡只是把 st.cache_data 換成
app.cache 的 @cached，抓取邏輯本身照搬。
"""
from __future__ import annotations

import re
import sys
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import feedparser
import yfinance as yf

from app.cache import cached

BASE_DIR = Path(__file__).resolve().parent.parent.parent
FB_COOKIE_FILE = str(BASE_DIR / "data" / "fb_cookies.json")

MARKETS_FULL = [
    {"name": "台灣加權指數", "symbol": "^TWII", "chart": "https://www.wantgoo.com/index/0000"},
    {"name": "台股櫃買指數", "symbol": "^TWOII", "chart": "https://www.wantgoo.com/index/two"},
    {"name": "標普 500", "symbol": "^GSPC", "chart": "https://www.wantgoo.com/global/sp5"},
    {"name": "那斯達克", "symbol": "^IXIC", "chart": "https://www.wantgoo.com/global/nas"},
    {"name": "費城半導體 SOX", "symbol": "^SOX", "chart": "https://www.wantgoo.com/global/sox"},
]

NEWS_FEEDS = [
    "https://news.google.com/rss/search?q=台股+財經&hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
    "https://news.google.com/rss/search?q=美股+半導體+AI&hl=zh-TW&gl=TW&ceid=TW:zh-Hant",
]

US_SECTOR_ETFS = [
    ("科技", "XLK"), ("金融", "XLF"), ("醫療保健", "XLV"), ("能源", "XLE"),
    ("工業", "XLI"), ("通訊服務", "XLC"), ("非必需消費", "XLY"), ("必需消費", "XLP"),
    ("公用事業", "XLU"), ("不動產", "XLRE"), ("原物料", "XLB"),
]


def _in_thread(fn, timeout: int = 120):
    """在獨立執行緒跑 Playwright；Windows 需要 ProactorEventLoop 才能開子行程（Chromium）。"""

    def _wrapped():
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        return fn()

    with ThreadPoolExecutor(max_workers=1) as ex:
        return ex.submit(_wrapped).result(timeout=timeout)


# ── 指數（yfinance，15 分鐘快取）────────────────────────────────────────────────

TPEX_INDEX_URL = "https://www.tpex.org.tw/www/zh-tw/indexInfo/inx?date={y}/{m:02d}/01&response=json"


def _tpex_index_close(months: int = 15):
    """櫃買指數收盤（櫃買中心官方月查詢）。Yahoo 的 ^TWOII 已查不到資料（2026-12 起回 delisted）。"""
    import json
    import time
    import urllib.request
    from datetime import date

    import pandas as pd

    import ssl

    # 仍驗證憑證；只關掉 Python 3.13 新增的 X509 嚴格檢查（櫃買中心憑證缺 Subject Key Identifier 會被擋）
    ctx = ssl.create_default_context()
    ctx.verify_flags &= ~getattr(ssl, "VERIFY_X509_STRICT", 0)

    today = date.today()
    y, m = today.year, today.month
    rows: dict = {}
    for _ in range(months):
        url = TPEX_INDEX_URL.format(y=y, m=m)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        for table in data.get("tables") or []:
            for r in table.get("data") or []:
                try:
                    rows[pd.Timestamp(r[0].replace("/", "-"))] = float(str(r[4]).replace(",", ""))
                except (ValueError, IndexError, TypeError):
                    continue
        m -= 1
        if m == 0:
            y, m = y - 1, 12
        time.sleep(0.3)
    return pd.Series(rows).sort_index()


@cached(ttl=900)
def fetch_market_full(symbol: str) -> dict | None:
    try:
        if symbol == "^TWOII":
            close = _tpex_index_close()
        else:
            close = yf.Ticker(symbol).history(period="400d")["Close"]
        if len(close) < 205:
            return None
        ma = {n: float(close.rolling(n).mean().iloc[-1]) for n in [5, 20, 200]}
        cur = float(close.iloc[-1])
        prev = float(close.iloc[-2])
        return {
            "price": cur,
            "change": cur - prev,
            "change_pct": (cur - prev) / prev * 100,
            "ma5": ma[5], "ma20": ma[20], "ma200": ma[200],
            "short": "多" if cur > ma[5] else "空",
            "medium": "多" if ma[5] > ma[20] else "空",
            "long": "多" if ma[20] > ma[200] else "空",
        }
    except Exception:
        return None


@cached(ttl=900)
def fetch_all_markets_full() -> list[dict | None]:
    return [fetch_market_full(m["symbol"]) for m in MARKETS_FULL]


# ── 財經新聞（feedparser，30 分鐘快取）──────────────────────────────────────────

@cached(ttl=1800)
def fetch_news(max_items: int = 8) -> list[dict]:
    items = []
    for url in NEWS_FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[: max_items // len(NEWS_FEEDS) + 2]:
                items.append({
                    "title": entry.get("title", ""),
                    "link": entry.get("link", ""),
                    "date": entry.get("published", "")[:22],
                    "provider": entry.get("source", {}).get("title", ""),
                })
        except Exception:
            pass
    return items[:max_items]


# ── CMoney 台股族群漲跌幅（Playwright，1 小時快取）──────────────────────────────

@cached(ttl=3600)
def fetch_cmoney_sectors() -> tuple[list[dict], list[dict]]:
    def _scrape(url: str) -> list[dict]:
        def _worker():
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                page.goto(url, timeout=30000)
                page.wait_for_selector("table tr:nth-child(2)", timeout=15000)
                rows = page.evaluate("""() => {
                    const trs = Array.from(document.querySelectorAll('table tr')).slice(1);
                    return trs.map(row => {
                        const link = row.querySelector('a');
                        const cells = Array.from(row.querySelectorAll('td')).map(c => c.innerText.trim());
                        return {
                            name: cells[0] || '',
                            change_pct: cells[3] || '',
                            href: link ? 'https://www.cmoney.tw' + link.getAttribute('href') : ''
                        };
                    }).filter(r => r.name);
                }""")
                browser.close()
            return rows

        try:
            rows = _in_thread(_worker, timeout=60)
            result = []
            for r in rows:
                try:
                    result.append({"name": r["name"], "change": float(r["change_pct"]), "chart": r["href"]})
                except (ValueError, KeyError):
                    pass
            return result
        except Exception:
            return []

    gainers = sorted(_scrape("https://www.cmoney.tw/finance/f00016.aspx"),
                      key=lambda x: x["change"], reverse=True)
    losers = sorted(_scrape("https://www.cmoney.tw/finance/f00016.aspx?o=2&o2=1"),
                     key=lambda x: x["change"])
    return gainers, losers


# ── 美股族群（yfinance 板塊 ETF，15 分鐘快取，不需 Playwright）─────────────────

@cached(ttl=900)
def fetch_us_sectors() -> list[dict]:
    result = []
    for name_cn, symbol in US_SECTOR_ETFS:
        try:
            hist = yf.Ticker(symbol).history(period="2d")
            if len(hist) >= 2:
                cur, prev = float(hist["Close"].iloc[-1]), float(hist["Close"].iloc[-2])
                result.append({
                    "name": name_cn,
                    "change": round((cur - prev) / prev * 100, 2),
                    "chart": f"https://finviz.com/quote.ashx?t={symbol}",
                })
        except Exception:
            pass
    return sorted(result, key=lambda x: x["change"], reverse=True)


# ── 8zz 反指標（Playwright，1 小時快取）─────────────────────────────────────────

@cached(ttl=3600)
def fetch_8zz_data() -> dict | None:
    def _worker():
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(
                "https://hansai-art.github.io/8zz-Contrarian-Indicator-TradingView/",
                timeout=30000, wait_until="domcontentloaded",
            )
            page.wait_for_timeout(3000)
            data = page.evaluate("""() => {
                const result = {};
                const all = Array.from(document.querySelectorAll('*'));
                const timeEl = all.find(el => el.childElementCount === 0 && el.textContent.includes('更新時間：'));
                result.updateTime = timeEl ? timeEl.textContent.replace('更新時間：', '').trim() : '';
                const labelMap = {
                    '勝率（翻轉出場）':'winRate','勝':'wins','敗':'losses',
                    '進行中':'ongoing','平均報酬率':'avgReturn','總事件數':'total',
                };
                const winRateLabel = all.find(el => el.childElementCount === 0 && el.textContent.trim() === '勝率（翻轉出場）');
                const container = winRateLabel && winRateLabel.parentElement && winRateLabel.parentElement.parentElement;
                if (container) {
                    Array.from(container.children).forEach(box => {
                        const kids = Array.from(box.children);
                        if (kids.length < 2) return;
                        const key = labelMap[kids[1].textContent.trim()];
                        if (key) result[key] = kids[0].textContent.trim();
                    });
                }
                return result;
            }""")
            browser.close()
        return data

    try:
        data = _in_thread(_worker, timeout=60)
        return data if data.get("winRate") else None
    except Exception:
        return None


# ── FB 貼文 吃土鋁繩-巴逆逆（Playwright + cookies，1 小時快取）─────────────────

@cached(ttl=3600)
def fetch_fb_posts() -> list[dict]:
    import json
    import os

    js_extract = """
    () => {
        const STOP_SET = new Set(['讚','回覆','分享','查看更多留言','查看原文',
            '追蹤','為此翻譯評分','查看更多','以 Willing Liu 的身分留言']);
        const seen = new Set(), posts = [];
        const photoLinks = Array.from(document.querySelectorAll('a[href*="/photo/"], a[href*="/posts/pfbid"]'));
        for (const link of photoLinks) {
            let url = '';
            if (link.href.includes('/photo/')) {
                const m = link.href.match(/fbid=(\\d+)/);
                if (!m || seen.has(m[1])) continue;
                seen.add(m[1]);
                url = 'https://www.facebook.com/photo/?fbid=' + m[1];
            } else {
                const m = link.href.match(/pfbid[A-Za-z0-9]+/);
                if (!m || seen.has(m[0])) continue;
                seen.add(m[0]);
                url = 'https://www.facebook.com/DieWithoutBang/posts/' + m[0];
            }
            let cur = link.parentElement, text = '';
            for (let i = 0; i < 25 && cur; i++) {
                const txt = (cur.innerText || '').trim();
                if (txt.length > 30 && txt.length < 3000) {
                    const lines = txt.split('\\n').map(l => l.trim()).filter(l =>
                        l.length > 1 && !STOP_SET.has(l) && !/^\\d+$/.test(l)
                    );
                    const meaningful = lines.filter(l => l.length > 5 && !/^[\\d,]+$/.test(l));
                    if (meaningful.length >= 2) {
                        text = meaningful.slice(0, 8).join('\\n');
                        break;
                    }
                }
                cur = cur.parentElement;
            }
            if (!text) continue;
            posts.push({ url, text });
            if (posts.length >= 3) break;
        }
        return posts;
    }
    """

    def _worker():
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(
                viewport={"width": 1280, "height": 1600},
                user_agent=("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"),
            )
            ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")

            if os.path.exists(FB_COOKIE_FILE):
                try:
                    with open(FB_COOKIE_FILE, "r", encoding="utf-8") as f:
                        raw = json.load(f)
                    same_map = {"Strict": "Strict", "Lax": "Lax", "lax": "Lax",
                                "no_restriction": "None", "unspecified": "Lax",
                                "None": "None", "null": "Lax"}
                    cookies = []
                    for c in raw:
                        entry = {
                            "name": c.get("name", ""), "value": c.get("value", ""),
                            "domain": c.get("domain", ".facebook.com"),
                            "path": c.get("path", "/"), "secure": c.get("secure", False),
                            "sameSite": same_map.get(str(c.get("sameSite", "Lax")), "Lax"),
                        }
                        if c.get("expirationDate"):
                            entry["expires"] = int(c["expirationDate"])
                        cookies.append(entry)
                    ctx.add_cookies(cookies)
                except Exception:
                    pass

            page = ctx.new_page()
            page.goto("https://www.facebook.com/DieWithoutBang", timeout=60000, wait_until="domcontentloaded")
            page.wait_for_timeout(8000)
            for y in [600, 1500, 2500, 3500]:
                page.evaluate(f"window.scrollTo(0, {y})")
                page.wait_for_timeout(3000)
            posts = page.evaluate(js_extract)
            page.close()
            ctx.close()
            browser.close()
        return posts

    try:
        return _in_thread(_worker, timeout=120)
    except Exception:
        return []
