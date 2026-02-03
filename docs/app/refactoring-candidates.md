# リファクタリング候補一覧

現状の実装と設計書（02-architecture.md / decisions.md）を踏まえた、リファクタリングの実施状況と残りの候補である。

---

## 1. 実施済み

### 1.1 loaders/masters パッケージ化（元: 約 1,248 行）

1 ファイルに同居していた BR/BN/KS/CH/UM を以下のサブモジュールに分割。

```
loaders/masters/
├── __init__.py      # ファサード・re-export
├── _common.py       # 共通ユーティリティ
├── breeders.py      # 生産者 UPSERT
├── owners.py        # 馬主 UPSERT
├── jockeys.py       # 騎手 UPSERT
├── trainers.py      # 調教師 UPSERT
├── horses.py        # 競走馬 UPSERT
└── stubs.py         # ゴースト挿入
```

`course_records` 関連は設計上「コース関連」のため `loaders/courses.py` に移動。

### 1.2 loaders/races パッケージ化（元: 約 1,586 行）

レース本体と出走馬を以下のサブモジュールに分割。

```
loaders/races/
├── __init__.py      # ファサード・re-export
├── _common.py       # 共通ヘルパ（_hhmm_to_time）
├── core.py          # races UPSERT、build_race_context、flush_race_and_entries
└── entries.py       # race_entries UPSERT、バッチ処理
```

### 1.3 cli パッケージ化（元: 約 531 行）

サブコマンド単位でモジュール分割。

```
cli/
├── __init__.py      # main() と app 定義
├── _common.py       # 共通のロガー設定・ヘルパー
├── init_db.py       # init-db コマンド
├── load_data.py     # load-data コマンド
├── seed.py          # seed-code-masters, refresh-pedigree, apply-views, apply-indexes 等
├── check_stubs.py   # check-stubs コマンド
└── audit.py         # audit-load コマンド
```

### 1.4 orchestration/buffers パッケージ化（元: 約 652 行）

バッファクラスを個別モジュールに分割。

```
orchestration/buffers/
├── __init__.py      # ファサード・re-export
├── _base.py         # 共通の型定義
├── race.py          # RaceBuffer
├── training.py      # TrainingBuffer
├── courses.py       # CoursesBuffer
├── mining.py        # MiningBuffer
├── master.py        # MasterBuffer
└── odds.py          # OddsBuffer
```

### 1.5 orchestration/audit 分離

`orchestration/progress.py` から `audit_load` と `_audit_*` を抽出し、`orchestration/audit.py` として分離。progress.py は 388 行 → 159 行に削減。

### 1.6 core パッケージ作成

基盤モジュールを `core/` パッケージにまとめた。

```
core/
├── __init__.py      # 公開 API の re-export
├── database.py      # DB 接続・スキーマ初期化
├── jra_api.py       # JV-Link COM ラッパー
└── retry.py         # リトライ付き実行
```

### 1.7 data_loader からの upsert 関数移動

`_upsert_course` と `_upsert_training_record` を data_loader から削除し、`loaders.courses` / `loaders.training` に移動。data_loader はこれらの loaders 関数を呼ぶのみ。

### 1.8 定数の集約

data_loader 内の `BATCH_SIZE`, `_ODDS_COMMIT_EVERY_BATCHES`, `_ODDS_PARALLEL_THRESHOLD` などを `orchestration.constants` に集約。

### 1.9 ドキュメント更新

- C06: パーサが `parsers` パッケージに分割済みである旨を反映
- C19: コース・調教が loaders に移行済みである旨を反映
- 02-architecture: 新しいパッケージ構造を反映

### 1.10 jv_data_parser.py の parsers パッケージ統合

`jv_data_parser.py`（125行）を削除し、`parse_record` ディスパッチャを `parsers/__init__.py` に統合。

### 1.11 data_loader の phase 別ハンドラ抽出

`_read_and_save_data` 内のレコード種別ごとの処理を `orchestration/phases/` に抽出。

```
orchestration/phases/
├── __init__.py        # 公開インターフェース
├── _context.py        # PhaseContext クラス（バッファ・統計管理）
└── _handlers.py       # レコード種別ごとのハンドラ関数
```

- `handle_master_record()` - BR/BN/KS/CH/UM/RC
- `handle_race_record()` - RA/SE
- `handle_training_record()` - HC/WC
- `handle_courses_record()` - CS
- `handle_mining_record()` - DM/TM
- `handle_odds_record()` - O1〜O4/HR/H1

data_loader.py: 1,884行 → 1,485行（-399行）

---

## 2. 残りの候補（将来）

### 2.1 RaceBuffer / OddsBuffer の統合

| クラス | 用途 | 統合状態 |
|--------|------|----------|
| RaceBuffer | レース・出走馬（RA/SE） | 作成済（将来統合） |
| OddsBuffer | オッズ・払戻・票数（O1〜O6/HR/H1/H6） | 作成済（将来統合） |

data_loader がまだ自前のリスト＋直接 loaders 呼び出しで処理している部分を、完全にバッファ経由に統一する。

---

## 3. 現在のパッケージ構造

```
src/jvstable/
├── __init__.py
├── py.typed
│
├── cli/                          # CLI サブコマンド
│   ├── __init__.py
│   ├── _common.py
│   ├── init_db.py
│   ├── load_data.py
│   ├── seed.py
│   ├── check_stubs.py
│   └── audit.py
│
├── core/                         # 基盤モジュール
│   ├── __init__.py
│   ├── database.py
│   ├── jra_api.py
│   └── retry.py
│
├── parsers/                      # JV-Data パーサ
│   ├── __init__.py
│   ├── _common.py
│   ├── races.py
│   ├── masters.py
│   ├── training.py
│   ├── courses.py
│   ├── odds.py
│   └── mining.py
│
├── loaders/                      # 永続化
│   ├── __init__.py
│   ├── _common.py
│   ├── courses.py
│   ├── training.py
│   ├── mining.py
│   ├── odds.py
│   ├── masters/                  # マスタ分割
│   │   ├── __init__.py
│   │   ├── _common.py
│   │   ├── breeders.py
│   │   ├── owners.py
│   │   ├── jockeys.py
│   │   ├── trainers.py
│   │   ├── horses.py
│   │   └── stubs.py
│   └── races/                    # レース分割
│       ├── __init__.py
│       ├── _common.py
│       ├── core.py
│       └── entries.py
│
├── orchestration/                # オーケストレーション
│   ├── __init__.py
│   ├── constants.py
│   ├── metrics.py
│   ├── progress.py
│   ├── audit.py
│   ├── buffers/                  # バッファ分割
│   │   ├── __init__.py
│   │   ├── _base.py
│   │   ├── race.py
│   │   ├── training.py
│   │   ├── courses.py
│   │   ├── mining.py
│   │   ├── master.py
│   │   └── odds.py
│   └── phases/                   # フェーズ別ハンドラ
│       ├── __init__.py
│       ├── _context.py
│       └── _handlers.py
│
├── data_loader.py                # オーケストレータ
└── check_stubs.py
```

---

## 4. 関連ドキュメント

- アーキテクチャ: [spec/02-architecture.md](spec/02-architecture.md)
- 決定事項: [decisions.md](decisions.md)
