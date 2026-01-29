# 品質・テスト戦略（QAエンジニア視点）

競馬データ取得〜PostgreSQL保存アプリケーションのテスト戦略、品質基準、検証項目、自動化方針を定義する。

---

## 1. 品質目標

| 観点 | 目標 |
|------|------|
| 正確性 | JV-Data のバイト仕様に基づき、パース結果が設計書のフィールドと一致すること。 |
| 一貫性 | 同一入力で再実行した場合、DB 状態が冪等であること（UPSERT）。 |
| 堅牢性 | 異常データ・欠損・未知コードがあっても、可能な範囲で処理を継続し、エラーが記録されること。 |
| 保守性 | 単体テスト・結合テストが CI で実行可能であり、リグレッションを検知できること。 |

---

## 2. テストピラミッド

### 2.1 単体テスト（Unit）

| 対象 | 内容 | 優先度 |
|------|------|--------|
| jv_data_parser | RECORD_ID, RACE_ID, RACE_INFO 等の from_bytes、parse_record_header, parse_race_record。固定バイト列を入力し、期待辞書と一致することを検証。 | 高 |
| マッピング・変換 | JV-Data 辞書から DB 行への変換ロジック。日付形式、race_id 生成、NULL 扱い。 | 高 |
| database | get_db_connection_string, create_engine_from_env（モックまたはテスト用 .env）。init_database_schema はテストDBに対して実行するか、DDL のみ検証。 | 中 |
| cli | 引数パース、日付バリデーション。main の振り分けはモックで検証。 | 中 |

### 2.2 結合テスト（Integration）

| 対象 | 内容 | 優先度 |
|------|------|--------|
| DataLoader + Parser + DB | テスト用 PostgreSQL に対して、固定バイト列またはモック JV-Link から「RA 1件 + SE 数件」を流し、races / race_entries に期待どおり保存されることを検証。 | 高 |
| ゴーストレコード | マスタに存在しない horse_cd / jockey_cd を参照する SE を投入し、is_stub のマスタが作成され、race_entries が保存されることを検証。 | 高 |
| 冗長フィールド | race_date, jockey_name, trainer_name が races / jockeys / trainers から正しく同期されていることを検証。 | 高 |

### 2.3 E2E・手動テスト

| 対象 | 内容 |
|------|------|
| JV-Link 実機 | Windows・32bit Python 環境で JVOpen 〜 JVGets 〜 JVClose を実行し、実際にデータが取得・保存されることを確認。 |
| 期間指定 | 過去の特定期間で load-data を実行し、件数・代表レースの内容を DB 上で確認。 |

---

## 3. 検証項目一覧

### 3.1 機能検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V01 | init-db 実行後、races, race_entries, horses, jockeys, trainers が存在する。 | 指定DBにテーブルが作成されている。 |
| V02 | load-data で RA のみ取得した場合、races にのみレコードが増える。 | race_entries は 0 件のまま。 |
| V03 | load-data で RA+SE を取得した場合、races と race_entries の race_id が一致し、race_entries.race_date が races.date と一致する。 | 冗長化が正しく同期されている。 |
| V04 | 同一期間で load-data を2回実行しても、レコード数が増えず、updated_at 等が更新される（UPSERT）。 | 冪等である。 |
| V05 | 存在しない jockey_cd を参照する SE を投入した場合、jockeys に is_stub=TRUE の行が作成され、FK エラーにならない。 | ゴーストレコードが作成される。 |

### 3.2 データ品質検証

| ID | 項目 | 期待結果 |
|----|------|----------|
| V06 | race_id の形式が YYYYKKJJRRNN である。 | 設計書の命名規則に従う。 |
| V07 | 事後情報フィールド（post_final_position, post_time 等）が、レース確定前は NULL または未設定である。 | 事前・事後が混在しない。 |
| V08 | 必須フィールド（race_id, horse_cd, horse_number 等）に NULL が入らない。 | NOT NULL 制約を満たす。 |

### 3.3 エラー・異常系

| ID | 項目 | 期待結果 |
|----|------|----------|
| V09 | 不正なバイト列をパーサに渡した場合、例外で落ちずにスキップまたはエラーログが出力される。 | Fail-Soft。 |
| V10 | DB 接続失敗時、明確なエラーメッセージが表示される。 | 運用者が原因を特定しやすい。 |
| V11 | 日付形式が不正（--start-date が YYYY-MM-DD でない）場合、CLI がエラーを返す。 | バリデーションが効いている。 |

---

## 4. 自動化方針

| 種別 | ツール | 実行タイミング |
|------|--------|----------------|
| 単体・結合 | pytest | コミット時・PR 時（CI）。 |
| カバレッジ | pytest-cov | CI で閾値（例: 80%）を設定し、低下を検知。 |
| Lint / フォーマット | ruff (check, format) | CI で必須通過。 |
| 型チェック | pyright / ty | CI で必須通過。 |
| E2E（JV-Link） | 手動または専用ジョブ | リリース前・定期。Windows エージェントが必要。 |

---

## 5. テストデータ・環境

| 項目 | 方針 |
|------|------|
| 単体テスト | バイト列・辞書はリポジトリ内の固定 fixture（JSON/バイナリ）を使用する。 |
| 結合テスト | 本番・開発用 DB 名（`DB_NAME`）に `_test` を付けた **別 DB** に接続する。テスト開始前にその DB を自動作成、終了後に自動削除する。環境変数の追加は不要。postgres への接続ができれば手動で DB を作成する必要はない。 |
| JV-Link | 実機は開発環境のみ。CI では JRAVanAPI をモックし、返すバイト列を fixture で用意する。 |

---

## 6. リグレッション防止

- パーサの変更時は、既存のバイト列 fixture に対する期待値テストを必ず通す。
- スキーマ変更時は、既存の ETL テスト（races / race_entries の INSERT 想定）を更新し、リグレッションを検知する。
- 新規レコード種別追加時は、その種別用の単体テストと結合テストを追加する。

---

## 7. 検討事項（QA関連）

- JV-Link モックの粒度: COM を完全にモックするか、JVGets の戻り値だけを差し替えるか。
- テスト用 DB のリセット方法: 毎回 init-db するか、トランザクションロールバックでクリーンにするか。
- パフォーマンステスト: 大量期間の load-data の所要時間・メモリ使用量を計測するか。

詳細は [05-considerations.md](05-considerations.md) に記載する。
