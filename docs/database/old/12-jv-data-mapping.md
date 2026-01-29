# JV-Data仕様書との詳細対応

本章では、JV-Data仕様書（`materials/`ディレクトリ）とデータベース設計の対応関係、およびマッピングファイル（`jv_data_mapping.csv`）の使用方法について記述する。

**注意**: マッピングデータの詳細は`jv_data_mapping.csv`を参照すること。本ドキュメントは、マッピングファイルの使い方、JV-Data仕様書との照合方法、データ型変換のルール、ベストプラクティスを記述する。

---

## 1. マッピングファイル（jv_data_mapping.csv）の構造

`jv_data_mapping.csv`は、JV-Data構造体とデータベースフィールドの対応関係を管理するマッピングファイルである。

### 1.1 ファイル構造

マッピングファイルには以下の列が含まれる（拡張済みの場合）：

| 列名 | 説明 | 例 |
|------|------|-----|
| `Table Name` | データベーステーブル名 | `races` |
| `Column Name` | データベースカラム名 | `race_id` |
| `JV-Data Structure` | JV-Data構造体名 | `JV_RA_RACE` |
| `JV-Data Member` | JV-Data構造体のメンバー名 | `id` |
| `Description/Notes` | 説明・備考 | `Derived from Year + MonthDay + ...` |
| `Data Type` | データベースのデータ型 | `VARCHAR(12)` |
| `Max Length` | 最大文字数（文字列型の場合） | `12` |
| `Nullable` | NULL許容性 | `NOT NULL` / `NULL` |
| `JV-Data Code` | JV-Dataコード体系の参照 | `Code 2000` |
| `JV-Data Type` | JV-Dataのデータ型 | `String(12)` |
| `JV-Data Byte Length` | JV-Dataのバイト長（Shift_JIS基準） | `12` |
| `Required` | 必須項目フラグ | `TRUE` / `FALSE` |
| `Default Value` | デフォルト値 | `'0'` |

**詳細なマッピングデータは`jv_data_mapping.csv`を直接参照すること。**

### 1.2 マッピングファイルの使用方法

#### ETL開発時

1. `jv_data_mapping.csv`を読み込み、JV-Data構造体からデータベースフィールドへのマッピングを実装
2. データ型の変換ルールを適用（Shift_JIS → UTF-8、文字列長の調整等）
3. NULL許容性のチェックを実施

#### データ検証時

1. JV-Data仕様書（`materials/JVData_Specifications_*.csv`）と`jv_data_mapping.csv`を照合
2. マッピングの整合性を確認（データ型、文字列長、必須項目等）
3. 不整合が検出された場合は、`error_logs`に記録

#### 仕様変更時

1. JV-Data仕様書の変更を確認
2. `jv_data_mapping.csv`を更新
3. データベーステーブル定義を更新（必要に応じて）
4. ETL処理を更新

---

## 2. JV-Data仕様書との照合方法

### 2.1 参照ファイル

JV-Data仕様書は、`materials/`ディレクトリに以下のファイルが存在する：

| ファイル名 | 内容 | 用途 |
|-----------|------|------|
| `JVData_Specifications_class.csv` | 構造体のクラス分類 | 構造体の分類確認 |
| `JVData_Specifications_code.csv` | コード体系の定義 | コード値の確認 |
| `JVData_Specifications_format.csv` | データ型・フォーマット定義 | データ型の確認 |
| `JVData_Struct.cs` | C#構造体定義 | 構造体の詳細確認 |
| `JVData_IF_Specifications.pdf` | 仕様書PDF | 詳細仕様の確認 |

### 2.2 照合手順

#### 手順1: 構造体の確認

1. `JVData_Specifications_class.csv`を参照し、対象の構造体が存在することを確認
2. `JVData_Struct.cs`を参照し、構造体のメンバー定義を確認
3. `jv_data_mapping.csv`と照合し、マッピングが正しいことを確認

#### 手順2: データ型の確認

1. `JVData_Specifications_format.csv`を参照し、各フィールドのデータ型・フォーマットを確認
2. データベースのデータ型と照合し、変換ルールが正しいことを確認
3. 文字列長の制約を確認（Shift_JISバイト長 → UTF-8文字数）

#### 手順3: コード体系の確認

1. `JVData_Specifications_code.csv`を参照し、コード体系の定義を確認
2. `code_masters`テーブルと照合し、不足コードを検出
3. 不足コードを`code_masters`に追加

