# JV-Link C# ブリッジ

JV-Link COM API と Python アプリケーションを仲介する C# ブリッジ（`jvlink-bridge.exe`）の仕様を定義する。

---

## 1. 概要

JV-Link は **32bit 専用の COM コンポーネント**であり、Python から直接呼び出すと以下の問題が発生する。

- STA デッドロック（pywin32 / comtypes の制約）
- BSTR マーシャリングの不具合
- JV-Link 内部のメッセージループがブロックされるハング

これらを回避するため、**C# Windows Forms アプリケーション（`jvlink-bridge.exe`）**が COM 操作を一手に引き受け、Python は IPC（プロセス間通信）経由でデータを取得する。

### 2つの動作モード

| モード                   | 用途                      | 通信方式                | Python API                             |
| ------------------------ | ------------------------- | ----------------------- | -------------------------------------- |
| **マルチダンプ**（推奨） | 蓄積系データ（load-data） | stdin/stdout JSON Lines | `JRAVanAPI.dump_data()`                |
| **ブリッジ**             | リアルタイム取得          | stdin/stdout JSON Lines | `JRAVanAPI.jv_open()` / `jv_read()` 等 |

蓄積系データはすべてマルチダンプモードを使用する。ブリッジモードはリアルタイム取得用に残されている。

---

## 2. マルチダンプモード（推奨）

### 2.1 起動と初期化

Python 側（`JRAVanAPI._ensure_dump_process()`）が persistent プロセスを起動する。

```
jvlink-bridge.exe multi-dump <app_id>
```

起動直後に C# が JVInit を1回だけ実行し、初期化結果を stdout に返す。以降は同一プロセスで複数のダンプリクエストを処理する（JVInit の再実行は不要）。

### 2.2 ダンプリクエスト

Python が stdin に JSON Lines でリクエストを送信する。

```json
{
  "cmd": "dump",
  "dataspec": "RACE",
  "fromtime": "20260101000000",
  "option": 1,
  "output_path": "data/dump/RACE.jsonl",
  "buffer_size": 110000
}
```

C# が以下を順に実行する:

1. `JVOpen(dataspec, fromtime, option)` でデータ要求
2. ダウンロード完了を待機
3. `JVRead` ループで全レコードを読み取り
4. 各レコードを Base64 エンコードして JSONL ファイルに書き出し
5. `JVClose` でセッション終了
6. 完了レスポンスを stdout に返す

```json
{
  "ok": true,
  "return_code": 0,
  "read_count": 12345,
  "download_count": 3,
  "timestamp": "20260215120000"
}
```

### 2.3 JSONL フォーマット

出力ファイルは以下の構造を持つ。

```jsonl
{"type":"meta","return_code":0,"read_count":99,"download_count":0,"timestamp":"20260215120000"}
{"rc":1,"d":"<base64エンコードされたレコード>","f":"filename.jvd"}
{"rc":-1,"f":"next_filename.jvd"}
{"rc":0}
```

| フィールド         | 説明                                                          |
| ------------------ | ------------------------------------------------------------- |
| 1行目 `type:meta`  | メタデータ。JVOpen の戻り値に相当する                         |
| `rc:1` + `d` + `f` | データレコード。`d` は Shift-JIS バイト列の Base64 エンコード |
| `rc:-1` + `f`      | ファイル切替マーカー（JVRead の戻り値 -1 に対応）             |
| `rc:0`             | EOF マーカー（全レコード読み取り完了）                        |

### 2.4 Python 側の読み取り

`infra/dump_reader.py` の `DumpFileIterator` が JSONL を読み取り、`(return_code, data, filename)` タプルを返す。これは `JRAVanAPI.jv_read()` と同じインターフェースであり、`run_read_loop` の `record_iter` としてそのまま使用できる。

```python
from jvstable.infra.dump_reader import DumpFileIterator, DumpResult

# ダンプファイルから読み取り
with DumpFileIterator(path) as iter:
    for rc, data, filename in iter:
        if rc > 0:
            record = parse_record(data)  # data は cp932 デコード済み str
        elif rc == 0:
            break  # EOF
```

データレコードの `d`（Base64）は `DumpFileIterator` 内で Base64 デコード → cp932 デコードされ、Python str として返される。

---

## 3. ブリッジモード

### 3.1 概要

stdin/stdout の JSON Lines プロトコルで対話的に操作するモード。リアルタイム取得（`jv_rt_open`）など、1件ずつ対話する必要がある場面で使用する。

### 3.2 コマンド一覧

