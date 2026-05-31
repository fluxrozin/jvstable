# JVStable インストーラー

JVStable の自動化（Windows サービス + タスクスケジューラ）を管理するスクリプト一式である。登録スケジュールの正本は [docs/operations/automation.md §1.1](../docs/operations/automation.md#11-構成推奨運用スケジュール) と同一である。

## スクリプト一覧

| スクリプト      | 管理者権限 | 説明                                   |
| --------------- | ---------- | -------------------------------------- |
| `install.ps1`   | 必要       | サービス・タスクを一括セットアップ     |
| `uninstall.ps1` | 必要       | サービス・タスクを一括削除（元に戻す） |
| `status.ps1`    | 不要       | 現在の状態を一覧表示                   |

## 前提条件

- Windows 10/11
- PowerShell 5.1 以上
- [Scoop](https://scoop.sh/) がインストール済み（NSSM のインストールに使用）
- `uv sync --link-mode=copy` で `.venv` が作成済み
- `uv` がインストール済み（`%USERPROFILE%\.local\bin\uv.exe`）

## 使い方

### インストール

管理者権限の PowerShell で実行する。

```powershell
cd C:\Users\aoki\Projects\jvstable
.\installer\install.ps1
```

以下が自動的にセットアップされる:

1. **NSSM** のインストール（未インストールの場合）
2. **admin-ui** の Windows サービス登録（OS 起動時に自動開始）
3. **JVStable-RealtimeOncePrevDay**（毎日 1:00、前日 `--target-date`）
4. **JVStable-RealtimeOnce**（毎日 3:00 / 19:30、当日）
5. **JVStable-Morning**（毎日 7:00）
6. **JVStable-Realtime**（毎日 8:00、`--poll-end-time 16:45`）
7. **JVStable-RealtimeOnceNextDay**（毎日 17:00 / 20:00 / 23:20、翌日 `--target-date`）
8. **JVStable-Night**（毎日 20:30）
9. **JVStable-Audit**（毎日 21:30）

すべてウィンドウ非表示（`powershell.exe -WindowStyle Hidden`）で実行する。ログは実行月ごとに `logs/*-month{MM}.log` へ出力する。

既に登録済みの項目がある場合は、再登録するかどうかを対話的に確認する。上書きインストールが可能であり、設定変更後に再実行すれば反映できる（事前のアンインストールは不要）。変更不要な項目は `N` でスキップできる。

**NAS**（scrape / extract-comments / analyze-comments / embed-comments）は本インストーラーの対象外である。[docs/scraping/operations.md](../docs/scraping/operations.md) の DSM 手順で 21:50〜23:00 を設定すること。

### 状態確認

管理者権限は不要。

```powershell
.\installer\status.ps1
```

以下を一覧表示する:

- サービスの稼働状態
- タスクのスケジュール（複数トリガーは時刻昇順）・前回/次回実行
- 当月のログファイルのサイズ・最終更新
- 前提条件（.venv / uv / nssm）の確認

### アンインストール

管理者権限の PowerShell で実行する。

```powershell
.\installer\uninstall.ps1
```

以下がすべて削除される:

- Windows サービス（jvstable-admin-ui）
- タスクスケジューラ登録（JVStable-Realtime / JVStable-Morning / JVStable-RealtimeOncePrevDay / JVStable-RealtimeOnceNextDay / JVStable-RealtimeOnce / JVStable-Night / JVStable-Audit）
- NSSM 自体（オプション、確認あり）

以下は **削除されない**（手動で削除する）:

- ログファイル（`logs/` 配下）
- アプリケーション本体（`src/`、`.venv/`）
- データベース（PostgreSQL）
- 設定ファイル（`.env` 等）

## セットアップ後の運用

インストール完了後は手動操作は不要である。以下が自動で行われる（時刻昇順）:

| タイミング                 | タスク / 動作       | 内容                                                                           |
| -------------------------- | ------------------- | ------------------------------------------------------------------------------ |
| PC 起動時                  | admin-ui            | 管理 UI が自動開始                                                             |
| 毎日 1:00                  | RealtimeOncePrevDay | 前日 `race_date` で `realtime --once`（ポーリング打ち切り後の補完）            |
| 毎日 3:00 / 19:30          | RealtimeOnce        | 当日 `realtime --once`（早朝・夕方の取得漏れ補完）                             |
| 毎日 7:00                  | Morning             | 蓄積系データ（DM/TM・調教等）を取得                                            |
| 毎日 8:00                  | Realtime            | 速報ポーリング（**16:45 JST** で終了）。異常終了時は 5 分間隔で最大 3 回再試行 |
| 毎日 17:00 / 20:00 / 23:20 | RealtimeOnceNextDay | 翌日 `race_date` で `realtime --once`                                          |
| 毎日 20:30                 | Night               | 確定データを取得                                                               |
| 毎日 21:30                 | Audit               | 整合性チェックと残留ゴースト検知                                               |
| 毎日 21:50〜23:00（NAS）   | scrape 等           | 本インストーラー外。DSM で設定                                                 |
| admin-ui クラッシュ時      | NSSM                | 自動再起動                                                                     |

## 関連ドキュメント

- [起動方式と自動化](../docs/operations/automation.md)
- [リアルタイム速報コマンド設計](../docs/operations/realtime.md)
- [運用シナリオ](../docs/operations/scenarios.md)
