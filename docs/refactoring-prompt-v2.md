# リファクタリング指示プロンプト v2（jvlink-bridge + Python 統合版）

このコードベース（`jvlink-bridge/` および `src/jvstable/`）を対象に、
設計品質と保守性を改善するリファクタリングを実施する。
コーディングスタイルは ruff（Python）および IDE 自動整形（C#）に任せる。

---

## 現状のコードベース概要

### プロジェクト構成

```
jvstable/
├── jvlink-bridge/              # C# ブリッジ（32bit Windows Forms）
│   ├── Program.cs              # エントリポイント + 3つの Form クラス（1,180行）
│   ├── JVLinkWrapper.cs        # COM ラッパー（354行）
│   ├── AxJVLink.cs             # ActiveX ホスト（30行）
│   └── jvlink-bridge.csproj    # .NET 10.0, win-x86
│
├── src/jvstable/               # Python ETL アプリケーション
│   ├── cli/                    # CLI エントリポイント（12コマンド）
│   ├── core/                   # 共通基盤（types, models, retry）
│   ├── infra/                  # 外部接続（DB, JV-Link, ダンプリーダー, エラーログ）
│   ├── orchestration/          # 処理フロー制御
│   │   ├── buffers/            # バッチバッファ（7種）
│   │   ├── phases/             # フェーズハンドラ
│   │   ├── phase_loaders/      # フェーズ設定・ロード制御
│   │   ├── read_loop.py        # 読み取りループ（659行）
│   │   ├── derived_columns.py  # 派生カラム計算
│   │   ├── check_stubs.py      # ゴーストレコード検知
│   │   ├── progress.py         # レジューム進捗管理
│   │   ├── metrics.py          # メトリクス収集
│   │   ├── audit.py            # 整合性チェック
│   │   └── constants.py        # バッチサイズ定数
│   ├── parsers/                # JV-Data パーサー（11モジュール）
│   ├── loaders/                # DB 永続化（UPSERT）
│   │   ├── masters/            # マスタ系（horses, jockeys, trainers, owners, breeders, stubs）
│   │   └── races/              # レース系（races, entries）
│   ├── scraping/               # Web スクレイピング
│   │   └── sites/              # netkeiba, keibabook
│   ├── admin_ui/               # 管理 UI（FastAPI + Jinja2）
│   ├── data_loader.py          # ETL メインクラス（771行）
│   ├── api.py                  # リアルタイム API（FastAPI）
│   └── exceptions.py           # カスタム例外
│
├── schemas/                    # DB スキーマ定義（init.sql が正本）
├── alembic/                    # マイグレーション（1リビジョン：ベースライン）
├── tests/
│   ├── unit/                   # ユニットテスト（62ファイル）
│   └── integration/            # 結合テスト（17ファイル）
└── docs/                       # ドキュメント
```

### ETL データフロー

```
JV-Link COM (32bit)
  ↓ C# bridge (jvlink-bridge.exe dump)
JSONL ファイル (data/dump/)
  ↓ DumpFileIterator (infra/dump_reader.py)
run_read_loop() (orchestration/read_loop.py)
  ↓ parse_record() (parsers/__init__.py)
handle_*_record() (orchestration/phases/_handlers.py)
  ↓ Buffer.add() (orchestration/buffers/)
Buffer.flush()
  ↓ upsert_*_batch() (loaders/)
PostgreSQL
```

### 実行モード（jvlink-bridge）

| モード | コマンド | 用途 | JVInit |
|--------|---------|------|--------|
| dump | `jvlink-bridge.exe dump <args>` | 単発バッチ（未使用） | 毎回 |
| multi-dump | `jvlink-bridge.exe multi-dump <app_id>` | 連続バッチ（load-data） | 1回 |
| bridge | `jvlink-bridge.exe`（引数なし） | リアルタイム（realtime） | コマンド経由 |

**モード名のリネーム候補**: 単発 dump は multi-dump に置き換わり未使用のため、実質 2 モード体制である。名前も実態に合わせてリネームすべきである。

| 現在 | 提案 | 理由 |
|------|------|------|
| multi-dump | **batch** | 「multi」は廃止済み dump との対比でしかなく、一括処理という本質を表す batch が適切 |
| bridge | **interactive** | アプリ自体が jvlink-bridge なのにモード名も bridge は循環的。対話操作という特性を表す interactive が適切 |
| dump | 削除 | multi-dump（batch）に完全に置き換わっており、コードを残す理由がない |

---

## Part 1: 現状の問題点

### 1.1 C# 側（jvlink-bridge）の問題

#### God File: `Program.cs`（1,180行）

`Program.cs` に 4つのクラスが詰め込まれている:

| クラス | 行数 | 責務 |
|--------|------|------|
| `DumpArgs` | 8行 | ダンプ引数レコード |
| `DumpForm` | 293行 | 単発ダンプモード |
| `MultiDumpForm` | 480行 | マルチダンプモード |
| `BridgeForm` | 257行 | ブリッジ（対話）モード |
| `Program` | 65行 | エントリポイント |

**問題**:

- 1ファイルに 3つの Form クラスが混在し、見通しが悪い
- `DumpForm` と `MultiDumpForm` の間にダウンロード待機・JVRead ループ・JSONL 書き出しの **大量のコード重複** がある
- 各 Form が `JVLinkWrapper` を直接生成しており、テスト困難

#### コード重複の具体例

`DumpForm` と `MultiDumpForm` で以下のメソッドがほぼ同一:

