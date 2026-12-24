namespace Wc.Core;

/// <summary>The apps and each app's tabs, and which one is in front. The first app is the Desk; every app keeps its first tab.</summary>
public sealed class Workspace<T> where T : class
{
    sealed class App(T first) { public readonly List<T> Tabs = [first]; public int At; }

    readonly List<App> apps;
    int at;

    public Workspace(IEnumerable<T> firstTabs)
    {
        apps = [.. firstTabs.Select(t => new App(t))];
        if (apps.Count == 0) throw new ArgumentException("no app");
    }

    public T Current => apps[at].Tabs[apps[at].At];
    public IEnumerable<T> All => apps.SelectMany(a => a.Tabs);
    public bool IsHome => at == 0 && apps[0].At == 0;

    public T StepApp(int by) { at = Round(at + by, apps.Count); return Current; }
    public T StepTab(int by) { apps[at].At = Round(apps[at].At + by, apps[at].Tabs.Count); return Current; }
    public T Home() { at = 0; apps[0].At = 0; return Current; }

    /// <summary>A page opened a new window: a tab next to its own, in its own app, in front.</summary>
    public T Open(T from, T tab)
    {
        var app = apps.FirstOrDefault(a => a.Tabs.Contains(from)) ?? apps[at];
        int place = Math.Max(app.Tabs.IndexOf(from), app.At) + 1;
        app.Tabs.Insert(place, tab);
        app.At = place;
        at = apps.IndexOf(app);
        return tab;
    }

    /// <summary>False for an app's first tab, which stays.</summary>
    public bool Close(T tab)
    {
        foreach (var app in apps)
        {
            int i = app.Tabs.IndexOf(tab);
            if (i < 0) continue;
            if (i == 0) return false;
            app.Tabs.RemoveAt(i);
            if (app.At >= i) app.At--;
            return true;
        }
        return false;
    }

    static int Round(int i, int count) => ((i % count) + count) % count;
}
