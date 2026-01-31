# コードリファレンス（一元参照）

データベースで使用する各種コード値の**意味・使用箇所・値の一覧**を一元的に定義するドキュメントである。  
`code_masters` テーブルの説明および各テーブルにおけるコード列の一元参照先として用いる。コードの意味・使用箇所・値の一覧はすべて本ドキュメントで完結する。

---

## 目次

1. [目的とスコープ](#1-目的とスコープ)
2. [参照リソース](#2-参照リソース)
3. [code_masters テーブルとの関係](#3-code_masters-テーブルとの関係)
4. [コード一覧](#4-コード一覧)
5. [code_masters との対応](#5-code_masters-との対応)
6. [他ドキュメントからの参照](#6-他ドキュメントからの参照)
7. [更新ルール](#7-更新ルール)

---

## 1. 目的とスコープ

- **コードの意味**: 各 `code_type` / コード列が何を表すかを §4 の各サブセクションで定義する。
- **使用箇所**: 当該コードがどのテーブル・どのカラムで使われているかを §4 の各サブセクションに記載する。
- **値の定義**: コード値と意味の一覧（値・日本語・英語）を §4 の各サブセクションにすべて記載し、本ドキュメント内で完結する。
- **code_masters**: §4 の一覧を正本として、表示用名称（`code_name`）を保持する。初期データは本ドキュメント §4 を元に生成する。

---

## 2. 参照リソース

| 種別 | パス | 内容 |
|------|------|------|
| JV-Data コード表（一次情報） | `docs/database/materials/JVData_Specifications_code.csv` | 各コードの値と内容の公式定義。 |
| JV-Data IF 仕様書 | `docs/database/materials/JVData_IF_Specifications.pdf` | IF・データ形式の公式仕様。 |
| code_masters テーブル定義 | [10-tables-master.md](10-tables-master.md) | テーブル構造と FK 方針。 |

**値の追加・変更時**: 本ドキュメント §4 を正本とする。JV-Data で新たな値が定義された場合は §4 の該当サブセクションに追記し、`code_masters` のシードを同期すること。

---

## 3. code_masters テーブルとの関係

- **code_masters**: 実行時にコード値→表示名（`code_name`）を参照するためのマスタテーブル。
- **本ドキュメント**: 開発・運用時の「コードの意味」「どのテーブルで使うか」「どの値があるか」の単一参照先。
- **初期データ**: 本ドキュメント §4 を正本とし、スクリプトで `code_masters` 用 INSERT を生成する。

---

## 4. コード一覧

以下が、コード種別ごとの**意味・使用箇所・値の一覧**である。

**一覧の目次**:

- [4.1 course_cd](#41-course_cd競馬場コード) | [4.2 weekday_cd](#42-weekday_cd曜日コード) | [4.3 grade_cd](#43-grade_cdグレードコード)
- [4.4 track_cd](#44-track_cdトラックコード) | [4.5 track_condition_cd](#45-track_condition_cd馬場状態コード) | [4.6 weather_cd](#46-weather_cd天候コード)
- [4.7 exception_cd](#47-exception_cd異常区分コード) | [4.8 breed_cd](#48-breed_cd品種コード) | [4.9 horse_sex_cd](#49-horse_sex_cd性別コード)
- [4.10 belonging_cd](#410-belonging_cd東西所属コード) | [4.11 apprentice_cd](#411-apprentice_cd騎手見習コード) | [4.12 weight_class_cd](#412-weight_class_cd重量種別コード)

---

### 4.1 course_cd（競馬場コード）

レースが行われる競馬場を識別するコード。中央競馬は 01–10、地方競馬は 30 番台以降、海外は A0 番台以降で定義される。

**使用箇所**: `races.course_cd`, `race_entries.course_cd`, `courses.course_cd`

**中央競馬（01–10）**

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 01 | 札幌競馬場 | SAPPORO |
| 02 | 函館競馬場 | HAKODATE |
| 03 | 福島競馬場 | FUKUSHIMA |
| 04 | 新潟競馬場 | NIIGATA |
| 05 | 東京競馬場 | TOKYO |
| 06 | 中山競馬場 | NAKAYAMA |
| 07 | 中京競馬場 | CHUKYO |
| 08 | 京都競馬場 | KYOTO |
| 09 | 阪神競馬場 | HANSHIN |
| 10 | 小倉競馬場 | KOKURA |

地方競馬・海外の詳細コードは、JV-Data仕様書（`materials/JVData_Specifications_code.csv`）を参照。

---

### 4.2 weekday_cd（曜日コード）

レースが行われる曜日を表すコード。

**使用箇所**: `races.weekday_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 未設定 | Not Set |
| 1 | 土曜日 | Saturday |
| 2 | 日曜日 | Sunday |
| 3 | 祝日 | National Holiday |
| 4 | 月曜日 | Monday |
| 5 | 火曜日 | Tuesday |
| 6 | 水曜日 | Wednesday |
| 7 | 木曜日 | Thursday |
| 8 | 金曜日 | Friday |

---

### 4.3 grade_cd（グレードコード）

レースの格付け（グレード）を表すコード。

**使用箇所**: `races.grade_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| A | G1（平地競走） | Grade 1 (Flat) |
| B | G2（平地競走） | Grade 2 (Flat) |
| C | G3（平地競走） | Grade 3 (Flat) |
| D | グレードのない重賞 | Graded Stakes (Non-Graded) |
| E | 重賞以外の特別競走 | Listed (Non-Graded Stakes) |
| F | J･G1（障害競走） | J-G1 (Steeple) |
| G | J･G2（障害競走） | J-G2 (Steeple) |
| H | J･G3（障害競走） | J-G3 (Steeple) |
| L | L（リステッド） | Listed (L) |
| （スペース） | 一般競走 または未設定 | Maiden/Allowance or Not Set |

---

### 4.4 track_cd（トラックコード）

コースの種類・向き・周回を表すコード。

**使用箇所**: `races.track_cd`, `race_entries.track_cd`, `courses.track_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 10 | 平地　芝　直線 | Turf Str. |
| 11 | 平地　芝　左回り | Turf |
| 17 | 平地　芝　右回り | Turf |
| 23 | 平地　ダート　左回り | Dirt |
| 24 | 平地　ダート　右回り | Dirt |
| 29 | 平地　ダート　直線 | Dirt Str. |

詳細コードはJV-Data仕様書を参照。

---

### 4.5 track_condition_cd（馬場状態コード）

馬場の状態を表すコード。

**使用箇所**: `races.track_condition_cd`, `race_entries.track_condition_cd`

| 値 | 内容（日本語） | 内容（英語・芝） | 内容（英語・ダート） |
|----|----------------|------------------|----------------------|
| 1 | 良 | Good to Firm | Standard |
| 2 | 稍重 | Good | Good |
| 3 | 重 | Yielding | Muddy |
| 4 | 不良 | Soft | Sloppy |

---

### 4.6 weather_cd（天候コード）

レース施行時の天候を表すコード。

**使用箇所**: `races.weather_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 1 | 晴 | Fine |
| 2 | 曇 | Cloudy |
| 3 | 雨 | Rainy |
| 4 | 小雨 | Drizzle |
| 5 | 雪 | Snow |
| 6 | 小雪 | Light Snow |

---

### 4.7 exception_cd（異常区分コード）

出走馬の異常・処分を表すコード。

**使用箇所**: `race_entries.exception_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 異常なし | No Exception |
| 1 | 出走取消 | Scratched |
| 2 | 発走除外 | Excluded at Start |
| 3 | 競走除外 | Excluded from Race |
| 4 | 競走中止 | Did Not Finish |
| 5 | 失格 | Disqualified |
| 6 | 落馬再騎乗 | Fell and Remounted |
| 7 | 降着 | Disqualified and Placed |

---

### 4.8 breed_cd（品種コード）

馬の品種を表すコード。

**使用箇所**: `horses.breed_cd`, `race_entries.breed_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 1 | サラブレッド | Thoroughbred |
| 2 | サラブレッド系種 | Thoroughbred Type |
| 5 | アングロアラブ | Anglo-Arabian |
| 6 | アラブ系種 | Arabian Type |
| 7 | アラブ | Arabian |

---

### 4.9 horse_sex_cd（性別コード）

馬の性別を表すコード。

**使用箇所**: `horses.horse_sex_cd`, `race_entries.horse_sex_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 1 | 牡馬 | Colt/Stallion |
| 2 | 牝馬 | Filly/Mare |
| 3 | セン馬 | Gelding |

---

### 4.10 belonging_cd（東西所属コード）

馬・騎手・調教師の所属を表すコード。

**使用箇所**: `horses.belonging_cd`, `jockeys.belonging_cd`, `trainers.belonging_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 1 | 関東 | JRA East |
| 2 | 関西 | JRA West |
| 3 | 地方招待 | NAR Invitation |
| 4 | 外国招待 | Overseas Invitation |

---

### 4.11 apprentice_cd（騎手見習コード）

騎手の見習い減量を表すコード。

**使用箇所**: `race_entries.apprentice_cd`, `jockeys.apprentice_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 0 | 下記以外 | Other |
| 1 | ☆ | ☆ (1Kg減) |
| 2 | △ | △ (2Kg減) |
| 3 | ▲ | ▲ (3Kg減) |
| 4 | ★ | ★ (4Kg減・女性) |
| 9 | ◇ | ◇ (2Kg減・女性) |

---

### 4.12 weight_class_cd（重量種別コード）

重量の決め方を表すコード。

**使用箇所**: `races.weight_class_cd`, `race_entries.weight_class_cd`

| 値 | 内容（日本語） | 内容（英語） |
|----|----------------|--------------|
| 1 | ハンデ | Handicap |
| 2 | 別定 | Special Weight |
| 3 | 馬齢 | Weight for Age |
| 4 | 定量 | Special Weight |

---

## 5. code_masters との対応

- **コード値の正本**: 本ドキュメント §4 がコード値と意味の正本である。
- **code_masters の投入**: §4 の一覧を元に INSERT 文を生成する。
- **JV コード表番号**: 2001（競馬場）, 2002（曜日）, 2003（グレード）, 2009（トラック）, 2010（馬場状態）, 2011（天候）, 2101（異常区分）, 2201（品種）, 2202（性別）, 2301（東西所属）, 2303（騎手見習）, 2008（重量種別）。

---

## 6. 他ドキュメントからの参照

各テーブル定義でコード列の説明を書く場合は、重複を避け次のように本ドキュメントへ誘導することを推奨する。

- 例: 「`course_cd`: 競馬場コード。意味・値の一覧は [90-code-reference.md](90-code-reference.md) を参照。」
- 例: 「`grade_cd`: グレードコード（G1/G2/G3 等）。詳細は [90-code-reference.md](90-code-reference.md) を参照。」

---

## 7. 更新ルール

- **新規コード列の追加**: 本ドキュメント §4 に code_type のサブセクション（意味・使用箇所・値の一覧）を追加する。  
- **新規コード値の出現**: JV-Data で新たな値が出現した場合は §4 の該当 code_type の表に追記し、code_masters のシードを同期する。  
- **使用箇所の変更**: テーブル・カラムの追加・削除時に §4 の「使用箇所」を更新する。

---

## 関連ドキュメント

- [10-tables-master.md](10-tables-master.md): マスタテーブル定義（code_mastersテーブル）
- `materials/JVData_Specifications_code.csv`: JV-Dataコード表（一次情報）
