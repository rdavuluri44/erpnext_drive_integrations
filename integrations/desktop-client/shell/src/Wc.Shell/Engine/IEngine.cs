using Wc.Core;

namespace Wc.Shell.Engine;

/// <summary>
/// Everything the window needs from a browser engine. Only CefEngine.cs may name CefSharp, so the engine can be replaced
/// (CEF used directly, or plain Chromium) without touching the window or Wc.Core.
/// </summary>
interface IEngine
{
    bool Start(EngineOptions options);
    IEngineView CreateView(string address);
    /// <summary>Takes effect for new connections at once; open connections are closed.</summary>
    void Use(ProxyRule rule);
    void Stop();
}

sealed record EngineOptions(string ProfileDir, Func<string> DownloadDir, int RemoteDebuggingPort, ProxyRule? Proxy, Action<string> Log);

/// <summary>One page. Its events come on the engine's threads.</summary>
interface IEngineView : IDisposable
{
    Control Control { get; }
    string Title { get; }
    void Load(string address);
    void TakeFocus();
    event Action TitleChanged;
    /// <summary>One of our own keys was pressed in the page; the page did not get it.</summary>
    event Action<KeyAction> Key;
    event Action<string> NewWindow;
    event Action CloseAsked;
}
