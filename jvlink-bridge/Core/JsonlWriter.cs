using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace JvlinkBridge.Core;

/// <summary>
/// JSONL ファイルへのレコード書き出しを担当する.
///
/// DumpForm / MultiDumpForm で重複していた Write* メソッドを共通化したクラス。
/// </summary>
internal sealed class JsonlWriter : IDisposable
{
    private static readonly JsonSerializerOptions s_jsonOptions = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        DefaultIgnoreCondition = JsonIgnoreCondition.WhenWritingNull,
        Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    private readonly StreamWriter _output;
    private int _recordCount;
    private bool _disposed;

    /// <summary>書き出したレコード数.</summary>
    public int RecordCount => _recordCount;

    private const int StreamWriterBufferSize = 65536;

    public JsonlWriter(string outputPath)
    {
        // 出力ディレクトリの作成
        var dir = Path.GetDirectoryName(Path.GetFullPath(outputPath));
        if (!string.IsNullOrEmpty(dir) && !Directory.Exists(dir))
            Directory.CreateDirectory(dir);

        _output = new StreamWriter(
            outputPath, false, new UTF8Encoding(false), StreamWriterBufferSize)
        {
            AutoFlush = false,
        };
    }

    /// <summary>メタ情報行（JVOpen の結果）を書き出す.</summary>
    public void WriteMeta(int returnCode, int readCount, int downloadCount, string timestamp)
    {
        var meta = new Dictionary<string, object?>
        {
            ["type"] = "meta",
            ["return_code"] = returnCode,
            ["read_count"] = readCount,
            ["download_count"] = downloadCount,
            ["timestamp"] = timestamp,
        };
        _output.WriteLine(JsonSerializer.Serialize(meta, s_jsonOptions));
        _output.Flush();
    }

    /// <summary>レコード行（rc=1）を書き出す.</summary>
    public void WriteRecord(string? data, string? filename)
    {
        _recordCount++;

        // base64 と ASCII ファイル名は JSON エスケープ不要のため手動で書く（高速化）
        _output.Write("{\"rc\":1");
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

        // FlushIntervalRecords ごとにフラッシュ（進捗可視化とメモリ管理）
        if (_recordCount % Constants.FlushIntervalRecords == 0)
            _output.Flush();
    }

    /// <summary>ファイル切替行（rc=-1）を書き出す.</summary>
    public void WriteFileSwitch(string? filename)
    {
        _output.Write("{\"rc\":-1");
        if (filename != null)
        {
            _output.Write(",\"f\":\"");
            _output.Write(filename);
            _output.Write('"');
        }
        _output.WriteLine('}');
        _output.Flush();
    }

    /// <summary>EOF 行（rc=0）を書き出す.</summary>
    public void WriteEof()
    {
        _output.WriteLine("{\"rc\":0}");
        _output.Flush();
    }

    /// <summary>エラー行を書き出す（JVRead エラー時に EOF の代わりに使用）.</summary>
    /// <param name="rc">JVRead が返したエラーコード（負の値）.</param>
    public void WriteError(int rc)
    {
        _output.WriteLine($"{{\"rc\":{rc}}}");
        _output.Flush();
    }

    /// <summary>バッファをフラッシュしてファイルを閉じる.</summary>
    public void FlushAndClose()
    {
        try { _output.Flush(); }
        catch { /* ignore */ }
        try { _output.Close(); }
        catch { /* ignore */ }
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        try { _output.Dispose(); }
        catch { /* ignore */ }
    }
}
