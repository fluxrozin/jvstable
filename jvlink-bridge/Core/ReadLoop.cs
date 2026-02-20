using System.Windows.Forms;

namespace JvlinkBridge.Core;

/// <summary>
/// JVRead ループの共通実装.
///
/// DumpForm / MultiDumpForm で重複していた
/// BeginInvoke 経由の JVRead スケジューリングとレコード読み取りロジックを共通化したクラス。
///
/// 1回の BeginInvoke コールバックで最大 <see cref="Constants.ReadBatchSize"/> 件を
/// まとめて読み取ることで、メッセージキュー往復のオーバーヘッドを削減する。
/// </summary>
internal sealed class ReadLoop
{
    private readonly JVLinkWrapper _wrapper;
    private readonly JsonlWriter _writer;
    private readonly Form _hostForm;
    private readonly string _logPrefix;
    private readonly int _bufferSize;
    private readonly int _openReadCount;
    private int _fileCount;
    private bool _stopped;
    private DateTime _lastProgressLog = DateTime.MinValue;
    private static readonly TimeSpan ProgressLogInterval = TimeSpan.FromSeconds(10);

    /// <summary>読み取ったファイル数.</summary>
    public int FileCount => _fileCount;

    /// <summary>
    /// ReadLoop を初期化する.
    /// </summary>
    /// <param name="wrapper">JV-Link COM ラッパー.</param>
    /// <param name="writer">JSONL 出力先.</param>
    /// <param name="hostForm">BeginInvoke のホストフォーム.</param>
    /// <param name="logPrefix">ログ出力時のプレフィックス.</param>
    /// <param name="bufferSize">JVRead のバッファサイズ.</param>
    /// <param name="openReadCount">JVOpen が返した読み取りファイル数（進捗表示用）.</param>
    public ReadLoop(
        JVLinkWrapper wrapper,
        JsonlWriter writer,
        Form hostForm,
        string logPrefix,
        int bufferSize,
        int openReadCount)
    {
        _wrapper = wrapper;
        _writer = writer;
        _hostForm = hostForm;
        _logPrefix = logPrefix;
        _bufferSize = bufferSize;
        _openReadCount = openReadCount;
    }

    /// <summary>
    /// 読み取りループを開始する.
    /// </summary>
    /// <param name="onComplete">全レコード読み取り完了時のコールバック.</param>
    /// <param name="onError">エラー発生時のコールバック.</param>
    public void Start(Action onComplete, Action onError)
    {
        _stopped = false;
        ScheduleNext(onComplete, onError);
    }

    /// <summary>読み取りを停止する.</summary>
    public void Stop()
    {
        _stopped = true;
    }

    private void ScheduleNext(Action onComplete, Action onError)
    {
        if (_stopped) return;
        _hostForm.BeginInvoke(new Action(() => DoReadBatch(onComplete, onError)));
    }

    /// <summary>
    /// 最大 <see cref="Constants.ReadBatchSize"/> 件の JVRead を1回のコールバックで処理する.
    /// データレコード (rc &gt; 0) とファイル切替 (rc == -1) はバッチ内で連続処理し、
    /// EOF・ダウンロード待ち・エラー時はバッチを中断して適切なハンドリングに移る。
    /// </summary>
    private void DoReadBatch(Action onComplete, Action onError)
    {
        if (_stopped) return;

        try
        {
            for (int i = 0; i < Constants.ReadBatchSize; i++)
            {
                var (rc, data, filename) = _wrapper.Read(_bufferSize);

                if (rc > 0)
                {
                    _writer.WriteRecord(data, filename);
                    continue;
                }

                if (rc == Constants.RC_FileSwitch)
                {
                    _fileCount++;
                    _writer.WriteFileSwitch(filename);
                    var now = DateTime.UtcNow;
                    if (now - _lastProgressLog >= ProgressLogInterval
                        || _fileCount == _openReadCount)
                    {
                        var pct = _openReadCount > 0
                            ? (int)(100L * _fileCount / _openReadCount)
                            : 0;
                        JVLinkWrapper.Log(
                            $"{_logPrefix}: 進捗 {pct}% {_fileCount}/{_openReadCount} ファイル, " +
                            $"{_writer.RecordCount} レコード");
                        _lastProgressLog = now;
                    }
                    continue;
                }

                if (rc == Constants.RC_DownloadWait)
                {
                    var retryTimer = new System.Windows.Forms.Timer
                    {
                        Interval = Constants.DownloadRetryIntervalMs,
                    };
                    retryTimer.Tick += (s, ev) =>
                    {
                        retryTimer.Stop();
                        retryTimer.Dispose();
                        ScheduleNext(onComplete, onError);
                    };
                    retryTimer.Start();
                    return;
                }

                if (rc == Constants.RC_Eof)
                {
                    _writer.WriteEof();
                    JVLinkWrapper.Log(
                        $"{_logPrefix}: 完了 - {_writer.RecordCount} レコード, {_fileCount} ファイル");
                    onComplete();
                    return;
                }

                if (rc <= -400 && rc >= -499)
                {
                    JVLinkWrapper.Log(
                        $"ERROR {_logPrefix}: JVRead ファイル異常 rc={rc}, file={filename}");

                    if (!string.IsNullOrEmpty(filename))
                    {
                        try { _wrapper.FileDelete(filename); }
                        catch (Exception ex)
                        {
                            JVLinkWrapper.Log(
                                $"ERROR {_logPrefix}: FileDelete 失敗: {ex.Message}");
                        }
                    }

                    try { _writer.WriteError(rc); }
                    catch { /* ignore */ }
                    onError();
                    return;
                }

                // 未知のエラーコード
                JVLinkWrapper.Log($"ERROR {_logPrefix}: JVRead エラー rc={rc}");
                try { _writer.WriteError(rc); }
                catch { /* ignore */ }
                onError();
                return;
            }

            // バッチ完了 → 次のバッチをスケジュール
            ScheduleNext(onComplete, onError);
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"{_logPrefix}: Read エラー: {ex.Message}");
            try { _writer.WriteError(-999); }
            catch { /* ignore */ }
            onError();
        }
    }
}
