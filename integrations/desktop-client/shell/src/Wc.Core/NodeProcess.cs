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
    readonly string password = ProxyRule.NewPassword();
    Process? process;
    volatile bool stopping;

    /// <summary>The node ended by itself after it was ready: its port must not be used or answered any more.</summary>
    public event Action? Ended;

    public bool IsRunning { get { try { return process is { HasExited: false }; } catch (InvalidOperationException) { return false; } } }

    /// <summary>
    /// Only starts it; Ready waits for it. Called before the engine starts its own helper processes: another child that
    /// inherited our end of the node's stdin would keep the node alive after us.
    /// </summary>
    public bool Start()
    {
        var path = Path.GetFullPath(config.Path, baseDir);
        if (!File.Exists(path)) { log("node: program not found"); return false; }
        try
        {
            var key = config.AuthKeyFile != "" && File.Exists(config.AuthKeyFile) ? File.ReadAllText(config.AuthKeyFile).Trim() : null;
            process = new Process
            {
                EnableRaisingEvents = true,
                StartInfo = new ProcessStartInfo(path)
                {
                    RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                    UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = Path.GetDirectoryName(path)!,
                },
            };
            process.ErrorDataReceived += (_, e) => { if (ErrorCode(e.Data) is { } code) log("node: " + code); };
            process.Start();
            process.BeginErrorReadLine();
            process.StandardInput.WriteLine(Hello(config, password, key));
            process.StandardInput.Flush();
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or System.ComponentModel.Win32Exception)
        {
            log("node: did not start, " + e.GetType().Name);
            Dispose();
            return false;
        }
    }

    /// <summary>Null when the node did not get ready; its reason is in the log.</summary>
    public async Task<ProxyRule?> Ready()
    {
        if (process is not { } p) return null;
        try
        {
            var line = await p.StandardOutput.ReadLineAsync().WaitAsync(ReadyLimit).ConfigureAwait(false);
            if (ParsePort(line) is not { } port)
            {
                // Its reason is still on the way when it has just ended.
                if (p.WaitForExit(3000)) p.WaitForExit();
                log("node: not ready" + (IsRunning ? "" : ", code " + p.ExitCode));
                Dispose();
                return null;
            }
            p.Exited += (_, _) => Gone();
            if (!IsRunning) { Gone(); return null; }
            if (config.AuthKeyFile != "") File.Delete(config.AuthKeyFile);      // it worked, and works only once
            log("node: ready");
            return new ProxyRule(config.Names, port, password);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or TimeoutException or InvalidOperationException)
        {
            log("node: not ready, " + e.GetType().Name);
            Dispose();
            return null;
        }
    }

    int gone;
    void Gone()
    {
        if (stopping || Interlocked.Exchange(ref gone, 1) != 0) return;
        log("node: ended by itself");
        Ended?.Invoke();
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
            if (!p.WaitForExit(5000)) p.Kill();
        }
        catch (Exception e) when (e is InvalidOperationException or IOException or System.ComponentModel.Win32Exception) { }
    }
}
