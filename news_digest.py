#!/usr/bin/env python3
"""天気 + ニュース10選 + 経済10選 + AI・プロンプト10選 を作り、ページ生成 & スマホにプッシュ通知する。"""
import html, json, os, re, time
from datetime import datetime, timedelta, timezone
import feedparser, requests

JST = timezone(timedelta(hours=9))
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")            # 必須: 推測されにくい長い名前
PAGE_URL = os.environ.get("PAGE_URL", "")                # 例: https://<user>.github.io/<repo>/
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")        # 任意: あればClaudeが厳選
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
N, N_JP = 10, 5                                          # ニュース合計10本 / うち日本5本目安
N_BIZ = 10                                               # 経済ニュース10本
N_AI = 10                                                # AI・プロンプト情報10本
WINDOW_H = 14                                            # 対象にする記事の新しさ(時間)
WINDOW_OTHER = {"biz": 26, "ai": 30}                     # 経済・AIは記事数が少ないので長めに

CITIES = [  # (表示名, 緯度, 経度)  ← 地点を変えたいときはここを編集
    ("東京", 35.6895, 139.6917),
    ("千葉県(千葉市)", 35.6073, 140.1063),
]

FEEDS = [  # (名前, URL, 区分)  区分: jp=国内 / world=世界 / biz=経済 / ai=AI   ※すべて日本語メディア
    ("NHK 主要", "https://www3.nhk.or.jp/rss/news/cat0.xml", "jp"),
    ("NHK 政治", "https://www3.nhk.or.jp/rss/news/cat4.xml", "jp"),
    ("NHK 国際", "https://www3.nhk.or.jp/rss/news/cat6.xml", "world"),
    ("Yahoo!ニュース 主要", "https://news.yahoo.co.jp/rss/topics/top-picks.xml", "jp"),
    ("Yahoo!ニュース 国際", "https://news.yahoo.co.jp/rss/topics/world.xml", "world"),
    ("朝日新聞", "https://www.asahi.com/rss/asahi/newsheadlines.rdf", "jp"),
    ("毎日新聞", "https://mainichi.jp/rss/etc/mainichi-flash.rss", "jp"),
    ("NHK 経済", "https://www3.nhk.or.jp/rss/news/cat5.xml", "biz"),
    ("Yahoo!ニュース 経済", "https://news.yahoo.co.jp/rss/topics/business.xml", "biz"),
    ("東洋経済オンライン", "https://toyokeizai.net/list/feed/rss", "biz"),
    ("ダイヤモンド・オンライン", "https://diamond.jp/list/feed", "biz"),
    # --- AI・プロンプト ---
    ("ITmedia AI+", "https://rss.itmedia.co.jp/rss/2.0/aiplus.xml", "ai"),
    ("ITmedia NEWS", "https://rss.itmedia.co.jp/rss/2.0/news_bursts.xml", "ai"),
    ("GIGAZINE", "https://gigazine.net/news/rss_2.0/", "ai"),
    ("Publickey", "https://www.publickey1.jp/atom.xml", "ai"),
    ("Zenn ChatGPT", "https://zenn.dev/topics/chatgpt/feed", "ai"),
    ("Zenn LLM", "https://zenn.dev/topics/llm/feed", "ai"),
    ("Zenn Claude", "https://zenn.dev/topics/claude/feed", "ai"),
    ("Qiita ChatGPT", "https://qiita.com/tags/chatgpt/feed", "ai"),
    ("Qiita LLM", "https://qiita.com/tags/llm/feed", "ai"),
    ("Qiita プロンプト", "https://qiita.com/tags/promptengineering/feed", "ai"),
]

# AI以外の記事も混ざる総合媒体は、AI関連キーワードを含む記事だけ通す
AI_FILTER = {"ITmedia NEWS", "GIGAZINE", "Publickey"}
AI_KW = re.compile(r"AI|生成|LLM|ChatGPT|GPT|Claude|Gemini|Copilot|OpenAI|Anthropic|プロンプト|機械学習|"
                   r"エージェント|MCP|RAG|Cursor|Llama|DeepSeek|Perplexity|Grok|NotebookLM|画像生成|Stable Diffusion", re.I)

JA = re.compile(r"[\u3040-\u30ff]")  # ひらがな・カタカナを含む=日本語の記事

# ---------- 天気 (Open-Meteo: 無料・キー不要) ----------
def wmo(code):
    c = int(code)
    if c == 0: return "☀️", "快晴"
    if c == 1: return "🌤️", "晴れ"
    if c == 2: return "⛅", "晴れ時々くもり"
    if c == 3: return "☁️", "くもり"
    if c in (45, 48): return "🌫️", "霧"
    if 51 <= c <= 57: return "🌦️", "霧雨"
    if 61 <= c <= 67: return "🌧️", "雨"
    if 71 <= c <= 77 or c in (85, 86): return "❄️", "雪"
    if 80 <= c <= 82: return "🌦️", "にわか雨"
    if c >= 95: return "⛈️", "雷雨"
    return "🌡️", "不明"

