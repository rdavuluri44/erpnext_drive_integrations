using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

namespace Wc.FakeNode;

/// <summary>
/// Plays wc-node.exe's part of the contract, without any network behind it, and writes what it saw to
/// fake-node.txt in the state folder. The host name of the control address says how it behaves.
/// </summary>
public static class FakeNode
{
    static readonly string[] Known = ["proxy_password", "control_url", "auth_key", "state_dir", "hosts"];

    public static int Main(string[] args)
    {
        var hello = JsonDocument.Parse(Console.In.ReadLine() ?? "{}").RootElement;
        string Field(string name) => hello.TryGetProperty(name, out var v) ? v.GetString() ?? "" : "";
        var password = Field("proxy_password");
        var way = Uri.TryCreate(Field("control_url"), UriKind.Absolute, out var control) ? control.Host.Split('.')[0] : "";
        if (args.Length > 0 || password.Length < 32 || hello.EnumerateObject().Any(p => !Known.Contains(p.Name)) || way == "") return Fail("bad_config");
        if (way == "needs-key" && Field("auth_key") == "") return Fail("needs_key");
        if (way == "talks") return Fail("something about " + Field("control_url"));
        if (way == "garbage") { Console.Out.WriteLine("not the port line"); Console.In.ReadLine(); return 0; }

        var report = Path.Combine(Field("state_dir"), "fake-node.txt");
        void Say(string s) { lock (Known) File.AppendAllText(report, s + "\n"); }
        var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        Console.Out.WriteLine(JsonSerializer.Serialize(new { port = ((IPEndPoint)listener.LocalEndpoint).Port }));
        Console.Out.Flush();
        new Thread(() => { while (true) { var c = listener.AcceptTcpClient(); Task.Run(() => Serve(c, password, Say)); } }) { IsBackground = true }.Start();
        while (Console.In.ReadLine() != null) { }
        Say("stdin closed");
        return 0;
    }

    static int Fail(string code) { Console.Error.WriteLine("wc-node: " + code); return 1; }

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
                    const string body = "<title>through the node</title>";
                    var file = parts[1].EndsWith("/file.csv") ? "Content-Disposition: attachment; filename=far.csv\r\n" : "";
                    var answer = ok ? $"HTTP/1.1 200 OK\r\n{file}Content-Type: text/html\r\nContent-Length: {body.Length}\r\n\r\n{body}"
                        : "HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"wc\"\r\nContent-Length: 0\r\n\r\n";
                    client.GetStream().Write(Encoding.ASCII.GetBytes(answer));
                }
            }
            catch (IOException) { }
    }
}
