# 検討事項・オープン論点

競馬データ取得〜PostgreSQL保存アプリケーションに関する、未決定の論点・トレードオフ・決定待ち事項を一覧化する。各文書から参照され、合意・決定後に本ドキュメントを更新する。**実装済みの決定事項**は、本ドキュメント末尾の「実装・プロジェクトとの対応」でファイル・モジュールを参照する。

**01-product-requirements §7 との同期**: [01-product-requirements.md](01-product-requirements.md) の検討事項テーブル（パフォーマンス・セキュリティ・テストデータ・その他）と整合を保つ。本ドキュメントで論点を詳細化し、決定時に両方を更新する。

---

## 1. プロダクト・スコープ（PM）

| ID | 検討事項 | 選択肢・メモ | 状態 |
|----|----------|--------------|------|
| C01 | 初回フルロードの期間上限 | **決定**: 初回フルロードは 5 年ずつとする。それ以上は分割実行を推奨する。 | 決定 |
| C02 | リリース判定基準 | **決定**: 01-product-requirements の受け入れ条件をチェックリスト化し、全項目合格をリリース条件とする。 | 決定 |
| C03 | ドキュメント提供範囲 | **決定**: README + TROUBLESHOOTING で十分。CLI ヘルプ・セットアップ・実行例を README に記載。運用手順は operations-guide に記載。 | 決定 |
| C04 | Phase 2 の優先順位 | **決定**: 利用目的で決める。コース条件が重要なら CS を先に、次にオッズ・払戻、調教は Phase 2 後半。 | 決定 |
| C04a | 初回フルロードの所要日数・インデックスタイミング | **決定**: 所要日数は 5 年分の実測または見積もりを README / TROUBLESHOOTING に記載。長期は 5 年×N 回の分割実行で案内。**インデックスタイミング**: 大量ロード時はテーブルのみ作成（`init-db`）→ データ投入（`load-data`）→ ロード完了後に `schemas/indexes.sql` を実行して CREATE INDEX を行う。 | 決定 |

---

## 2. アーキテクチャ・技術（テックリーダー）

| ID | 検討事項 | 選択肢・メモ | 状態 |
|----|----------|--------------|------|
| C05 | スキーマ DDL の管理方法 | **決定**: 単一 SQL ファイルでリポジトリ管理し、init-db で読み込んで実行する。Alembic はスキーマ変更が頻繁になってから検討。Phase 2 あたりに migration の仕組みを置く方針（01-product-requirements）。 | 決定 |
| C06 | パーサの拡張方針 | **決定**: 同一 jv_data_parser 内で parse_race_record / parse_se / parse_um のように関数で分ける。種別が 10 以上になったらサブモジュール化を検討。 | 決定 |
| C07 | 並列取得の要否 | **決定**: COM（JV-Link）が並列取得に対応していないため、並列取得は不可。単一スレッドを前提として設計する。 | 決定 |
| C08 | 現行スキーマからの移行 | **決定**: 新規作成のみ。設計書スキーマで init-db を実装し直し、データ移行は行わず初回フルロード（5 年ずつ）で取り直す。 | 決定 |
| C09 | マッピングのコード化 vs 設定駆動 | **決定**: まずは Python でマッピング。jv_data_mapping.csv は参照・突合用。設定駆動は種別が増えてから検討。 | 決定 |
| C10 | 増分・再実行オプション | **決定**: 初版は「期間指定でフル取得・UPSERT」のまま。増分は Phase 3（M3-2）で運用必要性が明らかになってから検討する。**M3-2 設計決定**: 水準は DB の `etl_watermarks` に保持。RACE 系は `races.date` MAX で共通。空 DB で --incremental 時はエラー。--incremental 時は --end-date 必須。fromtime は MAX の日を含めて再取得（詳細は [06-roadmap.md](06-roadmap.md) §7.2.2）。 | 決定 |

---

## 3. 品質・テスト（QA）

