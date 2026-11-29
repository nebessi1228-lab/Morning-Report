import csv, datetime as dt, html, os
import pandas as pd, yfinance as yf, feedparser

JST = dt.timezone(dt.timedelta(hours=9))
CSS = ("body{font:15px/1.7 -apple-system,'Hiragino Sans',sans-serif;max-width:880px;margin:auto;padding:16px;background:#fff;color:#1d2733}"
       "h1{font-size:20px}h2{font-size:17px;border-left:4px solid #3578b5;padding-left:8px;margin-top:30px}"
       "table{border-collapse:collapse;width:100%;font-size:13px;white-space:nowrap}th{background:#3578b5;color:#fff}"
       "td,th{padding:5px 8px;border-bottom:1px solid #8884;text-align:left}.w{overflow-x:auto}.n{font-size:12px;opacity:.75}"
       "nav a{margin-right:12px}@media(prefers-color-scheme:dark){body{background:#12171d;color:#e6ebf0}a{color:#7ab8f5}}")

def analyze(df):
    df = df.dropna(subset=["Close", "High"])
    c = df["Close"]
    if len(c) < 60: return None
    r = {"close": c.iloc[-1], "chg": c.iloc[-1] / c.iloc[-2] - 1, "pts": 0, "tags": [], "gc": None, "tl": False, "pull": False, "touch": False}
    def add(p, t): r["pts"] += p; r["tags"].append(f"{t}({p:+d})")
    ma50, ma200 = c.rolling(50).mean().iloc[-1], c.rolling(200).mean().iloc[-1]
    r["up"] = bool(c.iloc[-1] > ma200 and ma50 > ma200)  # 200日分なければNaN→False
    if pd.isna(ma200): r["tags"].append("200日線:計算不可")
    if r["up"]: add(2, "上昇トレンド")
    dd = c.iloc[-1] / c.iloc[-20:].max() - 1
    if r["up"] and -0.10 <= dd <= -0.03 and c.iloc[-1] > ma50: r["pull"] = True; add(3, "押し目候補")
    if not pd.isna(ma200) and abs(c.iloc[-1] / ma200 - 1) <= 0.02: r["touch"] = True; add(2, "200日線タッチ監視")
    d = c.diff(); rsi = 100 - 100 / (1 + d.clip(lower=0).rolling(14).mean() / (-d.clip(upper=0)).rolling(14).mean())
    if 30 < rsi.iloc[-1] < 70: add(1, "RSI中立")
    macd = c.ewm(span=12).mean() - c.ewm(span=26).mean(); hist = macd - macd.ewm(span=9).mean()
    cross = (hist > 0) & (hist.shift() <= 0)
    for k, lab in enumerate(["当日", "1日前", "2日前"]):
        if cross.iloc[-1 - k]:
            r["gc"] = (lab, "ゼロ以下(反転型)" if macd.iloc[-1] < 0 else "ゼロ以上(加速型)"); add(2, "MACDゴールデンクロス"); break
    h, cc = df["High"].values[-120:], c.values[-120:]; n = len(h)
    piv = [i for i in range(5, n - 5) if h[i] == h[i - 5:i + 6].max()]
    if len(piv) >= 2:
        a, b = piv[-2], piv[-1]
        if h[b] < h[a] and b - a >= 10:
            s = (h[b] - h[a]) / (b - a); L = lambda k: h[a] + s * (k - a)
            if cc[-1] > L(n - 1) and cc[-2] <= L(n - 2): r["tl"] = True; add(3, "トレンドライン上抜け")
    return r

def earn_days(t):
    try:
        e = yf.Ticker(t).calendar.get("Earnings Date")
        days = (min(e) - dt.date.today()).days
        return days if days >= 0 else None
    except Exception:
        return None

def link(t): return f'<a href="https://www.tradingview.com/chart/?symbol={t}">{t}</a>'
def table(head, rows):
    th = "".join(f"<th>{h}</th>" for h in head)
    tr = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in row) + "</tr>" for row in rows)
    return f'<div class="w"><table><tr>{th}</tr>{tr}</table></div>' if rows else "<p class='n'>該当なし</p>"

