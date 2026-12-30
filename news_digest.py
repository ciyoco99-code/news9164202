#!/usr/bin/env python3
"""天気 + ニュース10選 + 経済10選 + AI・プロンプト10選 (1ページ目) と 推しアーティスト情報 (2ページ目) を作り、ページ生成 & スマホにプッシュ通知する。"""
import html, json, os, re, time
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
import feedparser, requests

JST = timezone(timedelta(hours=9))
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")            # 必須: 推測されにくい長い名前
PAGE_URL = os.environ.get("PAGE_URL", "")                # 例: https://<user>.github.io/<repo>/
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")        # 任意: あればClaudeが厳選
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
N, N_JP = 10, 5                                          # ニュース合計10本 / うち日本5本目安
N_BIZ = 10                                               # 経済ニュース10本
N_AI = 10                                                # AI・プロンプト情報10本
N_MUSIC = 10                                             # 推しアーティスト情報(2ページ目) 最大10本
MUSIC_KEEP_DAYS = 14                                     # 2ページ目に溜めておく日数
WINDOW_H = 14                                            # 対象にする記事の新しさ(時間)
WINDOW_OTHER = {"biz": 26, "ai": 30, "music": 72}                     # 経済・AIは記事数が少ないので長めに

CITIES = [  # (表示名, 緯度, 経度)  ← 地点を変えたいときはここを編集
    ("東京", 35.6895, 139.6917),
    ("千葉県(千葉市)", 35.6073, 140.1063),
]

FEEDS = [  # (名前, URL, 区分)  区分: jp=国内 / world=世界 / biz=経済 / ai=AI / music=音楽(2ページ目)   ※すべて日本語メディア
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
    # --- 音楽 (2ページ目) ---
    ("音楽ナタリー", "https://natalie.mu/music/feed/news", "music"),
    ("Real Sound", "https://realsound.jp/feed", "music"),
    ("Billboard JAPAN", "https://www.billboard-japan.com/rss/", "music"),
    ("Mikiki", "https://mikiki.tower.jp/feed/", "music"),
    ("OKMusic", "https://okmusic.jp/rss/", "music"),
]

# ---------- 2ページ目: 指定アーティスト ----------
ARTISTS = {  # 表示名: 記事に含まれていたら該当とみなす正規表現
    "BUCK-TICK": re.compile(r"BUCK[-\s]?TICK|バクチク", re.I),
    "凛として時雨": re.compile(r"凛として時雨|凛時雨|TK\s?from"),
    "藤井風": re.compile(r"藤井\s?風|Fujii\s?Kaze", re.I),
    "Ado": re.compile(r"(?<![A-Za-z])Ado(?![A-Za-z])", re.I),
    "ビョーク": re.compile(r"ビョーク|Bj[öo]rk", re.I),
    "ビリー・アイリッシュ": re.compile(r"ビリー[・･\s]?アイリッシュ|Billie\s?Eilish", re.I),
}
GNEWS_QUERY = {"BUCK-TICK": "BUCK-TICK", "凛として時雨": "凛として時雨", "藤井風": "藤井風",
               "Ado": "Ado 歌手", "ビョーク": "ビョーク", "ビリー・アイリッシュ": "ビリー・アイリッシュ"}
FEEDS += [(f"Googleニュース {k}",
           "https://news.google.com/rss/search?q=" + quote(q + " when:3d") + "&hl=ja&gl=JP&ceid=JP:ja", "music")
          for k, q in GNEWS_QUERY.items()]

def music_match(text):
    return [name for name, rx in ARTISTS.items() if rx.search(text)]

# AI以外の記事も混ざる総合媒体は、AI関連キーワードを含む記事だけ通す
AI_FILTER = {"ITmedia NEWS", "GIGAZINE", "Publickey"}
AI_KW = re.compile(r"AI|生成|LLM|ChatGPT|GPT|Claude|Gemini|Copilot|OpenAI|Anthropic|プロンプト|機械学習|"
                   r"エージェント|MCP|RAG|Cursor|Llama|DeepSeek|Perplexity|Grok|NotebookLM|画像生成|Stable Diffusion", re.I)

