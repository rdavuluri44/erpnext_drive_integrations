using System.Runtime.CompilerServices;
using System.Text.Json;
using Wc.Core;
using Xunit;

public class KeyTests
{
    [Theory]
    [InlineData(KeyRouter.Tab, "c", KeyAction.NextApp)]
    [InlineData(KeyRouter.Tab, "cs", KeyAction.PageOnly)]
    [InlineData(KeyRouter.PageDown, "c", KeyAction.NextTab)]
    [InlineData(KeyRouter.PageUp, "c", KeyAction.PreviousTab)]
    [InlineData(KeyRouter.Home, "a", KeyAction.Home)]
    // The editor's own keys and plain typing stay as they are.
    [InlineData(KeyRouter.PageDown, "a", KeyAction.Default)]
    [InlineData(KeyRouter.PageUp, "a", KeyAction.Default)]
    [InlineData(KeyRouter.Tab, "", KeyAction.Default)]
    [InlineData(KeyRouter.Home, "", KeyAction.Default)]
    [InlineData(KeyRouter.Home, "c", KeyAction.Default)]
    [InlineData('N', "", KeyAction.Default)]
    // The page's, never the browser's.
    [InlineData('N', "c", KeyAction.PageOnly)]
    [InlineData('T', "c", KeyAction.PageOnly)]
    [InlineData('W', "c", KeyAction.PageOnly)]
    [InlineData('S', "c", KeyAction.PageOnly)]
    [InlineData('N', "cs", KeyAction.PageOnly)]
    [InlineData('I', "cs", KeyAction.PageOnly)]
    [InlineData(KeyRouter.F12, "", KeyAction.PageOnly)]
    [InlineData(KeyRouter.F11, "", KeyAction.PageOnly)]
    // Copy, paste, select all, print, find, bold and italic.
    [InlineData('C', "c", KeyAction.Default)]
    [InlineData('V', "c", KeyAction.Default)]
    [InlineData('V', "cs", KeyAction.Default)]
    [InlineData('A', "c", KeyAction.Default)]
    [InlineData('P', "c", KeyAction.Default)]
    [InlineData('F', "c", KeyAction.Default)]
    [InlineData('B', "c", KeyAction.Default)]
    [InlineData('I', "c", KeyAction.Default)]
    // Windows' own keys, if one ever came to our window, are not taken.
    [InlineData(KeyRouter.Tab, "a", KeyAction.Default)]
    [InlineData(KeyRouter.F4, "a", KeyAction.Default)]
    [InlineData(0x5B, "", KeyAction.Default)]
    // AltGr types characters.
    [InlineData('E', "ca", KeyAction.Default)]
    [InlineData(KeyRouter.Tab, "ca", KeyAction.Default)]
    public void Routes(int key, string held, KeyAction expected) =>
        Assert.Equal(expected, KeyRouter.Route(key, held.Contains('c'), held.Contains('a'), held.Contains('s')));

    [Fact]
    public void Every_key_passed_on_has_a_name()
    {
        for (int key = 1; key < 255; key++)
            foreach (var (c, a, s) in new[] { (true, false, false), (true, false, true), (false, true, false), (false, false, false), (false, false, true) })
                if (KeyRouter.Route(key, c, a, s) == KeyAction.PageOnly) Assert.NotEqual("Unidentified", KeyRouter.Names(key, s).Key);
    }

    [Fact]
    public void No_keyboard_hook_or_global_key_in_the_code()
    {
        foreach (var file in Directory.GetFiles(Path.Combine(Here(), "../../src"), "*.cs", SearchOption.AllDirectories))
            foreach (var word in new[] { "SetWindowsHookEx", "RegisterHotKey", "RegisterRawInputDevices", "GetAsyncKeyState" })
                Assert.DoesNotContain(word, File.ReadAllText(file));
    }

    [Fact]
    public void Only_the_engine_file_names_CefSharp()
    {
        foreach (var file in Directory.GetFiles(Path.Combine(Here(), "../../src"), "*.cs", SearchOption.AllDirectories))
            if (Path.GetFileName(file) is not ("CefEngine.cs" or "IEngine.cs")) Assert.DoesNotContain("CefSharp", File.ReadAllText(file));
    }

