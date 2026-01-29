# オッズ・払戻テーブル定義

本章では、オッズ、払戻金、票数関連テーブルの詳細な設計を記述する。

---

## 1. odds (オッズ情報)

JV_OD_ODDS構造体に対応する。各種オッズ情報を管理する（最新値のみ）。

### 速報系データの更新ロジック (Critical Policy)

**課題**: JV-Dataの速報系レコード（O1, H1等）は数秒間隔で配信されるため、不適切な更新ロジックは「オッズ消失」や「馬番ズレ」などの重大な不整合を引き起こす。

**解決策**:

1. **UPSERT (INSERT ON CONFLICT) の採用**:
    * `DELETE & INSERT` は使用しない。瞬間的にデータが消えるリスクがあるため。
    * PostgreSQLの `INSERT INTO ... ON CONFLICT (race_id, odds_type, horse_numbers) DO UPDATE` 構文を使用し、アトミックな更新を保証する。

2. **トランザクション制御**:
    * 1レース分のオッズ更新を1つのトランザクションとして実行する。
    * `race_id` 単位でコミットすることで、部分的な更新失敗を防ぐ。

3. **排他制御 (Locking Strategy)**:
    * PostgreSQLの `ON CONFLICT` は内部的に行レベルロックを取得するため、基本的には安全である。
    * しかし、並列処理によるデッドロックを防ぐため、**同一レースIDに対する更新は直列化（キューイング）**することをアプリケーションレベルで推奨する。

```sql
CREATE TABLE odds (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),  -- YYYYKKJJRRNN形式
    odds_type VARCHAR(20) NOT NULL,     -- 'tansyo', 'fukusyo', 'wakuren', 'umaren', 'wide', 'umatan', 'sanrenpuku', 'sanrentan'
    
    -- 馬番（ストレージ効率を考慮した設計）
    -- オプション1: 単勝・複勝はINTEGER、連勝式はJSONB
    horse_number_1 INTEGER,              -- 1頭目の馬番（単勝・複勝・連勝式共通）
    horse_number_2 INTEGER,              -- 2頭目の馬番（馬連・ワイド・馬単・3連系）
    horse_number_3 INTEGER,              -- 3頭目の馬番（3連複・3連単）
    -- オプション2: JSONBで統一（検索の柔軟性を優先、現状維持）
    horse_numbers JSONB,                 -- 馬番配列（JSONB、例: [1], [1, 2], [1, 2, 3]）
    
    odds_value DECIMAL(12, 2),           -- オッズ値
    odds_low DECIMAL(12, 2),             -- 最低オッズ（複勝・ワイド用）
    odds_high DECIMAL(12, 2),            -- 最高オッズ（複勝・ワイド用）
    popularity INTEGER,                       -- 人気順
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, odds_type, horse_numbers)
);

-- 基本インデックス
CREATE INDEX idx_odds_race_id ON odds(race_id);
CREATE INDEX idx_odds_type ON odds(odds_type);
CREATE INDEX idx_odds_race_type ON odds(race_id, odds_type);

-- JSONBインデックス（馬番検索用）
CREATE INDEX idx_odds_horse_numbers ON odds USING GIN (horse_numbers);

-- INTEGER型インデックス（ストレージ効率重視の場合）
CREATE INDEX idx_odds_horse_number_1 ON odds(horse_number_1);
CREATE INDEX idx_odds_horse_numbers_combo ON odds(horse_number_1, horse_number_2, horse_number_3);
```

### 馬番フィールドの設計オプション

| オプション | 方式 | ストレージ | 検索効率 | 推奨 |
|-----------|------|----------|---------|------|
| **オプション1** | INTEGER×3 | 12バイト/行 | B-tree（高速） | ストレージ重視 |
| **オプション2** | JSONB | 20-40バイト/行 | GIN（柔軟） | **検索柔軟性重視** |
| **ハイブリッド** | 両方保持 | 最大 | 用途別に最適化 | 分析用途 |

