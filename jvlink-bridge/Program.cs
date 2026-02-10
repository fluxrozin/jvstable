using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Windows.Forms;

namespace JvlinkBridge;

// ──────────────────────────────────────────────────
//  ダンプモード用の引数
// ──────────────────────────────────────────────────

/// <summary>ダンプモードのコマンドライン引数.</summary>
internal sealed record DumpArgs(
    string AppId,
    string Dataspec,
    string Fromtime,
    int Option,
    string OutputPath,
    int BufferSize = 110000
);

// ──────────────────────────────────────────────────
//  ダンプモード: JVOpen → JVRead ループ → JSONL 書き出し
// ──────────────────────────────────────────────────

/// <summary>
/// バッチダンプ用フォーム.
///
/// JV-Link COM を ActiveX コントロールとしてホストし、
/// JVOpen → JVRead ループ → JSONL ファイル書き出し → JVClose を
/// 一括で実行する。
///
/// BeginInvoke でメッセージキュー経由で JVRead を1件ずつ処理するため、
/// JV-Link 内部のメッセージングが正しく動作する。
/// </summary>
internal sealed class DumpForm : Form
{
    private static readonly JsonSerializerOptions s_jsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    private readonly JVLinkWrapper _wrapper = new();
    private readonly DumpArgs _args;
    private StreamWriter? _output;
    private int _downloadCount;
    private int _openReadCount;
    private int _readCount;
    private int _fileCount;
    private int _recordCount;
    private bool _shutdownRequested;
    private System.Windows.Forms.Timer? _downloadTimer;

