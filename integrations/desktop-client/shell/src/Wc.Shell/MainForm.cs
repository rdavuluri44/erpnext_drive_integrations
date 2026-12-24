using Wc.Core;
using Wc.Shell.Engine;

namespace Wc.Shell;

/// <summary>Full screen, with a thin strip that always shows the minimise button. It holds no text of ours.</summary>
class MainForm : Form
{
    const int WS_MINIMIZEBOX = 0x20000, WS_SYSMENU = 0x80000;
    readonly IEngine engine;
    readonly AppConfig config;
    readonly Panel pages = new() { Dock = DockStyle.Fill, BackColor = Color.White };
    public Workspace<IEngineView> Tabs { get; }

    public MainForm(IEngine engine, AppConfig config)
    {
        this.engine = engine;
        this.config = config;
        BackColor = Color.White;
        if (config.FullScreen) { FormBorderStyle = FormBorderStyle.None; WindowState = FormWindowState.Maximized; }
        else ClientSize = new Size(1100, 760);
        var strip = new Panel { Dock = DockStyle.Top, Height = LogicalToDeviceUnits(22), BackColor = MinimiseButton.Plain };
        strip.Controls.Add(new MinimiseButton(() => WindowState = FormWindowState.Minimized) { Dock = DockStyle.Right, Width = LogicalToDeviceUnits(46) });
        Controls.Add(pages);
        Controls.Add(strip);
        Tabs = new Workspace<IEngineView>(config.Apps.Select(NewView).ToList());
        Bring(Tabs.Current);
    }

    // Lets a click on the taskbar minimise the window although it has no border.
    protected override CreateParams CreateParams { get { var p = base.CreateParams; p.Style |= WS_MINIMIZEBOX | WS_SYSMENU; return p; } }

    IEngineView NewView(string address)
    {
        var view = engine.CreateView(address);
        view.Key += action => Later(() => Do(action));
        view.NewWindow += url => Later(() => Bring(Tabs.Open(view, NewView(url))));
        view.TitleChanged += () => Later(() => { if (view == Tabs.Current) Text = view.Title; });
        view.CloseAsked += () => Later(() =>
        {
            if (!Tabs.Close(view)) return;
            Bring(Tabs.Current);
            pages.Controls.Remove(view.Control);
            view.Dispose();
        });
        return view;
    }

    void Later(Action act) { if (IsHandleCreated && !IsDisposed && !Disposing) BeginInvoke(act); }

    void Do(KeyAction action)
    {
        bool wasHome = Tabs.IsHome;
        switch (action)
        {
            case KeyAction.NextApp: Bring(Tabs.StepApp(1)); break;
            case KeyAction.PreviousApp: Bring(Tabs.StepApp(-1)); break;
            case KeyAction.NextTab: Bring(Tabs.StepTab(1)); break;
            case KeyAction.PreviousTab: Bring(Tabs.StepTab(-1)); break;
            case KeyAction.Home:
                Bring(Tabs.Home());
                if (wasHome) Tabs.Current.Load(config.Apps[0]);     // already there: to the Desk's own first page
                break;
        }
    }

    void Bring(IEngineView view)
    {
        if (!pages.Controls.Contains(view.Control)) pages.Controls.Add(view.Control);
        view.Control.Visible = true;
        view.Control.BringToFront();
        foreach (Control other in pages.Controls) if (other != view.Control) other.Visible = false;
        Text = view.Title;
        view.TakeFocus();
    }

    protected override void OnActivated(EventArgs e) { base.OnActivated(e); Tabs.Current.TakeFocus(); }

    // The same keys while the strip and not a page has the focus.
    protected override bool ProcessCmdKey(ref Message msg, Keys keyData)
    {
        var action = KeyRouter.Route((int)(keyData & Keys.KeyCode), keyData.HasFlag(Keys.Control), keyData.HasFlag(Keys.Alt), keyData.HasFlag(Keys.Shift));
        if (action is KeyAction.Default or KeyAction.PageOnly) return base.ProcessCmdKey(ref msg, keyData);
        Do(action);
        return true;
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing) foreach (var v in Tabs.All.ToList()) v.Dispose();
        base.Dispose(disposing);
    }

    internal sealed class MinimiseButton : Control
    {
        public static readonly Color Plain = Color.FromArgb(240, 240, 240);
        readonly Action press;
        bool over;
        public MinimiseButton(Action press) { this.press = press; DoubleBuffered = true; TabStop = false; SetStyle(ControlStyles.Selectable, false); }
        protected override void OnClick(EventArgs e) => press();
        protected override void OnMouseEnter(EventArgs e) { over = true; Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { over = false; Invalidate(); }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.Clear(over ? Color.FromArgb(215, 215, 215) : Plain);
            using var pen = new Pen(Color.FromArgb(40, 40, 40), Math.Max(1, Height / 14f));
            float w = Height * 0.5f, y = Height * 0.55f;
            e.Graphics.DrawLine(pen, (Width - w) / 2, y, (Width + w) / 2, y);
        }
    }
}
