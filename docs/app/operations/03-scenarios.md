# 運用シナリオ

JVStable の代表的な運用シナリオと実行手順を説明する。

---

## 1. 初回構築

レース・出走馬・マスタ・オッズを全期間で揃える場合の手順。

### 1.1 推奨する実行順序

1. **マスタを最初に実行**（騎手名・調教師名の冗長化に必要）
2. **レース → オッズ → マイニング** の順

### 1.2 実行コマンド

```bash
# 1. マスタを1回だけ取得（DIFF → DIFN）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# 2. レース・オッズ・マイニングを一連で取得
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

### 1.3 注意事項

- **5 年を超える期間は分割実行を推奨**（例: 5 年ずつ）
- `--setup` で option=4（セットアップ）を使用し、保持期間制限を避ける
- マスタは 1 回実行すればよい

### 1.4 所要時間の目安

| 期間 | 所要時間（目安） |
|------|-----------------|
| 1 年分 | 数時間 |
| 5 年分 | 1〜2 日 |
| 全期間（約 40 年） | 1〜2 週間 |

JV-Link の取得速度は API 側の制限を受ける。

---

## 2. 日次・週次更新

定期的にデータを更新する場合の手順。

### 2.1 通常更新

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 2.2 増分取得

DB の水準以降のデータのみ取得する。

```bash
uv run python -m jvstable.cli load-data --start-date 2020-01-01 --end-date 2025-02-03 --incremental
```

### 2.3 タスクスケジューラでの定期実行

Windows タスクスケジューラで毎日実行する例:

```
プログラム: C:\path\to\.venv\Scripts\python.exe
引数: -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --log-file C:\path\to\logs\daily.log
開始: C:\path\to\jvstable
```

---

## 3. マスタ更新

新規騎手・調教師が増えた場合のマスタ更新。

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31 --phase masters
```

**注意**: 既に投入済みの race_entries の冗長化フィールド（jockey_name, trainer_name）は更新されない。

---

## 4. 障害時の対応

### 4.1 処理が途中で停止した場合

同じコマンドを再実行する。UPSERT により冪等に処理される。

```bash
# 途中で停止した場合、同じコマンドを再実行
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

### 4.2 データ不整合が疑われる場合

1. **check-stubs で残留ゴーストを確認**

   ```bash
   uv run python -m jvstable.cli check-stubs
   ```

2. **該当期間で再取得**

   ```bash
   uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-01-31
   ```

### 4.3 スキーマ・制約違反の場合

init-db で完全初期化のうえ、load-data で再投入する。

```bash
uv run python -m jvstable.cli init-db
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

詳細は [TROUBLESHOOTING.md](../../../TROUBLESHOOTING.md) を参照する。

---

## 5. code_masters の更新

`schemas/seeds/code_masters.sql` を更新した後、既存 DB にだけ反映する。

```bash
uv run python -m jvstable.cli seed-code-masters
```

**注意**: init-db は完全初期化のため、code_masters だけ更新したい場合は seed-code-masters を使用する。

---

## 6. データ品質モニタリング

### 6.1 残留ゴースト検知

7 日以上 `is_stub=TRUE` のままのレコードを検知する。

```bash
uv run python -m jvstable.cli check-stubs
```

定期的に実行し、ゴースト滞留を監視する。

### 6.2 メトリクス確認

load-data 実行後のログから METRICS 行を抽出する。

```bash
grep "METRICS " logs/jvstable.log
```

---

## 7. 関連ドキュメント

- 初回セットアップ: [01-setup.md](01-setup.md)
- コマンド一覧: [02-commands.md](02-commands.md)
- マイグレーション: [04-migration.md](04-migration.md)
- バックアップ・リカバリ: [05-backup-recovery.md](05-backup-recovery.md)