    public DumpForm(DumpArgs args)
    {
        _args = args;
        // 不可視フォーム（ActiveX ホスト用）
        Text = "jvlink-dump";
        ShowInTaskbar = false;
        FormBorderStyle = FormBorderStyle.FixedToolWindow;
        Opacity = 0;
        Size = new System.Drawing.Size(1, 1);
        StartPosition = FormStartPosition.Manual;
        Location = new System.Drawing.Point(-10000, -10000);
    }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        JVLinkWrapper.Log("DumpForm: 起動完了、ダンプ開始");
        // メッセージループが回った状態でダンプを開始する
        BeginInvoke(new Action(StartDump));
    }

    private void StartDump()
    {
        try
        {
            // 出力ディレクトリの作成
            var dir = Path.GetDirectoryName(Path.GetFullPath(_args.OutputPath));
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);

            _output = new StreamWriter(_args.OutputPath, false, new UTF8Encoding(false))
            {
                AutoFlush = false,
            };

            // JVInit
            int initRc = _wrapper.Init(_args.AppId, this);
            if (initRc != 0)
            {
                JVLinkWrapper.Log($"DumpForm: JVInit エラー rc={initRc}");
                WriteMeta(initRc, 0, 0, "");
                Shutdown(1);
                return;
            }

            // JVOpen
            var (rc, readCount, downloadCount, timestamp) = _wrapper.Open(
                _args.Dataspec, _args.Fromtime, _args.Option);
            WriteMeta(rc, readCount, downloadCount, timestamp);

            if (rc != 0 || readCount == 0)
            {
                JVLinkWrapper.Log($"DumpForm: JVOpen rc={rc}, readCount={readCount} → 終了");
                Shutdown(0);
                return;
            }

            JVLinkWrapper.Log(
                $"DumpForm: JVOpen 成功 readCount={readCount}, downloadCount={downloadCount}");
            _openReadCount = readCount;
            _downloadCount = downloadCount;

            if (downloadCount > 0)
            {
                StartDownloadWait();
            }
            else
            {
                ScheduleNextRead();
            }
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"DumpForm: 初期化エラー: {ex.Message}");
            Shutdown(1);
        }
    }

    /// <summary>ダウンロード完了を Timer ベースで待機する.</summary>
    private void StartDownloadWait()
    {
        JVLinkWrapper.Log($"DumpForm: ダウンロード待機開始 ({_downloadCount} ファイル)");
        _downloadTimer = new System.Windows.Forms.Timer { Interval = 100 };
        _downloadTimer.Tick += OnDownloadTick;
        _downloadTimer.Start();
    }

    private void OnDownloadTick(object? sender, EventArgs e)
    {
        var status = _wrapper.Status();
        if (status >= _downloadCount)
        {
            _downloadTimer!.Stop();
            _downloadTimer.Dispose();
            _downloadTimer = null;
            JVLinkWrapper.Log($"DumpForm: ダウンロード完了 {status}/{_downloadCount}");
            ScheduleNextRead();
        }
        else if (status < 0)
        {
            _downloadTimer!.Stop();
            _downloadTimer.Dispose();
            _downloadTimer = null;
            JVLinkWrapper.Log($"DumpForm: ダウンロードエラー status={status}");
            Shutdown(1);
        }
        // else: まだダウンロード中、Timer が再度発火する
    }

    /// <summary>
    /// 次の JVRead を BeginInvoke でスケジュールする.
    /// メッセージキュー経由で呼び出すことで、
    /// JV-Link 内部の PostMessage/SendMessage が処理される。
    /// </summary>
    private void ScheduleNextRead()
    {
        if (!_shutdownRequested)
            BeginInvoke(new Action(DoRead));
    }

    private void DoRead()
    {
        if (_shutdownRequested) return;

        try
        {
            var (rc, data, filename) = _wrapper.Read(_args.BufferSize);
            _readCount++;

            if (rc > 0)
            {
                _recordCount++;
                WriteRecord(data, filename);
                ScheduleNextRead();
            }
            else if (rc == -1)
            {
                _fileCount++;
                WriteFileSwitch(filename);
                if (_fileCount % 10 == 0)
                    JVLinkWrapper.Log(
                        $"DumpForm: 進捗 {_fileCount}/{_openReadCount} ファイル, {_recordCount} レコード");
                ScheduleNextRead();
            }
            else if (rc == -3)
            {
                // ダウンロード/解凍待ち: Timer で遅延リトライ
                var retryTimer = new System.Windows.Forms.Timer { Interval = 500 };
                retryTimer.Tick += (s, ev) =>
                {
                    retryTimer.Stop();
                    retryTimer.Dispose();
                    ScheduleNextRead();
                };
                retryTimer.Start();
            }
            else if (rc == 0)
            {
                WriteEof();
                JVLinkWrapper.Log(
                    $"DumpForm: 完了 - {_recordCount} レコード, {_fileCount} ファイル");
                Shutdown(0);
            }
            else
            {
                JVLinkWrapper.Log($"DumpForm: JVRead エラー rc={rc}");
                try { WriteEof(); }
                catch { /* ignore */ }
                Shutdown(1);
            }
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"DumpForm: Read エラー: {ex.Message}");
            try { WriteEof(); }
            catch { /* ignore */ }
            Shutdown(1);
        }
    }

    // ──────────────────────────────────────────────────
    //  JSONL 書き出し
    // ──────────────────────────────────────────────────

    private void WriteMeta(int rc, int readCount, int downloadCount, string timestamp)
    {
        var meta = new Dictionary<string, object?>
        {
            ["type"] = "meta",
            ["return_code"] = rc,
            ["read_count"] = readCount,
            ["download_count"] = downloadCount,
            ["timestamp"] = timestamp,
        };
        _output!.WriteLine(JsonSerializer.Serialize(meta, s_jsonOptions));
        _output.Flush();
    }

    private void WriteRecord(string? data, string? filename)
    {
        // base64 と ASCII ファイル名は JSON エスケープ不要のため手動で書く（高速化）
        _output!.Write("{\"rc\":1");
        if (data != null)
        {
            _output.Write(",\"d\":\"");
            _output.Write(data);
            _output.Write('"');
        }
        if (filename != null)
        {
            _output.Write(",\"f\":\"");
            _output.Write(filename);
            _output.Write('"');
        }
        _output.WriteLine('}');

        // 1000 レコードごとにフラッシュ（進捗可視化とメモリ管理）
        if (_recordCount % 1000 == 0)
            _output.Flush();
    }

    private void WriteFileSwitch(string? filename)
    {
        _output!.Write("{\"rc\":-1");
        if (filename != null)
        {
            _output.Write(",\"f\":\"");
            _output.Write(filename);
            _output.Write('"');
        }
        _output.WriteLine('}');
        _output.Flush();
    }

    private void WriteEof()
    {
        _output!.WriteLine("{\"rc\":0}");
        _output.Flush();
    }

    // ──────────────────────────────────────────────────
    //  シャットダウン
    // ──────────────────────────────────────────────────

    private void Shutdown(int exitCode)
    {
        if (_shutdownRequested) return;
        _shutdownRequested = true;

        JVLinkWrapper.Log($"DumpForm: シャットダウン (exit_code={exitCode})");

        try { _output?.Flush(); }
        catch { /* ignore */ }
        try { _output?.Close(); }
        catch { /* ignore */ }
        try { _wrapper.Dispose(); }
        catch { /* ignore */ }

        Environment.ExitCode = exitCode;
        Application.Exit();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _downloadTimer?.Dispose();
            _output?.Dispose();
            _wrapper.Dispose();
        }
        base.Dispose(disposing);
    }
}

