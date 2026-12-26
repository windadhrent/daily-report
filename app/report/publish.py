"""晨報發布流程：GitHub Pages／Gmail／LINE。移植自 generate_report.py，
只是把寫死的密鑰改成從 app.config 讀。0520 的 lib/market.py 只負責抓資料，
沒有這段——這裡是唯一保留「產生完自動發布」邏輯的地方，見 Phase 1 規格書
「實作前提」第 3 點。
"""
from __future__ import annotations

import base64
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

import requests

from app import config


def push_to_github(html_content: str) -> bool:
    if not config.GITHUB_TOKEN:
        return False
    api_url = f"https://api.github.com/repos/{config.GITHUB_REPO}/contents/index.html"
    headers = {
        "Authorization": f"token {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    encoded = base64.b64encode(html_content.encode("utf-8")).decode("utf-8")
    r = requests.get(api_url, headers=headers, timeout=15)
    sha = r.json().get("sha") if r.status_code == 200 else None
    payload = {
        "message": f'Update report {datetime.now().strftime("%Y-%m-%d")}',
        "content": encoded,
    }
    if sha:
        payload["sha"] = sha
    r = requests.put(api_url, headers=headers, json=payload, timeout=15)
    return r.status_code in (200, 201)


def archive_to_github(html_content: str, date_str: str) -> bool:
    """額外存一份帶日期的檔案，給 /report/history 的歷史清單用（index.html 只保留最新一份）。"""
    if not config.GITHUB_TOKEN:
        return False
    filename = f"morning_report_{date_str}.html"
    api_url = f"https://api.github.com/repos/{config.GITHUB_REPO}/contents/{filename}"
    headers = {
        "Authorization": f"token {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github.v3+json",
    }
    encoded = base64.b64encode(html_content.encode("utf-8")).decode("utf-8")
    payload = {"message": f"Archive report {date_str}", "content": encoded}
    r = requests.put(api_url, headers=headers, json=payload, timeout=15)
    return r.status_code in (200, 201)


def send_gmail(html_content: str) -> bool:
    if not config.GMAIL_SENDER or not config.GMAIL_APP_PASSWORD:
        return False
    today = datetime.now().strftime("%Y/%m/%d")
    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"【每日投資晨報】{today}"
    msg["From"] = config.GMAIL_SENDER
    msg["To"] = ", ".join(config.GMAIL_RECIPIENTS)
    msg.attach(MIMEText(html_content, "html", "utf-8"))
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as smtp:
            smtp.login(config.GMAIL_SENDER, config.GMAIL_APP_PASSWORD)
            smtp.sendmail(config.GMAIL_SENDER, config.GMAIL_RECIPIENTS, msg.as_bytes())
        return True
    except Exception:
        return False


def send_line_notify(message: str) -> bool:
    if not config.LINE_CHANNEL_TOKEN or not config.LINE_USER_ID:
        return False
    r = requests.post(
        "https://api.line.me/v2/bot/message/push",
        headers={
            "Authorization": f"Bearer {config.LINE_CHANNEL_TOKEN}",
            "Content-Type": "application/json",
        },
        json={"to": config.LINE_USER_ID, "messages": [{"type": "text", "text": message}]},
        timeout=10,
    )
    return r.status_code == 200