- `StartDownloadWait()` / `OnDownloadTick()` — ダウンロード完了待機
- `ScheduleNextRead()` / `DoRead()` — BeginInvoke 経由の JVRead ループ
- `WriteMeta()` / `WriteRecord()` / `WriteFileSwitch()` / `WriteEof()` — JSONL 出力

#### その他の問題

- マジックナンバーの散在（`bufferSize = 110000` 等）
- エラーコードの分岐が手動（仕様書参照が必要な数値リテラル）

### 1.2 Python 側の問題

#### God Class: `DataLoader`（`data_loader.py`, 771行）

```python
class DataLoader:
    load_race_data()            # 161行 — フェーズ管理 + ダンプ管理 + 進捗管理
    _process_auxiliary_stream() # 108行 — 補助ストリーム処理
    _get_or_create_dump()       #  52行 — ダンプファイル管理
    _prepare_load_config()      #  45行 — 設定準備
    _read_and_save_data()       #  40行 — データ読み書き制御
    _wait_for_download()        #  31行 — ダウンロード待機
```

**問題**:

- ダンプファイル管理、フェーズ実行、進捗管理、ダウンロード待機が 1クラスに混在
- `load_race_data()` が 161行で、条件分岐が深い
- I/O（JV-Link API 呼び出し）とビジネスロジックが密結合

#### God Function: `run_read_loop()`（`read_loop.py`, 472行）

1つの関数に以下のすべてが詰め込まれている:

- レコード読み取りループ
- return_code による分岐（正常読み取り / ファイル切替 / EOF）
- レコード種別のパース・ディスパッチ
- フェーズ別スキップロジック
- 進捗管理・レジューム
- ログ出力・メトリクス
- バッファのフラッシュ

#### 長大なハンドラ関数

`orchestration/phases/_handlers.py`（510行）:

| 関数 | 行数 | 問題 |
|------|------|------|
| `handle_race_record()` | 114行 | RA/SE 分岐 + 日付フィルタ + バッファ管理が混在 |
| `handle_odds_record()` | 72行 | O1-O6/HR/H1-H6 の長い分岐チェーン |
| `handle_jg_record()` | 67行 | 直接 SQL 実行あり |

#### JRAVanAPI の多責務（`infra/jra_api.py`, 757行）

- ブリッジプロセス管理（起動・監視・クリーンアップ）
- ダンププロセス管理（起動・結果回収）
- JV-Link API メソッドラッパー
- 後方互換メソッド（行676-756, `NotImplementedError` のみ）

#### その他の問題

- `log_file_progress()` が 11パラメータ（構造化すべき）
- マジックナンバー（`option=4`, `option=1`）が定数化されていない
- 後方互換コードが放置されている（`jra_api.py` 末尾）
- `_handlers.py` にコメントアウトコードが残存

### 1.3 テストコードの問題

#### God File: 巨大テストファイル

| ファイル | 行数 | 問題 |
|----------|------|------|
| `tests/unit/test_orchestration_buffers.py` | 1,452行 | 7種のバッファクラスのテストが1ファイルに集約 |
| `tests/unit/test_admin_ui_extended.py` | 1,365行 | admin_ui の複数モジュールのテストが1ファイルに集約 |
| `tests/unit/test_jra_api_extended.py` | 821行 | カバレッジ向上用の拡張テスト |
| `tests/unit/test_read_loop_extended.py` | 792行 | カバレッジ向上用の拡張テスト |
| `tests/unit/test_database_extended.py` | 755行 | カバレッジ向上用の拡張テスト |

#### ヘルパー関数の重複

共通化すべきヘルパーが各テストファイルに個別定義されている:

| ヘルパー | 重複箇所 | 推奨配置先 |
|---------|----------|-----------|
| `_make_mock_api()` | integration テスト 5ファイル | `tests/integration/conftest.py` |
| `_setup_race_with_entries()` | integration テスト 3ファイル | `tests/integration/conftest.py` |
| `_make_dump_result()` | unit テスト 4ファイル | `tests/conftest.py` |
| `_make_engine()`, `_make_config()` | unit テスト複数ファイル | `tests/conftest.py` |

#### 循環インポート回避の skip

`loaders.odds` 関連で4ファイルが `pytest.skip()` で回避している:

- `tests/unit/test_loaders_odds_upsert.py`
- `tests/unit/test_loaders_odds_prepare.py`
- `tests/unit/test_loaders_odds_extended.py`
- `tests/integration/test_odds_extra_integration.py`

根本原因は `loaders.odds` と `orchestration` の循環参照であり、テスト側の対症療法ではなく本体側の循環インポート解消が必要である。

#### 共通テストユーティリティの不在

- `tests/helpers.py` や `tests/factories.py` 等の共通モジュールが存在しない
- fixture と非 fixture のヘルパーが各ファイル内のプライベート関数として散在
- テスト追加のたびにコピー＆ペーストが発生する構造になっている

### 1.4 横断的な問題

- ログ出力・進捗管理・メトリクス収集がコア処理に散在
- エラーハンドリングのパターンが不統一（例外 / None 返却 / 警告ログ）
- テストカバレッジにばらつき（`run_read_loop()` のような巨大関数はテスト困難）

---

## Part 2: 設計原則（リファクタリングの指針）

### 2.1 構造設計

