"""雲端日報：抓資料 → 產生「晨報・存股」頁 → 截成一張橫式圖。

python daily.py make              產生 out/daily.png、out/preview.jpg、out/status.json
python daily.py send 圖網址 預覽網址  用 LINE 傳圖（金鑰只從環境變數讀）
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"
STATE = ROOT / "state" / "position_state.json"
PORT = 8011

# 和電腦畫面一樣的橫式單頁；靜態圖用不到的按鈕拿掉
WIDTH, HEIGHT = 1536, 864
CSS = ("header .right,#msg{display:none!important}"
       ".notes p{margin-top:4px!important;font-size:12px!important;line-height:1.36}")  # 雲端字型較高，留一點空間才不會切到
# 有捲軸、會被切掉的區塊（截圖看不到下半部）
CUT = """() => [...document.querySelectorAll('main .scroll, main .card, main .col')]
  .filter(e => e.offsetParent && e.scrollHeight > e.clientHeight + 2)
  .map(e => (e.closest('.card')?.querySelector('h2')?.innerText || e.className).trim() + ' +' + (e.scrollHeight - e.clientHeight))"""


def missing(data: dict, position_ok: bool) -> list[str]:
    """回傳沒抓到的區塊名稱；空的代表全部都有。"""
    w = data.get("wantgoo") or {}
    out = [f"{m['name']}" for m in data.get("markets") or [] if m.get("price") is None]
    names = {"three_inst": "三大法人", "margin": "融資", "futures": "外資期貨", "pc_ratio": "P/C",
             "retail_wmt": "小台散戶", "retail_wtm": "微台散戶"}
    out += [n for k, n in names.items() if not w.get(k)]
    s = data.get("sectors") or {}
    if not s.get("tw_top") or not s.get("tw_bottom"):
        out.append("台股族群")
    if not position_ok:
        out.append("存股規則")
    return out


def make() -> int:
    import uvicorn
    from fastapi import FastAPI
    from playwright.sync_api import sync_playwright

    from app.config import DATA_DIR
    from app.dashboard import router as dash

    OUT.mkdir(exist_ok=True)
    if STATE.exists():
        shutil.copy(STATE, DATA_DIR / "position_state.json")
    # 規則切換通知由電腦版負責，雲端只出圖，不重複通知
    (DATA_DIR / "position_notify_settings.json").write_text('{"enabled": false}', encoding="utf-8")

    dash.refresh_light(lambda m: print(m, flush=True))
    data = json.loads((DATA_DIR / "dashboard_latest.json").read_text(encoding="utf-8"))

    app = FastAPI()
    app.include_router(dash.router)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.2)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": WIDTH, "height": HEIGHT}, device_scale_factor=2)
        resp = page.goto(f"http://127.0.0.1:{PORT}/dashboard?theme=light", timeout=120000)
        if resp.status != 200:
            raise RuntimeError(f"日報頁面開不起來（{resp.status}）")
        page.add_style_tag(content=CSS)
        page.wait_for_timeout(1500)
        ok = page.locator("svg#k rect").count() > 0
        page.screenshot(path=str(OUT / "daily.png"))
        print("被切掉的區塊：", page.evaluate(CUT), "整頁高", page.evaluate("document.documentElement.scrollHeight"))
        page.screenshot(path=str(OUT / "preview.jpg"), type="jpeg", quality=70)
        browser.close()
    server.should_exit = True
    if (DATA_DIR / "position_state.json").exists():
        STATE.parent.mkdir(exist_ok=True)
        shutil.copy(DATA_DIR / "position_state.json", STATE)
    status = {"generated_at": data["generated_at"], "missing": missing(data, ok)}
    (OUT / "status.json").write_text(json.dumps(status, ensure_ascii=False), encoding="utf-8")
    print("沒抓到：" + ("、".join(status["missing"]) or "無"))
    return 0


def messages(image: str, preview: str, status: dict) -> list[dict]:
    text = f"日報 {status['generated_at'][:10]}"
    if status["missing"]:
        text += "\n今天沒抓到：" + "、".join(status["missing"])
    return [{"type": "text", "text": text},
            {"type": "image", "originalContentUrl": image, "previewImageUrl": preview}]


def send(image: str, preview: str) -> int:
    import requests

    status = json.loads((OUT / "status.json").read_text(encoding="utf-8"))
    r = requests.post("https://api.line.me/v2/bot/message/push", timeout=20,
                      headers={"Authorization": "Bearer " + os.environ["LINE_CHANNEL_TOKEN"]},
                      json={"to": os.environ["LINE_USER_ID"], "messages": messages(image, preview, status)})
    print("LINE", r.status_code)
    return 0 if r.status_code == 200 else 1


if __name__ == "__main__":
    if sys.argv[1:2] == ["make"]:
        sys.exit(make())
    if sys.argv[1:2] == ["send"] and len(sys.argv) == 4:
        sys.exit(send(sys.argv[2], sys.argv[3]))
    sys.exit(__doc__)