// ──────────────────────────────────────────────────
//  マルチダンプモード: JVInit を1回だけ呼び、
//  stdin から複数のダンプリクエストを逐次処理する
// ──────────────────────────────────────────────────

/// <summary>
/// マルチダンプ用フォーム.
///
/// JV-Link COM を ActiveX コントロールとしてホストし、
/// JVInit を起動時に1回だけ呼び出す。
/// その後、stdin から JSON Lines でダンプリクエストを受け取り、
/// JVOpen → JVRead ループ → JSONL ファイル書き出し → JVClose を繰り返す。
///
/// これにより、フェーズごとのプロセス起動と JVInit ダイアログを回避する。
/// </summary>
internal sealed class MultiDumpForm : Form
{
    private static readonly JsonSerializerOptions s_jsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    private readonly JVLinkWrapper _wrapper = new();
    private readonly string _appId;
    private bool _shutdownRequested;

    // stdin 非同期読み取り状態
    private Task<string?>? _pendingRead;

    // ダンプごとの状態（リクエストごとにリセット）
    private StreamWriter? _output;
    private int _currentBufferSize = 110000;
    private int _downloadCount;
    private int _fileCount;
    private int _recordCount;
    private System.Windows.Forms.Timer? _downloadTimer;

    // JVOpen の戻り値（レスポンス送信用に保持）
    private int _openReturnCode;
    private int _openReadCount;
    private int _openDownloadCount;
    private string _openTimestamp = "";