1. **責務の分離**: 1ファイル = 1つの明確な責務、1クラス = 1つの責務
2. **副作用の隔離**: I/O（ファイル、DB、COM、プロセス起動）は境界に押し出す
3. **依存の方向**: 常に一方向（循環禁止）、具体ではなく抽象に依存
4. **コード重複の排除**: 共通パターンは基底クラスまたはユーティリティに抽出

### 2.2 関数設計

- **1関数 = 1つのこと**: 動詞1つで説明できること
- **30行を超えたら分割を検討**: インデントが3段以上なら抽出
- **引数は3つ以下が理想**: 4つ以上なら dataclass でまとめる
- **戻り値は構造化**: 複数値を返すなら dataclass / NamedTuple

### 2.3 クラス設計

- **クラスを使うべきとき**: 状態を持ち、その状態に対する操作がある
- **使うべきでないとき**: データ保持のみ → `dataclass`、状態なし → 関数
- **継承より合成**: Protocol + 依存注入を優先

### 2.4 dataclass vs Pydantic の使い分け

| 用途 | 推奨 | 理由 |
|------|------|------|
| 内部データ保持（不変） | `@dataclass(frozen=True, slots=True)` | 軽量・高速 |
| 外部入力のバリデーション | `pydantic.BaseModel` | 堅牢性 |
| 大量データのバルク処理 | `NamedTuple` or `slots=True` dataclass | メモリ効率 |

### 2.5 依存性の注入

```python
# ❌ 内部で依存を生成
def load_users():
    conn = psycopg2.connect(DATABASE_URL)
    return conn.execute("SELECT * FROM users")

# ✅ 依存を注入
def load_users(conn: Connection) -> list[User]:
    return conn.execute("SELECT * FROM users")
```

---

## Part 3: ターゲットアーキテクチャ

### 3.1 C# 側のターゲット構造

```
jvlink-bridge/
├── Program.cs                  # エントリポイント（モード選択のみ）
├── DumpArgs.cs                 # コマンドライン引数レコード
├── Forms/
│   ├── BatchForm.cs            # batch モード（旧 MultiDumpForm / load-data 用）
│   └── InteractiveForm.cs      # interactive モード（旧 BridgeForm / realtime 用）
├── Core/
│   ├── JVLinkWrapper.cs        # COM ラッパー（現状維持）
│   ├── AxJVLink.cs             # ActiveX ホスト（現状維持）
│   ├── ReadLoop.cs             # JVRead ループ（共通化）
│   ├── JsonlWriter.cs          # JSONL 出力（共通化）
│   └── DownloadWaiter.cs       # ダウンロード待機（共通化）
├── Constants.cs                # 定数（バッファサイズ、エラーコード等）
└── jvlink-bridge.csproj
```

**要点**:

- 未使用の `DumpForm`（単発 dump）を削除し、2 モード構成に整理
- `MultiDumpForm` → `BatchForm`、`BridgeForm` → `InteractiveForm` にリネーム
- 共通処理（JVRead ループ、JSONL 出力、ダウンロード待機）を `Core/` に抽出
- マジックナンバーを `Constants.cs` に集約

### 3.2 Python 側のターゲット構造

```
src/jvstable/
├── cli/                        # エントリポイント（コマンド定義のみ）
│   ├── __init__.py             # main()
│   ├── __main__.py
│   ├── _common.py              # 共通ヘルパー
│   ├── audit.py                # check-integrity
│   ├── check_stubs.py          # check-stubs
│   ├── init_db.py              # init-db
│   ├── load_data.py            # load-data
│   ├── realtime.py             # realtime
│   ├── scrape.py               # scrape
│   └── seed.py                 # seed 系コマンド
│
├── core/                       # ドメインに近い共通基盤
│   ├── types.py                # 型定義（TypedDict, Protocol, type alias, Literal）
│   ├── models.py               # データモデル（dataclass）
│   ├── constants.py            # 定数（JV-Link オプション、バッチサイズ等）← 新設
│   ├── retry.py                # リトライユーティリティ
│   └── database.py             # DB 接続管理 ← infra/ から移動
│
├── infra/                      # 外部システム接続
│   ├── jra_api.py              # JV-Link COM ラッパー（プロセス管理を分離）
│   ├── dump_reader.py          # JSONL ダンプファイル読み取り
│   └── error_logging.py        # error_logs テーブル書き込み
│
├── orchestration/              # 処理フロー制御
│   ├── data_loader.py          # ETL メインクラス ← ルートから移動・分割
│   ├── read_loop.py            # 読み取りループ ← 分割・責務整理
│   ├── record_router.py        # レコード種別ディスパッチ ← 新設
│   ├── progress.py             # レジューム進捗管理
│   ├── metrics.py              # メトリクス収集
│   ├── derived_columns.py      # 派生カラム計算
│   ├── check_stubs.py          # ゴーストレコード検知
│   ├── audit.py                # 整合性チェック
│   ├── constants.py            # バッチサイズ定数 → core/constants.py に統合検討
│   ├── buffers/                # バッチバッファ
│   │   ├── _base.py
│   │   ├── breeding.py
│   │   ├── courses.py
│   │   ├── master.py
│   │   ├── mining.py
│   │   ├── odds.py
│   │   ├── race.py
│   │   └── training.py
│   ├── phases/                 # フェーズハンドラ
│   │   ├── _context.py
│   │   └── _handlers.py        # ← 分割検討（race/odds/masters 等）
│   └── phase_loaders/          # フェーズ設定
│       ├── _config.py
│       ├── masters.py
│       ├── mining.py
│       ├── odds.py
│       ├── pedigree.py
│       └── races.py
│
├── parsers/                    # 純粋変換（外部依存なし）
│   ├── __init__.py             # parse_record() ディスパッチャ
│   ├── _common.py              # 共通ユーティリティ
│   ├── breeding.py
│   ├── courses.py
│   ├── masters.py
│   ├── mining.py
│   ├── odds.py
│   ├── races.py
│   ├── schedule.py
│   ├── speed_report.py
│   └── training.py
│
├── loaders/                    # 永続化（DB UPSERT）
│   ├── _common.py
│   ├── breeding.py
│   ├── courses.py
│   ├── mining.py
│   ├── odds.py
│   ├── schedule.py
│   ├── speed_report.py
│   ├── training.py
│   ├── masters/
│   │   ├── _common.py
│   │   ├── breeders.py
│   │   ├── horses.py
│   │   ├── jockeys.py
│   │   ├── owners.py
│   │   ├── stubs.py
│   │   └── trainers.py
│   └── races/
│       ├── _common.py
│       ├── core.py
│       └── entries.py
│
├── scraping/                   # Web スクレイピング
│   ├── browser.py
│   ├── profiles.py
│   ├── vpn.py
│   └── sites/
│       ├── keibabook.py
│       └── netkeiba.py
│
├── admin_ui/                   # 管理 UI
│   ├── app.py
│   ├── routes/
│   ├── services/
│   └── templates/
│
├── api.py                      # リアルタイム API
└── exceptions.py               # カスタム例外
```

