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
    public const int FlushIntervalRecords = 5000;

    /// <summary>ログ出力間隔（ファイル数）.</summary>
    public const int LogIntervalFiles = 10;

    /// <summary>
    /// 1回の BeginInvoke コールバックで処理する JVRead の最大件数.
    /// メッセージキュー往復のオーバーヘッドを削減する。
    /// </summary>
    public const int ReadBatchSize = 200;

    // ──────────────────────────────────────────────────
    //  JV-Link return codes
    // ──────────────────────────────────────────────────

    /// <summary>JVRead: 全レコード読み込み完了（EOF）.</summary>
    public const int RC_Eof = 0;

    /// <summary>JVRead: ファイル切替.</summary>
    public const int RC_FileSwitch = -1;

    /// <summary>JVRead: ダウンロード/解凍待ち.</summary>
    public const int RC_DownloadWait = -3;

    /// <summary>JVRead: ダウンロードファイル異常（サイズ＝０等）.</summary>
    public const int RC_FileCorruptLower = -499;

    /// <summary>JVRead: ダウンロードファイル異常（サイズ＝０）.</summary>
    public const int RC_FileCorrupt402 = -402;

    /// <summary>JVRead リトライ上限.</summary>
    public const int MaxJVReadRetries = 3;
}