| ID | 検討事項 | 選択肢・メモ | 状態 |
|----|----------|--------------|------|
| C11 | JV-Link モックの粒度 | **決定**: JRAVanAPI のメソッドだけをモックし、fixture のバイト列を返す。COM はモックしない。 | 決定 |
| C12 | テスト用 DB のリセット | **決定**: 結合テストでは毎回 init-db（または DROP/CREATE）でクリーンな状態から実行する。ロールバックは採用しない。 | 決定 |
| C13 | パフォーマンステスト | **決定**: 初版では CI にパフォーマンス閾値は設けない。必要なら 1 年分 load-data の所要時間・メモリを手動計測し README や [60-capacity-operations.md](../database/60-capacity-operations.md) に目安として記載。 | 決定 |
| C14 | E2E の自動化 | **決定**: 初版では E2E を CI で自動化しない。リリース前に手動で実機テストを実施する。 | 決定 |
| C23 | ミニマムデータセット（開発・CI用） | **決定**: 開発・CI 用に「特定 1 日分のミニマムデータセット」を定義する。RA/SE 等の最小限 fixture をテスト内で _build_ra_fixture /_build_se_fixture 等で用意し、結合テストとローカル確認で再利用。 | 決定 |

---

## 4. DevOps・運用

| ID | 検討事項 | 選択肢・メモ | 状態 |
|----|----------|--------------|------|
| C15 | CI での Windows エージェント | **決定**: 初版では Windows ランナーを導入しない。単体・結合はモックで CI を通し、実機 E2E は手動とする。 | 決定 |
| C16 | スケジュール実行の手段 | **決定**: Windows タスクスケジューラおよび Docker 内 cron を用いる。運用環境に応じていずれかまたは両方を使用する。 | 決定 |
| C17 | ログの集約 | **決定**: ファイル出力のみとする。`--log-file` で出力先を指定、未指定時は `logs/jvstable.log`。Docker や systemd への標準出力集約は行わない。 | 決定 |
| C18 | Secrets 管理 | **決定**: .env のままで管理する。DB 接続情報等は .env で保持し、ファイル権限で保護する。.gitignore に .env を記載済み。 | 決定 |

---

## 5. データ・ETL

| ID | 検討事項 | 選択肢・メモ | 状態 |
|----|----------|--------------|------|
| C19 | コース情報の取得 | **決定**: 初版は RA/SE と必要マスタに集中。courses（CS）は Phase 2 で取り込む。現状は data_loader 内の_upsert_course で CS を処理。 | 決定 |
| C20 | 外部サイトスクレイピング | **決定**: Phase 2 以降で検討。JV-Data のみでは不足が明確になってから。実装時は 40-etl-overview の Fail-Soft・副本扱いに従う。 | 決定 |
| C21 | リトライ戦略 | **決定**: JVOpen / JVGets の一時エラーに対し、最大 3 回・間隔 1s / 2s / 4s の指数バックオフでリトライする。 | 決定 |
| C22 | 残留ゴースト検知 | **決定**: load-data とは分離し、CLI サブコマンド（check-stubs）とする。タスクスケジューラや cron で定期実行。 | 決定 |

---

## 6. 推奨（採用済み→決定に反映）

以下は未決定項目に対する推奨であった。推奨事項を採用し、該当行を「決定」に更新した。

### プロダクト・スコープ（PM）

| ID | 推奨 |
|----|------|
| C02 | **受け入れ条件のチェックリスト化**: 01-product-requirements の受け入れ条件をチェックリスト化し、全項目合格をリリース条件とする。[acceptance-checklist.md](acceptance-checklist.md) に反映。 |
| C03 | **README + TROUBLESHOOTING で十分**: CLI ヘルプに加え、README にセットアップ・init-db / load-data の実行例を記載し、TROUBLESHOOTING でよくあるエラーを扱う。運用手順は [operations-guide.md](operations-guide.md) に記載。 |
| C04 | **利用目的で優先度を決める**: 分析・予測でコース条件が重要なら「コース情報（CS）」を先に。オッズ・払戻は予想用途なら次。調教は必要に応じて Phase 2 後半とする。 |

### アーキテクチャ・技術（テックリーダー）

| ID | 推奨 |
|----|------|
| C05 | **単一 SQL ファイル**: 設計書の DDL を 1 つの SQL ファイル（schemas/init.sql）でリポジトリ管理し、init-db で読み込んで実行する。Alembic はスキーマ変更が頻繁になってから検討する。 |
| C06 | **同一モジュール内で種別ごとに関数分離**: RA/SE/UM 等を同じ jv_data_parser 内で parse_race_record, parse_se, parse_um のように関数で分ける。レコード種別が 10 以上に増えたらサブモジュール化を検討する。 |
| C08 | **新規作成のみ**: 設計書スキーマで init-db を実装し直し、既存の簡易スキーマは使わず新 DB で運用開始する。データ移行は行わず、初回フルロード（5 年ずつ）で取り直す。 |
| C09 | **まずは Python でマッピング**: レコード種別ごとに Python でマッピングを書く。jv_data_mapping.csv は参照・突合用とし、設定駆動はレコード種別が増えてから検討する。 |