    public MultiDumpForm(string appId)
    {
        _appId = appId;
        // 不可視フォーム（ActiveX ホスト用）
        Text = "jvlink-multi-dump";
        ShowInTaskbar = false;
        FormBorderStyle = FormBorderStyle.FixedToolWindow;
        Opacity = 0;
        Size = new System.Drawing.Size(1, 1);
        StartPosition = FormStartPosition.Manual;
        Location = new System.Drawing.Point(-10000, -10000);
    }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        JVLinkWrapper.Log("MultiDumpForm: 起動完了、初期化開始");
        BeginInvoke(new Action(Initialize));
    }

    private void Initialize()
    {
        try
        {
            int rc = _wrapper.Init(_appId, this);

            var resp = new Dictionary<string, object?>
            {
                ["type"] = "init",
                ["ok"] = rc == 0,
                ["return_code"] = rc,
            };
            Console.WriteLine(JsonSerializer.Serialize(resp, s_jsonOptions));
            Console.Out.Flush();

            if (rc != 0)
            {
                JVLinkWrapper.Log($"MultiDumpForm: JVInit エラー rc={rc}");
                Shutdown(1);
                return;
            }

            JVLinkWrapper.Log("MultiDumpForm: JVInit 成功、リクエスト待機開始");
            ScheduleNextStdinRead();
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"MultiDumpForm: 初期化エラー: {ex.Message}");
            var resp = new Dictionary<string, object?>
            {
                ["type"] = "init",
                ["ok"] = false,
                ["error"] = ex.Message,
            };
            Console.WriteLine(JsonSerializer.Serialize(resp, s_jsonOptions));
            Console.Out.Flush();
            Shutdown(1);
        }
    }

    // ──────────────────────────────────────────────────
    //  stdin 読み取り（BridgeForm と同パターン）
    // ──────────────────────────────────────────────────

    private void ScheduleNextStdinRead()
    {
        if (_shutdownRequested) return;
        _pendingRead = Task.Run(() => Console.ReadLine());
        _pendingRead.ContinueWith(_ =>
        {
            if (!_shutdownRequested && IsHandleCreated && !IsDisposed)
            {
                try { BeginInvoke(new Action(OnStdinReady)); }
                catch { /* Form already disposed */ }
            }
        }, TaskScheduler.Default);
    }

    private void OnStdinReady()
    {
        if (_shutdownRequested || _pendingRead == null || !_pendingRead.IsCompleted)
            return;

        string? line = _pendingRead.Result;
        if (line == null)
        {
            JVLinkWrapper.Log("MultiDumpForm: stdin 閉鎖、シャットダウン");
            Shutdown(0);
            return;
        }

        if (string.IsNullOrWhiteSpace(line))
        {
            ScheduleNextStdinRead();
            return;
        }

        try
        {
            var doc = JsonDocument.Parse(line);
            var root = doc.RootElement;
            var cmd = root.GetProperty("cmd").GetString() ?? "";

            if (cmd == "quit")
            {
                var resp = new Dictionary<string, object?> { ["ok"] = true };
                Console.WriteLine(JsonSerializer.Serialize(resp, s_jsonOptions));
                Console.Out.Flush();
                Shutdown(0);
                return;
            }

            if (cmd == "dump")
            {
                var dataspec = root.GetProperty("dataspec").GetString()!;
                var fromtime = root.GetProperty("fromtime").GetString()!;
                var option = root.GetProperty("option").GetInt32();
                var outputPath = root.GetProperty("output_path").GetString()!;
                var bufferSize = root.TryGetProperty("buffer_size", out var bs)
                    ? bs.GetInt32() : 110000;

                StartDump(dataspec, fromtime, option, outputPath, bufferSize);
                return; // ダンプ完了後に ScheduleNextStdinRead が呼ばれる
            }

            // 未知のコマンド
            var errResp = new Dictionary<string, object?>
            {
                ["ok"] = false,
                ["error"] = $"Unknown command: {cmd}",
            };
            Console.WriteLine(JsonSerializer.Serialize(errResp, s_jsonOptions));
            Console.Out.Flush();
            ScheduleNextStdinRead();
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"MultiDumpForm: コマンド処理エラー: {ex.Message}");
            var errResp = new Dictionary<string, object?>
            {
                ["ok"] = false,
                ["error"] = ex.Message,
            };
            Console.WriteLine(JsonSerializer.Serialize(errResp, s_jsonOptions));
            Console.Out.Flush();
            ScheduleNextStdinRead();
        }
    }

    // ──────────────────────────────────────────────────
    //  ダンプ実行
    // ──────────────────────────────────────────────────

    private void StartDump(
        string dataspec, string fromtime, int option,
        string outputPath, int bufferSize)
    {
        // ダンプごとの状態をリセット
        _currentBufferSize = bufferSize;
        _downloadCount = 0;
        _fileCount = 0;
        _recordCount = 0;
        _openReturnCode = -9999;
        _openReadCount = 0;
        _openDownloadCount = 0;
        _openTimestamp = "";

        try
        {
            // 出力ディレクトリの作成
            var dir = Path.GetDirectoryName(Path.GetFullPath(outputPath));
            if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
                Directory.CreateDirectory(dir);

            _output = new StreamWriter(outputPath, false, new UTF8Encoding(false))
            {
                AutoFlush = false,
            };

            JVLinkWrapper.Log(
                $"MultiDumpForm: ダンプ開始 dataspec={dataspec}, " +
                $"fromtime={fromtime}, option={option}");

            // JVOpen
            var (rc, readCount, downloadCount, timestamp) = _wrapper.Open(
                dataspec, fromtime, option);

            _openReturnCode = rc;
            _openReadCount = readCount;
            _openDownloadCount = downloadCount;
            _openTimestamp = timestamp;

            WriteMeta(rc, readCount, downloadCount, timestamp);

            if (rc != 0 || readCount == 0)
            {
                JVLinkWrapper.Log(
                    $"MultiDumpForm: JVOpen rc={rc}, readCount={readCount} → スキップ");
                FinishDump();
                return;
            }

            JVLinkWrapper.Log(
                $"MultiDumpForm: JVOpen 成功 readCount={readCount}, " +
                $"downloadCount={downloadCount}");
            _downloadCount = downloadCount;

            if (downloadCount > 0)
                StartDownloadWait();
            else
                ScheduleNextRead();
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"MultiDumpForm: ダンプ開始エラー: {ex.Message}");
            FinishDump();
        }
    }

    /// <summary>ダウンロード完了を Timer ベースで待機する.</summary>
    private void StartDownloadWait()
    {
        JVLinkWrapper.Log(
            $"MultiDumpForm: ダウンロード待機開始 ({_downloadCount} ファイル)");
        _downloadTimer = new System.Windows.Forms.Timer { Interval = 100 };
        _downloadTimer.Tick += OnDownloadTick;
        _downloadTimer.Start();
    }

    private void OnDownloadTick(object? sender, EventArgs e)
    {
        var status = _wrapper.Status();
        if (status >= _downloadCount)
        {
            _downloadTimer!.Stop();
            _downloadTimer.Dispose();
            _downloadTimer = null;
            JVLinkWrapper.Log(
                $"MultiDumpForm: ダウンロード完了 {status}/{_downloadCount}");
            ScheduleNextRead();
        }
        else if (status < 0)
        {
            _downloadTimer!.Stop();
            _downloadTimer.Dispose();
            _downloadTimer = null;
            JVLinkWrapper.Log(
                $"MultiDumpForm: ダウンロードエラー status={status}");
            FinishDump();
        }
        // else: まだダウンロード中、Timer が再度発火する
    }

    /// <summary>
    /// 次の JVRead を BeginInvoke でスケジュールする.
    /// メッセージキュー経由で呼び出すことで、
    /// JV-Link 内部の PostMessage/SendMessage が処理される。
    /// </summary>
    private void ScheduleNextRead()
    {
        if (!_shutdownRequested)
            BeginInvoke(new Action(DoRead));
    }

    private void DoRead()
    {
        if (_shutdownRequested) return;

        try
        {
            var (rc, data, filename) = _wrapper.Read(_currentBufferSize);

            if (rc > 0)
            {
                _recordCount++;
                WriteRecord(data, filename);
                ScheduleNextRead();
            }
            else if (rc == -1)
            {
                _fileCount++;
                WriteFileSwitch(filename);
                if (_fileCount % 10 == 0)
                    JVLinkWrapper.Log(
                        $"MultiDumpForm: 進捗 {_fileCount}/{_openReadCount} ファイル, " +
                        $"{_recordCount} レコード");
                ScheduleNextRead();
            }
            else if (rc == -3)
            {
                // ダウンロード/解凍待ち: Timer で遅延リトライ
                var retryTimer = new System.Windows.Forms.Timer { Interval = 500 };
                retryTimer.Tick += (s, ev) =>
                {
                    retryTimer.Stop();
                    retryTimer.Dispose();
                    ScheduleNextRead();
                };
                retryTimer.Start();
            }
            else if (rc == 0)
            {
                WriteEof();
                JVLinkWrapper.Log(
                    $"MultiDumpForm: 完了 - {_recordCount} レコード, " +
                    $"{_fileCount} ファイル");
                FinishDump();
            }
            else
            {
                JVLinkWrapper.Log($"MultiDumpForm: JVRead エラー rc={rc}");
                try { WriteEof(); }
                catch { /* ignore */ }
                FinishDump();
            }
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"MultiDumpForm: Read エラー: {ex.Message}");
            try { WriteEof(); }
            catch { /* ignore */ }
            FinishDump();
        }
    }

    /// <summary>
    /// 現在のダンプを完了し、レスポンスを stdout に送信して次のリクエスト待機に戻る.
    /// </summary>
    private void FinishDump()
    {
        // 出力ファイルのクローズ
        try { _output?.Flush(); }
        catch { /* ignore */ }
        try { _output?.Close(); }
        catch { /* ignore */ }
        _output = null;

        // JVClose（次の JVOpen のためにセッションを閉じる）
        try { _wrapper.Close(); }
        catch { /* ignore */ }

        // レスポンスを stdout に送信
        var resp = new Dictionary<string, object?>
        {
            ["ok"] = true,
            ["return_code"] = _openReturnCode,
            ["read_count"] = _openReadCount,
            ["download_count"] = _openDownloadCount,
            ["timestamp"] = _openTimestamp,
        };
        Console.WriteLine(JsonSerializer.Serialize(resp, s_jsonOptions));
        Console.Out.Flush();

        JVLinkWrapper.Log("MultiDumpForm: ダンプ応答送信完了、次のリクエスト待機");

        // 次のリクエストを待機
        ScheduleNextStdinRead();
    }

    // ──────────────────────────────────────────────────
    //  JSONL 書き出し（DumpForm と同一ロジック）
    // ──────────────────────────────────────────────────

    private void WriteMeta(int rc, int readCount, int downloadCount, string timestamp)
    {
        var meta = new Dictionary<string, object?>
        {
            ["type"] = "meta",
            ["return_code"] = rc,
            ["read_count"] = readCount,
            ["download_count"] = downloadCount,
            ["timestamp"] = timestamp,
        };
        _output!.WriteLine(JsonSerializer.Serialize(meta, s_jsonOptions));
        _output.Flush();
    }

    private void WriteRecord(string? data, string? filename)
    {
        _output!.Write("{\"rc\":1");
        if (data != null)
        {
            _output.Write(",\"d\":\"");
            _output.Write(data);
            _output.Write('"');
        }
        if (filename != null)
        {
            _output.Write(",\"f\":\"");
            _output.Write(filename);
            _output.Write('"');
        }
        _output.WriteLine('}');

        if (_recordCount % 1000 == 0)
            _output.Flush();
    }

    private void WriteFileSwitch(string? filename)
    {
        _output!.Write("{\"rc\":-1");
        if (filename != null)
        {
            _output.Write(",\"f\":\"");
            _output.Write(filename);
            _output.Write('"');
        }
        _output.WriteLine('}');
        _output.Flush();
    }

    private void WriteEof()
    {
        _output!.WriteLine("{\"rc\":0}");
        _output.Flush();
    }

    // ──────────────────────────────────────────────────
    //  シャットダウン
    // ──────────────────────────────────────────────────

    private void Shutdown(int exitCode)
    {
        if (_shutdownRequested) return;
        _shutdownRequested = true;

        JVLinkWrapper.Log($"MultiDumpForm: シャットダウン (exit_code={exitCode})");

        try { _output?.Flush(); }
        catch { /* ignore */ }
        try { _output?.Close(); }
        catch { /* ignore */ }
        try { _wrapper.Dispose(); }
        catch { /* ignore */ }

        Environment.ExitCode = exitCode;
        Application.Exit();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _downloadTimer?.Dispose();
            _output?.Dispose();
            _wrapper.Dispose();
        }
        base.Dispose(disposing);
    }
}

