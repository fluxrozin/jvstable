using System.Text.Json;
using System.Text.Json.Serialization;
using System.Windows.Forms;

namespace JvlinkBridge.Forms;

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
        var bufferSize = root.TryGetProperty("buffer_size", out var v)
            ? v.GetInt32() : Constants.DefaultBufferSize;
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
