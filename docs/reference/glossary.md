# データ辞書（用語集）

JVStable で使用するドメイン固有の用語・略語を一元的に定義する。各用語の詳細は参照先ドキュメントを確認すること。

---

## 設計用語

| 用語                             | 定義                                                                                                                               | 参照                                                     |
| -------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| **出馬表中心設計**               | `race_entries` テーブルを中心として、前走データ・血統データを効率的に取得できる設計方針                                            | [design-principles.md](../database/design-principles.md) |
| **事前情報**                     | レース前の情報（オッズ、馬体重、騎手変更等）。プレフィックスなしで命名する                                                         | [naming.md](../database/naming.md)                       |
| **事後情報**                     | レース後の確定情報（着順、タイム、賞金等）。`post_` プレフィックスを必ず付与する                                                   | [naming.md](../database/naming.md)                       |
| **前走**                         | 対象レースより前の出走レース。前走データ取得は出馬表中心設計の最重要クエリである                                                   | [query-patterns.md](../database/query-patterns.md)       |
| **冗長カラム（非正規化）**       | 頻繁な JOIN を回避するため `race_entries` に `races` テーブルから複製されたフィールド（`race_date`, `course_cd` 等）               | [design-principles.md](../database/design-principles.md) |
| **ゴーストレコード（スタブ）**   | FK 制約を維持しつつ ETL のロード順序依存を解消するため、マスタデータが未到着の場合に `is_stub = TRUE` で自動作成される暫定レコード | [relationships.md](../database/relationships.md)         |
| **Fail-Soft 設計**               | 未知コードやデータ欠損時もロードを継続し、エラーログに記録するが、システム全体は停止しない設計方針                                 | [design-principles.md](../database/design-principles.md) |
| **Current Master Policy**        | 名称変更履歴テーブルを持たず、常に最新の名称のみを正とする方針                                                                     | [design-principles.md](../database/design-principles.md) |
| **ナチュラルキー**               | JV-Data で定義された一意識別子をそのまま主キーとして使用する方式。マスタテーブルで採用                                             | [design-principles.md](../database/design-principles.md) |
| **サロゲートキー**               | SERIAL/BIGSERIAL を主キーとし、複合ユニーク制約で一意性を保証する方式。トランザクションデータで採用                                | [design-principles.md](../database/design-principles.md) |
| **パーティション**               | データ量が大きいテーブルを年単位でレンジパーティショニングし、`pg_partman` で自動管理する仕組み                                    | [partitions.md](../database/partitions.md)               |
| **マテリアライズドビュー（MV）** | 統計データを事前計算して保持するビュー。`mv_` プレフィックスで命名する                                                             | [views.md](../database/views.md)                         |

---

## 競馬ドメイン用語

| 用語                           | 定義                                                                                                                                                                                 | 参照                                                                                                  |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------- |
| **異常区分（exception_cd）**   | 出走取消（1）・発走除外（2）・競走除外（3）・競走中止（4）・失格（5）・落馬再騎乗（6）・降着（7）を区分するコード。`0` は正常。`1`〜`3` は ML 予測対象外・管理 UI 出馬表は既定非表示 | [codes.md](codes.md) / [views.md](../database/views.md) / [admin-ui/README.md](../admin-ui/README.md) |
| **BMS（Broodmare Sire）**      | 母父（母馬の父）のこと。血統分析で重要な指標                                                                                                                                         | [../database/tables-master.md](../database/tables-master.md)                                          |
| **斤量（impost_weight）**      | レースでの負担重量。JV-Data では 10 倍の値で格納されるため ETL で ÷10 して DECIMAL(4,1) に変換する                                                                                   | [../database/naming.md](../database/naming.md)                                                        |
| **コース適性**                 | 馬が特定のコース・トラック・距離で好成績を収める傾向                                                                                                                                 | [../development/ml-features.md](../development/ml-features.md)                                        |
| **脚質（running_style_type）** | 逃げ（1）・先行（2）・差し（3）・追込（4）のレース中の走法分類                                                                                                                       | [codes.md](codes.md)                                                                                  |

---

## 略語

| 略語    | 正式名称                   | 説明                                                 |
| ------- | -------------------------- | ---------------------------------------------------- |
| **DM**  | Data Mining                | JV-Data のタイム型データマイニング予想               |
| **TM**  | Target Mining              | JV-Data の対戦型データマイニング予想                 |
| **ETL** | Extract, Transform, Load   | データ取り込みプロセス                               |
| **FK**  | Foreign Key                | 外部キー制約                                         |
| **GIN** | Generalized Inverted Index | JSONB フィールドの高速検索用インデックス             |
| **MV**  | Materialized View          | マテリアライズドビュー                               |
| **RLS** | Row Level Security         | 行レベルセキュリティ。本システムは個人利用のため不要 |

---

## JV-Data 関連用語

| 用語                                    | 定義                                                                                                                 |
| --------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| **JV-Data**                             | JRA-VAN Data Lab. SDK が提供する競馬データ。本システムの正本（Primary Source）                                       |
| **セットアップデータ**                  | JV-Data の初回全量データ。1986 年以降の全データをロードする運用                                                      |
| **速報**                                | レース当日に配信される変更情報（WH: 馬体重、WE: 天候馬場、AV: 出走取消、JC: 騎手変更、TC: 変更情報、CC: コース変更） |
| **レコード種別**                        | JV-Data のデータ分類（RA: レース、SE: 出走馬、O1-O6: オッズ等）。ETL のルーティングに使用する                        |
| **JV-Link**                             | 32bit 専用 COM インターフェース。C# ブリッジ経由で呼び出す                                                           |
| **kb_discourse_evaluation（談話評価）** | 関係者談話に基づく出走馬の評価。競馬ブックからスクレイピングで取得し `race_entries_extra` に格納する                 |

---

## 関連ドキュメント

- 設計原則: [../database/design-principles.md](../database/design-principles.md)
- 命名規則: [../database/naming.md](../database/naming.md)
- コード値リファレンス: [codes.md](codes.md)
