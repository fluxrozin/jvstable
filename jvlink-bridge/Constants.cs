namespace JvlinkBridge;

/// <summary>
/// jvlink-bridge 全体で使用する定数.
/// </summary>
internal static class Constants
{
    /// <summary>JVRead のデフォルトバッファサイズ（バイト）.</summary>
    public const int DefaultBufferSize = 110_000;

    /// <summary>ダウンロード完了チェック間隔（ミリ秒）.</summary>
    public const int DownloadCheckIntervalMs = 100;

    /// <summary>ダウンロード/解凍待ち時のリトライ間隔（ミリ秒）.</summary>
    public const int DownloadRetryIntervalMs = 500;

    /// <summary>JSONL フラッシュ間隔（レコード数）.</summary>
    public const int FlushIntervalRecords = 1000;

    /// <summary>ログ出力間隔（ファイル数）.</summary>
    public const int LogIntervalFiles = 10;

    // ──────────────────────────────────────────────────
    //  JV-Link return codes
    // ──────────────────────────────────────────────────

    /// <summary>JVRead: 全レコード読み込み完了（EOF）.</summary>
    public const int RC_Eof = 0;

    /// <summary>JVRead: ファイル切替.</summary>
    public const int RC_FileSwitch = -1;

    /// <summary>JVRead: ダウンロード/解凍待ち.</summary>
    public const int RC_DownloadWait = -3;
}
