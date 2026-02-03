# 深いリファクタリング実施ガイド

本ドキュメントは、`data_loader.py` の `load_race_data` / `_read_and_save_data` などの
大規模メソッドを安全にリファクタリングするための手順を定義する。

---

## 目次

1. [前提条件](#1-前提条件)
2. [リファクタリング対象の分析](#2-リファクタリング対象の分析)
3. [テストカバレッジの確保](#3-テストカバレッジの確保)
4. [段階的リファクタリング手順](#4-段階的リファクタリング手順)
5. [Feature Flag による安全な切り替え](#5-feature-flag-による安全な切り替え)
6. [検証手順](#6-検証手順)
7. [ロールバック手順](#7-ロールバック手順)
8. [チェックリスト](#8-チェックリスト)

---

## 1. 前提条件

### 1.1 現状の理解

リファクタリング対象の現状を把握する。

| ファイル | 行数 | 主要メソッド |
|----------|------|--------------|
| `data_loader.py` | 約1200行 | `load_race_data`, `_read_and_save_data` |

### 1.2 既に完了している改善

以下のリファクタリングは完了済み。

- `infra/` レイヤー作成（`jra_api.py` を `core/` から移動）
- `orchestration/derived_columns.py` 作成（派生カラム計算の分離）
- `orchestration/metrics.py` 拡張（ログ出力関数の追加）
- `orchestration/phases/_context.py` 拡張（`finalize()` メソッド追加）
- `orchestration/progress.py` 拡張（コンテキストマネージャサポート）
- `orchestration/loaders/` 作成（フェーズ別ローダーモジュール、統合待ち）

### 1.3 準備済みモジュール

以下のモジュールは作成済みで、統合を待っている状態。

```
src/jvstable/orchestration/loaders/
├── __init__.py
├── _config.py      # LoadConfig データクラス
├── masters.py      # load_masters_phase()
├── races.py        # load_races_phase()
├── odds.py         # load_odds_phase()
└── mining.py       # load_mining_phase()
```

---

## 2. リファクタリング対象の分析

### 2.1 現在の問題点

| 問題 | 詳細 |
|------|------|
| メソッドが大きすぎる | `load_race_data` 約200行、`_read_and_save_data` 約400行 |
| 引数が多すぎる | `_read_and_save_data` は10個以上の引数 |
| 複数の責務 | 初期化、レジューム、レコード処理、EOF処理が混在 |
| 条件分岐が深い | フェーズごとの処理が if/elif で分岐 |

### 2.2 分割対象の特定

```
load_race_data (約200行)
├── 初期化処理（incremental チェック、fromtime 計算）
├── ログ出力（取得対象の説明）
├── phase == "masters" の処理
│   ├── DIFF ストリーム処理
│   └── DIFN ストリーム処理
├── RACE ストリームのオープン
├── phase == "races" の処理
├── phase == "odds" の処理
└── phase == "mining" の処理

_read_and_save_data (約400行)
├── 初期化処理（カウンター、PhaseContext）
├── レジューム処理（スキップロジック）
├── レコード処理ループ
│   ├── JVGets 呼び出し
│   ├── レコードパース
│   ├── ハンドラーへのルーティング
│   └── ファイル切り替え処理
└── EOF処理
    ├── ストリームのクローズ
    ├── 派生カラム計算
    ├── ログ出力
    └── 進捗保存
```

---

## 3. テストカバレッジの確保

### 3.1 カバレッジ確認

```bash
uv run pytest --cov=src/jvstable/data_loader --cov-report=term-missing
```

### 3.2 必要なテストの追加

リファクタリング前に以下のテストを追加する。

#### 3.2.1 フェーズ別正常系テスト

```python
# tests/unit/test_data_loader_phases.py

def test_load_race_data_masters_phase(mock_api, test_engine):
    """masters フェーズの正常系."""
    loader = DataLoader(test_engine, mock_api)
    result = loader.load_race_data(
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 31),
        phase="masters",
    )
    assert result is not None
    assert result["phase"] == "masters"


def test_load_race_data_races_phase(mock_api, test_engine):
    """races フェーズの正常系."""
    ...


def test_load_race_data_odds_phase(mock_api, test_engine):
    """odds フェーズの正常系."""
    ...


def test_load_race_data_mining_phase(mock_api, test_engine):
    """mining フェーズの正常系."""
    ...
```

#### 3.2.2 レジューム機能テスト

```python
def test_resume_from_saved_progress(mock_api, test_engine, tmp_path):
    """保存済み進捗からのレジューム."""
    # 進捗ファイルを作成
    progress_file = tmp_path / "load_progress.json"
    progress_file.write_text('{"runs": {"races_normal_2024-01-01_2024-01-31": {"last_file_index": 5}}}')
    
    loader = DataLoader(test_engine, mock_api)
    # ファイル5からレジュームされることを確認
    ...
```

#### 3.2.3 EOF処理テスト

```python
def test_eof_processing_flushes_buffers(mock_api, test_engine):
    """EOF時にバッファがフラッシュされる."""
    ...


def test_eof_processing_updates_derived_columns(mock_api, test_engine):
    """EOF時に派生カラムが更新される."""
    ...
```

#### 3.2.4 エラー時ロールバックテスト

```python
def test_error_during_processing_closes_streams(mock_api, test_engine):
    """処理中エラー時にストリームがクローズされる."""
    mock_api.jv_gets.side_effect = RuntimeError("Simulated error")
    
    loader = DataLoader(test_engine, mock_api)
    with pytest.raises(RuntimeError):
        loader.load_race_data(...)
    
    # ストリームがクローズされていることを確認
    mock_api.jv_close.assert_called()
```

### 3.3 スナップショットテスト（ゴールデンテスト）

現在の動作を固定するためのスナップショットテスト。

```python
# tests/integration/test_data_loader_snapshot.py

def test_load_race_data_output_snapshot(mock_api, test_engine, snapshot):
    """出力が期待通りであることを確認."""
    loader = DataLoader(test_engine, mock_api)
    result = loader.load_race_data(
        start_date=date(2024, 1, 1),
        end_date=date(2024, 1, 7),
        phase="races",
    )
    
    # 結果をスナップショットと比較
    assert result == snapshot
```

---

## 4. 段階的リファクタリング手順

### 4.1 Phase 1: 内部メソッド抽出（低リスク）

同一ファイル内でメソッドを抽出する。外部からの呼び出し方は変えない。

#### Step 1.1: `_prepare_load_config` の抽出

```python
# 変更前
def load_race_data(self, start_date, end_date, ...):
    started_at = time.monotonic()
    if incremental:
        if phase == "masters":
            ...
        else:
            ...
    # fromtime の計算
    fromtime = ...
    race_fromtime = ...
    option_race = 4 if use_setup_for_race else 1
    ...

# 変更後
def _prepare_load_config(
    self,
    start_date: date,
    end_date: date,
    phase: str,
    use_setup_for_race: bool,
    incremental: bool,
) -> LoadConfig:
    """ロード設定を準備する."""
    if incremental:
        ...
    return LoadConfig(
        engine=self.engine,
        api=self.api,
        start_date=start_date,
        end_date=end_date,
        fromtime=fromtime,
        race_fromtime=race_fromtime,
        option=option_race,
        ...
    )

def load_race_data(self, start_date, end_date, ...):
    started_at = time.monotonic()
    config = self._prepare_load_config(
        start_date, end_date, phase, use_setup_for_race, incremental
    )
    ...
```

**検証:**

```bash
uv run ruff check src/jvstable/data_loader.py
uv run ty check src/jvstable/data_loader.py
uv run pytest tests/unit -q
```

**コミット:**

```bash
git add -A && git commit -m "refactor: load_race_data から _prepare_load_config を抽出"
```

#### Step 1.2: フェーズ別処理の抽出

```python
# 変更後
def load_race_data(self, start_date, end_date, ...):
    config = self._prepare_load_config(...)
    
    if phase == "masters":
        return self._load_masters_phase(config, started_at)
    
    # RACE ストリームオープン
    return_code, readcount, downloadcount, lastfiletimestamp = ...
    
    if phase == "races":
        return self._load_races_phase(config, started_at, readcount, ...)
    elif phase == "odds":
        return self._load_odds_phase(config, started_at, readcount, ...)
    elif phase == "mining":
        return self._load_mining_phase(config, started_at)
```

### 4.2 Phase 2: `_read_and_save_data` の分割（中リスク）

#### Step 2.1: レジューム処理の分離

```python
def _skip_to_resume_point(
    self,
    resume_from_file_index: int | None,
) -> bool:
    """レジューム位置までスキップする. スキップ完了したら True."""
    if resume_from_file_index is None or resume_from_file_index <= 1:
        return True
    
    reading_count = 0
    while reading_count < resume_from_file_index - 1:
        rec = self.api.jv_gets(JV_GETS_BUFFER_SIZE)
        ret_skip, _, _ = rec
        if ret_skip == -1:
            reading_count += 1
        elif ret_skip == 0:
            logger.warning("レジューム: EOF に達したためスキップを打ち切り")
            break
    
    logger.info("レジューム: ファイル %s までスキップ済み", reading_count + 1)
    return True
```

#### Step 2.2: レコード処理ループの分離

```python
def _process_record_loop(
    self,
    ctx: PhaseContext,
    progress_key: str | None,
    ...
) -> None:
    """レコード処理ループを実行する."""
    while True:
        rec = self.api.jv_gets(JV_GETS_BUFFER_SIZE)
        return_code, data, filename = rec
        
        if return_code > 0:
            self._handle_record(ctx, data, ...)
        elif return_code == -1:
            self._handle_file_switch(ctx, filename, ...)
        elif return_code == 0:
            break  # EOF
        else:
            raise RuntimeError(f"JVGetsエラー: {return_code}")
```

### 4.3 Phase 3: 外部モジュールへの移行（高リスク）

準備済みの `orchestration/loaders/` モジュールに処理を移行する。

```python
# data_loader.py
from jvstable.orchestration.loaders import (
    LoadConfig,
    load_masters_phase,
    load_races_phase,
    load_odds_phase,
    load_mining_phase,
)

def load_race_data(self, start_date, end_date, ...):
    config = self._prepare_load_config(...)
    config.read_and_save_data = self._read_and_save_data
    config.wait_for_download = self._wait_for_download
    config.load_auxiliary_streams = self._load_auxiliary_streams
    
    if phase == "masters":
        return load_masters_phase(config, started_at)
    elif phase == "races":
        ...
```

---

## 5. Feature Flag による安全な切り替え

### 5.1 フラグの実装

```python
# data_loader.py

def load_race_data(
    self,
    start_date: date,
    end_date: date,
    courses: Optional[List[str]] = None,
    *,
    phase: Literal["masters", "races", "odds", "mining"] = "races",
    use_setup_for_race: bool = False,
    incremental: bool = False,
    _use_new_loader: bool = False,  # Feature flag (内部用)
) -> Optional[Dict[str, Any]]:
    if _use_new_loader:
        return self._load_race_data_v2(...)
    else:
        return self._load_race_data_v1(...)
```

### 5.2 環境変数による制御

```python
import os

_USE_NEW_LOADER = os.getenv("JVSTABLE_USE_NEW_LOADER", "false").lower() == "true"

def load_race_data(self, ...):
    if _USE_NEW_LOADER:
        return self._load_race_data_v2(...)
    ...
```

### 5.3 並行稼働検証モード

```python
def load_race_data(self, ..., _verify_mode: bool = False):
    if _verify_mode:
        old_result = self._load_race_data_v1(...)
        new_result = self._load_race_data_v2(...)
        
        if old_result != new_result:
            logger.error("新旧実装の結果が一致しません")
            logger.error("旧: %s", old_result)
            logger.error("新: %s", new_result)
            raise AssertionError("結果不一致")
        
        return new_result
    ...
```

---

## 6. 検証手順

### 6.1 各ステップでの検証

```bash
# 1. 静的解析
uv run ruff check .
uv run ruff format --check .
uv run ty check src

# 2. ユニットテスト
uv run pytest tests/unit -q --tb=short

# 3. カバレッジ確認
uv run pytest --cov=src/jvstable/data_loader --cov-report=term-missing

# 4. 統合テスト（可能な場合）
uv run pytest tests/integration -q
```

### 6.2 手動テスト

JV-Link を使用した手動テスト。

```bash
# masters フェーズ
python -m jvstable.cli load --start 2024-01-01 --end 2024-01-07 --phase masters

# races フェーズ
python -m jvstable.cli load --start 2024-01-01 --end 2024-01-07 --phase races

# odds フェーズ
python -m jvstable.cli load --start 2024-01-01 --end 2024-01-07 --phase odds
```

### 6.3 ログ出力の比較

```bash
# 旧実装のログを保存
python -m jvstable.cli load ... 2>&1 | tee logs/old_implementation.log

# 新実装のログを保存
JVSTABLE_USE_NEW_LOADER=true python -m jvstable.cli load ... 2>&1 | tee logs/new_implementation.log

# 差分確認
diff logs/old_implementation.log logs/new_implementation.log
```

### 6.4 パフォーマンス比較

```bash
# 旧実装の時間計測
time python -m jvstable.cli load ...

# 新実装の時間計測
JVSTABLE_USE_NEW_LOADER=true time python -m jvstable.cli load ...
```

---

## 7. ロールバック手順

### 7.1 コミット単位でのロールバック

```bash
# 直前のコミットを取り消し
git revert HEAD

# 特定のコミットまで戻る
git revert <commit-hash>
```

### 7.2 Feature Flag によるロールバック

```bash
# 環境変数で旧実装に切り替え
export JVSTABLE_USE_NEW_LOADER=false
```

### 7.3 緊急ロールバック

問題が発生した場合の緊急対応。

```bash
# 1. 直前の安定版タグに戻る
git checkout v1.x.x

# 2. または特定のコミットに戻る
git checkout <last-known-good-commit>

# 3. 依存関係を再インストール
uv sync
```

---

## 8. チェックリスト

### 8.1 リファクタリング開始前

```
□ 現在のコードが全テストをパスしている
□ テストカバレッジが十分である（目標: 80%以上）
□ 変更対象のメソッドの責務を文書化した
□ 分割計画をレビューした
□ 現在の状態でコミットを作成した（ベースライン）
```

### 8.2 各ステップ完了時

```
□ ruff check がパスする
□ ruff format --check がパスする
□ ty check がパスする
□ 全ユニットテストがパスする
□ ログ出力が期待通りである
□ コミットを作成した
```

### 8.3 Phase 完了時

```
□ 統合テストがパスする
□ 手動テストで動作確認した
□ パフォーマンスに劣化がない
□ ドキュメントを更新した
□ コードレビューを受けた
```

### 8.4 リファクタリング完了時

```
□ 全テストがパスする
□ カバレッジが維持または向上している
□ Feature Flag を削除した（本番稼働後）
□ 旧実装を削除した
□ ドキュメントを最終更新した
□ リリースノートを作成した
```

---

## 付録

### A. 関連ドキュメント

- [リファクタリング指示プロンプト](refactoring-prompt-unified.md)
- [アーキテクチャ設計](spec/02-architecture.md)
- [品質・テスト方針](spec/04-quality-testing.md)

### B. 参考資料

- [Strangler Fig Pattern](https://martinfowler.com/bliki/StranglerFigApplication.html)
- [Feature Toggles](https://martinfowler.com/articles/feature-toggles.html)
- [Working Effectively with Legacy Code](https://www.oreilly.com/library/view/working-effectively-with/0131177052/)