### 品質・テスト（QA）

| ID | 推奨 |
|----|------|
| C11 | **JRAVanAPI をモック**: COM はモックせず、JRAVanAPI のメソッド（JVGets 等）だけをモックし、fixture のバイト列を返す。 |
| C12 | **結合テストでは毎回 init-db**: 結合テスト開始時に init-db（または DROP/CREATE）でクリーンな状態から実行する。トランザクションロールバックはパーティション等で複雑になるため採用しない。 |
| C14 | **E2E は手動**: 初版では JV-Link 実機の E2E を CI で自動化しない。リリース前に手動で実機テストを実施する。Windows エージェントのコストを避ける。 |

### DevOps・運用

| ID | 推奨 |
|----|------|
| C15 | **Windows CI は見送り**: 初版では CI に Windows ランナーを導入しない。単体・結合はモックで CI を通し、実機 E2E は手動とする。必要になったら検討する。 |

### データ・ETL

| ID | 推奨 |
|----|------|
| C19 | **コース情報は Phase 2**: 初版は RA/SE と必要マスタ（UM, KS, CH, BN, BR）に集中する。courses は FK が必須でない限り Phase 2 で CS を取り込む。現状は RACE ストリーム内で _upsert_course により CS を随時 UPSERT。 |
| C21 | **リトライは 3 回・指数バックオフ**: JVOpen / JVGets の一時エラーに対し、最大 3 回、間隔 1s / 2s / 4s の指数バックオフでリトライする。 |
| C22 | **別スクリプトで定期実行**: 残留ゴースト検知は load-data とは分離し、CLI のサブコマンド `check-stubs` とする。タスクスケジューラや Docker 内 cron で定期実行する。 |

---

## 6.1 未決定項目への推奨（採用済み→決定に反映）

以下は未決定の検討事項（C04a, C10, C13, C23, C20）に対する推奨であった。**推奨をすべて採用し**、該当行の状態を「決定」に更新した。

| ID | 検討事項 | 推奨 |
|----|----------|------|
| **C04a** | 初回フルロードの所要日数・インデックスタイミング | 所要日数は 5 年分の実測または見積もりを README / TROUBLESHOOTING に記載。インデックスはロード前 DDL で定義・ロード後に schemas/indexes.sql で作成。 |
| **C10** | 増分・再実行オプション | 初版は「期間指定でフル取得・UPSERT」で十分。増分は Phase 3 で運用必要性が明らかになってから検討。 |
| **C13** | パフォーマンステスト | 初版では CI にパフォーマンス閾値は設けない。手動計測の目安を README 等に記載可。 |
| **C23** | ミニマムデータセット | 結合テスト内で _build_ra_fixture /_build_se_fixture 等の fixture を用意し、RA/SE の最小限バイト列で検証。 |
| **C20** | 外部サイトスクレイピング | Phase 2 以降で検討。JV-Data 不足が明確になってから。40-etl-overview に従う。 |

---

## 7. 更新履歴（検討事項の決定時）