### 3.3 テスト側のターゲット構造

```
tests/
├── conftest.py                    # 共通 fixture（db_engine 等）
├── helpers.py                     # 共通テストヘルパー（新設）
│                                  #   make_mock_api(), make_dump_result() 等
├── unit/
│   ├── buffers/                   # バッファ系テスト（分割後）
│   │   ├── test_master_buffer.py
│   │   ├── test_race_buffer.py
│   │   ├── test_odds_buffer.py
│   │   ├── test_mining_buffer.py
│   │   ├── test_training_buffer.py
│   │   ├── test_breeding_buffer.py
│   │   └── test_courses_buffer.py
│   ├── admin_ui/                  # admin_ui テスト（分割後）
│   │   ├── test_routes.py
│   │   ├── test_services.py
│   │   └── test_templates.py
│   ├── test_parsers_*.py          # パーサー系（現状維持）
│   ├── test_loaders_*.py          # ローダー系（現状維持）
│   └── ...
└── integration/
    ├── conftest.py                # integration 用共通 fixture
    │                              #   mock_api, race_with_entries 等を集約
    └── ...
```

**要点**:

- `tests/helpers.py` に非 fixture の共通ヘルパーを集約し、コピー＆ペーストを排除
- 巨大ファイル（1,000行超）はテスト対象ごとにサブディレクトリへ分割
- `conftest.py` に共通 fixture を集約し、各ファイルのローカル定義を削除

### 3.4 依存の方向（守るべきルール）

```
cli/
 └──→ orchestration, core, infra（設定）

orchestration/
 ├── data_loader.py    ──→ infra, phase_loaders, progress, metrics
 ├── phase_loaders/    ──→ read_loop, loaders, buffers, phases
 ├── read_loop.py      ──→ record_router, parsers, progress
 ├── record_router.py  ──→ phases/_handlers
 ├── phases/_handlers  ──→ buffers, loaders（flush 経由）
 └── buffers/          ──→ loaders（flush 時に UPSERT）

loaders/
 └──→ core（database, types のみ）

parsers/
 └──→（依存なし、純粋変換）

core/
 └──→（最小限の外部依存のみ）

infra/
 └──→ core（database 等）
```

**重要**: 下位レイヤーが上位レイヤーを import してはならない。

```
禁止方向:
  parsers ──✗──→ loaders, orchestration
  loaders ──✗──→ orchestration
  core    ──✗──→ infra, orchestration, cli
```

---

## Part 4: 具体的なリファクタリング指示

### 4.1 C# — Program.cs の分割

#### Step 1: Form クラスを個別ファイルに分離

`Program.cs` を以下のように分割する:

```
Program.cs          → Program.cs（エントリポイントのみ、~65行）
DumpForm            → Forms/DumpForm.cs
MultiDumpForm       → Forms/MultiDumpForm.cs
BridgeForm          → Forms/BridgeForm.cs
DumpArgs            → DumpArgs.cs
```

#### Step 2: 共通処理の抽出

`DumpForm` と `MultiDumpForm` で重複するロジックを共通クラスに抽出:

```csharp
// Core/ReadLoop.cs — JVRead ループの共通実装
internal sealed class ReadLoop
{
    private readonly JVLinkWrapper _jvLink;
    private readonly JsonlWriter _writer;
    private readonly int _bufferSize;

    // BeginInvoke 経由の読み取りスケジューリング
    public void ScheduleNextRead(Form hostForm, Action onComplete) { ... }

    // 1件読み取り → JSONL 出力
    public ReadResult DoRead() { ... }
}
```

```csharp
// Core/JsonlWriter.cs — JSONL 出力の共通実装
internal sealed class JsonlWriter : IDisposable
{
    public void WriteMeta(int returnCode, int readCount, int downloadCount) { ... }
    public void WriteRecord(int returnCode, string base64Data, string filename) { ... }
    public void WriteFileSwitch(string filename) { ... }
    public void WriteEof() { ... }
}
```

