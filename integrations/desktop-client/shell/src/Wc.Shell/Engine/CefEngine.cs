using CefSharp;
using CefSharp.DevTools.Input;
using CefSharp.Enums;
using CefSharp.Handler;
using CefSharp.WinForms;
using Wc.Core;

namespace Wc.Shell.Engine;

sealed class CefEngine : IEngine
{
    EngineOptions options = null!;
    volatile ProxyRule? proxy;

    /// <summary>The engine starts this same program again for its page, graphics and network processes. Null: not such a start.</summary>
    public static int? RunAsChild(string[] args) => CefSharp.BrowserSubprocess.SelfHost.Main(args) is >= 0 and var code ? code : null;

    public bool Start(EngineOptions o)
    {
        options = o;
        proxy = o.Proxy;
        // Chrome style is what makes Chrome's own dialogs (print preview, passkeys) work.
        CefSharpSettings.RuntimeStyle = CefRuntimeStyle.Chrome;
        var s = new CefSettings
        {
            RootCachePath = o.ProfileDir, CachePath = Path.Combine(o.ProfileDir, "Default"),
            BrowserSubprocessPath = Environment.ProcessPath, PersistSessionCookies = false, LogSeverity = LogSeverity.Disable,
        };
        if (o.RemoteDebuggingPort > 0) s.RemoteDebuggingPort = o.RemoteDebuggingPort;
        // Chromium listens to keys outside our window in two cases. Media keys: off. Keyboard Lock (a keyboard hook while a
        // page is full screen): in this version it is given without asking unless its question is on; with the question
        // on, the Block below is the answer.
        s.CefCommandLineArgs["disable-features"] = "HardwareMediaKeyHandling";
        s.CefCommandLineArgs["enable-features"] = "KeyboardLockPrompt";
        if (!Cef.Initialize(s, performDependencyCheck: false)) { o.Log("engine: did not start"); return false; }
        OnEngine(context =>
        {
            Put(context, "credentials_enable_service", false);          // no password is offered for saving
            Put(context, "autofill.profile_enabled", false);
            Put(context, "autofill.credit_card_enabled", false);
            context.SetContentSetting("", "", ContentSettingTypes.KeyboardLock, ContentSettingValues.Block);
            if (proxy != null) PutProxy(context, proxy);
        });
        return true;
    }

    public IEngineView CreateView(string address) => new View(this, address);

    public void Use(ProxyRule rule)
    {
        proxy = rule;
        OnEngine(context =>
        {
            PutProxy(context, rule);
            // Never without a callback: CEF 158.0.7 crashes on a missing one, although it is documented as optional.
            context.ClearHttpAuthCredentials(new TaskCompletionCallback());
            context.CloseAllConnections(new TaskCompletionCallback());
        });
    }

    public void Stop() => Cef.Shutdown();

    void PutProxy(IRequestContext context, ProxyRule rule) => Put(context, "proxy", new Dictionary<string, object>
    { ["mode"] = "pac_script", ["pac_url"] = rule.ScriptAddress(), ["pac_mandatory"] = true });

    void Put(IRequestContext context, string name, object value)
    {
        if (!context.SetPreference(name, value, out var error)) options.Log($"engine: preference {name} refused, {error}");
    }

    static void OnEngine(Action<IRequestContext> act) => Cef.UIThreadTaskFactory.StartNew(() => act(Cef.GetGlobalRequestContext())).Wait();

    sealed class View : IEngineView
    {
        readonly CefEngine engine;
        readonly ChromiumWebBrowser browser;
        public event Action? TitleChanged;
        public event Action<KeyAction>? Key;
        public event Action<string>? NewWindow;
        public event Action? CloseAsked;
        public string Title { get; private set; } = "";
        public Control Control => browser;

        public View(CefEngine engine, string address)
        {
            this.engine = engine;
            var log = engine.options.Log;
            browser = new ChromiumWebBrowser(address)
            {
                Dock = DockStyle.Fill,
                KeyboardHandler = new KeyInput(this), LifeSpanHandler = new NewWindows(this), RequestHandler = new Requests(engine),
                PermissionHandler = new Permissions(), DownloadHandler = new Saves(engine),
            };
            browser.JavascriptObjectRepository.Settings.JavascriptBindingApiEnabled = false;   // nothing of ours inside a page
            browser.TitleChanged += (_, e) => { Title = e.Title; TitleChanged?.Invoke(); };
            browser.FrameLoadEnd += (_, e) => engine.proxy?.Arrived(e.Url, e.HttpStatusCode);
            browser.LoadError += (_, e) => { if (e.ErrorCode != CefErrorCode.Aborted) log($"page: {e.ErrorCode} at {LogFile.Place(e.FailedUrl)}"); };
        }

