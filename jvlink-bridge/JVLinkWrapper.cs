using System.Buffers;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace JvlinkBridge;

/// <summary>
/// IJVLink COM インターフェース定義（Early Binding / IDispatch 経由）.
///
/// InterfaceIsIDispatch を指定することで、メソッド呼び出しが
/// IDispatch::Invoke 経由になり、ref パラメータが正しく
/// VT_BYREF | VT_BSTR / VT_BYREF | VT_I4 としてマーシャリングされる。
///
/// DispId は jvlink.h (VC++ SDK サンプル) の InvokeHelper 定義に基づく。
/// JVRead: VTS_PBSTR VTS_PI4 VTS_PBSTR → ref string, ref int, ref string
/// JVOpen: VTS_BSTR VTS_BSTR VTS_I4 VTS_PI4 VTS_PI4 VTS_PBSTR
/// </summary>
[ComImport]
[Guid("2AB1774C-0C41-11D7-916F-0003479BEB3F")]
[InterfaceType(ComInterfaceType.InterfaceIsIDispatch)]
public interface IJVLink
{
    [DispId(0x4)]
    int JVInit(string sid);

    [DispId(0x5)]
    int JVClose();

    [DispId(0x6)]
    int JVSetUIProperties();

    [DispId(0x7)]
    int JVOpen(
        string dataspec,
        string fromtime,
        int option,
        ref int readcount,
        ref int downloadcount,
        ref string lastfiletimestamp);

    [DispId(0x8)]
    int JVStatus();

    [DispId(0x9)]
    int JVRead(
        ref string buff,
        ref int size,
        ref string fname);

    [DispId(0xa)]
    int JVRTOpen(string dataspec, string key);

    [DispId(0xb)]
    void JVCancel();

    [DispId(0x13)]
    void JVSkip();
}

/// <summary>
/// JV-Link COM オブジェクトのラッパー.
///
/// JV-Link を AxHost 経由で ActiveX コントロールとして Windows Form にホストし、
/// 公式 SDK サンプル（VB.NET: AxJVDTLabLib.AxJVLink, VC++: CJVLink : CWnd）と
/// 同等の OLE コンテナ環境を提供する。
/// </summary>
public sealed class JVLinkWrapper : IDisposable
{
    private IJVLink? _jvLink;
    private AxJVLink? _axControl;
    private bool _disposed;
    private int _readCount;

    /// <summary>
    /// JV-Link ActiveX コントロールをフォームにホストし JVInit を呼ぶ.
    /// </summary>
    /// <param name="appId">ソフトウェア ID（JVInit 引数）.</param>
    /// <param name="hostForm">
    /// ActiveX コントロールのホスト先フォーム。
    /// Application.Run() でメッセージループが回っていること。
    /// </param>
    public int Init(string appId, Form hostForm)
    {
        Log("Init: AxJVLink 作成開始");

        // AxHost を使って JV-Link ActiveX コントロールをフォームにホスト
        // これにより OLE コンテナとしてのサイティングが行われ、
        // JV-Link の内部ウィンドウ・メッセージングが有効になる
        _axControl = new AxJVLink();
        hostForm.SuspendLayout();
        hostForm.Controls.Add(_axControl);
        hostForm.ResumeLayout(false);

        Log("Init: AxHost をフォームに追加完了");

        // AxHost がコントロールをサイトした後、COM オブジェクトを取得
        _jvLink = (IJVLink)_axControl.GetActiveXInstance();

        Log("Init: COM オブジェクト取得完了、JVInit 呼び出し");

        int rc = _jvLink.JVInit(appId);

        Log($"Init: JVInit 完了、戻り値={rc}");

        return rc;
    }

    /// <summary>蓄積系データ取得要求.</summary>
    public (int returnCode, int readCount, int downloadCount, string timestamp) Open(
        string dataspec, string fromtime, int option)
    {
        EnsureInitialized();

        Log($"Open: dataspec={dataspec}, fromtime={fromtime}, option={option}");

        int readCount = 0;
        int downloadCount = 0;
        string timestamp = "";
        int rc = _jvLink!.JVOpen(dataspec, fromtime, option,
            ref readCount, ref downloadCount, ref timestamp);

        Log($"Open: 完了、rc={rc}, readCount={readCount}, downloadCount={downloadCount}");

        return (rc, readCount, downloadCount, timestamp);
    }