```csharp
// Core/DownloadWaiter.cs — ダウンロード待機の共通実装
internal sealed class DownloadWaiter
{
    public void Start(int totalCount, Action onComplete) { ... }
    // Timer による定期チェック
}
```

#### Step 3: 定数の集約

```csharp
// Constants.cs
internal static class Constants
{
    public const int DefaultBufferSize = 110_000;
    public const int DownloadCheckIntervalMs = 1000;
    // JV-Link return codes
    public const int RC_Success = 0;
    public const int RC_FileSwitch = -1;
    public const int RC_Eof = -2;
    // ...
}
```

### 4.2 Python — `run_read_loop()` の分割

**現状**: 472行の God Function

#### Step 1: レコードルーティングの分離

```python
# orchestration/record_router.py（新設）

@dataclass(frozen=True, slots=True)
class RoutingResult:
    """レコードルーティングの結果"""
    handled: bool
    skipped: bool = False
    reason: str = ""

def route_record(
    record_spec: str,
    parsed: dict[str, Any],
    phase_ctx: PhaseContext,
    options: ReadAndSaveOptions,
) -> RoutingResult:
    """レコード種別に応じてハンドラにディスパッチする"""
    handler = _HANDLER_MAP.get(record_spec)
    if handler is None:
        return RoutingResult(handled=False, skipped=True, reason=f"unknown: {record_spec}")
    handler(parsed, phase_ctx, options)
    return RoutingResult(handled=True)
```

#### Step 2: ファイル切替・EOF 処理の分離

```python
# run_read_loop() 内のファイル切替処理を関数化
def _handle_file_switch(
    filename: str,
    progress: ProgressTracker,
    metrics: MetricsCollector,
) -> None:
    """ファイル切替時の処理（進捗更新・ログ出力）"""
    progress.mark_file_complete(filename)
    metrics.log_file_progress(filename)
```

#### Step 3: スキップロジックの分離

```python
def _should_skip_record(
    record_spec: str,
    phase: PhaseLiteral,
    options: ReadAndSaveOptions,
) -> bool:
    """フェーズ・設定に基づいてレコードをスキップすべきか判定する"""
    ...
```

#### Step 4: 分割後の `run_read_loop()` のイメージ

```python
def run_read_loop(
    record_iter: Iterator[tuple[int, bytes, str]],
    phase_ctx: PhaseContext,
    options: ReadAndSaveOptions,
    progress: ProgressTracker,
    metrics: MetricsCollector,
) -> ReadLoopResult:
    """読み取りループのメイン制御（50行以内を目標）"""
    for return_code, data, filename in record_iter:
        if return_code == RC_FILE_SWITCH:
            _handle_file_switch(filename, progress, metrics)
            continue
        if return_code == RC_EOF:
            break

        record_spec = extract_record_spec(data)
        if _should_skip_record(record_spec, options.phase, options):
            continue

        parsed = parse_record(data)
        if parsed is None:
            metrics.increment_parse_errors()
            continue

        route_record(record_spec, parsed, phase_ctx, options)
        metrics.increment_processed()
        progress.update(filename, metrics.processed_count)

    phase_ctx.flush_all()
    return ReadLoopResult(processed=metrics.processed_count)
```

### 4.3 Python — `DataLoader` の責務分離

#### Step 1: ダンプファイル管理の分離

```python
# infra/dump_manager.py（新設）または infra/jra_api.py に統合

@dataclass
class DumpRequest:
    dataspec: str
    fromtime: str
    option: int

@dataclass
class DumpResult:
    path: Path
    read_count: int
    download_count: int

class DumpManager:
    """ダンプファイルの作成・取得・再利用を管理する"""
    def get_or_create(self, request: DumpRequest) -> DumpResult: ...
    def cleanup(self, path: Path) -> None: ...
```

#### Step 2: `load_race_data()` の分割

```python
# 現状: 161行の巨大メソッド
# 目標: 各フェーズの実行を小さなメソッドに分割

class DataLoader:
    def load_race_data(self, phase: PhaseLiteral, ...) -> None:
        """フェーズごとのデータロードを実行する（制御のみ）"""
        config = self._prepare_load_config(phase, ...)
        dump = self._get_or_create_dump(config)
        self._execute_phase(config, dump)

    def _execute_phase(self, config: LoadConfig, dump: DumpResult) -> None:
        """1フェーズ分の読み取り・保存を実行する"""
        record_iter = DumpFileIterator(dump.path)
        run_read_loop(record_iter, config.phase_ctx, config.options, ...)
```

### 4.4 Python — `_handlers.py` の分割

**現状**: 510行に全レコード種別のハンドラが集約

#### 分割案

```
orchestration/phases/
├── _context.py              # PhaseContext（現状維持）
├── _handlers.py             # handle_* 関数の再エクスポート（後方互換）
├── race_handler.py          # handle_race_record() — RA/SE 処理
├── masters_handler.py       # handle_master_record() — UM/KS/CH/BN/BR
├── odds_handler.py          # handle_odds_record() — O1-O6/HR/H1-H6
├── mining_handler.py        # handle_mining_record() — DM/TM
├── training_handler.py      # handle_training_record() — HC/WC
├── course_handler.py        # handle_course_record() — CS/RC
├── breeding_handler.py      # handle_breeding_record() — HN
└── schedule_handler.py      # handle_schedule_record() — YS
```

#### `handle_race_record()` の分割例