    static string Here([CallerFilePath] string path = "") => Path.GetDirectoryName(path)!;
}

public class ConfigTests
{
    static readonly string State = JsonEncodedText.Encode(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "wc", "node")).ToString();
    static readonly string Node = "\"node\":{\"control_url\":\"https://net.example.com\",\"state_dir\":\"" + State + "\",\"hosts\":[\"ERP.example.com:443=100.64.0.1:443\"]}";

    [Fact]
    public void Defaults_are_neutral_and_safe()
    {
        var c = AppConfig.Parse("{}");
        Assert.Equal("https://erp.example.com/app", c.Apps[0]);
        Assert.True(c.FullScreen);
        Assert.Equal(0, c.RemoteDebuggingPort);
        Assert.Null(c.Node);
    }

    [Fact]
    public void The_example_file_is_valid() =>
        Assert.Equal(2, AppConfig.Parse(File.ReadAllText(Path.Combine(Root(), "config.example.json"))).Apps.Count);

    [Theory]
    [InlineData("{\"apps\":[]}")]
    [InlineData("{\"apps\":[\"http://erp.example.com\"]}")]
    [InlineData("{\"apps\":[\"file:///C:/x\"]}")]
    [InlineData("{\"apps\":[\"https://user:pw@erp.example.com\"]}")]
    [InlineData("{\"apps\":[null]}")]
    [InlineData("{\"apps\":null}")]
    [InlineData("{\"appz\":[]}")]
    [InlineData("{\"remote_debugging_port\":80}")]
    [InlineData("{\"data_dir\":\"x\"}")]
    [InlineData("{\"node\":{\"control_url\":\"http://net.example.com\",\"state_dir\":\"C:\\\\x\",\"hosts\":[\"a.example:443=100.64.0.1:443\"]}}")]
    [InlineData("{\"node\":{\"control_url\":\"https://net.example.com\",\"state_dir\":\"C:\\\\x\",\"hosts\":[\"a.example\"]}}")]
    [InlineData("{\"node\":{\"control_url\":\"https://net.example.com\",\"state_dir\":\"C:\\\\x\",\"hosts\":[]}}")]
    [InlineData("not json")]
    public void Refused(string json) => Assert.Throws<ConfigException>(() => AppConfig.Parse(json));

    [Theory]
    [InlineData("erp.example.com:443=100.64.0.1:443", true)]
    [InlineData("erp.example.com=100.64.0.1:443", false)]
    [InlineData("erp.example.com", false)]
    [InlineData("erp.example.com:443=192.0.2.1:443", false)]
    [InlineData("erp.example.com:443=100.64.0.1", false)]
    [InlineData("erp.example.com:0=100.64.0.1:443", false)]
    [InlineData("erp.example.com:443=other.example.com:443", false)]
    [InlineData("a b:443=100.64.0.1:443", false)]
    public void Node_hosts_as_the_node_wants_them(string entry, bool good)
    {
        string json = "{\"node\":{\"control_url\":\"https://net.example.com\",\"state_dir\":\"" + State + "\",\"hosts\":[\"" + entry + "\"]}}";
        if (good) Assert.Single(AppConfig.Parse(json).Node!.Names); else Assert.Throws<ConfigException>(() => AppConfig.Parse(json));
    }

    [Theory]
    [InlineData("C:\\\\x")]
    [InlineData("%LOCALAPPDATA%")]
    [InlineData("")]
    public void Node_state_only_inside_local_app_data(string place) => Assert.Contains("state_dir", Assert.Throws<ConfigException>(() =>
        AppConfig.Parse("{\"node\":{\"control_url\":\"https://net.example.com\",\"state_dir\":\"" + place + "\",\"hosts\":[\"a.example:443=100.64.0.1:443\"]}}")).Message);

    [Fact]
    public void A_refusal_does_not_repeat_the_value()
    {
        var e = Assert.Throws<ConfigException>(() => AppConfig.Parse("{\"apps\":[\"http://private.example\"]}"));
        Assert.DoesNotContain("private", e.Message);
    }

    [Fact]
    public void An_address_replaces_the_first_app_only()
    {
        var c = AppConfig.Parse("{\"apps\":[\"https://a.example\",\"https://b.example\"]," + Node + "}").WithFirstApp("http://localhost:8080/");
        Assert.Equal(["http://localhost:8080/", "https://b.example"], c.Apps);
        Assert.Equal(["erp.example.com"], c.Node!.Names);
        Assert.Throws<ConfigException>(() => c.WithFirstApp("http://erp.example.com"));
    }

    static string Root([CallerFilePath] string path = "") => Path.GetFullPath(Path.Combine(Path.GetDirectoryName(path)!, "../.."));
}