### 2.3 照合スクリプト

定期的にJV-Data仕様書とデータベース設計の整合性を確認するスクリプトの例：

```python
# jv_data_mapping_validation.py
import csv
import json

def validate_mapping():
    """jv_data_mapping.csvとJV-Data仕様書の整合性を確認"""
    
    # 1. jv_data_mapping.csvを読み込み
    with open('jv_data_mapping.csv', 'r', encoding='utf-8') as f:
        mapping = list(csv.DictReader(f))
    
    # 2. JVData_Specifications_format.csvを読み込み
    with open('materials/JVData_Specifications_format.csv', 'r', encoding='utf-8') as f:
        formats = list(csv.DictReader(f))
    
    # 3. 整合性チェック
    errors = []
    for row in mapping:
        jv_structure = row['JV-Data Structure']
        jv_member = row['JV-Data Member']
        
        # JV-Data仕様書に該当する定義を検索
        format_row = next(
            (f for f in formats 
             if f['Structure'] == jv_structure and f['Member'] == jv_member),
            None
        )
        
        if format_row:
            # データ型の整合性確認
            db_type = row.get('Data Type', '')
            jv_type = format_row.get('Type', '')
            
            # 型の対応関係を確認（簡易版）
            if not is_type_compatible(db_type, jv_type):
                errors.append({
                    'table': row['Table Name'],
                    'column': row['Column Name'],
                    'issue': f'Data type mismatch: DB={db_type}, JV={jv_type}'
                })
    
    return errors

def is_type_compatible(db_type, jv_type):
    """データベース型とJV-Data型の互換性を確認"""
    # 簡易的な対応関係チェック
    type_mapping = {
        'VARCHAR': 'String',
        'INTEGER': 'Integer',
        'DECIMAL': 'Decimal',
        'DATE': 'Date',
        'TIMESTAMP': 'DateTime'
    }
    
    db_base = db_type.split('(')[0] if '(' in db_type else db_type
    jv_base = jv_type.split('(')[0] if '(' in jv_type else jv_type
    
    return type_mapping.get(db_base, '') == jv_base

if __name__ == '__main__':
    errors = validate_mapping()
    if errors:
        print(f"Found {len(errors)} mapping issues:")
        for error in errors:
            print(f"  - {error['table']}.{error['column']}: {error['issue']}")
    else:
        print("Mapping validation passed!")
```

---

## 3. データ型の対応関係

### 3.1 基本対応表

| JV-Data型 | データベース型 | 変換ルール | 注意事項 |
|-----------|--------------|----------|---------|
| `String(n)` | `VARCHAR(n)` | そのまま（UTF-8文字数で制約） | Shift_JISバイト長÷2程度を目安 |
| `Integer` | `INTEGER` / `BIGINT` | そのまま | 値の範囲に応じて選択 |
| `Decimal(p,s)` | `DECIMAL(p,s)` | そのまま | 精度・スケールを維持 |
| `Date` | `DATE` | `YYYYMMDD` → `DATE` | 文字列からDATE型に変換 |
| `DateTime` | `TIMESTAMP` | `YYYYMMDDHHMMSS` → `TIMESTAMP` | 文字列からTIMESTAMP型に変換 |
| `Array` | `JSONB` / `NUMERIC[]` | 配列データはJSONB、数値配列はNUMERIC[] | 用途に応じて選択 |

### 3.1.1 データ型の詳細仕様（精度・スケール・制約）

各データ型の精度・スケール・制約の根拠を以下に示す。

#### DECIMAL型の詳細仕様

