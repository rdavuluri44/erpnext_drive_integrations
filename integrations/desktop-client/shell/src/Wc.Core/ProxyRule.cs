using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace Wc.Core;

/// <summary>
/// Which hosts go through the node. A listed host never goes any other way: while the node is absent, starting or gone,
/// it is sent to a dead port and fails, so its name is not looked up or contacted on the public internet.
/// </summary>
public sealed class ProxyRule(IReadOnlyList<string> hosts, int port, string password)
{
    /// <summary>Port 9 (discard): nothing of ours ever listens there.</summary>
    public const int DeadPort = 9;
    public const string User = "wc", Realm = "wc", Address = "127.0.0.1";
    const int MaxAnswers = 200;
    int answers;

    public static ProxyRule Closed(IReadOnlyList<string> hosts) => new(hosts, 0, "");

    public bool IsOpen => port > 0;
    public bool Covers(string host) => hosts.Contains(host.TrimEnd('.').ToLowerInvariant());

    /// <summary>A proxy script for the engine. Everything that is not listed goes directly.</summary>
    public string Script()
    {
        var list = JsonSerializer.Serialize(hosts.ToDictionary(h => h, _ => 1));
        return "function FindProxyForURL(url, host) { var h = " + list + "; host = host.toLowerCase().replace(/\\.$/, '');"
             + $" return h.hasOwnProperty(host) ? 'PROXY {Address}:{(IsOpen ? port : DeadPort)}' : 'DIRECT'; }}";
    }

    public string ScriptAddress() => "data:application/x-ns-proxy-autoconfig;base64," + Convert.ToBase64String(Encoding.UTF8.GetBytes(Script()));

    /// <summary>
    /// The password, only for our own node's question. The count stops an endless loop with a proxy that keeps refusing;
    /// it starts again whenever the password was accepted, so a long day of right answers never uses it up.
    /// </summary>
    public string? Answer(bool isProxy, string host, int askedPort, string realm, string scheme) =>
        IsOpen && isProxy && host == Address && askedPort == port && realm == Realm
        && scheme.Equals("basic", StringComparison.OrdinalIgnoreCase) && Interlocked.Increment(ref answers) <= MaxAnswers
            ? password : null;

    /// <summary>A page arrived. From a listed host that proves the node took the password; 407 is its refusal.</summary>
    public void Arrived(string address, int status)
    {
        if (IsOpen && status is >= 200 and < 600 and not 407 && Uri.TryCreate(address, UriKind.Absolute, out var u) && Covers(u.Host))
            Interlocked.Exchange(ref answers, 0);
    }

    public static string NewPassword() => Convert.ToHexString(RandomNumberGenerator.GetBytes(32));
}