def get_weather(day):
    """day=0 今日 / 1 明日"""
    out = []
    for name, lat, lon in CITIES:
        try:
            r = requests.get("https://api.open-meteo.com/v1/forecast", timeout=30, params=dict(
                latitude=lat, longitude=lon, timezone="Asia/Tokyo", forecast_days=2,
                daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"))
            r.raise_for_status(); d = r.json()["daily"]
            icon, text = wmo(d["weather_code"][day])
            pop = d["precipitation_probability_max"][day]
            out.append(dict(city=name, icon=icon, text=text,
                            hi=round(d["temperature_2m_max"][day]), lo=round(d["temperature_2m_min"][day]),
                            pop=None if pop is None else int(pop)))
        except Exception as ex:
            print(f"[warn] 天気 {name}: {ex}")
    return out

def weather_line(w):
    pop = "" if w["pop"] is None else f" 降水{w['pop']}%"
    return f"{w['icon']} {w['city']}：{w['text']} {w['hi']}℃/{w['lo']}℃{pop}"

# ---------- ニュース ----------
def fetch():
    now = time.time(); items = []
    for name, url, region in FEEDS:
        window = WINDOW_OTHER.get(region, WINDOW_H)
        try:
            d = feedparser.parse(url, agent="news-digest/1.0")
            for e in d.entries[:40]:
                t = e.get("published_parsed") or e.get("updated_parsed")
                ts = time.mktime(t) - time.timezone if t else now
                if now - ts > window * 3600: continue
                title = html.unescape(e.get("title", "")).strip()
                summ = re.sub("<[^>]+>", "", html.unescape(e.get("summary", "")))[:200]
                if name in AI_FILTER and not AI_KW.search(title + summ): continue
                items.append(dict(title=html.unescape(e.get("title", "")).strip(),
                    link=e.get("link", ""), source=name, region=region, ts=ts,
                    summary=re.sub("<[^>]+>", "", html.unescape(e.get("summary", "")))[:200]))
        except Exception as ex:
            print(f"[warn] {name}: {ex}")
    seen, out = set(), []
    for it in sorted(items, key=lambda x: -x["ts"]):   # 重複除去 + 日本語の記事のみ
        k = re.sub(r"\W", "", it["title"].lower())[:30]
        if JA.search(it["title"]) and it["link"] and k not in seen:
            seen.add(k); out.append(it)
    return out

def round_robin(items, n):
    by = {}
    for it in items: by.setdefault(it["source"], []).append(it)
    res = []
    while len(res) < n and any(by.values()):
        for lst in by.values():
            if lst and len(res) < n: res.append(lst.pop(0))
    return res

def pick_news_heuristic(items):
    jp = round_robin([i for i in items if i["region"] == "jp"], N_JP)
    wd = round_robin([i for i in items if i["region"] == "world"], N - N_JP)
    return (jp + wd)[:N]

def ask_claude(cands, n, instruction):
    cands = cands[:80]
    listing = "\n".join(f"{i}. [{c['source']}] {c['title']} — {c['summary'][:100]}" for i, c in enumerate(cands))
    prompt = (f"以下は直近のニュース候補です。{instruction}{n}本を選んでください。"
              "同じ出来事の重複は避けます。\n"
              '出力はJSONのみ: [{"i":番号,"summary":"日本語で40字以内の要約"}, ...]\n\n' + listing)
    r = requests.post("https://api.anthropic.com/v1/messages",
        headers={"x-api-key": API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": MODEL, "max_tokens": 1500, "messages": [{"role": "user", "content": prompt}]}, timeout=90)
    r.raise_for_status()
    txt = r.json()["content"][0]["text"]
    picks = json.loads(re.search(r"\[.*\]", txt, re.S).group(0))
    out = []
    for p in picks[:n]:
        c = dict(cands[int(p["i"])]); c["ai_summary"] = p.get("summary", ""); out.append(c)
    return out

def pick_ai_heuristic(cands):
    """APIキーなし: 『プロンプト』を含む記事を最大4本 + 残りは新着ニュース系を媒体ごとに均等に。"""
    pr = [i for i in cands if "プロンプト" in i["title"] or "プロンプト" in i["summary"]]
    first = round_robin(pr, 4)
    rest = [i for i in cands if i not in first]
    return first + round_robin(rest, N_AI - len(first))

def choose(items):
    gen = [i for i in items if i["region"] in ("jp", "world")]
    try:
        if not (API_KEY and gen): raise RuntimeError("APIキーなし")
        news = ask_claude(gen, N, f"日本在住の読者向けに、重要度・影響の大きさ・話題の多様性を重視し、日本のニュース{N_JP}本前後・世界のニュース残りを目安に、芸能・スポーツの小ネタは避けて")
    except Exception as ex:
        print(f"[info] ニュース: 簡易選定 ({ex})"); news = pick_news_heuristic(items)
    used = {p["link"] for p in news}
    biz = [i for i in items if i["region"] == "biz" and i["link"] not in used]
    try:
        if not (API_KEY and biz): raise RuntimeError("APIキーなし")
        econ = ask_claude(biz, N_BIZ, "経済・金融・市場・為替・物価・企業・政策の観点から、重要度と影響の大きさを重視して")
    except Exception as ex:
        print(f"[info] 経済: 簡易選定 ({ex})"); econ = round_robin(biz, N_BIZ)
    used |= {p["link"] for p in econ}
    ai = [i for i in items if i["region"] == "ai" and i["link"] not in used]
    try:
        if not (API_KEY and ai): raise RuntimeError("APIキーなし")
        ai_picks = ask_claude(ai, N_AI, "AI関連の「新しい情報（新モデル・新機能・サービス発表・研究）」と「すぐ試せるプロンプトの紹介・活用ノウハウ」を半々くらいで、新しさと実用性を重視して")
    except Exception as ex:
        print(f"[info] AI: 簡易選定 ({ex})"); ai_picks = pick_ai_heuristic(ai)
    return news, econ, ai_picks

# ---------- 出力 ----------
def li(p):
    sub = f'<small>{html.escape(p["ai_summary"])}</small>' if p.get("ai_summary") else ""
    return (f'<li><a href="{html.escape(p["link"])}"><b>{html.escape(p["title"])}</b></a>{sub}'
            f'<em>{html.escape(p["source"])}</em></li>')

def render(weather, news, econ, ai, slot, stamp, wlabel):
    wrows = "".join(f"<li>{html.escape(weather_line(w))}</li>" for w in weather) or "<li>天気を取得できませんでした</li>"
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ニュース10選</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.6 -apple-system,sans-serif;max-width:640px;margin:0 auto;padding:16px}}
h1{{font-size:1.2rem}}h2{{font-size:1.05rem;margin:28px 0 8px;padding-bottom:4px;border-bottom:1px solid #8885}}
ol{{padding-left:1.4em}}ul.w{{list-style:none;padding:0}}li{{margin:0 0 14px}}ul.w li{{margin:0 0 6px}}
a{{text-decoration:none}}small,em{{display:block;opacity:.7}}em{{font-size:.8rem}}</style></head>
<body><h1>📰 {stamp} {slot}のまとめ</h1>
<h2>🌤️ {wlabel}の天気</h2><ul class="w">{wrows}</ul>
<h2>📰 ニュース10選</h2><ol>{"".join(li(p) for p in news)}</ol>
<h2>💹 経済ニュース{len(econ)}選</h2><ol>{"".join(li(p) for p in econ)}</ol>
<h2>🤖 AI・プロンプト情報{len(ai)}選</h2><ol>{"".join(li(p) for p in ai)}</ol>
</body></html>"""

def notify(weather, news, slot, wlabel):
    if not NTFY_TOPIC: print("[info] NTFY_TOPIC未設定のため通知スキップ"); return
    parts = [f"【{wlabel}の天気】"] + [weather_line(w) for w in weather] + ["", "【ニュース10選】"]
    parts += [f"{i+1}. {p['title']}" for i, p in enumerate(news)]
    parts += ["", "▶ タップで経済ニュース・AI/プロンプト情報の各10選も見られます"]
    payload = {"topic": NTFY_TOPIC, "title": f"📰 {slot}のまとめ（天気・ニュース・経済・AI）",
               "message": "\n".join(parts)[:3500], "tags": ["newspaper"], "priority": 3}
    if PAGE_URL: payload["click"] = PAGE_URL
    requests.post("https://ntfy.sh/", json=payload, timeout=30).raise_for_status()

def main():
    now = datetime.now(JST)
    morning = now.hour < 12
    slot, day, wlabel = ("朝", 0, "今日") if morning else ("夕", 1, "明日")  # 夕方は明日の天気
    items = fetch(); print(f"候補 {len(items)} 件")
    news, econ, ai = choose(items)
    weather = get_weather(day)
    os.makedirs("docs", exist_ok=True)
    open("docs/index.html", "w", encoding="utf-8").write(
        render(weather, news, econ, ai, slot, now.strftime("%-m/%-d"), wlabel))
    json.dump(dict(weather=weather, news=news, economy=econ, ai=ai), open("docs/latest.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    notify(weather, news, slot, wlabel)

if __name__ == "__main__": main()