| フィールド | データ型 | 精度・スケール | 根拠 | JV-Data対応 | 制約 |
|-----------|---------|--------------|------|------------|------|
| `impost_weight` | `DECIMAL(3, 1)` | 精度3、スケール1 | 負担重量は40.0-80.0kgの範囲、0.1kg単位 | JV-Data: `Futan` (Decimal, 4バイト) | 40.0-80.0kg |
| `odds` | `DECIMAL(10, 2)` | 精度10、スケール2 | オッズは最大999.99倍程度、小数点以下2桁 | JV-Data: `Odds` (Decimal, 8バイト) | 0.01-999.99 |
| `post_time_sec` | `DECIMAL(5, 1)` | 精度5、スケール1 | 走破タイムは最大999.9秒（約16分40秒）、0.1秒単位 | JV-Data: `Time` (String(4), "MMSS")から変換 | 0.0-999.9秒 |
| `post_margin_length` | `DECIMAL(4, 2)` | 精度4、スケール2 | 着差は最大99.99馬身、0.01馬身単位 | JV-Data: `ChakusaCd`から変換 | 0.00-99.99馬身 |
| `post_last_3f_time` | `DECIMAL(4, 1)` | 精度4、スケール1 | 上がり3ハロンタイムは最大99.9秒、0.1秒単位 | JV-Data: `HaronTimeL3` (String(3), "SSS")から変換 | 0.0-99.9秒 |
| `post_last_4f_time` | `DECIMAL(4, 1)` | 精度4、スケール1 | 上がり4ハロンタイムは最大99.9秒、0.1秒単位 | JV-Data: `HaronTimeL4` (String(3), "SSS")から変換 | 0.0-99.9秒 |
| `post_time_diff_sec` | `DECIMAL(4, 1)` | 精度4、スケール1 | タイム差は最大99.9秒、0.1秒単位 | JV-Data: `TimeDiff` (String(4))から変換 | -99.9-99.9秒 |
| `post_speed_figure` | `DECIMAL(5, 1)` | 精度5、スケール1 | スピード指数は最大9999.9、0.1単位 | 計算値（派生フィールド） | 0.0-9999.9 |
| `post_pace_position_4c_ratio` | `DECIMAL(4, 3)` | 精度4、スケール3 | 4コーナー順位率は0.000-1.000、0.001単位 | 計算値（派生フィールド） | 0.000-1.000 |
| `aptitude_*` | `DECIMAL(4, 3)` | 精度4、スケール3 | 適性スコアは0.000-1.000、0.001単位 | 計算値（派生フィールド） | 0.000-1.000 |
| `odds_value` | `DECIMAL(12, 2)` | 精度12、スケール2 | オッズは最大9999999999.99倍、小数点以下2桁 | JV-Data: `Odds` (Decimal, 8バイト) | 0.01-9999999999.99 |

**設計の根拠**:

1. **走破タイム（`post_time_sec DECIMAL(5, 1)`）**:
   - JV-Dataでは`Time`が`String(4)`形式（"MMSS"）で提供される
   - 最長レース（約16分40秒 = 1000秒）を考慮し、精度5、スケール1を採用
   - 0.1秒単位の精度を保持（機械学習での利用を考慮）

2. **上がり3ハロンタイム（`post_last_3f_time DECIMAL(4, 1)`）**:
   - JV-Dataでは`HaronTimeL3`が`String(3)`形式（"SSS"）で提供される
   - 最大99.9秒を考慮し、精度4、スケール1を採用
   - 0.1秒単位の精度を保持（数値範囲検索を高速化）

3. **着差（`post_margin_length DECIMAL(4, 2)`）**:
   - JV-Dataでは`ChakusaCd`が文字列形式で提供される
   - 最大99.99馬身を考慮し、精度4、スケール2を採用
   - 0.01馬身単位の精度を保持（細かい着差の表現）

4. **オッズ（`odds DECIMAL(10, 2)`）**:
   - JV-Dataでは`Odds`が`Decimal(8バイト)`形式で提供される
   - 最大999.99倍程度を考慮し、精度10、スケール2を採用
   - 小数点以下2桁の精度を保持（一般的なオッズ表示形式）

#### VARCHAR型の詳細仕様

