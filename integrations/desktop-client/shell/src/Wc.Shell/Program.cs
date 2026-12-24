using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using Wc.Core;
using Wc.Shell.Engine;

namespace Wc.Shell;

/// <summary>wc-shell.exe [--config file] [address]. The address replaces the first app.</summary>
static class Program
{
    [STAThread]
    static int Main(string[] args)
    {
        if (CefEngine.RunAsChild(args) is { } code) return code;

        var fallback = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "wc-shell");
        AppConfig config;
        try { config = Read(args); }
        catch (Exception e) when (e is ConfigException or IOException or UnauthorizedAccessException)
        {
            new LogFile(fallback).Write("config: " + (e is ConfigException ? e.Message : e.GetType().Name));
            return 2;
        }
        var data = config.DataDir == "" ? fallback : config.DataDir;
        var log = new LogFile(data);

        // One window per Windows user and data folder: a second start brings the first one forward.
        var id = "Local\\wc-shell-" + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(data.ToLowerInvariant())))[..16];
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, id, out bool first);
        if (!first) { show.Set(); return 0; }

        ApplicationConfiguration.Initialize();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, e) => log.Write("error: " + e.Exception.GetType().Name + " in " + e.Exception.TargetSite?.Name);

        // Before the engine: its helper processes must not exist yet while the node's stdin is made.
        using var node = config.Node is { } nc ? new NodeProcess(nc, AppContext.BaseDirectory, log.Write) : null;
        node?.Start();

        var engine = new CefEngine();
        var closed = config.Node is { } n ? ProxyRule.Closed(n.Names) : null;
        string Folder() => config.DownloadDir != "" ? config.DownloadDir : DownloadsFolder();
        if (!engine.Start(new(Path.Combine(data, "profile"), Folder, config.RemoteDebuggingPort, closed, log.Write))) return 3;

        using (var form = new MainForm(engine, config))
        {
            if (node != null)
            {
                form.Shown += async (_, _) =>
                {
                    node.Ended += () => engine.Use(closed!);
                    if (await node.Ready() is not { } open) return;
                    engine.Use(open);
                    if (!node.IsRunning) engine.Use(closed!);      // it ended in between
                };
            }
            var wait = ThreadPool.RegisterWaitForSingleObject(show, (_, _) => form.BeginInvoke(() =>
            {
                if (form.WindowState == FormWindowState.Minimized) form.WindowState = config.FullScreen ? FormWindowState.Maximized : FormWindowState.Normal;
                form.Activate();
            }), null, Timeout.Infinite, false);
            Application.Run(form);
            wait.Unregister(null);
        }
        node?.Dispose();
        engine.Stop();
        return 0;
    }

    static AppConfig Read(string[] args)
    {
        string? file = null, address = null;
        for (int i = 0; i < args.Length; i++)
            if (args[i] == "--config" && i + 1 < args.Length) file = args[++i];
            else if (!args[i].StartsWith('-')) address = args[i];
            else throw new ConfigException("unknown argument");
        var beside = Path.Combine(AppContext.BaseDirectory, "config.local.json");
        if (file == null && File.Exists(beside)) file = beside;
        if (file == null && address == null) throw new ConfigException("no config.local.json and no address given");
        var config = file == null ? new AppConfig() : AppConfig.Parse(File.ReadAllText(file));
        return address == null ? config : config.WithFirstApp(address);
    }

    [DllImport("shell32.dll", CharSet = CharSet.Unicode, PreserveSig = false)]
    static extern string SHGetKnownFolderPath([MarshalAs(UnmanagedType.LPStruct)] Guid id, uint flags, IntPtr token);
    static string DownloadsFolder() => SHGetKnownFolderPath(new Guid("374DE290-123F-4565-9164-39C4925E467B"), 0, IntPtr.Zero);
}
