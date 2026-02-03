# Python リファクタリング指示プロンプト（設計フォーカス統合版）

このコードベースの設計を改善してください。
コーディングスタイルはruff/blackに任せるので無視してください。

---

## Part 1: 構造設計（ファイル・フォルダ・レイヤー）

### 設計原則

1. **責務の分離**: 1ファイル = 1つの明確な責務
2. **副作用の隔離**: I/O（ファイル、DB、API）は境界に押し出す
3. **依存の方向**: 常に一方向（循環禁止）、具体ではなく抽象に依存

### レイヤー構成

```
cli/            # エントリポイント（コマンド定義のみ）
orchestration/  # 処理の流れ・状態管理
loaders/        # 永続化（DB への UPSERT）
parsers/        # 純粋な変換（外部依存なし）
core/           # ドメインに近い共通基盤（database, retry）
infra/          # 外部システムとの接続（API、ファイルI/O）
```

### 依存の方向（守るべきルール）

```
cli/
 └──→ orchestration, loaders, core

orchestration/
 └──→ loaders, core

loaders/
 └──→ core

parsers/
 └──→ (依存なし、純粋変換)

core/
 └──→ (最小限の外部依存のみ)

infra/
 └──→ core（必要なら）
```

**重要**: 下位レイヤーが上位レイヤーをimportしてはならない。

### 循環参照の回避

レイヤーを細かく分けると循環参照（Circular Import）が発生しやすい。
共通の型定義は専用モジュールに隔離する。

```
core/
├── types.py      # 共通の型定義（TypedDict, Protocol, type alias）
├── models.py     # 共通のデータモデル（dataclass, Pydantic）
├── database.py
└── retry.py
```

```python
# ❌ 循環参照が起きやすい
# loaders/races.py
from orchestration.buffers import RaceBuffer  # orchestration が loaders を使うのに逆方向

# ✅ 型定義を分離して回避
# core/types.py
class RaceRecord(TypedDict):
    race_id: str
    name: str

# loaders/races.py
from core.types import RaceRecord  # 下位レイヤーのみ参照

# orchestration/buffers/race.py
from core.types import RaceRecord  # 同じく下位のみ参照
```

### 構造の判断基準

- 「この機能を消すとき、1フォルダ削除で済むか？」
- 「外部サービスを差し替えるとき、1ファイルの変更で済むか？」
- 「parsersは外部に一切依存していないか？」
- 「core/に外部API呼び出しが混入していないか？」

---

## Part 2: 内部設計（関数・クラス）

### 関数設計

#### 基本原則

- **1関数 = 1つのこと**: 動詞1つで説明できること
- **入力 → 出力を明確に**: 引数から戻り値への変換
- **副作用の分離**: I/Oを行う関数と純粋な計算を分ける

#### 分割基準

- 20行を超えたら分割を検討
- インデントが3段以上になったら抽出
- コメントで「ここから〇〇」と書きたくなったら関数化

#### 引数の設計

- 3つ以下が理想、4つ以上なら dataclass でまとめる
- フラグ引数は避ける → 別関数 or 設定オブジェクト

```python
# ❌ フラグ引数
def save(data, dry_run=False, verbose=False):
    ...

# ✅ 設定オブジェクト
@dataclass
class SaveOptions:
    dry_run: bool = False
    verbose: bool = False

def save(data, options: SaveOptions = SaveOptions()):
    ...
```

#### 戻り値の設計

- 複数の値を返すなら dataclass / NamedTuple
- Noneを返すより例外を投げる（エラー時）

```python
# ❌ タプルで返す
def parse(text) -> tuple[str, int, list]:
    return name, count, items

# ✅ 構造化
@dataclass
class ParseResult:
    name: str
    count: int
    items: list[str]
```

#### dataclass vs Pydantic の使い分け

| 用途 | 推奨 |
|------|------|
| 内部のデータ保持（状態変更なし） | `@dataclass(frozen=True, slots=True)` |
| 外部入力のパース・バリデーション | `pydantic.BaseModel` |
| JSON/APIレスポンスの変換 | `pydantic.BaseModel` |
| パフォーマンス重視の内部処理 | `dataclass` または `NamedTuple` |

```python
# ✅ parsers/ では Pydantic でバリデーション
from pydantic import BaseModel, field_validator

class RaceRecord(BaseModel):
    race_id: str
    name: str
    distance: int
    
    @field_validator("distance")
    @classmethod
    def validate_distance(cls, v):
        if v <= 0:
            raise ValueError("distance must be positive")
        return v

# ✅ 内部処理では dataclass で軽量に
@dataclass(frozen=True, slots=True)
class ProcessedRace:
    race_id: str
    normalized_name: str
```

### クラス設計

#### クラスを使うべきとき

- 状態を持ち、その状態に対する操作がある
- ライフサイクル（初期化→使用→破棄）がある