```
→ {"cmd":"init","app_id":"MYAPP"}
← {"ok":true,"return_code":0}

→ {"cmd":"open","dataspec":"0B12","key":"2026020901"}
← {"ok":true,"return_code":0,"readcount":5,"downloadcount":0,"timestamp":"..."}

→ {"cmd":"read","buffer_size":60000}
← {"return_code":1,"data":"<base64>","filename":"..."}

→ {"cmd":"close"}
← {"return_code":0}

→ {"cmd":"rt_open","dataspec":"0B11","key":"2026020901"}
← {"return_code":0}

→ {"cmd":"status"}
← {"status":5}

→ {"cmd":"skip"}
← {"ok":true}

→ {"cmd":"cancel"}
← {"ok":true}

→ {"cmd":"quit"}
（プロセス終了）
```

### 3.3 エラーハンドリング

```json
{
  "ok": false,
  "error": "JVOpen failed",
  "error_type": "COM_ERROR",
  "return_code": -201
}
```

`ok:false` のレスポンスには `error`（メッセージ）と `error_type`（分類）が含まれる。Python 側は `RuntimeError` をスローする。

---

## 4. 技術的制約

### 4.1 32bit COM

JV-Link は 32bit 専用 COM であるため、C# プロジェクトは `win-x86` ターゲットでビルドする。64bit プロセスからは利用できない。

### 4.2 ActiveX ホスティング

JV-Link COM は OLE コンテナを要求する。`AxHost` を使って ActiveX コントロールとしてホストする。

### 4.3 メッセージループ

`Application.Run()` で正規の Windows Forms メッセージループを使用する。JV-Link 内部のメッセージングが正しく動作するために必要である。

### 4.4 JVRead のスケジューリング

ダンプモードでは `BeginInvoke` で JVRead を1件ずつスケジュールし、メッセージキュー経由で処理する。これにより JV-Link 内部のメッセージループが阻害されることを防ぐ。

### 4.5 JVRead の引数仕様

```csharp
int JVRead(ref string buff, ref int size, ref string fname)
```

VC++ サンプルの `VTS_PBSTR VTS_PI4 VTS_PBSTR` に対応する。バッファは事前確保（`new string('\0', bufferSize)`）が必要である。

---

## 5. ビルドとデプロイ

### 5.1 ビルド

プロジェクトルートから実行できる。`cd jvlink-bridge` は不要である。

```powershell
# Debug + Release publish を一発で実行
dotnet build jvlink-bridge -c Debug && dotnet publish jvlink-bridge -c Release -o jvlink-bridge/publish
```

個別に実行する場合:

```powershell
# Debug ビルド
dotnet build jvlink-bridge -c Debug

# Release ビルド
dotnet build jvlink-bridge -c Release

# Publish（自己完結型）— 内部で Release ビルドも実行される
dotnet publish jvlink-bridge -c Release -o jvlink-bridge/publish
```

| 成果物                | 出力先                                               |
| --------------------- | ---------------------------------------------------- |
| Debug ビルド          | `jvlink-bridge/bin/Debug/net10.0-windows/win-x86/`   |
| Release ビルド        | `jvlink-bridge/bin/Release/net10.0-windows/win-x86/` |
| Publish（自己完結型） | `jvlink-bridge/publish/`                             |

### 5.2 exe の探索順序

`infra/jra_api.py` の `_find_bridge_exe()` は以下の順序で exe を探す。

1. 環境変数 `JVLINK_BRIDGE_PATH`
2. `jvlink-bridge/bin/` 配下（開発ビルド）
3. `jvlink-bridge/publish/` 配下（publish 済み）
4. PATH 上の `jvlink-bridge.exe`

### 5.3 .env 設定

```ini
JVLINK_BRIDGE_PATH=C:\path\to\jvlink-bridge.exe
```

---

## 6. アーキテクチャ図

```mermaid
sequenceDiagram
    participant P as Python (JRAVanAPI)
    participant B as C# Bridge (jvlink-bridge.exe)
    participant J as JV-Link COM

    Note over P,B: マルチダンプモード
    P->>B: 起動 (multi-dump <app_id>)
    B->>J: JVInit(app_id)
    B-->>P: {"ok":true}

    P->>B: {"cmd":"dump","dataspec":"RACE",...}
    B->>J: JVOpen("RACE",...)
    B->>J: JVStatus (ダウンロード待機)
    loop 全レコード
        B->>J: JVRead(buff, size, fname)
        B->>B: Base64 → JSONL 書き出し
    end
    B->>J: JVClose
    B-->>P: {"ok":true,"read_count":12345}

    P->>P: DumpFileIterator で JSONL 読み取り
```

---

## 関連ドキュメント

- [ETL 概要](README.md): ETL パイプライン全体像
- [レコード種別](records.md): レコード種別ごとの処理詳細
- `src/jvstable/infra/jra_api.py`: Python 側の JRAVanAPI クラス
- `src/jvstable/infra/dump_reader.py`: JSONL 読み取り（DumpFileIterator）
- `references/JVData_IF_Specifications.pdf`: JV-Link API 仕様書
