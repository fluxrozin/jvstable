using System.Text;
using System.Windows.Forms;
using JvlinkBridge.Forms;

namespace JvlinkBridge;

/// <summary>
/// jvlink-bridge エントリポイント.
///
/// 3つのモードをサポートする:
///   1. multi-dump モード: JVInit を1回呼び、stdin から複数ダンプリクエストを逐次処理
///      Usage: jvlink-bridge multi-dump &lt;app_id&gt;
///
///   2. dump モード: コマンドライン引数で JVOpen → JVRead ループ → JSONL 書き出し（単発）
///      Usage: jvlink-bridge dump &lt;app_id&gt; &lt;dataspec&gt; &lt;fromtime&gt; &lt;option&gt; &lt;output_path&gt; [buffer_size]
///
///   3. bridge モード（引数なし）: stdin/stdout の JSON Lines プロトコルで対話
///      リアルタイム取得など、対話的な操作に使用する
/// </summary>
public static class Program
{
    [STAThread]
    public static void Main(string[] args)
    {
        Console.InputEncoding = Encoding.UTF8;
        Console.OutputEncoding = Encoding.UTF8;

        // .NET 10 では cp932 (Shift-JIS) が既定で利用不可のため登録
        Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);

        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);

        if (args.Length > 0 && args[0] == "multi-dump")
        {
            RunMultiDump(args);
        }
        else if (args.Length > 0 && args[0] == "dump")
        {
            RunDump(args);
        }
        else
        {
            RunBridge();
        }

        JVLinkWrapper.Log("jvlink-bridge 終了");
    }

    private static void RunMultiDump(string[] args)
    {
        if (args.Length < 2)
        {
            Console.Error.WriteLine("Usage: jvlink-bridge multi-dump <app_id>");
            Environment.ExitCode = 2;
            return;
        }

        var appId = args[1];
        JVLinkWrapper.Log($"jvlink-bridge multi-dump 起動: app_id={appId}");
        Application.Run(new MultiDumpForm(appId));
    }

    private static void RunDump(string[] args)
    {
        if (args.Length < 6)
        {
            Console.Error.WriteLine(
                "Usage: jvlink-bridge dump <app_id> <dataspec> <fromtime> <option> <output_path> [buffer_size]");
            Environment.ExitCode = 2;
            return;
        }

        var dumpArgs = new DumpArgs(
            AppId: args[1],
            Dataspec: args[2],
            Fromtime: args[3],
            Option: int.Parse(args[4]),
            OutputPath: args[5],
            BufferSize: args.Length > 6 ? int.Parse(args[6]) : Constants.DefaultBufferSize
        );

        JVLinkWrapper.Log(
            $"jvlink-bridge dump 起動: dataspec={dumpArgs.Dataspec}, " +
            $"fromtime={dumpArgs.Fromtime}, option={dumpArgs.Option}");

        Application.Run(new DumpForm(dumpArgs));
    }

    private static void RunBridge()
    {
        JVLinkWrapper.Log("jvlink-bridge 起動（bridge モード）");
        Application.Run(new BridgeForm());
    }
}