#### クラスを使うべきでないとき

- データを保持するだけ → `dataclass`
- 状態なし・1メソッドのみ → 関数で十分

```python
# ❌ 不要なクラス
class DataProcessor:
    def process(self, data):
        return transform(data)

# ✅ 関数で十分
def process_data(data):
    return transform(data)

# ✅ クラスが適切（状態 + 操作）
class Buffer:
    def __init__(self, max_size: int):
        self._items: list = []
        self._max_size = max_size
    
    def add(self, item) -> None:
        self._items.append(item)
        if len(self._items) >= self._max_size:
            self.flush()
    
    def flush(self) -> list:
        items, self._items = self._items, []
        return items
```

#### 責務の分離

```python
# ❌ 複数の責務
class User:
    def __init__(self, name, email):
        self.name = name
        self.email = email
    def save_to_db(self): ...       # 永続化
    def send_welcome_email(self): ... # 通知

# ✅ 責務ごとに分離
@dataclass
class User:
    name: str
    email: str

class UserRepository:
    def save(self, user: User) -> None: ...

class UserNotifier:
    def send_welcome(self, user: User) -> None: ...
```

#### 継承より合成

```python
# ✅ Protocol + 注入
class Writer(Protocol):
    def write(self, message: str) -> None: ...

class AppLogger:
    def __init__(self, writer: Writer):
        self._writer = writer
    
    def log(self, message: str) -> None:
        self._writer.write(f"[LOG] {message}")
```

### 依存性の注入

#### 原則

- 外部依存（DB、API、ファイル）は引数で受け取る
- 関数/クラス内部で外部リソースを生成しない

```python
# ❌ 内部で依存を生成
def load_users():
    conn = psycopg2.connect(DATABASE_URL)
    return conn.execute("SELECT * FROM users")

# ✅ 依存を注入
def load_users(conn: Connection) -> list[User]:
    return conn.execute("SELECT * FROM users")
```

#### Protocol による抽象化

```python
class DataSource(Protocol):
    def fetch(self, query: str) -> list[dict]: ...

# 本番用 / テスト用どちらも受け入れる
def get_users(source: DataSource) -> list[User]:
    return [User(**row) for row in source.fetch("SELECT * FROM users")]
```

### 内部設計の判断基準

- 「この関数/クラスは何？」に一言で答えられるか
- 「この関数を単体テストできるか？」
- 「外部依存をモックなしでテストできるか？」

---

## Part 3: 横断的関心事の分離

ログ、レジューム、リトライ、メトリクスなどはスパゲッティ化の主犯。
コア処理から分離する。

### アンチパターン

```python
# ❌ 本質的な処理が付随機能に埋もれている
def process_records(records):
    logger.info(f"Starting: {len(records)} records")
    progress = load_progress()
    start_idx = progress.get("last_index", 0)
    
    for i, record in enumerate(records[start_idx:], start_idx):
        try:
            result = transform(record)  # ← 本来やりたいこと
            save_progress({"last_index": i})
            metrics.increment("processed")
            logger.debug(f"Processed: {i}")
        except Exception as e:
            logger.error(f"Failed: {e}")
            metrics.increment("errors")
            if should_retry(e):
                retry_queue.append(record)
    
    logger.info("Completed")
```

### パターン1: デコレータで分離

```python
# ✅ 横断的関心事をデコレータに
@with_logging
@with_retry(max_attempts=3)
@with_metrics("process_record")
def process_record(record) -> Result:
    return transform(record)  # 本質だけ
```

```python
# デコレータの実装例
def with_logging(func):
    @wraps(func)
    def wrapper(*args, **kwargs):
        logger.debug(f"Start: {func.__name__}")
        try:
            result = func(*args, **kwargs)
            logger.debug(f"Success: {func.__name__}")
            return result
        except Exception as e:
            logger.error(f"Failed: {func.__name__}: {e}")
            raise
    return wrapper
```

### パターン2: コンテキストマネージャで分離

```python
# ✅ レジューム機能をコンテキストマネージャに
class ResumeContext:
    def __init__(self, progress_file: Path):
        self._file = progress_file
        self._state: dict = {}
    
    def __enter__(self):
        if self._file.exists():
            self._state = json.loads(self._file.read_text())
        return self
    
    def __exit__(self, *exc):
        self._file.write_text(json.dumps(self._state))
    
    @property
    def last_index(self) -> int:
        return self._state.get("last_index", 0)
    
    @last_index.setter
    def last_index(self, value: int):
        self._state["last_index"] = value

# 使用側はシンプルに
def process_all(records):
    with ResumeContext(Path("progress.json")) as resume:
        for i, record in enumerate(records[resume.last_index:], resume.last_index):
            process_record(record)
            resume.last_index = i + 1
```

### パターン3: ExecutionContext で依存を束ねる