**現在の推奨**: **ハイブリッド方式**

* `horse_number_1`, `horse_number_2`, `horse_number_3`: 高速な等値検索用（INTEGER）
* `horse_numbers`: 柔軟な配列検索用（JSONB、`@>` 演算子対応）

---

## 2. odds_tansyo_timeseries (単勝オッズ時系列データ)

単勝オッズのみ時系列データとして管理する。
データ量が膨大になるため、**年単位の宣言的パーティショニング**を導入する。

**情報区分**: **事前情報**（レース前のオッズ情報の時系列データ）

```sql
CREATE TABLE odds_tansyo_timeseries (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,       -- YYYYKKJJRRNN形式
    horse_numbers JSONB NOT NULL,       -- 馬番（JSONB配列、例: [1]）
    odds_value DECIMAL(12, 2) NOT NULL, -- オッズ値
    popularity INTEGER,                 -- 人気順
    happyo_time VARCHAR(8),             -- 発表日時（MMDDHHMM、JV-Dataから取得、元データ保持用）
    happyo_timestamp TIMESTAMP NOT NULL, -- 発表日時（TIMESTAMP型、時系列クエリ用）
    
    -- レース日付（パーティションキー）
    -- odds_tansyo_timeseriesはデータ量が膨大になるため、パーティショニングが必須
    race_date DATE NOT NULL,            -- races.dateから取得
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- 主キー（パーティションキーを含める必要がある）
    PRIMARY KEY (id, race_date),
    
    -- 時系列データとして保存するため、発表時刻を含めた複合ユニーク制約
    UNIQUE(race_id, horse_numbers, happyo_timestamp, race_date)
) PARTITION BY RANGE (race_date);

-- パーティション定義（年単位）
CREATE TABLE odds_tansyo_timeseries_2023 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE odds_tansyo_timeseries_2024 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE odds_tansyo_timeseries_2025 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE odds_tansyo_timeseries_2026 PARTITION OF odds_tansyo_timeseries FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE odds_tansyo_timeseries_default PARTITION OF odds_tansyo_timeseries DEFAULT;

-- 基本インデックス
CREATE INDEX idx_odds_tansyo_race_id ON odds_tansyo_timeseries(race_id);
CREATE INDEX idx_odds_tansyo_race_date ON odds_tansyo_timeseries(race_date);
CREATE INDEX idx_odds_tansyo_happyo_timestamp ON odds_tansyo_timeseries(happyo_timestamp);

-- 時系列クエリ用の複合インデックス（最新値取得を高速化）
-- パーティションプルーニングを効かせるため、race_dateを含めることが望ましいが、
-- アプリケーション側でrace_idに対応するrace_dateを指定することを前提とする
CREATE INDEX idx_odds_tansyo_race_timestamp ON odds_tansyo_timeseries(race_id, happyo_timestamp DESC);
CREATE INDEX idx_odds_tansyo_race_horse_timestamp ON odds_tansyo_timeseries(race_id, horse_numbers, happyo_timestamp DESC);

-- JSONBインデックス（馬番検索用）
CREATE INDEX idx_odds_tansyo_horse_numbers ON odds_tansyo_timeseries USING GIN (horse_numbers);
```

---

## 3. payouts (払戻金情報)

JV_HR_PAY構造体に対応する。

**情報区分**: **事後情報**（レース後の払戻金情報）

```sql
CREATE TABLE payouts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),  -- YYYYKKJJRRNN形式
    payout_type VARCHAR(20) NOT NULL,    -- 'tansyo', 'fukusyo', 'wakuren', 'umaren', 'wide', 'umatan', 'sanrenpuku', 'sanrentan'
    horse_numbers JSONB NOT NULL,        -- 馬番または組み（JSONB配列、例: [1], [1, 2], [1, 2, 3]）
    payout_amount INTEGER,                -- 払戻金額
    popularity INTEGER,                       -- 人気順
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, payout_type, horse_numbers)
);

CREATE INDEX idx_payouts_race_id ON payouts(race_id);
CREATE INDEX idx_payouts_type ON payouts(payout_type);
CREATE INDEX idx_payouts_race_type ON payouts(race_id, payout_type);

-- JSONBインデックス（馬番検索用）
CREATE INDEX idx_payouts_horse_numbers ON payouts USING GIN (horse_numbers);
```

