# 容量計画と実装ロードマップ

本章では、システムの非機能要件、容量計画、実装優先順位、およびデータ型の推奨について記述する。

---

## 1. 非機能要件 (Non-Functional Requirements)

Synology NAS上のDocker環境での運用を前提とした要件定義である。

| 項目 | 設定値 / 方針 | 理由・対策 |
|---|---|---|
| **対象DB** | **PostgreSQL 18** (Docker) | Synology Container Managerで運用。最新機能を活用しつつ、Dockerによるポータビリティを確保する。 |
| **想定同時接続数** | **最大 100** | アプリの並列接続を考慮しても、PostgreSQLデフォルトの100で十分。ただし、アプリ側のコネクションリーク（切断忘れ）には注意が必要。 |
| **レスポンス目標** | 出馬表取得: **1.0秒以内**<br>更新処理: **0.5秒以内** | レース10分前の利用時、バックグラウンドで「オッズ更新（書き込み）」が走っていても、予想画面の「出馬表（読み込み）」がブロックされないことが重要（MVCCで実現可能）。 |
| **ハードウェア資源** | メモリ: **1GB～2GB** 割り当て<br>(NASのスペック次第) | NASは他のタスクも動くため、Dockerコンテナへのメモリ割り当て制限（Limit）を設定することを推奨。 |
| **バックアップ方針** | **日次ダンプ (pg_dump)**<br>+ **WALアーカイブ (Continuous Archiving)** | 特徴量計算が軽い＝「データの再構築が容易」なので、基本は日次ダンプで運用。<br>ただし、障害発生直前までの復旧（Point-in-Time Recovery）を可能にするため、PostgreSQLのWALアーカイブ機能を有効化し、NAS上の別ボリュームにWALファイルを転送する設定（`archive_command`）を行う。 |
| **リカバリ要件** | RTO: **1時間以内**<br>RPO: **直前（数分以内）** | 最悪DBが壊れても、昨晩のバックアップ（ベースバックアップ）にWALアーカイブを適用することで、障害発生直前まで復旧可能とする。<br>`restore_command` を設定した `recovery.signal` を配置して起動する手順を確立する。 |
| **データ永続化** | **Bind Mount** | Dockerコンテナが消えてもデータが残るよう、NASのフォルダ（例: `/volume1/docker/postgres/data`）をマウントする。 |
| **オッズ更新頻度** | **最短5分間隔** | I/O負荷とWAL肥大化防止のため、リアルタイム更新（数秒単位）は行わず、スナップショット取得間隔を制限する。 |

---

## 2. 容量計画 (Capacity Planning)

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

主要テーブルごとの年間データ量と10年間の累積データ量を以下に示す。
※ インデックス、管理領域（TOAST等）、バックアップ冗長化を含めた安全係数として **2.5倍** を適用する。

| テーブル名 | 年間レコード数 | 1行サイズ(byte) | 年間データ量(MB) | 10年データ量(GB) | 備考 |
|---|---:|---:|---:|---:|---|
| `races` | 3,500 | 1,024 | 3.42 | 0.03 | JSONBデータ含む |
| `race_entries` | 50,000 | 512 | 24.41 | 0.24 | |
| `odds_tansyo_timeseries` | 1,750,000 | 256 | 427.25 | 4.17 | 最も容量を消費する |
| `training_records` | 100,000 | 512 | 48.83 | 0.48 | 出走数の2倍と仮定 |
| `horses` | 8,000 | 512 | 3.91 | 0.04 | マスタデータ |

### 2.3 総容量見積もり

* **純粋データ合計 (10年)**: **約 5.0 GB**
* **インデックス・管理オーバーヘッド込み (x2.5)**: **約 12.5 GB**

### 2.4 分析

1. **全体規模**:
    * 10年運用しても **15GB以下** に収まる見込み。
    * Synology NASのストレージ容量（通常数TB）に対しては極めて軽微であり、ディスク容量の心配は不要。

