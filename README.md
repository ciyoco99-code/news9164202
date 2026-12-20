# ニュース10選 (毎朝7時・18時 / スマホ通知)

日本＋世界のニュースを10本に絞り、スマホにプッシュ通知します。通知をタップすると10本のリストページが開き、各記事へ飛べます。

## セットアップ (約10分・すべて無料)
1. **スマホ**: アプリ「ntfy」(iOS/Android)をインストール → 購読(Subscribe)で、他人に推測されない長いトピック名を入力
   例: `news-xxxxxxxxxxxx` (ランダムな文字列にする。知っていれば誰でも購読できるため)
2. **GitHub**: このフォルダを新しいリポジトリにpush
3. リポジトリ Settings → Secrets and variables → Actions
   - Secrets: `NTFY_TOPIC` = 手順1のトピック名
   - Secrets(任意): `ANTHROPIC_API_KEY` = あればClaudeが重要度で厳選＋日本語要約。無ければ媒体ごとの均等選定
   - Variables: `PAGE_URL` = `https://<ユーザー名>.github.io/<リポジトリ名>/`
4. Settings → Pages → Branch: `main` / フォルダ `/docs` を選択
5. Actions タブ → news-digest → **Run workflow** で試運転

## メモ
- ニュース元は日本語メディア(NHK・Yahoo!ニュース・朝日・毎日)のみ。タイトルに日本語を含まない記事は自動で除外します
- 世界のニュースはNHK国際・Yahoo!国際から取るため、日本5：世界5が埋まらない日は日本が多くなります
- 実行時刻: cronはUTC指定 (22:00 UTC=7:00 JST, 09:00 UTC=18:00 JST)。GitHubの混雑で数分〜十数分遅れることがあります
- ニュース元の変更は `news_digest.py` 冒頭の `FEEDS` を編集
- ページをスマホのホーム画面に追加しておくと、通知を見逃してもすぐ開けます