```python
# ✅ 横断的な依存を1箇所に集約
@dataclass
class ExecutionContext:
    logger: Logger
    metrics: Metrics
    progress: ProgressTracker
    config: Config

def process_records(records, ctx: ExecutionContext):
    for i, record in enumerate(records[ctx.progress.last_index:]):
        with ctx.metrics.timer("process"):
            result = transform(record)
        ctx.progress.update(i)
        ctx.logger.debug(f"Done: {i}")
```

### パターン4: イベント駆動（オブザーバー）

```python
# ✅ コア処理はイベントを発火するだけ
class RecordProcessor:
    def __init__(self, events: EventEmitter):
        self._events = events
    
    def process(self, record):
        self._events.emit("before_process", record)
        result = transform(record)  # 本質
        self._events.emit("after_process", {"record": record, "result": result})
        return result

# 横断的関心事は外部でリスナー登録
events = EventEmitter()
events.on("before_process", lambda r: logger.info(f"Start: {r.id}"))
events.on("after_process", lambda d: metrics.increment("processed"))
events.on("after_process", lambda d: save_progress(d["record"].id))
```

### パターン選択の指針

| パターン | 使いどころ |
|----------|-----------|
| **デコレータ** | 関数単位で適用、ON/OFF切り替えたい |
| **コンテキストマネージャ** | リソース管理、前後処理が必要 |
| **ExecutionContext** | シンプルに依存を束ねたい |
| **イベント駆動** | 複数のリスナー、疎結合にしたい |

### 横断的関心事の判断基準

- 「この処理を外しても、コア機能は動くか？」→ 動くなら分離対象
- 「同じコードが複数箇所にあるか？」→ デコレータ/共通化
- 「コア処理のテスト時に邪魔になるか？」→ 注入可能にする

---

## 作業手順

### Step 1: 現状分析

- 依存関係図を作成
- 責務が混在しているファイル/関数を特定
- 外部API・I/Oがcore/に混入していないか確認
- 100行超の関数、6引数以上の関数を特定
- **ログ/リトライ/進捗管理がコア処理に散在していないか確認**
- **型診断**: 型チェッカー（ty）で型ヒントの欠落や矛盾を特定
- **設定の混入**: ハードコードされた環境変数や設定値が散在していないか確認
- **循環参照**: `import` の依存グラフを確認し、循環がないか検証

### Step 2: 構造の再設計

- レイヤー構成に沿ってファイルを再配置
- 外部システムとの接続は `infra/` に集約
- 依存の方向を一方向に整理

#### インフラ層の分離

外部システムとの接続（API、COM、HTTP）は `infra/` に集約する:

```
infra/
├── __init__.py
├── jra_api.py    # JV-Link COM ラッパー（外部API）← core/ から移動
└── （将来）file_source.py, mock_api.py など
```

**移動対象の判断基準**:

- 外部サービス（API、COM、HTTP）を呼ぶ → `infra/`
- DBスキーマ・接続管理 → `core/database.py`
- リトライ・共通ユーティリティ → `core/`

**`core/` に残すもの**: ドメインに近い共通基盤（database, retry）
**`infra/` に移すもの**: 外部システムとの接続、差し替え可能にしたいもの

### Step 3: 内部設計の改善

- 大きな関数を分割
- 不要なクラスを関数に変換
- 外部依存を引数で注入する形に変更
- 必要なら Protocol で抽象化
- **リファクタリングした各モジュールに対し、境界条件を網羅した `pytest` コードを作成し、動作を保証する**

#### テストコードの指針

```python
# tests/test_<module>.py を同時に作成
# 以下を網羅する:
# - 正常系: 典型的な入力
# - 境界値: 空リスト、0、最大値
# - 異常系: 不正な入力、例外発生

def test_parse_race_record_normal():
    """正常系: 典型的なレコード"""
    result = parse_race_record(valid_input)
    assert result.race_id == "202401010101"

def test_parse_race_record_empty():
    """境界値: 空入力"""
    with pytest.raises(ValueError):
        parse_race_record("")

def test_parse_race_record_invalid_distance():
    """異常系: 不正な距離"""
    with pytest.raises(ValidationError):
        parse_race_record(invalid_distance_input)
```

### Step 4: 横断的関心事の分離

- ログ/メトリクス → デコレータに抽出
- レジューム/状態管理 → コンテキストマネージャに抽出
- 共通の依存 → ExecutionContext に集約
- コア処理から付随機能を剥がす

### Step 5: インターフェース定義

- 各モジュールの公開関数/クラスを `__init__.py` で明示
- 関数シグネチャ（引数と戻り値の型）を明確化

---

## 出力

1. **Before**: 現状の依存関係図と問題点（構造・内部設計・横断的関心事）
2. **After**: 提案する構造と主要な関数/クラスの設計
3. **横断的関心事**: 分離すべき箇所と適用パターン
4. **移行計画**: どの順序で何を変更するか