// ──────────────────────────────────────────────────
//  インタラクティブモード（既存の stdin/stdout ブリッジ）
// ──────────────────────────────────────────────────

/// <summary>
/// jvlink-bridge のホストフォーム（インタラクティブモード）.
///
/// VB.NET/VC++ 公式サンプルと同じアーキテクチャ:
///   - Application.Run() による正規の Windows Forms メッセージループ
///   - フォーム上に AxJVLink (ActiveX コントロール) をホスト
///   - メッセージループが JV-Link 内部の PostMessage/SendMessage を処理
///
/// stdin から JSON Lines コマンドを非同期で受信し、
/// BeginInvoke でメインスレッド（STA）に通知して COM 呼び出しを実行する。
///
/// 【注意】ダンプモードへの移行に伴い、このモードは主にリアルタイム取得用に残されている。
/// </summary>
public sealed class BridgeForm : Form
{
    private static readonly JsonSerializerOptions s_jsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    private readonly JVLinkWrapper _wrapper = new();
    private Task<string?>? _pendingRead;
    private bool _shutdownRequested;

    public BridgeForm()
    {
        // 不可視フォーム（ActiveX ホスト用 + メッセージキューのアンカー）
        // Application.Run() がフォームを表示するが、Opacity=0 で透明
        Text = "jvlink-bridge";
        ShowInTaskbar = false;
        FormBorderStyle = FormBorderStyle.FixedToolWindow;
        Opacity = 0;
        Size = new System.Drawing.Size(1, 1);
        StartPosition = FormStartPosition.Manual;
        Location = new System.Drawing.Point(-10000, -10000);
    }

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        JVLinkWrapper.Log("BridgeForm: 起動完了、stdin 待機開始");

