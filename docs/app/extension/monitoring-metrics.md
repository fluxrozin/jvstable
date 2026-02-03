# 監視・メトリクス外部送信

監視・メトリクスの高度化（外部サービスへの送信、ダッシュボード）の設計を定義する。

---

## 1. 現状

現在のメトリクス:

- load-data 実行時に `METRICS` プレフィックスの JSON 行をログに出力
- ログファイルから grep で抽出可能

詳細は [../operations/06-devops.md](../operations/06-devops.md) を参照する。

---

## 2. 高度化の候補

### 2.1 メトリクス送信先

| サービス | 用途 |
|----------|------|
| Prometheus | メトリクス収集・クエリ |
| Grafana | ダッシュボード |
| CloudWatch | AWS 環境での監視 |
| Datadog | 統合監視プラットフォーム |

### 2.2 送信するメトリクス

| メトリクス | 型 | 説明 |
|-----------|-----|------|
| load_data_records_total | Counter | 取得レコード総数 |
| load_data_elapsed_seconds | Gauge | 処理時間 |
| load_data_errors_total | Counter | エラー数 |
| stub_records_count | Gauge | 残留ゴースト数 |

---

## 3. 実装方針

### 3.1 Prometheus 形式

```python
# メトリクス定義
from prometheus_client import Counter, Gauge, push_to_gateway

records_counter = Counter('load_data_records_total', 'Total records loaded', ['record_type'])
elapsed_gauge = Gauge('load_data_elapsed_seconds', 'Elapsed time in seconds')

# 送信
push_to_gateway('localhost:9091', job='jvstable', registry=registry)
```

### 3.2 ファイル出力（Prometheus Node Exporter 用）

```
# /var/lib/node_exporter/textfile_collector/jvstable.prom
load_data_records_total{record_type="RA"} 1234
load_data_records_total{record_type="SE"} 5678
load_data_elapsed_seconds 123.45
```

---

## 4. ダッシュボード

### 4.1 Grafana パネル

| パネル | 内容 |
|--------|------|
| レコード数推移 | 日次の取得レコード数 |
| 処理時間推移 | load-data の所要時間 |
| エラー数 | 日次のエラー数 |
| ゴースト数 | 残留ゴーストの推移 |

### 4.2 アラート

| 条件 | アラート |
|------|---------|
| エラー数 > 10 | Slack / Email 通知 |
| 処理時間 > 閾値 | Slack / Email 通知 |
| ゴースト数 > 100 | Slack / Email 通知 |

---

## 5. 関連ドキュメント

- DevOps: [../operations/06-devops.md](../operations/06-devops.md)
- 容量計画: [../../database/60-capacity-operations.md](../../database/60-capacity-operations.md)