        public void Load(string address) => browser.LoadUrl(address);
        public void TakeFocus() { browser.Focus(); if (browser.IsBrowserInitialized) browser.GetBrowserHost()?.SetFocus(true); }
        public void Dispose() => browser.Dispose();

        /// <summary>Gives the page a key the engine must not act on. It goes to the frame that has the focus.</summary>
        void ToPage(int key, bool ctrl, bool alt, bool shift)
        {
            var (name, code) = KeyRouter.Names(key, shift);
            _ = browser.GetDevToolsClient().Input.DispatchKeyEventAsync(DispatchKeyEventType.RawKeyDown,
                modifiers: (alt ? 1 : 0) | (ctrl ? 2 : 0) | (shift ? 8 : 0), windowsVirtualKeyCode: key, code: code, key: name);
        }

        sealed class KeyInput(View view) : KeyboardHandler
        {
            int taken;          // the key we took: its character and, for our own keys, its release are not the page's either
            bool release;

            protected override bool OnPreKeyEvent(IWebBrowser w, IBrowser b, KeyType type, int key, int native, CefEventFlags m, bool system, ref bool shortcut)
            {
                if (type == KeyType.Char) return taken != 0;
                if (type == KeyType.KeyUp)
                {
                    if (key != taken) return false;
                    taken = 0;
                    return release;
                }
                bool ctrl = m.HasFlag(CefEventFlags.ControlDown), alt = m.HasFlag(CefEventFlags.AltDown), shift = m.HasFlag(CefEventFlags.ShiftDown);
                var action = KeyRouter.Route(key, ctrl, alt, shift);
                taken = action == KeyAction.Default ? 0 : key;
                if (action == KeyAction.Default) return false;
                release = action != KeyAction.PageOnly;
                if (release) view.Key?.Invoke(action); else view.ToPage(key, ctrl, alt, shift);
                return true;
            }
        }

        sealed class NewWindows(View view) : CefSharp.Handler.LifeSpanHandler
        {
            protected override bool OnBeforePopup(IWebBrowser w, IBrowser b, IFrame f, string url, string name, WindowOpenDisposition d, bool gesture,
                IPopupFeatures features, IWindowInfo info, IBrowserSettings settings, ref bool noJavascript, out IWebBrowser? created)
            {
                created = null;
                if (AppConfig.IsAppAddress(url)) view.NewWindow?.Invoke(url);
                else view.engine.options.Log("page: new window refused, not a web address");
                return true;
            }

            protected override bool DoClose(IWebBrowser w, IBrowser b)
            {
                if (!view.browser.Disposing && !view.browser.IsDisposed) view.CloseAsked?.Invoke();
                return false;
            }
        }
    }

    sealed class Requests(CefEngine engine) : RequestHandler
    {
        protected override bool GetAuthCredentials(IWebBrowser w, IBrowser b, string origin, bool isProxy, string host, int port, string realm, string scheme, IAuthCallback callback)
        {
            if (!isProxy) return base.GetAuthCredentials(w, b, origin, isProxy, host, port, realm, scheme, callback);
            if (engine.proxy?.Answer(isProxy, host, port, realm, scheme) is { } password)
            {
                callback.Continue(ProxyRule.User, password);
                return true;
            }
            engine.options.Log("proxy: a question that is not our node's was refused");
            callback.Cancel();
            return true;
        }
    }

    sealed class Permissions : PermissionHandler
    {
        protected override bool OnShowPermissionPrompt(IWebBrowser w, IBrowser b, ulong id, string origin, PermissionRequestType asked, IPermissionPromptCallback callback)
        {
            if (!asked.HasFlag(PermissionRequestType.KeyboardLock)) return false;     // the engine's own prompt
            callback.Continue(PermissionRequestResult.Deny);
            return true;
        }
    }

    sealed class Saves(CefEngine engine) : DownloadHandler
    {
        readonly HashSet<string> given = new(StringComparer.OrdinalIgnoreCase);

        protected override bool OnBeforeDownload(IWebBrowser w, IBrowser b, DownloadItem item, IBeforeDownloadCallback callback)
        {
            string target;
            lock (given)
            {
                target = Downloads.Target(engine.options.DownloadDir(), item.SuggestedFileName, p => given.Contains(p) || File.Exists(p));
                given.Add(target);
            }
            using (callback) callback.Continue(target, showDialog: false);
            return true;
        }

        protected override void OnDownloadUpdated(IWebBrowser w, IBrowser b, DownloadItem item, IDownloadItemCallback callback)
        {
            if (item.IsComplete)
            {
                try { ForeignMark.Put(item.FullPath); engine.options.Log("download: saved"); }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { engine.options.Log("download: saved, without Windows' mark"); }
            }
            else if (item.IsCancelled) engine.options.Log("download: did not finish");
        }
    }
}