        // 最初の stdin 読み込みをスケジュール
        ScheduleNextRead();
    }

    /// <summary>
    /// stdin の非同期読み込みをスケジュールする.
    /// 読み込み完了時に BeginInvoke でメインスレッド（STA）に通知する。
    ///
    /// BeginInvoke は PostMessage でメッセージキューに投入するため、
    /// JV-Link の内部メッセージと同じキューで順番に処理される。
    /// これにより:
    ///   - JV-Link の PostMessage が先に処理される（メッセージ優先度）
    ///   - コマンド処理の間にメッセージループが回る
    ///   - CPU スピンが発生しない
    /// </summary>
    private void ScheduleNextRead()
    {
        if (_shutdownRequested) return;

        _pendingRead = Task.Run(() => Console.ReadLine());
        _pendingRead.ContinueWith(_ =>
        {
            if (!_shutdownRequested && IsHandleCreated && !IsDisposed)
            {
                try { BeginInvoke(new Action(OnStdinReady)); }
                catch { /* Form already disposed */ }
            }
        }, TaskScheduler.Default);
    }

    /// <summary>
    /// stdin からコマンドが到着した際の処理.
    /// BeginInvoke 経由でメインスレッド（STA）で実行される。
    /// </summary>
    private void OnStdinReady()
    {
        if (_shutdownRequested || _pendingRead == null || !_pendingRead.IsCompleted)
            return;

        string? line = _pendingRead.Result;
        if (line == null)
        {
            // stdin が閉じられた → 終了
            Shutdown();
            return;
        }

        if (!string.IsNullOrWhiteSpace(line))
        {
            bool continueRunning = ProcessCommandAndRespond(line);
            if (!continueRunning)
            {
                Shutdown();
                return;
            }
        }

        // 次のコマンドを待機
        ScheduleNextRead();
    }

    private void Shutdown()
    {
        if (_shutdownRequested) return;
        _shutdownRequested = true;

        JVLinkWrapper.Log("BridgeForm: シャットダウン開始");
        _wrapper.Dispose();
        Application.Exit();
    }

    /// <summary>
    /// コマンドを処理しレスポンスを stdout に書き出す.
    /// </summary>
    /// <returns>true = 続行, false = 終了</returns>
    private bool ProcessCommandAndRespond(string line)
    {
        Dictionary<string, object?> response;
        try
        {
            var doc = JsonDocument.Parse(line);
            var root = doc.RootElement;
            var cmd = root.GetProperty("cmd").GetString() ?? "";

            if (cmd == "quit")
            {
                var quitResp = new Dictionary<string, object?> { ["ok"] = true };
                Console.WriteLine(JsonSerializer.Serialize(quitResp, s_jsonOptions));
                Console.Out.Flush();
                return false;
            }

            response = cmd switch
            {
                "init" => HandleInit(root),
                "open" => HandleOpen(root),
                "read" => HandleRead(root),
                "close" => HandleClose(),
                "status" => HandleStatus(),
                "skip" => HandleSkip(),
                "rt_open" => HandleRTOpen(root),
                "cancel" => HandleCancel(),
                _ => new Dictionary<string, object?>
                {
                    ["ok"] = false,
                    ["error"] = $"Unknown command: {cmd}",
                },
            };
        }
        catch (Exception ex)
        {
            response = new Dictionary<string, object?>
            {
                ["ok"] = false,
                ["error"] = ex.Message,
                ["error_type"] = ex.GetType().Name,
                ["return_code"] = -9999,
            };
            JVLinkWrapper.Log($"ERROR: {ex}");
        }

        Console.WriteLine(JsonSerializer.Serialize(response, s_jsonOptions));
        Console.Out.Flush();
        return true;
    }

    // ──────────────────────────────────────────────────
    //  コマンドハンドラ
    // ──────────────────────────────────────────────────

    private Dictionary<string, object?> HandleInit(JsonElement root)
    {
        var appId = root.TryGetProperty("app_id", out var v)
            ? v.GetString() ?? "UNKNOWN"
            : "UNKNOWN";

        var rc = _wrapper.Init(appId, this);

        return new Dictionary<string, object?>
        {
            ["ok"] = rc == 0,
            ["return_code"] = rc,
        };
    }

    private Dictionary<string, object?> HandleOpen(JsonElement root)
    {
        var dataspec = root.GetProperty("dataspec").GetString()!;
        var fromtime = root.GetProperty("fromtime").GetString()!;
        var option = root.GetProperty("option").GetInt32();
        var (rc, readCount, downloadCount, timestamp) = _wrapper.Open(dataspec, fromtime, option);
        return new Dictionary<string, object?>
        {
            ["ok"] = rc >= 0,
            ["return_code"] = rc,
            ["readcount"] = readCount,
            ["downloadcount"] = downloadCount,
            ["timestamp"] = timestamp,
        };
    }

    private Dictionary<string, object?> HandleRead(JsonElement root)
    {
        var bufferSize = root.TryGetProperty("buffer_size", out var v) ? v.GetInt32() : 110000;
        var (rc, data, filename) = _wrapper.Read(bufferSize);
        return new Dictionary<string, object?>
        {
            ["return_code"] = rc,
            ["data"] = data,
            ["filename"] = filename,
        };
    }

    private Dictionary<string, object?> HandleClose()
    {
        var rc = _wrapper.Close();
        return new Dictionary<string, object?>
        {
            ["ok"] = true,
            ["return_code"] = rc,
        };
    }

    private Dictionary<string, object?> HandleStatus()
    {
        var status = _wrapper.Status();
        return new Dictionary<string, object?>
        {
            ["ok"] = true,
            ["status"] = status,
        };
    }

    private Dictionary<string, object?> HandleSkip()
    {
        _wrapper.Skip();
        return new Dictionary<string, object?> { ["ok"] = true };
    }

    private Dictionary<string, object?> HandleRTOpen(JsonElement root)
    {
        var dataspec = root.GetProperty("dataspec").GetString()!;
        var key = root.GetProperty("key").GetString()!;
        var rc = _wrapper.RTOpen(dataspec, key);
        return new Dictionary<string, object?>
        {
            ["ok"] = rc >= 0,
            ["return_code"] = rc,
        };
    }

    private Dictionary<string, object?> HandleCancel()
    {
        _wrapper.Cancel();
        return new Dictionary<string, object?> { ["ok"] = true };
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _wrapper.Dispose();
        }
        base.Dispose(disposing);
    }
}

