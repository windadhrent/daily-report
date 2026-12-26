"""依台灣加權指數 MA 多空訊號，產生資金水位與避險建議。移植自 generate_report.py。"""
from __future__ import annotations


def get_strategy(twii: dict | None) -> dict | None:
    if twii is None:
        return None
    s, m, lg = twii["short"], twii["medium"], twii["long"]
    score = (s == "多") + (m == "多") + (lg == "多")

    if score == 3:
        return {
            "level_text": "80 – 100%", "bar": 90, "color": "#e8323c",
            "strategy": "全面多頭，積極持股",
            "hedge": ("5/20MA 趨勢向上，環境安全。可使用 2–3 倍實質槓桿，以金字塔方式（2/3/5）"
                      "分批加碼強勢族群龍頭。無需對沖；若大盤短線震盪，抱住核心倉（70%）不動，"
                      "以 5MA 管理減碼倉（30%）。"),
            "signals": [s, m, lg],
        }
    elif score == 2 and s == "空":
        return {
            "level_text": "50 – 70%", "bar": 60, "color": "#ff7043",
            "strategy": "多頭趨勢中短線拉回",
            "hedge": ("中長期趨勢仍多，短線回調勿恐慌。持有強勢股核心倉不動；等待回測 5MA/10MA 止跌訊號"
                      "再補倉。不因大盤拉回賣出強勢股，必要時可少量放空台指期保護心情。"),
            "signals": [s, m, lg],
        }
    elif score == 2 and m == "空":
        return {
            "level_text": "30 – 50%", "bar": 40, "color": "#ffd600",
            "strategy": "中期轉弱，輕倉觀察",
            "hedge": ("5MA 跌破 20MA，趨勢轉弱。降低槓桿至 1–2 倍以下。縮減持股至 3–5 檔絕對強勢股；"
                      "以放空台指期或買進反向 ETF（00632R）對沖整體組合，大盤短空 3 天內不新增部位。"),
            "signals": [s, m, lg],
        }
    elif score == 1 and lg == "多":
        return {
            "level_text": "20 – 30%", "bar": 25, "color": "#ff9800",
            "strategy": "短中期空頭，大幅降倉",
            "hedge": ("5MA 與 20MA 均向下，僅長線多頭尚存。大幅降倉至二至三成。剩餘多單以「日線 20MA "
                      "向上」為唯一抱持條件。積極放空台指期對沖；觀察 SOX / 費半是否同步轉弱再決定是否全出。"),
            "signals": [s, m, lg],
        }
    else:
        return {
            "level_text": "0 – 20%", "bar": 10, "color": "#00b07a",
            "strategy": "全面空頭，防禦模式",
            "hedge": ("三期全空，禁止新多單。現金為王。以放空台指期 / 00632R 為主要操作。"
                      "等待 20MA 由下彎轉平、且出現 30K 破底翻訊號，確認底部才重新布局。"),
            "signals": [s, m, lg],
        }