| フィールド | データ型 | 最大長 | 根拠 | JV-Data対応 | 制約 |
|-----------|---------|--------|------|------------|------|
| `race_id` | `VARCHAR(12)` | 12文字 | YYYYKKJJRRNN形式（12桁） | JV-Data: `id` (String(12)) | 固定12文字 |
| `horse_cd` | `VARCHAR(10)` | 10文字 | 血統登録番号（10桁） | JV-Data: `KettoNum` (String(10)) | 固定10文字 |
| `jockey_cd` | `VARCHAR(5)` | 5文字 | 騎手コード（5桁） | JV-Data: `KisyuCode` (String(5)) | 固定5文字 |
| `trainer_cd` | `VARCHAR(5)` | 5文字 | 調教師コード（5桁） | JV-Data: `ChokyosiCode` (String(5)) | 固定5文字 |
| `owner_cd` | `VARCHAR(6)` | 6文字 | 馬主コード（6桁） | JV-Data: `BanusiCode` (String(6)) | 固定6文字 |
| `horse_name` | `VARCHAR(100)` | 100文字 | 馬名（JV-Data: 36バイト、UTF-8で約100文字） | JV-Data: `Bamei` (String(36), Shift_JIS) | 最大100文字 |
| `jockey_name` | `VARCHAR(34)` | 34文字 | 騎手名（JV-Data: 34バイト、UTF-8で約34文字） | JV-Data: `KisyuName` (String(34), Shift_JIS) | 最大34文字 |
| `trainer_name` | `VARCHAR(34)` | 34文字 | 調教師名（JV-Data: 34バイト、UTF-8で約34文字） | JV-Data: `ChokyosiName` (String(34), Shift_JIS) | 最大34文字 |
| `race_name` | `VARCHAR(200)` | 200文字 | レース名（JV-Data: 可変長、最大200文字） | JV-Data: `Hondai` (String(60), Shift_JIS) | 最大200文字 |
| `post_time` | `VARCHAR(4)` | 4文字 | 走破タイム（MMSS形式、JV-Data元データ保持用） | JV-Data: `Time` (String(4)) | 固定4文字 |
| `start_time` | `VARCHAR(4)` | 4文字 | 発走時刻（HHMM形式、JV-Data元データ保持用） | JV-Data: `HassoTime` (String(4)) | 固定4文字 |

**設計の根拠**:

1. **馬名（`horse_name VARCHAR(100)`）**:
   - JV-Dataでは`Bamei`が`String(36)`形式（Shift_JIS、36バイト）で提供される
   - UTF-8変換時、最大約100文字を考慮し、`VARCHAR(100)`を採用
   - 余裕を持たせることで、将来の長い馬名にも対応可能

2. **騎手名・調教師名（`jockey_name VARCHAR(34)`, `trainer_name VARCHAR(34)`）**:
   - JV-Dataでは`KisyuName`, `ChokyosiName`が`String(34)`形式（Shift_JIS、34バイト）で提供される
   - UTF-8変換時、最大約34文字を考慮し、`VARCHAR(34)`を採用
   - JV-Data仕様に準拠

#### INTEGER型の詳細仕様

| フィールド | データ型 | 範囲 | 根拠 | JV-Data対応 | 制約 |
|-----------|---------|------|------|------------|------|
| `distance` | `INTEGER` | 0-9999 | 距離は最大9999m（約10km） | JV-Data: `Kyori` (Integer) | 0-9999m |
| `horse_number` | `INTEGER` | 1-18 | 馬番は1-18番 | JV-Data: `Umaban` (Integer) | 1-18 |
| `bracket_number` | `INTEGER` | 1-8 | 枠番は1-8枠 | JV-Data: `Wakuban` (Integer) | 1-8 |
| `post_final_position` | `INTEGER` | 1-18 | 確定着順は1-18着 | JV-Data: `KakuteiJyuni` (Integer) | 1-18 |
| `body_weight` | `INTEGER` | 300-700 | 馬体重は300-700kg | JV-Data: `Bataijyu` (Integer) | 300-700kg |
| `popularity` | `INTEGER` | 1-18 | 人気順は1-18位 | JV-Data: `Ninki` (Integer) | 1-18 |
| `total_starts` | `INTEGER` | 0-9999 | 出走回数は最大9999回 | JV-Data: `SyussoTosu` (Integer) | 0-9999 |
| `total_wins` | `INTEGER` | 0-9999 | 勝利回数は最大9999回 | JV-Data: `SyussoTosu` (Integer) | 0-9999 |

**設計の根拠**:

1. **距離（`distance INTEGER`）**:
   - JV-Dataでは`Kyori`が`Integer`形式で提供される
   - 最大距離（約10km = 10000m）を考慮し、`INTEGER`型を採用
   - チェック制約で0-9999mの範囲を制限

2. **馬番・枠番（`horse_number INTEGER`, `bracket_number INTEGER`）**:
   - JV-Dataでは`Umaban`, `Wakuban`が`Integer`形式で提供される
   - 馬番は1-18、枠番は1-8の範囲をチェック制約で制限

#### BIGINT型の詳細仕様