2. **ボトルネック候補**:
    * `odds_tansyo_timeseries` が全体の約80%を占める。
    * このテーブルへの検索（時系列分析）がパフォーマンスの要となるため、パーティショニングが有効。
    * **書き込み負荷**: オッズ更新頻度を「最短5分」に制限することで、I/OボトルネックとWAL肥大化を回避する。

---

## 3. パーティショニング戦略

### 3.1 推奨構成

| テーブル | パーティション単位 | 理由 |
|---|---|---|
| `races` | 年 (Yearly) | 検索の基本単位が「年」であるため。 |
| `race_entries` | 年 (Yearly) | `races` と合わせることでJOIN効率を維持。 |
| `odds_tansyo_timeseries` | **年 (Yearly)** | レコード数が多いため必須。インデックスサイズ抑制効果が高い。 |
| `training_records` | 年 (Yearly) | 時系列分析用。 |

### 3.2 アーカイブポリシー

* **ホットデータ (直近3年)**: NAS上のSSDキャッシュまたはSSDボリューム推奨（もしあれば）。HDDでも十分な性能が出る可能性が高い。
* **コールドデータ (4年以上前)**:
  * 同一データベース内に保持し続ける。
  * 容量圧迫の懸念はほぼないため、S3等への退避や削除は不要。

### 3.3 自動化運用 (Automation)

パーティションの作成・管理は手動で行わず、自動化ツールを導入する。

* **ツール**: `pg_partman` (PostgreSQL拡張) を採用推奨。
* **設定**:
  * **先行作成**: 常に未来のパーティション（例: 翌年分）を事前に作成しておく。
  * **定期実行**: スケジューラ（cron等）で `run_maintenance()` を定期実行し、新規パーティション作成を自動化する。

#### 3.3.1 pg_partmanのインストール

**Docker環境でのインストール**:

```bash
# PostgreSQL 18のDockerイメージにpg_partmanをインストール
# 方法1: 公式イメージに拡張機能を追加
docker exec -it postgres_container psql -U postgres -d jravan -c "CREATE EXTENSION IF NOT EXISTS pg_partman;"

# 方法2: カスタムDockerイメージを作成（推奨）
# Dockerfile
FROM postgres:18
RUN apt-get update && apt-get install -y postgresql-18-partman
```

**注意**: Synology NASのContainer Managerを使用する場合、PostgreSQL公式イメージに`postgresql-18-partman`パッケージをインストールしたカスタムイメージを作成することを推奨する。

#### 3.3.2 各テーブルの設定例

##### racesテーブル（パーティションキー: `date`）

```sql
-- 1. 親テーブルの設定
SELECT partman.create_parent(
    p_parent_table => 'public.races',
    p_control => 'date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,  -- 未来2年分のパーティションを先行作成
    p_start_partition => '2020-01-01'::date,  -- 初期パーティションの開始日
    p_jobmon => true  -- ジョブモニタリングを有効化
);

-- 2. 設定確認
SELECT * FROM partman.part_config WHERE parent_table = 'public.races';
```

##### race_entriesテーブル（パーティションキー: `race_date`）

```sql
-- 1. 親テーブルの設定
SELECT partman.create_parent(
    p_parent_table => 'public.race_entries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,  -- 未来2年分のパーティションを先行作成
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- 2. 設定確認
SELECT * FROM partman.part_config WHERE parent_table = 'public.race_entries';
```

##### odds_tansyo_timeseriesテーブル（パーティションキー: `race_date`）

```sql
-- 1. 親テーブルの設定
SELECT partman.create_parent(
    p_parent_table => 'public.odds_tansyo_timeseries',
    p_control => 'race_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,  -- 未来2年分のパーティションを先行作成
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- 2. 設定確認
SELECT * FROM partman.part_config WHERE parent_table = 'public.odds_tansyo_timeseries';
```

##### training_recordsテーブル（パーティションキー: `training_date`）

```sql
-- 1. 親テーブルの設定
SELECT partman.create_parent(
    p_parent_table => 'public.training_records',
    p_control => 'training_date',
    p_type => 'range',
    p_interval => '1 year',
    p_premake => 2,  -- 未来2年分のパーティションを先行作成
    p_start_partition => '2020-01-01'::date,
    p_jobmon => true
);

-- 2. 設定確認
SELECT * FROM partman.part_config WHERE parent_table = 'public.training_records';
```

