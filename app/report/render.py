"""把結構化晨報資料組成 GitHub Pages 用的完整 HTML。

移植自 generate_report.py 的 HTML 產生函式，維持原本深色主題的外觀不變。
歷史晨報（/report/history）連去的還是這份 HTML，手機開連結直接看，不用
重新解析。API 本身（/report/latest）回傳的是結構化 JSON，不是這份 HTML。
"""
from __future__ import annotations

from datetime import datetime


def badge(signal: str) -> str:
    colors = {"多": ("#e8323c", "#fff"), "空": ("#00b07a", "#fff"), "中性": ("#ffd600", "#000")}
    bg, fg = colors.get(signal, ("#555", "#fff"))
    return (f'<span style="background:{bg};color:{fg};padding:3px 12px;'
            f'border-radius:4px;font-weight:700;font-size:.82em">{signal}</span>')


def colored(val: float, fmt: str = ".2f") -> str:
    c = "#e8323c" if val >= 0 else "#00b07a"
    s = "+" if val >= 0 else ""
    return f'<span style="color:{c}">{s}{val:{fmt}}</span>'


def market_card(m: dict, data: dict | None) -> str:
    if data is None:
        return f'''<div class="card">
          <div class="card-label">{m["name"]}</div>
          <div style="color:#666;margin-top:20px">資料取得失敗</div>
        </div>'''
    return f'''<div class="card">
      <div class="card-label"><a href="{m["chart"]}" target="_blank" style="color:#8b949e;text-decoration:none">{m["name"]}</a></div>
      <div class="price">{data["price"]:,.2f}</div>
      <div class="chg">{colored(data["change_pct"])}%&nbsp;&nbsp;{colored(data["change"])}</div>
      <div class="ema-row">
        <span>MA5&nbsp;<b>{data["ma5"]:,.2f}</b></span>
        <span>MA20&nbsp;<b>{data["ma20"]:,.2f}</b></span>
        <span>MA200&nbsp;<b>{data["ma200"]:,.2f}</b></span>
      </div>
      <div class="signals">
        <div class="sig"><div class="sig-lbl">短期</div>{badge(data["short"])}</div>
        <div class="sig"><div class="sig-lbl">中期</div>{badge(data["medium"])}</div>
        <div class="sig"><div class="sig-lbl">長期</div>{badge(data["long"])}</div>
      </div>
    </div>'''


def sector_rows(sectors: list[dict], is_top: bool) -> str:
    if not sectors:
        return '<tr><td colspan="3" style="color:#555;text-align:center;padding:16px">無資料</td></tr>'
    rows = ""
    for i, s in enumerate(sectors, 1):
        c = "#e8323c" if is_top else "#00b07a"
        sign = "+" if s["change"] >= 0 else ""
        name_html = (
            f'<a href="{s["chart"]}" target="_blank" style="color:#e6edf3;text-decoration:none">{s["name"]}</a>'
            if s.get("chart") else s["name"]
        )
        rows += (f'<tr><td class="rank">#{i}</td><td>{name_html}</td>'
                 f'<td style="color:{c};text-align:right">{sign}{s["change"]:.2f}%</td></tr>')
    return rows


def strategy_html(strat: dict | None) -> str:
    if strat is None:
        return '<div class="stgy-card"><div style="color:#555;padding:12px">無法計算（指數資料不足）</div></div>'
    s, m, lg = strat["signals"]
    return f'''<div class="stgy-card">
  <div class="stgy-grid">
    <div class="stgy-left">
      <div class="stgy-lbl">建議資金水位</div>
      <div class="stgy-level" style="color:{strat["color"]}">{strat["level_text"]}</div>
      <div class="stgy-bar-bg"><div class="stgy-bar" style="width:{strat["bar"]}%;background:{strat["color"]}"></div></div>
      <div class="stgy-tag" style="color:{strat["color"]}">{strat["strategy"]}</div>
    </div>
    <div class="stgy-right">
      <div class="stgy-lbl">操作避險策略</div>
      <div class="stgy-body">{strat["hedge"]}</div>
    </div>
  </div>
  <div class="stgy-foot">
    依據：台灣加權指數 &nbsp;
    短期&nbsp;{badge(s)}&nbsp;&nbsp;中期&nbsp;{badge(m)}&nbsp;&nbsp;長期&nbsp;{badge(lg)}
  </div>
</div>'''


