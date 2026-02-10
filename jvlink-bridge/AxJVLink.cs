using System.Windows.Forms;

namespace JvlinkBridge;

/// <summary>
/// JV-Link ActiveX コントロールの OLE ホスト.
///
/// JV-Link は ATL ベースの ActiveX COM サービスであり、
/// 内部でウィンドウメッセージングを使用してダウンロードスレッドと通信する。
/// AxHost が OLE コンテナとして機能し、以下を提供する:
///   - JV-Link 内部ウィンドウの作成とライフサイクル管理
///   - IOleClientSite / IOleInPlaceSite による適切な OLE サイティング
///   - Windows メッセージループとの統合
///
/// 公式 SDK サンプル（VB.NET: AxJVDTLabLib.AxJVLink, VC++: CJVLink : CWnd）と
/// 同等の ActiveX ホスティングを実現する。
/// </summary>
internal sealed class AxJVLink : AxHost
{
    // JVLink CLSID: {2AB1774D-0C41-11D7-916F-0003479BEB3F}
    public AxJVLink() : base("2AB1774D-0C41-11D7-916F-0003479BEB3F") { }

    /// <summary>ホストされた COM オブジェクトを取得する.</summary>
    /// <remarks>
    /// AxHost.GetOcx() は protected のため、内部公開メソッドとして再公開する。
    /// コントロールが適切にサイトされた後（Controls.Add → Handle 作成後）に呼び出すこと。
    /// </remarks>
    internal object GetActiveXInstance() => GetOcx()!;
}
