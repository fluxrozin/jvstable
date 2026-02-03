# 命名規則

本ドキュメントでは、データベースの命名規則を定義する。フィールド名、テーブル名、レースID形式、およびJV-Dataとのマッピングルールを規定する。

---

## 目次

1. [フィールド名の統一ルール](#フィールド名の統一ルール)
2. [テーブル名プレフィックスの使用方針](#テーブル名プレフィックスの使用方針)
3. [レースID形式](#レースid形式)
4. [JV-Data → データベース フィールドマッピング](#jv-data--データベース-フィールドマッピング)
5. [JV-Data仕様書とのデータ型対応](#jv-data仕様書とのデータ型対応)（[PostgreSQL 日時型の書き方](#postgresql-日時型timestamp-with-time-zoneの書き方)を含む）

---

## フィールド名の統一ルール

| 規則 | 例 | 説明 |
|-----|-----|------|
| スネークケース | `horse_name`, `race_date` | 全フィールドで統一する |
| 事後情報プレフィックス | `post_time`, `post_final_position` | レース後確定情報に**必ず**`post_`を付与する |
| 変更前サフィックス | `jockey_cd_before`, `track_cd_before` | 変更前の値を保持するフィールドに付与する |
| 英語名 | `jockey_cd`, `trainer_cd` | 国際的に理解しやすい名称を採用する |
| コード系フィールド | `jockey_cd`, `trainer_cd`, `course_cd` | コード値は**必ず**`_cd`サフィックスを使用する（`_code`は使用しない） |

---

## テーブル名プレフィックスの使用方針

テーブル内のコンテキストが明確な場合は、テーブル名プレフィックスを省略する。

### 現状の命名規則

**コンテキストが明確な場合**: テーブル名プレフィックスを省略する。

- `races.year`, `races.month_day`: `races`テーブル内で`date`から自動生成されるため、コンテキストが明確である
- `race_entries.interval_days`: `race_entries`テーブル内で前走からの日数を表すため、コンテキストが明確である

**コンテキストが不明確な場合**: テーブル名プレフィックスを付与する。

- `race_entries.race_date`: `races.date`から冗長化されたフィールドのため、`race_`プレフィックスを付与する
- `race_entries.race_id`: `races.race_id`を参照するため、`race_`プレフィックスを付与する

---

## レースID形式

`race_id`は**netkeiba互換の12桁形式**を採用する。

**形式**: `YYYYKKJJRRNN` (VARCHAR(12))

| 位置 | 桁数 | 内容 | JV-Data対応 | 例 |
|-----|-----|------|------------|-----|
| 1-4 | 4 | 年 | `Year` | `2026` |
| 5-6 | 2 | 競馬場コード | `JyoCd` | `06`（中山） |
| 7-8 | 2 | 回次 | `Kaiji` | `01` |
| 9-10 | 2 | 日次 | `Nichiji` | `08` |
| 11-12 | 2 | レース番号 | `RaceNum` | `01` |

**例**: `202606010801` = 2026年 中山(06) 1回(01) 8日(08) 1R(01)

### JV-Data → race_id 変換ロジック

JV-Dataの`JV_RA_RACE`構造体から`race_id`を生成する詳細ロジック:

```sql
-- 変換ロジック（ETL処理時）
CREATE OR REPLACE FUNCTION generate_race_id(
    p_year VARCHAR(4),
    p_month_day VARCHAR(4),
    p_course_cd VARCHAR(2),
    p_round_number VARCHAR(2),
    p_day_number VARCHAR(2),
    p_race_number INTEGER
) RETURNS VARCHAR(12) AS $$
BEGIN
    RETURN LPAD(p_year, 4, '0') || 
           LPAD(p_course_cd, 2, '0') || 
           LPAD(p_round_number, 2, '0') ||
           LPAD(p_day_number, 2, '0') || 
           LPAD(p_race_number::VARCHAR, 2, '0');
END;
$$ LANGUAGE plpgsql IMMUTABLE;

-- 使用例
SELECT generate_race_id('2026', '0601', '06', '01', '08', 1);
-- 結果: '202606010801'
```

**JV-Dataフィールドとの対応**:

| JV-Dataフィールド | データ型 | 変換方法 | 例 |
|-----------------|---------|---------|-----|
| `Year` | VARCHAR(4) | そのまま使用 | `'2026'` |
| `MonthDay` | VARCHAR(4) | 使用しない（`Year`から`date`を生成） | `'0601'` |
| `JyoCd` | VARCHAR(2) | そのまま使用（2桁ゼロ埋め） | `'06'` |
| `Kaiji` | VARCHAR(2) | そのまま使用（2桁ゼロ埋め） | `'01'` |
| `Nichiji` | VARCHAR(2) | そのまま使用（2桁ゼロ埋め） | `'08'` |
| `RaceNum` | INTEGER | INTEGER→VARCHAR変換後、2桁ゼロ埋め | `1` → `'01'` |

**注意事項**:

- JV-Dataの`Year`フィールドは4桁文字列（例: `'2026'`）
- `RaceNum`は1-14の整数値であるため、2桁ゼロ埋めが必要
- 変換後の`race_id`は常に12桁の文字列となる

### 採用理由

- netkeibaとの互換性により、外部データソースとの連携が容易である
- JV-Dataの識別子と完全対応しており、変換が容易である
- 視認性が高く、デバッグやログ確認が容易である
- 競馬ファンにとって馴染みのある形式である

---

## JV-Data → データベース フィールドマッピング

すべてのフィールド名を国際的に理解しやすい英語名に統一する。データ取り込み時にマッピング処理を行う。

### レース情報（races）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `JyoCd` | `course_cd` | 競馬場コード |
| `Kaiji` | `round_number` | 回次 |
| `Nichiji` | `day_number` | 日次 |
| `RaceNum` | `race_number` | レース番号 |
| `YoubiCd` | `weekday_cd` | 曜日コード |
| `KigoCd` | `qualification_cd` | 競走記号コード |
| `JyuryoCd` | `weight_class_cd` | 重量種別コード |
| `JyusyoInfo` | `graded_race_info` | 重賞情報 |
| `Kyori` | `distance` | 距離 |
| `TrackCd` | `track_cd` | トラックコード |
| `CourseKubunCd` | `course_type_cd` | コース区分コード |
| `TenkoCd` | `weather_cd` | 天候コード |
| `BabaCd` | `track_condition_cd` | 馬場コード |
| `BabaSyuku` | `track_moisture` | 馬場状態 |
| `HassoTime` | `start_time` | 発走時刻 |
| `TorokuTosu` | `entry_count` | 登録頭数 |
| `SyussoTosu` | `starter_count` | 出走頭数 |
| `NyusenTosu` | `post_finisher_count` | 入線頭数（事後情報） |
| `LapTime` | `post_lap_time` | ラップタイム（事後情報） |
| `HaronTimeS3` | `post_first_3f_time` | 前3ハロンタイム（事後情報） |
| `HaronTimeL3` | `post_last_3f_time` | 後3ハロンタイム（事後情報） |
| `CornerInfo` | `post_corner_info` | コーナー通過順位（事後情報） |
| `RecKubun` | `post_record_type` | レコード区分（事後情報） |
| `RecTime` | `post_record_time` | レコードタイム（事後情報） |

### 出走馬情報（race_entries）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `Wakuban` | `bracket_number` | 枠番 |
| `Umaban` | `horse_number` | 馬番 |
| `UmaKigoCd` | `horse_symbol_cd` | 馬記号コード |
| `KisyuCode` | `jockey_cd` | 騎手コード |
| `KisyuName` | `jockey_name` | 騎手名 |
| `MinaraiCd` | `apprentice_cd` | 見習コード |
| `ChokyosiCode` | `trainer_cd` | 調教師コード |
| `ChokyosiName` | `trainer_name` | 調教師名 |
| `BanusiCode` | `owner_cd` | 馬主コード |
| `Blinker` | `blinker` | ブリンカー使用区分 |
| `Futan` | `impost_weight` | 負担重量 |
| `Bataijyu` | `body_weight` | 馬体重 |
| `ZogenFugo` | `weight_diff_sign` | 馬体重増減符号 |
| `ZogenSa` | `weight_diff` | 馬体重増減差 |
| `IjyoCd` | `exception_cd` | 異常区分コード |
| `Odds` | `odds` | 単勝オッズ |
| `Ninki` | `popularity` | 人気順 |
| `NyusenJyuni` | `post_finish_order` | 入線順位（事後情報） |
| `KakuteiJyuni` | `post_final_position` | 確定着順（事後情報） |
| `Time` | `post_time` | 走破タイム（事後情報） |
| `ChakusaCd` | `post_margin_cd` | 着差コード（事後情報） |
| `Jyuni4c` | `post_position_4c` | 4コーナー順位（事後情報） |
| `HaronTimeL3` | `post_last_3f_time` | 後3ハロンタイム（事後情報） |

### 馬情報（horses）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `KettoNum` | `horse_cd` | 血統登録番号 |
| `Bamei` | `horse_name` | 馬名 |
| `BirthDate` | `birth_date` | 生年月日 |
| `SexCd` | `horse_sex_cd` | 性別コード（馬の性別、race_entries.horse_sex_cdと統一） |
| `HinsyuCd` | `breed_cd` | 品種コード |
| `KeiroCd` | `coat_color_cd` | 毛色コード |
| `HansyokuNum` | `breeding_num` | 繁殖登録番号 |

### 騎手情報（jockeys）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `KisyuCode` | `jockey_cd` | 騎手コード |
| `KisyuName` | `jockey_name` | 騎手名 |
| `SikakuCd` | `license_cd` | 騎乗資格コード |
| `MinaraiCd` | `apprentice_cd` | 見習コード |
| `TozaiCd` | `region_cd` | 東西所属コード |

### 調教師情報（trainers）

| JV-Data（ローマ字） | データベース（英語） | 説明 |
|-------------------|-------------------|------|
| `ChokyosiCode` | `trainer_cd` | 調教師コード |
| `ChokyosiName` | `trainer_name` | 調教師名 |
| `TozaiCd` | `region_cd` | 東西所属コード |

---

## JV-Data仕様書とのデータ型対応

JV-Dataは**Shift_JIS（全角2バイト、半角1バイト）**で提供されるが、データベースは**UTF-8**で運用する。文字コード変換時の文字列長の扱いを以下に定義する。

### 文字列長の変換ルール

| JV-Data仕様 | データベース型 | 変換ルール | 例 |
|------------|--------------|----------|-----|
| 36バイト（Shift_JIS） | VARCHAR(36) | UTF-8の文字数で制約。Shift_JISの36バイトは、UTF-8では最大144バイト（36文字×4バイト）になる可能性があるが、実際の日本語文字列は通常1文字3バイト程度のため、36文字で十分 | `horse_name VARCHAR(36)` |
| 60バイト（Shift_JIS） | VARCHAR(60) | 同上 | `race_name VARCHAR(200)`（余裕を持たせたサイズ） |
| 200バイト（Shift_JIS） | VARCHAR(200) | 同上 | `race_name VARCHAR(200)` |

**注意事項**:

- JV-Dataの「36バイト」等の制約はShift_JIS基準であるため、保存時はUTF-8の文字数で制約を適用する
- 超過時はグラフェム境界で安全に切り詰め、`error_logs`に記録する
- 実際のデータを確認し、必要に応じてサイズを調整する

### 数値型の対応

| JV-Data型 | データベース型 | 変換ルール | 例 |
|----------|--------------|----------|-----|
| Integer (2バイト) | INTEGER | そのまま | `race_number INTEGER` |
| Integer (4バイト) | INTEGER | そのまま | `distance INTEGER` |
| Integer (8バイト) | BIGINT | そのまま | `ticket_count BIGINT` |
| Decimal (精度, スケール) | DECIMAL(精度, スケール) | そのまま | `odds DECIMAL(10, 2)` |

### 日付・時刻型の対応

| JV-Data型 | データベース型 | 変換ルール | 例 |
|----------|--------------|----------|-----|
| Date (8バイト, yyyymmdd) | DATE | 文字列からDATE型に変換 | `'20260128'` → `DATE '2026-01-28'` |
| Time (4バイト, HHMM) | VARCHAR(4) | 元データ保持用はVARCHAR | `start_time VARCHAR(4)` |
| Time (4バイト, HHMM) | TIME | 分析用はTIME型に変換 | `start_time_value TIME` |

### PostgreSQL 日時型（TIMESTAMP WITH TIME ZONE）の書き方

スキーマ（DDL）およびトリガー・PL/pgSQL で日時型を扱う際のルールを以下に示す。

| 用途 | 正しい書き方 | 誤り（syntax error 等） |
|------|-------------|-------------------------|
| 型名（CREATE TABLE 等） | `TIMESTAMP WITH TIME ZONE` または `timestamptz` | - |
| デフォルト値（DEFAULT 句） | `DEFAULT CURRENT_TIMESTAMP` | - |
| 現在時刻の式（トリガー・UPDATE 等） | `CURRENT_TIMESTAMP` | `CURRENT_TIMESTAMP WITH TIME ZONE`（WITH が CTE 開始と解釈され syntax error） |

- **型名**: `TIMESTAMP WITH TIME ZONE` は SQL 標準の正式な型名。PostgreSQL の省略形 `timestamptz` も同義。
- **現在時刻**: 関数 `CURRENT_TIMESTAMP` の戻り値はすでに `timestamp with time zone` であるため、式として「WITH TIME ZONE」を付けてはならない。付けるとパーサーが `WITH` を CTE（Common Table Expression）の開始と解釈し、**syntax error at or near "WITH"** になる。
- **JST の適用**: アプリケーションは接続時に `SET timezone = 'Asia/Tokyo'` を実行する（02-architecture、schemas/init.sql のコメントを参照）。

### 配列・JSON型の対応

| JV-Data型 | データベース型 | 変換ルール | 例 |
|----------|--------------|----------|-----|
| 数値配列 | NUMERIC[] | 数値配列はNUMERIC[]型 | `post_lap_time NUMERIC[]` |
| 可変長配列 | JSONB | 配列データ、可変長データ、疎なデータはJSONB | `graded_race_info JSONB` |

### JV-Data仕様書の詳細仕様との対応

JV-Data仕様書（`JVData_Specifications_format.csv`）には、各フィールドの詳細仕様が定義されている。データベース設計との対応を以下に示す。

#### バイト位置・バイト長・初期値の対応

JV-Data仕様書の詳細仕様（バイト位置、バイト長、初期値、繰返し回数）は、`jv_data_mapping.csv`に以下の列として記録する：

- **`JV_Data_Byte_Position`**: JV-Data仕様書の位置（バイト位置）
  - JV-Data仕様書（`JVData_Specifications_format.csv`）の「位置」列に対応
  - 固定長フィールドの場合は具体的なバイト位置（例: `4`, `20`, `31`）
  - 可変長フィールドの場合は「変動」と記載
- **`JV_Data_Byte_Length`**: JV-Data仕様書のバイト長（既存の`JV-Data Byte Length`列に対応）
  - JV-Data仕様書（`JVData_Specifications_format.csv`）の「バイト」列に対応
  - フィールドのバイト長を記録（例: `2`, `4`, `36`, `64`）
- **`JV_Data_Initial_Value`**: JV-Data仕様書の初期値
  - JV-Data仕様書（`JVData_Specifications_format.csv`）の「初期値」列に対応
  - 初期値が設定されている場合はその値を記録（例: `0`, ` `, `Ｓ sp`）
  - 初期値がない場合は空欄または`NULL`と記載
- **`JV_Data_Repeat_Count`**: 繰返し回数（配列・繰返しフィールドの場合）
  - JV-Data仕様書（`JVData_Specifications_format.csv`）の「繰返」列に対応
  - 繰返しフィールドの場合は繰返し回数を記録（例: `3`）
  - 繰返しフィールドでない場合は空欄または`1`と記載
- **`Mapping_Status`**: マッピング状態（'Mapped', 'Not Mapped', 'Redundant', 'Derived'）

**マッピング状態の定義**:

| 状態 | 説明 | 例 |
|------|------|-----|
| `Mapped` | JV-Dataフィールドがデータベースフィールドに直接マッピングされている | `KettoNum` → `horse_cd` |
| `Not Mapped` | JV-Dataフィールドがデータベースにマッピングされていない（不要・未使用） | 予備フィールド |
| `Redundant` | JV-Dataフィールドが冗長化フィールドとしてデータベースに保持されている | `KisyuName` → `jockey_name`（スナップショット） |
| `Derived` | JV-Dataフィールドから計算・導出されたデータベースフィールド | `race_id`（複合フィールドから生成） |

#### 主要構造体のフィールド数

JV-Data仕様書に定義されている主要構造体のフィールド数は以下の通り：

| 構造体 | JV-Data構造体名 | フィールド数 | 対応テーブル | 状態 |
|--------|----------------|------------|------------|------|
| 馬毎レース情報 | `JV_SE_RACE_UMA` | 69 | `race_entries` | 要確認 |
| レース詳細 | `JV_RA_RACE` | 60 | `races` | 要確認 |
| 競走馬マスタ | `JV_UM_UMA` | 63 | `horses` | 要確認 |

**注意**: 上記の構造体について、JV-Data仕様書（`JVData_Specifications_format.csv`）の全フィールドと`jv_data_mapping.csv`の対応を確認し、不足しているフィールドを追加する必要がある。

#### JV-Data構造体との完全対応確認手順

**目的**: JV-Data構造体の全フィールドがデータベースに適切にマッピングされているかを確認し、マッピング漏れや設計意図を明確化する。

**確認手順**:

1. **JV-Data仕様書の確認**:
   - `materials/JVData_Specifications_format.csv`を開き、各構造体の全フィールドを確認
   - 特に、以下の項目を確認：
     - フィールド名（項番、名称）
     - バイト位置（位置）
     - バイト長（バイト）
     - 初期値（初期値）
     - 繰返し回数（繰返）

2. **マッピングファイルとの比較**:
   - `jv_data_mapping.csv`の各行と、JV-Data仕様書の各フィールドを比較
   - 不足しているフィールドを特定
   - マッピング状態（`Mapping_Status`）を確認

3. **不足フィールドの分類と対応**:
   - **Mapped**: データベースフィールドに直接マッピングされている → 問題なし
   - **Not Mapped**: データベースにマッピングされていない → 設計意図を確認
     - 不要・未使用: `Description/Notes`列に「不要フィールド」と明記
     - 将来対応: `Description/Notes`列に「将来対応予定」と明記
   - **Redundant**: 冗長化フィールドとして保持 → 問題なし
   - **Derived**: 計算・導出されたフィールド → 問題なし

4. **マッピングファイルの更新**:
   - 不足しているフィールドを`jv_data_mapping.csv`に追加
   - 各列（`JV_Data_Byte_Position`, `JV_Data_Byte_Length`, `JV_Data_Initial_Value`, `JV_Data_Repeat_Count`, `Mapping_Status`）を適切に記入
   - `JV_Data_Struct_Field`列に、`JVData_Struct.cs`の実際のフィールド名を記録

5. **検証**:
   - 全フィールドの対応確認を実施
   - マッピング漏れがないことを確認
   - データ型の整合性を確認

**確認対象構造体の優先順位**:

1. **最優先**: `JV_SE_RACE_UMA`（馬毎レース情報、69フィールド）
   - `race_entries`テーブルの中核となる構造体
   - 出馬表取得に直接影響

2. **高優先度**: `JV_RA_RACE`（レース詳細、60フィールド）
   - `races`テーブルの中核となる構造体
   - レース情報取得に直接影響

3. **高優先度**: `JV_UM_UMA`（競走馬マスタ、63フィールド）
   - `horses`テーブルの中核となる構造体
   - 血統データ取得に直接影響

**実装時の注意事項**:

- JV-Data仕様書（`JVData_Specifications_format.csv`）の全フィールドを確認し、マッピング漏れがないことを保証する
- 未マッピングフィールドがある場合は、必ず設計意図（不要・未使用・将来対応）を`Description/Notes`列に明記する
- `jv_data_mapping.csv`の更新は、JV-Data仕様書の変更に合わせて定期的に実施する

### データ型変換ルールの詳細化

JV-Data仕様書の詳細仕様に基づくデータ型変換ルール：

**文字列型の変換**:

| JV-Data仕様 | バイト位置 | バイト長 | 初期値 | データベース型 | 変換ルール |
|------------|-----------|---------|--------|--------------|----------|
| String(36) | 41 | 36 | `Ｓ sp` | VARCHAR(36) | Shift_JIS 36バイト → UTF-8 36文字 |
| String(200) | 変動 | 200 | ` ` | VARCHAR(200) | Shift_JIS 200バイト → UTF-8 200文字 |
| String(64) | 105 | 64 | ` ` | VARCHAR(64) | Shift_JIS 64バイト → UTF-8 64文字 |

**Shift_JISからUTF-8への変換時の文字列長の扱い**:

- **原則**: JV-Data仕様書のバイト長をそのままVARCHARの文字数として使用する
- **理由**:
  - JV-Dataは固定長バイト形式で、Shift_JISエンコーディングを使用
  - データベースはUTF-8エンコーディングを使用
  - 日本語文字（全角文字）はShift_JISで2バイト、UTF-8で3バイトとなるが、JV-Dataの固定長バイト形式を維持するため、VARCHARの文字数はJV-Dataのバイト長と同じにする
- **注意事項**:
  - 実際のデータ変換時は、Shift_JISからUTF-8への変換により、バイト数が増加する可能性がある
  - ただし、データベースのVARCHAR型は文字数を基準とするため、JV-Dataのバイト長をそのまま文字数として使用する
  - 例: JV-Dataの36バイト（Shift_JIS）→ VARCHAR(36)（UTF-8、最大36文字）

**数値型の変換**:

| JV-Data仕様 | バイト位置 | バイト長 | 初期値 | データベース型 | 変換ルール |
|------------|-----------|---------|--------|--------------|----------|
| Integer(2) | 26 | 2 | `0` | INTEGER | そのまま |
| Integer(4) | 16 | 4 | `0` | INTEGER | そのまま |
| Decimal(3,1) | 289 | 3 | `0` | DECIMAL(3,1) | 単位0.1kg |

**数値型の変換ルールの詳細**:

- **Integer型**: JV-Dataのバイト長に応じて、適切なINTEGER型を使用
  - Integer(2): 2バイト符号付き整数（-32,768 ～ 32,767）
  - Integer(4): 4バイト符号付き整数（-2,147,483,648 ～ 2,147,483,647）
- **Decimal型**: JV-Dataのバイト長と小数点位置に応じて、適切なDECIMAL型を使用
  - Decimal(3,1): 3バイト、小数点以下1桁（例: 負担重量、単位0.1kg）
  - Decimal(4,1): 4バイト、小数点以下1桁（例: タイム、単位0.1秒）
  - Decimal(5,1): 5バイト、小数点以下1桁（例: タイム、単位0.1秒）

**日付・時刻型の変換**:

| JV-Data仕様 | バイト位置 | バイト長 | 初期値 | データベース型 | 変換ルール |
|------------|-----------|---------|--------|--------------|----------|
| Date(8) | 4 | 8 | `0` | DATE | `yyyymmdd` → `DATE` |
| Time(4) | 変動 | 4 | `0` | VARCHAR(4) | `HHMM`形式を保持 |

**日付・時刻型の変換ルールの詳細**:

- **Date型**: JV-Dataの8バイト形式（`yyyymmdd`）をPostgreSQLのDATE型に変換
  - 例: `20260601` → `2026-06-01`
  - 初期値`0`の場合はNULLとして扱う
- **Time型**: JV-Dataの4バイト形式（`HHMM`）をVARCHAR(4)として保持
  - 例: `1430` → `1430`（14時30分）
  - 秒単位のタイムは別途`post_time_sec`（DECIMAL型）として保持
  - 初期値`0`の場合はNULLとして扱う

**その他のデータ型の変換**:

| JV-Data仕様 | バイト位置 | バイト長 | 初期値 | データベース型 | 変換ルール |
|------------|-----------|---------|--------|--------------|----------|
| Boolean | 変動 | 1 | `0` | BOOLEAN | `0` → FALSE, `1` → TRUE |
| Code(1) | 変動 | 1 | `0` | VARCHAR(1) | コード値をそのまま保持 |
| Code(2) | 変動 | 2 | `00` | VARCHAR(2) | コード値をそのまま保持 |
| Code(3) | 変動 | 3 | `000` | VARCHAR(3) | コード値をそのまま保持 |

### JV-Data構造体のフィールド名との対応確認

JV-Data構造体（`JVData_Struct.cs`）の実際のフィールド名と、`jv_data_mapping.csv`の`JV-Data Member`列の対応を確認する必要がある。

**確認が必要な構造体**:

| 構造体 | C#構造体名 | フィールド数 | 対応テーブル | 状態 |
|--------|-----------|------------|------------|------|
| 馬毎レース情報 | `JV_SE_RACE_UMA` | 69 | `race_entries` | 要確認 |
| レース詳細 | `JV_RA_RACE` | 60 | `races` | 要確認 |
| 競走馬マスタ | `JV_UM_UMA` | 63 | `horses` | 要確認 |

**対応確認の手順**:

1. **JV-Data構造体のフィールド名の確認**:
   - `JVData_Struct.cs`の各構造体のフィールド名を確認
   - 特に、以下の構造体の確認が必要：
     - `JV_SE_RACE_UMA`（馬毎レース情報）: C#構造体のフィールド名（例: `KettoNum`, `Bamei`, `KisyuCode`等）
     - `JV_RA_RACE`（レース詳細）: C#構造体のフィールド名（例: `JyoCD`, `Kaiji`, `RaceNum`等）
     - `JV_UM_UMA`（競走馬マスタ）: C#構造体のフィールド名（例: `KettoNum`, `Bamei`, `SexCD`等）

2. **マッピングファイルとの比較**:
   - `jv_data_mapping.csv`の`JV-Data Member`列と比較
   - `JV_Data_Struct_Field`列（推奨追加列）に、`JVData_Struct.cs`の実際のフィールド名を記録

3. **不一致の検出と対応**:
   - 不一致がある場合は、以下を確認：
     - フィールド名の表記揺れ（例: `KettoNum` vs `KettoNUM`）
     - フィールド名の変更（例: 旧名から新名への変更）
     - マッピング漏れ（`jv_data_mapping.csv`に未登録のフィールド）
   - 不一致がある場合は、`Description/Notes`列に理由を明記する

**推奨対応**:

- `jv_data_mapping.csv`に`JV_Data_Struct_Field`列を追加し、`JVData_Struct.cs`の実際のフィールド名を記録する
- フィールド名の不一致がある場合は、`Description/Notes`列に理由を明記する
- 定期的に`JVData_Struct.cs`と`jv_data_mapping.csv`の対応を確認し、更新する

**例**:

| JV-Data Member | JV_Data_Struct_Field | 状態 | 備考 |
|---------------|---------------------|------|------|
| `KettoNum` | `KettoNum` | 一致 | - |
| `JyoCD` | `JyoCD` | 一致 | - |
| `KisyuCode` | `KisyuCode` | 一致 | - |
| `Bamei` | `Bamei` | 一致 | - |
| `SexCD` | `SexCD` | 一致 | - |

**実装時の注意事項**:

- `JVData_Struct.cs`のフィールド名は、C#の命名規則に従っている（PascalCase）
- `jv_data_mapping.csv`の`JV-Data Member`列は、JV-Data仕様書のフィールド名を表記している場合がある
- 両者の対応を確認し、不一致がある場合は適切に修正または理由を明記する

### materialsディレクトリの参照

JV-Data仕様書の詳細情報は、以下のmaterialsディレクトリのファイルを参照すること：

- **`JVData_Specifications_format.csv`**: 各フィールドのデータ型、文字列長、数値範囲、バイト位置、バイト長、初期値、繰返し回数の詳細仕様
- **`JVData_Specifications_class.csv`**: 各フィールドのクラス分類（必須項目・任意項目の識別）
- **`JVData_Specifications_code.csv`**: コード値の詳細定義（`code_masters`テーブルの初期データ作成に使用）
- **`JVData_Struct.cs`**: JV-Data構造体のC#定義（構造体のフィールドとデータベースフィールドの対応確認に使用）

→ 参照: [40-etl-overview.md](40-etl-overview.md)
