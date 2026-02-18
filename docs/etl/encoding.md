# 文字コード変換・データ型変換（Shift_JIS → UTF-8）

JV-Data の Shift-JIS エンコーディングから UTF-8 への変換ルール、数値・日付パース、コード値正規化の仕様を定義する。

JV-Dataは `Encoding.GetEncoding("Shift_JIS")`（CP932/Windows-31J）で提供される。PostgreSQLはUTF-8運用のため、ETLで以下の変換を行う。

---

## 目次

- [文字コード変換・データ型変換（Shift\_JIS → UTF-8）](#文字コード変換データ型変換shift_jis--utf-8)
  - [目次](#目次)
  - [1. デコード処理の中核関数](#1-デコード処理の中核関数)
    - [動作仕様](#動作仕様)
    - [利用箇所](#利用箇所)
  - [2. エラー処理方針](#2-エラー処理方針)
    - [デコードエラー](#デコードエラー)
    - [パースエラー](#パースエラー)
  - [3. 空白・NULLバイトの除去](#3-空白nullバイトの除去)
    - [`extract_string()` による処理](#extract_string-による処理)
    - [パーサーでの追加処理](#パーサーでの追加処理)
    - [ゼロ埋め](#ゼロ埋め)
  - [4. 数値パース](#4-数値パース)
    - [`parse_int()` — 整数変換](#parse_int--整数変換)
    - [`odds_jv_to_float()` — オッズ変換](#odds_jv_to_float--オッズ変換)
    - [`odds_from_jv_data()` — 汎用オッズ変換](#odds_from_jv_data--汎用オッズ変換)
    - [着回数配列パース](#着回数配列パース)
  - [5. 日付・時刻パース](#5-日付時刻パース)
    - [`ymd_to_date()` — 日付文字列変換](#ymd_to_date--日付文字列変換)
    - [構造体クラス](#構造体クラス)
  - [6. オフセット変換（1-based → 0-based）](#6-オフセット変換1-based--0-based)
  - [7. コード値の正規化（Fail-Soft）](#7-コード値の正規化fail-soft)
  - [8. レコードヘッダのデコード](#8-レコードヘッダのデコード)
  - [9. リアルタイムデータのエンコード](#9-リアルタイムデータのエンコード)
  - [10. クライアント設定](#10-クライアント設定)
  - [11. データ型対応表](#11-データ型対応表)
    - [主要な対応関係](#主要な対応関係)
    - [文字列長の扱い](#文字列長の扱い)
  - [12. Unicode正規化に関する注記](#12-unicode正規化に関する注記)
  - [関連ドキュメント](#関連ドキュメント)

---

## 1. デコード処理の中核関数

すべてのパーサーは `parsers/_common.py` の **`extract_string()`** を使用してバイト列を文字列に変換する。

```python
def extract_string(data: bytes, offset: int, length: int) -> str:
    if offset + length > len(data):
        return ""
    try:
        text = data[offset : offset + length].decode("shift_jis", errors="ignore")
        return text.rstrip("\x00").rstrip()
    except Exception:
        return ""
```

### 動作仕様

| 項目             | 内容                                                    |
| ---------------- | ------------------------------------------------------- |
| エンコーディング | `shift_jis`（Python での CP932/Windows-31J エイリアス） |
| エラーモード     | `errors="ignore"`（不正シーケンスを無視）               |
| 境界チェック     | `offset + length > len(data)` の場合は空文字列を返す    |
| 後処理           | NULLバイト除去 → 末尾空白除去                           |
| 例外処理         | すべての例外を捕捉し空文字列を返す                      |

### 利用箇所

以下の全パーサーが `extract_string()` を使用する。

- `parsers/races.py` — レースレコード（RA, SE, JG）
- `parsers/masters.py` — マスタレコード（UM, KS, CH, BN, BR）
- `parsers/odds.py` — オッズレコード（O1–O6, HR, H1, H6）
- `parsers/training.py` — 調教レコード（DM, TM, HC, WC）
- `parsers/courses.py` — コースレコード（CS）
- `parsers/mining.py` — マイニングレコード（DM, TM）
- `parsers/breeding.py` — 繁殖レコード（HN）
- `parsers/speed_report.py` — 速報系レコード（WH: 馬体重、WE: 天候、AV: 取消/出走取消、JC: 騎手変更、TC: 発走時刻、CC: コース変更）

---

## 2. エラー処理方針

### デコードエラー

- `errors="ignore"` を採用しており、不正な Shift_JIS シーケンスは**無視（削除）**される
- U+FFFD（REPLACEMENT CHARACTER）への置換は行わない
- デコードエラーの個別ログ記録は行わない

### パースエラー

- 数値パース関数（`parse_int()`, `odds_jv_to_float()`）は変換失敗時に `None` を返す
- 未知のコード値は `None`（NULL）に正規化する（Fail-Soft）
- `extract_string()` のバイト境界超過は空文字列を返す

---

## 3. 空白・NULLバイトの除去

JV-Data は固定長フィールドであり、未使用部分はスペースまたは NULL バイトで埋められる。

### `extract_string()` による処理

1. `rstrip("\x00")` — 末尾の NULL バイト（`\x00`）を除去
2. `rstrip()` — 末尾の空白文字を除去

### パーサーでの追加処理

各パーサーはフィールドごとに必要に応じて `.strip()` を追加で呼び出す。

```python
# 例: parsers/races.py
grade_cd = extract_string(data, offset, 1).strip()
track_cd = extract_string(data, offset, 2).strip()
```

### ゼロ埋め

一部のコードフィールドは `.zfill()` で先頭ゼロ埋めを行う。

```python
# 例: parsers/_common.py — race_id_from_data()
kaiji = extract_string(data, offset + 10, 2).zfill(2)
nichiji = extract_string(data, offset + 12, 2).zfill(2)
race_num = extract_string(data, offset + 14, 2).zfill(2)
```

---

## 4. 数値パース

### `parse_int()` — 整数変換

```python
def parse_int(s: Optional[str]) -> Optional[int]:
    if s is None or not str(s).strip():
        return None
    try:
        return int(str(s).strip())
    except (ValueError, TypeError):
        return None
```

- 空文字列・None → `None`
- 先頭/末尾の空白は除去してから変換
- 変換不能な値 → `None`

### `odds_jv_to_float()` — オッズ変換

JV-Data のオッズは 10 倍値の整数として格納されている（例: `3521` = 352.1倍）。

```python
def odds_jv_to_float(s: Optional[str]) -> Optional[float]:
    if s is None or not str(s).strip():
        return None
    try:
        v = float(str(s).strip())
        return round(v / 10.0, 2) if v >= 0 else None
    except (ValueError, TypeError):
        return None
```

### `odds_from_jv_data()` — 汎用オッズ変換

`loaders/_common.py` に定義。文字列・int・float のいずれの入力にも対応する。

### 着回数配列パース

固定長バイト列から着回数を整数リストに変換する。

```python
# 18バイト（6要素×3バイト）
chakukaisu3_from_bytes(data, offset) -> list[int]  # [1着,2着,3着,4着,5着,着外]

# 36バイト（6要素×6バイト）
chakukaisu6_from_bytes(data, offset) -> list[int]  # [1着,2着,3着,4着,5着,着外]
```

---

## 5. 日付・時刻パース

### `ymd_to_date()` — 日付文字列変換

YYYYMMDD 形式の文字列を `YYYY-MM-DD` に変換する。不正な値は `None` を返す。

```python
def ymd_to_date(ymd_str: str) -> Optional[str]:
    if not ymd_str or len(ymd_str) != 8:
        return None
    y, m, d = ymd_str[:4], ymd_str[4:6], ymd_str[6:8]
    # 月: 1-12、日: 1-31 の範囲チェック
    return f"{y}-{m}-{d}"
```

### 構造体クラス

| クラス      | バイト数 | 内容                                                 |
| ----------- | -------- | ---------------------------------------------------- |
| `YMD`       | 8        | 年(4) + 月(2) + 日(2)                                |
| `HMS`       | 6        | 時(2) + 分(2) + 秒(2)                                |
| `RECORD_ID` | 11       | レコード種別(2) + データ区分(1) + 作成日(8)          |
| `RACE_ID`   | 16       | 年(4) + 月日(4) + 場(2) + 回次(2) + 日次(2) + R番(2) |

すべて `from_bytes(data, offset)` クラスメソッドで生成する。

---

## 6. オフセット変換（1-based → 0-based）

JV-Data の C# 構造体（`JVData_Struct.cs`）は `MidB2S(ref bBuff, bSt, bLen)` の開始位置を **1-based** で定義している。Python での 0-based オフセットは **bSt - 1** で計算する。

```
C# 構造体: MidB2S(ref bBuff, 12, 4)  → 開始位置 12（1-based）
Python:    extract_string(data, 11, 4)  → 開始位置 11（0-based = 12 - 1）
```

---

## 7. コード値の正規化（Fail-Soft）

未知のコード値はシステムを停止させず、`None`（NULL）に正規化する。

```python
# loaders/_common.py
_ALLOWED_GRADE_CD = frozenset(("A", "B", "C", "D", "E", "F", "G", "H", "L", " "))

def normalize_grade_cd(grade_cd: Optional[str]) -> Optional[str]:
    v = grade_cd.strip()
    if v and v not in _ALLOWED_GRADE_CD:
        log_etl_error(...)  # error_logs テーブルに記録
        return None
    return v if v in _ALLOWED_GRADE_CD else None
```

- DB の CHECK 制約に合致しない値を事前に正規化する
- 正規化時は `error_logs` テーブルにログを記録する

---

## 8. レコードヘッダのデコード

`orchestration/read_loop.py` ではレコードヘッダ（先頭2バイト）のデコードに `errors="replace"` を使用する。これはルーティング判定のみに使用するものであり、データパースとは独立している。

```python
# read_loop.py
head_key = data[:2].decode("shift_jis", errors="replace")
```

---

## 9. リアルタイムデータのエンコード

リアルタイムコマンド（`cli/realtime.py`）では、JV-Link API から受け取った文字列レコードを CP932 バイト列に変換してからパーサーに渡す。

```python
# cli/realtime.py
data = record.encode("cp932", errors="replace")
```

---

## 10. クライアント設定

- DB 接続は `client_encoding = 'UTF8'` を徹底する
- アプリケーション層で Shift_JIS → Python str（UTF-8 内部表現）への変換を完了してから INSERT/UPDATE する
- PostgreSQL のドライバ（psycopg2）が Python str を UTF-8 としてサーバーに送信する

---

## 11. データ型対応表

JV-Data は **Shift_JIS（全角2バイト、半角1バイト）** で提供されるが、データベースは **UTF-8** で運用する。

### 主要な対応関係

| JV-Data型                         | データベース型          | 変換ルール                    | 例                                 |
| --------------------------------- | ----------------------- | ----------------------------- | ---------------------------------- |
| 文字列（バイト長指定、Shift_JIS） | VARCHAR(n)              | UTF-8の文字数で制約           | 36バイト → VARCHAR(36)             |
| 数値（整数、2バイト）             | INTEGER                 | `parse_int()` で変換          | `race_number INTEGER`              |
| 数値（整数、4バイト）             | INTEGER                 | `parse_int()` で変換          | `distance INTEGER`                 |
| 数値（整数、8バイト）             | BIGINT                  | `parse_int()` で変換          | `payout_amount BIGINT`             |
| 数値（小数）                      | DECIMAL(精度, スケール) | `odds_jv_to_float()` 等で変換 | `odds DECIMAL(12, 2)`              |
| 日付（YYYYMMDD、8バイト）         | DATE                    | `ymd_to_date()` で変換        | `'20260128'` → `DATE '2026-01-28'` |
| 時刻（HHMM、4バイト）             | VARCHAR(4) / TIME       | 元データ保持用はVARCHAR       | `start_time VARCHAR(4)`            |
| 数値配列                          | NUMERIC[]               | 要素ごとに `parse_int()`      | `post_lap_time NUMERIC[]`          |
| 可変長配列                        | JSONB                   | JSON にシリアライズ           | `graded_race_info JSONB`           |

### 文字列長の扱い

JV-Data の「36バイト（Shift_JIS）」等の制約は、UTF-8 の文字数で制約を適用する。

| JV-Data仕様            | データベース型 | 理由                      |
| ---------------------- | -------------- | ------------------------- |
| 36バイト（Shift_JIS）  | VARCHAR(36)    | UTF-8でも通常36文字で十分 |
| 60バイト（Shift_JIS）  | VARCHAR(60)    | 同上                      |
| 200バイト（Shift_JIS） | VARCHAR(200)   | 同上                      |

詳細は [命名規則・データ型変換](../database/naming.md) を参照すること。

---

## 12. Unicode正規化に関する注記

現在の実装では **Unicode 正規化（NFKC 等）は適用していない**。Shift_JIS → Python str への変換のみを行い、半角カナや互換文字はそのまま保持される。将来的に検索の一貫性が問題となる場合は、NFKC 正規化の導入を検討する。

---

## 関連ドキュメント

- [ETL 概要](README.md): ETL データルール・SQL パターン
- [レコード種別とパーサー](records.md): レコード種別の定義とパーサーマッピング
- [命名規則・データ型変換](../database/naming.md): 命名規則・データ型変換
