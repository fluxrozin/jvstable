# オッズ・払戻テーブル定義

本ドキュメントでは、オッズ、払戻金、票数関連テーブルの詳細な設計を定義する。速報系データのUPSERT処理とパーティショニングによる大規模時系列データ対応を実現する。

**時系列データ**: 時系列の正本は **ticket_counts_series（票数時系列）** と **ticket_sales_series（券種別売上時系列）** とする。この2つから各時点のオッズは算出可能なため、単勝オッズ時系列（odds_tansyo_series）は任意である。

---

## 目次

- [オッズ・払戻テーブル定義](#オッズ払戻テーブル定義)
  - [目次](#目次)
  - [速報系データの更新ロジック](#速報系データの更新ロジック)
    - [更新方針](#更新方針)
    - [提供タイミングとカラム投入（null になる理由）](#提供タイミングとカラム投入null-になる理由)
  - [1. odds（オッズ情報）](#1-oddsオッズ情報)
    - [馬番・枠番フィールドの設計](#馬番枠番フィールドの設計)
  - [2. odds\_tansyo\_series（単勝オッズ時系列）【任意・派生可能】](#2-odds_tansyo_series単勝オッズ時系列任意派生可能)
    - [取得・蓄積のタイミング](#取得蓄積のタイミング)
  - [3. payouts（払戻金情報）](#3-payouts払戻金情報)
  - [4. ticket\_counts（票数情報）](#4-ticket_counts票数情報)
  - [5. ticket\_counts\_series（票数時系列）](#5-ticket_counts_series票数時系列)
  - [6. ticket\_sales\_series（券種別売上時系列）](#6-ticket_sales_series券種別売上時系列)

**対象外**: WIN5結果情報（`win5_results`）は本プロジェクトの分析範囲外のため、テーブル定義・ETL取得を行わない。

---

## 速報系データの更新ロジック

JV-Dataの速報系レコード（O1, H1等）は数秒間隔で配信されるため、適切な更新ロジックを採用する。

### 更新方針

1. **UPSERT (INSERT ON CONFLICT) の採用**: DELETE & INSERT は使用しない（瞬間的なデータ消失リスク回避）
2. **トランザクション制御**: 1レース分のオッズ更新を1つのトランザクションとして実行する
3. **排他制御**: 同一レースIDに対する更新は直列化することを推奨する

### 提供タイミングとカラム投入（null になる理由）

オッズ・払戻・票数テーブルに限らず、**レース情報・コース情報・馬・騎手・調教師・馬主など全テーブル**について「いつどのカラムが投入されるか」は、JV-Data の提供タイミングとロード順で決まる。オッズ・払戻・票数以外（races, race_entries, horses, jockeys, trainers, courses 等）も含めた一覧と運用上のポイントは、**`docs/database/etl-strategy.md` の [2.6 テーブル別・提供タイミングとカラム投入](etl-strategy.md#26-テーブル別提供タイミングとカラム投入null-になる理由)** を参照すること。

本節ではオッズ・払戻・票数に絞った要約のみ示す。

| テーブル | 主な null になりうるカラム | 提供タイミング（JV-Data） |
|----------|---------------------------|---------------------------|
| **odds** | `odds_value`, `odds_low`, `odds_high`, `popularity` | **事後情報**。単勝・複勝・枠連・馬連・ワイド・馬単の**確定値**を格納する。O1 から単複枠、O2〜O4 から馬連・ワイド・馬単を投入。O1 時系列は odds_tansyo_series。O5/O6 は投入しない。発表前・未確定時は null。 |
| **payouts** | `payout_amount`, `popularity` | **レース後**（HR）。レース前・発売中に HR を取っても null。 |
| **ticket_counts** | `ticket_count`（未発表時は 0） | **確定後**（H1 のみ。H6 は投入しない）。確定前は 0 またはレコードなし。 |

---

## 1. odds（オッズ情報）

JV_OD_ODDS構造体に対応する。**単勝・複勝・枠連・馬連・ワイド・馬単**の**確定値（事後情報）**を格納する。各種オッズの確定値を管理する。

```sql
CREATE TABLE odds (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    odds_type VARCHAR(20) NOT NULL,     -- 単勝・複勝・枠連・馬連・ワイド・馬単の確定値: 'tansyo','fukusyo','wakuren'（O1）, 'umaren','wide','umatan'（O2〜O4）。sanrenpuku/sanrentan は投入しない
    
    -- 馬番または枠番（ハイブリッド方式）。枠連(wakuren)のときは枠番、それ以外は馬番
    horse_number_1 INTEGER,              -- 1要素目（馬番または枠番）
    horse_number_2 INTEGER,              -- 2要素目（馬番または枠番）
    horse_number_3 INTEGER,              -- 3要素目（馬番または枠番）
    horse_numbers JSONB,                 -- 番号配列（JSONB）。枠連は枠番2つ、単複は馬番1つ、馬連・ワイド・馬単は馬番2つ
    
    odds_value DECIMAL(12, 2),           -- オッズ値
    odds_low DECIMAL(12, 2),             -- 最低オッズ（複勝・ワイド用）
    odds_high DECIMAL(12, 2),            -- 最高オッズ（複勝・ワイド用）
    popularity INTEGER,                  -- 人気順
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, odds_type, horse_numbers)
);

-- 基本インデックス
CREATE INDEX idx_odds_race_id ON odds(race_id);
CREATE INDEX idx_odds_type ON odds(odds_type);
CREATE INDEX idx_odds_race_type ON odds(race_id, odds_type);
CREATE INDEX idx_odds_horse_numbers ON odds USING GIN (horse_numbers);
CREATE INDEX idx_odds_horse_number_1 ON odds(horse_number_1);
```

### 馬番・枠番フィールドの設計

`horse_number_1`〜`horse_number_3` および `horse_numbers` は、**odds_type により馬番または枠番を格納する**。

| odds_type | 格納する値 | 要素数 |
|-----------|------------|--------|
| tansyo, fukusyo | 馬番 | 1 |
| wakuren | **枠番**（JV-Data の組番2桁を1桁ずつ分割して格納。例: "12"→[1,2]） | 2 |
| umaren, wide, umatan | 馬番 | 2 |

枠連（wakuren）のみ枠番を格納し、単勝・複勝・馬連・ワイド・馬単は馬番を格納する。カラム名は歴史的経緯で `horse_number_*` だが、枠連のときは枠番が入る。

| 方式 | ストレージ | 検索効率 | 推奨用途 |
|------|----------|---------|---------|
| INTEGER×3 | 12バイト/行 | B-tree（高速） | ストレージ重視 |
| JSONB | 20-40バイト/行 | GIN（柔軟） | 検索柔軟性重視 |
| ハイブリッド | 最大 | 用途別最適化 | 分析用途 |

---

## 2. odds_tansyo_series（単勝オッズ時系列）【任意・派生可能】

単勝オッズを時系列で保持するテーブルである。

**時系列データの方針**: 時系列の**正本**は **5. ticket_counts_series（票数時系列）** と **6. ticket_sales_series（券種別売上時系列）** とする。この2つがあれば、各発表時点の票数と売上（プール）からオッズを算出できる（オッズ ∝ プール／票数）。したがって **odds_tansyo_series は必須ではなく、必要に応じて 5 と 6 から算出すれば十分**である。利便性のために本テーブルを用意する場合は、O1 の単勝発表データをそのまま投入してもよいが、取得を省略する運用でよい。

### 取得・蓄積のタイミング

| 項目 | 説明 |
|------|------|
| **load-data（過去蓄積用）** | `load-data` を **`--phase odds` または `--phase all`** で実行したとき、第2パスで O1 を読むたびに単勝行（`announcement_time` あり）を `odds_tansyo_series` に蓄積する。**過去のデータを蓄積させる用**であり、期間指定のバッチ実行を想定する。 |
| **スケジュール用プログラム（継続取得用）** | 当日・発売中の時系列を多く残す場合は、**load-data とは別のスケジュール用プログラム**をタスクスケジューラで動かし、「当日または直近」を数分間隔で取得する。同一テーブルに UPSERT する。実装は別途。 |
| **JV-Data の O1** | O1 は「発売中」に **数秒〜数十秒間隔**で配信される（HappyoTime = 発表日時 MMDDHHMM）。同一レースの O1 が複数回届けば、その都度 1 時点分が蓄積される。 |
| **過去一括のみの場合** | 過去期間を `load-data` で一括取得するだけだと、JV-Data がレースごとに **最終 O1 のみ** 返す仕様では 1 レースあたり 1 時点になりがち。複数時点を残すには上記スケジュール用プログラムで発売中に継続取得する。 |
| **時系列を蓄積しない場合** | `--odds-minimal` を付けると、単複の確定値は `odds` に投入するが **`odds_tansyo_series` には投入しない**。負荷軽減用。 |

```sql
CREATE TABLE odds_tansyo_series (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_numbers JSONB NOT NULL,
    odds_value DECIMAL(12, 2) NOT NULL,
    popularity INTEGER,
    announcement_time VARCHAR(8),             -- 発表日時 MMDDHHMM（announcement time）
    announcement_timestamp TIMESTAMP NOT NULL,
    race_date DATE NOT NULL,            -- パーティションキー
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, race_date),
    UNIQUE(race_id, horse_numbers, announcement_timestamp, race_date)
) PARTITION BY RANGE (race_date);

-- パーティション定義（本テーブルを運用する場合のみ作成）
CREATE TABLE odds_tansyo_series_2023 PARTITION OF odds_tansyo_series FOR VALUES FROM ('2023-01-01') TO ('2024-01-01');
CREATE TABLE odds_tansyo_series_2024 PARTITION OF odds_tansyo_series FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE odds_tansyo_series_2025 PARTITION OF odds_tansyo_series FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE odds_tansyo_series_2026 PARTITION OF odds_tansyo_series FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE odds_tansyo_series_default PARTITION OF odds_tansyo_series DEFAULT;

CREATE INDEX idx_odds_tansyo_race_id ON odds_tansyo_series(race_id);
CREATE INDEX idx_odds_tansyo_race_date ON odds_tansyo_series(race_date);
CREATE INDEX idx_odds_tansyo_race_timestamp ON odds_tansyo_series(race_id, announcement_timestamp DESC);
CREATE INDEX idx_odds_tansyo_horse_numbers ON odds_tansyo_series USING GIN (horse_numbers);
```

---

## 3. payouts（払戻金情報）

JV_HR_PAY構造体に対応する。事後情報としてレース後の払戻金情報を管理する。

```sql
CREATE TABLE payouts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    payout_type VARCHAR(20) NOT NULL,    -- 'tansyo', 'fukusyo', 'wakuren', 'umaren', 'wide', 'umatan', 'sanrenpuku', 'sanrentan'
    horse_numbers JSONB NOT NULL,
    payout_amount BIGINT,                 -- 3連単等で億円級になるため BIGINT（単位: 円）
    popularity INTEGER,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, payout_type, horse_numbers)
);

CREATE INDEX idx_payouts_race_id ON payouts(race_id);
CREATE INDEX idx_payouts_type ON payouts(payout_type);
CREATE INDEX idx_payouts_race_type ON payouts(race_id, payout_type);
CREATE INDEX idx_payouts_horse_numbers ON payouts USING GIN (horse_numbers);
```

**horse_numbers（JSONB 配列）の順序**  
馬番のリスト（例: `[1, 7]`, `[3, 5, 12]`）を JSON 配列として格納する。順序の意味は払戻種別により異なる。

- **馬単（umatan）**: 要素は **[1着馬番, 2着馬番]** の順。順序は固定（入れ替えると別の組み合わせになる）。
- **三連単（sanrentan）**: 要素は **[1着馬番, 2着馬番, 3着馬番]** の順。順序は固定。
- **馬連・ワイド・三連複（umaren, wide, sanrenpuku）**: 着順に意味はないため、ローダーは一意化のため昇順で格納する。単勝・複勝・枠連は 1 要素。

---

## 4. ticket_counts（票数情報）

JV_H1_HYOSU構造体に対応する。各馬の最新の票数を管理する。

```sql
CREATE TABLE ticket_counts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    ticket_type VARCHAR(10) NOT NULL,    -- 'tansyo', 'fukusyo'
    horse_numbers JSONB NOT NULL,
    ticket_count BIGINT NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, ticket_type, horse_numbers)
);

CREATE INDEX idx_ticket_counts_race_type ON ticket_counts(race_id, ticket_type);
CREATE INDEX idx_ticket_counts_horse_numbers ON ticket_counts USING GIN (horse_numbers);
```

---

## 5. ticket_counts_series（票数時系列）

JV_H1_HYOSU構造体に対応し、時系列での票数推移を記録する。異常投票検知やオッズ推移の分析に使用する。

```sql
CREATE TABLE ticket_counts_series (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    announcement_time TIMESTAMP NOT NULL,
    ticket_type VARCHAR(10) NOT NULL,
    horse_numbers JSONB NOT NULL,
    ticket_count BIGINT NOT NULL,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, announcement_time)
) PARTITION BY RANGE (announcement_time);

-- パーティション定義
CREATE TABLE ticket_counts_series_2024 PARTITION OF ticket_counts_series FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE ticket_counts_series_2025 PARTITION OF ticket_counts_series FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE ticket_counts_series_2026 PARTITION OF ticket_counts_series FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE ticket_counts_series_default PARTITION OF ticket_counts_series DEFAULT;

CREATE INDEX idx_ticket_counts_series_search ON ticket_counts_series(race_id, ticket_type, announcement_time);
CREATE INDEX idx_ticket_counts_series_horse ON ticket_counts_series USING GIN (horse_numbers);
```

---

## 6. ticket_sales_series（券種別売上時系列）

レースごとの券種別合計票数（売上プール）の推移を記録する。

```sql
CREATE TABLE ticket_sales_series (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    announcement_time TIMESTAMP NOT NULL,
    
    -- 各券種の合計票数
    tansyo_total BIGINT DEFAULT 0,
    fukusyo_total BIGINT DEFAULT 0,
    wakuren_total BIGINT DEFAULT 0,
    umaren_total BIGINT DEFAULT 0,
    wide_total BIGINT DEFAULT 0,
    umatan_total BIGINT DEFAULT 0,
    sanrenpuku_total BIGINT DEFAULT 0,
    sanrentan_total BIGINT DEFAULT 0,
    total_turnover BIGINT DEFAULT 0,
    
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, announcement_time)
) PARTITION BY RANGE (announcement_time);

-- パーティション定義
CREATE TABLE ticket_sales_series_2024 PARTITION OF ticket_sales_series FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE ticket_sales_series_2025 PARTITION OF ticket_sales_series FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE ticket_sales_series_2026 PARTITION OF ticket_sales_series FOR VALUES FROM ('2026-01-01') TO ('2027-01-01');
CREATE TABLE ticket_sales_series_default PARTITION OF ticket_sales_series DEFAULT;

CREATE INDEX idx_ticket_sales_series_search ON ticket_sales_series(race_id, announcement_time);
```

---