def build(res, bad, grp, news, date):
    names = lambda f: [t for t, r in res.items() if f(r)]
    up = sum(r["up"] for r in res.values()) / max(len(res), 1)
    etf = " / ".join(f"{t} {res[t]['chg']:+.1%}" for t in ["SPY", "QQQ", "IWM", "SMH"] if t in res)
    rank = sorted(res.items(), key=lambda x: -x[1]["pts"])[:10]
    pts = [("地合い", f"監視銘柄の{up:.0%}が上昇トレンド。{etf}"),
           ("候補数", f"押し目{len(names(lambda r: r['pull']))} / TL上抜け{len(names(lambda r: r['tl']))} / 200日線タッチ{len(names(lambda r: r['touch']))} / MACD GC{len(names(lambda r: r['gc']))}"),
           ("TL上抜け", "・".join(map(link, names(lambda r: r["tl"]))) or "なし"),
           ("重なり", "押し目候補のうちMACD GCも点灯:" + ("・".join(map(link, names(lambda r: r["pull"] and r["gc"]))) or "なし"))]
    if bad: pts.append(("計算不可", "・".join(bad)))
    top = table(["順位", "銘柄", "グループ", "終値", "前日比", "スコア", "該当した材料"],
                [[i + 1, link(t), grp[t], f"${r['close']:,.2f}", f"{r['chg']:+.1%}", f"{r['pts']:+d}", " ・ ".join(r["tags"])] for i, (t, r) in enumerate(rank)])
    tl = table(["銘柄", "グループ", "終値"], [[link(t), grp[t], f"${r['close']:,.2f}"] for t, r in res.items() if r["tl"]])
    gc = table(["銘柄", "グループ", "終値", "クロス", "位置"], [[link(t), grp[t], f"${r['close']:,.2f}", *r["gc"]] for t, r in res.items() if r["gc"]])
    er = table(["銘柄", "グループ", "決算まで"], [[link(t), grp[t], f"{r['earn']}日後"] for t, r in sorted(res.items(), key=lambda x: x[1]["earn"] if x[1]["earn"] is not None else 99) if r["earn"] is not None and r["earn"] <= 14])
    nw = "".join(f'<li><a href="{html.escape(e.link)}">{html.escape(e.title)}</a></li>' for e in news) or "<li>取得できませんでした</li>"
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>モーニングレポート {date}</title><style>{CSS}</style></head><body>
<h1>モーニングレポート({date})</h1>
<nav><a href="#p">ポイント</a><a href="#t">Top10</a><a href="#l">TL上抜け</a><a href="#m">MACD</a><a href="#e">決算</a><a href="#n">ニュース</a><a href="#x">マクロ</a></nav>
<p class="n">機械集計による事実の記録であり、売買の推奨ではありません。銘柄名をタップするとTradingView(外部サイト)が開きます。</p>
<h2 id="p">本日のポイント</h2>{table(["項目", "内容"], [list(p) for p in pts])}
<h2 id="t">注目銘柄Top10</h2><p class="n">「今すぐ買うべき銘柄」の順位ではなく、「注目材料が多く揃っている銘柄」の順位です。材料が多い=上がる、という意味ではありません。</p>{top}
<h2 id="l">トレンドラインを上抜けた銘柄</h2>{tl}
<h2 id="m">MACDのゴールデンクロス一覧</h2>{gc}
<h2 id="e">決算が近い銘柄(14日以内)</h2>{er}
<h2 id="n">ニュース(Seeking Alpha・英語見出し)</h2><ul>{nw}</ul>
<h2 id="x">マクロ</h2><p><a href="https://www.tradingview.com/economic-calendar/">経済指標カレンダー(TradingView)</a></p>
</body></html>"""

def main():
    with open("tickers.csv", encoding="utf-8") as f: items = [(r["ticker"], r["group"]) for r in csv.DictReader(f)]
    grp = dict(items); tk = list(grp)
    data = yf.download(tk, period="14mo", auto_adjust=True, group_by="ticker", progress=False)
    res, bad = {}, []
    for t in tk:
        try: r = analyze(data[t])
        except Exception: r = None
        if r: res[t] = r
        else: bad.append(t)
    for t, r in res.items():
        r["earn"] = earn_days(t)
        if r["earn"] is not None and r["earn"] <= 7: r["pts"] -= 1; r["tags"].append("決算7日以内(-1)")
    try: news = feedparser.parse("https://seekingalpha.com/market_currents.xml", agent="Mozilla/5.0").entries[:10]
    except Exception: news = []
    date = data.index[-1].strftime("%Y-%m-%d") + f"終値時点・{dt.datetime.now(JST):%m/%d %H:%M}作成"
    os.makedirs("docs", exist_ok=True)
    open("docs/index.html", "w", encoding="utf-8").write(build(res, bad, grp, news, date))

if __name__ == "__main__": main()