def wantgoo_panel_html(wg: dict) -> str:
    def _c(v):
        return "#e8323c" if v >= 0 else "#00b07a"

    def _s(v, unit="", fmt=".2f"):
        sign = "+" if v >= 0 else ""
        return f'<span style="color:{_c(v)};font-weight:600">{sign}{v:{fmt}}{unit}</span>'

    def _chg(v, inv=False):
        sign = "+" if v >= 0 else ""
        c = ("#00b07a" if v >= 0 else "#e8323c") if inv else _c(v)
        return f'<span style="color:{c};font-size:.78em">({sign}{v:,})</span>'

    left_rows = []
    ti = wg.get("three_inst")
    if ti:
        left_rows.append(
            f'<tr><td class="wg-lbl">三大法人買賣超(億)</td>'
            f'<td>外資 {_s(ti["foreign"])} &nbsp;投信 {_s(ti["trust"])} &nbsp;自營 {_s(ti["dealer"])}'
            f'&nbsp;&nbsp;合計 {_s(ti["total"])}</td></tr>'
        )
    mg = wg.get("margin")
    if mg:
        left_rows.append(
            f'<tr><td class="wg-lbl">融資餘額</td>'
            f'<td>餘額 <b>{mg["balance"]:,.2f}億</b> &nbsp;增減 {_s(mg["change"], "億")} &nbsp;使用率 <b>{mg["rate"]:.2f}%</b></td></tr>'
        )
    pc = wg.get("pc_ratio")
    if pc:
        r = pc["ratio"]
        tip = "偏多" if r > 100 else "偏空"
        clr = "#e8323c" if r > 100 else "#00b07a"
        left_rows.append(
            f'<tr><td class="wg-lbl">P/C Ratio（未平倉）</td>'
            f'<td><b style="color:{clr}">{r:.2f}%</b> <span style="color:#6e7681;font-size:.78em">{tip}</span></td></tr>'
        )
    for key, label in [("retail_wmt", "小台散戶多空比"), ("retail_wtm", "微台散戶多空比")]:
        rt = wg.get(key)
        if rt:
            r = rt["ratio"]
            tip = "偏多（留意賣壓）" if r > 0 else "偏空（可能支撐）"
            left_rows.append(
                f'<tr><td class="wg-lbl">{label}</td>'
                f'<td>做多 <b>{rt["long"]:,}</b> &nbsp;做空 <b>{rt["short"]:,}</b>'
                f' &nbsp;&nbsp;多空比 {_s(r, "%")} <span style="color:#6e7681;font-size:.78em">{tip}</span></td></tr>'
            )
    left_html = f'<div class="wg-half"><table class="wg-tbl">{"".join(left_rows)}</table></div>' if left_rows else ""

    ft_list = wg.get("futures", [])
    if ft_list:
        ft_rows = ""
        for row in ft_list:
            nc = _c(row["net"])
            ft_rows += (
                f'<tr><td class="wg-ft-date">{row["date"][5:]}</td>'
                f'<td style="text-align:right">{row["long"]:,} {_chg(row["long_chg"])}</td>'
                f'<td style="text-align:right">{row["short"]:,} {_chg(row["short_chg"], inv=True)}</td>'
                f'<td style="color:{nc};font-weight:700;text-align:right">{row["net"]:,} {_chg(row["net_chg"])}</td></tr>'
            )
        right_html = f'''<div class="wg-half">
  <table class="wg-tbl wg-ft-tbl">
    <thead><tr>
      <th style="white-space:nowrap">外資期貨未平倉</th>
      <th style="color:#e8323c;text-align:right;white-space:nowrap">多方(口)</th>
      <th style="color:#00b07a;text-align:right;white-space:nowrap">空方(口)</th>
      <th style="text-align:right;white-space:nowrap">淨多空</th>
    </tr></thead>
    <tbody>{ft_rows}</tbody>
  </table>
</div>'''
    else:
        right_html = ""

    if not left_rows and not ft_list:
        return '<div class="wg-card"><div style="color:#555;padding:12px">資料取得失敗</div></div>'
    return f'<div class="wg-card"><div class="wg-split">{left_html}{right_html}</div></div>'


