"""The Windows calls the checks need, by ctypes: processes and what each may do, windows, keys."""
import ctypes
import ctypes.wintypes as w
import subprocess
from ctypes import byref, c_void_p, sizeof

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll")


class Entry(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", c_void_p), ("module", w.DWORD),
                ("threads", w.DWORD), ("parent", w.DWORD), ("base", w.LONG), ("flags", w.DWORD), ("name", w.WCHAR * 260)]


kernel32.OpenProcess.restype = w.HANDLE
kernel32.CloseHandle.argtypes = [w.HANDLE]
kernel32.CreateToolhelp32Snapshot.restype = w.HANDLE
kernel32.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
kernel32.Process32FirstW.argtypes = kernel32.Process32NextW.argtypes = [w.HANDLE, ctypes.POINTER(Entry)]
advapi32.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
advapi32.GetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, c_void_p, w.DWORD, ctypes.POINTER(w.DWORD)]
advapi32.GetSidSubAuthority.restype = ctypes.POINTER(w.DWORD)
advapi32.GetSidSubAuthority.argtypes = [c_void_p, w.DWORD]
advapi32.GetSidSubAuthorityCount.restype = ctypes.POINTER(ctypes.c_ubyte)
advapi32.GetSidSubAuthorityCount.argtypes = [c_void_p]
ntdll.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, c_void_p, w.ULONG, c_void_p]


def processes():
    """{pid: (parent pid, program name)}"""
    snapshot, entry, found = kernel32.CreateToolhelp32Snapshot(2, 0), Entry(size=sizeof(Entry)), {}
    more = kernel32.Process32FirstW(snapshot, byref(entry))
    while more:
        found[entry.pid] = (entry.parent, entry.name)
        more = kernel32.Process32NextW(snapshot, byref(entry))
    kernel32.CloseHandle(snapshot)
    return found


def tree(pid):
    """This process and all below it."""
    everyone, ids = processes(), [pid]
    for parent in ids:
        ids += [p for p, (up, _) in everyone.items() if up == parent and p not in ids]
    return [p for p in ids if p in everyone]


