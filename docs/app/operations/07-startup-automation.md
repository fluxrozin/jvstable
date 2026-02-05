# 起動方式と自動化

JVStable の起動方式の比較と、**常駐方式（PM2 + schedule）** による自動化の手順をまとめる。日次更新・複数時刻実行・発走前オッズ・障害復帰・PC 再起動後の自動復帰までを一括で扱う。

---

## 1. 常駐方式（PM2 + schedule）の概要

### 1.1 特徴

| 項目 | 内容 |
|------|------|
| **必要なもの** | **Node.js**（PM2 は Node.js 用プロセスマネージャのため） |
| **落ちても即復帰** | プロセスが異常終了すると PM2 が自動で再起動し、次の cron 時刻まで待機状態に戻る。`autorestart: true` のアプリは即再起動、cron ジョブは次回スケジュールで再実行 |
| **ログ・監視** | PM2 のログ管理（`pm2 logs`）・監視（`pm2 monit`）が使える。標準出力/標準エラーをファイルに保存可能 |
| **PC 再起動後** | **pm2 save** と **pm2-windows-startup** で、Windows 起動時に PM2 が復活し、保存したプロセス一覧を自動で再起動できる |

### 1.2 導入（Windows）

```powershell
# Node.js をインストール後
npm install -g pm2
npm install -g pm2-windows-startup

# Windows 起動時に PM2 を復活させる（レジストリに登録）
pm2-startup install
```

**注意**: `pm2 startup` は Linux/macOS 用。Windows では **pm2-windows-startup** の `pm2-startup install` を使う。

---

## 2. PM2 の設定

### 2.1 ecosystem ファイル

プロジェクトルートに `ecosystem.config.js` を置く。

```javascript
module.exports = {
  apps: [
    {
      name: "jvstable-dashboard",
      script: "streamlit",
      args: "run app.py --server.port 8501",
      cwd: "C:/path/to/jvstable",
      autorestart: true,
      watch: false,
      out_file: "logs/dashboard-out.log",
      error_file: "logs/dashboard-error.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss",
    },
    {
      // 日中: 7-16時に10分間隔で実行（出馬表・オッズのリアルタイム取得）
      name: "jvstable-daytime",
      script: "uv",
      args: "run python -m jvstable.cli load-data --log-file logs/daytime.log",
      cwd: "C:/path/to/jvstable",
      cron_restart: "*/10 7-16 * * *",
      autorestart: false,
      watch: false,
      out_file: "logs/daytime-out.log",
      error_file: "logs/daytime-error.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss",
    },
    {
      // 夜間: 20:25に1回実行（当日結果の確定取り込み）
      name: "jvstable-night",
      script: "uv",
      args: "run python -m jvstable.cli load-data --log-file logs/night.log",
      cwd: "C:/path/to/jvstable",
      cron_restart: "25 20 * * *",
      autorestart: false,
      watch: false,
      out_file: "logs/night-out.log",
      error_file: "logs/night-error.log",
      log_date_format: "YYYY-MM-DD HH:mm:ss",
    },
  ],
};
```

- **jvstable-dashboard**: Streamlit を常駐。落ちたら `autorestart: true` で即再起動。
- **jvstable-daytime**: 日中（7:00〜16:50）に 10 分間隔で実行。出馬表・オッズをリアルタイムで取得する。
- **jvstable-night**: 毎日 20:25 に 1 回実行。最終レース終了後に当日結果を確定取り込みする。

**日付のデフォルト**: `--start-date` / `--end-date` を省略すると当日日付が使用される。

**cron のタイムゾーン**: PM2 の cron_restart は **システムのタイムゾーン** に依存する。JST 20:30 にしたい場合は OS を JST にしておくか、cron 式を UTC 換算（例: 11:30）で調整する。

### 2.2 起動・保存・再起動後復帰

```powershell
# プロジェクトルートで
pm2 start ecosystem.config.js

# 現在のプロセス一覧を保存（~/.pm2/dump.pm2 に記録）
pm2 save

# 以降、PC 再起動時に pm2-windows-startup が PM2 を起動し、
# pm2 save で保存した一覧を復元する
```