| フィールド | データ型 | 範囲 | 根拠 | JV-Data対応 | 制約 |
|-----------|---------|------|------|------------|------|
| `post_prize_money` | `BIGINT` | 0-999999999999 | 賞金は最大999兆円 | JV-Data: `HonsyoKin` (Integer, 8バイト) | 0-999999999999 |
| `post_added_money` | `BIGINT` | 0-999999999999 | 付加賞金は最大999兆円 | JV-Data: `FukasyoKin` (Integer, 8バイト) | 0-999999999999 |
| `total_prize_heichi` | `BIGINT` | 0-999999999999 | 累計賞金は最大999兆円 | JV-Data: `RuiKeiSyokin` (Integer, 8バイト) | 0-999999999999 |
| `sale_price` | `BIGINT` | 0-999999999999 | セリ価格は最大999兆円 | JV-Data: `UriKin` (Integer, 8バイト) | 0-999999999999 |

**設計の根拠**:

1. **賞金（`post_prize_money BIGINT`）**:
   - JV-Dataでは`HonsyoKin`が`Integer(8バイト)`形式で提供される
   - 最大999兆円を考慮し、`BIGINT`型を採用
   - 整数型として保持（小数点以下なし）

#### DATE型・TIMESTAMP型の詳細仕様

| フィールド | データ型 | 形式 | 根拠 | JV-Data対応 | 制約 |
|-----------|---------|------|------|------------|------|
| `date` | `DATE` | YYYY-MM-DD | レース開催日 | JV-Data: `KaisaiNengappi` (Date, YYYYMMDD) | 1900-01-01 ～ 2100-12-31 |
| `birth_date` | `DATE` | YYYY-MM-DD | 生年月日 | JV-Data: `BirthDate` (Date, YYYYMMDD) | 1900-01-01 ～ 2100-12-31 |
| `training_date` | `DATE` | YYYY-MM-DD | 調教日 | JV-Data: `TrainingDate` (Date, YYYYMMDD) | 1900-01-01 ～ 2100-12-31 |
| `created_at` | `TIMESTAMP` | YYYY-MM-DD HH:MM:SS | 作成日時 | システム生成 | なし |
| `updated_at` | `TIMESTAMP` | YYYY-MM-DD HH:MM:SS | 更新日時 | システム生成 | なし |

**設計の根拠**:

1. **日付（`date DATE`）**:
   - JV-Dataでは`KaisaiNengappi`が`Date`形式（YYYYMMDD）で提供される
   - PostgreSQLの`DATE`型に変換（YYYY-MM-DD形式）
   - 1900年から2100年の範囲を想定（チェック制約は設定しない、柔軟性を優先）

#### JSONB型・配列型の詳細仕様

| フィールド | データ型 | 要素数 | 根拠 | JV-Data対応 | 制約 |
|-----------|---------|--------|------|------------|------|
| `graded_race_info` | `JSONB` | 最大3件 | 重賞情報配列（最大3件） | JV-Data: `JyusyoInfo[3]` | 最大3要素 |
| `post_lap_time` | `NUMERIC[]` | 最大25要素 | ラップタイム配列（最大距離レースのハロン数） | JV-Data: `LapTime` (Array) | 最大25要素 |
| `post_corner_info` | `JSONB` | 最大4要素 | コーナー通過順位（1C-4C） | JV-Data: `CornerInfo` (Array) | 最大4要素 |
| `horse_numbers` | `JSONB` | 1-3要素 | 馬番または組み（単勝: 1要素、馬連: 2要素、3連複: 3要素） | JV-Data: `HorseNumbers` (Array) | 1-3要素 |
| `lap_times` | `JSONB` | 可変 | 調教ラップタイム（コースにより異なる） | JV-Data: `LapTimes` (Array) | 可変長 |

**設計の根拠**:

1. **重賞情報（`graded_race_info JSONB`）**:
   - JV-Dataでは`JyusyoInfo`が配列形式（最大3要素）で提供される
   - JSONB型を採用し、GINインデックスで高速検索可能
   - チェック制約で最大3要素を制限

2. **ラップタイム（`post_lap_time NUMERIC[]`）**:
   - JV-Dataでは`LapTime`が配列形式で提供される
   - 数値配列として保持し、数値演算を高速化
   - 最大距離レース（約10km = 25ハロン）を考慮し、最大25要素を想定

### 3.1.2 データ型選択のベストプラクティス

1. **数値型の選択**:
   - **INTEGER**: 値の範囲が-2,147,483,648 ～ 2,147,483,647の場合
   - **BIGINT**: 値の範囲が-9,223,372,036,854,775,808 ～ 9,223,372,036,854,775,807の場合、または賞金等の大きな値
   - **DECIMAL**: 小数点以下が必要な場合（オッズ、タイム、着差等）