```python
# orchestration/phases/race_handler.py

def handle_race_record(parsed: dict, ctx: PhaseContext, options: ReadAndSaveOptions) -> None:
    record_spec = parsed["record_spec"]
    if record_spec == "RA":
        _handle_ra(parsed, ctx, options)
    elif record_spec == "SE":
        _handle_se(parsed, ctx, options)

def _handle_ra(parsed: dict, ctx: PhaseContext, options: ReadAndSaveOptions) -> None:
    """RA レコード（レース情報）の処理"""
    ...  # 30行以内

def _handle_se(parsed: dict, ctx: PhaseContext, options: ReadAndSaveOptions) -> None:
    """SE レコード（出馬表）の処理"""
    ...  # 30行以内
```

### 4.5 Python — `JRAVanAPI` の責務分離

#### 分割案

```python
# infra/jra_api.py — API メソッドのみ残す
class JRAVanAPI:
    def __init__(self, process_manager: BridgeProcessManager): ...
    def dump_data(self, ...) -> DumpResult: ...
    def jv_open(self, ...) -> OpenResult: ...
    def jv_read(self, ...) -> ReadResult: ...
    def jv_close(self) -> None: ...

# infra/bridge_process.py（新設）— プロセスライフサイクル管理
class BridgeProcessManager:
    def ensure_running(self) -> None: ...
    def send_command(self, cmd: dict) -> dict: ...
    def cleanup(self) -> None: ...
```

### 4.6 Python — デッドコード・後方互換コードの削除

コードベース全体を調査した結果、以下の削除候補が確認されている。

#### 削除候補一覧

| # | ファイル | 行 | 種別 | 内容 | 備考 |
|---|---------|-----|------|------|------|
| 1 | `infra/jra_api.py` | 676-756 | 後方互換 | `get_race_list()`, `get_race_result()`, `get_odds()`, `get_horse_info()` — すべて `NotImplementedError` のみ | テストで `NotImplementedError` の確認あり → テストも同時に削除 |
| 2 | `infra/jra_api.py` | 658-674 | 後方互換 | `jv_set_ui_properties()` — `NotImplementedError` のみ | 同上 |
| 3 | `__init__.py` | 47-48 | 未使用関数 | `hello()` — `"Hello from jvstable!"` を返すだけ | 呼び出し元なし。完全に削除可能 |
| 4 | `__init__.py` | 3-44 | 後方互換 re-export | `from jvstable import create_engine_from_env` 等の re-export | 本体コードからの利用なし（テスト・外部からも未使用）。`jvstable.infra.database` から直接 import すべき |
| 5 | `orchestration/read_loop.py` | 51-53 | 不要変数 | `_pythoncom = None` — コメントで「C# ブリッジ移行により不要」と明記 | 完全に削除可能 |
| 6 | `orchestration/constants.py` | 33 | 未使用定数 | `COM_GC_INTERVAL = 200` — COM GC 間隔 | 参照箇所なし。COM は C# 側に移行済み |
| 7 | `loaders/training.py` | 170-245 | 未使用関数 | `upsert_training_record()` — 単件 UPSERT | 本体未使用。`loaders/__init__.py` が re-export、テストのみ使用。バッチ版 `upsert_training_records_batch()` に統一すべき |
| 8 | `loaders/__init__.py` | 31, 57 | 未使用 re-export | `upsert_training_record` の re-export | 上記 #7 の削除に伴い削除 |

#### 対応方針

- **#1〜3, #5〜6**: 無条件で削除する。関連テストがあれば同時に削除する
- **#4**: re-export を削除し、テストが `from jvstable.infra.database import ...` を直接使うように更新する。ただし外部パッケージからの利用がないことを確認すること
- **#7〜8**: `upsert_training_record()` を削除し、テストを `upsert_training_records_batch()` に統一する

### 4.7 Python — 定数の集約

```python
# core/constants.py（新設）
from enum import IntEnum

class JVLinkOption(IntEnum):
    """JV-Link JVOpen の option パラメータ"""
    STANDARD = 1       # 通常（セットアップ含む）
    DIFF_ONLY = 2      # 差分のみ
    SETUP_DIALOG = 3   # セットアップダイアログ表示
    NO_DIALOG = 4      # ダイアログなし

class ReturnCode(IntEnum):
    """JVRead の戻り値"""
    EOF = 0
    SUCCESS = 1         # 正常読み取り（rc > 0）
    FILE_SWITCH = -1
    DOWNLOAD_WAIT = -3
```

### 4.8 Python — `log_file_progress()` のパラメータ整理

**現状**: 11パラメータ

```python
# ❌ 現状
def log_file_progress(logger, phase, filename, record_count, ...):  # 11個
    ...

# ✅ 構造体にまとめる
@dataclass(frozen=True, slots=True)
class FileProgress:
    phase: str
    filename: str
    record_count: int
    elapsed_seconds: float
    records_per_second: float
    ...

def log_file_progress(logger: Logger, progress: FileProgress) -> None:
    ...
```

### 4.9 テスト — ヘルパー関数の共通化

#### Step 1: 共通テストヘルパーモジュールの新設

```python
# tests/helpers.py（新設）— テスト間で共有する非 fixture ヘルパー

from unittest.mock import MagicMock

def make_mock_api(**overrides: object) -> MagicMock:
    """JRAVanAPI のモックを生成する"""
    api = MagicMock()
    # 共通の設定...
    for key, value in overrides.items():
        setattr(api, key, value)
    return api

def make_dump_result(
    path: str = "dummy.jsonl",
    read_count: int = 10,
    download_count: int = 0,
) -> DumpResult:
    """DumpResult のテスト用ファクトリ"""
    ...
```