JA = re.compile(r"[\u3040-\u30ff]")  # ひらがな・カタカナを含む=日本語の記事
CJK = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")  # かな・漢字を含む(音楽ページ用の日本語判定)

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
                    link=e.get("link", ""), region=region, ts=ts,
                    source=((e.get("source") or {}).get("title") if name.startswith("Googleニュース") else None) or name,
                    summary=re.sub("<[^>]+>", "", html.unescape(e.get("summary", "")))[:200]))
        except Exception as ex:
            print(f"[warn] {name}: {ex}")
    seen, out = set(), []
    for it in sorted(items, key=lambda x: -x["ts"]):   # 重複除去 + 日本語の記事のみ
        k = re.sub(r"\W", "", it["title"].lower())[:30]
        if it["region"] == "music":                       # 指定アーティストに関する記事だけ残す
            it["artist"] = music_match(it["title"] + it["summary"])
            if not it["artist"] or not CJK.search(it["title"]): continue
        elif not JA.search(it["title"]): continue         # それ以外は日本語の記事のみ
        if it["link"] and k not in seen:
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

ARCHIVE = "docs/music_archive.json"

def pick_music_heuristic(pool):
    """アーティストごとに新しい順に並べ、アーティスト間で交互に取る(特定の人に偏らない)。"""
    by = {}
    for it in pool: by.setdefault(it["artist"][0], []).append(it)
    res = []
    while len(res) < N_MUSIC and any(by.values()):
        for lst in by.values():
            if lst and len(res) < N_MUSIC: res.append(lst.pop(0))
    return res

def build_music(items, used):
    """新着を過去14日分の履歴に足し、最新の最大10本を表示。前回の表示になかった記事に🆕を付ける。"""
    try: old = json.load(open(ARCHIVE, encoding="utf-8"))
    except Exception: old = []
    old_links = {o["link"] for o in old}
    cutoff = time.time() - MUSIC_KEEP_DAYS * 86400
    merged = {o["link"]: o for o in old if o.get("ts", 0) > cutoff
              and any(a in ARTISTS for a in o.get("artist", []))}  # 対象外になった人の記事は捨てる
    for c in items:
        if c["region"] == "music" and c["link"] not in used: merged.setdefault(c["link"], c)
    pool = sorted(merged.values(), key=lambda x: -x["ts"])
    os.makedirs("docs", exist_ok=True)
    json.dump(pool, open(ARCHIVE, "w", encoding="utf-8"), ensure_ascii=False)
    if not pool: return []
    try:
        if not API_KEY: raise RuntimeError("APIキーなし")
        picks = ask_claude(pool, N_MUSIC, "次のアーティストに関する情報(" + "・".join(ARTISTS) +
            ")から、ライブ/ツアー・新曲/リリース・メディア出演など重要度と新しさを重視し、アーティストが偏らないように")
        for p in picks:  # ask_claudeはartist情報を落とすので元記事から戻す
            p["artist"] = merged.get(p["link"], {}).get("artist", p.get("artist", []))
    except Exception as ex:
        print(f"[info] 音楽: 簡易選定 ({ex})"); picks = pick_music_heuristic([dict(x) for x in pool])
    for p in picks: p["new"] = p["link"] not in old_links
    return picks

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
    used |= {p["link"] for p in ai_picks}
    music_picks = build_music(items, used)
    return news, econ, ai_picks, music_picks

# ---------- 出力 ----------
STYLE = """:root{color-scheme:light dark}body{font:16px/1.6 -apple-system,sans-serif;max-width:640px;margin:0 auto;padding:16px}
h1{font-size:1.2rem}h2{font-size:1.05rem;margin:28px 0 8px;padding-bottom:4px;border-bottom:1px solid #8885}
ol{padding-left:1.4em}ul.w{list-style:none;padding:0}li{margin:0 0 14px}ul.w li{margin:0 0 6px}
a{text-decoration:none}small,em{display:block;opacity:.7}em{font-size:.8rem}
nav{display:flex;gap:8px;margin-bottom:12px}nav a.tab{flex:1;text-align:center;padding:8px;border:1px solid #8885;border-radius:8px}
nav a.tab.on{background:#8883;font-weight:bold}"""

