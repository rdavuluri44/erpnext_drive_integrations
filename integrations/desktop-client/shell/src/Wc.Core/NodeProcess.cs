using System.Diagnostics;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace Wc.Core;

/// <summary>
/// Starts wc-node.exe and keeps to its contract (../../../node/README.md): one JSON line on stdin, one on stdout, stdin
/// kept open. The password and the join key are never on the command line, in the environment or in the log.
/// </summary>
public sealed class NodeProcess(NodeConfig config, string baseDir, Action<string> log) : IDisposable
{
    static readonly TimeSpan ReadyLimit = TimeSpan.FromSeconds(75);   // the node itself gives up after 60
    Process? process;
    volatile bool stopping;

    /// <summary>The node ended by itself: its port must not be used or answered any more.</summary>
    public event Action? Ended;

    public bool IsRunning => process is { HasExited: false };

    /// <summary>Null when the node did not start; the reason is in the log.</summary>
    public async Task<ProxyRule?> StartAsync()
    {
        var path = Path.GetFullPath(config.Path, baseDir);
        if (!File.Exists(path)) { log("node: program not found"); return null; }
        var password = ProxyRule.NewPassword();
        string? key;
        try { key = config.AuthKeyFile != "" && File.Exists(config.AuthKeyFile) ? File.ReadAllText(config.AuthKeyFile).Trim() : null; }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { log("node: join key file not readable"); return null; }
        try
        {
            process = Process.Start(new ProcessStartInfo(path)
            {
                RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Path.GetDirectoryName(path)!,
            })!;
            process.EnableRaisingEvents = true;
            process.Exited += (_, _) => { if (!stopping) { log("node: ended by itself, code " + process.ExitCode); Ended?.Invoke(); } };
            process.ErrorDataReceived += (_, e) => { if (ErrorCode(e.Data) is { } code) log("node: " + code); };
            process.BeginErrorReadLine();
            await process.StandardInput.WriteLineAsync(Hello(config, password, key));
            await process.StandardInput.FlushAsync();
            var line = await process.StandardOutput.ReadLineAsync().WaitAsync(ReadyLimit);
            if (ParsePort(line) is not { } port) { log("node: no port"); Dispose(); return null; }
            if (process.HasExited) return null;
            if (key != null) File.Delete(config.AuthKeyFile);
            log("node: ready");
            return new ProxyRule(config.Names, port, password);
        }
        catch (Exception e) when (e is IOException or TimeoutException or System.ComponentModel.Win32Exception or InvalidOperationException)
        {
            log("node: did not start, " + e.GetType().Name);
            Dispose();
            return null;
        }
    }

    public static string Hello(NodeConfig config, string password, string? key)
    {
        var line = new Dictionary<string, object>
        {
            ["proxy_password"] = password, ["control_url"] = config.ControlUrl, ["state_dir"] = config.StateDir, ["hosts"] = config.Hosts,
        };
        if (!string.IsNullOrEmpty(key)) line["auth_key"] = key;
        return JsonSerializer.Serialize(line);
    }

    public static int? ParsePort(string? line)
    {
        try
        {
            return line != null && JsonDocument.Parse(line).RootElement is { ValueKind: JsonValueKind.Object } o
                && o.TryGetProperty("port", out var p) && p.ValueKind == JsonValueKind.Number && p.TryGetInt32(out var n) && n is >= 1024 and <= 65535 ? n : null;
        }
        catch (JsonException) { return null; }
    }

    /// <summary>Only the contract's own codes reach the log; anything else could hold an address or a key.</summary>
    public static string? ErrorCode(string? line) => line != null && Regex.Match(line, "^wc-node: ([a-z_]{1,40})$") is { Success: true } m ? m.Groups[1].Value : null;

    public void Dispose()
    {
        stopping = true;
        if (process is not { } p) return;
        try
        {
            p.StandardInput.Close();                        // the contract's way to end it
            if (!p.WaitForExit(3000)) p.Kill();
        }
        catch (Exception e) when (e is InvalidOperationException or IOException or System.ComponentModel.Win32Exception) { }
    }
}