#### 3.3.3 メンテナンス手順

##### 定期実行の設定（cron）

```bash
# Synology NASのタスクスケジューラで設定
# 毎日午前2時に実行
0 2 * * * docker exec postgres_container psql -U postgres -d jravan -c "SELECT partman.run_maintenance();"
```

**PostgreSQL内でのスケジューリング（pg_cron拡張を使用）**:

```sql
-- pg_cron拡張のインストール（PostgreSQL 18対応）
CREATE EXTENSION IF NOT EXISTS pg_cron;

-- 毎日午前2時にメンテナンスを実行
SELECT cron.schedule(
    'partman-maintenance',
    '0 2 * * *',
    $$SELECT partman.run_maintenance()$$
);
```

##### パーティション作成確認

```sql
-- 1. 現在のパーティション一覧を確認
SELECT 
    schemaname,
    tablename,
    tableowner
FROM pg_tables
WHERE schemaname = 'partman'
  AND tablename LIKE 'races%'
ORDER BY tablename;

-- 2. 特定の親テーブルのパーティション情報を確認
SELECT 
    parent_table,
    partition,
    partition_tablename,
    partition_type,
    partition_interval,
    partition_start,
    partition_end
FROM partman.show_partitions('public.races')
ORDER BY partition_start;

-- 3. パーティションのデータ件数を確認
SELECT 
    schemaname || '.' || tablename AS partition_name,
    pg_size_pretty(pg_total_relation_size(schemaname || '.' || tablename)) AS size,
    (SELECT COUNT(*) FROM pg_stat_user_tables WHERE relname = tablename) AS row_count
FROM pg_tables
WHERE schemaname = 'partman'
  AND tablename LIKE 'race_entries%'
ORDER BY tablename;
```

##### 古いパーティションの削除

```sql
-- 1. 削除対象のパーティションを確認（10年以上前のデータ）
SELECT 
    partition_tablename,
    partition_start,
    partition_end
FROM partman.show_partitions('public.race_entries')
WHERE partition_start < (CURRENT_DATE - INTERVAL '10 years')
ORDER BY partition_start;

-- 2. パーティションの削除（注意: データが完全に削除される）
-- 例: 2010年以前のパーティションを削除
SELECT partman.drop_partition(
    p_parent_table => 'public.race_entries',
    p_retention => '10 years',
    p_keep_table => false  -- trueにするとテーブルは残る（アーカイブ用）
);

-- 3. 自動削除の設定（オプション）
UPDATE partman.part_config
SET retention = '10 years',
    retention_keep_table = false,
    retention_keep_index = false
WHERE parent_table = 'public.race_entries';
```

##### トラブルシューティング

**問題1: パーティションが作成されない**

```sql
-- 1. 設定を確認
SELECT * FROM partman.part_config WHERE parent_table = 'public.races';

-- 2. 手動でメンテナンスを実行
SELECT partman.run_maintenance();

-- 3. ログを確認
SELECT * FROM partman.job_log
WHERE job_name LIKE '%races%'
ORDER BY end_time DESC
LIMIT 10;
```

**問題2: パーティションが多すぎる/少なすぎる**

```sql
-- 1. 現在のパーティション数を確認
SELECT COUNT(*) FROM partman.show_partitions('public.races');

-- 2. premake設定を変更
UPDATE partman.part_config
SET premake = 3  -- 未来3年分に変更
WHERE parent_table = 'public.races';

-- 3. メンテナンスを実行して反映
SELECT partman.run_maintenance();
```

**問題3: パーティションのデータが分散していない**

```sql
-- 1. 各パーティションのデータ件数を確認
SELECT 
    partition_tablename,
    (SELECT COUNT(*) FROM partman.race_entries_2020) AS count_2020,
    (SELECT COUNT(*) FROM partman.race_entries_2021) AS count_2021
FROM partman.show_partitions('public.race_entries')
LIMIT 5;

-- 2. パーティションキーの値が正しく設定されているか確認
SELECT 
    MIN(race_date) AS min_date,
    MAX(race_date) AS max_date,
    COUNT(*) AS total_count
FROM race_entries;
```