public class ProxyTests
{
    static readonly string[] Hosts = ["erp.example.com"];

    [Fact]
    public void Only_listed_hosts_and_never_a_way_round()
    {
        var script = new ProxyRule(Hosts, 50000, "pw").Script();
        Assert.Contains("PROXY 127.0.0.1:50000'", script);
        Assert.DoesNotContain("PROXY 127.0.0.1:50000;", script);        // no "or else directly"
        Assert.DoesNotContain("pw", script);
        Assert.Contains("PROXY 127.0.0.1:9'", ProxyRule.Closed(Hosts).Script());
    }

    [Fact]
    public void The_password_only_answers_our_own_node()
    {
        var rule = new ProxyRule(Hosts, 50000, "pw");
        Assert.Equal("pw", rule.Answer(true, "127.0.0.1", 50000, "wc", "Basic"));
        Assert.Null(rule.Answer(false, "127.0.0.1", 50000, "wc", "basic"));
        Assert.Null(rule.Answer(true, "192.0.2.1", 50000, "wc", "basic"));
        Assert.Null(rule.Answer(true, "127.0.0.1", 50001, "wc", "basic"));
        Assert.Null(rule.Answer(true, "127.0.0.1", 50000, "other", "basic"));
        Assert.Null(rule.Answer(true, "127.0.0.1", 50000, "wc", "digest"));
        Assert.Null(ProxyRule.Closed(Hosts).Answer(true, "127.0.0.1", 0, "wc", "basic"));
    }

    [Fact]
    public void A_refusing_proxy_is_not_answered_for_ever()
    {
        var rule = new ProxyRule(Hosts, 50000, "pw");
        Assert.Contains(null, Enumerable.Range(0, 1000).Select(_ => rule.Answer(true, "127.0.0.1", 50000, "wc", "basic")));
    }

    [Fact]
    public void Right_answers_are_never_used_up()
    {
        var rule = new ProxyRule(Hosts, 50000, "pw");
        string? Ask() => rule.Answer(true, "127.0.0.1", 50000, "wc", "basic");
        for (int i = 0; i < 1000; i++) { Assert.Equal("pw", Ask()); rule.Arrived("https://" + Hosts[0] + "/x", 200); }
        // None of these is a password that was accepted.
        for (int i = 0; i < 1000; i++)
        {
            Ask();
            rule.Arrived("https://" + Hosts[0] + "/x", 407);
            rule.Arrived("https://" + Hosts[0] + "/x", 0);
            rule.Arrived("https://not-listed.example.com/", 200);
        }
        Assert.Null(Ask());
    }

    [Fact]
    public void Passwords_are_long_and_new()
    {
        Assert.True(ProxyRule.NewPassword().Length >= 32);
        Assert.NotEqual(ProxyRule.NewPassword(), ProxyRule.NewPassword());
    }
}

public class NodeTests
{
    static readonly NodeConfig Config = new() { ControlUrl = "https://net.example.com", StateDir = "C:\\x", Hosts = ["erp.example.com:443=100.64.0.1:443"] };

    [Fact]
    public void The_line_holds_the_contracts_fields_and_no_other()
    {
        var line = NodeProcess.Hello(Config, "pw", null);
        Assert.DoesNotContain('\n', line);
        Assert.Equal(["control_url", "hosts", "proxy_password", "state_dir"], Fields(line));
        Assert.Equal(["auth_key", "control_url", "hosts", "proxy_password", "state_dir"], Fields(NodeProcess.Hello(Config, "pw", "k")));
    }

