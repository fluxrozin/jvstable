# リファクタリング実装計画書

本ドキュメントは、[refactoring-prompt-unified.md](./refactoring-prompt-unified.md) の指示に基づき、jvstable プロジェクトのソースコードをリファクタリングするための**実装計画**を定義する。設計フォーカス統合版の Step 1〜5 に沿った作業順序と成果物を明示する。

---

## 目次

1. [現状分析（Before）](#1-現状分析before)  
    - 1.1 依存関係図、1.2 問題点、1.3 ファイル・責務、**1.4 現状の実装詳細（行数・メソッド・呼び出し関係）**
2. [目標構造（After）](#2-目標構造after)
3. [横断的関心事の分離方針](#3-横断的関心事の分離方針)
4. [命名の整理](#4-命名の整理)
5. [移行計画（フェーズ別）](#5-移行計画フェーズ別)  
    - Phase 2 は「2.1 ReadAndSaveOptions」〜「2.5 _prepare_load_config 分割」の具体手順を記載
6. [削除・移動対象一覧](#6-削除移動対象一覧)
7. [検証と品質サイクル](#7-検証と品質サイクル)

---

## 1. 現状分析（Before）

### 1.1 現状の依存関係図

```mermaid
graph TD
    subgraph 現状
        CLI[cli/]
        DataLoader[data_loader.py]
        CheckStubs[check_stubs.py]
        Core[core/]
        Infra[infra/]
        Parsers[parsers/]
        Loaders[loaders/]
        Orch[orchestration/]
        OrchLoaders[orchestration/loaders/]
        OrchBuffers[orchestration/buffers/]
        OrchPhases[orchestration/phases/]
    end

    CLI --> DataLoader
    CLI --> CheckStubs
    CLI --> Core
    Orch --> Core

    DataLoader --> Core
    DataLoader --> Infra
    DataLoader --> Loaders
    DataLoader --> Orch
    DataLoader --> Parsers

    OrchLoaders --> Core
    OrchLoaders --> Orch
    OrchBuffers --> Loaders
    OrchPhases --> Loaders
    OrchPhases --> Orch

    Core -.->|再エクスポート| Infra
    Parsers --> Parsers_common[parsers/_common]
    Loaders --> Core
    Infra --> Core
```

**凡例**: 実線は import 依存、点線は再エクスポート（後方互換のため core が infra を再エクスポート）。

### 1.2 問題点の整理

#### 構造・レイヤー

| 問題 | 詳細 |
|------|------|
| core が infra を再エクスポート | `core/__init__.py` が `JRAVanAPI` を infra から再エクスポートしており、依存の方向が「core → infra」に見える。**後方互換は不要**（リポジトリ内では既に data_loader 等が `jvstable.infra` を直接参照しており、`from jvstable.core import JRAVanAPI` を使っている箇所はない）。Phase 4 で core から再エクスポートを削除する。 |
| check_stubs の配置 | `jvstable/check_stubs.py` がパッケージ直下にあり、cli と orchestration の間に位置する。責務は「監査・データ品質」のため、`orchestration/` または専用の `audit/` に寄せる選択肢あり。**推奨は orchestration/**（既に `orchestration/audit.py` がロード監査を担当しており、check_stubs も「ロード結果の品質チェック」として同列に置ける。変更は check_stubs の移動のみで済む。監査系が増えて責務を分離したくなった段階で、専用の `audit/` パッケージへ切り出しを検討すればよい）。 |
| 型定義の分散 | 共通の型（TypedDict, Protocol, dataclass）が `orchestration/loaders/_config.py`（LoadConfig, PhaseResult）や各モジュールに分散。循環参照回避のため共有用の置き場が未整備。**整備は `core/types.py` の 1 ファイルで足りる**（TypedDict / Protocol / type alias に加え、共有する小さい dataclass もここに置いてよい）。`core/models.py` は、型だけの定義とランタイム用の dataclass・Pydantic を分離したい場合の**任意**の追加とする。 |

#### 内部設計

| 問題 | 詳細 |
|------|------|
| 巨大メソッド | `data_loader._read_and_save_data` が約 340 行・引数 14 個以上。レジューム・ループ・EOF 処理・ログ・進捗が一箇所に集中。 |
| 巨大メソッド | `data_loader.load_race_data` が約 130 行。フェーズ分岐・API 呼び出し・ログが混在。 |
| 引数過多 | `_read_and_save_data` の引数を `ReadAndSaveOptions` のような dataclass にまとめていない。 |
| コールバックの注入方法 | `LoadConfig` に `read_and_save_data`, `wait_for_download`, `load_auxiliary_streams`, `race_exists_cached` が Callable で渡されている。DataLoader のメソッド参照に依存しており、テスト時の差し替えがしづらい。 |

#### 横断的関心事

| 問題 | 詳細 |
|------|------|
| ログの散在 | `data_loader` 内で `logger.info` / `logger.debug` / `logger.warning` が多数。本質的な「読み取り→パース→ハンドラ→保存」の流れが追いにくい。 |
| 進捗・メトリクスの混在 | `_load_progress`, `_save_progress_run`, `_emit_phase_metrics`, `_log_phase_completion` 等が `_read_and_save_data` 内に直接記述。デコレータまたは ExecutionContext で分離可能。 |
| リトライ | `with_retry` は既に core にあり、data_loader / orchestration/loaders で使用。問題は「リトライ対象のブロックが大きい」こと。 |

#### その他

| 項目 | 状況 |
|------|------|
| 50 行超の関数 | `_read_and_save_data`（約 340 行）, `load_race_data`（約 130 行）, `_load_auxiliary_streams`（約 110 行）, `_prepare_load_config`（約 80 行）, `_skip_to_resume_point`（約 35 行）等。 |
| 循環参照 | 現時点で致命的な循環はなし。ただし `orchestration/phases/_handlers` → `loaders`、`orchestration/buffers` → `loaders` の依存は、型を core に寄せるとより安定する。 |
| parsers の純粋性 | parsers は `_common` のみに依存し、外部 I/O に依存していない。維持する。 |

### 1.3 現状のファイル・責務（要約）

| パス | 責務 | 行数目安 |
|------|------|----------|
| `data_loader.py` | データ取得オーケストレーション、設定準備、RACE/COMM 等オープン、レジューム、読み取りループ、EOF 処理 | 約 976 行 |
| `orchestration/loaders/` | フェーズ別「何をどうロードするか」の設定・呼び出し | 各 50〜150 行 |
| `loaders/` | DB への UPSERT 実装 | 分散 |
| `orchestration/buffers/` | レコードのバッファリング、flush 時に loaders を呼ぶ | 分散 |
| `orchestration/phases/` | PhaseContext、ハンドラ（レコード種別→バッファ投入） | 分散 |
| `core/` | database, retry（JRAVanAPI の再エクスポートは削除し、利用箇所は `infra` を直接参照する） | 小〜中 |
| `infra/jra_api.py` | JV-Link COM ラッパー | 中 |
| `parsers/` | バイト列→辞書の純粋変換 | 分散 |
| `check_stubs.py` | 残留ゴースト検知・結果整形 | 約 134 行 |

### 1.4 現状の実装詳細（行数・メソッド・依存）

#### data_loader.py（975 行）のメソッド一覧

| メソッド名 | 行範囲 | 行数 | 概要 |
|------------|--------|------|------|
| `__init__` | 84-101 | 18 | engine / api / _race_id_cache 初期化 |
| `_prepare_load_config` | 103-182 | 80 | incremental 判定・fromtime 計算・LoadConfig 生成 |
| `load_race_data` | 184-314 | 131 | 設定準備・ログ・phase 分岐・JVOpen・load_*_phase 呼び出し・finally jv_close |
| `_load_auxiliary_streams` | 317-462 | 146 | COMM/SLOP/WOOD の jv_open → バッファループ → jv_close |
| `_wait_for_download` | 465-494 | 30 | jv_status ポーリング・ログ |
| `_log_file_progress` | 497-577 | 81 | ファイル切替/最終ファイル時の進捗ログ |
| `_skip_to_resume_point` | 578-611 | 34 | レジューム用に jv_gets で読み飛ばし |
| `_read_and_save_data` | 612-952 | **341** | PhaseContext 生成・レジューム・while ループ（JVGets/パース/ハンドラ/ファイル切替/EOF 処理）・進捗保存・メトリクス |
| `_race_exists` | 954-959 | 6 | SELECT 1 FROM races |
| `_race_exists_cached` | 961-970 | 10 | キャッシュ + Lock 付き _race_exists |
| `_clear_race_id_cache` | 972-974 | 3 | キャッシュクリア |

#### _read_and_save_data の引数（14 個）

| 引数 | 型 | 役割 |
|------|-----|------|
| `readcount` | int | 読み込み予定ファイル数 |
| `courses` | Optional[List[str]] | 競馬場フィルタ |
| `phase` | Literal["races","odds","masters","mining"] | フェーズ |
| `masters_format` | Optional[Literal["old","new"]] | DIFF/DIFN 用パース形式 |
| `current_dataspec` | Optional[str] | ログ用（DIFF/DIFN/RACE） |
| `record_iter` | Optional[Iterator[Tuple[int,Optional[bytes],Optional[str]]]] | テスト用差し替え |
| `total_record_count` | Optional[int] | 進捗表示用 |
| `start_date` | Optional[date] | 日付フィルタ（races） |
| `end_date` | Optional[date] | 日付フィルタ（races） |
| `resume_from_file_index` | Optional[int] | レジューム開始ファイル番号（1-based） |
| `progress_key` | Optional[str] | 進捗保存キー |
| `progress_run_info` | Optional[Dict[str,Any]] | 進捗にマージする run 情報 |
| `progress_file_index_key` | Optional[str] | 進捗内のファイル番号キー（last_file_index_diff 等） |

#### LoadConfig（orchestration/loaders/_config.py、56 行）の構成

- **フィールド**: engine, api, start_date, end_date, phase, courses, use_setup, incremental, fromtime, fromtime_masters, race_fromtime, option, option_masters（**post_init** で設定）
- **コールバック（4 つ）**: read_and_save_data, wait_for_download, load_auxiliary_streams, race_exists_cached  
  いずれも DataLoader のメソッド参照を渡している（`_config.py` では Callable 型で保持）。

#### 呼び出し関係（read_and_save_data を呼ぶ箇所）

| 呼び出し元 | ファイル | 渡す主な引数 |
|------------|----------|--------------|
| load_masters_phase | orchestration/loaders/masters.py | phase=masters, masters_format=old/new, current_dataspec=DIFF/DIFN, progress_file_index_key=last_file_index_diff / last_file_index_difn |
| load_races_phase | orchestration/loaders/races.py | phase=races, current_dataspec=RACE, start_date/end_date, progress_key, progress_run_info |
| load_odds_phase | orchestration/loaders/odds.py | phase=odds, current_dataspec=RACE, progress_key, progress_run_info |
| load_mining_phase | orchestration/loaders/mining.py | phase=mining（record_iter 使用のため read_and_save_data の引数は一部のみ） |

#### data_loader が import している orchestration のシンボル

- **progress**: get_progress_key, load_progress, save_progress_run, clear_progress_run（エイリアス_get_progress_key, _load_progress, _save_progress_run,_clear_progress_run）
- **metrics**: emit_phase_metrics, format_elapsed, log_bottleneck_summary, log_phase_completion, log_processing_summary（同様に_ 付きで利用）
- **phases**: PhaseContext, handle_courses_record, handle_master_record, handle_mining_record, handle_odds_record, handle_race_record, handle_training_record
- **constants**: JV_GETS_BUFFER_SIZE
- **derived_columns**: update_interval_days, update_post_pace_position_4c_ratio, update_post_speed_figure

#### 主要ファイルの行数（実測）

| パス | 行数 |
|------|------|
| data_loader.py | 975 |
| orchestration/loaders/masters.py | 176 |
| orchestration/loaders/races.py | 111 |
| orchestration/loaders/odds.py | 116 |
| orchestration/loaders/mining.py | 102 |
| orchestration/loaders/_config.py | 56 |
| orchestration/phases/_context.py | 252 |
| orchestration/phases/_handlers.py | 331 |
| orchestration/progress.py | 185 |
| orchestration/metrics.py | 261 |
| orchestration/derived_columns.py | 148 |
| orchestration/audit.py | 292 |
| check_stubs.py | 133 |
| loaders/races/entries.py | 984 |
| loaders/races/core.py | 657 |
| parsers/masters.py | 566 |
| parsers/odds.py | 482 |
| parsers/races.py | 464 |
| infra/jra_api.py | 392 |
| core/database.py | 358 |

#### _read_and_save_data 内のブロック構成（行番号目安）

- 612-650:  docstring・局部変数初期化・PhaseContext 生成・ctx.race_exists_cached 設定・レジューム（_skip_to_resume_point）
- 686-709:  return_code > 0 時の「phase=odds スキップリスト」「parse_record」「record_spec によるスキップ分岐」
- 791-809:  ハンドラ呼び出し（handle_master_record, handle_courses_record, ... handle_race_record）
- 811-856:  return_code == -1（ファイル切替）: 進捗保存・_log_file_progress
- 858-943:  return_code == 0（EOF）: 進捗クリア・_log_file_progress・_flush_race_buffer ローカル定義・ctx.finalize・派生カラム・_clear_race_id_cache・_log_bottleneck_summary・_log_processing_summary・_save_progress_run・_log_phase_completion・break
- 883-894:  **EOF 時のみ** `_flush_race_buffer` が _handlers._race_in_date_range を import して定義されている（ループ内で遅延 import）

---

## 2. 目標構造（After）

### 2.1 目標の依存関係図

```mermaid
graph TD
    subgraph 目標
        CLI[cli/]
        DataLoader[data_loader または orchestration/runner]
        Core[core/]
        CoreTypes[core/types.py]
        CoreModels[core/models.py]
        Infra[infra/]
        Parsers[parsers/]
        Loaders[loaders/]
        Orch[orchestration/]
        OrchLoaders[orchestration/loaders/]
        OrchBuffers[orchestration/buffers/]
        OrchPhases[orchestration/phases/]
    end

    CLI --> DataLoader
    CLI --> Core
    CLI --> Orch

    DataLoader --> Core
    DataLoader --> CoreTypes
    DataLoader --> Infra
    DataLoader --> Loaders
    DataLoader --> Orch
    DataLoader --> Parsers

    Orch --> Core
    Orch --> CoreTypes
    OrchLoaders --> Core
    OrchBuffers --> Loaders
    OrchPhases --> Loaders
    OrchPhases --> CoreTypes

    Loaders --> Core
    Parsers --> Parsers_common[parsers/_common]
    Infra --> Core

    Core -.->|core は infra を import しない| Core
```

**ルール**: 下位レイヤー（core, parsers, infra, loaders）は上位（orchestration, data_loader, cli）を import しない。共通の型は `core/types.py` に集約する（必要に応じて `core/models.py` を追加可）。循環を防ぐ。

### 2.2 目標レイヤー構成

```
cli/                      # エントリポイント（コマンド定義のみ）
orchestration/            # 処理の流れ・状態管理
  ├── buffers/            # レコードのバッファリング
  ├── phases/              # フェーズ管理・ハンドラ
  ├── loaders/             # ローダーの設定・組み合わせ（永続化本体は loaders/）
  ├── progress.py          # レジューム用の進捗管理
  ├── metrics.py           # メトリクス収集
  ├── derived_columns.py   # 派生カラムの計算
  └── （必要なら runner.py） # load_race_data の薄いラッパー
loaders/                  # 永続化（DB への UPSERT）
parsers/                  # 純粋な変換（外部依存なし）
core/                     # ドメインに近い共通基盤
  ├── types.py             # 共通の型定義（TypedDict, Protocol, type alias）
  ├── models.py            # 共通のデータモデル（dataclass, 必要なら Pydantic）
  ├── database.py
  └── retry.py
infra/                    # 外部システムとの接続（API、COM、HTTP）
  └── jra_api.py
```

- `data_loader.py`: 残す場合でも「設定準備 + フェーズディスパッチ + 薄い読み取りループ」に縮小し、具体的なログ・進捗・メトリクスは orchestration に委譲する。
- `check_stubs`: 現状のままパッケージ直下でも可。将来的に `orchestration/audit.py` と統合する場合は、`run_check_stubs` を orchestration から呼ぶ形にし、cli は orchestration のみ参照する。

### 2.3 主要な関数・クラス設計（目標）

- **LoadConfig（設定）**: 現状は `orchestration/loaders/_config.py`。引数過多を避けるため、`read_and_save_data` 等のコールバックは「実行コンテキスト」オブジェクトにまとめ、LoadConfig には日付・phase・fromtime 等の純粋な設定のみ持たせる選択肢を検討する。
- **ReadAndSaveOptions**: `_read_and_save_data` の 14 個以上の引数を、dataclass にまとめる（resume_from_file_index, progress_key, progress_run_info, progress_file_index_key, start_date, end_date, courses, phase, masters_format, current_dataspec, record_iter, total_record_count 等）。
- **DataLoader**: 役割を「engine / api の保持」「_prepare_load_config」「load_race_data のエントリ」「_load_auxiliary_streams」「_race_exists_cached」に限定。実際の「読み取りループ」は orchestration の関数に移し、DataLoader はその関数を呼ぶだけにする。
- **読み取りループ**: `read_and_save_loop(engine, api, config, options, ctx: PhaseContext)` のような関数を orchestration に新設し、JVGets の取得・パース・ハンドラ呼び出し・ファイル切替・EOF 処理を担当。進捗保存・ログはデコレータまたは ExecutionContext で注入。

---

## 3. 横断的関心事の分離方針

| 関心事 | 現状 | 適用パターン | 置き場所 |
|--------|------|--------------|----------|
| ログ | data_loader 内に散在 | デコレータ or 共通関数の集約 | 既存 `orchestration/metrics` を活用しつつ、処理開始/完了/ファイル切替は 1 箇所にまとめる |
| 進捗（レジューム） | `_load_progress`, `_save_progress_run` を data_loader 内で直接呼び出し | コンテキストマネージャ or ExecutionContext | `orchestration/progress.py` の `ResumeContext` 的インターフェースを強化し、読み取りループからは「進捗の取得/更新」のみ呼ぶ |
| メトリクス・サマリ | `_emit_phase_metrics`, `_log_phase_completion`, `_log_bottleneck_summary` 等 | ループ外でまとめて呼ぶ or デコレータ | ループ終了時（EOF）に一括で呼ぶブロックを明確にし、orchestration/metrics の関数に委譲 |
| リトライ | `with_retry` で JVOpen/JVGets 等をラップ | 現状維持、ブロックを小さく | リトライ対象を「1 回の JVOpen」「1 回の JVGets」などに限定し、巨大ブロックを避ける |
| 派生カラム計算 | 既に `orchestration/derived_columns` に分離済み | 現状維持 | 変更なし |

**パターン選択**: まずは「ExecutionContext で logger / progress / metrics を束ね、読み取りループに ctx を渡す」形で分離する。デコレータは「関数単位で ON/OFF したい」部分（例: 特定フェーズのタイム計測）に限定して導入する。

---

## 4. 命名の整理

| 現状 | 改善案 | 理由 |
|------|--------|------|
| `orchestration/loaders/` | そのまま、または `orchestration/loader_configs/` | 「何をどうロードするか」の設定・組み合わせであることを明確にするなら `loader_configs`。既存の `loaders/`（永続化）との対比で `orchestration/loaders` も許容される。ドキュメントと `__init__.py` の docstring で責務を明記する。 |
| `LoadConfig.read_and_save_data` 等 | 実行コンテキスト側に移す | 設定オブジェクトから「振る舞い」を減らし、テスト時に差し替えやすくする。 |

リネームは「移行計画」の後半で行い、まずは構造・内部設計の分割を優先する。

---

## 5. 移行計画（フェーズ別）

### Phase 0: 準備（現状の固定・分析の確定）

- [ ] 型チェック: `uv run ty check .` で型ヒントの欠落・矛盾を洗い出し、一覧化する。
- [ ] 既存テストのグリーン確認: `uv run pytest` で全テスト通過を確認する。  
  - 関連テスト: `tests/unit/test_data_loader.py`, `tests/unit/test_data_loader_phases.py`, `tests/integration/test_data_loader_integration.py`, `tests/integration/test_data_loader_snapshot.py` 等。スナップショットや integration の結果を記録する。
- [ ] 依存関係の可視化: `grep "from jvstable" src/jvstable tests` で import 一覧を取得し、本計画書の Mermaid を必要に応じて更新する。
- [ ] 既存バグ・エッジケースの有無: リファクタ対象（data_loader, orchestration/loaders, phases）で未処理のエッジがあれば記録する。

### Phase 1: 型・モデルの集約（循環参照の予防）

- [ ] `core/types.py` を新規作成する。  
  - パッケージ間で共有する TypedDict / Protocol / type alias をここに定義する。共有する小さい dataclass（例: ReadAndSaveOptions）もここに置いてよい（**`core/models.py` は必須ではない**。型だけとランタイム用モデルを分離したい場合のみ後から追加する）。  
  - 既存の `LoadConfig` / `PhaseResult` は orchestration 専用のため、無理に core に移さず `orchestration/loaders/_config.py` に残してよい。新規で複数レイヤーから参照する型から core/types に追加する。  
- [ ] （任意）`core/models.py` は、共有 dataclass が増え「型ヒント用」と「ランタイム用データ」を分けたいときだけ新規作成する。
- [ ] `LoadConfig` のコールバック群を「実行時コンテキスト」に切り出す場合は、Phase 3 と同時に実施する。

**成果物**: `core/types.py`（必須）。`core/models.py` は任意。他モジュールからの import 更新。  
**検証**: `uv run ruff check .` / `uv run ty check .` / `uv run pytest`。

### Phase 2: data_loader の分割（内部設計）

#### 2.1 ReadAndSaveOptions の導入

- [ ] `_read_and_save_data` の 14 引数を dataclass にまとめる。  
  - 置き場所: `core/types.py`（共有する場合）または `orchestration/loaders/_config.py`（orchestration に閉じるなら後者）。  
  - フィールド例: readcount, courses, phase, masters_format, current_dataspec, record_iter, total_record_count, start_date, end_date, resume_from_file_index, progress_key, progress_run_info, progress_file_index_key。
- [ ] `_read_and_save_data(self, readcount, courses, *, phase=..., ...)` を `_read_and_save_data(self, options: ReadAndSaveOptions)` に変更し、内部で options の属性を参照する。

#### 2.2 読み取りループの orchestration への抽出

- [ ] 新規モジュールを用意する。  
  - 候補: `orchestration/read_loop.py` または `orchestration/phases/read_loop.py`。  
  - 関数名例: `read_and_save_loop(engine, api, options: ReadAndSaveOptions, race_exists_cached: Callable[[Any, str], bool], ...) -> None`。  
  - 引数には「api（JVGets を呼ぶ）」「options」「race_exists_cached」を渡し、PhaseContext の生成はループ側で行う（engine, phase, start_date, end_date, courses, current_dataspec, masters_format は options から取得）。
- [ ] 移動するブロック（現状の行番号目安）:  
  - PhaseContext 生成〜レジューム完了（668-686）  
  - while True 全体（688-952）  
  - ループ内の「return_code > 0」のパース・スキップ・ハンドラ呼び出し（707-809）  
  - 「return_code == -1」の進捗保存・_log_file_progress（811-856）  
  - 「return_code == 0」の EOF 処理（858-943）。ただし `_flush_race_buffer` は read_loop 側で定義し、`_race_in_date_range` は orchestration/phases/_handlers から import する（data_loader 内の遅延 import を解消）。
- [ ] 進捗・メトリクスは現状どおり read_loop 内で progress/metrics の関数を呼んでもよい（Phase 3 で分離する）。  
  - 呼び出し: save_progress_run, clear_progress_run, log_bottleneck_summary, log_processing_summary, log_phase_completion。  
  - 派生カラム（update_interval_days 等）・_clear_race_id_cache は、read_loop の引数で「phase=races 時の後処理コールバック」として渡すか、read_loop の戻り値で「phase と ctx」を返し呼び出し元で実行する形にできる。
- [ ] `data_loader._read_and_save_data` は「ReadAndSaveOptions を組み立て → PhaseContext に渡す race_exists_cached を self._race_exists_cached に設定 → read_and_save_loop を呼ぶ」だけにする。  
  - 必要なら、read_and_save_loop のシグネチャで「post_eof_callback（phase=races 時の派生カラム＋キャッシュクリア）」を受け取る形にし、DataLoader がそれを渡す。

#### 2.3 load_race_data の整理

- [ ] フェーズ分岐は既存の load_masters_phase / load_races_phase / load_odds_phase / load_mining_phase に委譲したままとする。  
- [ ] ログ（取得対象の説明・データ取得開始）は現状のまま data_loader に残すか、または orchestration/metrics や専用の「開始ログ」関数に寄せる。

#### 2.4 _load_auxiliary_streams の分割

- [ ] COMM/SLOP/WOOD の 1 ストリーム分の処理を private 関数に切り出す。  
  - 例: `_process_auxiliary_stream(self, dataspec: str, record_spec: str, fromtime_aux: str, option: int, handler, use_training_batch: bool, use_courses_batch: bool) -> int`（戻り値は処理件数）。  
  - 現状 358-443 行の「for dataspec, record_spec, ... in streams」の 1 イテレーション分をこの関数にまとめる。
- [ ] `_load_auxiliary_streams` は fromtime_aux の計算と、上記関数を 3 回（COMM/SLOP/WOOD）呼ぶだけにする。

#### 2.5 _prepare_load_config の分割

- [ ] incremental かつ phase=masters 時の fromtime_masters 計算（132-139 行）を `_compute_fromtime_masters(self) -> str` のような関数に抽出。  
- [ ] incremental かつ phase!=masters 時の actual_start_date / get_max_race_date（142-146 行）を `_resolve_incremental_start_date(self, start_date, end_date) -> date` に抽出。  
- [ ] fromtime / race_fromtime の計算（150-160 行）はそのままか、1 関数にまとめる。

**成果物**: 分割後の `data_loader.py`（目標: 500 行以下）、`orchestration/read_loop.py`（または `orchestration/phases/read_loop.py`）、必要なら `core/types.py` の ReadAndSaveOptions。  
**検証**: 単体テスト・統合テストの追加（境界値・EOF・レジューム）、`uv run pytest`。既存の `tests/unit/test_data_loader*.py` および `tests/integration/test_data_loader_*.py` が通ることを確認する。

### Phase 3: 横断的関心事の分離

- [ ] 進捗の読み書きを、`orchestration/progress` のコンテキストマネージャまたは明確な API に集約する。読み取りループからは「現在の再開位置の取得」「ファイル切替時の保存」のみを呼ぶ。
- [ ] メトリクス・ログの「 phase 完了時サマリ」を、ループ終了後の 1 ブロックにまとめ、`orchestration/metrics` の関数を呼ぶだけにする。
- [ ] （任意）デコレータ `@with_phase_metrics` などを導入し、`read_and_save_loop` の前後で経過時間・件数を記録する。

**成果物**: progress / metrics の利用箇所の整理、必要ならデコレータの追加。  
**検証**: `uv run pytest`（特にレジューム・EOF のテスト）。

### Phase 4: 構造の最終調整

- [ ] `core/__init__.py` から `JRAVanAPI` の再エクスポートを**削除する**（後方互換は不要。リポジトリ内では既に `infra` を直接参照しているため、修正は core の `__all__` と import 文の削除のみでよい）。
- [ ] `check_stubs` を **orchestration 配下**に移す（推奨）。`src/jvstable/check_stubs.py` → `src/jvstable/orchestration/check_stubs.py` に移動し、旧ファイル削除・import 更新。現状のまま残す場合はこの項目をスキップする。
- [ ] 命名の整理: `orchestration/loaders` を `loader_configs` にリネームする場合は、ここで一括で行い、import とテストを更新する。
- [ ] 各パッケージの `__init__.py` で公開シンボルを明示し、関数シグネチャ（型付き）を揃える。

**成果物**: ディレクトリ・import の確定、`__all__` の整備。  
**検証**: `uv run ruff check .` / `uv run ruff format .` / `uv run ty check .` / `uv run pytest`。

### Phase 5: ドキュメント・削除の確認

- [ ] 本計画書の「削除・移動対象一覧」に従い、移動後に残った旧ファイル・空ディレクトリが無いか確認し、あれば削除する。
- [ ] [deep-refactoring-guide.md](./deep-refactoring-guide.md) および [refactoring-prompt-unified.md](./refactoring-prompt-unified.md) への参照を、必要に応じて更新する。
- [ ] リファクタリング中に発見した既存バグ・エッジケースがあれば、設計改善案と合わせて記録する。

---

## 6. 削除・移動対象一覧

- **Phase 1 時点**: 新規作成のみ。削除なし。
- **Phase 2**: 読み取りループを orchestration に抽出した後も、`data_loader.py` は残す（中身を縮小するだけ）。削除対象なし。
- **Phase 4**:  
  - `core/__init__.py` から JRAVanAPI の再エクスポートを削除する（現状、`from jvstable.core import JRAVanAPI` を使っている箇所はリポジトリ内にないため、core 側の修正のみでよい）。  
  - `check_stubs` を orchestration に移動する場合:  
    - 移動: `src/jvstable/check_stubs.py` → `src/jvstable/orchestration/check_stubs.py`。  
    - 更新するファイル:  
      - `src/jvstable/cli/check_stubs.py`: `from jvstable.check_stubs import ...` → `from jvstable.orchestration.check_stubs import ...`  
      - `src/jvstable/cli/__init__.py`: `from jvstable.check_stubs import ...` および re-export を `jvstable.orchestration.check_stubs` に変更  
      - `tests/unit/test_cli.py`: パッチパス `jvstable.cli.check_stubs.run_check_stubs` 等 → `jvstable.orchestration.check_stubs.run_check_stubs` 等  
      - `tests/unit/test_check_stubs.py`: `from jvstable.check_stubs import ...` → `from jvstable.orchestration.check_stubs import ...`  
      - `tests/unit/test_database_design.py`: `from jvstable.check_stubs import _STUB_DAYS_THRESHOLD` → `from jvstable.orchestration.check_stubs import ...`  
      - `tests/integration/test_check_stubs_integration.py`: `from jvstable.check_stubs import run_check_stubs` → `from jvstable.orchestration.check_stubs import ...`  
    - 旧ファイル `src/jvstable/check_stubs.py` を削除する。
- **リネーム時**: `orchestration/loaders/` → `orchestration/loader_configs/` にリネームした場合、`orchestration/loaders/` ディレクトリを削除し、新ディレクトリのみ残す。

**削除対象の最終チェックリスト**（実施後に確認）:

- [ ] 移動元の旧ファイルが残っていないか
- [ ] 空になったディレクトリが残っていないか
- [ ] `__init__.py` の re-export が古いパスを参照していないか

---

## 7. 検証と品質サイクル

- 各 Phase 完了時および PR 前に、以下を実行する。
  - **Lint**: `uv run ruff check .`
  - **Format**: `uv run ruff format .`
  - **Type check**: `uv run ty check .`
  - **Test**: `uv run pytest`
- リファクタリングしたモジュールには、境界条件（空入力、EOF、レジューム、不正レコード）を網羅する pytest を追加する。
- 結合テスト・スナップショットテストは、既存の `tests/integration` を活用し、リファクタ前後の挙動が一致することを確認する。

---

## 変更履歴

| 日付 | 内容 |
|------|------|
| 2025-02-04 | 初版作成。現状分析・目標構造・移行計画・削除対象を定義。 |
| 2025-02-04 | 実際の実装に基づき詳細化。1.4 現状の実装詳細（data_loader メソッド一覧・行数・_read_and_save_data 引数・LoadConfig・呼び出し関係・主要ファイル行数・ループ内ブロック構成）を追加。Phase 2 を 2.1〜2.5 に細分化（ReadAndSaveOptions、read_and_save_loop 抽出、_load_auxiliary_streams/_prepare_load_config 分割）。Phase 0 の関連テスト一覧、Phase 4 の check_stubs 移動時の更新ファイル一覧を追記。 |