##### メンテナンスのベストプラクティス

1. **定期実行**: 毎日1回、低負荷時間帯（例: 午前2時）に実行
2. **監視**: `partman.job_log`テーブルを定期的に確認し、エラーがないかチェック
3. **バックアップ**: パーティション削除前に、削除対象のパーティションをバックアップ
4. **テスト**: 本番環境でパーティション削除を行う前に、開発環境でテストを実施
5. **ドキュメント化**: パーティション管理の手順をドキュメント化し、運用担当者が参照できるようにする

---

## 4. 実装の優先順位

### フェーズ0: 初期データ構築 (Initial Setup)

1. **過去データの初期ロード (Historical Data Load)**
    * **対象期間**: 過去5年分
    * **見積もり工数**: 数日 ～ 数週間
    * **リスク要因**: JV-Data APIのダウンロード制限、サーバー処理負荷
    * **対策**:
        * 年次単位での分割ダウンロードとインポート
        * API制限に抵触しないよう、待機時間を設けたバッチ処理の実装
        * エラー時の再開（Resume）機能の確保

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
  * 古いパーティションのアーカイブ（コールドストレージへの移行）
  * パーティションの自動作成・削除（pg_partman等の利用検討）
  * 定期的な整合性チェック

---

## 5. リスク管理 (Risk Management)

### 5.1 技術的リスク

| リスク項目 | 影響度 | 発生確率 | 対策 |
|---|---|---|---|
| **JV-Data仕様変更** | 高 | 低 | JV-Link APIの変更情報を定期確認。マッピング層（`jv_data_mapping.csv`）による抽象化で影響範囲を局所化。 |
| **データ量増大による遅延** | 中 | 中 | パーティショニングの適用。`odds_tansyo_timeseries`のデータ保持期間見直し。定期的なインデックス再構築。 |
| **Dockerリソース不足** | 中 | 中 | Synology NASのメモリ増設検討。Dockerコンテナのリソース制限（CPU/Memory Limit）設定。不要なコンテナの停止。 |
| **初期ロードの長時間化** | 中 | 高 | 分割ダウンロードとレジューム機能の実装。不要な過去データのロード除外（直近5年分に限定等）。 |

### 5.2 スケジュールリスク

| リスク項目 | 影響度 | 発生確率 | 対策 |
|---|---|---|---|
| **複雑な血統ロジックの実装遅延** | 中 | 中 | 初期フェーズでは2代血統（`horses`テーブル内）のみで運用開始し、3代以降やクロス判定はフェーズ2以降に回す。 |
| **整合性エラーによる手戻り** | 高 | 低 | 開発環境での十分なデータロードテスト。ゴーストレコードパターンの採用によるロード順序依存の解消。 |

### 5.3 ビジネスリスク

ビジネスへの影響を評価し、リスク軽減策を定義する。

