# 運用

スクレイピングの実行タイミング、ログ、監視を定義する。

---

## 1. 実行タイミング

### 1.1 推奨スケジュール

| 対象 | タイミング | 理由 |
|------|-----------|------|
| コース物理特性 | 年1回（または改修時） | 頻繁に変わらない |
| 馬場指数 | 毎日（開催日前日〜当日） | 開催日に必要 |
| 他社指数 | 毎日（開催日前日〜当日） | 開催日に必要 |

### 1.2 メイン処理との分離

- スクレイピングは load-data とは**別プロセス**で実行する
- メイン処理（JV-Link からの取得）に影響を与えない
- **実行環境**: Dockerコンテナで分離実行（詳細は [07-architecture.md](07-architecture.md) 参照）

---

## 2. ログ

### 2.1 ログ出力

| レベル | 内容 |
|--------|------|
| INFO | 取得開始・完了・件数 |
| WARNING | リトライ発生 |
| ERROR | 取得失敗・パースエラー |

### 2.2 メトリクス

```
SCRAPE_METRICS {"source": "jra_course", "fetched": 100, "errors": 2, "elapsed_sec": 45.3}
```

---

## 3. 監視

### 3.1 監視項目

| 項目 | アラート条件 |
|------|-------------|
| エラー率 | 10% 以上でアラート |
| 取得件数 | 期待値の 80% 未満でアラート |
| 実行時間 | 閾値超過でアラート |

### 3.2 ダッシュボード

将来的に Grafana 等でダッシュボードを構築する（[../monitoring-metrics.md](../monitoring-metrics.md) 参照）。

---

## 4. 実行方法

### 4.1 Dockerコンテナでの実行

スクレイピングはDockerコンテナで実行する（詳細は [07-architecture.md](07-architecture.md) 参照）。

```powershell
# 手動実行
docker-compose run --rm scraper

# 特定のソースのみ実行
docker-compose run --rm scraper -e SCRAPE_SOURCE=jra_course
```

### 4.2 タスクスケジューラでの定期実行

Windowsタスクスケジューラで定期実行する場合：

```powershell
# 毎日8:00に実行
$action = New-ScheduledTaskAction -Execute "docker-compose" `
    -Argument "run --rm scraper" `
    -WorkingDirectory "C:\Users\aoki\Dropbox\Projects\jvstable"
$trigger = New-ScheduledTaskTrigger -Daily -At 8:00AM
Register-ScheduledTask -TaskName "jvstable-scraper" `
    -Action $action -Trigger $trigger
```

---

## 5. 関連ドキュメント

- レート制限・エラー: [03-rate-errors.md](03-rate-errors.md)
- テスト: [06-testing.md](06-testing.md)
- アーキテクチャ: [07-architecture.md](07-architecture.md)
