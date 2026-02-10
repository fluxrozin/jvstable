namespace JvlinkBridge;

/// <summary>ダンプモードのコマンドライン引数.</summary>
internal sealed record DumpArgs(
    string AppId,
    string Dataspec,
    string Fromtime,
    int Option,
    string OutputPath,
    int BufferSize = Constants.DefaultBufferSize
);