| リスク項目 | ビジネス影響度 | 発生確率 | ビジネスへの影響 | 対策 |
|---|---|---|---|---|
| **データ損失による予測精度の低下** | **高** | 低 | 過去データの欠損により、機械学習モデルの予測精度が低下。ユーザーの信頼失墜、収益機会の損失。 | 日次バックアップ + WALアーカイブによるPoint-in-Time Recovery。データ整合性チェックの定期実行。冗長化されたストレージ（NAS）の採用。 |
| **システムダウンタイムによるサービス停止** | **高** | 中 | レース当日のサービス停止は、ユーザー離脱や収益機会の直接的な損失につながる。 | 高可用性構成の検討（レプリケーション、フェイルオーバー）。監視とアラートの実装。RTO: 1時間以内、RPO: 数分以内の目標設定。 |
| **データ不整合による予測結果の信頼性低下** | **高** | 中 | 不正なデータに基づく予測結果により、ユーザーの信頼が失われる。法的リスク（誤った情報提供）の可能性。 | データ品質メトリクスの定期監視。ETL処理でのバリデーション強化。エラーログの即座の通知。 |
| **JV-Data APIの利用制限・料金変更** | **中** | 中 | API利用制限や料金変更により、データ取得が困難になる。サービス継続性への影響。 | 複数のデータソースの検討。キャッシュ戦略の最適化（API呼び出し回数の削減）。代替データソースの調査。 |
| **JV-Data仕様変更による機能停止** | **中** | 低 | API仕様変更により、既存機能が動作しなくなる。緊急対応が必要。 | マッピング層（`jv_data_mapping.csv`）による抽象化。仕様変更情報の定期確認。変更対応のための開発リソース確保。 |
| **個人情報保護・コンプライアンスリスク** | **中** | 低 | 個人情報（騎手・調教師の氏名等）の取り扱いに関する法的リスク。 | 個人情報の暗号化（必要に応じて）。アクセス制御の強化。プライバシーポリシーの明確化。 |
| **競合他社サービスとの競争** | **低** | 高 | 類似サービスの登場により、競争優位性が失われる。 | 独自の特徴量（血統分析、前走データ取得の高速化）の強化。ユーザー体験の向上。継続的な機能改善。 |
| **データ取得遅延によるリアルタイム性の欠如** | **中** | 中 | レース直前のオッズ更新が遅延し、ユーザーが最新情報を取得できない。 | オッズ更新頻度の最適化（最短5分間隔）。時系列データの効率的な管理。パフォーマンス監視とチューニング。 |
| **ストレージ容量不足によるサービス停止** | **低** | 低 | データ量増大によりストレージが不足。ただし、10年運用でも15GB以下と見積もっており、リスクは低い。 | 容量監視の実装。定期的な容量見積もりの見直し。不要データのアーカイブ戦略。 |
| **初期データロードの遅延によるサービス開始遅れ** | **中** | 高 | 過去データのロードに時間がかかり、サービス開始が遅れる。 | 分割ダウンロードとレジューム機能。並列処理の最適化。不要な過去データの除外（直近5年分に限定等）。 |

#### 5.3.1 ビジネス影響度の評価基準

| 影響度 | 定義 | 具体例 |
|--------|------|--------|
| **高** | サービス停止、収益機会の直接的な損失、ユーザー離脱、法的リスク | レース当日のサービス停止、データ損失による予測精度の大幅低下、個人情報漏洩 |
| **中** | サービス品質の低下、ユーザー満足度の低下、開発コストの増加 | データ取得遅延、API仕様変更による機能停止、予測精度の軽微な低下 |
| **低** | 影響が限定的、代替手段が存在、長期的な影響 | 競合他社の登場、ストレージ容量の増加（十分な余裕がある場合） |

#### 5.3.2 リスク軽減の優先順位

**最優先（ビジネス影響度: 高）**:

1. **データ損失対策**: バックアップとリカバリ手順の確立
2. **システム可用性**: 監視とアラートの実装、高可用性構成の検討
3. **データ品質**: データ品質メトリクスの定期監視、エラー検知の自動化

**高優先（ビジネス影響度: 中）**:

1. **API依存リスク**: 複数データソースの検討、キャッシュ戦略の最適化
2. **仕様変更対応**: マッピング層による抽象化、変更情報の定期確認
3. **リアルタイム性**: パフォーマンス監視とチューニング

**中優先（ビジネス影響度: 低）**:

1. **競争対策**: 独自機能の強化、ユーザー体験の向上
2. **容量管理**: 定期的な容量見積もりの見直し

#### 5.3.3 ビジネス継続性計画（BCP）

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

* **固定長**: `CHAR`（例: コード類）
* **可変長**: `VARCHAR`（例: 名前、レース名）

**サイズ設計指針**:

| 用途 | 推奨サイズ | 例 |
|-----|----------|-----|
| レースID | `BIGINT` | `202606010801`（netkeiba互換形式） |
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

JV-Dataでは時刻が`HHMM`形式の文字列で提供される。本設計では以下の方針を採用する。

| フィールド | 型 | 理由 |
|-----------|-----|------|
| `start_time` | `VARCHAR(4)` | JV-Data元データ保持、変換ロスを回避 |
| `happyo_timestamp` | `TIMESTAMP` | 時系列クエリの効率化、範囲検索の最適化 |