def command_line(pid):
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    buffer = ctypes.create_string_buffer(65536)
    ok = ntdll.NtQueryInformationProcess(handle, 60, buffer, sizeof(buffer), None) == 0
    kernel32.CloseHandle(handle)
    if not ok:
        return ""
    length = ctypes.cast(buffer, ctypes.POINTER(w.USHORT))[0]
    return ctypes.wstring_at(ctypes.cast(buffer, ctypes.POINTER(c_void_p))[1], length // 2)


def rights(pid):
    """What the process may do: {integrity, restricting, privileges}, or None."""
    handle, tok = kernel32.OpenProcess(0x1000, False, pid), w.HANDLE()
    if not handle:
        return None
    ok = advapi32.OpenProcessToken(handle, 8, byref(tok))
    kernel32.CloseHandle(handle)
    if not ok:
        return None

    def info(number):
        size = w.DWORD()
        advapi32.GetTokenInformation(tok, number, None, 0, byref(size))
        buffer = ctypes.create_string_buffer(max(size.value, 8))
        return buffer if advapi32.GetTokenInformation(tok, number, buffer, len(buffer), byref(size)) else None

    def count(number):
        found = info(number)
        return ctypes.cast(found, ctypes.POINTER(w.DWORD))[0] if found else 0

    level = info(25)
    sid = ctypes.cast(level, ctypes.POINTER(c_void_p))[0]
    rid = advapi32.GetSidSubAuthority(sid, advapi32.GetSidSubAuthorityCount(sid)[0] - 1)[0]
    result = {"integrity": hex(rid), "restricting": count(11), "privileges": count(3)}
    kernel32.CloseHandle(tok)
    return result


def kind(pid):
    for part in command_line(pid).split():
        if part.startswith("--type="):
            return part[7:]
    return "browser"


# ---- windows, keys, mouse ----
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.SetProcessDpiAwarenessContext.argtypes = [c_void_p]
user32.SetProcessDpiAwarenessContext(c_void_p(-4))  # one of our pixels is one of the screen
ENUM = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
user32.EnumWindows.argtypes = [ENUM, w.LPARAM]
user32.EnumChildWindows.argtypes = [w.HWND, ENUM, w.LPARAM]
user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
user32.GetClassNameW.argtypes = user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
user32.IsWindowVisible.argtypes = user32.IsIconic.argtypes = [w.HWND]
user32.GetForegroundWindow.restype = user32.GetWindow.restype = w.HWND
user32.GetWindow.argtypes = [w.HWND, w.UINT]
user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
user32.PostMessageW.argtypes = user32.SendMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
user32.SendMessageW.restype = w.LPARAM


class Key(ctypes.Structure):
    _fields_ = [("code", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", c_void_p)]


class Mouse(ctypes.Structure):
    _fields_ = [("x", w.LONG), ("y", w.LONG), ("data", w.DWORD), ("flags", w.DWORD), ("time", w.DWORD), ("extra", c_void_p)]


class Either(ctypes.Union):
    _fields_ = [("key", Key), ("mouse", Mouse)]


class Input(ctypes.Structure):
    _fields_ = [("kind", w.DWORD), ("is_", Either)]


CODES = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "ctrl": 0x11, "alt": 0x12, "shift": 0x10, "tab": 9, "pageup": 0x21, "pagedown": 0x22, "home": 0x24, "enter": 13, "escape": 27, "f4": 0x73, "f5": 0x74, "space": 0x20, "grave": 0xC0, "place": 0xDC, "plus": 0xBB, "minus": 0xBD, "slash": 0xBF, "semicolon": 0xBA, "delete": 0x2E, "f11": 0x7A, "f12": 0x7B}


def text_of(window):
    b = ctypes.create_unicode_buffer(500)
    user32.GetWindowTextW(window, b, 500)
    return b.value


def class_of(window):
    b = ctypes.create_unicode_buffer(200)
    user32.GetClassNameW(window, b, 200)
    return b.value


def owner_pid(window):
    pid = w.DWORD()
    user32.GetWindowThreadProcessId(window, byref(pid))
    return pid.value


def windows(pid=None, visible=True, below=None):
    found = []

    def one(h, _):
        if (pid is None or owner_pid(h) == pid) and (not visible or user32.IsWindowVisible(h)):
            found.append(h)
        return True
    if below:
        user32.EnumChildWindows(below, ENUM(one), 0)
    else:
        user32.EnumWindows(ENUM(one), 0)
    return found


def rect(window):
    r = w.RECT()
    user32.GetWindowRect(window, byref(r))
    return r.left, r.top, r.right, r.bottom


def root_at(x, y):
    """The window of its own that is seen at this point."""
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [w.POINT], w.HWND
    user32.GetAncestor.argtypes, user32.GetAncestor.restype = [w.HWND, w.UINT], w.HWND
    return user32.GetAncestor(user32.WindowFromPoint(w.POINT(int(x), int(y))), 2)


def place(window, after, left, top, width, height, how):
    """after: -1 above everything, -2 no longer so. Without the types Windows gets half of that number and moves nothing."""
    user32.SetWindowPos.argtypes = [c_void_p, c_void_p, *[ctypes.c_int] * 4, w.UINT]
    return bool(user32.SetWindowPos(window, c_void_p(after), left, top, width, height, how))


def _send(*inputs):
    block = (Input * len(inputs))(*inputs)
    if user32.SendInput(len(inputs), block, sizeof(Input)) != len(inputs):
        raise ctypes.WinError(ctypes.get_last_error())


def press(combo):
    """'ctrl+tab': pressed and released like a hand does it."""
    codes = [CODES.get(k) or ord(k.upper()) for k in combo.split("+")]
    for flags, order in ((0, codes), (2, codes[::-1])):
        for code in order:
            extended = 1 if code in (0x21, 0x22, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E) else 0
            scan = 0x29 if code == CODES["place"] else user32.MapVirtualKeyW(code, 0)      # "place": the key above Tab with another sign, as in Germany
            _send(Input(1, Either(key=Key(code, scan, flags | extended, 0, None))))
            kernel32.Sleep(40)


def private_bytes(pid):
    """Memory that only this process uses."""
    class Counters(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("faults", w.DWORD)] + [(f"n{i}", ctypes.c_size_t) for i in range(9)]
    c, process = Counters(sizeof(Counters)), kernel32.OpenProcess(0x1000, False, pid)
    kernel32.K32GetProcessMemoryInfo(c_void_p(process), byref(c), sizeof(c))
    kernel32.CloseHandle(process)
    return c.n8


def move_clock(seconds):
    """The build machine's clock, forward or back."""
    now = ctypes.c_ulonglong()
    kernel32.GetSystemTimeAsFileTime(byref(now))
    then, parts = ctypes.c_ulonglong(now.value + seconds * 10_000_000), (w.WORD * 8)()
    return bool(kernel32.FileTimeToSystemTime(byref(then), parts) and kernel32.SetSystemTime(parts))


def answers(window, seconds=5):
    """Whether the window's thread still takes messages."""
    result = ctypes.c_size_t()
    return bool(user32.SendMessageTimeoutW(ctypes.c_void_p(window), 0, 0, 0, 2, seconds * 1000, ctypes.byref(result)))


def click(x, y, button=2):
    """button: 2 left, 8 right, 32 middle."""
    user32.SetCursorPos(int(x), int(y))
    kernel32.Sleep(80)
    _send(Input(0, Either(mouse=Mouse(0, 0, 0, button, 0, None))))
    kernel32.Sleep(40)
    _send(Input(0, Either(mouse=Mouse(0, 0, 0, button * 2, 0, None))))


def mouse(down):
    """The left button at the place where the pointer is, held or let go."""
    _send(Input(0, Either(mouse=Mouse(0, 0, 0, 2 if down else 4, 0, None))))
    kernel32.Sleep(40)


def pixel(x, y):
    """What the screen shows at one place, as (r, g, b)."""
    gdi = ctypes.windll.gdi32
    user32.GetDC.argtypes, user32.GetDC.restype, user32.ReleaseDC.argtypes = [c_void_p], c_void_p, [c_void_p, c_void_p]
    gdi.GetPixel.argtypes, gdi.GetPixel.restype = [c_void_p, ctypes.c_int, ctypes.c_int], w.DWORD
    dc = user32.GetDC(None)
    colour = gdi.GetPixel(dc, x, y)
    user32.ReleaseDC(None, dc)
    return colour & 255, colour >> 8 & 255, colour >> 16 & 255


def wheel(x, y, by):
    user32.SetCursorPos(int(x), int(y))
    kernel32.Sleep(80)
    _send(Input(0, Either(mouse=Mouse(0, 0, by & 0xFFFFFFFF, 0x800, 0, None))))


def style(window):
    """(its owner, its extended style)"""
    user32.GetWindow.argtypes, user32.GetWindow.restype = [c_void_p, w.UINT], c_void_p
    user32.GetWindowLongW.argtypes = [c_void_p, ctypes.c_int]
    return user32.GetWindow(window, 4), user32.GetWindowLongW(window, -20) & 0xFFFFFFFF


def under(x, y):
    """What a screen reader finds at this place: (kind, name)."""
    out = _powershell(f"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, WindowsBase
$e = [Windows.Automation.AutomationElement]::FromPoint((New-Object Windows.Point {int(x)}, {int(y)}))
"$($e.Current.ControlType.ProgrammaticName)|$($e.Current.Name)" """)
    return tuple(out.strip().removeprefix("ControlType.").split("|", 1))


def locked():
    """Whether Windows is locked: the desktop that has the keyboard is not ours then."""
    user32.OpenInputDesktop.restype = c_void_p
    user32.CloseDesktop.argtypes = [c_void_p]
    desktop, name, need = user32.OpenInputDesktop(0, False, 1), ctypes.create_unicode_buffer(100), w.DWORD()
    if not desktop:
        return True
    user32.GetUserObjectInformationW.argtypes = [c_void_p, ctypes.c_int, c_void_p, w.DWORD, c_void_p]
    user32.GetUserObjectInformationW(desktop, 2, name, sizeof(name), byref(need))
    user32.CloseDesktop(desktop)
    return name.value.lower() != "default"


def hold(name, down):
    code = CODES[name]
    _send(Input(1, Either(key=Key(code, user32.MapVirtualKeyW(code, 0), 0 if down else 2, 0, None))))
    kernel32.Sleep(60)


def alt_click(x, y):
    """The engine's own way to download a link straight away."""
    alt = lambda flags: _send(Input(1, Either(key=Key(0x12, user32.MapVirtualKeyW(0x12, 0), flags, 0, None))))
    alt(0)
    kernel32.Sleep(60)
    click(x, y)
    kernel32.Sleep(60)
    alt(2)


def _powershell(script):
    try:
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        print("  powershell: no answer", flush=True)
        return ""
    if done.returncode:
        print("  powershell:", done.stderr.strip()[:500], flush=True)
    return done.stdout


def named(window, name):
    """What a screen reader finds under this exact name: [(kind, x, y)], the middle of each, from top to bottom."""
    out = _powershell(f"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]{window})
$is = New-Object Windows.Automation.PropertyCondition([Windows.Automation.AutomationElement]::NameProperty, '{name.replace(chr(39), chr(39) * 2)}')
foreach ($e in $root.FindAll([Windows.Automation.TreeScope]::Descendants, $is)) {{
  $r = $e.Current.BoundingRectangle
  if (-not $r.IsEmpty) {{ "$($e.Current.ControlType.ProgrammaticName) $([int]($r.X + $r.Width / 2)) $([int]($r.Y + $r.Height / 2))" }} }}""")
    found = [line.split() for line in out.splitlines() if line.strip()]
    return sorted(((k.removeprefix("ControlType."), int(x), int(y)) for k, x, y in found), key=lambda f: f[2])


def names(window):
    """Everything in a window that has a name for a screen reader."""
    out = _powershell(f"""
Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes
$root = [Windows.Automation.AutomationElement]::FromHandle([IntPtr]{window})
foreach ($e in $root.FindAll([Windows.Automation.TreeScope]::Descendants, [Windows.Automation.Condition]::TrueCondition)) {{ if ($e.Current.Name) {{ "$($e.Current.ControlType.ProgrammaticName): $($e.Current.Name)" }} }}""")
    return [line.removeprefix("ControlType.") for line in out.splitlines()]


def seen(window, x, y):
    """What other programs get to see at this place of the screen, as "r,g,b": copied from the screen, asked of the window (as the node's help view does,
    integrations/desktop-client/node/support/capture_windows.go), and from the small live picture that the taskbar and Alt+Tab are made of."""
    out = _powershell(f"""
Add-Type -AssemblyName System.Drawing, System.Windows.Forms
Add-Type -TypeDefinition @'
using System; using System.Runtime.InteropServices;
public struct R {{ public int l, t, r, b; }}
[StructLayout(LayoutKind.Sequential)] public struct P {{ public uint flags; public R to, from; public byte opacity; public int visible, client; }}
public static class W {{
  [DllImport("user32.dll")] public static extern bool PrintWindow(IntPtr w, IntPtr dc, uint flags);
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr w, out R r);
  [DllImport("user32.dll")] public static extern bool GetWindowDisplayAffinity(IntPtr w, out uint a);
  [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
  [DllImport("dwmapi.dll")] public static extern int DwmRegisterThumbnail(IntPtr to, IntPtr from, out IntPtr id);
  [DllImport("dwmapi.dll")] public static extern int DwmUpdateThumbnailProperties(IntPtr id, ref P p);
}}
'@
[void][W]::SetProcessDPIAware()
$w = [IntPtr]{window}; $r = New-Object R; [void][W]::GetWindowRect($w, [ref]$r); $a = [uint32]0; [void][W]::GetWindowDisplayAffinity($w, [ref]$a)
function At($b, $x, $y) {{ $c = $b.GetPixel($x, $y); "$($c.R),$($c.G),$($c.B)" }}
$b = New-Object Drawing.Bitmap 1, 1; $g = [Drawing.Graphics]::FromImage($b); $g.CopyFromScreen({x}, {y}, 0, 0, $b.Size); "screen $(At $b 0 0)"
$b = New-Object Drawing.Bitmap ($r.r - $r.l), ($r.b - $r.t); $g = [Drawing.Graphics]::FromImage($b); $dc = $g.GetHdc(); $ok = [W]::PrintWindow($w, $dc, 2); $g.ReleaseHdc($dc)
"window $(At $b ({x} - $r.l) ({y} - $r.t))"
$f = New-Object Windows.Forms.Form; $f.FormBorderStyle = 'None'; $f.StartPosition = 'Manual'; $f.TopMost = $true; $f.ShowInTaskbar = $false; $f.BackColor = 'Red'; $f.SetBounds(0, 0, 320, 240); $f.Show()
$id = [IntPtr]::Zero; $h = [W]::DwmRegisterThumbnail($f.Handle, $w, [ref]$id)
$p = New-Object P; $p.flags = 9; $to = New-Object R; $to.r = 320; $to.b = 240; $p.to = $to; $p.visible = 1; $h2 = [W]::DwmUpdateThumbnailProperties($id, [ref]$p)
1..20 | ForEach-Object {{ [Windows.Forms.Application]::DoEvents(); Start-Sleep -Milliseconds 50 }}
$b = New-Object Drawing.Bitmap 320, 240; $g = [Drawing.Graphics]::FromImage($b); $g.CopyFromScreen(0, 0, 0, 0, $b.Size)
"thumbnail $(At $b ([int](({x} - $r.l) * 320 / ($r.r - $r.l))) ([int](({y} - $r.t) * 240 / ($r.b - $r.t))))"
$f.Close(); "affinity $a"; "results $ok,$h,$h2" """)
    return dict(line.split(" ", 1) for line in out.splitlines() if " " in line)


def affinity(window):
    """0: anybody may copy it from the screen; 17: nobody gets a picture of it."""
    value = ctypes.c_uint32(99)
    user32.GetWindowDisplayAffinity(ctypes.c_void_p(window), ctypes.byref(value))
    return value.value


def picture(path):
    _powershell(f"""
Add-Type -AssemblyName System.Drawing
$b = New-Object Drawing.Bitmap({user32.GetSystemMetrics(0)}, {user32.GetSystemMetrics(1)})
[Drawing.Graphics]::FromImage($b).CopyFromScreen(0, 0, 0, 0, $b.Size)
$b.Save('{path}')""")