| 日付 | ID | 決定内容 |
|------|-----|----------|
| - | C01 | 初回フルロードは 5 年ずつとする。それ以上は分割実行を推奨する。 |
| - | C02 | 受け入れ条件をチェックリスト化し、全項目合格をリリース条件とする。 |
| - | C03 | README + TROUBLESHOOTING で十分。運用手順は operations-guide に記載。 |
| - | C04 | Phase 2 優先度は利用目的で決める。コース→オッズ・払戻→調教の順を推奨。 |
| - | C05 | スキーマ DDL は単一 SQL ファイル（schemas/init.sql）で管理し、init-db で実行する。 |
| - | C06 | パーサは同一モジュール内で種別ごとに関数分離。種別 10 以上でサブモジュール化を検討。 |
| - | C07 | 並列取得は不可。単一スレッドを前提とする。 |
| - | C08 | スキーマは新規作成のみ。データ移行は行わず、初回フルロードで取り直す。 |
| - | C09 | マッピングはまず Python で実装。jv_data_mapping.csv は参照・突合用。 |
| - | C10 | 増分は Phase 3 で運用必要性が明らかになってから検討。初版は期間指定フル取得・UPSERT のまま。 |
| - | C11 | JV-Link モックは JRAVanAPI のメソッドのみ。fixture バイト列を返す。 |
| - | C12 | 結合テストでは毎回 init-db（または create_test_database）でクリーンな状態から実行する。 |
| - | C13 | 初版では CI にパフォーマンス閾値は設けない。手動計測の目安を README 等に記載可。 |
| - | C14 | E2E は初版では手動。CI での自動化は行わない。 |
| - | C15 | CI に Windows エージェントは導入しない。実機 E2E は手動。 |
| - | C16 | スケジュール実行は Windows タスクスケジューラおよび Docker 内 cron とする。 |
| - | C17 | ログはファイル出力（--log-file、既定 logs/jvstable.log）のみとする。標準出力の外部集約は行わない。 |
| - | C18 | Secrets 管理は .env のままで行う。.gitignore に .env を記載済み。 |
| - | C19 | コース情報（CS）は Phase 2。初版は RA/SE と必要マスタに集中。CS は data_loader._upsert_course で随時処理。 |
| - | C20 | 外部サイトスクレイピングは Phase 2 以降で検討。40-etl-overview に従う。 |
| - | C21 | リトライは最大 3 回・指数バックオフ（1s / 2s / 4s）。 |
| - | C22 | 残留ゴースト検知は CLI サブコマンド check-stubs で定期実行。 |
| - | C23 | 開発・CI 用に RA/SE 等の fixture を結合テスト内で定義。_build_ra_fixture /_build_se_fixture 等で再利用。 |
| - | C04a | 所要日数は 5 年分の実測または見積もりを README / TROUBLESHOOTING に記載。インデックスはロード後に schemas/indexes.sql で作成。 |

---

## 8. 実装・プロジェクトとの対応

決定済みの検討事項が、現在の実装およびプロジェクト内ファイルにどう対応しているかを示す。

| ID | 実装・参照 |
|----|------------|
| **C02** | [acceptance-checklist.md](acceptance-checklist.md) — 受け入れ条件のチェックリスト。リリース判定に利用。 |
| **C03** | [README.md](../../README.md) — クイックスタート・主なコマンド。[TROUBLESHOOTING.md](../../TROUBLESHOOTING.md) — ポート重複・NOT NULL・chk_distance 等。[operations-guide.md](operations-guide.md) — セットアップ・コマンド一覧・定期実行例。 |
| **C05** | **schemas/init.sql** — スキーマ DDL。**database.init_database_schema** — init-db で読み込んで実行。**schemas/seeds/code_masters.sql** — code_masters シード。 |
| **C06** | **jv_data_parser** — parse_race_record, parse_se, parse_um, parse_ks, parse_ch, parse_bn, parse_br, parse_cs, parse_hc, parse_wc, parse_o1〜O4, parse_hr, parse_h1, parse_h6, parse_record。 |
| **C11** | **tests/integration/test_data_loader_integration.py** — JRAVanAPI をモックし、_build_ra_fixture /_build_se_fixture のバイト列を JVGets で返す。 |
| **C12** | **tests/conftest.py** — db_engine で create_test_database / drop_test_database。**test_data_loader_integration** — init_database_schema 後に TRUNCATE でクリーン状態から実行。 |
| **C21** | **retry.with_retry** — delays=(1.0, 2.0, 4.0)、最大 3 回。**data_loader** — JVOpen で with_retry を使用。 |
| **C22** | **cli** — サブコマンド `check-stubs`。**check_stubs.run_check_stubs** / **format_check_stubs_output** — 残留ゴースト（7 日以上 is_stub=TRUE）の検知・出力。 |
| **C23** | **tests/integration/test_data_loader_integration.py** — _build_ra_fixture(),_build_se_fixture(horse_number, horse_cd)。RA 1 件 + SE 2 件の最小バイト列で結合テスト。 |
| **Loaders 分割** | **loaders._common** / **loaders.masters** / **loaders.races** / **loaders.odds** に分割済み。CS/HC/WC は data_loader 内の_upsert_course /_upsert_training_record で処理。loaders.courses / loaders.training への移行は将来検討。02-architecture §2.1 を参照。 |

上記の検討事項は、プロダクトマネージャー・テックリーダー・QA・DevOps の合意に基づき、随時「決定」に更新し、必要に応じて各設計書（01〜04）および実装に反映することとする。推奨（セクション 6）を採用する場合は、該当行の状態を「決定」に変更し、更新履歴（セクション 7）と実装・プロジェクトとの対応（セクション 8）に記録する。
