# Phase 2 実装計画

Phase 2（拡張）の実装を、依存関係に基づく実行順序とステップごとの成果物・検証方法で整理した実装計画である。タスク ID と工数は [06-roadmap.md](06-roadmap.md) に準拠する。

---

## 1. 目的とスコープ

| 項目 | 内容 |
|------|------|
| **目的** | コース情報（CS）、オッズ・払戻・票数（O1〜O4, HR, H1/H6。O5/O6 は投入しない）、調教記録（HC, WC）を JV-Link から取得し、PostgreSQL に保存する。あわせて check-stubs（残留ゴースト検知）の実装とログファイル出力の標準化を行う。 |
| **スコープ** | パーサ（CS, O1〜O6, HR, H1/H6, HC, WC）、courses / odds（O1〜O4 のみ投入）/ odds_tansyo_series / payouts / ticket_counts / training_records への UPSERT、DataLoader への取得・保存フロー追加、check-stubs CLI、ログ標準化、受け入れチェックリスト・README 更新。 |
| **工数** | 約 18 人日。 |
| **前提** | Phase 1 が完了していること（init-db, load-data で RA/SE/マスタが保存可能）。 |
| **完了条件** | [06-roadmap.md 5.6 Phase 2 完了条件](06-roadmap.md#56-phase-2-完了条件) を満たすこと。 |

---

## 2. 実装順序（依存関係）

```
Step 1 コース情報 (T2-1 → T2-2)  ※Phase 1 完了が前提
    ↓
Step 2 オッズ・払戻・票数 (T2-3 → T2-4, T2-5, T2-6 は T2-3 後に並行または順次)
    ↓
Step 3 調教記録 (T2-7 → T2-8)
    ↓
Step 4 データ品質・ログ (T2-9, T2-10)  ※T2-9 は Phase 1 完了が前提、T2-10 は T1-14 が前提
    ↓
Step 5 受け入れ・ドキュメント (T2-11)
```

※ コース（Step 1）とオッズパーサ（T2-3）は依存がないため、並行着手可能。調教（Step 3）はオッズ完了を待たず着手可能。

---

## 3. ステップ別実施計画

### Step 1: コース情報（2 人日）

**目標**: JV_CS_COURSE（CS）をパースし、courses テーブルに UPSERT する。DataLoader に CS 取得・保存フローを追加する。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T2-1 | JVData_Specifications_format.csv および JVData_Struct.cs で JV_CS_COURSE のバイトレイアウトを確認する。parse_cs を実装し、course_cd, track_cd, distance, modification_date, course_description 等を辞書で返す。Shift-JIS デコード・トリムを適用。単体テスト（fixture バイト列で期待辞書と一致）を追加する。 | `jv_data_parser.py` の parse_cs、CS 用単体テスト | 固定バイト列 fixture で parse_cs を呼び、期待辞書と一致すること。 | 1 |
| 2 | T2-2 | courses テーブル用 INSERT ... ON CONFLICT を実装する（キー: course_cd, track_cd, distance）。設計書は tables-master.md の courses 定義に準拠。DataLoader の JVGets ループに CS の判別と保存フローを追加し、レコード種別ディスパッチに CS を登録する。 | courses 用 UPSERT 関数、DataLoader 内の CS 取得・保存フロー | load-data で CS を含むデータを流したとき、courses に期待どおり 1 行以上挿入されること。init-db に courses の DDL が含まれていること（Phase 1 で未作成の場合は schemas/init.sql に追加）。 | 1 |

**Step 1 完了条件**: parse_cs が仕様どおりに動作し、courses に UPSERT されること。DataLoader で CS が取得・保存の対象になっていること。

---

### Step 2: オッズ・払戻・票数（6 人日）

**目標**: O1〜O6 のパースを実装し、odds には O1〜O4 のみ保存（O5/O6 は投入しない）。HR, H1/H6 を payouts / ticket_counts に保存する。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T2-3 | JVData 仕様で O1（単複）〜O6（3連単）の構造を確認する。parse_o1 〜 parse_o6 を実装し、race_id, odds_type, horse_numbers, odds_value（JV-Data は 10 倍値のため ÷10 して格納）, odds_low/odds_high（複勝・ワイド用）, popularity 等を辞書で返す。単体テスト（各オッズ種別の fixture）を追加する。 | parse_o1 〜 parse_o6、オッズ用単体テスト | 各オッズ種別の fixture で期待辞書と一致すること。 | 2 |
| 2 | T2-4 | odds テーブル用 UPSERT（キー: race_id, odds_type, horse_numbers）を実装する。設計書は tables-odds.md に準拠。単勝・複勝・枠連・馬連・ワイド・馬単の確定値（事後情報）を格納。O1〜O4 のみ投入（O5/O6 は投入しない）。O1 の単複枠確定値は odds に、単勝の時系列は odds_tansyo_series に INSERT する（race_date は race_id または races から取得）。パーティション・UNIQUE 制約を設計書どおりに扱う。DataLoader に O1〜O4 の判別と保存フローを追加する。 | odds / odds_tansyo_series 用 UPSERT、DataLoader のオッズ保存フロー | O1 の fixture を流したとき単複枠の確定値が odds に、単勝時系列が odds_tansyo_series に期待どおり保存されること。O2〜O4 は odds のみに馬連・ワイド・馬単の確定値が保存されること。O5/O6 は保存されないこと。 | 1.5 |
| 3 | T2-5 | JV_HR_PAY（HR）の構造を確認し、parse_hr を実装する。payout_type, horse_numbers, payout_amount, popularity 等を辞書で返す。payouts テーブル用 UPSERT（キー: race_id, payout_type, horse_numbers）を実装し、DataLoader に HR の保存フローを追加する。 | parse_hr、payouts 用 UPSERT、DataLoader の払戻保存フロー | HR の fixture を流したとき payouts に期待どおり保存されること。 | 1.25 |
| 4 | T2-6 | JV_H1_HYOSU_ZENKAKE（H1）および H6 等の票数構造を確認し、parse_h1, parse_h6 を実装する。ticket_type, horse_numbers, ticket_count 等を辞書で返す。ticket_counts テーブル用 UPSERT（キー: race_id, ticket_type, horse_numbers）を実装し、DataLoader に票数種別の保存フローを追加する。 | parse_h1, parse_h6、ticket_counts 用 UPSERT、DataLoader の票数保存フロー | H1/H6 の fixture を流したとき ticket_counts に期待どおり保存されること。 | 1.25 |

**Step 2 完了条件**: O1〜O4 が odds（および O1 は odds_tansyo_series）に、HR が payouts に、H1/H6 が ticket_counts に保存されること。O5/O6 は投入しない。設計書のキー・型・オッズ 10 倍→倍率変換が守られていること。

---

### Step 3: 調教記録（3 人日）

**目標**: JV_HC_HANRO（坂路）・JV_WC_WOOD（ウッド）をパースし、training_records に UPSERT する。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T2-7 | JVData 仕様で JV_HC_HANRO と JV_WC_WOOD のバイトレイアウトを確認する。parse_hc, parse_wc を実装し、horse_cd, training_date, training_time, training_center_type, course_type, track_direction, lap_times（JSONB）等を辞書で返す。course_type は HC の場合は 'HANRO'（または設計書の値）、WC は A/B/C/D/E 等。単体テストを追加する。 | parse_hc, parse_wc、調教用単体テスト | 各構造体の fixture で期待辞書と一致すること。 | 1.5 |
| 2 | T2-8 | training_records テーブル用 UPSERT を実装する。キーは設計書（tables-auxiliary.md）どおり horse_cd, training_date, training_time, course_type の複合。training_timestamp は training_date + training_time から生成。DataLoader に HC/WC の判別と保存フローを追加する（調教データは RACE とは別のデータ種別で取得する想定で、取得オプション・ループを整理する）。 | training_records 用 UPSERT、DataLoader の調教取得・保存フロー | HC/WC の fixture を流したとき training_records に期待どおり保存されること。init-db に training_records の DDL が含まれること（未作成なら schemas/init.sql に追加）。 | 1.5 |

**Step 3 完了条件**: HC/WC がパースされ、training_records に UPSERT されること。DataLoader で調教データ種別が取得・保存の対象になっていること。

---

### Step 4: データ品質・ログ（7 人日）

**目標**: 残留ゴースト（3 日以上 is_stub=TRUE）を検知する check-stubs を実装し、ログファイル出力の既定値・ローテーション・ログレベルを標準化する。

| 順 | タスク | 実施内容 | 成果物 | 検証方法 | 工数 |
|----|--------|----------|--------|----------|------|
| 1 | T2-9 | 「3 日以上経過しても is_stub=TRUE のレコード」を検知する SQL を実装する（対象: horses, jockeys, trainers, owners, breeders。created_at または updated_at と現在日時の差で判定）。CLI に check-stubs サブコマンドを追加する（または専用スクリプト）。出力形式（一覧・件数・テーブル別）を決め、README に定期実行手順を記載する。単体テスト（スタブ検知ロジック）と結合テスト（DB にスタブを挿入して検知されること）を追加する。 | check-stubs 用クエリ・CLI サブコマンド、README の定期実行手順、単体・結合テスト | `uv run python -m jvstable.cli check-stubs` を実行し、条件を満たすスタブが検知され、出力形式が仕様どおりであること。 | 3 |
| 2 | T2-10 | ログファイル出力の既定値を決める（例: logs/jvstable.log）。指定がない場合のディレクトリ自動作成を実装する。ローテーション方針（日次・サイズ上限等）を決め、実装するか docs に記載する。環境変数 LOG_LEVEL でログレベルを切り替える処理を追加する。README にログの見方（出力先・ローテーション・LOG_LEVEL）を追記する。 | 既定のログパス・ディレクトリ自動作成、ローテーション方針（実装またはドキュメント）、LOG_LEVEL 対応、README 更新 | オプション未指定で load-data 実行時、logs/jvstable.log 等にログが出力されること。LOG_LEVEL=DEBUG で詳細が出ること。 | 2 |
| 3 | T2-11 | Phase 2 の受け入れ条件を acceptance-checklist.md（または 01-product-requirements）にチェックリスト形式で追加する。README にコース・オッズ・払戻・票数・調教の取得オプションと check-stubs の説明を追記する。結合テストを拡張し、オッズ・払戻・調教の fixture を追加して保存結果を検証する。 | 受け入れチェックリスト（Phase 2 項目）、README の Phase 2 機能説明、結合テストの拡張 | チェックリストの Phase 2 項目が実施可能であること。結合テストがオッズ・払戻・調教の fixture で通ること。 | 2 |

**Step 4 完了条件**: check-stubs が実行でき、残留ゴーストが検知できること。ログがファイルに出力され、出力先・ローテーション・LOG_LEVEL がドキュメント化されていること。Phase 2 の受け入れ項目がチェックリストに含まれ、結合テストが拡張されていること。

---

## 4. スキーマ・DDL の扱い

Phase 2 で新たに利用するテーブルは以下である。Phase 1 の init.sql に含まれていない場合は、Phase 2 の初期（Step 1 または Step 2 着手前）に DDL を追加する。

| テーブル | 定義元 | 追加タイミング |
|----------|--------|----------------|
| courses | tables-master.md | Step 1（T2-2）で courses 保存を実装する前 |
| odds, odds_tansyo_series | tables-odds.md | Step 2（T2-4）でオッズ保存を実装する前 |
| payouts, ticket_counts | tables-odds.md | Step 2（T2-5, T2-6）で保存を実装する前 |
| training_records | tables-auxiliary.md | Step 3（T2-8）で調教保存を実装する前 |

パーティション: odds_tansyo_series は race_date で年単位パーティション。設計書どおりにパーティション作成・デフォルトパーティションを init.sql に含める。

---

## 5. スケジュール例

1 人でフルタイムに近いペースで進める場合の目安（人日を営業日で割った目安）。

| 週 | ステップ | 内容 | 累計工数 |
|----|----------|------|----------|
| 1 週目 | Step 1, Step 2 前半 | コース情報（2 人日）、オッズパーサ O1〜O6（2 人日。投入は O1〜O4 のみ） | 4 人日 |
| 2 週目 | Step 2 後半 | オッズ・払戻・票数の保存（T2-4, T2-5, T2-6）（4 人日） | 8 人日 |
| 3 週目 | Step 3, Step 4 前半 | 調教記録（3 人日）、check-stubs（3 人日） | 14 人日 |
| 4 週目 | Step 4 後半 | ログ標準化（2 人日）、受け入れ・ドキュメント（2 人日）、バッファ | 18 人日 |

※ 並行作業やレビュー・環境準備の時間は含めていない。実態に応じて調整する。

---

## 6. 成果物一覧（Phase 2 完了時）

| 種別 | 成果物 |
|------|--------|
| コード | parse_cs / parse_o1〜o6 / parse_hr / parse_h1, parse_h6 / parse_hc, parse_wc。courses / odds / odds_tansyo_series / payouts / ticket_counts / training_records 用 UPSERT。DataLoader の CS・オッズ・払戻・票数・調教の取得・保存フロー。check-stubs サブコマンド・検知クエリ。ログの既定パス・ディレクトリ自動作成・LOG_LEVEL 対応。schemas/init.sql への Phase 2 テーブル DDL 追加（未作成時）。 |
| テスト | CS・オッズ・払戻・票数・調教のパーサ単体テスト。check-stubs の単体・結合テスト。オッズ・払戻・調教の結合テスト（fixture で保存検証）。 |
| ドキュメント | 受け入れチェックリストの Phase 2 項目。README のコース・オッズ・払戻・票数・調教の取得オプション、check-stubs の説明、ログの見方・ローテーション・LOG_LEVEL。 |

---

## 7. 関連ドキュメント

- ロードマップ（タスク・工数詳細）: [06-roadmap.md](06-roadmap.md)
- Phase 1 実装計画: [07-phase1-implementation-plan.md](07-phase1-implementation-plan.md)
- プロダクト要件・受け入れ条件: [01-product-requirements.md](01-product-requirements.md)
- アーキテクチャ・ETL 設計: [02-architecture.md](02-architecture.md)
- データベース設計: [../database/tables-master.md](../database/tables-master.md)（courses）, [../database/tables-odds.md](../database/tables-odds.md)（odds / payouts / ticket_counts）, [../database/tables-auxiliary.md](../database/tables-auxiliary.md)（training_records）
- ETL 戦略・マッピング: [../database/etl-strategy.md](../database/etl-strategy.md)
- API・JV-Data 仕様: [../database/materials](../database/materials)（JVData_Specifications_*.csv, JVData_Struct.cs）
