using System.Text.Json;
using System.Text.Json.Serialization;
using System.Windows.Forms;
using JvlinkBridge.Core;

namespace JvlinkBridge.Forms;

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
    private JsonlWriter? _writer;
    private DownloadWaiter? _downloadWaiter;
    private ReadLoop? _readLoop;

    // JVOpen の戻り値（レスポンス送信用に保持）
    private int _openReturnCode;
    private int _openReadCount;
    private int _openDownloadCount;
    private string _openTimestamp = "";

    // JVRead エラー追跡
    private bool _jvReadError;

    // ack 応答の送信済みフラグ（2段階プロトコル用）
    private bool _ackSent;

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
    //  stdin 読み取り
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
                    ? bs.GetInt32() : Constants.DefaultBufferSize;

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
        _openReturnCode = -9999;
        _openReadCount = 0;
        _openDownloadCount = 0;
        _openTimestamp = "";
        _jvReadError = false;
        _ackSent = false;
        _downloadWaiter?.Dispose();
        _downloadWaiter = null;
        _readLoop = null;

        try
        {
            _writer = new JsonlWriter(outputPath);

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

            _writer.WriteMeta(rc, readCount, downloadCount, timestamp);

            // 早期応答（ack）: JVOpen の結果を即座に Python へ返す。
            // Python はこの応答を受け取り次第、JSONL の tail-f 読取を開始できる。
            SendAck(rc == 0 && readCount > 0, rc, readCount, downloadCount, timestamp);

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

            // ReadLoop の準備
            _readLoop = new ReadLoop(
                _wrapper, _writer, this, "MultiDumpForm",
                bufferSize, readCount);

            if (downloadCount > 0)
            {
                _downloadWaiter = new DownloadWaiter(_wrapper, "MultiDumpForm");
                _downloadWaiter.Start(
                    downloadCount,
                    onComplete: () => _readLoop.Start(
                        onComplete: FinishDump,
                        onError: FinishDumpWithError),
                    onError: FinishDumpWithError);
            }
            else
            {
                _readLoop.Start(
                    onComplete: FinishDump,
                    onError: FinishDumpWithError);
            }
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"MultiDumpForm: ダンプ開始エラー: {ex.Message}");
            if (!_ackSent)
                SendAck(false, _openReturnCode, 0, 0, "", ex.Message);
            FinishDump();
        }
    }

    /// <summary>
    /// 早期応答（ack）を stdout に送信する。
    /// Python 側はこの応答で DumpResult を即座に構築し、
    /// JSONL ファイルの tail-f 読取を開始できる。
    /// </summary>
    private void SendAck(
        bool ok, int rc, int readCount, int downloadCount,
        string timestamp, string? error = null)
    {
        var ack = new Dictionary<string, object?>
        {
            ["type"] = "ack",
            ["ok"] = ok,
            ["return_code"] = rc,
            ["read_count"] = readCount,
            ["download_count"] = downloadCount,
            ["timestamp"] = timestamp,
        };
        if (error != null)
            ack["error"] = error;
        Console.WriteLine(JsonSerializer.Serialize(ack, s_jsonOptions));
        Console.Out.Flush();
        _ackSent = true;
    }

    /// <summary>JVRead エラー発生時のダンプ完了.</summary>
    private void FinishDumpWithError()
    {
        _jvReadError = true;
        FinishDump();
    }

    /// <summary>
    /// 現在のダンプを完了し、レスポンスを stdout に送信して次のリクエスト待機に戻る.
    /// </summary>
    private void FinishDump()
    {
        // 出力ファイルのクローズ
        _writer?.FlushAndClose();
        _writer?.Dispose();
        _writer = null;

        // ダウンロード待機の停止
        _downloadWaiter?.Dispose();
        _downloadWaiter = null;

        // JVClose（次の JVOpen のためにセッションを閉じる）
        try { _wrapper.Close(); }
        catch { /* ignore */ }

        // 完了応答（done）を stdout に送信
        var resp = new Dictionary<string, object?>
        {
            ["type"] = "done",
            ["ok"] = !_jvReadError,
            ["return_code"] = _openReturnCode,
            ["read_count"] = _openReadCount,
            ["download_count"] = _openDownloadCount,
            ["timestamp"] = _openTimestamp,
        };
        if (_jvReadError)
            resp["error"] = "JVRead ファイル異常が発生しました。JVFiledelete で破損ファイルを削除済みです。再実行してください。";
        Console.WriteLine(JsonSerializer.Serialize(resp, s_jsonOptions));
        Console.Out.Flush();

        JVLinkWrapper.Log("MultiDumpForm: ダンプ応答送信完了、次のリクエスト待機");

        // 次のリクエストを待機
        ScheduleNextStdinRead();
    }

    // ──────────────────────────────────────────────────
    //  シャットダウン
    // ──────────────────────────────────────────────────

    private void Shutdown(int exitCode)
    {
        if (_shutdownRequested) return;
        _shutdownRequested = true;

        _readLoop?.Stop();
        _writer?.FlushAndClose();
        _writer?.Dispose();

        // COM クリーンアップはネイティブクラッシュの可能性があるため、
        // 全ログ出力と stderr フラッシュを Dispose の前に完了させる。
        JVLinkWrapper.Log($"MultiDumpForm: シャットダウン完了 (exit_code={exitCode})");
        Console.Error.Flush();

        try { _wrapper.Dispose(); }
        catch { /* ignore */ }

        Environment.ExitCode = exitCode;
        Application.Exit();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _downloadWaiter?.Dispose();
            _writer?.Dispose();
            _wrapper.Dispose();
        }
        base.Dispose(disposing);
    }
}
