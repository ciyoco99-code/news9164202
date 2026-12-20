#!/usr/bin/env python3
"""日本+世界のニュースから10本を厳選し、ページ生成 & スマホにプッシュ通知する。"""
import html, json, os, re, time
from datetime import datetime, timedelta, timezone
import feedparser, requests

JST = timezone(timedelta(hours=9))
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")            # 必須: 推測されにくい長い名前に
PAGE_URL = os.environ.get("PAGE_URL", "")                # 例: https://<user>.github.io/<repo>/
API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")        # 任意: あれば Claude が厳選
MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6")
N, N_JP = 10, 5                                          # 合計10本 / うち日本5本目安
WINDOW_H = 14                                            # 直近14時間の記事を対象

FEEDS = [  # (名前, URL, 地域) ※すべて日本語メディア
    ("NHK 主要", "https://www3.nhk.or.jp/rss/news/cat0.xml", "jp"),
    ("NHK 政治", "https://www3.nhk.or.jp/rss/news/cat4.xml", "jp"),
    ("NHK 経済", "https://www3.nhk.or.jp/rss/news/cat5.xml", "jp"),
    ("NHK 国際", "https://www3.nhk.or.jp/rss/news/cat6.xml", "world"),
    ("Yahoo!ニュース 主要", "https://news.yahoo.co.jp/rss/topics/top-picks.xml", "jp"),
    ("Yahoo!ニュース 経済", "https://news.yahoo.co.jp/rss/topics/business.xml", "jp"),
    ("Yahoo!ニュース 国際", "https://news.yahoo.co.jp/rss/topics/world.xml", "world"),
    ("朝日新聞", "https://www.asahi.com/rss/asahi/newsheadlines.rdf", "jp"),
    ("毎日新聞", "https://mainichi.jp/rss/etc/mainichi-flash.rss", "jp"),
]

JA = re.compile(r"[\u3040-\u30ff]")  # ひらがな・カタカナ

def fetch():
    now = time.time(); items = []
    for name, url, region in FEEDS:
        try:
            d = feedparser.parse(url, agent="news-digest/1.0")
            for e in d.entries[:30]:
                t = e.get("published_parsed") or e.get("updated_parsed")
                ts = time.mktime(t) - time.timezone if t else now
                if now - ts > WINDOW_H * 3600: continue
                items.append(dict(title=html.unescape(e.get("title", "")).strip(),
                    link=e.get("link", ""), source=name, region=region, ts=ts,
                    summary=re.sub("<[^>]+>", "", html.unescape(e.get("summary", "")))[:200]))
        except Exception as ex:
            print(f"[warn] {name}: {ex}")
    seen, out = set(), []
    for it in sorted(items, key=lambda x: -x["ts"]):   # 重複除去
        k = re.sub(r"\W", "", it["title"].lower())[:30]
        if JA.search(it["title"]) and it["link"] and k not in seen:  # 日本語の記事のみ
            seen.add(k); out.append(it)
    return out

def pick_heuristic(items):
    """APIキーなし: 媒体ごとに交互に取り、日本/世界を半々に。"""
    def rr(region, n):
        by = {}
        for it in items:
            if it["region"] == region: by.setdefault(it["source"], []).append(it)
        res = []
        while len(res) < n and any(by.values()):
            for lst in by.values():
                if lst and len(res) < n: res.append(lst.pop(0))
        return res
    jp, wd = rr("jp", N_JP), rr("world", N - N_JP)
    return (jp + wd)[:N]

def pick_claude(items):
    cands = items[:80]
    listing = "\n".join(f"{i}. [{c['source']}] {c['title']} — {c['summary'][:100]}" for i, c in enumerate(cands))
    prompt = (f"以下は直近のニュース候補です。日本在住の読者向けに、重要度・影響の大きさ・話題の多様性を重視して"
              f"{N}本を選んでください。日本のニュース{N_JP}本前後、世界のニュース残りが目安。"
              "同じ出来事の重複や芸能・スポーツの小ネタは避けます。\n"
              '出力はJSONのみ: [{"i":番号,"summary":"日本語で40字以内の要約"}, ...]\n\n' + listing)
    r = requests.post("https://api.anthropic.com/v1/messages",
        headers={"x-api-key": API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json"},
        json={"model": MODEL, "max_tokens": 1500, "messages": [{"role": "user", "content": prompt}]}, timeout=90)
    r.raise_for_status()
    txt = r.json()["content"][0]["text"]
    picks = json.loads(re.search(r"\[.*\]", txt, re.S).group(0))
    out = []
    for p in picks[:N]:
        c = dict(cands[int(p["i"])]); c["ai_summary"] = p.get("summary", ""); out.append(c)
    return out

def render(picks, slot, stamp):
    rows = "".join(
        f'<li><a href="{html.escape(p["link"])}"><b>{html.escape(p["title"])}</b></a>'
        f'<small>{html.escape(p.get("ai_summary") or "")}</small>'
        f'<em>{html.escape(p["source"])}</em></li>' for p in picks)
    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ニュース10選</title>
<style>:root{{color-scheme:light dark}}body{{font:16px/1.6 -apple-system,sans-serif;max-width:640px;margin:0 auto;padding:16px}}
h1{{font-size:1.2rem}}ol{{padding-left:1.4em}}li{{margin:0 0 14px}}a{{text-decoration:none}}small,em{{display:block;opacity:.7}}em{{font-size:.8rem}}</style></head>
<body><h1>📰 {stamp} {slot}のニュース10選</h1><ol>{rows}</ol></body></html>"""

def notify(picks, slot):
    if not NTFY_TOPIC: print("[info] NTFY_TOPIC未設定のため通知スキップ"); return
    body = "\n".join(f"{i+1}. {p['title']}" for i, p in enumerate(picks))
    payload = {"topic": NTFY_TOPIC, "title": f"📰 {slot}のニュース10選", "message": body[:3500],
               "tags": ["newspaper"], "priority": 3}
    if PAGE_URL: payload["click"] = PAGE_URL
    requests.post("https://ntfy.sh/", json=payload, timeout=30).raise_for_status()

def main():
    now = datetime.now(JST)
    slot = "朝" if now.hour < 12 else "夕"
    items = fetch(); print(f"候補 {len(items)} 件")
    try: picks = pick_claude(items) if (API_KEY and items) else pick_heuristic(items)
    except Exception as ex:
        print(f"[warn] Claude選定失敗、簡易選定に切替: {ex}"); picks = pick_heuristic(items)
    os.makedirs("docs", exist_ok=True)
    open("docs/index.html", "w", encoding="utf-8").write(render(picks, slot, now.strftime("%-m/%-d")))
    json.dump(picks, open("docs/latest.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    notify(picks, slot)

if __name__ == "__main__": main()