### 6.4 JSON

* **PostgreSQL**: `JSONB`型を**必須**として使用（インデックスとクエリの最適化が可能）
* **その他のDB**: `TEXT`型でJSON文字列として保存し、アプリケーションでパース

---

## 7. 初期構築計画

本プロジェクトは**完全に新規構築**を前提とする。既存データベースからの移行は想定していない。
バックアップからの復元が必要な場合は、本手順の「7.3 バックアップからの復元」を参照のこと。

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
CREATE EXTENSION IF NOT EXISTS "pg_cron";  -- オプション: スケジューリング用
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

**注意**: マスターテーブルはパーティショニング不要。ゴーストレコードパターンを採用し、外部キー制約を設定する。

#### ステップ2: レース系テーブルの作成（パーティショニング対応）

```sql
-- 1. racesテーブル（パーティショニング準備）
CREATE TABLE races (
    ...
    date DATE NOT NULL,
    ...
) PARTITION BY RANGE (date);

-- 2. race_entriesテーブル（パーティショニング準備）
CREATE TABLE race_entries (
    ...
    race_date DATE NOT NULL,
    ...
) PARTITION BY RANGE (race_date);

-- 3. odds_tansyo_timeseriesテーブル（パーティショニング準備）
CREATE TABLE odds_tansyo_timeseries (
    ...
    race_date DATE NOT NULL,
    ...
) PARTITION BY RANGE (race_date);

-- 4. training_recordsテーブル（パーティショニング準備）
CREATE TABLE training_records (
    ...
    training_date DATE NOT NULL,
    ...
) PARTITION BY RANGE (training_date);
```

#### ステップ3: pg_partmanの設定

```sql
-- 各テーブルに対してpg_partmanを設定
-- 詳細は「3.3 自動化運用 (Automation)」セクションを参照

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
-- 1. 必須インデックスの作成（パフォーマンス確保）
-- 詳細は「07-indexes.md」を参照

-- 馬の前走データ取得用
CREATE INDEX idx_race_entries_horse_date ON race_entries(horse_cd, race_date DESC);

-- 騎手の前走データ取得用
CREATE INDEX idx_race_entries_jockey_date ON race_entries(jockey_cd, race_date DESC);

-- 調教師の前走データ取得用
CREATE INDEX idx_race_entries_trainer_date ON race_entries(trainer_cd, race_date DESC);

-- 馬主の前走データ取得用
CREATE INDEX idx_race_entries_owner_date ON race_entries(owner_cd, race_date DESC);

-- その他の必須インデックス...
```

#### ステップ5: 外部キー制約の設定

```sql
-- マスターテーブルへの外部キー制約を設定
-- ゴーストレコードパターンにより、マスターデータが未ロードでもエラーにならない

ALTER TABLE race_entries
ADD CONSTRAINT fk_race_entries_horse
FOREIGN KEY (horse_cd) REFERENCES horses(horse_cd);

ALTER TABLE race_entries
ADD CONSTRAINT fk_race_entries_jockey
FOREIGN KEY (jockey_cd) REFERENCES jockeys(jockey_cd);

-- その他の外部キー制約...
```

### 7.3 バックアップからの復元（オプション）

既存のバックアップファイル（`pg_dump`で作成）からデータを復元する場合の手順。

#### 前提条件

* バックアップファイルが存在すること（例: `jravan_backup_20260101.sql.gz`）
* データベースが新規作成済みであること
* スキーマ（テーブル定義）がバックアップ時と同じであること

#### 復元手順

```bash
# 1. データベースを空の状態にする（必要に応じて）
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

#### 復元後の検証

```sql
-- 1. データ件数の確認
SELECT 
    'races' AS table_name,
    COUNT(*) AS row_count
FROM races
UNION ALL
SELECT 'race_entries', COUNT(*) FROM race_entries
UNION ALL
SELECT 'horses', COUNT(*) FROM horses
UNION ALL
SELECT 'jockeys', COUNT(*) FROM jockeys
UNION ALL
SELECT 'trainers', COUNT(*) FROM trainers;

