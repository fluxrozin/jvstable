using System.Windows.Forms;
using JvlinkBridge.Core;

namespace JvlinkBridge.Forms;

/// <summary>
/// バッチダンプ用フォーム（単発モード）.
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
    private readonly JVLinkWrapper _wrapper = new();
    private readonly DumpArgs _args;
    private JsonlWriter? _writer;
    private DownloadWaiter? _downloadWaiter;
    private ReadLoop? _readLoop;
    private bool _shutdownRequested;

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
        BeginInvoke(new Action(StartDump));
    }

    private void StartDump()
    {
        try
        {
            _writer = new JsonlWriter(_args.OutputPath);

            // JVInit
            int initRc = _wrapper.Init(_args.AppId, this);
            if (initRc != 0)
            {
                JVLinkWrapper.Log($"DumpForm: JVInit エラー rc={initRc}");
                _writer.WriteMeta(initRc, 0, 0, "");
                Shutdown(1);
                return;
            }

            // JVOpen
            var (rc, readCount, downloadCount, timestamp) = _wrapper.Open(
                _args.Dataspec, _args.Fromtime, _args.Option);
            _writer.WriteMeta(rc, readCount, downloadCount, timestamp);

            if (rc != 0 || readCount == 0)
            {
                JVLinkWrapper.Log($"DumpForm: JVOpen rc={rc}, readCount={readCount} → 終了");
                Shutdown(0);
                return;
            }

            JVLinkWrapper.Log(
                $"DumpForm: JVOpen 成功 readCount={readCount}, downloadCount={downloadCount}");

            // ReadLoop の準備
            _readLoop = new ReadLoop(
                _wrapper, _writer, this, "DumpForm",
                _args.BufferSize, readCount);

            if (downloadCount > 0)
            {
                _downloadWaiter = new DownloadWaiter(_wrapper, "DumpForm");
                _downloadWaiter.Start(
                    downloadCount,
                    onComplete: () => _readLoop.Start(
                        onComplete: () => Shutdown(0),
                        onError: () => Shutdown(1)),
                    onError: () => Shutdown(1));
            }
            else
            {
                _readLoop.Start(
                    onComplete: () => Shutdown(0),
                    onError: () => Shutdown(1));
            }
        }
        catch (Exception ex)
        {
            JVLinkWrapper.Log($"DumpForm: 初期化エラー: {ex.Message}");
            Shutdown(1);
        }
    }

    private void Shutdown(int exitCode)
    {
        if (_shutdownRequested) return;
        _shutdownRequested = true;

        JVLinkWrapper.Log($"DumpForm: シャットダウン (exit_code={exitCode})");

        _readLoop?.Stop();
        _writer?.FlushAndClose();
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
