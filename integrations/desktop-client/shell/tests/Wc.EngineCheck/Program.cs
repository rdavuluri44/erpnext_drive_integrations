using System.Diagnostics;
using System.Net;
using System.Runtime.InteropServices;
using System.Text;
using CefSharp;
using CefSharp.WinForms;
using Wc.Core;
using Wc.Shell;
using Wc.Shell.Engine;

namespace Wc.EngineCheck;

/// <summary>
/// Wc.EngineCheck.exe &lt;empty folder&gt;: drives the real window and engine against pages on this PC and writes result.txt.
/// The window stays off the screen and is never brought to the front. Keys are sent as window messages to our own window
/// only, so nothing is typed anywhere else; how Windows itself treats Alt+Tab and the like is a check by hand.
/// </summary>
static class Program
{
    static string dir = "";
    static int failed;
    static OffScreen form = null!;

    [STAThread]
    static int Main(string[] args)
    {
        if (CefEngine.RunAsChild(args) is { } code) return code;
        if (args.Length != 1) return 2;
        dir = Path.GetFullPath(args[0]);
        foreach (var d in new[] { "data", "downloads", "node" }) Directory.CreateDirectory(Path.Combine(dir, d));
        Application.SetHighDpiMode(HighDpiMode.PerMonitorV2);
        var site = "http://localhost:" + Serve() + "/";
        var config = AppConfig.Parse(System.Text.Json.JsonSerializer.Serialize(new
        {
            apps = new[] { site + "desk", site + "drive" }, full_screen = false,
            node = new { path = Path.Combine(AppContext.BaseDirectory, "fake-node", "Wc.FakeNode.exe"), control_url = "https://ok.example.com", state_dir = Path.Combine(dir, "node"), hosts = new[] { "private.example.test:80=100.64.0.1:80" } },
        }));
        Report("no .NET is set for the helper processes", Environment.GetEnvironmentVariable("DOTNET_ROOT") == null);
        var log = new LogFile(Path.Combine(dir, "data"));
        var engine = new CefEngine();
        if (!engine.Start(new(Path.Combine(dir, "data", "profile"), () => Path.Combine(dir, "downloads"), 0, ProxyRule.Closed(config.Node!.Names), log.Write))) return 3;
        form = new OffScreen(engine, config);
        form.Shown += async (_, _) =>
        {
            try { await Checks(engine, config, site, log); }
            catch (Exception e) { Report("the run", false, e.ToString()); }
            form.Close();
        };
        Application.Run(form);
        form.Dispose();
        engine.Stop();
        return failed == 0 ? 0 : 1;
    }

    static ChromiumWebBrowser Page => (ChromiumWebBrowser)form.Tabs.Current.Control;