-- 2. データ整合性の確認
-- race_entries.race_dateとraces.dateの整合性チェック
SELECT 
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.date;

-- 3. パーティションの確認
SELECT 
    parent_table,
    partition_tablename,
    partition_start,
    partition_end
FROM partman.show_partitions('public.races')
ORDER BY partition_start;

-- 4. インデックスの確認
SELECT 
    tablename,
    indexname,
    indexdef
FROM pg_indexes
WHERE schemaname = 'public'
  AND tablename IN ('races', 'race_entries', 'horses', 'jockeys', 'trainers')
ORDER BY tablename, indexname;
```

### 7.4 初期データロード手順

#### ステップ1: マスターデータのロード

```sql
-- 1. コースマスター
INSERT INTO courses (course_cd, course_name, ...) VALUES (...);

-- 2. 騎手マスター（ゴーストレコードパターン）
-- 外部キー制約により、race_entriesに存在するjockey_cdは必ずjockeysに存在する必要がある
-- 未ロードの場合は、ゴーストレコード（jockey_cdのみ、その他NULL）を作成

-- 3. 調教師マスター（同様）
-- 4. その他のマスター
```

#### ステップ2: レースデータのロード

```sql
-- 1. racesテーブルへの挿入
INSERT INTO races (race_id, date, course_cd, ...) VALUES (...);

-- 2. race_entriesテーブルへの挿入
-- 注意: race_entries.race_dateはraces.dateから取得する（冗長化）
INSERT INTO race_entries (
    race_id,
    horse_cd,
    race_date,  -- races.dateから取得
    ...
)
SELECT 
    :race_id,
    :horse_cd,
    (SELECT date FROM races WHERE race_id = :race_id) AS race_date,
    ...
;
```

#### ステップ3: オッズデータのロード

```sql
-- 1. oddsテーブル（最新値）
INSERT INTO odds (race_id, odds_type, horse_numbers, odds_value, ...)
VALUES (...)
ON CONFLICT (race_id, odds_type, horse_numbers) 
DO UPDATE SET 
    odds_value = EXCLUDED.odds_value,
    updated_at = CURRENT_TIMESTAMP;

-- 2. odds_tansyo_timeseriesテーブル（時系列データ）
INSERT INTO odds_tansyo_timeseries (
    race_id,
    horse_numbers,
    odds_value,
    happyo_timestamp,
    race_date  -- races.dateから取得
)
SELECT 
    :race_id,
    :horse_numbers,
    :odds_value,
    :happyo_timestamp,
    (SELECT date FROM races WHERE race_id = :race_id) AS race_date;
```

### 7.5 データ検証手順

#### 整合性チェック

```sql
-- 1. race_entries.race_dateとraces.dateの整合性
SELECT 
    COUNT(*) AS mismatch_count
FROM race_entries re
JOIN races r ON re.race_id = r.race_id
WHERE re.race_date != r.date;
-- 期待値: 0件

-- 2. 外部キー制約の整合性
SELECT 
    COUNT(*) AS orphan_count
FROM race_entries re
LEFT JOIN horses h ON re.horse_cd = h.horse_cd
WHERE h.horse_cd IS NULL;
-- 期待値: 0件（ゴーストレコードが存在する場合は0件）

-- 3. パーティションキーの範囲チェック
SELECT 
    MIN(race_date) AS min_date,
    MAX(race_date) AS max_date,
    COUNT(*) AS total_count
FROM race_entries;
-- 期待値: パーティション範囲内の日付のみ

-- 4. 重複チェック
SELECT 
    race_id,
    horse_number,
    COUNT(*) AS duplicate_count
FROM race_entries
GROUP BY race_id, horse_number
HAVING COUNT(*) > 1;
-- 期待値: 0件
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

-- 3. 騎手の前走データ取得のテスト
EXPLAIN ANALYZE
SELECT * FROM race_entries
WHERE jockey_cd = '01234'
  AND race_date < '2026-01-25'