def page(h1, body, active):
    tabs = [("index.html", "📰 ニュース", "news"), ("music.html", "🎤 推し", "music")]
    nav = "".join(f'<a class="tab{" on" if k == active else ""}" href="{h}">{t}</a>' for h, t, k in tabs)
    return (f'<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(h1)}</title>'
            f"<style>{STYLE}</style></head><body><nav>{nav}</nav><h1>{html.escape(h1)}</h1>{body}</body></html>")

def li(p):
    sub = f'<small>{html.escape(p["ai_summary"])}</small>' if p.get("ai_summary") else ""
    tag = "🆕 " if p.get("new") else ""
    art = ("🎤" + "・".join(p["artist"]) + " / ") if p.get("artist") else ""
    return (f'<li><a href="{html.escape(p["link"])}"><b>{tag}{html.escape(p["title"])}</b></a>{sub}'
            f'<em>{html.escape(art + p["source"])}</em></li>')

def section(title, picks):
    return f"<h2>{title}</h2><ol>{''.join(li(p) for p in picks)}</ol>"

def render(weather, news, econ, ai, slot, stamp, wlabel):
    wrows = "".join(f"<li>{html.escape(weather_line(w))}</li>" for w in weather) or "<li>天気を取得できませんでした</li>"
    body = (f'<h2>🌤️ {wlabel}の天気</h2><ul class="w">{wrows}</ul>'
            + section("📰 ニュース10選", news)
            + section(f"💹 経済ニュース{len(econ)}選", econ)
            + section(f"🤖 AI・プロンプト情報{len(ai)}選", ai))
    return page(f"{stamp} {slot}のまとめ", body, "news")

def render_music(music, slot, stamp):
    names = "・".join(ARTISTS)
    body = (f'<p><small>{html.escape(names)} に関する記事だけを集めています(過去{MUSIC_KEEP_DAYS}日分から新しい順)。🆕は前回なかった記事です。</small></p>'
            + (section(f"🎤 推しアーティスト情報 {len(music)}件", music) if music
               else "<p>該当する記事はまだ見つかっていません。</p>"))
    return page(f"{stamp} {slot}の推しアーティスト情報", body, "music")

def notify(weather, news, slot, wlabel):
    if not NTFY_TOPIC: print("[info] NTFY_TOPIC未設定のため通知スキップ"); return
    parts = [f"【{wlabel}の天気】"] + [weather_line(w) for w in weather] + ["", "【ニュース10選】"]
    parts += [f"{i+1}. {p['title']}" for i, p in enumerate(news)]
    parts += ["", "▶ タップで経済・AI/プロンプト情報、2ページ目で推しアーティスト情報も見られます"]
    payload = {"topic": NTFY_TOPIC, "title": f"📰 {slot}のまとめ（天気・ニュース・経済・AI）",
               "message": "\n".join(parts)[:3500], "tags": ["newspaper"], "priority": 3}
    if PAGE_URL: payload["click"] = PAGE_URL
    requests.post("https://ntfy.sh/", json=payload, timeout=30).raise_for_status()

def main():
    now = datetime.now(JST)
    morning = now.hour < 12
    slot, day, wlabel = ("朝", 0, "今日") if morning else ("夕", 1, "明日")  # 夕方は明日の天気
    items = fetch(); print(f"候補 {len(items)} 件")
    news, econ, ai, music = choose(items)
    weather = get_weather(day)
    os.makedirs("docs", exist_ok=True)
    open("docs/index.html", "w", encoding="utf-8").write(
        render(weather, news, econ, ai, slot, now.strftime("%-m/%-d"), wlabel))
    open("docs/music.html", "w", encoding="utf-8").write(render_music(music, slot, now.strftime("%-m/%-d")))
    json.dump(dict(weather=weather, news=news, economy=econ, ai=ai, music=music), open("docs/latest.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)
    notify(weather, news, slot, wlabel)

if __name__ == "__main__": main()
