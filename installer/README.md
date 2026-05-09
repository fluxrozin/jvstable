# JVStable インストーラー

JVStable の自動化（Windows サービス + タスクスケジューラ）を管理するスクリプト一式である。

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
cd C:\Users\aoki\Dropbox\Projects\jvstable
.\installer\install.ps1
```

以下が自動的にセットアップされる:

1. **NSSM** のインストール（未インストールの場合）
2. **admin-ui** の Windows サービス登録（OS 起動時に自動開始）
3. **JVStable-Morning** タスク登録（毎日 7:00、ウィンドウ非表示）
4. **JVStable-Realtime** タスク登録（毎日 8:00、ウィンドウ非表示）
5. **JVStable-RealtimeOnceNextDay** タスク登録（毎日 18:00、翌日の `race_date` を対象、ウィンドウ非表示）
6. **JVStable-RealtimeOnce** タスク登録（毎日 20:00、当日、ウィンドウ非表示）
7. **JVStable-Night** タスク登録（毎日 20:30、ウィンドウ非表示）
8. **JVStable-Audit** タスク登録（毎日 21:30、ウィンドウ非表示）

既に登録済みの項目がある場合は、再登録するかどうかを対話的に確認する。上書きインストールが可能であり、設定変更後に再実行すれば反映できる（事前のアンインストールは不要）。変更不要な項目は `N` でスキップできる。

### 状態確認

管理者権限は不要。

```powershell
.\installer\status.ps1
```

以下を一覧表示する:

- サービスの稼働状態
- タスクのスケジュール・前回/次回実行
- ログファイルのサイズ・最終更新
- 前提条件（.venv / uv / nssm）の確認

### アンインストール

管理者権限の PowerShell で実行する。

```powershell
.\installer\uninstall.ps1
```

以下がすべて削除される:

- Windows サービス（jvstable-admin-ui）
- タスクスケジューラ登録（JVStable-Realtime / JVStable-Morning / JVStable-RealtimeOnceNextDay / JVStable-RealtimeOnce / JVStable-Night / JVStable-Audit）
- NSSM 自体（オプション、確認あり）

以下は **削除されない**（手動で削除する）:

- ログファイル（`logs/` 配下）
- アプリケーション本体（`src/`、`.venv/`）
- データベース（PostgreSQL）
- 設定ファイル（`.env` 等）

## セットアップ後の運用

インストール完了後は手動操作は不要である。以下が自動で行われる:

| タイミング            | 動作                                                                                                |
| --------------------- | --------------------------------------------------------------------------------------------------- |
| PC 起動時             | admin-ui が自動開始                                                                                 |
| 毎日 7:00             | morning が起動。蓄積系データ（DM/TM・調教等）を取得                                                 |
| 毎日 8:00             | realtime が起動。開催日なら速報取得、非開催日なら即終了。異常終了時は5分間隔で最大3回再試行         |
| 毎日 18:00            | realtime-once-next が起動。翌日の `race_date` に対し `realtime --once`（JV 側にデータがあれば反映） |
| 毎日 20:00            | realtime-once が起動。当日分の時系列オッズ・異常検知等の取得漏れを一括回収                          |
| 毎日 20:30            | night が起動。確定データを取得                                                                      |
| 毎日 21:30            | audit が起動。整合性チェックと残留ゴースト検知を実行                                                |
| admin-ui クラッシュ時 | NSSM が自動再起動                                                                                   |

## 関連ドキュメント

- [起動方式と自動化](../docs/operations/automation.md)
- [リアルタイム速報コマンド設計](../docs/operations/realtime.md)
- [運用シナリオ](../docs/operations/scenarios.md)