// ──────────────────────────────────────────────────
//  エントリポイント
// ──────────────────────────────────────────────────

/// <summary>
/// jvlink-bridge エントリポイント.
///
/// 2つのモードをサポートする:
///   1. dump モード: コマンドライン引数で JVOpen → JVRead ループ → JSONL 書き出し
///      Usage: jvlink-bridge dump &lt;app_id&gt; &lt;dataspec&gt; &lt;fromtime&gt; &lt;option&gt; &lt;output_path&gt; [buffer_size]
///
///   2. bridge モード（引数なし）: stdin/stdout の JSON Lines プロトコルで対話
///      リアルタイム取得など、対話的な操作に使用する
/// </summary>
public static class Program
{
    [STAThread]
    public static void Main(string[] args)
    {
        Console.InputEncoding = Encoding.UTF8;
        Console.OutputEncoding = Encoding.UTF8;

        // .NET 10 では cp932 (Shift-JIS) が既定で利用不可のため登録
        Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        if (args.Length > 0 && args[0] == "multi-dump")
        {
            // マルチダンプモード: JVInit を1回だけ呼び、stdin から複数リクエストを処理
            if (args.Length < 2)
            {
                Console.Error.WriteLine(
                    "Usage: jvlink-bridge multi-dump <app_id>");
                Environment.ExitCode = 2;
                return;
            }

            var appId = args[1];
            JVLinkWrapper.Log($"jvlink-bridge multi-dump 起動: app_id={appId}");
            Application.Run(new MultiDumpForm(appId));
        }
        else if (args.Length > 0 && args[0] == "dump")
        {
            // ダンプモード（単発、後方互換用）
            if (args.Length < 6)
            {
                Console.Error.WriteLine(
                    "Usage: jvlink-bridge dump <app_id> <dataspec> <fromtime> <option> <output_path> [buffer_size]");
                Environment.ExitCode = 2;
                return;
            }

            var dumpArgs = new DumpArgs(
                AppId: args[1],
                Dataspec: args[2],
                Fromtime: args[3],
                Option: int.Parse(args[4]),
                OutputPath: args[5],
                BufferSize: args.Length > 6 ? int.Parse(args[6]) : 110000
            );

            JVLinkWrapper.Log(
                $"jvlink-bridge dump 起動: dataspec={dumpArgs.Dataspec}, " +
                $"fromtime={dumpArgs.Fromtime}, option={dumpArgs.Option}");

            Application.Run(new DumpForm(dumpArgs));
        }
        else
        {
            // インタラクティブ（ブリッジ）モード
            JVLinkWrapper.Log("jvlink-bridge 起動（bridge モード）");
            Application.Run(new BridgeForm());
        }

        JVLinkWrapper.Log("jvlink-bridge 終了");
    }
}