def zz8_panel_html(zz: dict | None, fb_posts: list[dict] | None = None) -> str:
    if not zz:
        return '<div class="zz8-card"><span style="color:#555;font-size:.85em">資料取得失敗</span></div>'

    win_rate = zz.get("winRate", "—")
    wins, losses, ongoing = zz.get("wins", "—"), zz.get("losses", "—"), zz.get("ongoing", "—")
    avg_ret, total, upd = zz.get("avgReturn", "—"), zz.get("total", "—"), zz.get("updateTime", "")

    try:
        rate_val = float(win_rate.replace("%", ""))
        rate_color = "#e8323c" if rate_val >= 70 else ("#ff7043" if rate_val >= 50 else "#00b07a")
    except Exception:
        rate_color = "#58a6ff"
    try:
        ret_val = float(avg_ret.replace("%", "").replace("+", ""))
        ret_color = "#e8323c" if ret_val >= 0 else "#00b07a"
    except Exception:
        ret_color = "#6e7681"

    upd_html = f'<span style="color:#6e7681;font-size:.75em;margin-left:10px">更新：{upd}</span>' if upd else ""

    fb_html = ""
    if fb_posts:
        rows = ""
        for p in fb_posts:
            post_url = p.get("url") or "https://www.facebook.com/DieWithoutBang"
            safe_text = (p.get("text", "") or "").replace("\n", "<br>")
            safe_time = p.get("time", "")
            rows += (f'<div class="zz8-fb-row"><span class="zz8-fb-time">{safe_time}</span>'
                     f'<a href="{post_url}" target="_blank" class="zz8-fb-text">{safe_text}</a></div>')
        fb_html = f'<div class="zz8-fb"><div class="zz8-fb-hdr">吃土鋁繩-巴逆逆 FB 近3則貼文</div>{rows}</div>'

    return f'''<div class="zz8-card">
  <div class="zz8-header">
    <span class="zz8-title">8zz 反指標</span>
    <span class="zz8-sub">Mode B — 翻轉訊號出場 · 社群情緒反指標</span>
    {upd_html}
  </div>
  <div class="zz8-stats">
    <div class="zz8-main">
      <div class="zz8-rate" style="color:{rate_color}">{win_rate}</div>
      <div class="zz8-rate-lbl">勝率（翻轉出場）</div>
    </div>
    <div class="zz8-side">
      <div class="zz8-item"><span class="zz8-val" style="color:#e8323c">{wins}</span><span class="zz8-lbl">勝</span></div>
      <div class="zz8-item"><span class="zz8-val" style="color:#00b07a">{losses}</span><span class="zz8-lbl">敗</span></div>
      <div class="zz8-item"><span class="zz8-val" style="color:#ffd600">{ongoing}</span><span class="zz8-lbl">進行中</span></div>
      <div class="zz8-item"><span class="zz8-val" style="color:{ret_color}">{avg_ret}</span><span class="zz8-lbl">平均報酬率</span></div>
      <div class="zz8-item"><span class="zz8-val" style="color:#8b949e">{total}</span><span class="zz8-lbl">總事件數</span></div>
    </div>
  </div>
  {fb_html}
</div>'''


def news_items_html(news: list[dict]) -> str:
    if not news:
        return '<li style="color:#555">新聞取得失敗</li>'
    return "".join(
        f'<li><a href="{n["link"]}" target="_blank">{n["title"]}</a><span class="ndate">{n["date"]}</span></li>'
        for n in news
    )


CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{background:#0d1117;color:#e6edf3;font-family:"Segoe UI",system-ui,sans-serif;padding:20px 24px;min-height:100vh}
.header{text-align:center;padding:28px 0 18px;border-bottom:1px solid #21262d;margin-bottom:28px}
.header h1{font-size:1.75em;color:#58a6ff;letter-spacing:.06em}
.header .ts{color:#6e7681;margin-top:6px;font-size:.85em}
.sec-title{font-size:1em;color:#58a6ff;margin:24px 0 12px;padding-left:9px;
            border-left:3px solid #58a6ff;letter-spacing:.04em;font-weight:600}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px;margin-bottom:8px}
.card{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:16px 18px;
       display:flex;flex-direction:column}
.card-label{color:#6e7681;font-size:.8em;letter-spacing:.06em;margin-bottom:6px}
.price{font-size:1.85em;font-weight:700;margin-bottom:2px}
.chg{font-size:.92em;margin-bottom:12px}
.ema-row{display:grid;grid-template-columns:repeat(3,1fr);gap:4px;font-size:.76em;color:#6e7681;
          border-top:1px solid #21262d;padding-top:10px;margin-bottom:12px;text-align:center}
.signals{display:flex;justify-content:space-around;border-top:1px solid #21262d;padding-top:11px;margin-top:auto}
.sig{text-align:center}
.sig-lbl{font-size:.73em;color:#6e7681;margin-bottom:4px}
.sector-grid{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:8px}
@media(max-width:900px){.sector-grid{grid-template-columns:1fr 1fr}}
@media(max-width:580px){.sector-grid{grid-template-columns:1fr}}
.stbl{background:#161b22;border:1px solid #21262d;border-radius:10px;overflow:hidden}
.stbl-hdr{padding:9px 14px;font-size:.83em;font-weight:600;border-bottom:1px solid #21262d}
.stbl table{width:100%;border-collapse:collapse}
.stbl td{padding:9px 14px;font-size:.87em;border-bottom:1px solid #21262d}
.stbl tr:last-child td{border-bottom:none}
.rank{color:#6e7681;width:34px}
.stgy-card{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:18px 20px;margin-bottom:8px}
.stgy-grid{display:grid;grid-template-columns:220px 1fr;gap:24px;margin-bottom:14px}
@media(max-width:640px){.stgy-grid{grid-template-columns:1fr}}
.stgy-lbl{color:#6e7681;font-size:.78em;letter-spacing:.05em;margin-bottom:6px;font-weight:600;text-transform:uppercase}
.stgy-level{font-size:2em;font-weight:700;margin-bottom:8px;line-height:1}
.stgy-bar-bg{background:#21262d;border-radius:4px;height:6px;margin-bottom:10px}
.stgy-bar{height:6px;border-radius:4px}
.stgy-tag{font-size:.88em;font-weight:600}
.stgy-body{font-size:.87em;color:#c9d1d9;line-height:1.75}
.stgy-foot{border-top:1px solid #21262d;padding-top:10px;font-size:.80em;color:#6e7681;display:flex;align-items:center;flex-wrap:wrap;gap:6px}
.news-box{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:16px 18px;margin-bottom:8px}
.news-box ul{list-style:none}
.news-box li{padding:8px 0;border-bottom:1px solid #21262d;font-size:.88em}
.news-box li:last-child{border-bottom:none}
.news-box a{color:#e6edf3;text-decoration:none}
.ndate{display:block;color:#6e7681;font-size:.78em;margin-top:3px}
.wg-card{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:4px 0;margin-bottom:8px}
.wg-tbl{width:100%;border-collapse:collapse}
.wg-tbl tr{border-bottom:1px solid #21262d}
.wg-tbl tr:last-child{border-bottom:none}
.wg-tbl td{padding:10px 16px;font-size:.86em;vertical-align:middle}
.wg-lbl{width:160px;color:#6e7681;white-space:nowrap}
.wg-split{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media(max-width:700px){.wg-split{grid-template-columns:1fr}}
.wg-half{padding:4px 0}
.wg-ft-tbl th{padding:7px 14px;font-size:.78em;color:#6e7681;border-bottom:1px solid #21262d;font-weight:600}
.wg-ft-date{color:#6e7681;white-space:nowrap;width:60px}
.footer{text-align:center;color:#6e7681;font-size:.78em;padding:22px 0;border-top:1px solid #21262d;margin-top:24px}
.zz8-card{background:#161b22;border:1px solid #21262d;border-radius:10px;padding:16px 20px;margin-bottom:8px}
.zz8-header{display:flex;align-items:baseline;flex-wrap:wrap;gap:8px;margin-bottom:14px;border-bottom:1px solid #21262d;padding-bottom:10px}
.zz8-title{color:#58a6ff;font-size:1em;font-weight:700}
.zz8-sub{color:#6e7681;font-size:.78em}
.zz8-stats{display:flex;align-items:center;gap:32px;flex-wrap:wrap}
.zz8-main{text-align:center;min-width:120px}
.zz8-rate{font-size:2.6em;font-weight:700;line-height:1}
.zz8-rate-lbl{color:#6e7681;font-size:.75em;margin-top:4px}
.zz8-side{display:flex;gap:24px;flex-wrap:wrap}
.zz8-item{display:flex;flex-direction:column;align-items:center;min-width:60px}
.zz8-val{font-size:1.25em;font-weight:700}
.zz8-lbl{color:#6e7681;font-size:.75em;margin-top:2px}
.zz8-fb{border-top:1px solid #21262d;margin-top:14px;padding-top:12px}
.zz8-fb-hdr{margin-bottom:8px;color:#6e7681;font-size:.8em;font-weight:600}
.zz8-fb-row{display:flex;gap:10px;align-items:baseline;padding:5px 0;border-bottom:1px solid #21262d;font-size:.85em}
.zz8-fb-row:last-child{border-bottom:none}
.zz8-fb-time{color:#6e7681;white-space:nowrap;min-width:48px;font-size:.8em}
.zz8-fb-text{color:#c9d1d9;text-decoration:none;line-height:1.5}
"""


def build_html(data: dict) -> str:
    """把 /report/latest 的結構化資料組成完整 HTML，發布到 GitHub Pages 用。"""
    now_str = datetime.now().strftime("%Y年%m月%d日  %H:%M 產生")
    from app.report.fetchers import MARKETS_FULL

    cards = "".join(market_card(m, d) for m, d in zip(MARKETS_FULL, data["markets_raw"]))
    top_rows = sector_rows(data["sectors"]["tw_top"], True)
    bot_rows = sector_rows(data["sectors"]["tw_bottom"], False)
    us_top_rows = sector_rows(data["sectors"]["us_top"], True)
    us_bot_rows = sector_rows(data["sectors"]["us_bottom"], False)
    news_li = news_items_html(data["news"])
    stgy_html = strategy_html(data["strategy"])
    wg_html = wantgoo_panel_html(data["wantgoo"])
    zz8_html = zz8_panel_html(data["contrarian_8zz"], data["fb_posts"])

    return f'''<!DOCTYPE html>
<html lang="zh-TW">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>每日投資晨報 {datetime.now().strftime("%Y-%m-%d")}</title>
<style>{CSS}</style>
</head>
<body>

<div class="header">
  <h1>每日投資晨報</h1>
  <div class="ts">{now_str}</div>
</div>

<div class="sec-title">大盤指數 — MA 多空判斷</div>
<div class="cards">{cards}</div>

<div class="sec-title">建議資金水位 ／ 操作避險策略</div>
{stgy_html}

<div class="sec-title">台股外資散戶期貨觀察</div>
{wg_html}

<div class="sec-title">族群漲跌幅排行（今日）</div>
<div class="sector-grid">
  <div class="stbl"><div class="stbl-hdr">台股&nbsp;<span style="color:#e8323c">▲ 前五大漲幅</span></div><table>{top_rows}</table></div>
  <div class="stbl"><div class="stbl-hdr">台股&nbsp;<span style="color:#00b07a">▼ 前五大跌幅</span></div><table>{bot_rows}</table></div>
  <div class="stbl"><div class="stbl-hdr">美股&nbsp;<span style="color:#e8323c">▲ 前五大漲幅</span></div><table>{us_top_rows}</table></div>
  <div class="stbl"><div class="stbl-hdr">美股&nbsp;<span style="color:#00b07a">▼ 前五大跌幅</span></div><table>{us_bot_rows}</table></div>
</div>

<div class="sec-title">8zz 反指標戰績</div>
{zz8_html}

<div class="sec-title">重大財經新聞</div>
<div class="news-box"><ul>{news_li}</ul></div>

<div class="footer">
  資料來源：Yahoo Finance ／ CMoney ／ Finviz ／ Google News<br>
  本報告僅供參考，不構成投資建議
</div>

</body>
</html>'''