2. **文字列型の選択**:
   - **VARCHAR(n)**: 可変長文字列（最大長が明確な場合）
   - **TEXT**: 可変長文字列（最大長が不明確な場合、例: 厩舎コメント）

3. **日付・時刻型の選択**:
   - **DATE**: 日付のみ（レース開催日、生年月日等）
   - **TIMESTAMP**: 日時（作成日時、更新日時等）
   - **VARCHAR(4)**: JV-Data元データ保持用（HHMM形式等）

4. **配列・JSON型の選択**:
   - **NUMERIC[]**: 数値配列（ラップタイム等、数値演算が必要な場合）
   - **JSONB**: 可変長データ、疎なデータ、構造化データ（重賞情報、コーナー通過順位等）

### 3.2 文字コード変換

JV-DataはShift_JIS（CP932）で提供されるため、ETL処理時に以下の変換を実施する：

1. **入力デコード**: Shift_JIS → UTF-8
2. **Unicode正規化**: NFKC正規化（半角カナ→全角、丸数字等の正規化）
3. **文字列長の調整**: UTF-8の文字数で制約を適用

**変換例**:

```python
# Pythonでの変換例
import codecs
import unicodedata

def convert_jv_data_string(jv_bytes):
    """JV-Dataの文字列をUTF-8に変換"""
    # 1. Shift_JIS → UTF-8
    text = jv_bytes.decode('shift_jis', errors='replace')
    
    # 2. NFKC正規化
    normalized = unicodedata.normalize('NFKC', text)
    
    return normalized
```

### 3.3 必須項目・任意項目の識別

JV-Data仕様書に基づき、必須項目と任意項目を識別する。

**必須項目の判定基準**:

1. JV-Data仕様書で「必須」と明記されている項目
2. 主キー、外部キー相当の項目
3. レース識別に必要な項目（`race_id`, `date`, `course_cd`等）

**任意項目の判定基準**:

1. JV-Data仕様書で「任意」と明記されている項目
2. 事後情報（`post_`プレフィックス付きフィールド）
3. 地方・海外競馬で欠損する可能性がある項目

**データベーステーブル定義との整合性確認**:

```sql
-- 必須項目の整合性確認例
-- racesテーブルの必須項目がNULLでないことを確認
SELECT 
    COUNT(*) AS total_records,
    COUNT(race_id) AS race_id_count,
    COUNT(date) AS date_count,
    COUNT(course_cd) AS course_cd_count,
    -- NULLでない必須項目の割合
    (COUNT(race_id) + COUNT(date) + COUNT(course_cd))::DECIMAL / (COUNT(*) * 3) * 100 AS completeness_rate
FROM races
WHERE completeness_rate < 100;  -- 100%未満の場合はエラー
```

---

## 4. マッピングファイルの更新手順

### 4.1 新規フィールド追加時

1. JV-Data仕様書を確認し、新規フィールドの定義を取得
2. `jv_data_mapping.csv`に新規行を追加
3. データベーステーブル定義を更新（必要に応じて）
4. ETL処理を更新

### 4.2 仕様変更時

1. JV-Data仕様変更情報を確認
2. `jv_data_mapping.csv`の該当行を更新
3. データベーステーブル定義を更新（必要に応じて）
4. 既存データの移行処理を実施（必要に応じて）
5. ETL処理を更新

### 4.3 定期的な整合性確認

月次で以下の確認を実施する：

1. `jv_data_mapping.csv`とJV-Data仕様書の照合
2. データベーステーブル定義との整合性確認
3. 未知コードの検出と`code_masters`への追加

---

## 5. ベストプラクティス

### 5.1 マッピングファイルの管理

- **バージョン管理**: `jv_data_mapping.csv`はGitで管理し、変更履歴を保持
- **ドキュメント化**: マッピングの変更理由をコメントで記録
- **定期的な見直し**: 四半期ごとにマッピングの整合性を確認

### 5.2 データ型変換の一貫性

- **変換ルールの統一**: ETL処理で使用する変換ルールを統一
- **エラーハンドリング**: 変換エラーが発生した場合は、`error_logs`に記録
- **テスト**: 変換ルールのテストを実施

### 5.3 コード体系の管理

- **code_mastersの一元管理**: すべてのコード値を`code_masters`で管理
- **未知コードの検出**: 定期的に未知コードを検出し、`code_masters`に追加
- **仕様書との照合**: JV-Data仕様書と`code_masters`を定期的に照合
