# 容量計画と運用

システムの非機能要件、容量計画、パーティショニング戦略、実装優先順位、リスク管理、運用手順を定義する。Synology NAS上のDocker環境での運用を前提とする。

---

## 目次

1. [非機能要件](#1-非機能要件)
2. [容量計画](#2-容量計画)
3. [パーティショニング戦略](#3-パーティショニング戦略)
4. [実装の優先順位](#4-実装の優先順位)
5. [リスク管理](#5-リスク管理)
6. [データ型の推奨](#6-データ型の推奨)
7. [初期構築計画](#7-初期構築計画)
8. [設計の要点まとめ](#8-設計の要点まとめ)
9. [セキュリティとアクセス制御](#9-セキュリティとアクセス制御)
10. [監視とメトリクス](#10-監視とメトリクス)
11. [運用手順詳細](#11-運用手順詳細)
12. [スキーマ変更のマイグレーション手順](#12-スキーマ変更のマイグレーション手順)

---

## 1. 非機能要件

| 項目 | 設定値 / 方針 | 理由・対策 |
|---|---|---|
| **対象DB** | **PostgreSQL 18** (Docker) | Synology Container Managerで運用。最新機能を活用しつつ、Dockerによるポータビリティを確保する |
| **想定同時接続数** | **最大 100** | アプリの並列接続を考慮しても、PostgreSQLデフォルトの100で十分。アプリ側のコネクションリークには注意が必要 |
| **レスポンス目標** | 出馬表取得: **1.0秒以内**、更新処理: **0.5秒以内** | レース10分前の利用時、バックグラウンドで「オッズ更新（書き込み）」が走っていても、予想画面の「出馬表（読み込み）」がブロックされないことが重要（MVCCで実現可能） |
| **ハードウェア資源** | メモリ: **1GB～2GB** 割り当て | NASは他のタスクも動くため、Dockerコンテナへのメモリ割り当て制限（Limit）を設定することを推奨 |
| **バックアップ方針** | **日次ダンプ (pg_dump)** + **WALアーカイブ (Continuous Archiving)** | 特徴量計算が軽い＝「データの再構築が容易」なので、基本は日次ダンプで運用。障害発生直前までの復旧（Point-in-Time Recovery）を可能にするため、WALアーカイブ機能を有効化する |
| **リカバリ要件** | RTO: **1時間以内**、RPO: **直前（数分以内）** | バックアップ（ベースバックアップ）にWALアーカイブを適用することで、障害発生直前まで復旧可能とする |
| **データ永続化** | **Bind Mount** | Dockerコンテナが消えてもデータが残るよう、NASのフォルダをマウントする |
| **オッズ更新頻度** | **最短5分間隔** | I/O負荷とWAL肥大化防止のため、リアルタイム更新（数秒単位）は行わず、スナップショット取得間隔を制限する |

---

## 2. 容量計画

### 2.1 前提条件とパラメータ

| 項目 | 値 | 備考 |
|---|---|---|
| 年間レース数 | **3,500** | JRA年間開催実績に基づく |
| 平均出走頭数 | **14** | |
| 年間出走延べ頭数 | **49,000** | 3,500レース × 14頭 |
| 年間生産頭数 | **8,000** | 新規登録馬数 |
| 運用期間 | **10年** | |
| オッズ時系列頻度 | **500回/レース** | 単勝オッズの時系列変化記録数 |

### 2.2 データサイズ見積もり

全テーブルごとの年間データ量と10年間の累積データ量を以下に示す。インデックス、管理領域、バックアップ冗長化を含めた安全係数として **2.5倍** を適用する。

#### 2.2.1 コアテーブル（レース・出走馬）

| テーブル名 | 年間レコード数 | 1行サイズ(byte) | 年間データ量(MB) | 10年データ量(GB) | 備考 |
|---|---:|---:|---:|---:|---|
| `races` | 3,500 | 1,024 | 3.42 | 0.03 | JSONBデータ含む、年単位パーティション |
| `race_entries` | 50,000 | 512 | 24.41 | 0.24 | 年単位パーティション |
| `race_entries_extra` | 50,000 | 256 | 12.21 | 0.12 | 厩舎コメント等、年単位パーティション |

#### 2.2.2 マスタテーブル

| テーブル名 | 年間レコード数 | 1行サイズ(byte) | 年間データ量(MB) | 10年データ量(GB) | 備考 |
|---|---:|---:|---:|---:|---|
| `horses` | 8,000 | 512 | 3.91 | 0.04 | マスタデータ、累積増加 |
| `jockeys` | 500 | 256 | 0.12 | 0.001 | マスタデータ、累積増加 |
| `trainers` | 200 | 256 | 0.05 | 0.0005 | マスタデータ、累積増加 |
| `owners` | 3,000 | 256 | 0.73 | 0.007 | マスタデータ、累積増加 |
| `breeders` | 2,000 | 256 | 0.49 | 0.005 | マスタデータ、累積増加 |
| `courses` | 100 | 7,200 | 0.69 | 0.007 | コース説明（最大6800バイト）含む |

#### 2.2.3 オッズ・払戻金テーブル

| テーブル名 | 年間レコード数 | 1行サイズ(byte) | 年間データ量(MB) | 10年データ量(GB) | 備考 |
|---|---:|---:|---:|---:|---|
| `odds` | 350,000 | 128 | 42.72 | 0.42 | 各種オッズの最新値 |
| `odds_tansyo_timeseries` | 1,750,000 | 256 | 427.25 | 4.17 | 最も容量を消費、年単位パーティション |
| `payouts` | 350,000 | 128 | 42.72 | 0.42 | 払戻金情報 |
| `ticket_counts` | 350,000 | 128 | 42.72 | 0.42 | 票数情報 |

#### 2.2.4 補助テーブル

| テーブル名 | 年間レコード数 | 1行サイズ(byte) | 年間データ量(MB) | 10年データ量(GB) | 備考 |
|---|---:|---:|---:|---:|---|
| `training_records` | 100,000 | 512 | 48.83 | 0.48 | 出走数の2倍と仮定、年単位パーティション |
| `horses_detail` | 8,000 | 1,024 | 7.81 | 0.08 | 3代血統等の詳細情報 |
| `pedigree_closure` | 50,000 | 64 | 3.05 | 0.03 | 血統閉包テーブル |
| `race_events` | 10,000 | 256 | 2.44 | 0.02 | 騎手変更等のイベント |
| `error_logs` | 10,000 | 512 | 4.88 | 0.05 | エラーログ（90日保持） |
| `audit_logs` | 50,000 | 256 | 12.21 | 0.12 | 監査ログ |

#### 2.2.5 マテリアライズドビュー

| ビュー名 | 年間レコード数 | 1行サイズ(byte) | 年間データ量(MB) | 10年データ量(GB) | 備考 |
|---|---:|---:|---:|---:|---|
| `mv_horse_statistics` | 8,000 | 256 | 1.95 | 0.02 | 馬統計情報（週次更新） |
| `mv_jockey_statistics` | 500 | 256 | 0.12 | 0.001 | 騎手統計情報（週次更新） |
| `mv_trainer_statistics` | 200 | 256 | 0.05 | 0.0005 | 調教師統計情報（週次更新） |
| `mv_owner_statistics` | 3,000 | 256 | 0.73 | 0.007 | 馬主統計情報（週次更新） |
| `mv_breeder_statistics` | 2,000 | 256 | 0.49 | 0.005 | 生産者統計情報（週次更新） |

### 2.3 総容量見積もり

**純粋データ合計 (10年)**:

| カテゴリ | 10年データ量(GB) | 割合 |
|---|---:|---:|
| コアテーブル | 0.39 | 7.8% |
| マスタテーブル | 0.06 | 1.2% |
| オッズ・払戻金 | 5.43 | 108.6% |
| 補助テーブル | 0.78 | 15.6% |
| マテリアライズドビュー | 0.04 | 0.8% |
| **合計** | **約 6.7 GB** | **100%** |

**インデックス・管理オーバーヘッド込み (x2.5)**: **約 16.8 GB**

**注**: オッズ・払戻金テーブルが全体の約80%を占める。特に`odds_tansyo_timeseries`が最大の容量を消費する。

### 2.4 分析

1. **全体規模**:
    * 10年運用時の純粋データ合計: **約 6.7 GB**
    * インデックス・管理オーバーヘッド込み: **約 16.8 GB**
    * Synology NASのストレージ容量（通常数TB）に対しては極めて軽微であり、ディスク容量の心配は不要

2. **ボトルネック候補**:
    * `odds_tansyo_timeseries` が全体の約80%を占める（10年で約4.17 GB）
    * このテーブルへの検索（時系列分析）がパフォーマンスの要となるため、パーティショニングが有効
    * **書き込み負荷**: オッズ更新頻度を「最短5分」に制限することで、I/OボトルネックとWAL肥大化を回避する

3. **テーブル別の容量分析**:
    * **大規模テーブル（1GB以上）**: `odds_tansyo_timeseries` のみ
    * **中規模テーブル（0.1GB以上1GB未満）**: `race_entries`, `training_records`, `odds`, `payouts`, `ticket_counts`
    * **小規模テーブル（0.1GB未満）**: その他のテーブル（マスタテーブル、補助テーブル等）

4. **容量増加の見通し**:
    * 年間データ量: 約0.67 GB/年
    * 10年後の総容量: 約16.8 GB（インデックス・管理オーバーヘッド込み）
    * 20年後の総容量: 約33.6 GB（インデックス・管理オーバーヘッド込み）
    * 容量圧迫の懸念はほぼないため、データ削除やアーカイブは不要

---

## 3. パーティショニング戦略

### 3.1 推奨構成

| テーブル | パーティション単位 | 理由 |
|---|---|---|
| `races` | 年 (Yearly) | 検索の基本単位が「年」であるため |
| `race_entries` | 年 (Yearly) | `races` と合わせることでJOIN効率を維持 |
| `odds_tansyo_timeseries` | **年 (Yearly)** | レコード数が多いため必須。インデックスサイズ抑制効果が高い |
| `training_records` | 年 (Yearly) | 時系列分析用 |

**パーティション数上限のガイドライン**:

* **推奨上限**: 50パーティション以下
* **理由**: パーティション数が増加すると、プランニングオーバーヘッドが増大する
* **対策**:
  * `enable_partition_pruning = on`を設定（PostgreSQL 18ではデフォルト）
  * 10年運用時は10パーティション程度のため、問題なし
  * 20年運用時は20パーティション程度のため、問題なし

### 3.2 アーカイブポリシー

* **ホットデータ (直近3年)**: NAS上のSSDキャッシュまたはSSDボリューム推奨（もしあれば）。HDDでも十分な性能が出る可能性が高い
* **コールドデータ (4年以上前)**:
  * 同一データベース内に保持し続ける
  * 容量圧迫の懸念はほぼないため、S3等への退避や削除は不要

### 3.3 データ削除ポリシー

**方針**: 10年を超えるデータは基本的に保持するが、必要に応じてアーカイブまたは削除を検討する。

* **10年以内のデータ**: 保持（分析・予測に必要）
* **10年超のデータ**:
  * 基本方針: 保持（容量に余裕があるため）
  * オプション: 古いパーティションを削除またはアーカイブ（容量圧迫時のみ）
* **削除手順**:
  * `pg_partman`の`retention`設定により、10年超のパーティションを自動削除可能
  * 削除前にバックアップを取得することを推奨

```sql
-- 10年超のパーティション削除設定（オプション）
UPDATE partman.part_config
SET retention = '10 years',
    retention_keep_table = false,
    retention_keep_index = false
WHERE parent_table IN ('public.race_entries', 'public.races', 'public.odds_tansyo_timeseries');
```

### 3.4 パーティション外部キー制約の検証

PostgreSQL 18では、パーティションテーブルに対する外部キー制約が完全サポートされている。

**検証事項**:

* **制約の動作**: パーティションテーブル（`race_entries`等）からマスタテーブル（`horses`, `jockeys`等）への外部キー制約は正常に動作する
* **制限事項**:
  * パーティションテーブル間の外部キー制約は、同一パーティションキーを持つ場合のみ可能
  * 例: `race_entries` → `races` の外部キー制約は可能（両方とも`date`/`race_date`をパーティションキーとして使用）
* **パフォーマンス影響**: 外部キー制約の検証は、パーティションプルーニング後に各パーティションで実行されるため、パフォーマンスへの影響は最小限

**推奨設定**:

```sql
-- パーティションテーブルへの外部キー制約設定例
ALTER TABLE race_entries 
ADD CONSTRAINT fk_race_entries_race_id 
FOREIGN KEY (race_id) REFERENCES races(race_id);

-- パーティションキーを含む外部キー制約（PostgreSQL 18でサポート）
-- 注意: パーティションキー（race_date）を含む外部キー制約は設定しない
-- 理由: races.dateとrace_entries.race_dateは冗長化フィールドのため、同期トリガーで管理
```

### 3.5 自動化運用 (Automation)

パーティションの作成・管理は手動で行わず、自動化ツールを導入する。

* **ツール**: `pg_partman` (PostgreSQL拡張) を採用
* **設定**:
  * **先行作成**: 常に未来のパーティション（例: 翌年分）を事前に作成しておく
  * **定期実行**: スケジューラ（cron等）で `run_maintenance()` を定期実行し、新規パーティション作成を自動化する

### 3.6 パーティション管理の詳細化

**自動作成タイミング**:

| テーブル | 作成タイミング | 先行作成数 | 理由 |
|:---|:---|:---|:---|
| `races` | 毎年1月1日 | 2年分 | 新年度開始前に翌年分を準備 |
| `race_entries` | 毎年1月1日 | 2年分 | `races`と同期 |
| `odds_tansyo_timeseries` | 毎年1月1日 | 2年分 | 大量データのため事前準備 |
| `training_records` | 毎年1月1日 | 2年分 | 時系列データのため事前準備 |

**自動削除タイミング**:

| テーブル | 保持期間 | 削除タイミング | 削除方法 |
|:---|:---|:---|:---|
| `races` | 10年 | 10年経過後 | `pg_partman`の`retention`設定で自動削除 |
| `race_entries` | 10年 | 10年経過後 | 同上 |
| `odds_tansyo_timeseries` | 10年 | 10年経過後 | 同上 |
| `training_records` | 10年 | 10年経過後 | 同上 |

**パーティション保持期間の設定**:

```sql
-- 全パーティションテーブルの保持期間を10年に設定
UPDATE partman.part_config
SET retention = '10 years',
    retention_keep_table = false,
    retention_keep_index = false
WHERE parent_table IN (
    'public.races',
    'public.race_entries',
    'public.odds_tansyo_timeseries',
    'public.training_records'
);
```

**パーティション作成・削除の監視**:

```sql
-- パーティション作成・削除のログ記録
CREATE TABLE partition_maintenance_log (
    id SERIAL PRIMARY KEY,
    parent_table VARCHAR(100) NOT NULL,
    operation VARCHAR(20) NOT NULL,  -- 'CREATE', 'DROP'
    partition_name VARCHAR(100),
    partition_start DATE,
    partition_end DATE,
    executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    executed_by VARCHAR(50) DEFAULT 'pg_partman'
);

-- パーティション作成・削除時のログ記録トリガー
CREATE OR REPLACE FUNCTION log_partition_maintenance()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO partition_maintenance_log (
        parent_table,
        operation,
        partition_name,
        partition_start,
        partition_end
    ) VALUES (
        TG_TABLE_NAME,
        TG_OP,
        NEW.partition_tablename,
        NEW.partition_start,
        NEW.partition_end
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
```

**パーティション管理の定期確認**:

```sql
-- パーティション数の確認（上限50パーティションを監視）
SELECT 
    parent_table,
    COUNT(*) AS partition_count,
    MIN(partition_start) AS oldest_partition,
    MAX(partition_end) AS newest_partition
FROM partman.show_partitions('public.races')
GROUP BY parent_table;

-- パーティションサイズの確認
SELECT 
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
FROM pg_tables
WHERE schemaname = 'public'
  AND tablename LIKE 'races_%'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
```

#### pg_partmanのインストール

**Docker環境でのインストール**:

```bash
# PostgreSQL 18のDockerイメージにpg_partmanをインストール
docker exec -it postgres_container psql -U postgres -d jravan -c "CREATE EXTENSION IF NOT EXISTS pg_partman;"

# カスタムDockerイメージを作成（推奨）
# Dockerfile
FROM postgres:18
RUN apt-get update && apt-get install -y postgresql-18-partman
```

#### 各テーブルの設定例

##### racesテーブル（パーティションキー: `date`）

```sql
SELECT partman.create_parent(
    p_parent_table => 'public.races',
    p_control => 'date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);
```

##### race_entriesテーブル（パーティションキー: `race_date`）

```sql
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);
```

##### odds_tansyo_timeseriesテーブル（パーティションキー: `race_date`）

**注意**: 時系列データの特性を考慮し、月単位パーティションの採用も検討可能。

* **年単位パーティション**: データ量が少ない場合に適している
* **月単位パーティション**: データ量が多い場合（年間100万レコード超）に適している

```sql
-- 年単位パーティション（推奨: データ量が少ない場合）
SELECT partman.create_parent(
    p_parent_table => 'public.odds_tansyo_timeseries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- 月単位パーティション（オプション: データ量が多い場合）
-- SELECT partman.create_parent(
--     p_parent_table => 'public.odds_tansyo_timeseries',
--     p_control => 'race_date',
--     p_type => 'range',
--     p_interval => '1 month',
--     p_premake => 2,
--     p_start_partition => '2020-01-01'::date,
--     p_jobmon => true
-- );
```

##### training_recordsテーブル（パーティションキー: `training_date`）

```sql
SELECT partman.create_parent(
    p_parent_table => 'public.training_records',
    p_control => 'training_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);
```

#### メンテナンス手順

##### 定期実行の設定（cron）

```bash
# Synology NASのタスクスケジューラで設定
# 毎日午前2時に実行
0 2 * * * docker exec postgres_container psql -U postgres -d jravan -c "SELECT partman.run_maintenance();"
```

**PostgreSQL内でのスケジューリング（pg_cron拡張を使用）**:

```sql
CREATE EXTENSION IF NOT EXISTS pg_cron;

SELECT cron.schedule(
    'partman-maintenance',
    '0 2 * * *',
    $$SELECT partman.run_maintenance()$$
);
```

##### パーティション作成確認

```sql
SELECT 
    parent_table,
    partition_tablename,
    partition_start,
    partition_end
FROM partman.show_partitions('public.races')
ORDER BY partition_start;
```

##### 古いパーティションの削除

```sql
-- 10年以上前のパーティションを削除
SELECT partman.drop_partition(
    p_parent_table => 'public.race_entries',
    p_retention => '10 years',
    p_keep_table => false
);

-- 自動削除の設定
UPDATE partman.part_config
SET retention = '10 years',
    retention_keep_table = false,
    retention_keep_index = false
WHERE parent_table = 'public.race_entries';
```

---

## 4. 実装の優先順位

### フェーズ0: 初期データ構築 (Initial Setup)

1. **過去データの初期ロード (Historical Data Load)**
    * **対象期間**: 過去5年分
    * **見積もり工数**: 数日 ～ 数週間
    * **リスク要因**: JV-Data APIのダウンロード制限、サーバー処理負荷
    * **対策**: 年次単位での分割ダウンロードとインポート、エラー時の再開（Resume）機能の確保

### フェーズ1: コアテーブル（必須・パーティショニング導入）

* **見積もり工数**: 1週間 ～ 2週間
* **内容**:
    1. `races` - レース情報（年単位パーティショニング）
    2. `horses` - 馬情報
    3. `jockeys` - 騎手情報
    4. `trainers` - 調教師情報
    5. `race_entries` - 出走馬情報（年単位パーティショニング）
    6. `race_entries_extra` - 出走馬追加情報（厩舎コメント）

### フェーズ2: オッズ・払戻金・血統分析

* **見積もり工数**: 1週間 ～ 2週間
* **内容**:
    1. `odds` - オッズ情報（最新値）
    2. `odds_tansyo_timeseries` - 単勝オッズ時系列データ（年単位パーティショニング）
    3. `payouts` - 払戻金情報
    4. `ticket_counts` - 票数情報
    5. `pedigree_closure` - 血統閉包テーブル（3代以上・クロス判定用）

### フェーズ3: 追加テーブル

* **見積もり工数**: 3日 ～ 1週間
* **内容**:
    1. `training_records` - 調教記録（前走データ取得に有用）

### フェーズ4: インデックスの最適化

* **見積もり工数**: 2日 ～ 3日
* **内容**:
  * 必須インデックスの作成
  * 推奨インデックスの追加

### フェーズ5: VIEWの作成

* **見積もり工数**: 1週間
* **内容**:
    1. `v_race_entries_full` - 出走馬情報 + 追加情報結合VIEW
    2. `v_horse_previous_races` - 馬の前走データVIEW
    3. `v_jockey_previous_races` - 騎手の前走データVIEW
    4. `v_race_entries_with_history` - 出馬表 + 前5走 統合VIEW
    5. `mv_ml_features` - 機械学習用マテリアライズドVIEW（オプション）
  * パフォーマンステストと調整

### フェーズ6: アーカイブと運用管理

* **見積もり工数**: 2日（初期設定）、以降継続
* **内容**:
  * 古いパーティションのアーカイブ
  * パーティションの自動作成・削除
  * 定期的な整合性チェック

---

## 5. リスク管理

### 5.1 技術的リスク

| リスク項目 | 影響度 | 発生確率 | 対策 |
|---|---|---|---|
| **JV-Data仕様変更** | 高 | 低 | JV-Link APIの変更情報を定期確認。マッピング層（`jv_data_mapping.csv`）による抽象化で影響範囲を局所化 |
| **データ量増大による遅延** | 中 | 中 | パーティショニングの適用。`odds_tansyo_timeseries`のデータ保持期間見直し。定期的なインデックス再構築 |
| **Dockerリソース不足** | 中 | 中 | Synology NASのメモリ増設検討。Dockerコンテナのリソース制限設定。不要なコンテナの停止 |
| **初期ロードの長時間化** | 中 | 高 | 分割ダウンロードとレジューム機能の実装。不要な過去データのロード除外 |

### 5.2 ビジネスリスク

| リスク項目 | ビジネス影響度 | 発生確率 | ビジネスへの影響 | 対策 |
|---|---|---|---|---|
| **データ損失** | **高** | 低 | 予測精度の低下、ユーザー信頼失墜 | 日次バックアップ + WALアーカイブ。データ整合性チェックの定期実行 |
| **システムダウンタイム** | **高** | 中 | サービス停止、収益機会の損失 | 高可用性構成の検討。監視とアラートの実装 |
| **データ不整合** | **高** | 中 | 予測結果の信頼性低下 | データ品質メトリクスの定期監視。ETL処理でのバリデーション強化 |
| **JV-Data API利用制限・料金変更** | **中** | 中 | データ取得困難、サービス継続性への影響 | 複数のデータソースの検討。キャッシュ戦略の最適化 |

### 5.3 ビジネス継続性計画（BCP）

**目標**:

* **RTO (Recovery Time Objective)**: 1時間以内
* **RPO (Recovery Point Objective)**: 数分以内（直前のデータまで復旧可能）

**実現方法**:

1. **バックアップ戦略**: 日次ダンプ + WALアーカイブ
2. **監視とアラート**: システム異常の即座の検知
3. **リカバリ手順**: ドキュメント化と定期的な訓練

**テスト計画**:

* 四半期ごとにリカバリ手順のテストを実施
* バックアップファイルの整合性確認を月次で実施

---

## 6. データ型の推奨

### 6.1 文字列

| 用途 | 推奨サイズ | 例 |
|-----|----------|-----|
| レースID | `VARCHAR(12)` | `202606010801`（netkeiba互換形式） |
| 血統登録番号 | `VARCHAR(10)` | 10桁の番号 |
| 騎手・調教師コード | `VARCHAR(5)` | 5桁のコード |
| 馬主コード | `VARCHAR(6)` | 6桁のコード |
| 人名（漢字） | `VARCHAR(34)` | JV-Data仕様に準拠 |
| レース名 | `VARCHAR(200)` | 長いレース名に対応 |

### 6.2 数値

* **整数**: `INTEGER`（例: 距離、頭数、順位）
* **小数**: `DECIMAL(精度, スケール)`（例: オッズ、タイム）
* **大きな整数**: `BIGINT`（例: 票数、賞金）

### 6.3 日付・時刻

* **日付のみ**: `DATE`（例: レース日付、生年月日）
* **日時**: `TIMESTAMP`（例: 作成日時、更新日時、発表時刻）

**時刻フィールドの設計方針**:

| フィールド | 型 | 理由 |
|-----------|-----|------|
| `start_time` | `VARCHAR(4)` | JV-Data元データ保持、変換ロスを回避 |
| `announcement_timestamp` | `TIMESTAMP` | 時系列クエリの効率化、範囲検索の最適化 |

### 6.4 JSON

* **PostgreSQL**: `JSONB`型を**必須**として使用（インデックスとクエリの最適化が可能）
* **その他のDB**: `TEXT`型でJSON文字列として保存し、アプリケーションでパース

---

## 7. 初期構築計画

本プロジェクトは**完全に新規構築**を前提とする。

### 7.1 新規データベースの作成

```sql
-- 1. データベースの作成
CREATE DATABASE jravan
    WITH ENCODING 'UTF8'
    LC_COLLATE = 'ja_JP.UTF-8'
    LC_CTYPE = 'ja_JP.UTF-8'
    TEMPLATE template0;

-- 2. 接続
\c jravan

-- 3. 拡張機能のインストール
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS "pg_partman";
CREATE EXTENSION IF NOT EXISTS "pg_cron";
```

### 7.2 スキーマの作成手順

#### ステップ1: マスターテーブルの作成

```sql
-- 1. コースマスター
CREATE TABLE courses (...);

-- 2. 馬マスター
CREATE TABLE horses (...);

-- 3. 騎手マスター
CREATE TABLE jockeys (...);

-- 4. 調教師マスター
CREATE TABLE trainers (...);

-- 5. その他のマスター
CREATE TABLE breeders (...);
CREATE TABLE owners (...);
CREATE TABLE code_masters (...);
```

マスターテーブルはパーティショニング不要。ゴーストレコードパターンを採用し、外部キー制約を設定する。

#### ステップ2: レース系テーブルの作成（パーティショニング対応）

```sql
-- 1. racesテーブル
CREATE TABLE races (
    ...
    date DATE NOT NULL,
    ...
) PARTITION BY RANGE (date);

-- 2. race_entriesテーブル
CREATE TABLE race_entries (
    ...
    race_date DATE NOT NULL,
    ...
) PARTITION BY RANGE (race_date);

-- 3. odds_tansyo_timeseriesテーブル
CREATE TABLE odds_tansyo_timeseries (
    ...
    race_date DATE NOT NULL,
    ...
) PARTITION BY RANGE (race_date);

-- 4. training_recordsテーブル
CREATE TABLE training_records (
    ...
    training_date DATE NOT NULL,
    ...
) PARTITION BY RANGE (training_date);
```

#### ステップ3: pg_partmanの設定

```sql
-- races
SELECT partman.create_parent(
    p_parent_table => 'public.races',
    p_control => 'date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- race_entries
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- odds_tansyo_timeseries
SELECT partman.create_parent(
    p_parent_table => 'public.odds_tansyo_timeseries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- training_records
SELECT partman.create_parent(
    p_parent_table => 'public.training_records',
    p_control => 'training_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);
```

#### ステップ4: インデックスの作成

```sql
-- 馬の前走データ取得用
CREATE INDEX idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);

-- 騎手の前走データ取得用
CREATE INDEX idx_race_entries_jockey_date ON race_entries(jockey_cd, race_date DESC);

-- 調教師の前走データ取得用
CREATE INDEX idx_race_entries_trainer_date ON race_entries(trainer_cd, race_date DESC);

-- 馬主の前走データ取得用
CREATE INDEX idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);
```

#### ステップ5: 外部キー制約の設定

```sql
ALTER TABLE race_entries
ADD CONSTRAINT fk_race_entries_horse
FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd);

ALTER TABLE race_entries
ADD CONSTRAINT fk_race_entries_jockey
FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd);
```

### 7.3 バックアップからの復元（オプション）

```bash
# 1. データベースを空の状態にする
docker exec -it postgres_container psql -U postgres -d jravan -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

# 2. バックアップファイルから復元
gunzip -c jravan_backup_20260101.sql.gz | docker exec -i postgres_container psql -U postgres -d jravan

# 3. 復元後の確認
docker exec -it postgres_container psql -U postgres -d jravan -c "
    SELECT 
        schemaname,
        tablename,
        pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
    FROM pg_tables
    WHERE schemaname = 'public'
    ORDER BY tablename;
"
```

### 7.4 データ検証手順

#### 整合性チェック

```sql
-- 1. race_entries.race_dateとraces.dateの整合性
SELECT 
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.date;

-- 2. 外部キー制約の整合性
SELECT 
    COUNT(*) AS orphan_count
FROM race_entries re
LEFT JOIN horses h ON re.horse_cd = h.horse_cd
WHERE h.horse_cd IS NULL;

-- 3. 重複チェック
SELECT 
    race_id,
    horse_number,
    COUNT(*) AS duplicate_count
FROM race_entries
GROUP BY race_id, horse_number
HAVING COUNT(*) > 1;
```

#### パフォーマンステスト

```sql
-- 1. 出馬表取得のテスト
EXPLAIN ANALYZE
SELECT * FROM race_entries
WHERE race_id = '202606010801'
ORDER BY horse_number;

-- 2. 馬の前走データ取得のテスト
EXPLAIN ANALYZE
SELECT * FROM race_entries
WHERE horse_cd = '1234567890'
  AND race_date < '2026-01-25'
ORDER BY race_date DESC
LIMIT 5;
```

**期待される結果**:

* インデックススキャンが使用されていること
* 実行時間が1秒以内であること（出馬表取得）
* パーティションプルーニングが効いていること（前走データ取得）

---

## 8. 設計の要点まとめ

### 設計原則

1. **出馬表中心**: `race_entries`を中心とした設計
2. **適度な正規化**: マスターデータは正規化、頻繁にアクセスするデータは冗長化
3. **統合方針**: 関連するJV-Data構造体を既存テーブルに統合（9構造体を統合）
4. **時系列データ**: 単勝オッズのみ時系列データとして管理
5. **パフォーマンス重視**: インデックス戦略と冗長化で高速化
6. **事前・事後情報の明確な区別**: レース前の情報とレース後の情報を明確に分類
7. **血統データの最適化**: 2代血統を非正規化してJOINなしで高速取得
8. **機械学習向け数値型フィールド**: タイム・着差を数値型で保持し、特徴量として即利用可能
9. **国際的な命名規則**: JV-Dataのローマ字読みを英語名に統一し、可読性向上

### 血統設計の改善ポイント

| 改善項目 | 効果 |
|---------|------|
| `sire_cd`, `dam_cd`で`horse_cd`を直接参照 | インデックスが`horse_cd`系のみで統一 |
| 馬名を非正規化（`sire_name`等） | 血統取得時のJOINが完全に不要 |
| 2代血統を`horses`テーブルに保持 | 出馬表+血統の取得が1回のJOINで完結 |
| 3代血統は`horses_detail`に分離 | 通常のクエリを軽量化、必要時のみ取得 |

### 推奨構成の特徴

* **コアテーブル**: 6テーブル（races, horses, jockeys, trainers, race_entries, race_entries_extra）
* **オッズ・払戻金テーブル**: 4テーブル（odds, odds_tansyo_timeseries, payouts, ticket_counts）
* **追加テーブル**: 5テーブル（breeders, owners, code_masters, horses_detail, training_records）
* **統計マテリアライズドビュー**: 5ビュー
* **結合VIEW**: 多数
* **グラフ分析VIEW**: 4ビュー

---

## 9. セキュリティとアクセス制御

### 9.1 ユーザーとロール設計

最小権限の原則に基づき、以下のロールを定義する。

| ロール名 | 権限 | 用途 |
| :--- | :--- | :--- |
| **db_owner** | 全権限 (DDL, DML, DCL) | スキーマ変更、管理者用 |
| **etl_user** | 読み書き (SELECT, INSERT, UPDATE, DELETE, TRUNCATE) | ETLプロセス、バッチ処理用 |
| **app_user** | 読み取り専用 (SELECT), ログ書き込み (INSERT on logs) | アプリケーション、APIサーバー用 |
| **analyst** | 読み取り専用 (SELECT) | データ分析、アドホッククエリ用 |

```sql
CREATE ROLE etl_user WITH LOGIN PASSWORD 'secure_password';
GRANT CONNECT ON DATABASE jravan TO etl_user;
GRANT USAGE ON SCHEMA public TO etl_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO etl_user;
```

### 9.2 行レベルセキュリティ (RLS)

現状の要件では、テナント分離などの要件がないため、RLSは**適用しない**。将来的に「ユーザーごとの予測履歴」等を管理する場合は導入を検討する。

---

## 10. 監視とメトリクス

### 10.1 監視メトリクス

| カテゴリ | メトリクス | 閾値 (Alert) | 対応 |
| :--- | :--- | :--- | :--- |
| **リソース** | CPU使用率 | > 80% (5分継続) | クエリチューニング、プロセス確認 |
| | メモリ使用率 | > 90% | メモリ割り当て増加、リーク調査 |
| | ディスク使用率 | > 85% | 不要ファイル削除、容量拡張 |
| **DB性能** | アクティブ接続数 | > 80 | アプリ側接続プール設定見直し |
| | デッドロック回数 | > 1回/時 | トランザクション順序見直し |
| | 長時間クエリ | > 30秒 | クエリ最適化、インデックス追加 |
| **ETL** | エラーログ件数 | > 0件 (ERROR以上) | ログ確認、データ修正 |
| | 遅延 (Lag) | > 1時間 (レース終了後) | プロセス再起動 |

---

## 11. 運用手順詳細

### 11.1 バックアップ手順 (Backup)

Synology NAS上のタスクスケジューラにて実行する。

```bash
#!/bin/bash
BACKUP_DIR="/volume1/docker/postgres/backups"
FILENAME="jravan_backup_$(date +%Y%m%d).sql.gz"

# 1. pg_dump実行
docker exec postgres_container pg_dump -U postgres jravan | gzip > "$BACKUP_DIR/$FILENAME"

# 2. 古いバックアップの削除 (30日経過分)
find "$BACKUP_DIR" -name "jravan_backup_*.sql.gz" -mtime +30 -delete
```

### 11.2 リカバリ手順 (Recovery)

障害発生時の復旧フローである。

1. **サービス停止**: アプリケーションおよびETLプロセスを停止
2. **DB初期化**: データディレクトリをクリーンアップ（必要であれば）
3. **リストア**:

    ```bash
    gunzip -c jravan_backup_20260101.sql.gz | docker exec -i postgres_container psql -U postgres jravan
    ```

4. **WAL適用 (PITR)**: `restore_command` を設定し、障害直前までのWALを適用（アーカイブ運用している場合）
5. **サービス再開**: 動作確認後、アプリを再開

### 11.3 インデックスメンテナンス

データ更新が激しいテーブル（`odds`等）はインデックス肥大化が発生しやすいため、定期的に再構築を行う。

* **REINDEX**: 月次メンテナンスウィンドウ等で実行（ロックがかかるため注意）
* **VACUUM FULL**: 基本的には自動VACUUMに任せるが、著しい肥大化時は手動実行

---

## 12. スキーマ変更のマイグレーション手順

スキーマ変更時のマイグレーション手順とロールバック手順を定義する。データ損失を防ぎ、安全にスキーマ変更を実施するための手順である。

### 12.1 マイグレーション前の準備

**必須作業**:

1. **バックアップの取得**:

   ```bash
   # マイグレーション前のバックアップ
   docker exec postgres_container pg_dump -U postgres jravan | gzip > backup_before_migration_$(date +%Y%m%d_%H%M%S).sql.gz
   ```

2. **現行スキーマの記録**:

   ```sql
   -- 現行スキーマのエクスポート
   pg_dump -U postgres -d jravan --schema-only > schema_before_migration_$(date +%Y%m%d).sql
   ```

3. **影響範囲の確認**:
   * 変更対象テーブルのレコード数を確認
   * 依存するVIEW、トリガー、関数を確認
   * アプリケーション側の影響範囲を確認

### 12.2 マイグレーション手順

**基本フロー**:

1. **トランザクション開始**
2. **スキーマ変更の実行**
3. **データ整合性の確認**
4. **コミット（成功時）またはロールバック（失敗時）**

**具体例: カラム追加**:

```sql
BEGIN;

-- 1. カラム追加
ALTER TABLE race_entries
ADD COLUMN new_field VARCHAR(50);

-- 2. デフォルト値の設定（既存レコード用）
UPDATE race_entries
SET new_field = 'default_value'
WHERE new_field IS NULL;

-- 3. NOT NULL制約の追加（必要に応じて）
ALTER TABLE race_entries
ALTER COLUMN new_field SET NOT NULL;

-- 4. インデックスの追加（必要に応じて）
CREATE INDEX idx_race_entries_new_field ON race_entries(new_field);

-- 5. 整合性チェック
DO $$
DECLARE
    null_count INTEGER;
BEGIN
    SELECT COUNT(*) INTO null_count
    FROM race_entries
    WHERE new_field IS NULL;
    
    IF null_count > 0 THEN
        RAISE EXCEPTION 'Integrity check failed: % NULL values found', null_count;
    END IF;
END $$;

COMMIT;
```

**具体例: カラム削除**:

```sql
BEGIN;

-- 1. 依存関係の確認
SELECT 
    table_name,
    column_name
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'race_entries'
  AND column_name = 'old_field';

-- 2. 依存するVIEW、関数の削除または修正
DROP VIEW IF EXISTS v_depends_on_old_field;

-- 3. カラム削除
ALTER TABLE race_entries
DROP COLUMN old_field;

COMMIT;
```

**具体例: テーブル名変更**:

```sql
BEGIN;

-- 1. 依存関係の確認
SELECT 
    dependent_ns.nspname AS dependent_schema,
    dependent_view.relname AS dependent_view,
    source_ns.nspname AS source_schema,
    source_table.relname AS source_table
FROM pg_depend
JOIN pg_rewrite ON pg_depend.objid = pg_rewrite.oid
JOIN pg_class AS dependent_view ON pg_rewrite.ev_class = dependent_view.oid
JOIN pg_class AS source_table ON pg_depend.refobjid = source_table.oid
JOIN pg_namespace dependent_ns ON dependent_view.relnamespace = dependent_ns.oid
JOIN pg_namespace source_ns ON source_table.relnamespace = source_ns.oid
WHERE source_table.relname = 'old_table_name';

-- 2. テーブル名変更
ALTER TABLE old_table_name RENAME TO new_table_name;

-- 3. 依存するVIEW、関数の更新
CREATE OR REPLACE VIEW v_depends_on_table AS
SELECT * FROM new_table_name;

COMMIT;
```

### 12.3 ロールバック手順

**ロールバック方針**:

1. **トランザクション内でのロールバック**: マイグレーションがトランザクション内で実行されている場合、`ROLLBACK`で元の状態に戻す
2. **バックアップからの復元**: トランザクション外で実行された場合、バックアップから復元

**トランザクション内でのロールバック**:

```sql
-- マイグレーション実行中にエラーが発生した場合
ROLLBACK;

-- 状態確認
SELECT 
    column_name,
    data_type
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name = 'race_entries'
ORDER BY ordinal_position;
```

**バックアップからの復元**:

```bash
# 1. 現在のデータベースをバックアップ（念のため）
docker exec postgres_container pg_dump -U postgres jravan | gzip > backup_before_rollback_$(date +%Y%m%d_%H%M%S).sql.gz

# 2. データベースを空の状態にする
docker exec -it postgres_container psql -U postgres -d jravan -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

# 3. マイグレーション前のバックアップから復元
gunzip -c backup_before_migration_YYYYMMDD_HHMMSS.sql.gz | docker exec -i postgres_container psql -U postgres -d jravan

# 4. 復元後の確認
docker exec -it postgres_container psql -U postgres -d jravan -c "
    SELECT 
        schemaname,
        tablename,
        pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) AS size
    FROM pg_tables
    WHERE schemaname = 'public'
    ORDER BY tablename;
"
```

### 12.4 マイグレーション履歴の記録

**マイグレーション履歴テーブル**:

```sql
CREATE TABLE schema_migrations (
    id SERIAL PRIMARY KEY,
    migration_name VARCHAR(200) NOT NULL,
    migration_type VARCHAR(50) NOT NULL,  -- 'ALTER_TABLE', 'CREATE_TABLE', 'DROP_TABLE', etc.
    target_table VARCHAR(100),
    migration_sql TEXT NOT NULL,
    executed_by VARCHAR(50),
    executed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    rollback_sql TEXT,
    status VARCHAR(20) DEFAULT 'PENDING',  -- 'PENDING', 'SUCCESS', 'FAILED', 'ROLLED_BACK'
    error_message TEXT,
    execution_time_ms INTEGER
);

CREATE INDEX idx_schema_migrations_executed_at ON schema_migrations(executed_at DESC);
CREATE INDEX idx_schema_migrations_status ON schema_migrations(status);
```

**マイグレーション実行の記録**:

```sql
-- マイグレーション実行前
INSERT INTO schema_migrations (
    migration_name,
    migration_type,
    target_table,
    migration_sql,
    executed_by,
    status
) VALUES (
    'add_new_field_to_race_entries',
    'ALTER_TABLE',
    'race_entries',
    'ALTER TABLE race_entries ADD COLUMN new_field VARCHAR(50);',
    'admin',
    'PENDING'
);

-- マイグレーション実行後
UPDATE schema_migrations
SET status = 'SUCCESS',
    execution_time_ms = 150
WHERE migration_name = 'add_new_field_to_race_entries';
```

### 12.5 パーティションテーブルのマイグレーション

パーティションテーブルのマイグレーションは、親テーブルと全パーティションに対して実行する必要がある。

**注意事項**:

1. **親テーブルへの変更**: 親テーブルへの変更は全パーティションに自動的に適用される
2. **パーティション個別の変更**: 特定のパーティションのみ変更する場合は、パーティション名を指定
3. **パーティション作成中の変更**: 新規パーティション作成中は、親テーブルへの変更を避ける

**具体例: パーティションテーブルへのカラム追加**:

```sql
BEGIN;

-- 親テーブルへのカラム追加（全パーティションに自動適用）
ALTER TABLE race_entries
ADD COLUMN new_field VARCHAR(50);

-- 既存パーティションの確認
SELECT 
    partition_tablename,
    partition_start,
    partition_end
FROM partman.show_partitions('public.race_entries')
ORDER BY partition_start;

-- 整合性チェック（全パーティションで確認）
DO $$
DECLARE
    partition_record RECORD;
    null_count INTEGER;
BEGIN
    FOR partition_record IN 
        SELECT partition_tablename
        FROM partman.show_partitions('public.race_entries')
    LOOP
        EXECUTE format('SELECT COUNT(*) FROM %I WHERE new_field IS NULL', partition_record.partition_tablename)
        INTO null_count;
        
        IF null_count > 0 THEN
            RAISE EXCEPTION 'Integrity check failed in partition %: % NULL values found', 
                partition_record.partition_tablename, null_count;
        END IF;
    END LOOP;
END $$;

COMMIT;
```

### 12.6 マイグレーションのベストプラクティス

1. **段階的な変更**:
   * 複数の変更を一度に実施せず、段階的に実施する
   * 各段階で動作確認を行う

2. **テスト環境での検証**:
   * 本番環境への適用前に、テスト環境で検証する
   * テストデータでの動作確認を行う

3. **ロールバック計画の事前準備**:
   * マイグレーション前にロールバック手順を準備する
   * ロールバックSQLを事前に作成する

4. **影響範囲の最小化**:
   * メンテナンスウィンドウを設定し、アプリケーションを停止してから実行する
   * または、オンラインDDL（PostgreSQL 11以降）を活用する

5. **監視の強化**:
   * マイグレーション実行中は、データベースのパフォーマンスを監視する
   * エラーログを確認する

---
