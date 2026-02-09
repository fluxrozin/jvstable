# データ辞書（用語集）

## 概要

本ドキュメントは、JVStable データベース設計で使用するドメイン固有の用語・略語を一元的に定義する。各用語の詳細は参照先ドキュメントを確認すること。

---

## 設計用語

| 用語 | 定義 | 参照 |
|------|------|------|
| **出馬表中心設計** | `race_entries` テーブルを中心として、前走データ・血統データを効率的に取得できる設計方針 | [01-design-principles.md](01-design-principles.md) §5 |
| **事前情報** | レース前の情報（オッズ、馬体重、騎手変更等）。プレフィックスなしで命名する | [02-naming-conventions.md](02-naming-conventions.md) §1 |
| **事後情報** | レース後の確定情報（着順、タイム、賞金等）。`post_` プレフィックスを必ず付与する | [02-naming-conventions.md](02-naming-conventions.md) §1 |
| **前走** | 対象レースより前の出走レース。前走データ取得は出馬表中心設計の最重要クエリである | [32-query-patterns.md](32-query-patterns.md) §2 |
| **冗長カラム（非正規化）** | 頻繁な JOIN を回避するため `race_entries` に `races` テーブルから複製されたフィールド（`race_date`, `course_cd`, `track_cd`, `distance`, `track_condition_cd` 等） | [01-design-principles.md](01-design-principles.md) §6 |
| **ゴーストレコード（スタブ）** | FK 制約を維持しつつ ETL のロード順序依存を解消するため、マスタデータが未到着の場合に `is_stub = TRUE` で自動作成される暫定レコード。後続のマスタロードで正規データに上書きされる | [20-relationships.md](20-relationships.md) §3 |
| **Fail-Soft 設計** | 未知コードやデータ欠損時もロードを継続し、エラーログに記録するが、システム全体は停止しない設計方針 | [01-design-principles.md](01-design-principles.md) §12 |
| **Current Master Policy** | 名称変更履歴テーブルを持たず、常に最新の名称のみを正とする方針。過去のレース結果も現在の名称で表示する | [01-design-principles.md](01-design-principles.md) §4 |
| **ナチュラルキー** | JV-Data で定義された一意識別子をそのまま主キーとして使用する方式。マスタテーブルで採用 | [01-design-principles.md](01-design-principles.md) §3 |
| **サロゲートキー** | SERIAL/BIGSERIAL を主キーとし、複合ユニーク制約で一意性を保証する方式。トランザクションデータで採用 | [01-design-principles.md](01-design-principles.md) §3 |
| **パーティション** | データ量が大きいテーブルを年単位でレンジパーティショニングし、`pg_partman` で自動管理する仕組み。全7テーブルが対象 | [14-partitions.md](14-partitions.md) |
| **マテリアライズドビュー（MV）** | 統計データを事前計算して保持するビュー。`REFRESH MATERIALIZED VIEW CONCURRENTLY` で更新する。`mv_` プレフィックスで命名する | [50-ml-features.md](50-ml-features.md) §4 |

---

## 競馬ドメイン用語

| 用語 | 定義 | 参照 |
|------|------|------|
| **異常区分（exception_cd）** | 出走取消（1）・発走除外（2）・競走除外（3）・競走中止（4）・失格（5）・落馬再騎乗（6）・降着（7）を区分するコード。`0` は正常 | [30-views-analysis.md](30-views-analysis.md) §2 |
| **BMS（Broodmare Sire）** | 母父（母馬の父）のこと。血統分析で重要な指標であり、`mv_broodmare_sire_statistics` で統計を提供する | [10-tables-master.md](10-tables-master.md) §3 |
| **斤量（impost_weight）** | レースでの負担重量。JV-Data では10倍の値で格納されるため ETL で ÷10 して DECIMAL(4,1) に変換する | [02-naming-conventions.md](02-naming-conventions.md) §ETL時の値変換 |
| **コース適性** | 馬が特定のコース（競馬場）・トラック（芝/ダート）・距離で好成績を収める傾向。`mv_horse_course_statistics` で定量化する | [50-ml-features.md](50-ml-features.md) |
| **脚質（running_style_type）** | 逃げ（1）・先行（2）・差し（3）・追込（4）のレース中の走法分類 | [11-tables-races.md](11-tables-races.md) §2 |

---

## 略語

| 略語 | 正式名称 | 説明 | 参照 |
|------|---------|------|------|
| **DM** | Data Mining | JV-Data のタイム型データマイニング予想。走破タイム・順位を予測する | [02-naming-conventions.md](02-naming-conventions.md) §略語 |
| **TM** | Target Mining | JV-Data の対戦型データマイニング予想。スコアで予測する | [02-naming-conventions.md](02-naming-conventions.md) §略語 |
| **ETL** | Extract, Transform, Load | JV-Data を正本とし、外部データで補完するデータ取り込みプロセス | [40-etl-overview.md](40-etl-overview.md) |
| **FK** | Foreign Key | 外部キー制約 | [20-relationships.md](20-relationships.md) |
| **GIN** | Generalized Inverted Index | JSONB フィールドの高速検索用インデックス | [21-indexes.md](21-indexes.md) §10 |
| **MV** | Materialized View | マテリアライズドビュー | [50-ml-features.md](50-ml-features.md) |
| **RLS** | Row Level Security | 行レベルセキュリティ。本システムは個人利用のため不要 | [60-capacity-operations.md](60-capacity-operations.md) §5 |

---

## JV-Data 関連用語

| 用語 | 定義 | 参照 |
|------|------|------|
| **JV-Data** | JRA-VAN Data Lab. SDK が提供する競馬データ。本システムの正本（Primary Source）である | [40-etl-overview.md](40-etl-overview.md) |
| **セットアップデータ** | JV-Data の初回全量データ。1986年以降の全データをロードする運用（`fromtime = "19860101000000"`） | [14-partitions.md](14-partitions.md) |
| **速報** | レース当日に配信される変更情報（WH: 馬体重、WE: 天候馬場、AV: 出走取消、JC: 騎手変更、TC: 変更情報、CC: コース変更）。確定値を上書きしないルールがある | [40-etl-overview.md](40-etl-overview.md) §3 |
| **レコード種別** | JV-Data のデータ分類（RA: レース、SE: 出走馬、O1-O6: オッズ、HR: 払戻金、UM: 馬等）。ETL のルーティングに使用する | [41-etl-records.md](41-etl-records.md) |
| **JV-Link** | 32bit 専用 COM インターフェース。Python から `win32com.client` 経由で呼び出す | [../app/spec/02-architecture.md](../app/spec/02-architecture.md) |
| **discourse_evaluation（談話評価）** | 関係者談話（厩舎関係者・記者等）に基づく出走馬の評価。スクレイピングで取得し `race_entries_extra` に格納する | [02-naming-conventions.md](02-naming-conventions.md) §略語 |

---

## 関連ドキュメント

- [01-design-principles.md](01-design-principles.md): 設計原則
- [02-naming-conventions.md](02-naming-conventions.md): 命名規則・略語定義
- [90-code-reference.md](90-code-reference.md): コード値リファレンス
