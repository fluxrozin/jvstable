using System.Windows.Forms;

namespace JvlinkBridge.Core;

/// <summary>
/// JV-Link ダウンロード完了を Timer ベースで待機する.
///
/// DumpForm / MultiDumpForm で重複していたダウンロード待機ロジックを共通化したクラス。
/// </summary>
internal sealed class DownloadWaiter : IDisposable
{
    private readonly JVLinkWrapper _wrapper;
    private readonly string _logPrefix;
    private int _downloadCount;
    private System.Windows.Forms.Timer? _timer;
    private Action? _onComplete;
    private Action? _onError;
    private bool _disposed;

    public DownloadWaiter(JVLinkWrapper wrapper, string logPrefix)
    {
        _wrapper = wrapper;
        _logPrefix = logPrefix;
    }

    /// <summary>
    /// ダウンロード完了待機を開始する.
    /// </summary>
    /// <param name="downloadCount">JVOpen が返したダウンロードファイル数.</param>
    /// <param name="onComplete">ダウンロード完了時のコールバック.</param>
    /// <param name="onError">ダウンロードエラー時のコールバック.</param>
    public void Start(int downloadCount, Action onComplete, Action onError)
    {
        _downloadCount = downloadCount;
        _onComplete = onComplete;
        _onError = onError;

        JVLinkWrapper.Log($"{_logPrefix}: ダウンロード待機開始 ({downloadCount} ファイル)");

        _timer = new System.Windows.Forms.Timer
        {
            Interval = Constants.DownloadCheckIntervalMs,
        };
        _timer.Tick += OnTick;
        _timer.Start();
    }

    private void OnTick(object? sender, EventArgs e)
    {
        var status = _wrapper.Status();
        if (status >= _downloadCount)
        {
            Stop();
            JVLinkWrapper.Log($"{_logPrefix}: ダウンロード完了 {status}/{_downloadCount}");
            _onComplete?.Invoke();
        }
        else if (status < 0)
        {
            Stop();
            JVLinkWrapper.Log($"{_logPrefix}: ダウンロードエラー status={status}");
            _onError?.Invoke();
        }
        // else: まだダウンロード中、Timer が再度発火する
    }

    private void Stop()
    {
        if (_timer != null)
        {
            _timer.Stop();
            _timer.Dispose();
            _timer = null;
        }
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        Stop();
    }
}
