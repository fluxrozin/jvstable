# jv_data_mapping.csv 更新ガイド

本ドキュメントでは、`jv_data_mapping.csv`に追加された新しい列の補完方法と、JV-Data構造体との完全対応確認手順を説明する。

---

## 目次

1. [追加された列](#1-追加された列)
2. [データ補完手順](#2-データ補完手順)
3. [JV-Data構造体との完全対応確認手順](#3-jv-data構造体との完全対応確認手順)
4. [実装時の注意事項](#4-実装時の注意事項)
5. [更新状況](#5-更新状況)
6. [参考資料](#6-参考資料)

---

## 1. 追加された列

以下の列が`jv_data_mapping.csv`に追加されている：

| 列名 | 説明 | データソース |
| ------ | ------ | ------------- |
| `JV_Data_Struct_Field` | `JVData_Struct.cs`の実際のフィールド名（C#構造体のフィールド名） | `materials/JVData_Struct.cs` |
| `JV_Data_Byte_Position` | JV-Data仕様書のバイト位置 | `materials/JVData_Specifications_format.csv`の「位置」列 |
| `JV_Data_Initial_Value` | JV-Data仕様書の初期値 | `materials/JVData_Specifications_format.csv`の「初期値」列 |
| `JV_Data_Repeat_Count` | 繰返し回数（配列・繰返しフィールドの場合） | `materials/JVData_Specifications_format.csv`の「繰返」列 |
| `Mapping_Status` | マッピング状態（'Mapped', 'Not Mapped', 'Redundant', 'Derived'） | 設計意図に基づく |

---

## 2. データ補完手順

### 2.1 JV_Data_Struct_Field列の補完

1. **JVData_Struct.csの確認**:
   - `materials/JVData_Struct.cs`を開き、各構造体のフィールド名を確認
   - C#構造体のフィールド名（PascalCase）を記録

2. **マッピングファイルへの反映**:
   - `jv_data_mapping.csv`の`JV-Data Member`列と`JVData_Struct.cs`のフィールド名を比較
   - 一致する場合は、`JV_Data_Struct_Field`列に同じ値を記録
   - 不一致の場合は、`JVData_Struct.cs`の実際のフィールド名を記録し、`Description/Notes`列に理由を明記

### 2.2 JV_Data_Byte_Position列の補完

1. **JVData_Specifications_format.csvの確認**:
   - `materials/JVData_Specifications_format.csv`を開き、各フィールドの「位置」列を確認
   - 固定長フィールドの場合は具体的なバイト位置（例: `4`, `20`, `31`）を記録
   - 可変長フィールドの場合は「変動」と記載

2. **マッピングファイルへの反映**:
   - `jv_data_mapping.csv`の各行に対応するJV-Data仕様書のフィールドを特定
   - 「位置」列の値を`JV_Data_Byte_Position`列に記録

### 2.3 JV_Data_Initial_Value列の補完

1. **JVData_Specifications_format.csvの確認**:
   - `materials/JVData_Specifications_format.csv`を開き、各フィールドの「初期値」列を確認
   - 初期値が設定されている場合はその値を記録（例: `0`, ` `, `Ｓ sp`）
   - 初期値がない場合は空欄または`NULL`と記載

2. **マッピングファイルへの反映**:
   - `jv_data_mapping.csv`の各行に対応するJV-Data仕様書のフィールドを特定
   - 「初期値」列の値を`JV_Data_Initial_Value`列に記録

### 2.4 JV_Data_Repeat_Count列の補完

1. **JVData_Specifications_format.csvの確認**:
   - `materials/JVData_Specifications_format.csv`を開き、各フィールドの「繰返」列を確認
   - 繰返しフィールドの場合は繰返し回数を記録（例: `3`）
   - 繰返しフィールドでない場合は空欄または`1`と記載

2. **マッピングファイルへの反映**:
   - `jv_data_mapping.csv`の各行に対応するJV-Data仕様書のフィールドを特定
   - 「繰返」列の値を`JV_Data_Repeat_Count`列に記録

### 2.5 Mapping_Status列の補完

1. **マッピング状態の判定**:
   - 各フィールドのマッピング状態を以下の基準で判定：
     - **Mapped**: JV-Dataフィールドがデータベースフィールドに直接マッピングされている
     - **Not Mapped**: JV-Dataフィールドがデータベースにマッピングされていない（不要・未使用）
     - **Redundant**: JV-Dataフィールドが冗長化フィールドとしてデータベースに保持されている
     - **Derived**: JV-Dataフィールドから計算・導出されたデータベースフィールド

2. **マッピングファイルへの反映**:
   - `jv_data_mapping.csv`の各行に対応するマッピング状態を`Mapping_Status`列に記録
   - **Not Mapped**の場合は、`Description/Notes`列に設計意図（不要・未使用・将来対応）を明記

---

## 3. JV-Data構造体との完全対応確認手順

### 3.1 確認対象構造体

以下の構造体について、JV-Data仕様書の全フィールドと`jv_data_mapping.csv`の対応を確認する：

| 構造体 | JV-Data構造体名 | フィールド数 | 対応テーブル | 優先度 |
| ------ | ---------------- | ------------ | ------------ | ------- |
| 馬毎レース情報 | `JV_SE_RACE_UMA` | 69 | `race_entries` | 最優先 |
| レース詳細 | `JV_RA_RACE` | 60 | `races` | 高優先度 |
| 競走馬マスタ | `JV_UM_UMA` | 63 | `horses` | 高優先度 |

### 3.2 確認手順

1. **JV-Data仕様書の確認**:
   - `materials/JVData_Specifications_format.csv`を開き、対象構造体の全フィールドを確認
   - 各フィールドの以下の項目を確認：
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

4. **不足フィールドの追加**:
   - 不足しているフィールドを`jv_data_mapping.csv`に追加
   - 各列を適切に記入
   - `JV_Data_Struct_Field`列に、`JVData_Struct.cs`の実際のフィールド名を記録

5. **検証**:
   - 全フィールドの対応確認を実施
   - マッピング漏れがないことを確認
   - データ型の整合性を確認

---

## 4. 実装時の注意事項

1. **既存データのバックアップ**:
   - `jv_data_mapping.csv`を更新する前に、必ずバックアップを取得する

2. **段階的な更新**:
   - 一度に全フィールドを更新するのではなく、構造体ごとに段階的に更新することを推奨
   - 最優先構造体（`JV_SE_RACE_UMA`）から開始

3. **検証の実施**:
   - 各構造体の更新完了後、必ず検証を実施する
   - マッピング漏れやデータ型の不整合がないことを確認

4. **ドキュメントの更新**:
   - `jv_data_mapping.csv`の更新に合わせて、関連ドキュメント（`02-naming-conventions.md`, `40-etl-overview.md`）も更新する

---

## 5. 更新状況

### 5.1 完了した更新

以下の構造体の主要フィールドについて、`jv_data_mapping.csv`の新しく追加された列の値を補完しました：

1. **JV_RA_RACE（レース詳細）構造体**:
   - 主要フィールド（`date`, `course_cd`, `round_number`, `day_number`, `race_number`, `weekday_cd`, `race_name`, `grade_cd`, `distance`, `track_cd`, `start_time`, `entry_count`, `starter_count`, `weather_cd`, `track_condition_cd`等）の詳細情報を補完
   - 事後情報フィールド（`post_finisher_count`, `post_lap_time`, `post_first_3f_time`, `post_last_3f_time`, `post_prize_money`, `post_corner_info`等）を追加

2. **JV_SE_RACE_UMA（馬毎レース情報）構造体**:
   - 主要フィールド（`horse_cd`, `bracket_number`, `horse_number`, `horse_name`, `jockey_cd`, `trainer_cd`, `owner_cd`等）の詳細情報を補完
   - 事後情報フィールド（`post_finish_order`, `post_final_position`, `post_time`, `post_dead_heat_type`, `post_dead_heat_count`, `post_margin_cd`, `post_position_1c`～`post_position_4c`, `post_prize_money`, `post_last_3f_time`, `post_last_4f_time`, `post_winner_info`等）を追加
   - マイニング情報フィールド（`dm_type`, `dm_time`, `dm_error_plus`, `dm_error_minus`, `dm_rank`, `running_style_type`）を追加

3. **JV_UM_UMA（競走馬マスタ）構造体**:
   - 主要フィールド（`horse_cd`, `horse_name`, `birth_date`, `horse_sex_cd`, `breed_cd`, `coat_color_cd`, `sire_cd`, `dam_cd`, `breeding_num`, `breeder_cd`, `belonging_cd`）の詳細情報を補完

4. **その他のマスタテーブル**:
   - `jockeys`, `trainers`, `owners`, `breeders`, `courses`テーブルの主要フィールドの詳細情報を補完

### 5.2 残作業

1. **JV_UM_UMA構造体の残りのフィールド**:
   - ✅ 3代血統情報（`KETTO3_INFO`配列から取得されるフィールド） - 完了
   - ⚠️ 累計賞金情報（`RuikeiHonsyoHeiti`, `RuikeiHonsyoSyogai`等） - データベース設計に含まれていないため、必要に応じて追加
   - ⚠️ 着回数統計情報（`ChakuSogo`, `ChakuChuo`, `ChakuKaisuBa`等） - データベース設計に含まれていないため、必要に応じて追加

2. **JV_RA_RACE構造体の残りのフィールド**:
   - ✅ 変更前情報（`GradeCDBefore`, `KyoriBefore`, `TrackCDBefore`, `CourseKubunCDBefore`, `HassoTimeBefore`等） - 完了
   - ✅ 重賞情報（`TokuNum`, `Nkai`から生成される`graded_race_info`） - 完了

3. **その他の構造体**:
   - ✅ `JV_HC_HANRO/JV_WC_WOOD`（調教記録）構造体の詳細情報 - 完了
   - ✅ `JV_H1_HYOSU_ZENKAKE`（票数情報）構造体の詳細情報 - 完了
   - ✅ `JV_JC_INFO`（騎手変更情報）構造体の詳細情報 - 完了
   - 対象外: `JV_WF_INFO`（WIN5結果情報）— 分析範囲外のため取得しない

4. **マスタテーブル**:
   - ✅ `jockeys`テーブル（`JV_KS_KISYU`構造体） - 完了
   - ✅ `trainers`テーブル（`JV_CH_CHOKYOSI`構造体） - 完了
   - ✅ `owners`テーブル（`JV_BN_BANUSI`構造体） - 完了
   - ✅ `breeders`テーブル（`JV_BR_BREEDER`構造体） - 完了
   - ✅ `courses`テーブル（`JV_CS_COURSE`構造体） - 完了

---

## 6. 参考資料

- [02-naming-conventions.md](02-naming-conventions.md): 命名規則とJV-Dataマッピングルール
- [40-etl-overview.md](40-etl-overview.md): ETL戦略とJV-Data仕様書との詳細対応
- `materials/JVData_Specifications_format.csv`: JV-Data仕様書（詳細仕様）
- `materials/JVData_Struct.cs`: JV-Data構造体のC#定義
