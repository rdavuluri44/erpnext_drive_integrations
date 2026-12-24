using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

namespace Wc.EngineCheck;

/// <summary>Plays wc-node.exe's part of the contract, without any network behind it. Writes what it saw to a file.</summary>
static class FakeNode
{
    public static int Run(string[] args)
    {
        // Same as the real one: no arguments. The report's place comes from the state folder in the line.
        var hello = JsonDocument.Parse(Console.In.ReadLine()!).RootElement;
        var password = hello.GetProperty("proxy_password").GetString()!;
        var report = Path.Combine(hello.GetProperty("state_dir").GetString()!, "fake-node.txt");
        void Say(string s) { lock (password) File.AppendAllText(report, s + "\n"); }
        Say("arguments " + args.Length + " password-length " + password.Length);
        var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        Console.Out.WriteLine(JsonSerializer.Serialize(new { port = ((IPEndPoint)listener.LocalEndpoint).Port }));
        Console.Out.Flush();
        new Thread(() => { while (true) { var c = listener.AcceptTcpClient(); Task.Run(() => Serve(c, password, Say)); } }) { IsBackground = true }.Start();
        while (Console.In.ReadLine() is { } line) if (line == "end") return 5;
        Say("stdin closed");
        return 0;
    }

    static void Serve(TcpClient client, string password, Action<string> say)
    {
        using (client)
            try
            {
                var reader = new StreamReader(client.GetStream(), Encoding.ASCII);
                while (reader.ReadLine() is { } first)
                {
                    string? given = null;
                    while (reader.ReadLine() is { Length: > 0 } h) if (h.StartsWith("Proxy-Authorization: Basic ", StringComparison.OrdinalIgnoreCase)) given = h[27..].Trim();
                    bool ok = given != null && Encoding.UTF8.GetString(Convert.FromBase64String(given)) == "wc:" + password;
                    var parts = first.Split(' ');
                    say(parts[0] + " " + (Uri.TryCreate(parts[1], UriKind.Absolute, out var u) && u.Host != "" ? u.Host : parts[1]) + " " + (given == null ? "no-password" : ok ? "right" : "wrong"));
                    var body = "<title>through the node</title>";
                    var answer = ok ? $"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {body.Length}\r\n\r\n{body}"
                        : "HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"wc\"\r\nContent-Length: 0\r\n\r\n";
                    client.GetStream().Write(Encoding.ASCII.GetBytes(answer));
                }
            }
            catch (IOException) { }
    }
}