#### Step 2: integration 用 conftest への共通 fixture 集約

```python
# tests/integration/conftest.py に追加

@pytest.fixture
def mock_api():
    """JRAVanAPI のモック（integration テスト共通）"""
    return make_mock_api()

@pytest.fixture
def race_with_entries(db_engine):
    """レース＋出走馬のセットアップ（integration テスト共通）"""
    ...
```

#### Step 3: 各テストファイルからローカルヘルパーを削除

重複定義を削除し、`tests/helpers.py` または `conftest.py` の共通実装を使用するように変更する。

### 4.10 テスト — 巨大テストファイルの分割

#### `test_orchestration_buffers.py`（1,452行）の分割

```
tests/unit/buffers/
├── __init__.py
├── test_master_buffer.py       # MasterBuffer のテスト
├── test_race_buffer.py         # RaceBuffer のテスト
├── test_odds_buffer.py         # OddsBuffer のテスト
├── test_mining_buffer.py       # MiningBuffer のテスト
├── test_training_buffer.py     # TrainingBuffer のテスト
├── test_breeding_buffer.py     # BreedingBuffer のテスト
└── test_courses_buffer.py      # CoursesBuffer のテスト
```

#### `test_admin_ui_extended.py`（1,365行）の分割

```
tests/unit/admin_ui/
├── __init__.py
├── test_routes.py              # ルーティング・エンドポイントのテスト
├── test_services.py            # サービス層のテスト
└── test_templates.py           # テンプレートレンダリングのテスト
```

### 4.11 テスト — 循環インポートの根本解消

`loaders.odds` 関連の4ファイルで `pytest.skip()` している循環インポートは、
本体側のリファクタリング（4.2〜4.6）で依存方向が整理されれば自然に解消される見込みである。

**対応方針**:

1. Phase 4〜6 のリファクタリング完了後に循環インポートの解消を確認する
2. 解消されていれば `pytest.skip()` を削除し、テストを有効化する
3. 解消されていなければ、`loaders/odds.py` の依存を整理して解消する

---

## Part 5: 横断的関心事の分離

### 5.1 ログ出力

**現状**: `run_read_loop()` や `handle_*_record()` 内にログ呼び出しが散在

**方針**: structlog のコンテキスト機能を活用し、ログはハンドラの外側で制御する。
コア処理内では `logger.debug()` 程度に留め、大量ログは metrics に任せる。

### 5.2 進捗管理（レジューム）

**現状**: `progress.py` は分離済みだが、`run_read_loop()` 内に進捗更新コードが散在

**方針**: `ProgressTracker` を `run_read_loop()` の引数として注入し、更新ポイントを最小化する。
テスト時はノーオペレーション実装を注入可能にする。

```python
class ProgressTracker(Protocol):
    def update(self, filename: str, count: int) -> None: ...
    def mark_file_complete(self, filename: str) -> None: ...

class NoopProgressTracker:
    """テスト用のノーオペレーション実装"""
    def update(self, filename: str, count: int) -> None: pass
    def mark_file_complete(self, filename: str) -> None: pass
```

### 5.3 メトリクス収集

**現状**: `metrics.py` に集約されているが、呼び出しが `run_read_loop()` 内に多数

**方針**: メトリクスも Protocol で抽象化し、テスト時は差し替え可能にする。

### 5.4 エラーハンドリング

**方針**:

| レイヤー | 戦略 |
|---------|------|
| `parsers/` | パースエラー時は `None` を返す（Fail-Soft） |
| `loaders/` | DB エラーはトランザクション単位でロールバック + error_logs に記録 |
| `orchestration/` | 個別レコードのエラーは記録して継続、致命的エラーは上位に伝播 |
| `cli/` | 例外をキャッチして終了コードを返す |

---

## Part 6: 作業手順

**重要: テストコードのリファクタリングは、本体のリファクタリングがすべて完了してから行う。**
本体リファクタリング中は、既存テストが「正しさの検証手段」として機能する必要がある。
テストと本体を同時に変更すると、どちらの変更が原因で壊れたか判別できなくなる。

### 前半: 本体リファクタリング（テストは変更しない）

#### Phase 0: 準備

1. 現在のテストがすべて通ることを確認（`uv run pytest`）
2. 型チェック（`uv run ty check .`）のベースラインを記録
3. リント（`uv run ruff check .`）のベースラインを記録

#### Phase 1: C# — Program.cs の分割 [低リスク]

1. `DumpArgs` を `DumpArgs.cs` に分離
2. `DumpForm` を `Forms/DumpForm.cs` に分離
3. `MultiDumpForm` を `Forms/MultiDumpForm.cs` に分離
4. `BridgeForm` を `Forms/BridgeForm.cs` に分離
5. `Program.cs` をエントリポイントのみに縮小
6. ビルド確認（`dotnet build`）
7. `Constants.cs` を作成し、マジックナンバーを定数化

#### Phase 2: C# — 共通処理の抽出 [中リスク]

1. `JsonlWriter` を抽出（`DumpForm` / `MultiDumpForm` の Write* メソッド）
2. `DownloadWaiter` を抽出（ダウンロード待機ロジック）
3. `ReadLoop` を抽出（JVRead ループ + BeginInvoke スケジューリング）
4. `DumpForm` / `MultiDumpForm` を共通クラス利用に書き換え
5. ビルド・動作確認