---

## 4. ticket_counts (票数情報 - 最新値)

JV_H1_HYOSU構造体に対応する。各馬の最新の票数を管理する。
オッズテーブルと同様に、**最新の値のみ**を保持する設計とする。
時系列での推移分析が必要な場合は、後述の `ticket_counts_series` を参照する。

**情報区分**: **速報情報**（最新値）

```sql
CREATE TABLE ticket_counts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),  -- YYYYKKJJRRNN形式
    
    -- 券種（'tansyo', 'fukusyo' は必須。他は設定次第）
    ticket_type VARCHAR(10) NOT NULL,
    
    -- 馬番または組番（JSONB配列、例: [1], [1, 2]）
    horse_numbers JSONB NOT NULL,
    
    -- 票数（最新値）
    ticket_count BIGINT NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    -- ユニーク制約（レースID + 券種 + 馬番 で一意）
    UNIQUE(race_id, ticket_type, horse_numbers)
);

-- インデックス
CREATE INDEX idx_ticket_counts_race_type ON ticket_counts(race_id, ticket_type);
CREATE INDEX idx_ticket_counts_horse_numbers ON ticket_counts USING GIN (horse_numbers);
```

---

## 5. ticket_counts_series (票数時系列)

JV_H1_HYOSU構造体に対応し、時系列での票数推移を記録する。
異常投票検知（大量投票の検知）やオッズ推移の分析に使用する。

**設計方針**:

* **基本**: 単勝・複勝の各馬票数は必ず保持する。
* **拡張**: 3連単などの連勝式票数はデータ量が膨大（最大4896通り×時系列）なため、要件に応じて保持対象を選択可能とする設計にする。
* **異常検知**: 全賭け式の票数データを保持するオプションテーブル(`ticket_counts_all`)を定義し、プロジェクト要件に応じて有効化する。

**情報区分**: **速報情報**（時系列データ）

```sql
CREATE TABLE ticket_counts_series (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,      -- レースID (YYYYKKJJRRNN形式)
    
    -- 発表時刻（時系列キー）
    happyo_time TIMESTAMP NOT NULL,
    
    -- 券種（'tansyo', 'fukusyo' は必須。他は設定次第）
    ticket_type VARCHAR(10) NOT NULL,
    
    -- 馬番または組番（JSONB配列、例: [1], [1, 2]）
    -- 単複以外も格納できるようにJSONBに変更
    horse_numbers JSONB NOT NULL,
    
    -- 票数（累積値）
    ticket_count BIGINT NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, happyo_time)
) PARTITION BY RANGE (happyo_time);

-- 年単位パーティショニング
CREATE TABLE ticket_counts_series_2024 PARTITION OF ticket_counts_series FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE ticket_counts_series_2025 PARTITION OF ticket_counts_series FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE ticket_counts_series_2026 PARTITION OF ticket_counts_series FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE ticket_counts_series_default PARTITION OF ticket_counts_series DEFAULT;

-- インデックス
CREATE INDEX idx_ticket_counts_series_search ON ticket_counts_series(race_id, ticket_type, happyo_time);
CREATE INDEX idx_ticket_counts_series_horse ON ticket_counts_series USING GIN (horse_numbers);
```

### 【オプション】異常投票検知用テーブル

異常投票（インサイダー投票や特定パターンの大量買い）を検知するために、連勝式を含む全ての票数データを保持する場合の定義。
**注意**: データ量が極めて大きくなるため、保持期間を短く設定するか、検知後に削除する運用を推奨。

