# 文字コード変換・正規化ポリシー（Shift_JIS → UTF-8）

JV-Dataは `Encoding.GetEncoding("Shift_JIS")`（CP932/Windows-31J）で提供される。PostgreSQLはUTF-8運用のため、ETLで以下の変換と正規化を行う。

---

## 目次

1. [変換エラー処理の詳細定義](#1-変換エラー処理の詳細定義)
2. [Unicode正規化](#2-unicode正規化)
3. [機種依存文字の扱い](#3-機種依存文字の扱い)
4. [長さ制約の遵守](#4-長さ制約の遵守)
5. [クライアント設定](#5-クライアント設定)
6. [実装例（Python）](#6-実装例python)

---

## 1. 変換エラー処理の詳細定義

### 入力デコード

- 受信バイト列をCP932（Windows-31J）として厳密デコード
- 不正シーケンス（変換不能文字）の処理:
  - 代替文字（U+FFFD: REPLACEMENT CHARACTER）に置換
  - `error_logs`テーブルに記録（`error_type = 'CharacterEncoding'`, `severity_level = 'WARNING'`）
  - 元のバイト列を`error_data`（JSONB）に保存
- 例: `'0x81 0x00'`（不正なShift_JISシーケンス）→ `'\uFFFD'` + エラーログ記録

---

## 2. Unicode正規化

- **適用タイミング**: 文字コード変換後、データベース保存前
- **適用対象**: 全文字列フィールド（`VARCHAR`, `TEXT`型の全フィールド）
- **正規化方式**: Unicode NFKC（Normalization Form Compatibility Composition）
- **正規化内容**:
  - 半角カナ → 全角カナ（例: `'ﾊﾝｼﾝ'` → `'ハンシン'`）
  - 丸数字・括弧付き記号 → 正規形（例: `'①'` → `'1'`, `'㈱'` → `'株式会社'`）
  - 互換文字 → 正規形（例: `'①'` → `'1'`）
- **例**: 「ﾊﾝｼﾝ」「㈱」「①」等はNFKCで正規形に統一

---

## 3. 機種依存文字の扱い

- Unicodeに定義済みの記号（例: ㈱ U+3231）はそのまま保存可能
- 検索の互換性確保のため、正規化後の文字列を保存する

---

## 4. 長さ制約の遵守

- JV-Dataの「36バイト」等の制約はSJIS基準であるため、保存時はUTF-8の文字数で制約を適用
- 超過時はグラフェム境界で安全に切り詰め、`error_logs` に記録

---

## 5. クライアント設定

- DB接続は `client_encoding = 'UTF8'` を徹底
- アプリケーション層でCP932→UTF-8変換を完了してからINSERT/UPDATEする

---

## 6. 実装例（Python）

```python
import unicodedata
from typing import Optional

def convert_shiftjis_to_utf8(byte_data: bytes) -> tuple[str, Optional[dict]]:
    """
    Shift_JIS → UTF-8 変換（エラーハンドリング付き）
    
    Returns:
        (converted_string, error_info): 変換後の文字列とエラー情報（エラー時のみ）
    """
    try:
        # CP932としてデコード
        text = byte_data.decode('cp932')
    except UnicodeDecodeError as e:
        # 不正シーケンスを代替文字に置換
        text = byte_data.decode('cp932', errors='replace')
        error_info = {
            'error_type': 'CharacterEncoding',
            'severity': 'WARNING',
            'message': f'Invalid Shift_JIS sequence: {e.reason}',
            'byte_data': byte_data.hex(),
            'position': e.start
        }
        return text, error_info
    
    # Unicode正規化（NFKC）
    normalized_text = unicodedata.normalize('NFKC', text)
    
    return normalized_text, None
```

---

## データ型対応表

JV-Dataは**Shift_JIS（全角2バイト、半角1バイト）**で提供されるが、データベースは**UTF-8**で運用する。

### 主要な対応関係

| JV-Data型 | データベース型 | 変換ルール | 例 |
|-----------|--------------|----------|-----|
| 文字列（バイト長指定、Shift_JIS） | VARCHAR(n) | UTF-8の文字数で制約 | 36バイト → VARCHAR(36) |
| 数値（整数、2バイト） | INTEGER | そのまま | `race_number INTEGER` |
| 数値（整数、4バイト） | INTEGER | そのまま | `distance INTEGER` |
| 数値（整数、8バイト） | BIGINT | そのまま | `ticket_count BIGINT` |
| 数値（小数） | DECIMAL(精度, スケール) | そのまま | `odds DECIMAL(12, 2)` |
| 日付（YYYYMMDD、8バイト） | DATE | 文字列からDATE型に変換 | `'20260128'` → `DATE '2026-01-28'` |
| 時刻（HHMM、4バイト） | VARCHAR(4) / TIME | 元データ保持用はVARCHAR、分析用はTIME | `start_time VARCHAR(4)` |
| 数値配列 | NUMERIC[] | 数値配列はNUMERIC[]型 | `post_lap_time NUMERIC[]` |
| 可変長配列 | JSONB | 配列データ、可変長データ、疎なデータはJSONB | `graded_race_info JSONB` |

### 文字列長の扱い

JV-Dataの「36バイト（Shift_JIS）」等の制約は、UTF-8の文字数で制約を適用する。

| JV-Data仕様 | データベース型 | 理由 |
|------------|--------------|------|
| 36バイト（Shift_JIS） | VARCHAR(36) | UTF-8でも通常36文字で十分 |
| 60バイト（Shift_JIS） | VARCHAR(60) | 同上 |
| 200バイト（Shift_JIS） | VARCHAR(200) | 同上 |

詳細は [02-naming-conventions.md](02-naming-conventions.md) を参照すること。

---

## 関連ドキュメント

- [40-etl-overview.md](40-etl-overview.md): ETL概要
- [02-naming-conventions.md](02-naming-conventions.md): 命名規則・データ型変換
