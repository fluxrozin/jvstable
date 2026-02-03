# データソース仕様

JV-Link を正本としたデータソースの仕様、option/phase の使い分け、レコード種別、増分取得の仕様を定義する。

---

## 1. データソースの方針

### 1.1 正本と副本

| 種別 | データソース | 位置付け |
|------|-------------|---------|
| **正本（Primary Source）** | JV-Link (JV-Data) | すべてのデータの第一ソース。JRA-VAN Data Lab. SDK を通じて取得 |
| **副本（Secondary Source）** | Web スクレイピング | JV-Data に存在しない項目の補完用。将来拡張として検討 |

### 1.2 設計原則

- JV-Data を正本とし、外部データはあくまで補完用の副本と位置付ける
- 外部サイトの仕様変更によるシステム停止リスクを最小化する（Fail-Soft 設計）
- スクレイピングは利用規約を遵守し、サーバー負荷に配慮した設計とする

---

## 2. JV-Link の option 引数

JV-Link の `JVOpen` メソッドの `option` 引数を使い分け、取得対象を制御する。

| option | 名称 | 用途 | CLI オプション |
|--------|------|------|----------------|
| 1 | 通常 | fromtime で指定した期間のレース・マスタ増分を取得 | （既定） |
| 2 | 速報系 | 開催当日のオッズ・変更情報を指定間隔で取得 | （将来） |
| 4 | セットアップ・サイレント | RACE は 1986 年以降の全履歴を一括ストリーム。DIFN はマスタ全件 | `--setup` |

### 2.1 初回構築時

`--setup` を指定すると option=4 で取得する。

```bash
# マスタ（全件）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 1986-01-01 --phase masters --setup

# レース・オッズ・マイニング（全履歴）
uv run python -m jvstable.cli load-data --start-date 1986-01-01 --end-date 2025-12-31 --setup
```

### 2.2 通常更新時

`--setup` なしで期間を指定すると option=1 で増分取得する。

```bash
uv run python -m jvstable.cli load-data --start-date 2025-01-01 --end-date 2025-12-31
```

---

## 3. phase の使い分け

`load-data` の `--phase` オプションで取得対象を制御する。

| phase | 取得対象 | データ種別 | 保存先 |
|-------|---------|-----------|--------|
| **省略** | races → odds → mining を順に実行 | - | - |
| **masters** | マスタ（DIFF → DIFN） | UM, KS, CH, BN, BR | horses, jockeys, trainers, owners, breeders |
| **races** | レース・出走馬 | RA, SE, CS, HC, WC | races, race_entries, courses, training_records |
| **odds** | オッズ・払戻・票数 | O1〜O4, HR, H1 | odds, odds_win_history, payouts, ticket_counts |
| **mining** | マイニング予想 | DM, TM | dm_mining_predictions, tm_mining_predictions |

### 3.1 推奨する実行順序

1. **masters** を最初に実行（騎手名・調教師名の冗長化に必要）
2. **races** → **odds** → **mining** の順（または `--phase` 省略で一連実行）

---

## 4. 増分取得（--incremental）

`--incremental` を指定すると、DB に記録した水準以降のデータのみを取得する。

### 4.1 水準の管理

| 対象 | 水準の取得方法 |
|------|---------------|
| races / odds / mining | `races.date` の MAX |
| masters | `etl_watermarks` テーブルの `last_fetched_at` |

### 4.2 動作

- 開始日は DB の水準で自動決定（`--start-date` は無視される）
- 終了日（`--end-date`）は必須
- 空 DB で `--incremental` を指定するとエラー

```bash
# DB の最大日付〜指定終了日まで取得
uv run python -m jvstable.cli load-data --start-date 2020-01-01 --end-date 2025-02-03 --incremental
```

---

## 5. レコード種別一覧

### 5.1 蓄積系レコード