**復帰の流れ**: PC 再起動 → Windows が PM2 を起動（pm2-startup の登録により）→ PM2 が `dump.pm2` を読み、保存されていたアプリ（jvstable-daily 等）を再登録 → 次回の cron_restart 時刻に実行。

### 2.3 ログ・監視

```powershell
# ログをリアルタイム表示
pm2 logs

# 監視ダッシュボード（CPU・メモリ・ログ）
pm2 monit

# プロセス一覧
pm2 list
pm2 status
```

---

## 3. 自動化のまとめ

以下は [03-scenarios.md](03-scenarios.md) の日次更新・自動化を一括でまとめたものである。

### 3.1 日次更新を毎日同じ時刻に実行

**レース日かどうかの判定は不要**。毎日同じ時刻に `load-data` を実行すればよい。開催日はデータが取り込まれ、非開催日は取得対象がなく短時間で終わる。UPSERT のためどちらも毎日回して問題ない。

- ecosystem の **cron_restart** で定期実行する。
- 日付を省略すると当日日付がデフォルトで使用される。

```bash
# 当日データを取り込む（日付省略でデフォルト＝当日）
uv run python -m jvstable.cli load-data
```

### 3.2 日中のリアルタイム取得と夜間の確定取り込み

ecosystem の例では **2 つのジョブ**を分離している。

| ジョブ | cron_restart | 目的 |
|--------|--------------|------|
| jvstable-daytime | `*/10 7-16 * * *` | 日中 10 分間隔で出馬表・オッズを取得 |
| jvstable-night | `25 20 * * *` | 最終レース後に当日結果を確定取り込み |

いずれも「毎日」そのスケジュールで回し、開催日だけデータが増える運用でよい。

### 3.3 発走前オッズの取得

- **日中 10 分間隔**（`*/10 7-16 * * *`）で実行することで、各レースの発走前後に複数回オッズが取得される。30 分前〜1 時間前のオッズはこの範囲でカバーできる。
- より短い間隔（例: 5 分ごと）にしたい場合は `*/5 7-16 * * *` に変更する。
- 厳密に「発走 30 分前」をレース単位で揃える場合は、発走時刻を参照するスケジューラやスクリプトを別途用意する（現行 CLI の外の拡張）。

### 3.4 日次ジョブの失敗時リトライ

cron で 1 日 1 回だけ起動する場合、その回が失敗すると翌日まで再実行されない。失敗時に自動リトライしたい場合は、**ラッパースクリプト**で「失敗したら一定間隔で最大 N 回まで再実行」し、そのラッパーを PM2 の cron_restart で起動する。

例: Python で `subprocess.run(..., check=True)` を try/except で囲み、失敗時に 5 分待って最大 3 回までリトライしてから終了。終了後は PM2 が翌日の cron 時刻に再起動する。

### 3.5 ダッシュボード（Streamlit）の常駐

- ecosystem に `jvstable-dashboard` を追加し、`autorestart: true` で常駐させる。
- 落ちても PM2 が即再起動し、待機状態に復帰する。

### 3.6 PC 再起動後の自動復帰

1. **pm2 save** で現在のプロセス一覧を保存する。
2. **pm2-windows-startup** で `pm2-startup install` を実行し、Windows 起動時に PM2 が立ち上がるようにする。
3. 再起動後は、PM2 が保存した一覧を復元し、cron ジョブは次回スケジュールで、常駐アプリは即起動する。

---

## 4. その他の方式（参照）

### 4.1 手動実行

開発・検証・初回構築時は [02-commands.md](02-commands.md) のコマンドを手動で実行する。

### 4.2 Windows タスクスケジューラ

PM2 を導入しない場合は、[06-devops.md](06-devops.md) の「スケジュール実行」の例のように、タスクスケジューラで毎日 1 回実行する。

---

## 5. 関連ドキュメント

- 運用シナリオ（初回構築・日次・障害時）: [03-scenarios.md](03-scenarios.md)
- コマンド一覧: [02-commands.md](02-commands.md)
- DevOps・監視・ログ: [06-devops.md](06-devops.md)