ORDER BY race_date DESC
LIMIT 5;
```

**期待される結果**:

* インデックススキャンが使用されていること
* 実行時間が1秒以内であること（出馬表取得）
* パーティションプルーニングが効いていること（前走データ取得）

### 7.6 本番環境への適用

1. **開発環境での検証完了後、本番環境に適用**
   * スキーマ作成スクリプトを実行
   * インデックス作成スクリプトを実行
   * pg_partmanの設定を実行

2. **初期データロード**
   * 過去データのロード（フェーズ0）
   * リアルタイムデータの取得開始

3. **監視とメンテナンス**
   * パーティションの自動作成確認
   * データ整合性の定期チェック
   * パフォーマンス監視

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
* **統計マテリアライズドビュー**: 5ビュー（mv_horse_statistics, mv_jockey_statistics, mv_trainer_statistics, mv_jockey_trainer_statistics, mv_jockey_course_statistics）
* **結合VIEW**: 多数（v_race_entries_full, v_horse_previous_races, etc.）
* グラフ分析VIEW: 4ビュー（v_graph_pedigree_edges, v_graph_human_edges, v_graph_hetero_edges, v_graph_competition_edges）

---

## 9. セキュリティとアクセス制御 (Security)

### 9.1 ユーザーとロール設計

最小権限の原則に基づき、以下のロールを定義する。

| ロール名 | 権限 | 用途 |
| :--- | :--- | :--- |
| **db_owner** | 全権限 (DDL, DML, DCL) | スキーマ変更、管理者用 |
| **etl_user** | 読み書き (SELECT, INSERT, UPDATE, DELETE, TRUNCATE) | ETLプロセス、バッチ処理用 |
| **app_user** | 読み取り専用 (SELECT), ログ書き込み (INSERT on logs) | アプリケーション、APIサーバー用 |
| **analyst** | 読み取り専用 (SELECT) | データ分析、アドホッククエリ用 |

```sql
-- ロール作成例
CREATE ROLE etl_user WITH LOGIN PASSWORD 'secure_password';
GRANT CONNECT ON DATABASE jravan TO etl_user;
GRANT USAGE ON SCHEMA public TO etl_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO etl_user;
```

### 9.2 行レベルセキュリティ (RLS)

現状の要件では、テナント分離などの要件がないため、RLSは**適用しない**。
将来的に「ユーザーごとの予測履歴」等を管理する場合は導入を検討する。

---

## 10. 監視とメトリクス (Monitoring)

システムの健全性を維持するために監視すべき項目。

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

## 11. 運用手順詳細 (Operations)

### 11.1 バックアップ手順 (Backup)

Synology NAS上のタスクスケジューラにて実行する。

```bash
#!/bin/bash
# 日次バックアップスクリプト例
BACKUP_DIR="/volume1/docker/postgres/backups"
FILENAME="jravan_backup_$(date +%Y%m%d).sql.gz"

# 1. pg_dump実行
docker exec postgres_container pg_dump -U postgres jravan | gzip > "$BACKUP_DIR/$FILENAME"

# 2. 古いバックアップの削除 (30日経過分)
find "$BACKUP_DIR" -name "jravan_backup_*.sql.gz" -mtime +30 -delete
```

### 11.2 リカバリ手順 (Recovery)

障害発生時の復旧フロー。

1. **サービス停止**: アプリケーションおよびETLプロセスを停止。
2. **DB初期化**: データディレクトリをクリーンアップ（必要であれば）。
3. **リストア**:

    ```bash
    # 最新のダンプファイルをリストア
    gunzip -c jravan_backup_20260101.sql.gz | docker exec -i postgres_container psql -U postgres jravan
    ```

4. **WAL適用 (PITR)**:
    * `restore_command` を設定し、障害直前までのWALを適用（アーカイブ運用している場合）。
5. **サービス再開**: 動作確認後、アプリを再開。

### 11.3 インデックスメンテナンス

データ更新が激しいテーブル（`odds`等）はインデックス肥大化が発生しやすいため、定期的に再構築を行う。

* **REINDEX**: 月次メンテナンスウィンドウ等で実行（ロックがかかるため注意）。
* **VACUUM FULL**: 基本的には自動VACUUMに任せるが、著しい肥大化時は手動実行。
