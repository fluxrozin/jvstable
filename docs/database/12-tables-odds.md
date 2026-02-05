# オッズ・払戻テーブル定義

本ドキュメントでは、オッズ、払戻金、票数関連テーブルの詳細な設計を定義する。速報系データのUPSERT処理とパーティショニングによる大規模時系列データ対応を実現する。

**履歴データ**: 履歴の正本は **ticket_sales_history（券種別売上履歴）** とする。このテーブルから各時点のオッズは算出可能である。単勝オッズ履歴（odds_win_history）は O1 の単勝発表データから直接取得する。

---

## 目次

- [オッズ・払戻テーブル定義](#オッズ払戻テーブル定義)
  - [目次](#目次)
  - [速報系データの更新ロジック](#速報系データの更新ロジック)
    - [更新方針](#更新方針)
    - [速報オッズの扱い（確定値のみ保持）](#速報オッズの扱い確定値のみ保持)
    - [確定値と速報値の区別](#確定値と速報値の区別)
    - [提供タイミングとカラム投入（null になる理由）](#提供タイミングとカラム投入null-になる理由)
  - [1. odds（オッズ情報）](#1-oddsオッズ情報)
    - [馬番・枠番フィールドの設計](#馬番枠番フィールドの設計)
  - [2. odds\_win\_history（単勝オッズ履歴）](#2-odds_win_history単勝オッズ履歴)
    - [0B41（時系列オッズ）で odds\_win\_history を補完する場合](#0b41時系列オッズで-odds_win_history-を補完する場合)
  - [3. payouts（払戻金情報）](#3-payouts払戻金情報)
  - [4. ticket\_counts（票数情報）](#4-ticket_counts票数情報)
  - [5. ticket\_sales\_history（券種別売上履歴）](#5-ticket_sales_history券種別売上履歴)

**対象外**: WIN5結果情報（`win5_results`）は本プロジェクトの分析範囲外のため、テーブル定義・ETL取得を行わない。

---

## 速報系データの更新ロジック

JV-Dataの速報系レコード（O1, H1等）は数秒間隔で配信されるため、適切な更新ロジックを採用する。

### 更新方針

1. **UPSERT (INSERT ON CONFLICT) の採用**: DELETE & INSERT は使用しない（瞬間的なデータ消失リスク回避）
2. **トランザクション制御**: 1レース分のオッズ更新を1つのトランザクションとして実行する
3. **排他制御**: 同一レースIDに対する更新は直列化することを推奨する

### 速報オッズの扱い（確定値のみ保持）

速報オッズ（0B31〜0B34 等の速報系 O1〜O4）は「中間・前日売最終・最終・確定」と複数回配信される。**odds テーブルには速報値を逐次 UPSERT で上書きし、最終的に確定値で上書きする**運用とする。履歴は持たず、確定後に残るのは確定値のみである。

- **odds**: 速報が来るたびに同一キー（race_id, odds_type, horse_numbers）で UPSERT。発走前は「その時点の最新速報値」、確定後は「確定値」が格納される。
- **odds_win_history**: 単勝のみ時系列で保持する（O1 の単勝発表データを announcement_timestamp 付きで積み上げ）。複勝・枠連・馬連・ワイド・馬単のオッズ時系列は保持しない。

### 確定値と速報値の区別

JV-Data の O1〜O4 には**データ区分**（1バイト、位置3）があり、値は「1:中間」「2:前日売最終」「3:最終」「4:確定」「5:確定(月曜)」「9:レース中止」「0:削除」である（`docs/references/JVData_Specifications_format.csv` 参照）。**現設計ではこの区分はパース・投入しておらず、格納値が速報か確定かをスキーマ上区別できない。**

- **odds**: 同一キーで上書きするため、ある時点で格納されている値が「速報」か「確定」かは判別できない。確定後は確定値で上書きされているため、事後分析では「確定値のみ」とみなしてよい。
- **odds_win_history**: 時系列で積み上げるが、各行にデータ区分を保持していないため、「確定時点のオッズ」のみを抽出するクエリは書けない（announcement_timestamp の最大値＝最終発表とみなす運用は可能）。

**上書き禁止ルール**: **確定値を速報値で上書きしてはならない。** 既に確定値（data_kbn 4 or 5）が格納されている行に、後から届いた速報（1, 2, 3）で UPDATE してはいけない。

**現実的な運用（推奨）**: **過去の日付のデータに対して、速報データによる更新をかけない。** option=2（速報系）で取得したデータは、対象の日付が「当日」または「今週の開催日」に限り DB に反映し、過去日付には適用しない。これにより、データ区分を投入せずとも上書き禁止を保証できる。詳細は [40-etl-overview.md](40-etl-overview.md) の「データ更新ルール」を参照する。

すべてのテーブルで data_kbn により上書き禁止を満たすには、データ区分を投入し、UPSERT の DO UPDATE に「既存が確定かつ今回が速報のときは更新しない」条件を付ける必要がある。現状はデータ区分を読んでいないため、**運用で「過去日付に速報をかけない」を守らない場合は**確定値が速報で上書きされるリスクがある（[01-design-principles.md](01-design-principles.md) の「確定値と速報値の上書きルール」を参照）。

**行単位の data_kbn が有効なテーブル**: odds / odds_win_history / dm_mining_predictions / tm_mining_predictions は、**1 件の JV レコードが 1 DB 行（または同一データ区分の複数行）に対応する**ため、行ごとの data_kbn で「この行の値は速報か確定か」を一意に表せる。これに対し、**1 行が複数の JV レコード種別・複数回の更新の複合体**であるテーブル（races, race_entries）では、行単位の 1 個の data_kbn では「どの列が速報か確定か」を区別できず意味がない。複合体テーブルで上書き禁止を保証するには、列単位または論理グループ単位の制御（ETL で「確定成績の SE のときだけ post_* を更新する」など）が必要である。詳細は [01-design-principles.md](01-design-principles.md) の「確定値と速報値の上書きルール」を参照する。

**区別が必要な要件**（例: 確定値のみでバックテストしたい、速報オッズの時点分析をしたい）および**上書き禁止を保証する実装**では、以下の拡張を検討する（いずれも 1 行 ≒ 1 JV レコードのテーブルに限る）。

- **odds**: JV-Data のデータ区分をパースし、`data_kbn`（1〜5）または `value_source`（例: `'realtime'` / `'confirmed'`）を**行ごと**に投入する。確定値のみ使う場合は `WHERE data_kbn IN ('4','5')` でフィルタする。**上書き禁止**を満たすには、`ON CONFLICT (...) DO UPDATE SET ... WHERE (existing.data_kbn IS NULL OR existing.data_kbn NOT IN ('4','5') OR excluded.data_kbn IN ('4','5'))` のように、既存が確定かつ今回が速報のときは更新しない条件を付ける。
- **odds_win_history**: 同様に `is_final` BOOLEAN または `data_kbn` を**行ごと**に追加し、確定行のみの集計および条件付き INSERT（確定でない行で既存の確定行を上書きしない）を可能にする。

現状の ETL はデータ区分を読まずに投入しているため、上記拡張時はパーサ・ローダーの修正と既存データの再投入または NULL 許容でのカラム追加が必要である。

### 提供タイミングとカラム投入（null になる理由）

オッズ・払戻・票数テーブルに限らず、**レース情報・コース情報・馬・騎手・調教師・馬主など全テーブル**について「いつどのカラムが投入されるか」は、JV-Data の提供タイミングとロード順で決まる。オッズ・払戻・票数以外（races, race_entries, horses, jockeys, trainers, courses 等）も含めた一覧と運用上のポイントは、**[40-etl-overview.md](40-etl-overview.md)** を参照すること。

本節ではオッズ・払戻・票数に絞った要約のみ示す。

| テーブル | 主な null になりうるカラム | 提供タイミング（JV-Data） |
|----------|---------------------------|---------------------------|
| **odds** | `odds_value`, `odds_low`, `odds_high`, `popularity` | 速報取得時は速報値を逐次 UPSERT で上書き。**最終的に確定値が残る**。単勝・複勝・枠連・馬連・ワイド・馬単。O1 時系列は odds_win_history のみ。O5/O6 は投入しない。発表前は null。 |
| **payouts** | `payout_amount`, `popularity` | **レース後**（HR）。レース前・発売中に HR を取っても null。 |
| **ticket_counts** | `ticket_count`（未発表時は 0） | **確定後**（H1 のみ。H6 は投入しない）。確定前は 0 またはレコードなし。 |

---

## 1. odds（オッズ情報）

JV_OD_ODDS構造体に対応する。**単勝・複勝・枠連・馬連・ワイド・馬単**のオッズを格納する。速報取得時は速報値を逐次 UPSERT で上書きし、**最終的に確定値（事後情報）で上書きされた結果が残る**。確定後は確定値のみが格納されている。単勝の時系列は odds_win_history で別途保持する。

```sql
CREATE TABLE odds (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    odds_type VARCHAR(20) NOT NULL,     -- 単勝・複勝・枠連・馬連・ワイド・馬単の確定値: 'win','place','quinella_bracket'（O1）, 'quinella','wide','exacta'（O2〜O4）。trio/trifecta は投入しない
    
    -- 馬番または枠番（ハイブリッド方式）。枠連(quinella_bracket)のときは枠番、それ以外は馬番
    horse_number_1 INTEGER,              -- 1要素目（馬番または枠番）
    horse_number_2 INTEGER,              -- 2要素目（馬番または枠番）
    horse_number_3 INTEGER,              -- 3要素目（馬番または枠番）
    horse_numbers JSONB,                 -- 番号配列（JSONB）。枠連は枠番2つ、単複は馬番1つ、馬連・ワイド・馬単は馬番2つ
    
    odds_value DECIMAL(12, 2),           -- オッズ値
    odds_low DECIMAL(12, 2),             -- 最低オッズ（複勝・ワイド用）
    odds_high DECIMAL(12, 2),            -- 最高オッズ（複勝・ワイド用）
    popularity INTEGER,                  -- 人気順
    announcement_time VARCHAR(8),        -- 発表月日時分 MMDDHHMM（announcement time）
    
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, odds_type, horse_numbers)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。なお、`idx_odds_horse_numbers`（GINインデックス）は更新頻度が高いため、`indexes.sql`には含まれていない。必要に応じて追加すること（[21-indexes.md](21-indexes.md) を参照）。

### 馬番・枠番フィールドの設計

`horse_number_1`〜`horse_number_3` および `horse_numbers` は、**odds_type により馬番または枠番を格納する**。

| odds_type | 格納する値 | 要素数 |
|-----------|------------|--------|
| win, place | 馬番 | 1 |
| quinella_bracket | **枠番**（JV-Data の組番2桁を1桁ずつ分割して格納。例: "12"→[1,2]） | 2 |
| quinella, wide, exacta | 馬番 | 2 |

枠連（quinella_bracket）のみ枠番を格納し、単勝・複勝・馬連・ワイド・馬単は馬番を格納する。カラム名は歴史的経緯で `horse_number_*` だが、枠連のときは枠番が入る。

| 方式 | ストレージ | 検索効率 | 推奨用途 |
|------|----------|---------|---------|
| INTEGER×3 | 12バイト/行 | B-tree（高速） | ストレージ重視 |
| JSONB | 20-40バイト/行 | GIN（柔軟） | 検索柔軟性重視 |
| ハイブリッド | 最大 | 用途別最適化 | 分析用途 |

---

## 2. odds_win_history（単勝オッズ履歴）

単勝オッズを時系列で保持する。O1 の単勝発表データから直接取得し、`load-data --phase odds` 実行時に O1 の単勝行（`announcement_time` あり）を蓄積する。

```sql
CREATE TABLE odds_win_history (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    horse_numbers JSONB NOT NULL,
    odds_value DECIMAL(12, 2) NOT NULL,
    popularity INTEGER,
    announcement_time VARCHAR(8),             -- 発表日時 MMDDHHMM（announcement time）
    announcement_timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
    race_date DATE NOT NULL,            -- パーティションキー
    
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, race_date),
    UNIQUE(race_id, horse_numbers, announcement_timestamp, race_date)
) PARTITION BY RANGE (race_date);

-- パーティション定義は [15-partitions.md](15-partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。

### 0B41（時系列オッズ）で odds_win_history を補完する場合

`load-data --phase odds` 実行時、RACE 取得後に **0B41（時系列オッズ・単複枠）** を開き、単勝の時系列のみ `odds_win_history` に追加投入する。

**JVOpen の dataspec と -111 について**: 仕様書 **`docs/references/JVData_Specifications_class.csv` の下部**（「■JV-Link JVOpenメソッドで指定可能なoptionとdataspec（JVData データ種別ID)の関係」）に、option ごとに指定可能な dataspec が記載されている。

| option | 指定可能な dataspec |
|--------|---------------------|
| 1（通常データ） | TOKU, RACE, DIFF, BLOD, SNAP, SLOP, WOOD, YSCH, HOSE, HOYU, COMM, MING, DIFN, BLDN, SNPN, HOSN |
| 2（今週データ） | **TOKU, RACE, TCOV, RCOV, SNAP, TCVN, RCVN, SNPN** のみ |
| 3,4（セットアップ） | TOKU, RACE, DIFF, BLOD, SNAP, …（1 と同様） |

0B41 や 0B11, 0B14, 0B20 は同 CSV の「（２）速報系データ」で使われる**データ種別ID**であり、上記の **JVOpen の dataspec 一覧には含まれない**。そのため `jv_open("0B41", ..., 2)` のように渡すと **return_code=-111（dataspec 不正）** となる。速報データの取得方法は、RACE を option=2 で開いたストリームに含まれるか、JV-Link インターフェース仕様書で確認すること。

- 現状の実装では `jv_open("0B41", fromtime, 2)` を呼んでおり、-111 が返る場合は上記の理由でスキップされる
- 開催当日に時系列オッズを蓄積したい場合は、仕様書で正しい取得方法（RACE に含まれるか、別 dataspec 名）を確認したうえで実装を見直す

---

## 3. payouts（払戻金情報）

JV_HR_PAY構造体に対応する。事後情報としてレース後の払戻金情報を管理する。

```sql
CREATE TABLE payouts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    payout_type VARCHAR(20) NOT NULL,    -- 'win', 'place', 'quinella_bracket', 'quinella', 'wide', 'exacta', 'trio', 'trifecta'
    horse_numbers JSONB NOT NULL,
    payout_amount BIGINT,                 -- 3連単等で億円級になるため BIGINT（単位: 円）
    popularity INTEGER,
    
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, payout_type, horse_numbers)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

**horse_numbers（JSONB 配列）の順序**  
馬番のリスト（例: `[1, 7]`, `[3, 5, 12]`）を JSON 配列として格納する。順序の意味は払戻種別により異なる。

- **馬単（exacta）**: 要素は **[1着馬番, 2着馬番]** の順。順序は固定（入れ替えると別の組み合わせになる）。
- **三連単（trifecta）**: 要素は **[1着馬番, 2着馬番, 3着馬番]** の順。順序は固定。
- **馬連・ワイド・三連複（quinella, wide, trio）**: 着順に意味はないため、ローダーは一意化のため昇順で格納する。単勝・複勝・枠連は 1 要素。

---

## 4. ticket_counts（票数情報）

JV_H1_HYOSU構造体に対応する。各馬の最新の票数を管理する。

```sql
CREATE TABLE ticket_counts (
    id SERIAL PRIMARY KEY,
    race_id VARCHAR(12) NOT NULL REFERENCES races(race_id),
    ticket_type VARCHAR(10) NOT NULL,    -- 単勝(win), 複勝(place)
    horse_numbers JSONB NOT NULL,
    ticket_count BIGINT NOT NULL,
    
    jv_created_date DATE,                -- JV-Dataデータ作成年月日（yyyymmdd形式）
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    UNIQUE(race_id, ticket_type, horse_numbers)
);
```

**インデックス定義**: `schemas/indexes.sql` を参照。

---

## 5. ticket_sales_history（券種別売上履歴）

レースごとの券種別合計票数（売上プール）の推移を記録する。

```sql
CREATE TABLE ticket_sales_history (
    id SERIAL,
    race_id VARCHAR(12) NOT NULL,
    announcement_time TIMESTAMP WITH TIME ZONE NOT NULL,
    
    -- 各券種の合計票数（発表時点のプール）
    win_total BIGINT DEFAULT 0,              -- 単勝(win)合計票数
    place_total BIGINT DEFAULT 0,            -- 複勝(place)合計票数
    quinella_bracket_total BIGINT DEFAULT 0, -- 枠連(quinella_bracket)合計票数
    quinella_total BIGINT DEFAULT 0,        -- 馬連(quinella)合計票数
    wide_total BIGINT DEFAULT 0,             -- ワイド(wide)合計票数
    exacta_total BIGINT DEFAULT 0,           -- 馬単(exacta)合計票数
    trio_total BIGINT DEFAULT 0,             -- 3連複(trio)合計票数
    trifecta_total BIGINT DEFAULT 0,         -- 3連単(trifecta)合計票数
    total_turnover BIGINT DEFAULT 0,         -- 総売上（全券種合計）
    
    created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
    
    PRIMARY KEY (id, announcement_time)
) PARTITION BY RANGE (announcement_time);

-- パーティション定義は [15-partitions.md](15-partitions.md) を参照。DDL は schemas/init.sql を正本とする。
```

**インデックス定義**: `schemas/indexes.sql` を参照。