    /// <summary>データ読み込み (1 レコード).</summary>
    public (int returnCode, string? data, string? filename) Read(int bufferSize)
    {
        EnsureInitialized();

        _readCount++;

        // VB.NET サンプルと同じバッファ初期化:
        //   Buff = New String(vbNullChar, BuffSize)
        //   BuffName = String.Empty
        string buff = new('\0', bufferSize);
        string fname = "";
        int size = bufferSize;

        int rc = _jvLink!.JVRead(ref buff, ref size, ref fname);

        string? data = null;
        string? filename = null;

        if (rc > 0)
        {
            // JV-Link COM は Shift-JIS バイト列を BSTR の各文字に格納する。
            // ただし COM マーシャリング層が ANSI→Unicode 変換を行う場合があり、
            // その際にシステムの ANSI コードページ（CP1252 等）が使われると
            // 0x80-0x9F 範囲のバイトが U+00FF 超のコードポイントに変換される。
            //
            // 例: Shift-JIS リードバイト 0x92 → CP1252 変換 → U+2019 (')
            //     Shift-JIS リードバイト 0x81 → 未定義 → U+0081（そのまま）
            //
            // 対処:
            //  1. U+0000–U+00FF → 下位バイトをそのまま取得（ゼロ拡張バイト）
            //  2. U+00FF 超 → CP1252 逆変換で元のバイト値を復元
            //
            // ※ Encoding.GetEncoding(932) (CP932) では U+0081 等が '?' に置換され、
            //   Encoding.GetEncoding(28591) (ISO 8859-1) では U+2019 等が '?' に置換される。
            //   いずれも不完全なため、明示的なバイト復元を行う。
            var trimmed = buff.TrimEnd('\0');
            if (!string.IsNullOrEmpty(trimmed))
            {
                var rented = ArrayPool<byte>.Shared.Rent(trimmed.Length);
                try
                {
                    int len = BstrToShiftJisBytes(trimmed, rented);
                    data = Convert.ToBase64String(rented, 0, len);
                }
                finally
                {
                    ArrayPool<byte>.Shared.Return(rented);
                }
            }

            if (!string.IsNullOrEmpty(fname))
            {
                var fnameClean = fname.TrimEnd('\0');
                if (!string.IsNullOrEmpty(fnameClean))
                    filename = fnameClean;
            }
            // rc > 0 (正常読み込み) はログ出力しない（冗長防止）
        }
        else if (rc == -1)
        {
            // ファイル切替: filename のみ取得
            if (!string.IsNullOrEmpty(fname))
            {
                var fnameClean = fname.TrimEnd('\0');
                if (!string.IsNullOrEmpty(fnameClean))
                    filename = fnameClean;
            }
            Log($"Read[{_readCount}]: ファイル切替 → {filename}");
        }
        else if (rc == 0)
        {
            Log($"Read[{_readCount}]: EOF (全レコード読み込み完了)");
        }
        else if (rc == -3)
        {
            // ログは最初の数回のみ（大量出力防止）
            if (_readCount <= 5)
                Log($"Read[{_readCount}]: ダウンロード/解凍待ち");
        }
        else
        {
            // エラー時もファイル名を取得（JVFiledelete 用）
            if (!string.IsNullOrEmpty(fname))
            {
                var fnameClean = fname.TrimEnd('\0');
                if (!string.IsNullOrEmpty(fnameClean))
                    filename = fnameClean;
            }
            Log($"ERROR Read[{_readCount}]: JVRead エラー rc={rc}, file={filename}");
        }

        return (rc, data, filename);
    }

    /// <summary>ダウンロード済みファイルを削除する（JVFiledelete）.</summary>
    public int FileDelete(string filename)
    {
        EnsureInitialized();
        try
        {
            var type = _jvLink!.GetType();
            var result = type.InvokeMember(
                "JVFiledelete",
                System.Reflection.BindingFlags.InvokeMethod,
                null,
                _jvLink,
                new object[] { filename });
            int rc = Convert.ToInt32(result);
            Log($"FileDelete: file={filename}, rc={rc}");
            return rc;
        }
        catch (Exception ex)
        {
            Log($"ERROR FileDelete 失敗: file={filename}, {ex.Message}");
            return -1;
        }
    }

    /// <summary>読み込み処理終了.</summary>
    public int Close()
    {
        if (_jvLink == null) return 0;
        Log("Close: JVClose 呼び出し");
        int rc = _jvLink.JVClose();
        Log($"Close: 完了、rc={rc}");
        _readCount = 0;
        return rc;
    }

    /// <summary>ダウンロード完了ファイル数.</summary>
    public int Status()
    {
        EnsureInitialized();
        return _jvLink!.JVStatus();
    }