    static async Task Checks(CefEngine engine, AppConfig config, string site, LogFile log)
    {
        await Until(() => form.Tabs.Current.Title == "check");
        Report("starts and loads a page", form.Tabs.Current.Title == "check", Cef.ChromiumVersion);
        Report("Chrome style", CefSharpSettings.RuntimeStyle == CefRuntimeStyle.Chrome);
        Report("remote debugging is off", !File.Exists(Path.Combine(dir, "data", "profile", "DevToolsActivePort"))
            && !(await Children()).Contains("--remote-debugging-port"));
        var programs = (await Children()).Split('\n').Where(l => l.Contains("--type=")).ToList();
        Report("the engine's helper processes are our own program", programs.Count > 1 && programs.All(l => l.Contains(Environment.ProcessPath!, StringComparison.OrdinalIgnoreCase)), programs.Count);
        Note("child processes run with --no-sandbox", (await Children()).Contains("--no-sandbox"));
        foreach (var f in new[] { "isUserVerifyingPlatformAuthenticatorAvailable", "isConditionalMediationAvailable" })
            Note(f, await Js($"PublicKeyCredential.{f}()"));
        Report("passkeys by phone offered by the engine", (await Js("PublicKeyCredential.getClientCapabilities().then(c => c.hybridTransport)")) is true);
        Report("nothing of ours inside the page", (await Js("typeof CefSharp + typeof cefSharp")) is "undefinedundefined");

        await Keys("the page");
        await Js("""new Promise(done => { const f = document.createElement('iframe'); f.src = location.href.replace('localhost', '127.0.0.1'); f.onload = () => { f.focus(); done(1); }; document.body.append(f); })""");
        await Task.Delay(500);
        await FrameKeys();

        Report("Keyboard Lock refused", (await Js("navigator.keyboard.lock().then(() => 'locked', e => 'refused ' + e.name)")) is string k && k.StartsWith("refused"),
            await Js("navigator.keyboard.lock().then(() => 'locked', e => 'refused ' + e.name)"));

        var pdf = Path.Combine(dir, "print.pdf");
        Report("print to PDF", await Page.PrintToPdfAsync(pdf) && new FileInfo(pdf).Length > 500 && File.ReadAllText(pdf, Encoding.Latin1).StartsWith("%PDF"));

        // A real click each time: the engine holds back a second download that no click asked for.
        await Js("(() => { const a = document.createElement('a'); a.href = '/file'; a.style = 'position:fixed;left:0;top:0;width:60px;height:60px;z-index:9'; document.body.append(a); })()");
        await Click();
        var first = Path.Combine(dir, "downloads", "report.csv");
        await Until(() => File.Exists(first + ":Zone.Identifier"));
        Report("a download arrives, whole", File.Exists(first) && File.ReadAllText(first) == "a,b\n1,2\n");
        Report("a download carries Windows' mark", File.Exists(first + ":Zone.Identifier"));
        await Click();
        await Until(() => File.Exists(Path.Combine(dir, "downloads", "report (1).csv")));
        Report("the same name twice keeps both", File.Exists(Path.Combine(dir, "downloads", "report (1).csv")));

        await Js("void window.open('/second')");
        await Until(() => form.Tabs.All.Count() == 3 && form.Tabs.Current.Title == "check");
        Report("a new window becomes a tab", form.Tabs.All.Count() == 3 && Page.Address.EndsWith("/second"));
        await Press(KeyRouter.PageDown, ctrl: true);
        Report("Ctrl+PageDown: next tab", Page.Address.EndsWith("/desk"));
        await Press(KeyRouter.PageUp, ctrl: true);
        Report("Ctrl+PageUp: previous tab", Page.Address.EndsWith("/second"));
        await Press(KeyRouter.Tab, ctrl: true);
        await Until(() => form.Tabs.Current.Title == "check");
        Report("Ctrl+Tab: next app", Page.Address.EndsWith("/drive"));
        await Task.Delay(500);
        await Press(KeyRouter.Home, alt: true);
        Report("Alt+Home: the Desk", Page.Address.EndsWith("/desk") && form.Tabs.IsHome);

        await Node(engine, config, log);
        await Print();

        var button = form.Controls.OfType<Panel>().SelectMany(p => p.Controls.OfType<MainForm.MinimiseButton>()).Single();
        Report("the minimise button is in view", button.Visible && form.ClientRectangle.Contains(form.RectangleToClient(button.RectangleToScreen(button.ClientRectangle))));
        SendMessage(button.Handle, 0x201, 1, 0x50005); SendMessage(button.Handle, 0x202, 0, 0x50005);
        Report("the minimise button minimises", form.WindowState == FormWindowState.Minimized);
    }

    /// <summary>Which keys the page sees, and that the engine did nothing with the ones it must leave alone.</summary>
    static async Task Keys(string where)
    {
        await Js("(document.querySelector('#box').focus(), keys.length = 0)");
        int windows = Windows().Count;
        foreach (char c in "NTWSHJLUO") await Press(c, ctrl: true);
        await Press('N', ctrl: true, shift: true);
        await Press('I', ctrl: true, shift: true);
        await Press(KeyRouter.F12);
        await Press(KeyRouter.F11);
        await Press(KeyRouter.PageDown, alt: true);
        await Press(KeyRouter.PageUp, alt: true);
        await Press('C', ctrl: true);
        var seen = (string?)await Js("keys.join(' ')");
        Report("keys reach " + where, seen == "c:n c:t c:w c:s c:h c:j c:l c:u c:o cs:N cs:I :F12 :F11 a:PageDown a:PageUp c:c", seen);
        await Task.Delay(800);
        Report("and the engine opens nothing for them", Windows().Count == windows && form.Tabs.All.Count() == 2 && Page.Address.EndsWith("/desk"), Windows().Count - windows);
    }

