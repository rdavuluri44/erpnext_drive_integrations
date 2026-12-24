using System.Text.Json;
using System.Text.Json.Serialization;

namespace Wc.Core;

/// <summary>The local settings file. The repository holds only a neutral example; a real address is never committed.</summary>
public sealed class AppConfig
{
    /// <summary>The apps Ctrl+Tab goes through, by address. The first one is the Desk (Alt+Home).</summary>
    [JsonPropertyName("apps")] public List<string> Apps { get; init; } = ["https://erp.example.com/app"];
    [JsonPropertyName("full_screen")] public bool FullScreen { get; init; } = true;
    /// <summary>Folder for the browser profile and the log. Empty: %LOCALAPPDATA%\wc-shell.</summary>
    [JsonPropertyName("data_dir")] public string DataDir { get; init; } = "";
    /// <summary>Empty: the person's own Downloads folder.</summary>
    [JsonPropertyName("download_dir")] public string DownloadDir { get; init; } = "";
    /// <summary>0 is off. For a developer only: whoever reaches this port controls the window.</summary>
    [JsonPropertyName("remote_debugging_port")] public int RemoteDebuggingPort { get; init; }
    /// <summary>Left out: no private network.</summary>
    [JsonPropertyName("node")] public NodeConfig? Node { get; init; }

    static readonly JsonSerializerOptions Strict = new() { UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow };

    public static AppConfig Parse(string json)
    {
        AppConfig config;
        try { config = JsonSerializer.Deserialize<AppConfig>(json, Strict) ?? throw new ConfigException("empty"); }
        catch (JsonException e) { throw new ConfigException($"not valid at line {e.LineNumber + 1}"); }  // no value from the file
        config.Validate();
        return config;
    }

    public AppConfig WithFirstApp(string address)
    {
        var changed = new AppConfig
        {
            Apps = [address, .. Apps.Skip(1)], FullScreen = FullScreen, DataDir = DataDir, DownloadDir = DownloadDir,
            RemoteDebuggingPort = RemoteDebuggingPort, Node = Node,
        };
        changed.Validate();
        return changed;
    }

    void Validate()
    {
        if (Apps is not { Count: > 0 }) throw new ConfigException("apps is empty");
        if (!Apps.All(IsAppAddress)) throw new ConfigException("apps holds an address that is not https");
        if (RemoteDebuggingPort is not (0 or (>= 1024 and <= 65535))) throw new ConfigException("remote_debugging_port out of range");
        if (DataDir != "" && !Path.IsPathFullyQualified(DataDir)) throw new ConfigException("data_dir is not a full path");
        if (DownloadDir != "" && !Path.IsPathFullyQualified(DownloadDir)) throw new ConfigException("download_dir is not a full path");
        Node?.Validate();
    }

    /// <summary>https, or http on this PC itself (test pages).</summary>
    public static bool IsAppAddress(string? address) =>
        Uri.TryCreate(address, UriKind.Absolute, out var u) && u.UserInfo == ""
        && (u.Scheme == Uri.UriSchemeHttps || (u.Scheme == Uri.UriSchemeHttp && u.IsLoopback));
}

/// <summary>What the private-network node gets; see ../../../node/README.md for the contract.</summary>
public sealed class NodeConfig
{
    [JsonPropertyName("path")] public string Path { get; init; } = "wc-node.exe";
    [JsonPropertyName("control_url")] public string ControlUrl { get; init; } = "";
    [JsonPropertyName("state_dir")] public string StateDir { get; init; } = "";
    /// <summary>"name:port=100.x.y.z:port". Only these names go through the node.</summary>
    [JsonPropertyName("hosts")] public List<string> Hosts { get; init; } = [];
    /// <summary>A file with the one-time join key, for the first start only. Deleted once the node has joined.</summary>
    [JsonPropertyName("auth_key_file")] public string AuthKeyFile { get; init; } = "";

    public IReadOnlyList<string> Names => [.. Hosts.Select(h => h[..h.IndexOf(':')].ToLowerInvariant()).Distinct()];

    static readonly System.Net.IPNetwork Private = System.Net.IPNetwork.Parse("100.64.0.0/10");
    static bool IsPort(string s) => ushort.TryParse(s, System.Globalization.NumberStyles.None, null, out var n) && n > 0;

    internal void Validate()
    {
        if (!Uri.TryCreate(ControlUrl, UriKind.Absolute, out var u) || u.Scheme != Uri.UriSchemeHttps) throw new ConfigException("node.control_url is not https");
        // The node refuses any other place: Windows opens this one to this user only and never copies it to another PC.
        var local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData) + System.IO.Path.DirectorySeparatorChar;
        if (!System.IO.Path.IsPathFullyQualified(StateDir) || !System.IO.Path.GetFullPath(StateDir).StartsWith(local, StringComparison.OrdinalIgnoreCase)
            || System.IO.Path.GetFullPath(StateDir).Length == local.Length)
            throw new ConfigException("node.state_dir is not inside %LOCALAPPDATA%");
        if (Hosts.Count == 0) throw new ConfigException("node.hosts is empty");
        foreach (var h in Hosts)
        {
            var halves = (h ?? "").Split('=');
            var name = halves[0].Split(':');
            if (halves.Length != 2 || name.Length != 2 || Uri.CheckHostName(name[0]) != UriHostNameType.Dns || !IsPort(name[1])
                || halves[1].Split(':') is not [var address, var port] || !IsPort(port)
                || !System.Net.IPAddress.TryParse(address, out var ip) || !Private.Contains(ip))
                throw new ConfigException("node.hosts holds an entry that is not name:port=100.x.y.z:port");
        }
    }
}

public sealed class ConfigException(string problem) : Exception(problem);