    static IEnumerable<string> Fields(string line) => JsonDocument.Parse(line).RootElement.EnumerateObject().Select(p => p.Name).Order();

    [Theory]
    [InlineData("{\"port\":51234}", 51234)]
    [InlineData("{\"port\":80}", null)]
    [InlineData("{\"port\":\"51234\"}", null)]
    [InlineData("{\"port\":70000}", null)]
    [InlineData("[1]", null)]
    [InlineData("nonsense", null)]
    [InlineData("", null)]
    [InlineData(null, null)]
    public void Ports(string? line, int? port) => Assert.Equal(port, NodeProcess.ParsePort(line));

    [Fact]
    public void Only_the_contracts_codes_are_logged()
    {
        Assert.Equal("needs_key", NodeProcess.ErrorCode("wc-node: needs_key"));
        Assert.Null(NodeProcess.ErrorCode("wc-node: key abc-123 refused"));
        Assert.Null(NodeProcess.ErrorCode(null));
    }
}

public class WorkspaceTests
{
    [Fact]
    public void Apps_and_tabs_go_round()
    {
        var w = new Workspace<string>(["desk", "drive", "mail"]);
        Assert.Equal("drive", w.NextApp());
        Assert.Equal("d2", w.Open("drive", "d2"));
        Assert.Equal("d3", w.Open("d2", "d3"));
        Assert.Equal("drive", w.StepTab(1));
        Assert.Equal("d3", w.StepTab(-1));
        Assert.Equal("mail", w.NextApp());
        Assert.Equal("mail", w.StepTab(1));
        Assert.Equal("desk", w.NextApp());
        Assert.Equal("d3", w.NextApp());          // an app comes back to the tab it was left at
        Assert.False(w.IsHome);
        Assert.Equal("desk", w.Home());
        Assert.True(w.IsHome);
    }

    [Fact]
    public void Closing_a_tab_shows_its_neighbour_and_an_apps_first_tab_stays()
    {
        var w = new Workspace<string>(["desk"]);
        w.Open("desk", "a");
        w.Open("a", "b");
        Assert.True(w.Close("a"));
        Assert.Equal("b", w.Current);
        Assert.True(w.Close("b"));
        Assert.Equal("desk", w.Current);
        Assert.False(w.Close("desk"));
        Assert.False(w.Close("never there"));
    }
}

public class FileTests
{
    [Theory]
    [InlineData("invoice.pdf", "invoice.pdf")]
    [InlineData("..\\..\\evil.exe", "evil.exe")]
    [InlineData("../../evil.exe", "evil.exe")]
    [InlineData("C:\\Windows\\x.dll", "x.dll")]
    [InlineData("a:b?.txt", "a_b_.txt")]
    [InlineData("NUL.txt", "_NUL.txt")]
    [InlineData("name.txt. . ", "name.txt")]
    [InlineData("..", "download")]
    [InlineData("", "download")]
    [InlineData(null, "download")]
    public void Names_stay_in_the_folder(string? suggested, string expected) =>
        Assert.Equal(Path.Combine("C:\\d", expected), Downloads.Target("C:\\d", suggested, _ => false));

    [Fact]
    public void The_mark_leaves_the_file_as_it_is()
    {
        var file = Path.GetTempFileName();
        File.WriteAllText(file, "a,b");
        ForeignMark.Put(file);
        Assert.Equal("a,b", File.ReadAllText(file));
        Assert.Contains("ZoneId=3", File.ReadAllText(file + ":Zone.Identifier"));
        File.Delete(file);
    }

    [Fact]
    public void A_taken_name_gets_a_number()
    {
        var taken = new[] { "C:\\d\\a.pdf", "C:\\d\\a (1).pdf" };
        Assert.Equal("C:\\d\\a (2).pdf", Downloads.Target("C:\\d", "a.pdf", taken.Contains));
    }

    [Fact]
    public void Logged_places_carry_no_query() =>
        Assert.Equal("erp.example.com/app", LogFile.Place("https://erp.example.com/app?code=1#token=2"));
}