    static async Task FrameKeys()
    {
        await Js("fromFrame.length = 0");
        await Press('T', ctrl: true);
        await Press('S', ctrl: true);
        await Press(KeyRouter.PageDown, alt: true);
        var seen = (string?)await Js("fromFrame.join(' ')");
        Report("keys reach a frame from another site (the editor's case)", seen == "c:t c:s a:PageDown", seen);
        await Press(KeyRouter.Tab, ctrl: true);
        Report("Ctrl+Tab works from inside that frame, and the frame does not see it",
            Page.Address.EndsWith("/drive") && (string?)await Eval((ChromiumWebBrowser)form.Tabs.All.First().Control, "fromFrame.join(' ')") == seen);
        await Until(() => form.Tabs.Current.Title == "check");
        await Task.Delay(500);
        await Press(KeyRouter.Tab, ctrl: true, shift: true);
        Report("Ctrl+Shift+Tab does nothing of ours", Page.Address.EndsWith("/drive"));
        await Press(KeyRouter.Home, alt: true);
        Report("Alt+Home from another app: the Desk", Page.Address.EndsWith("/desk"));
    }

    static async Task Node(CefEngine engine, AppConfig config, LogFile log)
    {
        const string Private = "http://private.example.test/";
        var report = Path.Combine(dir, "node", "fake-node.txt");
        string Saw() => File.Exists(report) ? File.ReadAllText(report) : "";
        var failedLoad = await Go(Private);
        Report("a private address fails while the node is absent", failedLoad == CefErrorCode.ProxyConnectionFailed, failedLoad);

        bool ended = false;
        using var node = new NodeProcess(config.Node!, dir, log.Write);
        node.Ended += () => { ended = true; engine.Use(ProxyRule.Closed(config.Node!.Names)); };
        // Only the stand-in needs the .NET that built it; the engine's processes are already running without it.
        Environment.SetEnvironmentVariable("DOTNET_ROOT", Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), ".dotnet"));
        node.Start();
        var rule = await node.Ready();
        Report("the node starts and gives its port", rule is { IsOpen: true });
        if (rule == null) return;
        engine.Use(rule);
        await Go(Private);
        await Until(() => form.Tabs.Current.Title == "through the node");
        Report("a private address goes through the node, with the password", form.Tabs.Current.Title == "through the node" && Saw().Contains("GET private.example.test right"), form.Tabs.Current.Title);
        while (rule.Answer(true, ProxyRule.Address, Port(rule), ProxyRule.Realm, "basic") != null) { }
        await Go(Private);
        await Until(() => rule.Answer(true, ProxyRule.Address, Port(rule), ProxyRule.Realm, "basic") != null);
        Report("a private page that arrives starts the count of answers again", rule.Answer(true, ProxyRule.Address, Port(rule), ProxyRule.Realm, "basic") != null);
        await Js("void (location.href = '/file.csv')");
        var far = Path.Combine(dir, "downloads", "far.csv");
        await Until(() => File.Exists(far + ":Zone.Identifier"));
        Report("the same through the node", File.Exists(far + ":Zone.Identifier"), File.Exists(far));
        await Go("http://public.example.test/");
        Report("another address does not", !Saw().Contains("public"));
        

        var wrong = new ProxyRule(config.Node!.Names, Port(rule), "not-the-password");
        engine.Use(wrong);
        await Go(Private);
        Report("a wrong password gets nothing and does not hang", form.Tabs.Current.Title != "through the node");
        engine.Use(rule);

        // Let the node end by itself, as a crash would.
        var process = Process.GetProcessesByName("Wc.FakeNode").Single();
        process.Kill();
        await Until(() => ended);
        failedLoad = await Go(Private);
        Report("after the node ends by itself its port is not used", failedLoad == CefErrorCode.ProxyConnectionFailed, failedLoad);

        using var second = new NodeProcess(config.Node!, dir, log.Write);
        second.Start();
        await second.Ready();
        second.Dispose();
        Report("the node ends with the shell (stdin closed)", Saw().Contains("stdin closed") && !second.IsRunning);
        var written = File.ReadAllText(Path.Combine(dir, "data", "shell.log"));
        Report("no password and no address query in the log", !System.Text.RegularExpressions.Regex.IsMatch(written, "[0-9A-F]{64}") && !written.Contains('?'));
        Page.LoadUrl(config.Apps[0]);
        await Until(() => form.Tabs.Current.Title == "check");
    }

    static int Port(ProxyRule rule) => int.Parse(System.Text.RegularExpressions.Regex.Match(rule.Script(), "127.0.0.1:(\\d+)").Groups[1].Value);

    static async Task<CefErrorCode> Go(string address)
    {
        var done = new TaskCompletionSource<CefErrorCode>(TaskCreationOptions.RunContinuationsAsynchronously);
        void Failed(object? s, LoadErrorEventArgs e) { if (e.FailedUrl.StartsWith(address)) done.TrySetResult(e.ErrorCode); }
        void Ended(object? s, FrameLoadEndEventArgs e) { if (e.Frame.IsMain && e.Url.StartsWith(address)) done.TrySetResult(CefErrorCode.None); }
        var page = Page;
        page.LoadError += Failed; page.FrameLoadEnd += Ended;
        page.LoadUrl(address);
        var first = await Task.WhenAny(done.Task, Task.Delay(8000));
        page.LoadError -= Failed; page.FrameLoadEnd -= Ended;
        await Task.Delay(300);
        return first == done.Task ? done.Task.Result : CefErrorCode.TimedOut;
    }

    /// <summary>Chrome's own print window. Its texts are Chrome's.</summary>
    static async Task Print()
    {
        Page.ExecuteScriptAsync("setTimeout(() => window.print(), 0)");
        await Task.Delay(3500);
        var shot = Shot(form.Handle, "print-preview.png");
        Note("picture after window.print()", shot);
        await Press(KeyRouter.Escape);
        await Task.Delay(500);
        Report("the page works again after the print window is closed", (await Js("1 + 1")) is 2.0);
    }

    // ---- helpers ----

    static async Task Press(int key, bool ctrl = false, bool alt = false, bool shift = false)
    {
        var host = Page.GetBrowser().GetHost();
        nint window = host.GetWindowHandle();
        await Cef.UIThreadTaskFactory.StartNew(() =>
        {
            host.SetFocus(true);
            // On the engine's own thread, so that only this thread believes the keys are held.
            var before = new byte[256]; GetKeyboardState(before);
            var held = new byte[256];
            if (ctrl) held[0x11] = held[0xA2] = 0x80;
            if (alt) held[0x12] = held[0xA4] = 0x80;
            if (shift) held[0x10] = held[0xA0] = 0x80;
            SetKeyboardState(held);
            bool system = alt && !ctrl;
            nint scan = (nint)(MapVirtualKey((uint)key, 0) << 16) | 1 | (key is 0x21 or 0x22 or 0x24 or 0x2E ? 1 << 24 : 0) | (alt ? 1 << 29 : 0);
            SendMessage(window, system ? 0x104 : 0x100, key, scan);
            SendMessage(window, system ? 0x105 : 0x101, key, scan | unchecked((nint)0xC0000000));
            SetKeyboardState(before);
        });
        await Task.Delay(120);
    }

    static async Task Click()
    {
        foreach (var type in new[] { CefSharp.DevTools.Input.DispatchMouseEventType.MousePressed, CefSharp.DevTools.Input.DispatchMouseEventType.MouseReleased })
            await Page.GetDevToolsClient().Input.DispatchMouseEventAsync(type, 30, 30, button: CefSharp.DevTools.Input.MouseButton.Left, clickCount: 1);
    }

    static Task<object?> Js(string script) => Eval(Page, script);

    static async Task<object?> Eval(ChromiumWebBrowser page, string script)
    {
        var r = await page.GetDevToolsClient().Runtime.EvaluateAsync(script, awaitPromise: true, returnByValue: true, userGesture: true).WaitAsync(TimeSpan.FromSeconds(10));
        return r.ExceptionDetails == null ? Plain(r.Result.Value) : "error: " + r.ExceptionDetails.Exception?.Description;
    }

    static object? Plain(object? value) => value is not System.Text.Json.JsonElement e ? value : e.ValueKind switch
    {
        System.Text.Json.JsonValueKind.String => e.GetString(), System.Text.Json.JsonValueKind.True => true, System.Text.Json.JsonValueKind.False => false,
        System.Text.Json.JsonValueKind.Number => e.GetDouble(), _ => null,
    };

    static async Task Until(Func<bool> met) { for (int i = 0; i < 100 && !met(); i++) await Task.Delay(100); }

    static void Report(string what, bool ok, object? detail = null)
    {
        if (!ok) failed++;
        Write((ok ? "PASS " : "FAIL ") + what + (detail == null ? "" : "  [" + detail + "]"));
    }
    static void Note(string what, object? value) => Write("NOTE " + what + "  [" + value + "]");
    // Line by line, so that a crash leaves what was found before it.
    static void Write(string line) => File.AppendAllText(Path.Combine(dir, "result.txt"), line + "\n");

    static int Serve()
    {
        var page = File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory, "pages", "app.html"));
        for (int port = 18740; ; port++)
        {
            var http = new HttpListener();
            http.Prefixes.Add($"http://localhost:{port}/");
            http.Prefixes.Add($"http://127.0.0.1:{port}/");
            try { http.Start(); } catch (HttpListenerException) when (port < 18760) { continue; }
            new Thread(() =>
            {
                while (true)
                {
                    var c = http.GetContext();
                    var body = page;
                    if (c.Request.Url!.AbsolutePath == "/file") { body = "a,b\n1,2\n"u8.ToArray(); c.Response.AddHeader("Content-Disposition", "attachment; filename=\"report.csv\""); }
                    else c.Response.ContentType = "text/html; charset=utf-8";
                    c.Response.OutputStream.Write(body);
                    c.Response.Close();
                }
            }) { IsBackground = true }.Start();
            return port;
        }
    }

    static async Task<string> Children()
    {
        var info = new ProcessStartInfo("powershell.exe", $"-NoProfile -Command \"Get-CimInstance Win32_Process -Filter 'ParentProcessId={Environment.ProcessId}' | % CommandLine\"")
        { RedirectStandardOutput = true, UseShellExecute = false, CreateNoWindow = true };
        using var p = Process.Start(info)!;
        return await p.StandardOutput.ReadToEndAsync();
    }

    static List<nint> Windows()
    {
        var found = new List<nint>();
        EnumWindows((h, _) => { GetWindowThreadProcessId(h, out uint pid); if (pid == Environment.ProcessId && IsWindowVisible(h)) found.Add(h); return true; }, 0);
        return found;
    }

    static bool Shot(nint window, string name)
    {
        using var picture = new Bitmap(form.Width, form.Height);
        bool ok;
        using (var g = Graphics.FromImage(picture)) { var dc = g.GetHdc(); ok = PrintWindow(window, dc, 2); g.ReleaseHdc(dc); }
        picture.Save(Path.Combine(dir, name));
        return ok;
    }

    sealed class OffScreen : MainForm
    {
        public OffScreen(IEngine engine, AppConfig config) : base(engine, config) { StartPosition = FormStartPosition.Manual; Location = new Point(-8000, 100); ShowInTaskbar = false; }
        protected override bool ShowWithoutActivation => true;
    }

    delegate bool Each(nint window, nint _);
    [DllImport("user32.dll")] static extern bool EnumWindows(Each each, nint _);
    [DllImport("user32.dll")] static extern bool IsWindowVisible(nint window);
    [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(nint window, out uint pid);
    [DllImport("user32.dll")] static extern bool PrintWindow(nint window, nint dc, uint flags);
    [DllImport("user32.dll", EntryPoint = "SendMessageW")] static extern nint SendMessage(nint window, int message, nint w, nint l);
    [DllImport("user32.dll")] static extern bool GetKeyboardState(byte[] state);
    [DllImport("user32.dll")] static extern bool SetKeyboardState(byte[] state);
    [DllImport("user32.dll", EntryPoint = "MapVirtualKeyW")] static extern uint MapVirtualKey(uint code, uint type);
}
