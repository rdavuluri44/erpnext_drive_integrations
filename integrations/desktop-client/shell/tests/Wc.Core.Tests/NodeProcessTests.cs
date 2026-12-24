using System.Net;
using System.Runtime.InteropServices;
using Wc.Core;
using Xunit;

/// <summary>NodeProcess against a real child process that plays the node (tests/Wc.FakeNode).</summary>
public sealed class NodeProcessTests : IDisposable
{
    readonly string dir = Directory.CreateTempSubdirectory("wc-node-test").FullName;
    readonly List<string> log = [];

    static NodeProcessTests()
    {
        // The stand-in is a plain .NET program; it uses the .NET these tests run on.
        Environment.SetEnvironmentVariable("DOTNET_ROOT", Path.GetFullPath(Path.Combine(RuntimeEnvironment.GetRuntimeDirectory(), "../../..")));
        Environment.SetEnvironmentVariable("DOTNET_DISABLE_GUI_ERRORS", "1");
    }

    public void Dispose() => Directory.Delete(dir, true);

    string All() { lock (log) return string.Join('\n', log); }

    NodeProcess Node(string way, string keyFile = "") => new(new NodeConfig
    {
        Path = Path.Combine(AppContext.BaseDirectory, "Wc.FakeNode.exe"), ControlUrl = $"https://{way}.example.com", StateDir = dir,
        Hosts = ["erp.example.test:80=100.64.0.1:80"], AuthKeyFile = keyFile,
    }, dir, line => { lock (log) log.Add(line); });

    async Task<bool> Saw(string text)
    {
        for (int i = 0; i < 100; i++)
        {
            try { if (File.ReadAllText(Path.Combine(dir, "fake-node.txt")).Contains(text)) return true; } catch (IOException) { }
            await Task.Delay(50);
        }
        return false;
    }

    static int Port(ProxyRule rule) => int.Parse(rule.Script().Split("127.0.0.1:")[1].Split('\'')[0]);

    static async Task<HttpStatusCode> Ask(ProxyRule rule, string password)
    {
        using var http = new HttpClient(new HttpClientHandler { Proxy = new WebProxy("127.0.0.1", Port(rule)) { Credentials = new NetworkCredential("wc", password) } });
        return (await http.GetAsync("http://erp.example.test/")).StatusCode;
    }

    [Fact]
    public async Task Ready_answers_with_its_password_and_ends_when_stdin_closes()
    {
        var node = Node("ok");
        Assert.True(node.Start());
        var rule = await node.Ready();
        Assert.NotNull(rule);
        var password = rule.Answer(true, "127.0.0.1", Port(rule), "wc", "basic")!;
        Assert.Equal(HttpStatusCode.OK, await Ask(rule, password));
        Assert.Equal(HttpStatusCode.ProxyAuthenticationRequired, await Ask(rule, "wrong"));
        bool ended = false;
        node.Ended += () => ended = true;
        node.Dispose();
        Assert.False(node.IsRunning);
        Assert.True(await Saw("stdin closed"));
        Assert.False(ended);                                         // we ended it: nothing to react to
        Assert.DoesNotContain(password, All());
    }

    [Fact]
    public async Task One_child_does_not_keep_another_ones_stdin_open()
    {
        using var first = Node("ok");
        using var second = Node("ok");
        first.Start();
        second.Start();
        Assert.NotNull(await first.Ready());
        Assert.NotNull(await second.Ready());
        first.Dispose();
        Assert.True(await Saw("stdin closed"));                      // it saw its own end, it was not killed
        Assert.True(second.IsRunning);
    }

    [Fact]
    public async Task When_it_ends_by_itself_the_shell_hears_it()
    {
        using var node = Node("ok");
        var ended = new TaskCompletionSource();
        node.Ended += ended.SetResult;
        node.Start();
        Assert.NotNull(await node.Ready());
        foreach (var p in System.Diagnostics.Process.GetProcessesByName("Wc.FakeNode")) p.Kill();
        await ended.Task.WaitAsync(TimeSpan.FromSeconds(10));
        Assert.Contains("node: ended by itself", All());
    }

    [Theory]
    [InlineData("needs-key", "node: needs_key")]
    [InlineData("garbage", "node: not ready")]
    public async Task Not_ready_leaves_the_reason_in_the_log(string way, string reason)
    {
        using var node = Node(way);
        node.Start();
        Assert.Null(await node.Ready());
        Assert.Contains(reason, All());
        Assert.False(node.IsRunning);
    }

    [Fact]
    public async Task Other_words_on_stderr_are_not_logged()
    {
        using var node = Node("talks");
        node.Start();
        Assert.Null(await node.Ready());
        Assert.DoesNotContain("example", All());
    }

    [Fact]
    public async Task The_join_key_is_used_once_and_its_file_goes()
    {
        var file = Path.Combine(dir, "key.txt");
        File.WriteAllText(file, "made-up-key\n");
        using (var node = Node("needs-key", file)) { node.Start(); Assert.NotNull(await node.Ready()); }
        Assert.False(File.Exists(file));
        Assert.DoesNotContain("made-up-key", All());
    }

    [Fact]
    public async Task Without_the_program_the_shell_goes_on()
    {
        using var node = new NodeProcess(new NodeConfig { Path = "not-there.exe", StateDir = dir }, dir, log.Add);
        Assert.False(node.Start());
        Assert.Null(await node.Ready());
        Assert.Equal("node: program not found", All());
    }
}