| レコードID | 名称 | 構造体 | 提供タイミング | 投入対象 |
|:---:|--------|--------|--------------|---------|
| RA | レース詳細 | JV_RA_RACE | 木曜〜 | ✅ |
| SE | 馬毎レース情報 | JV_SE_RACE_UMA | 木曜〜 | ✅ |
| HR | 払戻 | JV_HR_PAY | レース後 | ✅ |
| H1 | 票数1 | JV_H1_HYOSU_ZENKAKE | 確定後 | ✅ |
| H6 | 票数6 | JV_H6_HYOSU_SANRENTAN | 確定後 | ❌（投入しない） |
| O1 | オッズ1（単複枠） | JV_O1_ODDS_TANFUKUWAKU | 発売中 | ✅ |
| O2 | オッズ2（馬連） | JV_O2_ODDS_UMAREN | 発売中 | ✅ |
| O3 | オッズ3（ワイド） | JV_O3_ODDS_WIDE | 発売中 | ✅ |
| O4 | オッズ4（馬単） | JV_O4_ODDS_UMATAN | 発売中 | ✅ |
| O5 | オッズ5（3連複） | JV_O5_ODDS_SANREN | 発売中 | ❌（投入しない） |
| O6 | オッズ6（3連単） | JV_O6_ODDS_SANRENTAN | 発売中 | ❌（投入しない） |
| UM | 競走馬マスタ | JV_UM_UMA | 随時 | ✅ |
| KS | 騎手マスタ | JV_KS_KISYU | 随時 | ✅ |
| CH | 調教師マスタ | JV_CH_CHOKYOSI | 随時 | ✅ |
| BR | 生産者マスタ | JV_BR_BREEDER | 随時 | ✅ |
| BN | 馬主マスタ | JV_BN_BANUSI | 随時 | ✅ |
| CS | コース情報 | JV_CS_COURSE | 随時 | ✅ |
| HC | 坂路調教 | JV_HC_HANRO | 毎日 | ✅ |
| WC | ウッドチップ調教 | JV_WC_WOOD | 毎日 | ✅ |
| DM | タイム型マイニング予想 | JV_DM_INFO | 前日〜当日 | ✅ |
| TM | 対戦型マイニング予想 | JV_TM_INFO | 前日〜当日 | ✅ |

### 5.2 速報系レコード

| レコードID | 名称 | 構造体 | 提供タイミング | 備考 |
|:---:|--------|--------|--------------|------|
| WH | 馬体重 | JV_WH_BATAIJYU | 当日発表時 | race_entries に反映 |
| WE | 天候馬場状態 | JV_WE_WEATHER | 随時 | races に反映（速報時のみ） |
| AV | 出走取消・競走除外 | JV_AV_INFO | 発生時 | race_entries に反映 |
| JC | 騎手変更 | JV_JC_INFO | 発生時 | race_entries に反映 |
| TC | 発走時刻変更 | JV_TC_INFO | 発生時 | races に反映 |
| CC | コース変更 | JV_CC_INFO | 発生時 | races に反映 |

---

## 6. 将来拡張：スクレイピング

JV-Data に存在しない項目を補完するためのスクレイピングは、将来拡張として検討する。

詳細は [../extension/scraping/](../extension/scraping/) を参照する。

### 6.1 対象候補

- 馬場指数・他社指数
- コース物理特性（直線距離・高低差等）
- 厩舎コメント詳細

### 6.2 設計原則

- JV-Data を正本、スクレイピングは副本
- 取得失敗時もメイン処理を止めない（Fail-Soft）
- レート制限（Sleep）を実装し、サーバー負荷に配慮

---

## 7. 関連ドキュメント

- プロダクト仕様: [01-product.md](01-product.md)
- アーキテクチャ: [02-architecture.md](02-architecture.md)
- ETL 概要: [../../database/40-etl-overview.md](../../database/40-etl-overview.md)
- レコード別 ETL: [../../database/41-etl-records.md](../../database/41-etl-records.md)
- JV-Data 仕様書: [../../database/materials/](../../database/materials/)