```sql
CREATE TABLE ticket_counts_all (
    id BIGSERIAL, -- ID枯渇防止のためBIGSERIAL
    race_id BIGINT NOT NULL,
    happyo_time TIMESTAMP NOT NULL,
    ticket_type VARCHAR(10) NOT NULL,
    horse_numbers JSONB NOT NULL,
    ticket_count BIGINT NOT NULL,
    
    -- 差分票数（前回更新からの増分、異常検知用）
    diff_count BIGINT,
    
    PRIMARY KEY (id, happyo_time)
) PARTITION BY RANGE (happyo_time);
-- パーティション定義は上記同様
```

---

## 6. ticket_sales_series (券種別売上時系列)

レースごとの**券種別合計票数（売上プール）**の推移を記録する。
「雨が降り始めたタイミングで3連単の売上がどう変化したか」などの市場心理分析に使用する。

**情報区分**: **速報情報**（時系列データ）

```sql
CREATE TABLE ticket_sales_series (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,          -- レースID (YYYYKKJJRRNN)
    
    -- 発表時刻（時系列キー）
    happyo_time TIMESTAMP NOT NULL,
    
    -- 各券種の合計票数（売上）
    tansyo_total BIGINT DEFAULT 0,
    fukusyo_total BIGINT DEFAULT 0,
    wakuren_total BIGINT DEFAULT 0,
    umaren_total BIGINT DEFAULT 0,
    wide_total BIGINT DEFAULT 0,
    umatan_total BIGINT DEFAULT 0,
    sanrenpuku_total BIGINT DEFAULT 0,
    sanrentan_total BIGINT DEFAULT 0,
    
    -- 全券種合計（Turnover）
    total_turnover BIGINT DEFAULT 0,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, happyo_time)
) PARTITION BY RANGE (happyo_time);

-- 年単位パーティショニング
CREATE TABLE ticket_sales_series_2024 PARTITION OF ticket_sales_series FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE ticket_sales_series_2025 PARTITION OF ticket_sales_series FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE ticket_sales_series_2026 PARTITION OF ticket_sales_series FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE ticket_sales_series_default PARTITION OF ticket_sales_series DEFAULT;

-- インデックス
CREATE INDEX idx_ticket_sales_series_search ON ticket_sales_series(race_id, happyo_time);
```

---

## 7. win5_results (WIN5結果情報)

JV_WF_INFO構造体に対応する。WIN5（5重勝単勝式）の開催情報、売上、払戻金を管理する。
WIN5は特定のレース場ではなくJRA全場を対象とするため、開催日をキーとして管理する。

**情報区分**: **事後情報**（開催確定後の情報）

```sql
CREATE TABLE win5_results (
    kaisai_date DATE PRIMARY KEY,       -- 開催年月日
    
    -- 売上・キャリーオーバー
    sales_amount BIGINT NOT NULL,       -- 発売票数（Hatsubai_Hyo） * 100円
    carryover_initial BIGINT,           -- 前回からのキャリーオーバー（COShoki）
    carryover_residual BIGINT,          -- 次回へのキャリーオーバー（COZanDaka）
    
    -- ステータスフラグ
    is_refund BOOLEAN DEFAULT FALSE,    -- 返還フラグ（HenkanFlag）
    is_established BOOLEAN DEFAULT TRUE, -- 成立フラグ（FuseiritsuFlagの逆）
    has_winner BOOLEAN DEFAULT TRUE,    -- 的中ありフラグ（TekichunashiFlagの逆）
    
    -- 対象レース情報（JSONB配列）
    -- 構造: [{ "jyo_cd": "06", "kaiji": "01", "nichiji": "08", "race_num": "10", "race_id": "202306010810" }, ...]
    target_races JSONB NOT NULL,
    
    -- 払戻情報（JSONB配列）
    -- 構造: [{ "combination": "10-5-3-12-8", "payout": 12345600, "winning_tickets": 10 }, ...]
    payouts JSONB,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_win5_results_date ON win5_results(kaisai_date);
```
