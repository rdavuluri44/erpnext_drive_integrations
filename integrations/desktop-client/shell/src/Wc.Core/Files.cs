namespace Wc.Core;

public static class Downloads
{
    static readonly HashSet<string> Reserved = new(StringComparer.OrdinalIgnoreCase)
    { "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
      "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9" };

    /// <summary>A full path inside the folder that is not taken yet. The name comes from the server, so it is not trusted.</summary>
    public static string Target(string folder, string? suggested, Func<string, bool> taken)
    {
        var name = (suggested ?? "").Split('/', '\\')[^1];
        name = string.Concat(name.Select(c => c < 32 || "<>:\"|?*".Contains(c) ? '_' : c)).Trim().TrimEnd('.', ' ');
        if (name is "" or ".." || name.Trim('_') == "") name = "download";
        if (Reserved.Contains(name.Split('.')[0])) name = "_" + name;
        string stem = Path.GetFileNameWithoutExtension(name), ext = Path.GetExtension(name);
        if (ext.Length > 20) { stem = name; ext = ""; }
        if (stem.Length > 120) stem = stem[..120];
        for (int i = 0; ; i++)
        {
            var path = Path.Combine(folder, stem + (i == 0 ? "" : $" ({i})") + ext);
            if (!taken(path)) return path;
        }
    }
}

/// <summary>
/// Windows' mark for files that came from another computer. Browsers set it; CEF does not. Office's protected view and
/// Windows' warning before a program is started depend on it. The address is left out: it can hold private parts.
/// </summary>
public static class ForeignMark
{
    public static void Put(string file) => File.WriteAllText(file + ":Zone.Identifier", "[ZoneTransfer]\r\nZoneId=3\r\n");
}

/// <summary>Errors go here and not to the screen. Never an address's query or fragment, a password, a key or page text.</summary>
public sealed class LogFile
{
    const long MaxSize = 1_000_000;
    readonly object gate = new();
    readonly string path;

    public LogFile(string folder)
    {
        Directory.CreateDirectory(folder);
        path = Path.Combine(folder, "shell.log");
        if (File.Exists(path) && new FileInfo(path).Length > MaxSize) File.Move(path, path + ".1", overwrite: true);
    }

    public void Write(string line)
    {
        lock (gate)
            try { File.AppendAllText(path, $"{DateTime.Now:yyyy-MM-dd HH:mm:ss} {line.ReplaceLineEndings(" ")}\n"); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    public static string Place(string? address) =>
        Uri.TryCreate(address, UriKind.Absolute, out var u) && u.Scheme is "https" or "http" ? u.Host + u.AbsolutePath : "(other)";
}