    /// <summary>現在ファイルの残りをスキップ.</summary>
    public void Skip()
    {
        EnsureInitialized();
        _jvLink!.JVSkip();
    }

    /// <summary>リアルタイム系データ取得要求.</summary>
    public int RTOpen(string dataspec, string key)
    {
        EnsureInitialized();
        return _jvLink!.JVRTOpen(dataspec, key);
    }

    /// <summary>ダウンロードスレッド停止.</summary>
    public void Cancel()
    {
        if (_jvLink == null) return;
        _jvLink.JVCancel();
    }

    /// <summary>
    /// CP1252 の U+00FF 超マッピングからバイト値への逆変換テーブル.
    /// CP1252 では 0x80-0x9F の一部バイトが U+00FF 超のコードポイントに変換される。
    /// COM マーシャリングがこの変換を行った場合に、元のバイト値を復元するために使用する。
    /// </summary>
    private static readonly Dictionary<char, byte> s_cp1252Reverse = new()
    {
        ['\u20AC'] = 0x80, // €
        ['\u201A'] = 0x82, // ‚
        ['\u0192'] = 0x83, // ƒ
        ['\u201E'] = 0x84, // „
        ['\u2026'] = 0x85, // …
        ['\u2020'] = 0x86, // †
        ['\u2021'] = 0x87, // ‡
        ['\u02C6'] = 0x88, // ˆ
        ['\u2030'] = 0x89, // ‰
        ['\u0160'] = 0x8A, // Š
        ['\u2039'] = 0x8B, // ‹
        ['\u0152'] = 0x8C, // Œ
        ['\u017D'] = 0x8E, // Ž
        ['\u2018'] = 0x91, // '
        ['\u2019'] = 0x92, // '
        ['\u201C'] = 0x93, // "
        ['\u201D'] = 0x94, // "
        ['\u2022'] = 0x95, // •
        ['\u2013'] = 0x96, // –
        ['\u2014'] = 0x97, // —
        ['\u02DC'] = 0x98, // ˜
        ['\u2122'] = 0x99, // ™
        ['\u0161'] = 0x9A, // š
        ['\u203A'] = 0x9B, // ›
        ['\u0153'] = 0x9C, // œ
        ['\u017E'] = 0x9E, // ž
        ['\u0178'] = 0x9F, // Ÿ
    };

    /// <summary>
    /// BSTR 文字列から元の Shift-JIS バイト列を復元する.
    ///
    /// JVRead が返す BSTR は、Shift-JIS バイト列を以下のいずれかの形式で格納している:
    ///   (a) ゼロ拡張: 各バイトが U+0000–U+00FF のコードポイントにそのまま対応
    ///   (b) CP1252 変換済み: COM マーシャリングが 0x80-0x9F を CP1252 で Unicode に変換
    ///
    /// このメソッドは両方のケースに対応し、元のバイト値を正しく復元する。
    /// バッファは呼び出し元から <see cref="ArrayPool{T}"/> 経由で提供される。
    /// </summary>
    /// <returns>書き込んだバイト数（= s.Length）.</returns>
    private int BstrToShiftJisBytes(string s, byte[] bytes)
    {
        for (int i = 0; i < s.Length; i++)
        {
            char c = s[i];
            if (c <= '\u00FF')
            {
                bytes[i] = unchecked((byte)c);
            }
            else if (s_cp1252Reverse.TryGetValue(c, out byte b))
            {
                bytes[i] = b;
            }
            else
            {
                bytes[i] = 0x3F; // '?'
                if (_readCount <= 3)
                    Log($"BstrToShiftJisBytes: 想定外の文字 U+{(int)c:X4} at index {i}");
            }
        }
        return s.Length;
    }

    private void EnsureInitialized()
    {
        if (_jvLink == null)
            throw new InvalidOperationException(
                "JVInit が未実行です。先に init コマンドを送信してください。");
    }

    /// <summary>stderr にログを出力する.</summary>
    internal static void Log(string message)
    {
        Console.Error.WriteLine($"[jvlink-bridge] {DateTime.Now:HH:mm:ss.fff} {message}");
        Console.Error.Flush();
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;

        if (_jvLink != null)
        {
            try { _jvLink.JVClose(); } catch { /* ignore */ }
            try { Marshal.FinalReleaseComObject(_jvLink); } catch { /* ignore */ }
            _jvLink = null;
        }
        if (_axControl != null)
        {
            try { _axControl.Dispose(); } catch { /* ignore */ }
            _axControl = null;
        }
    }
}