#### Phase 3: Python — 定数・型の整理 [低リスク]

1. `core/constants.py` を作成（JVLink オプション、return code 等）
2. `orchestration/constants.py` の内容を統合検討
3. `log_file_progress()` のパラメータを dataclass 化
4. 後方互換コード（`jra_api.py` 末尾）を使用箇所確認の上で削除
5. テスト実行・型チェック

#### Phase 4: Python — `run_read_loop()` の分割 [高リスク]

1. `record_router.py` を新設（ルーティングロジック抽出）
2. スキップ判定を関数化（`_should_skip_record()`）
3. ファイル切替処理を関数化（`_handle_file_switch()`）
4. `run_read_loop()` を 50行以内に縮小
5. 既存テスト（`test_read_loop_extended.py` 等）が通ることを確認
6. 新しいモジュールのテストを追加

#### Phase 5: Python — `DataLoader` の責務分離 [高リスク]

1. `data_loader.py` を `orchestration/data_loader.py` に移動
2. ダンプファイル管理を分離
3. `load_race_data()` をフェーズ実行メソッドに分割
4. `_process_auxiliary_stream()` を分割
5. CLI の import パスを更新
6. 既存テスト（`test_data_loader*.py`）が通ることを確認

#### Phase 6: Python — `_handlers.py` の分割 [中リスク]

1. レコード種別ごとにハンドラファイルを分離
2. `_handlers.py` を再エクスポートモジュールとして残す（後方互換）
3. `handle_race_record()` 内の RA/SE 処理を分割
4. `handle_jg_record()` 内の直接 SQL 実行を loader に移動
5. テスト実行

#### Phase 7: Python — `JRAVanAPI` の責務分離 [中リスク]

1. `bridge_process.py` を新設（プロセス管理を分離）
2. `JRAVanAPI` を API メソッドのみに縮小
3. テスト実行

#### Phase 8: 本体リファクタリング完了確認 [ゲート]

1. 全テスト実行（`uv run pytest`）— すべてパスすること
2. 型チェック（`uv run ty check .`）
3. リント（`uv run ruff check .`）
4. **ここまでの変更をコミットし、本体リファクタリングの完了を確定する**

### 後半: テストコードのリファクタリング（本体は変更しない）

**前提**: Phase 8 で本体リファクタリングが完了し、全テストがパスしていること。
後半では本体コードには一切手を加えない。テストの変更後も同じテスト結果が維持されることを保証する。

#### Phase 9: テスト — ヘルパー共通化 [低リスク]

1. `tests/helpers.py` を新設し、重複ヘルパーを集約（`_make_mock_api()`, `_make_dump_result()` 等）
2. `tests/integration/conftest.py` に共通 fixture を追加（`_setup_race_with_entries()` 等）
3. 各テストファイルからローカルヘルパーを削除し、共通実装に差し替え
4. テスト実行で全件パス確認（テスト結果が Phase 8 と一致すること）

#### Phase 10: テスト — 巨大ファイルの分割 [低〜中リスク]

1. `test_orchestration_buffers.py`（1,452行）をバッファクラスごとに分割
2. `test_admin_ui_extended.py`（1,365行）をモジュールごとに分割
3. テスト実行で全件パス確認（テスト結果が Phase 8 と一致すること）

#### Phase 11: テスト — 循環インポート skip の解消

1. `loaders.odds` の循環インポートが Phase 4〜6 で解消されたか確認
2. 解消されていれば `pytest.skip()` を削除し、テストを有効化（4ファイル）
3. 解消されていなければ `loaders/odds.py` の依存を整理（本体側の修正が必要な場合はここで行う）
4. テスト実行で全件パス確認

#### Phase 12: 仕上げ

1. 全テスト実行（`uv run pytest`）
2. 型チェック（`uv run ty check .`）
3. リント（`uv run ruff check .`）
4. 不要ファイル・空ディレクトリの削除確認
5. import の整合性確認

---

## 出力

### 出力形式の指定

- **依存関係図は Mermaid 形式（`graph TD`）で出力**する
- 問題のある依存関係は赤で示す

### 出力項目

1. **Before**: 現状の依存関係図（Mermaid）と問題点（構造・内部設計・横断的関心事）
2. **After**: 提案する構造と依存関係図（Mermaid）、主要な関数/クラスの設計
3. **横断的関心事**: 分離すべき箇所と適用パターン
4. **移行計画**: Phase ごとの変更内容と確認手順
5. **削除対象**: 移動後に削除すべき旧ファイルのリスト
6. **既存バグ**: リファクタリング過程で発見した論理的なバグがあれば報告

### ファイル移動・削除のルール

```
1. 新しいファイルを作成
2. import 文を全箇所で更新
3. テストが通ることを確認
4. 旧ファイルを削除
5. 空になったディレクトリも削除
```

**注意**: エージェントモードでは既存ファイルを無視して新規作成することがある。
移動が完了したら、必ず旧ファイルの削除を確認すること。

### 構造の判断基準

- 「この機能を消すとき、1フォルダ削除で済むか？」
- 「外部サービスを差し替えるとき、`infra/` の1ファイル変更で済むか？」
- 「`parsers/` は外部に一切依存していないか？」
- 「`core/` に外部 API 呼び出しが混入していないか？」
- 「1関数を単体テストできるか？」
- 「外部依存をモックなしでテストできるか？」
