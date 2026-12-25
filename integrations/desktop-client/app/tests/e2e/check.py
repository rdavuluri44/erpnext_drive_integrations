"""End-to-end checks with the real wc.exe, its window, keys and mouse. For the build machine only: it trusts a test
certificate, opens windows and uses the mouse.
   check.py <package folder> <build folder> <empty work folder> [part ...]      parts: window, links, files, calls, shares, paused, fix, wait, node (needs
   wc-node.exe and network.exe in the build folder, and a work folder inside the user's local app data); none: all
Where the package has no pages of ours yet, plain ones with the agreed button texts stand in."""
import faulthandler
import json
import os
import pathlib
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import traceback
import winreg

import servers
import win

package, build, work = (pathlib.Path(a).resolve() for a in sys.argv[1:4])
root = work / "installed"
program = root / "versions" / "0.1.0"
log_file = root / "data" / "app.log"
downloads = pathlib.Path.home() / "Downloads"
results, started = [], []
AWAY, TRAY, BALLOON_CLICK = "window: put away", 0x8001, 0x405
CONFIG = {
    "desk": "https://desk.example.com/app", "sites": ["https://app.example.com", "https://chat.example.com"], "chat_site": "https://chat.example.com", "call_server": "100.64.0.9:3478", "control_url": "https://net.example.com",
    "sign_in_site": "https://sso.example.com",
    "approval_url": "https://desk.example.com/announce",
    "hosts": ["desk.example.com:443=100.64.0.1:443", "app.example.com:443=100.64.0.1:443", "sso.example.com:443=100.64.0.1:443", "chat.example.com:443=100.64.0.1:443"], "product": "WcCheck", "name": "WC check"}
BUTTONS = {"not-set-up": [("close", "Close")], "paused": [("close", "Close")], "too-old": [("update_now", "Update now")], "unsaved": [("keep_working", "Keep working"), ("close_anyway", "Close anyway")],
           "support-ask": [("allow", "Allow"), ("decline", "Decline")], "support-bar": [("end_support", "End now")],
           "start": [], "approval": [], "offline": [], "signin-failed": [("sign_in", "Sign in again")], "no-bluetooth": [],
           "download": [("open_file", "Open"), ("show_file", "Show in folder")]}


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail != "" and not ok else ""), flush=True)
    return ok


def until(test, seconds=20):
    end = time.monotonic() + seconds
    while True:
        if value := test():
            return value
        if time.monotonic() > end:
            return None
        time.sleep(0.2)


def log():
    return log_file.read_text("utf-8", "replace") if log_file.exists() else ""


def logged(text, since=0, seconds=20):
    return until(lambda: text in log()[since:], seconds)


# What somebody left in the person's environment. The program must not take it: checked at the end.
LEFT = {"SSLKEYLOGFILE": str(work / "keys.txt"), "CHROME_LOG_FILE": str(work / "engine-log.txt")}


class Wc:
    def __init__(self, *args):
        self.process = subprocess.Popen([program / "wc.exe", *args], env={**os.environ, **LEFT, "WC_CHECK_PORT": str(node.control.getsockname()[1])})
        started.append(self.process)
        self.window = until(lambda: next((h for h in win.windows(self.process.pid) if win.class_of(h) == "wc-window"), None), 40)

    def away(self):
        return bool(win.user32.IsIconic(self.window))

    def named(self, name):
        """In our window and in the bar, which is a window of its own."""
        others = [h for h in win.windows(self.process.pid) if h != self.window and win.class_of(h) == "wc-view"]
        return win.named(self.window, name) + [f for h in others for f in win.named(h, name)]

    def press_button(self, name):
        """Clicks a button of our page with the mouse; the strip's own Close is not one of them."""
        found = until(lambda: self.process.poll() is not None or [f for f in self.named(name) if f[0] == "Button" and f[2] > 22], 30)
        if found is None or found is True:
            return False
        win.click(*found[-1][1:])
        return True

    def ended(self, seconds=15):
        try:
            return self.process.wait(seconds)
        except subprocess.TimeoutExpired:
            return None

    def quit_from_tray(self):
        win.user32.PostMessageW(self.window, TRAY, 0, 0x7B)
        until(lambda: [h for h in win.windows() if win.class_of(h) == "#32768"], 5)
        time.sleep(0.5)
        win.press("q")


def desk(js, seconds=20):
    return sites.run("desk", js, seconds)


def picture(name):
    win.picture(work / "pictures" / (name + ".png"))


def lay_out():
    check("the package has no switch of the checks", not any(s in (package / "wc.dll").read_bytes() for s in (b"fake-device", "WC_PAUSE_WAIT".encode("utf-16-le"), "WC_TOGETHER".encode("utf-16-le"), "WC_HOLD_CHAT".encode("utf-16-le"))))
    shutil.copytree(package, program)
    shutil.copy(build / "node-standin.exe", program / "wc-node.exe")
    (work / "pictures").mkdir()
    if (program / "pages" / "start.html").exists():
        return
    (program / "pages").mkdir(exist_ok=True)
    for page, acts in BUTTONS.items():
        body = "".join(f"<button style='font-size:12px;margin:2px' data-act={a}>{t}</button>" for a, t in acts)
        (program / "pages" / f"{page}.html").write_text(f"<!doctype html><title>{page}</title><body style='margin:4px'>{body}<pre id=s></pre><script src=stand-in.js></script>", "utf-8")
    (program / "pages" / "stand-in.js").write_text(
        "const show = (s) => { document.getElementById('s').textContent = JSON.stringify(s); };\n"
        "Promise.resolve(wcPage.state()).then(show); wcPage.on('state', show);\n"
        "for (const b of document.querySelectorAll('button')) b.onclick = () => wcPage.act(b.dataset.act);\n", "utf-8")


# ---- 1: no settings ----

def not_set_up():
    wc = Wc()
    check("without settings: the page that says so", logged("page: not-set-up"), log()[-300:])
    time.sleep(2)
    picture("1-not-set-up")
    check("its Close ends the program", wc.press_button("Close") and wc.ended() == 0, wc.process.poll())


# ---- 2: a day's work ----

def first_start():
    wc = Wc()
    check("the window comes up", wc.window)
    hello = until(lambda: node.said("config"), 30)
    check("the node gets the call server and a password of its own for calls", hello and hello[0]["call_server"] == CONFIG["call_server"] and len(hello[0]["call_password"]) >= 32
          and hello[0]["call_password"] not in (hello[0]["proxy_password"], hello[0]["helper_token"]))
    check("the node gets its settings and long secrets", hello and len(hello[0]["proxy_password"]) >= 32 and len(hello[0]["helper_token"]) >= 32 and hello[0]["hosts"] == CONFIG["hosts"])
    check("the start page is in front", logged("page: start"))
    check("no secret on a command line", not any(s in win.command_line(p) for s in (node.password, node.token, node.call_password) for p in win.tree(wc.process.pid)))
    node.say(t="state", state="needs_approval", code="AB12-CD34")
    check("the approval page", logged("page: approval"))
    check("with the code", until(lambda: win.named(wc.window, "AB12-CD34"), 15))
    time.sleep(2)
    picture("2-approval")
    check("nothing was loaded before the approval", not node.asked, node.asked)
    node.up()
    check("the Desk loads through the node", until(lambda: "desk" in sites.jobs, 40), log()[-600:])
    check("the title is the page's", until(lambda: win.text_of(wc.window) == "Desk"), win.text_of(wc.window))
    check("the proxy's password was right the first time", node.asked and not node.wrong, (node.asked, node.wrong))
    left, top, right, bottom = win.rect(wc.window)
    check("full screen", (left, top, right, bottom) == (0, 0, win.user32.GetSystemMetrics(0), win.user32.GetSystemMetrics(1)), (left, top, right, bottom))
    check("one window, on the taskbar and in Alt+Tab", win.user32.GetWindowLongW(wc.window, -20) & 0x40000 and not win.user32.GetWindowLongW(wc.window, -20) & 0x80)
    button = [h for h in win.windows(below=wc.window) if win.class_of(h) == "Button"]
    said = [(win.role(h), win.rect(h)[3] <= 22) for h in button]
    check("the strip's one button is a button called Close, for a screen reader", said == [(("43", "Close"), True)], (said, win.named(wc.window, "Close")))
    ours = {p: win.kind(p) for p in win.tree(wc.process.pid)}
    pages = [win.rights(p) for p, k in ours.items() if k == "renderer"]
    check("every page process is sandboxed", pages and all(r and r["integrity"] == "0x0" and r["restricting"] for r in pages), pages)
    picture("3-desk")
    return wc


def bridge(wc):
    check("the Desk has its bridge", desk("[desktopClient.version, Object.isFrozen(desktopClient), Object.keys(desktopClient).sort().join()]") ==
          ["v0.1.0", True, "can,helper,keepOffline,lock,notify,on,restartForUpdate,signedOut,unsaved,version"], desk("Object.keys(desktopClient).join()"))
    desk("try { window.desktopClient = 1 } catch (e) {} try { delete window.desktopClient } catch (e) {} 0")
    check("what the app can do is told, and cannot be changed", desk("[desktopClient.can, Object.isFrozen(desktopClient.can)]") == [["lock", "keys-1225"], True], desk("desktopClient.can"))
    check("a page cannot replace it", desk("typeof desktopClient") == "object")
    check("the helper's address and token", desk("desktopClient.helper()") == {"base": f"http://127.0.0.1:{node.helper.server_port}", "token": node.token})
    # Whether a phone can be used depends on Bluetooth, which this machine has not: that is checked by hand.
    check("passkeys are offered by the engine", desk("PublicKeyCredential.getClientCapabilities().then((c) => typeof c.hybridTransport)") == "boolean")
    check("Keyboard Lock itself says no", str(desk("navigator.keyboard.lock().then(() => 'locked', (e) => 'refused ' + e.name)")).startswith("refused"))
    check("the Desk reaches the helper", desk("fetch(desktopClient.helper().base + '/ping', {headers: {'X-Thinclient-Web-Token': desktopClient.helper().token}}).then((r) => r.status)") == 200)
    check("a frame has no bridge", sites.run("frame", "typeof window.desktopClient + typeof window.wcPage") == "undefinedundefined")
    for who in ("desk", "frame"):
        got = sites.run(who, "[!!document.pictureInPictureEnabled, 'documentPictureInPicture' in window]")
        check(f"{who}: no small window of a page's own", got == [False, False], got)
    check("Keyboard Lock is refused", desk("navigator.permissions.query({name: 'keyboard-lock'}).then((p) => p.state)") == "denied", desk("navigator.permissions.query({name: 'keyboard-lock'}).then((p) => p.state)"))
    for name, ask in (("camera", "{video: true}"), ("microphone", "{audio: true}"), ("both", "{video: true, audio: true}")):
        got = desk("navigator.mediaDevices.getUserMedia(%s).then(() => 'given', (e) => 'no: ' + e.name)" % ask)
        check(f"{name}: not given", str(got).startswith("no: "), got)
    # This machine has neither, so the engine's own answer counts: refused, not "ask".
    for name in ("camera", "microphone"):
        got = desk("navigator.permissions.query({name: '%s'}).then((p) => p.state)" % name)
        check(f"{name}: refused by the engine", got == "denied", got)


def strip(wc):
    """Where the Desk begins; the strip about a download is an area too, at the bottom."""
    return min(win.rect(h)[1] for h in win.windows(below=wc.window) if win.class_of(h) == "wc-view")


DESK_KEYS = {"ctrl+tab": "tab-next", "ctrl+shift+tab": "tab-previous", "ctrl+grave": "app-next", "ctrl+shift+grave": "app-previous", "ctrl+place": "app-next",
             "alt+space": "commands", "alt+home": "home"}
NOTHING = ("alt+f4", "f5", "ctrl+r", "ctrl+f5", "shift+f5", "ctrl+shift+r", "ctrl+n")


def words():
    return desk("got.filter((g) => g[0] === 'key').map((g) => g[1])")


def loads():
    return {who: sites.loads.get(who) for who in ("desk", "frame")}


def keys(wc):
    top = strip(wc)
    before = loads()

    def typed(combo):
        """What the Desk is told, and what each page gets beside Ctrl, Alt and Shift themselves."""
        desk("got.length = 0; keys.length = 0; 0")
        sites.run("frame", "keys.length = 0")
        win.press(combo)
        time.sleep(0.4)
        bare = lambda all_: [k for k in all_ if not k.startswith("up ") and k.split("+")[-1] not in ("control", "alt", "shift")]
        return words(), bare(desk("keys")), bare(sites.run("frame", "keys"))
    for where, x, y in (("the Desk", 700, 500), ("an app's frame", 220, 350)):
        win.click(x, top + y)
        check(f"{where}: the window has the keyboard", until(lambda: win.user32.GetForegroundWindow() == wc.window, 5))
        for combo, word in DESK_KEYS.items():
            got = typed(combo)
            check(f"{where}: {combo} is {word}, once, and no page gets the key", got == ([word], [], []), got)
        menu = [h for h in win.windows() if win.class_of(h) == "#32768"]
        check(f"{where}: Alt+Space opens no menu of the window", not menu)
        got = typed("ctrl+tab+tab")
        check(f"{where}: held down it goes on", got[0] == ["tab-next", "tab-next"], got)
        got = typed("alt+space+space")
        check(f"{where}: the command box comes once, however long", got[0] == ["commands"], got)
        for combo in NOTHING:
            got = typed(combo)
            check(f"{where}: {combo} does nothing", got == ([], [], []) and not wc.away(), (got, wc.away()))
        time.sleep(1)
        check(f"{where}: nothing loaded again, no window more, none away", loads() == before and len(win.windows(wc.process.pid)) == 1 and not wc.away(), (before, loads()))
        for combo in ("ctrl+pagedown", "ctrl+pageup", "alt+pagedown", "alt+pageup", "ctrl+t", "ctrl+w", "ctrl+s", "ctrl+c", "a"):
            got = typed(combo)
            mine, other = (got[1], got[2]) if where == "the Desk" else (got[2], got[1])
            check(f"{where}: {combo} reaches that page once, and only it", mine == [combo] and not other and not got[0], got)
    win.click(700, top + 500)
    for combo in ("ctrl+h", "ctrl+j", "ctrl+l", "ctrl+u", "ctrl+o", "ctrl+shift+n", "ctrl+shift+i", "f11", "f12"):
        got = typed(combo)
        check(f"{combo} reaches the Desk's page once", got[1] == [combo], got)
    check("nothing of the browser opened", len(win.windows(wc.process.pid)) == 1, [win.class_of(h) for h in win.windows(wc.process.pid)])
    win.click(700, top + 500, 8)
    time.sleep(1.5)
    menu = [n for h in win.windows(wc.process.pid) for n in win.names(h) if n.startswith("MenuItem")]
    picture("3-menu")
    check("the menu of the right mouse button has no Reload", any("Print" in n for n in menu) and not any("Reload" in n for n in menu), menu)
    win.press("escape")
    time.sleep(0.5)


def held_keys(wc):
    """What is typed right after a key of the Desk's, before the Desk's own part has the keyboard, reaches no page."""
    top = strip(wc)
    desk("""document.body.insertAdjacentHTML('beforeend', '<dialog id=box><input id=find></dialog>'); window.wait = 0; window.busy = 0; window.inputs = 0;
      document.getElementById('find').addEventListener('input', () => window.inputs++);
      desktopClient.on('key', (k) => { if (k !== 'commands') return; const b = document.getElementById('box'); if (b.open) { b.close(); return; }
        const open = () => { document.getElementById('find').value = ''; b.showModal(); document.getElementById('find').focus(); }; if (wait) setTimeout(open, wait); else open(); }); 0""")
    sites.run("frame", "window.pressed = 0; document.querySelector('button').onclick = () => window.pressed++; 0")
    find = lambda: desk("document.getElementById('box').open && document.getElementById('find').value")

    def ready(where):
        time.sleep(1.6)
        desk("document.getElementById('box').close(); keys.length = 0; got.length = 0; 0")
        win.click(*where)
        sites.run("frame", "document.querySelector('button').focus(); keys.length = 0; pressed = 0; 0")
        if where[0] == 220:
            win.click(*where)
            sites.run("frame", "document.querySelector('button').focus(); 0")
        time.sleep(0.3)

    def heard():
        bare = lambda all_: [k for k in all_ if k.split("+")[-1].removeprefix("up ") not in ("control", "alt", "shift")]
        return bare(sites.run("frame", "keys")), sites.run("frame", "pressed"), bare(desk("keys"))
    for name, where in (("an app's frame", (220, top + 350)), ("the Desk's page", (700, top + 500))):
        ready(where)
        desk("wait = 900; 0")
        for key in ("alt+space", "a", "enter", "b", "tab", "escape", "c"):
            win.press(key)
        check(f"{name}: the box waits, and no page hears a key", heard() == ([], 0, []) and find() is False, (heard(), find()))
        check(f"{name}: the box gets the letters in order, nothing else", until(lambda: find() == "abc", 3), find())
        win.press("d")
        time.sleep(0.3)
        check(f"{name}: then it has the keyboard itself", find() == "abcd" and heard()[:2] == ([], 0) and desk("inputs") > 1, (find(), heard()))
        ready(where)
        desk("wait = 0; 0")
        for key in ("alt+space", "x", "y"):
            win.press(key)
        check(f"{name}: at an ordinary speed too", until(lambda: find() == "xy", 3) and heard()[:2] == ([], 0), (find(), heard()))
        win.press("alt+space")      # closes it
        win.press("z")
        # The engine does not give the keyboard back to an app's frame when a dialog closes, with or without a key of ours:
        # the page has it, until it gives it to the frame itself.
        check(f"{name}: closed again, the next key is not held", until(lambda: "z" in heard()[0] + heard()[2], 1) and find() is False, heard())
        if where[0] == 220:
            desk("document.querySelector('iframe').focus(); 0")
            time.sleep(0.3)
            win.press("w")
            check(f"{name}: and it has the keyboard again when the Desk gives it", until(lambda: "w" in heard()[0], 1), heard())
    ready((220, top + 350))
    desk("wait = 60000; 0")
    win.press("alt+space")
    win.press("e")
    win.press("enter")
    check("a box that never comes: nothing meanwhile", heard() == ([], 0, []), heard())
    time.sleep(1.6)
    win.press("f")
    time.sleep(0.3)
    check("and after 1.5 seconds the page has its keys back, without the lost ones", heard()[0] == ["f", "up f"] and not heard()[1], heard())
    # The switcher and its stop for the person's menu: the Desk is busy before it can take the keyboard.
    ready((220, top + 350))
    desk("setTimeout(() => { const end = Date.now() + 900; while (Date.now() < end); document.getElementById('ph-home').focus(); }, 150); 0")
    time.sleep(0.2)
    for key in ("ctrl+place", "enter", "g"):
        win.press(key)
    check("the switcher: no letter and no Enter in the page behind", heard()[:2] == ([], 0), heard())
    check("and the Desk was told once", words() == ["app-next"], words())
    ready((220, top + 350))
    win.press("ctrl+place")
    time.sleep(0.3)
    win.press("h")
    time.sleep(0.3)
    check("where nothing switches, the page has its keys back at once", heard()[0] == ["h", "up h"], heard())
    desk("document.getElementById('box').remove(); 0")


def sites_rule(wc):
    # For 5 seconds after a click or a key the engine counts what a page's script does as the person's: this is without one.
    time.sleep(6)
    at = len(log())
    desk("void setTimeout(() => { location.href = 'https://other.example.com/x?secret=1' })")
    check("another site is blocked in the page", logged("site: blocked in a page, outside", at))
    desk("const f = document.createElement('iframe'); f.src = 'https://other.example.com/f'; document.body.append(f); 0")
    check("in a frame", logged("site: blocked in a frame, outside", at))
    at = len(log())
    desk("const g = document.createElement('iframe'); g.src = 'https://app.example.com/away'; document.body.append(g); 0")
    check("after a redirect", logged("site: blocked in a frame, outside", at))
    desk("document.getElementById('do').onclick = () => { setTimeout(() => window.open('https://other.example.com/p'), 0) }")
    check("the Desk is still there", desk("1 + 1") == 2)
    check("nothing was asked of it", not any(a.startswith("other.") for a in node.asked), node.asked)


def one_window(wc):
    """Every way to a new window or away from the Desk, with work open in the Desk and in an app's frame."""
    top, before = strip(wc), loads()
    for who in ("desk", "frame"):
        sites.run(who, "window.work = 'not saved'; addEventListener('beforeunload', (e) => { e.preventDefault(); e.returnValue = 'x' }); 0")
    places = {"desk": (300, top + 40), "frame": (120, top + 290)}
    sites.run("frame", "document.body.insertAdjacentHTML('beforeend', '<a id=do style=\"position:fixed;left:20px;top:70px;width:180px;height:40px;background:#ddd\">do</a>'); 0")

    def safe():
        return loads() == before and [sites.run(w, "window.work") for w in ("desk", "frame")] == ["not saved"] * 2 and len(win.windows(wc.process.pid)) == 1

    def go(who, js, button=2, key=None):
        desk("got.length = 0; 0")
        sites.run(who, f"document.getElementById('do').onclick = (e) => {{ {js} }}; 0")
        key and win.hold(key, True)
        win.click(*places[who], button)
        key and win.hold(key, False)
        time.sleep(1.2)
        return [g[1] for g in desk("got") if g[0] == "open-link"]

    def link(who, address, target, **how):
        sites.run(who, f"{{const d = document.getElementById('do'); d.outerHTML = `<a id=do href='{address}' target='{target}' style='${{d.style.cssText}};background:#ddd'>link</a>`}} 0")
        return go(who, "", **how)
    page, room = {"path": "/desk/task/1?a=1#b"}, {"site": "https://chat.example.com", "path": "/room/1"}
    ours, chat = "https://desk.example.com/desk/task/1?a=1#b", "https://chat.example.com/room/1"
    for who in ("desk", "frame"):
        for name, do, want in (("a link to a new window", lambda: link(who, ours, "_blank"), page), ("a link over the whole window", lambda: link(who, ours, "_top"), page),
                                ("a link without a target", lambda: link(who, ours, ""), page), ("Ctrl and a click", lambda: link(who, ours, "", key="ctrl"), page),
                                ("Shift and a click", lambda: link(who, ours, "", key="shift"), page), ("the middle button", lambda: link(who, ours, "", button=32), page),
                                ("another site of ours", lambda: link(who, chat, "_blank"), room), ("another site of ours, over the whole window", lambda: link(who, chat, "_top"), room),
                                ("a script's new window", lambda: go(who, f"e.preventDefault(); window.open('{ours}', 'x', 'width=500,height=300')"), page),
                                ("an old address", lambda: link(who, "https://desk.example.com/app/task/1", "_blank"), {"path": "/desk/task/1"}),
                                ("the Desk with a place in it", lambda: link(who, "https://desk.example.com/app#open:/desk/task/1", "_blank"), {"path": "/desk/task/1"})):
            got = do()
            if not check(f"{who}: {name} opens in the running Desk, and the work stays", got == [want] and safe(), (got, loads() == before, [win.class_of(h) for h in win.windows(wc.process.pid)])):
                picture(f"4-link-{who}")
                return
        if who == "desk":
            # A page's own script leaves only after the engine's question; also then the Desk stays.
            desk(f"got.length = 0; document.getElementById('do').onclick = (e) => {{ e.preventDefault(); location.href = '{ours}' }}; 0")
            win.click(*places[who])
            time.sleep(1.5)
            picture("4-question")
            win.press("enter")
            time.sleep(1.5)
            got = [g[1] for g in desk("got") if g[0] == "open-link"]
            check("a script that leaves the Desk after a click: the work stays, whatever is answered", got == [page] and safe(), got)
        got = link(who, "https://desk.example.com/app?x=1", "_top")
        check(f"{who}: a link to the Desk itself does nothing", got == [] and safe(), (got, before, loads()))
        at = len(log())
        got = link(who, "https://desk.example.com/me", "_blank")
        check(f"{who}: a page the Desk has no place for: no window, no file", got == [] and logged("window: a page the Desk has no place for", at) and safe(), log()[at:])
        at, name = len(log()), "wc-" + secrets.token_hex(4)
        got = link(who, f"https://desk.example.com/api/method/pdf?{name}", "_blank")
        check(f"{who}: a PDF goes to Downloads", until((downloads / f"{name}.pdf").exists) and got == [] and safe(), log()[at:])
        at = len(log())
        link(who, "https://other.example.com/x", "_blank")
        check(f"{who}: another website goes to the person's own browser", logged("site: opened outside", at) and safe(), log()[at:])
        ours_front = lambda: win.owner_pid(win.root_at(*places["frame"])) == wc.process.pid
        until(lambda: not ours_front(), 20)      # the browser comes when it likes, the first time after some seconds
        for _ in range(5):
            back()
            time.sleep(2)
            if ours_front():
                break
    picture("4-one-window")
    for h in win.windows(wc.process.pid):
        print("  window", win.class_of(h), win.text_of(h))

    # What the business system prints from "a new window".
    at = len(log())
    got = go("frame", "e.preventDefault(); window.answer = String(window.open())")
    check("an empty window of another site is refused", sites.run("frame", "window.answer") == "null" and logged("window: a page's own window was refused", at) and safe(), log()[at:])
    go("desk", "e.preventDefault(); window.answer = !!window.open('https://desk.example.com/api/method/pdf?x')")
    check("the business system does not ask for pop-ups", desk("window.answer") is True and safe())
    paper = lambda: until(lambda: [f for f in win.named(wc.window, "Print") if f[0] == "Button"], 30)
    for name, js in (("a page it writes itself", "const p = window.open(); p.document.write('<title>r</title><p>A report</p>'); p.document.close()"),
                     ("its page for paper", "window.open('/printview?doctype=x')")):
        desk(f"document.getElementById('do').onclick = (e) => {{ e.preventDefault(); {js} }}; 0")
        win.click(*places["desk"])
        # Not asked in the page: it stands still while a print from a script is open.
        if not check(f"{name}: the print view comes, and no window", paper() and len(win.windows(wc.process.pid)) == 1):
            picture("4-no-print")
            continue
        time.sleep(1)
        picture("4-print-" + name.split()[-1])
        win.press("escape")
        check(f"{name}: and goes again, once", until(lambda: not win.named(wc.window, "Cancel"), 10) and time.sleep(2) is None and not win.named(wc.window, "Cancel"))
    check("the Desk still answers, with its work", desk("1 + 1") == 2 and safe())


def ends_in_print(wc):
    """Work that is not saved, in the Desk and in a frame, and the print window: Windows shuts down all the same."""
    win.click(220, strip(wc) + 350)
    win.press("ctrl+p")
    check("the print window is open when Windows shuts down", until(lambda: [f for f in win.named(wc.window, "Cancel") if f[0] == "Button"], 40))


def elsewhere(wc):
    """The window leaves the Desk without a click, as after a session that ended."""
    top = strip(wc)
    load = sites.loads.get("desk")
    time.sleep(6)
    desk("setTimeout(() => location.reload(), 100); 0")
    win.press("escape")
    if until(lambda: sites.loads.get("desk") != load, 5) is None:
        picture("4-reload")
        win.press("enter")      # the engine asks about the page before, which wanted to stay
    check("the Desk may load itself again", until(lambda: sites.loads.get("desk") != load))
    time.sleep(1)
    load = sites.loads.get("desk")
    desk("document.getElementById('do').onclick = () => location.reload(); 0")
    win.click(300, top + 40)
    check("also by the person's click in it", until(lambda: sites.loads.get("desk") != load, 10), log()[-300:])
    time.sleep(6)
    at = len(log())
    desk("location.href = 'https://app.example.com/page'")
    until(lambda: "page" in sites.jobs)
    time.sleep(6)      # Bluetooth is read every 2 seconds
    check("another site in the same window: nothing about Bluetooth", "no-bluetooth" not in log(), log()[at:])
    check("another site in the same window has no bridge", sites.run("page", "typeof window.desktopClient") == "undefined")
    sites.run("page", "setTimeout(() => { location.href = 'https://sso.example.com/signin' }, 100); 0")
    check("the sign-in site without Bluetooth on this PC: the page that says so", logged("page: no-bluetooth", at), log()[at:])
    sites.jobs.pop("desk")
    win.click(700, top + 500)
    win.press("alt+home")
    check("Alt+Home brings the Desk back", until(lambda: "desk" in sites.jobs))


def sign_in_failed(wc):
    at = len(log())
    # The sign-in service sends the person back with a no.
    desk("setTimeout(() => { location.href = '/api/method/frappe.integrations.oauth2_logins.custom/authentik?error=access_denied&state=x' }, 500); 0")
    sites.jobs.pop("desk")
    check("a refused sign-in: the page that says so", logged("page: signin-failed", at), log()[at:])
    check("the log has no query", "access_denied" not in log())
    time.sleep(1.5)
    picture("4-signin-failed")
    check("Sign in again starts it anew", wc.press_button("Sign in again") and until(lambda: "desk" in sites.jobs))


def files(wc):
    name, at = f"wc-{secrets.token_hex(4)}", len(log())
    for _ in range(2):
        desk(f"const a = document.createElement('a'); a.href = 'https://desk.example.com/{name}.csv'; document.body.append(a); a.click(); 0".replace("const a", "var a"))
        time.sleep(2)
    first, second = downloads / f"{name}.csv", downloads / f"{name} (1).csv"
    check("a download lands in Downloads", until(first.exists) and logged("download: saved", at))
    check("the same name twice gives two files", until(second.exists), [p.name for p in downloads.iterdir()][:20])
    try:
        mark = open(f"{first}:Zone.Identifier", encoding="utf-8").read()
    except OSError as e:
        mark = str(e)
    check("with Windows' mark, without the address", "ZoneId=3" in mark and "example" not in mark, mark)
    check("the page is still there", desk("1 + 1") == 2)
    time.sleep(1)
    picture("4-download")
    at = len(log())
    desk(f"a.href = 'https://other.example.com/{name}-x.csv'; a.download = '{name}-x.csv'; a.click(); a.removeAttribute('download'); 0")
    check("a download from another site is blocked", logged("download: blocked, outside", at) or logged("site: blocked in a page, outside", at, 1), log()[at:])
    check("nothing was asked of it, and no file came", not any(downloads.glob(f"{name}-x*")) and not any(a.startswith("other.") for a in node.asked), node.asked)
    link = lambda site: desk(f"a.href = 'https://{site}.example.com/{name}-x.csv'; a.textContent = 'x'; a.style = 'position:fixed;left:200px;top:20px;width:200px;height:40px;z-index:9;background:#ddd'; 0")
    for site in ("other", "desk"):
        at = len(log())
        link(site)
        win.alt_click(300, strip(wc) + 40)
        if site == "other":
            check("the same with the engine's own download of a link", logged("download: blocked, outside", at), log()[at:])
            check("the strip says that it was blocked", until(lambda: win.named(wc.window, "This file was blocked. It is not from one of our sites."), 10))
            picture("4-blocked")
            check("still nothing asked, no file", not any(downloads.glob(f"{name}-x*")) and not any(a.startswith("other.") for a in node.asked), node.asked)
        else:
            check("which works for our own site", until((downloads / f"{name}-x.csv").exists), log()[at:])
    desk("a.style = ''; a.textContent = ''; 0")
    desk(f"a.href = URL.createObjectURL(new Blob(['x'])); a.download = '{name}-b.csv'; a.click(); a.removeAttribute('download'); 0")
    check("a file that the Desk makes itself comes", until((downloads / f"{name}-b.csv").exists))
    time.sleep(1)
    at = len(log())
    check("Show in folder shows it", wc.press_button("Show in folder") and until(lambda: any(win.class_of(h) == "CabinetWClass" for h in win.windows())))
    check("and the strip goes, not the window", until(lambda: not win.named(wc.window, "Show in folder"), 5) and not wc.away())
    for h in win.windows():
        if win.class_of(h) == "CabinetWClass":
            win.user32.PostMessageW(h, 0x10, 0, 0)
    time.sleep(1)
    win.click(500, 10)      # on our strip
    # A kind of file that only this check knows, with a program that notes what it was given.
    opened, note = work / "opened.txt", work / "note.py"
    note.write_text(f"import sys; open({str(opened)!r}, 'w').write(sys.argv[1])", "utf-8")
    for key, value in ((".wctest", "wctest"), (".md", "wctest"), (r"wctest\shell\open\command", f'"{sys.executable}" "{note}" "%1"')):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\{key}") as k:
            winreg.SetValueEx(k, "", 0, winreg.REG_SZ, value)
    desk(f"a.href = 'https://desk.example.com/{name}.wctest'; a.click(); 0")
    third = downloads / f"{name}.wctest"
    check("a second kind of file", until(third.exists) and logged("download: saved", at))
    time.sleep(1.5)
    explorer = lambda: [h for h in win.windows() if win.class_of(h) == "CabinetWClass"]
    check("Open shows a file that may be a program in its folder", wc.press_button("Open") and until(explorer))
    time.sleep(3)
    check("and does not start it", not opened.exists())
    for h in explorer():
        win.user32.PostMessageW(h, 0x10, 0, 0)
    time.sleep(1)
    win.click(500, 10)
    for kind in ("url", "lnk", "library-ms", "theme"):
        at = len(log())
        desk(f"a.href = 'https://desk.example.com/{name}.{kind}'; a.click(); 0")
        check(f"a .{kind}, for which Explorer may ask a server, is blocked", logged("download: blocked, a type that reaches out", at), log()[at:])
        check("and the strip says that it was blocked", until(lambda: win.named(wc.window, "This file was blocked. It is not from one of our sites."), 10))
        time.sleep(1)
        check("no such file", not [p.name for p in downloads.iterdir() if p.name.startswith(name) and (kind in p.name or p.suffix == ".download")])
    at = len(log())
    desk(f"a.href = 'https://desk.example.com/{name}.md'; a.click(); 0")
    third = downloads / f"{name}.md"
    check("a document", until(third.exists) and logged("download: saved", at))
    time.sleep(1.5)
    check("Open opens it in the person's own program", wc.press_button("Open") and until(lambda: opened.exists() and opened.read_text() == str(third)),
          [(win.class_of(h), win.text_of(h)) for h in win.windows()])
    picture("4-opened")
    check("still with Windows' mark", "ZoneId=3" in open(f"{third}:Zone.Identifier", encoding="utf-8").read())
    subprocess.run([program / "wc.exe"], timeout=30)
    time.sleep(1)


def files_and_sign_out(wc):
    """The next person sees nothing of the files of the one before: no strip, no part of a file, and none that comes later."""
    strips = lambda: [h for h in win.windows(below=wc.window) if win.class_of(h) == "wc-view"]
    fetch = "for (const [f, d] of %s) { const a = document.createElement('a'); a.href = 'https://desk.example.com/' + f; if (d) a.download = f; document.body.append(a); a.click(); await new Promise((r) => setTimeout(r, 700)); }"
    ways = {"the Desk's own sign-out": ("desktopClient.signedOut(); 0", True), "a session that ended": ("location.href = '/login'; 0", False)}
    for way, (leave, stays) in ways.items():
        sites.jobs.pop("login", None)
        name, at, load = f"wc-{secrets.token_hex(4)}", len(log()), sites.loads.get("desk")
        desk("setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        until(lambda: sites.loads.get("desk") != load)
        time.sleep(1)
        begun = lambda kind: [p.name for p in downloads.iterdir() if p.name.startswith(name) and kind in p.name]
        desk("(async () => { " + fetch % f"[['{name}-late.csv', 1], ['{name}-slow.csv', 0], ['{name}-done.csv', 0]]" + " })(); 0")
        check(f"{way}: one file is there, with its strip", until((downloads / f"{name}-done.csv").exists) and until(lambda: len(strips()) == 2, 5), begun(""))
        check(f"{way}: one is on its way", bool(begun("slow")) and "download: did not" not in log()[at:], (begun(""), log()[at:]))
        desk(leave)
        check(f"{way}: it stops, the strip goes", logged("download: stopped at the sign-out", at, 5) and until(lambda: len(strips()) == 1, 3), log()[at:])
        check(f"{way}: no unfinished file", until(lambda: not begun("slow"), 3), begun(""))
        if stays:
            desk("(async () => { " + fetch % f"[['{name}-after.csv', 0]]" + " })(); 0")
            time.sleep(1)
            desk("setTimeout(() => { location.href = '/login' }, 100); 0")
        until(lambda: "login" in sites.jobs)
        load = sites.loads.get("desk")
        sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        check(f"{way}: another signs in", until(lambda: sites.loads.get("desk") != load))
        seen = [len(strips()) for _ in range(24) if not time.sleep(0.5)]
        picture("4-next-person")
        check(f"{way}: no strip in their time, and no file but the finished one", set(seen) == {1} and begun("") == [f"{name}-done.csv"], (seen, begun(""), log()[at:]))
        desk("(async () => { " + fetch % f"[['{name}-done.csv', 0], ['{name}-new.csv', 0]]" + " })(); 0")
        check(f"{way}: their own files come, with the strip", until(lambda: begun("new") and (downloads / f"{name}-done (1).csv").exists()) and until(lambda: len(strips()) == 2, 5), (begun(""), log()[at:]))
        wc.press_button("Show in folder")
        time.sleep(2)
        for h in win.windows():
            if win.class_of(h) == "CabinetWClass":
                win.user32.PostMessageW(h, 0x10, 0, 0)
        time.sleep(1)
        win.click(500, 10)


def print_closes(wc):
    """The print window has two ways out, Esc and its own Cancel: Alt+F4 does nothing there. The Desk is then as it was."""
    top, before = strip(wc), loads()
    for who in ("desk", "frame"):
        sites.run(who, "window.work = 'not saved'; 0")
    find = lambda name: [f for f in win.named(wc.window, name) if f[0] == "Button"]
    for where, x, y in (("the Desk", 700, 500), ("an app's frame", 220, 350)):
        for way in ("Esc", "Cancel", "Esc after Alt+F4 and Tab"):
            name = f"print window from {where}, {way}"
            win.click(x, top + y)
            win.press("ctrl+p")
            if not check(f"{name}: it opens", until(lambda: find("Cancel"), 40)):
                return
            time.sleep(2)
            if way == "Cancel":
                win.click(*find("Cancel")[-1][1:])
            else:
                if way != "Esc":
                    win.press("alt+f4")
                    win.press("tab")
                    time.sleep(0.5)
                    check(f"{name}: still open before", find("Cancel"))
                win.press("escape")
            if not check(f"{name}: it closes", until(lambda: not find("Cancel"), 10)):
                picture("5-print-stays")
                return
            check(f"{name}: nothing loaded again, the work is there, the window too", loads() == before and [sites.run(w, "window.work") for w in ("desk", "frame")] == ["not saved"] * 2
                  and len(win.windows(wc.process.pid)) == 1 and not wc.away(), (before, loads()))
            desk("got.length = 0; keys.length = 0; 0")
            sites.run("frame", "keys.length = 0")
            for combo in ("ctrl+tab", "alt+space", "ctrl+grave", "f5", "b"):      # without a click first
                win.press(combo)
                time.sleep(0.3)
            page = {"the Desk": "desk", "an app's frame": "frame"}[where]
            check(f"{name}: the keys work again at once", words() == ["tab-next", "commands", "app-next"] and "b" in sites.run(page, "keys") and loads() == before, (words(), sites.run(page, "keys")))


def printing(wc):
    win.click(700, strip(wc) + 500)
    win.press("ctrl+p")
    # This machine's printer is Windows' own "Microsoft Print to PDF", so the button says Print.
    save = until(lambda: [f for f in win.named(wc.window, "Print") if f[0] == "Button"], 40)
    time.sleep(4)
    picture("5-print")
    if not check("Ctrl+P opens the engine's print window", save):
        win.press("escape")
        return
    before = loads()
    desk("got.length = 0; 0")
    for combo in (*NOTHING, *DESK_KEYS):
        win.press(combo)
        time.sleep(0.3)
    time.sleep(1)
    picture("5-print-after-keys")
    check("the keys that do nothing do nothing there either, and the Desk's neither", loads() == before and words() == [] and not wc.away() and len(win.windows(wc.process.pid)) == 1
          and not [h for h in win.windows() if win.class_of(h) == "#32768"], (before, loads(), words(), wc.away(), [win.class_of(h) for h in win.windows(wc.process.pid)]))
    check("the print window is still there", [f for f in win.named(wc.window, "Print") if f[0] == "Button"])
    target = work / "printed.pdf"
    win.click(*save[0][1:])
    dialog = until(lambda: [h for h in win.windows() if win.class_of(h) == "#32770" and "Print Output" in win.text_of(h)], 30)
    picture("6-print-dialog")
    if check("Windows asks for a place", dialog, [win.text_of(h) for h in win.windows()]):
        time.sleep(1.5)
        picture("6-print-save")
        edit = [h for h in win.windows(below=dialog[0]) if win.class_of(h) == "Edit"]
        text = win.ctypes.create_unicode_buffer(str(target))
        win.user32.SendMessageW(edit[0], 0x0C, 0, win.ctypes.addressof(text))
        win.press("enter")
        check("print to PDF makes a PDF", until(lambda: target.exists() and target.stat().st_size > 500 and target.read_bytes()[:5] == b"%PDF-", 30))


def away_and_back(wc):
    left, top, right, _ = win.rect(wc.window)
    at = len(log())
    desk("desktopClient.notify('mail', 1); got.length = 0; 0")
    win.click(right - 10, top + 8)
    check("Close puts it away", until(wc.away, 5))
    check("with an icon beside the clock", until(lambda: win.tray_icon(wc.window), 5))
    check("no notification for what was seen", "notice:" not in log()[at:])
    check("a print does not cut the Desk off: it is told", until(lambda: ["visible", False] in desk("got")), desk("got"))
    desk("desktopClient.notify('mail', 2); 0")
    check("a new mail gives a notification", logged("notice: mail", at))
    time.sleep(2)
    picture("7-notification")
    win.user32.PostMessageW(wc.window, TRAY, 0, BALLOON_CLICK)
    check("a click on it brings the window", until(lambda: not wc.away(), 5))
    check("and the Desk is told which", until(lambda: ["open", "mail"] in desk("got")), desk("got"))
    check("the icon is gone", until(lambda: not win.tray_icon(wc.window), 5))
    for kind in ("file", "signin"):
        win.user32.PostMessageW(wc.window, 0x10, 0, 0)
        until(wc.away, 5)
        at = len(log())
        desk(f"desktopClient.notify('{kind}', 1); 0")
        check(f"{kind}: a notification", logged(f"notice: {kind}", at))
        time.sleep(2)
        picture(f"7-notification-{kind}")
        win.user32.PostMessageW(wc.window, TRAY, 0, BALLOON_CLICK)
        check(f"{kind}: a click brings the window and tells the Desk", until(lambda: not wc.away(), 5) and until(lambda: ["open", kind] in desk("got")), desk("got"))
    for kind, count in (("signin", 5), ("mail", 9)):
        win.user32.PostMessageW(wc.window, 0x10, 0, 0)
        until(wc.away, 5)
        at = len(log())
        desk(f"desktopClient.notify('{kind}', {count}); setTimeout(() => {{ location.href = 'https://app.example.com/page' }}, 1000); 0")
        check(f"{kind}: a notification, and then the window leaves the Desk", logged(f"notice: {kind}", at) and until(lambda: "page" in sites.jobs))
        time.sleep(2)
        for page in ("desk", "page"):
            sites.jobs.pop(page, None)
        win.user32.PostMessageW(wc.window, TRAY, 0, BALLOON_CLICK)
        check(f"{kind}: a click brings the window and loads the Desk again", until(lambda: not wc.away() and "desk" in sites.jobs), log()[at:])
        check(f"{kind}: without an error", "did not" not in log()[at:] and "refused" not in log()[at:] and until(lambda: win.text_of(wc.window) == "Desk", 5), log()[at:])
    win.click(700, top + 500)
    win.press("alt+f4")
    check("Alt+F4 does not put it away", not until(wc.away, 3))
    win.user32.PostMessageW(wc.window, 0x112, 0xF060, 0)      # Close in the taskbar's menu
    check("the taskbar's Close does", until(wc.away, 5))
    again = subprocess.run([program / "wc.exe", "--autostart"], timeout=30)
    time.sleep(1)
    check("a second autostart changes nothing", again.returncode == 0 and wc.away(), again.returncode)
    again = subprocess.run([program / "wc.exe"], timeout=30)
    check("a second start brings it back", again.returncode == 0 and until(lambda: not wc.away(), 5), again.returncode)
    check("full screen again", win.rect(wc.window)[2:] == (win.user32.GetSystemMetrics(0), win.user32.GetSystemMetrics(1)), win.rect(wc.window))
    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    until(wc.away, 5)
    win.user32.PostMessageW(wc.window, 0x112, 0xF120, 0)      # what the taskbar sends
    check("the taskbar brings it back", until(lambda: not wc.away(), 5))


def node_ends(wc):
    at, starts, old, now = len(log()), node.starts, node.password, len(node.asked)
    desk("desktopClient.keepOffline([{title: 'Leave request', detail: 'Two days'}], []); got.length = 0; 0")
    node.end()
    check("a node that ends is started again, with new secrets", until(lambda: node.starts > starts, 15) and node.password != old)
    check("the last copy is shown", logged("page: offline", at, 15))
    time.sleep(2)
    picture("8-offline")
    check("nothing went to the old port", len(node.asked) == now, node.asked[now:])
    sites.fresh()
    node.up()
    check("and it goes on", until(lambda: ["helper", None] in desk("got") and desk("desktopClient.helper().token") == node.token), desk("got"))


def support(wc):
    at = len(log())
    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    until(wc.away, 5)
    node.say(t="support_ask", id="s1", name="Support person")
    check("support asks", logged("page: support-ask", at))
    check("and that brings the window back", until(lambda: not wc.away(), 5))
    time.sleep(1.5)
    picture("9-support-ask")
    check("with the person's name", until(lambda: win.named(wc.window, "Support person"), 15))
    question_waits()
    node.say(t="support_ask", id="s1", name="Support person")
    time.sleep(3)
    check("Allow goes to the node", wc.press_button("Allow") and until(lambda: {"t": "support_answer", "id": "s1", "allow": True} in node.said("support_answer")), node.said("support_answer"))
    node.say(t="support_started", id="s1", name="Support person")
    check("the bar is there", logged("page: support-bar", at))
    time.sleep(1.5)
    picture("10-support-bar")
    said = lambda: [(m["id"], m["shown"]) for m in node.said("support_bar")]
    check("the node hears that the bar is there, once", said() == [("s1", True)], said())
    bar_above(wc)
    check("and again after the window was put away", until(lambda: said() == [("s1", True)] * 2, 5), said())
    bar = next(h for h in win.windows(wc.process.pid) if win.class_of(h) == "wc-view" and win.rect(h)[3] - win.rect(h)[1] < 100)
    win.user32.ShowWindow(bar, 0)
    check("a bar that goes is told at once", until(lambda: said()[-1] == ("s1", False), 3), said())
    win.user32.ShowWindow(bar, 8)
    check("and when it is back", until(lambda: said()[-1] == ("s1", True), 3), said())
    check("End now goes to the node", wc.press_button("End now") and until(lambda: node.said("support_end")))
    time.sleep(2)
    check("the bar goes, not the window", not wc.away() and not wc.named("End now"))


def question_waits():
    """Allow does nothing in the first second, whatever the mouse is doing; Decline always works."""
    allow, decline = ([f for f in win.named(running.window, n) if f[0] == "Button"][-1][1:] for n in ("Allow", "Decline"))
    answers = lambda who: [m["allow"] for m in node.said("support_answer") if m["id"] == who]
    win.click(*decline)
    check("Decline goes to the node", until(lambda: answers("s1") == [False], 5), node.said("support_answer"))
    node.heard[:] = [m for m in node.heard if m.get("t") != "support_answer"]
    time.sleep(1)
    at = len(log())
    node.say(t="support_ask", id="s2", name="Support person")
    end = time.monotonic() + 15
    while time.monotonic() < end:
        win.click(*allow)
        if "page: support-ask" in log()[at:]:
            end = min(end, time.monotonic() + 0.7)
    check("clicking while the question comes up allows nothing", "page: support-ask" in log()[at:] and answers("s2") == [], (answers("s2"), log()[at:]))
    end = time.monotonic() + 5
    while time.monotonic() < end and not answers("s2"):
        win.click(*decline)
    check("Decline works at once", answers("s2") == [False], answers("s2"))
    time.sleep(1)


def bar_above(wc):
    """Another window of the app over the bar's place does not hide the bar."""
    bar = next((h for h in win.windows(wc.process.pid) if win.class_of(h) == "wc-view" and win.rect(h)[3] - win.rect(h)[1] < 100), None)
    if not check("the bar is a window of ours", bar):
        return
    left, top, right, bottom = win.rect(bar)
    seen = lambda: all(win.root_at(x, (top + bottom) // 2) == bar for x in (left + 40, (left + right) // 2, right - 40))
    check("the bar is in sight", seen())
    before = win.windows(wc.process.pid)
    desk("document.getElementById('do').onclick = () => { const f = document.createElement('input'); f.type = 'file'; f.click() }; 0")
    win.click(300, strip(wc) + 40)
    other = until(lambda: [h for h in win.windows(wc.process.pid) if h not in before], 10)
    if not check("the window to choose a file comes up while support is viewing", other):
        return
    time.sleep(2)
    win.user32.SetWindowPos(other[0], 0, 0, 0, right, bottom + 300, 0x10)
    time.sleep(1)
    a, b, c, d = win.rect(other[0])
    check("it covers the place of the bar", a <= left and b <= top and c >= right and d >= bottom, (win.rect(other[0]), win.rect(bar)))
    check("the bar stays in sight above it", seen())
    picture("10-support-bar-above")
    win.press("escape")
    until(lambda: other[0] not in win.windows(wc.process.pid), 10)
    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    check("put away, the bar goes too", until(wc.away, 5) and not win.user32.IsWindowVisible(bar))
    back()
    check("and comes back with the window", until(lambda: win.user32.IsWindowVisible(bar) and seen(), 5))


def update_ready(wc):
    (root / "update-ready.json").write_text('{"version":"0.2.0"}')
    # Read at start and every 15 minutes: the next start sees it.


def outside_link(wc):
    at = len(log())
    desk("document.getElementById('do').outerHTML = '<a id=do href=https://other.example.com/out target=_blank style=\"position:fixed;left:200px;top:20px;width:200px;height:40px;background:#ddd\">out</a>'; 0")
    back()
    under = win.owner_pid(win.root_at(300, strip(wc) + 40))
    win.click(300, strip(wc) + 40)
    check("a clicked link to another site opens outside", logged("site: opened outside", at), (under, wc.process.pid, log()[at:]))
    check("not here", len(win.windows(wc.process.pid)) == 1 and not any(a.startswith("other.") for a in node.asked))
    back()
    time.sleep(6)
    at = len(log())
    desk("setTimeout(() => { window.open('https://other.example.com/script'); location.href = 'https://other.example.com/script' }, 0); 0")
    check("a script without a click opens none", logged("site: blocked in a page, outside", at) and "opened outside" not in log()[at:], log()[at:])

    top, at = strip(wc) + 40, len(log())
    desk("document.getElementById('do').outerHTML = '<button id=do style=\"position:fixed;left:200px;top:20px;width:200px;height:40px\">x</button>';"
         "document.getElementById('do').onclick = () => { window.steps = 0; const to = 'https://other.example.com/', a = document.createElement('a'); a.href = to; a.target = '_blank'; document.body.append(a);"
         "[() => window.open(to), () => { location.href = to }, () => a.click(), () => window.open(to), () => { location.href = to }].forEach((go, n) => setTimeout(() => { go(); window.steps++ }, n * 800)) }; 0")
    back()      # the browser from before may have come in front late
    win.click(300, top)
    logged("site: opened outside", at)
    time.sleep(5)
    check("the click arrived, and the script did all it wanted", desk("window.steps") == 5)
    new = log()[at:]
    check("one click opens one, however long a script goes on", new.count("site: opened outside") == 1, new)
    back()

    time.sleep(6)
    at, times = len(log()), []
    desk("document.getElementById('do').onclick = () => { location.href = 'https://other.example.com/each' }; 0")
    for n in (1, 2):
        win.click(300, top)
        until(lambda: log()[at:].count("site: opened outside") >= n, 5)
        times.append(time.monotonic())
        back()
    new = log()[at:]
    check("a second click opens a second at once", new.count("site: opened outside") == 2 and times[1] - times[0] < 5.5, (times[1] - times[0], new))


def back():
    subprocess.run([program / "wc.exe"], timeout=30)
    time.sleep(2)


def quit_it(wc):
    at = len(log())
    desk("desktopClient.unsaved(['Mail']); 0")
    wc.quit_from_tray()
    check("Quit asks about unsaved work", logged("page: unsaved", at))
    check("and names the app", until(lambda: win.named(wc.window, "You have unsaved work in Mail. If you close now, it will be lost.") or win.named(wc.window, "Mail"), 15))
    picture("11-unsaved")
    check("Keep working goes on", wc.press_button("Keep working") and wc.ended(3) is None and desk("1 + 1") == 2)
    wc.quit_from_tray()
    time.sleep(1.5)
    # Without the browser of the check before: it is the person's own and stays.
    left = [p for p in win.tree(wc.process.pid) if win.processes().get(p, (0, ""))[1] in ("wc.exe", "wc-node.exe", "update.exe")]
    check("Close anyway ends it", wc.press_button("Close anyway") and wc.ended() == 0, wc.process.poll())
    check("the node was told by its stdin", until(lambda: node.said("stdin closed"), 5))
    still = until(lambda: not [p for p in left if p in win.processes() and p != os.getpid()], 10)
    check("nothing of it is left", still, [win.processes().get(p) for p in left])
    check("it ended in order", log().rstrip().endswith("end"), log()[-200:])


def lock_windows(wc):
    """The last of its part: nothing can be clicked afterwards."""
    check("Windows is not locked yet", not win.locked())
    check("Lock says that it did", desk("desktopClient.lock().then((r) => [r, Object.isFrozen(r)])") == [{"ok": True}, True])
    check("and Windows is locked", until(win.locked, 15) and "lock: Windows locks" in log())
    check("the Desk goes on behind it", desk("1 + 1") == 2)


# ---- calls: with a made-up camera and microphone ----

OURS = "(new RTCPeerConnection({iceServers: [{urls: 'stun:192.0.2.1:3478'}]})).getConfiguration().iceServers.map((s) => [[].concat(s.urls)[0], s.username, s.credential])"
CAMERA = "navigator.mediaDevices.getUserMedia({audio: true, video: true}).then((s) => { const n = s.getTracks().map((t) => t.kind).sort().join(); s.getTracks().forEach((t) => t.stop()); return n }, (e) => 'no: ' + e.name)"


def open_chat():
    desk("""for (const [src, left, sandbox] of [['https://chat.example.com/chat', 450, 1], ['https://app.example.com/mail', 960, 0]]) {
      const f = document.createElement('iframe'); f.src = src; f.style = `position:fixed;left:${left}px;top:200px;width:500px;height:350px;border:0`;
      f.allow = 'fullscreen; clipboard-read; clipboard-write; camera; microphone; display-capture; autoplay';
      if (sandbox) f.sandbox = 'allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads allow-modals allow-top-navigation-by-user-activation';
      document.body.append(f); } 0""")
    return check("Chat, a call in it and another site are there", until(lambda: {"chat", "call", "mail"} <= set(sites.jobs)))


def calls(wc):
    top = strip(wc)
    if not open_chat():
        return
    way = [f"turn:127.0.0.1:{node.relay.port}?transport=tcp", "wc", node.call_password]
    page = ["stun:192.0.2.1:3478", None, None]
    plain = lambda list_: [[u, n or None, c or None] for u, n, c in list_] if isinstance(list_, list) else list_
    for who in ("chat", "call"):
        check(f"{who}: only our relay, the page's own server is gone", until(lambda: plain(sites.run(who, OURS)) == [way], 10), [s[0] for s in sites.run(who, OURS)])
    for who in ("desk", "mail", "frame"):
        got = plain(sites.run(who, OURS))
        check(f"{who}: no relay and no password", got == [page], got)
    check("nor a frame without an origin, inside Chat", sites.run("chat", """new Promise((done) => { onmessage = (e) => done(e.data); const f = document.createElement('iframe');
      f.sandbox = 'allow-scripts'; f.srcdoc = '<script>setTimeout(() => parent.postMessage([self.origin, new RTCPeerConnection().getConfiguration().iceServers.length], "*"), 1000)</' + 'script>'; document.body.append(f); })""") == ["null", 0])
    check("a worker cannot call at all", sites.run("call", "new Promise((done) => { new Worker(URL.createObjectURL(new Blob(['postMessage(typeof RTCPeerConnection)']))).onmessage = (e) => done(e.data) })") == "undefined")
    at = len(log())
    desk("const o = document.createElement('iframe'); o.src = 'https://other.example.com/chat'; o.allow = 'camera; microphone'; document.body.append(o); 0")
    check("a frame from outside does not even load", logged("site: blocked in a frame, outside", at))

    for who in ("chat", "call"):
        got = sites.run(who, CAMERA)
        check(f"{who}: camera and microphone, without a question", got == "audio,video", got)
    for who in ("desk", "mail", "frame"):
        got = sites.run(who, CAMERA)
        check(f"{who}: neither camera nor microphone, though there are both", got == "no: NotAllowedError", got)
    for name in ("camera", "microphone", "geolocation", "notifications"):
        got = desk("navigator.permissions.query({name: '%s'}).then((p) => p.state)" % name)
        check(f"{name}: the Desk is still refused by the engine", got == "denied", got)
    got = sites.run("call", "new Promise((d) => navigator.geolocation.getCurrentPosition(() => d('given'), (e) => d(e.code)))")
    check("Chat has no location either", got == 1, got)
    print("  devices as the call sees them:", sites.run("call", "navigator.mediaDevices.enumerateDevices().then((l) => l.map((d) => d.kind + ' ' + (d.label || '(no name)')))"),
          "permission:", sites.run("call", "navigator.permissions.query({name: 'camera'}).then((p) => p.state)"))

    win.click(300, top + 40)       # a page may play sound once the person has clicked in it
    got = sites.run("call", "call()", 40)
    check("two ends connect through our relay", got == ["connected", "connected"], (got, node.relay.good, node.relay.wrong))
    check("the relay knew the password", node.relay.good > 0 and node.relay.wrong == 0, (node.relay.good, node.relay.wrong))
    time.sleep(4)
    flows("picture and sound flow", 5)
    picture("13-call")
    screen(wc, top)

    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    check("the window is put away during the call", until(wc.away, 5))
    time.sleep(20)
    flows("the call goes on while the window is put away", 15)
    back()
    flows("and after it came back", 5)

    old = node.call_password
    node.end()
    until(lambda: node.call_password != old, 15)
    sites.fresh()
    node.up()
    way[0], way[2] = f"turn:127.0.0.1:{node.relay.port}?transport=tcp", node.call_password
    now = "(%s).getConfiguration().iceServers.map((s) => [[].concat(s.urls)[0], s.username, s.credential])"
    check("a node that started again: new connections get its new way", until(lambda: plain(sites.run("call", now % "new RTCPeerConnection()")) == [way], 20))
    check("and those that were open", plain(sites.run("call", now % "a")) == [way])
    first = sites.run("call", "count()")
    time.sleep(4)
    check("the running call stands still", sites.run("call", "count()").get("video") == first.get("video"), (first, sites.run("call", "count()")))
    got = sites.run("call", "connect(true)", 40)
    check("and goes on once its page restarts the connection, as LiveKit does", got == ["connected", "connected"], got)
    flows("over the new way", 5)
    got = sites.run("call", "call()", 40)
    check("a new call works over it", got == ["connected", "connected"] and node.relay.wrong == 0, (got, node.relay.wrong))
    check("no password for calls in the log", old not in log() and node.call_password not in log())


def apart(wc):
    """The Desk and Chat are in page processes of their own: one that is busy does not hold up the other."""
    sites.run("chat", "setTimeout(() => { const end = Date.now() + 6000; while (Date.now() < end); }, 200); 0")
    time.sleep(1)
    begin = time.monotonic()
    check("the Desk answers while Chat's process is busy", desk("1 + 1") == 2 and time.monotonic() - begin < 3, time.monotonic() - begin)
    time.sleep(6)
    memory(wc, "Desk and Chat apart")


def memory(wc, name):
    pages = [p for p in win.tree(wc.process.pid) if win.kind(p) == "renderer"]
    print(f"  {name}: {len(pages)} page processes, {sum(map(win.private_bytes, pages)) >> 20} MB of their own")


def together():
    """What the separate page processes cost: the same pages without them, in the checks' own build."""
    os.environ["WC_TOGETHER"] = "1"
    sites.jobs.clear()
    configs = len(node.said("config"))
    wc = Wc()
    del os.environ["WC_TOGETHER"]
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    if until(lambda: "desk" in sites.jobs, 40) and open_chat():
        time.sleep(7)
        memory(wc, "Desk and Chat together")
    win.user32.SendMessageW(wc.window, 0x16, 1, 0)
    wc.ended()


def refuses(wc):
    """A page of Chat that does not let itself be emptied: the Desk loads again."""
    at, load = len(log()), sites.loads.get("desk")
    sites.run("chat", "setTimeout(() => { const end = Date.now() + 25000; while (Date.now() < end); }, 200); 0")
    time.sleep(1)
    desk("desktopClient.signedOut(); 0")
    check("a Chat that does not go: the Desk loads again without it", until(lambda: sites.loads.get("desk") != load, 20) and "Chat did not go" in log()[at:], log()[at:])
    time.sleep(3)
    check("and answers", desk("document.querySelectorAll('iframe').length") == 1)


def move_chat(to_blob=True):
    """Chat's frame leaves its address by itself and keeps its origin. In the blob: its page goes on answering."""
    load = sites.loads.get("chat")
    if not to_blob:
        sites.run("chat", "setTimeout(() => { location.href = 'about:blank' }, 100); 0")
        time.sleep(1)
        return True
    sites.run("chat", """const text = document.scripts[0].textContent.replaceAll('`/next', '`https://chat.example.com/next').replaceAll("'/said'", "'https://chat.example.com/said'");
      const there = URL.createObjectURL(new Blob(['<title>b</title><script>' + text + '</scr' + 'ipt>'], {type: 'text/html'}));
      setTimeout(() => { location.href = there }, 100); 0""")
    until(lambda: sites.loads.get("chat") != load)
    said = sites.run("chat", "location.protocol + self.origin")
    return check("Chat's frame moved itself to a blob:, with Chat's origin", said == "blob:https://chat.example.com", said)


def moved(wc, to_blob=True):
    """The sign-out finds a frame of Chat that no longer shows Chat's address."""
    if not move_chat(to_blob):
        return
    name, at, load = "blob:" if to_blob else "about:blank", len(log()), sites.loads.get("desk")
    desk("desktopClient.signedOut(); 0")
    again = until(lambda: sites.loads.get("desk") != load, 20)
    check(f"Chat at {name}: found, and the Desk loads again", again and "Chat did not go" in log()[at:], (again, log()[at:]))
    sites.jobs["chat"] = servers.queue.Queue()
    left = sites.run("chat", "1", 3), desk("document.querySelectorAll('iframe').length")
    check(f"Chat at {name}: it is gone", "no answer" in str(left[0]) and left[1] == 1, left)


def moved_blank(wc):
    moved(wc, False)


def waits(wc):
    """The Desk still loads something, so the app waits longer for Chat to go: no link opens in that time either."""
    if not move_chat():
        return
    desk("document.getElementById('do').onclick = () => { window.clicks = (window.clicks || 0) + 1; window.open('https://app.example.com/page') }; got.length = 0;"
         "const f = document.createElement('iframe'); f.src = 'https://app.example.com/slow'; document.body.append(f); 0")
    back()
    at, load, begin = len(log()), sites.loads.get("desk"), time.monotonic()
    desk("desktopClient.signedOut(); 0")
    time.sleep(max(0, 6.5 - (time.monotonic() - begin)))
    win.click(300, strip(wc) + 40)
    clicks, opened = desk("window.clicks", 2), [g for g in desk("got", 2) if g[0] == "open-link"]
    late = time.monotonic() - begin
    check("after more than 5 seconds, still waiting: a click opens no link", clicks == 1 and not opened and late > 5 and sites.loads.get("desk") == load, (clicks, opened, late))
    check("then the Desk loads again", until(lambda: sites.loads.get("desk") != load, 20) and "Chat did not go" in log()[at:], log()[at:])


def sign_outs(wc):
    """However the person leaves, nothing of Chat lives on: it would call by itself in the next person's time."""
    ways = {"the Desk's own sign-out, while its page is still there": "desktopClient.signedOut(); 0",
            "the Desk's sign-out as its page leaves": "addEventListener('pagehide', () => desktopClient.signedOut()); location.href = '/login'; 0",
            "a sign-in elsewhere or a session that ended": "location.href = '/login'; 0",
            "a session that ended, to another site": "location.href = 'https://app.example.com/page'; 0",
            "the sign-in service": "location.href = 'https://sso.example.com/signin'; 0"}
    here = "desk"
    for name, leave in ways.items():
        for who in ("chat", "call", "mail"):
            sites.jobs.pop(who, None)
        load = sites.loads.get("desk")
        sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        if not until(lambda: sites.loads.get("desk") != load) or not open_chat():
            check(f"{name}: the Desk with Chat is there", False, log()[-600:])
            continue
        for n, where in enumerate(("'https://chat.example.com/pop'", "'about:blank'", "URL.createObjectURL(new Blob(['<title>b</title>'], {type: 'text/html'}))")):
            desk("got.length = 0; 0")
            sites.run("call", f"document.getElementById('do').onclick = () => {{ window.other = window.open({where}, '_blank', 'width=400,height=300') }}; 0")
            win.click(510, strip(wc) + 230)
            time.sleep(1.5)
            links = [g[1] for g in desk("got") if g[0] == "open-link"]
            check(f"{name}: Chat gets no window of its own, {where[:12]}", len(win.windows(wc.process.pid)) == 1 and links == ([] if n else [{"site": "https://chat.example.com", "path": "/pop"}]), links)
        got = sites.run("call", "addEventListener('beforeunload', (e) => { e.preventDefault(); e.returnValue = 'x' }); call()", 40)
        given = sites.run("call", "a.getConfiguration().iceServers[0].credential")
        check(f"{name}: Chat has the password for calls that counts now", given == node.call_password)
        check(f"{name}: a call runs", got == ["connected", "connected"], got)
        time.sleep(6)      # it is not the person's click that leads away
        at = len(log())
        node.heard.clear()
        desk(leave)
        time.sleep(2)
        carried = node.relay.bytes
        time.sleep(3)
        check(f"{name}: no sound and no picture any more", node.relay.bytes == carried, node.relay.bytes - carried)
        for who in ("chat", "call"):
            sites.jobs[who] = servers.queue.Queue()
        check(f"{name}: no page of Chat is left", all("no answer" in str(sites.run(who, "1", 3)) for who in ("chat", "call")), log()[at:])
        check(f"{name}: the node is told, with a new password for calls", node.said("signed_out") and node.call_password != given and all(len(m["call_password"]) == 64 for m in node.said("signed_out")))
        here = "desk" if "desktopClient.signedOut(); 0" == leave else re.search(r"/(login|page|signin)'", leave)[1]


def processes(wc):
    """All need the Desk with Chat in it."""
    for here, part in (("signin", apart), ("desk", refuses), ("desk", moved), ("desk", moved_blank), ("desk", waits)):
        for who in ("chat", "call", "mail"):
            sites.jobs.pop(who, None)
        load = sites.loads.get("desk")
        sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        if check(f"{part.__name__}: the Desk is there", until(lambda: sites.loads.get("desk") != load)) and open_chat():
            time.sleep(1)
            part(wc)


def flows(name, seconds):
    """The picture that is sent, what arrives and what the relay carried all have to grow. Only a way through a relay has a relay
    protocol (/tcp); with the real node the call server sees another address than the relay named, so it is called prflx."""
    first, carried = sites.run("call", "count()"), node.relay.bytes
    time.sleep(seconds)
    second, carried = sites.run("call", "count()"), node.relay.bytes - carried
    ok = isinstance(first, dict) and isinstance(second, dict) and second.get("from") in ("relay/tcp", "prflx/tcp") and carried > 10000 * seconds and \
        all(second.get(k, 0) - first.get(k, 0) > least * seconds for k, least in (("sent", 5), ("seen", 5), ("video", 5), ("audio", 20), ("voice", 0), ("sound", 0)))
    check(name, ok, (first, second, carried))
    print("  the sound's player:", sites.run("call", "window.silent || 'plays'"))
    print(f"  in {seconds} s: {first} -> {second}, {carried} bytes through the relay")


def alive(wc, when):
    """A window that hangs leaves its stacks for crash.py."""
    if check(f"the window still answers {when}", win.answers(wc.window)):
        return True
    win.dump(wc.process.pid, work / "hung.dmp")
    return False


def screen(wc, top):
    ask = "document.getElementById('do').onclick = () => { window.shared = 'asked'; navigator.mediaDevices.getDisplayMedia({video: true}).then((s) => { window.shared = s.getVideoTracks()[0].getSettings().displaySurface; window.shown = s }, (e) => { window.shared = 'no: ' + e.name }) }; 0"
    def button(name):
        found = [f for h in [wc.window, *[h for h in win.windows(wc.process.pid) if h != wc.window]] for f in win.named(h, name)]
        return found and found[0][1:]
    desk(ask)
    win.click(300, top + 40)
    check("the Desk may not share the screen", until(lambda: desk("window.shared") == "no: NotAllowedError", 10), desk("window.shared"))
    check("and gets no picker", not button("Entire Screen"))
    sites.run("call", ask)
    for turn in range(12):      # the window hung once in this place (25 December 2026), cause unknown
        pick = turn > 0
        sites.run("call", "window.shared = ''")
        win.click(510, top + 230)
        picker = until(lambda: button("Entire Screen"), 15)
        time.sleep(2)
        picture(f"14-picker-{turn}")
        if not check("Chat gets the engine's picker" + (", again the second time" if pick else ""), picker and sites.run("call", "window.shared") == "asked", (picker, sites.run("call", "window.shared"))):
            return
        if not pick:
            win.press("escape")
            got = until(lambda: (s := sites.run("call", "window.shared")) != "asked" and s, 10)
            check("without a pick nothing is shared", got == "no: NotAllowedError", got)
            until(lambda: not button("Entire Screen"), 5)
            continue
        if turn == 1:
            # The one that may not be picked: the engine photographs it through our own thread, and both then hang.
            win.click(*button("Window"))
            time.sleep(3)
            names = [n for h in win.windows(wc.process.pid) for n in win.names(h)]
            picture("14-picker-windows")
            check("our own window is not offered", names and not any(n.endswith(": Desk") and not n.startswith(("Document", "Window", "Pane")) for n in names), names)
        win.click(*picker)
        time.sleep(3)
        picture("14-picker-screens")
        win.click(picker[0] - 190, picker[1] + 120)      # the first screen, below the three tabs
        time.sleep(1)
        win.click(*button("Share"))
        got = until(lambda: (s := sites.run("call", "window.shared")) != "asked" and s, 15)
        if not alive(wc, "after a pick"):
            raise SystemExit("it hangs")
        check("what was picked is shared", got == "monitor", got)
        time.sleep(2)
        picture("14-shared")
        sites.run("call", "window.shown.getTracks().forEach((t) => t.stop()); 0")


def shares(wc):
    """The window hung right after "Share": without App::OnMain's answer to WM_GETTEXTLENGTH after 10 to 24 picks in a row."""
    top = strip(wc)
    if not open_chat():
        return
    win.click(300, top + 40)
    sites.run("call", "call()", 40)
    sites.run("call", "document.getElementById('do').onclick = () => { window.shared = 'asked'; navigator.mediaDevices.getDisplayMedia({video: true}).then((s) => { window.shared = s.getVideoTracks()[0].getSettings().displaySurface; window.shown = s }, (e) => { window.shared = 'no: ' + e.name }) }; 0")
    def button(name):
        found = [f for h in [wc.window, *[h for h in win.windows(wc.process.pid) if h != wc.window]] for f in win.named(h, name)]
        return found and found[0][1:]
    end, turn, good, picker, share = time.monotonic() + 300, 0, 0, None, None
    while time.monotonic() < end:
        turn += 1
        sites.run("call", "window.shared = ''")
        win.click(510, top + 230)
        picker = picker or until(lambda: button("Entire Screen"), 15)
        time.sleep(1.2)
        win.click(*picker)
        time.sleep(0.3 + turn % 14 / 10)
        win.click(picker[0] - 190, picker[1] + 120)
        time.sleep(0.3)
        share = share or button("Share")
        win.click(*share)
        got = until(lambda: (s := sites.run("call", "window.shared", 8)) != "asked" and s, 10)
        good += got == "monitor"
        if not alive(wc, f"after pick {turn}"):
            raise SystemExit("it hangs")
        sites.run("call", "window.shown && window.shown.getTracks().forEach((t) => t.stop()); 0")
        if got != "monitor":
            picture(f"share-{turn}")
            win.press("escape")
            time.sleep(1)
    check("many picks in a row, and most of them share the screen", turn > 40 and good > turn * 0.8, (turn, good))


# ---- with the real node, on a private network of its own ----

def real_node():
    network = servers.Network(build / "network.exe", work, sites.port)
    node.relay = network      # what the call server's stand-in carried
    shutil.copy(build / "wc-node.exe", program / "wc-node.exe")
    shutil.copy(build / "wc-fake-media.dll", program / "wc.dll")
    names = [h.split("=")[0] for h in CONFIG["hosts"]]
    (program / "config.json").write_text(json.dumps({**CONFIG, "control_url": f"https://localhost:{network.control}", "hosts": [f"{n}={network.ip}:443" for n in names],
                                                     "call_server": f"{network.ip}:7882"}), "utf-8")
    sites.jobs.clear()
    at = len(log())
    # Chat's page stays for so long after a sign-out, as on a PC that is very slow: the node alone has to keep it out.
    os.environ["WC_HOLD_CHAT"] = "50"
    wc = Wc()
    del os.environ["WC_HOLD_CHAT"]
    try:
        if not check("the real node connects, and the Desk comes through it", until(lambda: "desk" in sites.jobs, 120), log()[at:]) or not open_chat():
            return
        win.click(300, strip(wc) + 40)
        got = sites.run("call", f"window.callServer = ['{network.ip}', '7882']; call()", 60)
        check("a call through the real node's relay to the call server", got == ["connected", "connected"], (got, [s[0] for s in sites.run("call", OURS)]))
        time.sleep(4)
        flows("real node: picture and sound flow", 5)
        picture("16-real-node")
        win.user32.PostMessageW(wc.window, 0x10, 0, 0)
        until(wc.away, 5)
        time.sleep(20)
        flows("real node: also while the window is put away", 10)
        back()

        now = "new RTCPeerConnection().getConfiguration().iceServers.map((s) => [].concat(s.urls)[0] + s.credential).join()"
        was = sites.run("call", now)
        for p in win.tree(wc.process.pid):
            if win.processes().get(p, (0, ""))[1] == "wc-node.exe":
                os.kill(p, 9)
        sites.fresh()       # what waited on the old way would take the next job and lose it
        fresh = lambda: str(got := sites.run("call", now, 5)).startswith("turn:127.0.0.1:") and got != was
        check("the real node is started again: the page gets its new way", until(fresh, 90))
        until(lambda: log().rfind("node: connected") > log().rfind("node: ended"), 60)
        got = until(lambda: (g := sites.run("call", "connect(true)", 60)) == ["connected", "connected"] and g, 90)
        check("and the running call goes on after its page restarted the connection", got, log()[at:])
        flows("real node: over the new way", 5)

        before, left = sites.run("call", now), time.monotonic()
        check("real node: the person signs out", desk("desktopClient.signedOut(); 'said'") == "said")
        # What went through every quarter of a second, so that a failure says whether it slowly runs dry or goes on.
        series = []
        for _ in range(28):
            time.sleep(0.25)
            series.append(network.bytes)
        steps = [b - a for a, b in zip(series, series[1:])]
        if not check("real node: after the sign-out nothing flows", series[-1] == series[11], steps):
            time.sleep(20)
            last = network.bytes
            time.sleep(4)
            print("  after 20 s more:", last - series[-1], "and in 4 s:", network.bytes - last, flush=True)
        got = sites.run("call", "connect(true)", 30)
        check("real node: Chat's old page is still there, and gets no call back", isinstance(got, list) and "connected" not in got and time.monotonic() - left < 45, got)
        check("real node: nor a new password", sites.run("call", now) == before)
        carried = network.bytes
        time.sleep(1)
        check("real node: and still nothing flows", network.bytes == carried == series[-1], network.bytes - series[-1])
        time.sleep(max(0, 54 - (time.monotonic() - left)))
        for who in ("chat", "call"):
            sites.jobs[who] = servers.queue.Queue()
        check("real node: later the old page is emptied", all("no answer" in str(sites.run(who, "1", 3)) for who in ("chat", "call")), log()[at:])
        for who in ("chat", "call", "mail"):
            sites.jobs.pop(who, None)
        load = sites.loads.get("desk")
        desk("setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        if until(lambda: sites.loads.get("desk") != load) and open_chat():
            win.click(300, strip(wc) + 40)
            got = sites.run("call", f"window.callServer = ['{network.ip}', '7882']; call()", 60)
            check("real node: a call of the next person works", got == ["connected", "connected"], got)
            flows("real node: and carries sound and picture", 5)
        check("real node: no address, name or password in the log", not re.search(r"100\.64|localhost|turn:", log()))
    finally:
        picture("16-real-node-end")
        win.user32.SendMessageW(wc.window, 0x16, 1, 0)
        wc.ended()
        network.process.kill()


# ---- paused ----

def pause(on):
    file = root / "paused.json"
    file.write_text('{"paused":true}') if on else file.unlink()


PAUSED = " is paused for a security update. Use your phone for now."      # a screen reader gets the name before it as a part of its own


def paused():
    """The app looks at its start and after every look for an update: the first is two minutes after the start."""
    text = PAUSED
    shutil.copy(r"C:\Windows\System32\hostname.exe", program / "update.exe")      # any program that ends at once
    pause(True)
    at, asked = len(log()), len(node.asked)
    configs = len(node.said("config"))
    wc = Wc()
    check("paused at the start: the page that says so", logged("page: paused", at), log()[at:])
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    check("with the agreed text", until(lambda: win.named(wc.window, text), 15) and win.named(wc.window, "WC check"), win.names(wc.window))
    picture("15-paused")
    time.sleep(5)
    check("and no site is asked for", len(node.asked) == asked, node.asked[asked:])
    check("its Close puts the window away", wc.press_button("Close") and until(wc.away, 5) and wc.process.poll() is None)
    back()
    pause(False)
    check("the pause is over: the Desk comes back by itself", until(lambda: "desk" in sites.jobs, 150), log()[at:])
    check("and our page is gone", until(lambda: not win.named(wc.window, text), 10))
    win.user32.SendMessageW(wc.window, 0x16, 1, 0)
    wc.ended()

    sites.jobs.clear()
    at, configs = len(log()), len(node.said("config"))
    wc = Wc()
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    check("the Desk is there", until(lambda: "desk" in sites.jobs, 40))
    desk("addEventListener('beforeunload', (e) => { e.preventDefault(); e.returnValue = 'x' }); 0")
    win.click(300, strip(wc) + 40)
    pause(True)
    check("paused in the middle of the work: the page comes", logged("page: paused", at, 150), log()[at:])
    sites.fresh()
    check("the Desk behind it is gone, though it wanted to stay", desk("1 + 1", 8) == "no answer from desk")
    picture("15-paused-later")
    win.user32.SendMessageW(wc.window, 0x16, 1, 0)
    check("it ends", wc.ended() == 0)
    pause(False)
    (program / "update.exe").unlink()


def paused_fix():
    """While paused a waiting update is installed without a question, once for each good look of the updater. Here the stand-in
    updater only notes that it was asked, and the check starts the app again, as the starter would."""
    noted, no, ready = program / "update.log", program / "update.no", root / "update-ready.json"
    shutil.copy(build / "update-standin.exe", program / "update.exe")
    asked = lambda what="apply": noted.read_text().split().count(what) if noted.exists() else 0
    good = lambda day: (root / "update-status.json").write_text(json.dumps({"last_good": f"2027-01-{day:02}T12:00:00Z", "reason": "ok"}), "utf-8")
    offer = lambda: ready.write_text('{"version":"0.2.0"}')

    def end(wc):
        win.user32.SendMessageW(wc.window, 0x16, 1, 0)
        wc.ended()

    def work_day():
        sites.jobs.clear()
        noted.unlink(missing_ok=True)
        configs = len(node.said("config"))
        wc = Wc()
        until(lambda: len(node.said("config")) > configs, 20)
        node.up()
        check("a day's work: the Desk is there", until(lambda: "desk" in sites.jobs, 40))
        desk("desktopClient.unsaved(['Drive']); 0")
        pause(True)
        offer()
        return wc

    good(1)
    pause(True)
    at = len(log())
    wc = Wc("--autostart")
    check("paused, put away, nothing waits: nothing is installed", logged("page: paused", at) and not asked("apply"))
    offer()
    check("an update arrives: it is installed by itself", until(lambda: asked() == 1, 150), log()[at:])
    check("and the app ends for it", wc.ended(20) == 0)
    at, looks = len(log()), asked("check")
    wc = Wc()      # the starter gives no word: the app knows by itself that it was put away
    check("the window starts put away, as it was", wc.away() and until(lambda: win.tray_icon(wc.window), 10))
    check("the old version came back: still paused", logged("page: paused", at))
    check("it looks again", until(lambda: asked("check") > looks, 150))
    time.sleep(5)
    check("but does not install again without a new good look", asked() == 1 and wc.process.poll() is None, noted.read_text())
    subprocess.run([program / "wc.exe"], timeout=30)
    check("a person's own start brings it to the front", until(lambda: not wc.away(), 10))
    end(wc)

    no.touch()
    good(2)
    at = len(log())
    wc = Wc()
    check("after the next good look it tries again, now in front", until(lambda: asked() == 2, 20) and not wc.away(), noted.read_text())
    check("the updater says no: the page stays, and nothing ends", logged("update: did not work", at) and not until(lambda: wc.process.poll() is not None, 5))
    check("with no text but the agreed one", until(lambda: win.named(wc.window, PAUSED), 15), win.names(wc.window))
    end(wc)
    no.unlink()
    good(3)
    wc = Wc()
    check("in front it installs, too", until(lambda: asked() == 3, 20) and wc.ended(20) == 0)
    pause(False)      # the fixed version runs
    ready.unlink()
    wc = Wc()
    time.sleep(5)
    check("and starts in front again", wc.window and not wc.away())
    end(wc)

    good(4)
    wc = work_day()
    at = len(log())
    check("a pause in the middle of the work asks about it first", logged("page: unsaved", at, 150) and "page: paused" not in log()[at:], log()[at:])
    text = lambda: re.sub(r"\s+", " ", "".join(n.removeprefix("Text: ") for n in win.names(wc.window) if n.startswith("Text: ")))
    asks = r"WC check will pause for a security update at (\d\d:\d\d)\. Save your work in Drive before then, or it will be lost\."
    said = until(lambda: re.search(asks, text()), 20)
    comes = time.localtime(time.time() + 1800)
    late = said and (comes.tm_hour * 60 + comes.tm_min - int(said[1][:2]) * 60 - int(said[1][3:])) % 1440
    check("with the time, half an hour from the start of the wait, and the app's name", said and late <= 2, (text(), late))
    picture("17-pause-unsaved")
    check("Keep working: the Desk is as it was, and nothing is installed", wc.press_button("Keep working") and time.sleep(5) is None and desk("1 + 1") == 2 and not asked())
    desk("desktopClient.unsaved([]); 0")
    check("once it is saved the pause comes", logged("page: paused", at, 10), log()[at:])
    check("and then the update", until(lambda: asked() == 1, 10) and wc.ended(20) == 0)

    pause(False)
    ready.unlink()
    good(5)
    wc = work_day()
    at = len(log())
    check("asked again another day", logged("page: unsaved", at, 150))
    check("Close anyway: first the page, then the update", wc.press_button("Close anyway") and logged("page: paused", at, 10) and until(lambda: asked() == 1, 10) and wc.ended(20) == 0, log()[at:])
    pause(False)
    ready.unlink()


def pause_wait():
    """A pause waits for unsaved work, but not for ever. Here 50 seconds in place of 30 minutes, in the checks' own build."""
    shutil.copy(build / "wc-fake-media.dll", program / "wc.dll")
    shutil.copy(build / "update-standin.exe", program / "update.exe")
    noted, ready = program / "update.log", root / "update-ready.json"
    asked = lambda: noted.read_text().split().count("apply") if noted.exists() else 0
    os.environ["WC_PAUSE_WAIT"] = "50"

    def day(number, name, work, then):
        (root / "update-status.json").write_text(json.dumps({"last_good": f"2027-02-{number:02}T12:00:00Z"}), "utf-8")
        ready.unlink(missing_ok=True)
        noted.unlink(missing_ok=True)
        sites.jobs.clear()
        configs = len(node.said("config"))
        wc = Wc()
        until(lambda: len(node.said("config")) > configs, 20)
        node.up()
        check(f"{name}: the Desk is there", until(lambda: "desk" in sites.jobs, 40))
        desk(work)
        pause(True)
        ready.write_text('{"version":"0.2.0"}')
        at = len(log())
        check(f"{name}: the question comes first", logged("page: unsaved", at, 150) and "page: paused" not in log()[at:], log()[at:])
        begin = time.monotonic()
        then(wc)
        time.sleep(max(0, 38 - (time.monotonic() - begin)))
        check(f"{name}: the work is still there shortly before the end", "page: paused" not in log()[at:] and desk("1 + 1") == 2 and not asked(), log()[at:])
        came = logged("page: paused", at, 30)
        check(f"{name}: after the time the pause comes all the same", came and 45 < time.monotonic() - begin < 60, (time.monotonic() - begin, log()[at:]))
        check(f"{name}: and then the update", until(lambda: asked() == 1, 10) and wc.ended(20) == 0)

    def clock(wc):
        moved = win.move_clock(45 * 60)
        try:
            time.sleep(15)
            check("the PC's clock goes on by 45 minutes: that does not end the wait", moved and "page: unsaved" in log().splitlines()[-1], (moved, log()[-300:]))
        finally:
            win.move_clock(-45 * 60)

    def keeps_on(wc):
        check("Keep working is pressed", wc.press_button("Keep working"))

    day(1, "never answered", "desktopClient.unsaved(['Drive']); 0", clock)
    sites.jobs.clear()
    at = len(log())
    wc = Wc()
    check("a start in between, with the pause still there: it comes at once, without the Desk", logged("page: paused", at) and not until(lambda: "desk" in sites.jobs, 6), log()[at:])
    win.user32.SendMessageW(wc.window, 0x16, 1, 0)
    wc.ended()
    pause(False)
    day(2, "a page that claims work again and again", "let n = 0; setInterval(() => desktopClient.unsaved(['Drive', 'Mail'].slice(n++ % 2)), 300); 0", keeps_on)
    del os.environ["WC_PAUSE_WAIT"]
    pause(False)
    ready.unlink()


# ---- 3: the next start ----

def next_start():
    sites.jobs.clear()
    at, configs = len(log()), len(node.said("config"))
    time.sleep(3)      # Windows chooses another front window after the last program ended
    front = win.user32.GetForegroundWindow()
    wc = Wc("--autostart", "--remote-debugging-port=9333", "--no-sandbox", "--remote-allow-origins=*")
    check("--autostart comes up put away, with its icon", wc.away() and until(lambda: win.tray_icon(wc.window), 10))
    now = win.user32.GetForegroundWindow()
    check("and leaves the front window alone", not now or win.owner_pid(now) != wc.process.pid, [(win.class_of(h), win.text_of(h), win.owner_pid(h) == wc.process.pid, hex(win.user32.GetWindowLongW(h, -16) & 0xFFFFFFFF), win.rect(h)) for h in (front, now) if h])
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    check("the Desk loads while put away", until(lambda: "desk" in sites.jobs, 40), log()[at:])
    check("the update is announced", until(lambda: ["update", {"version": "0.2.0"}] in desk("got"), 10), desk("got"))
    with socket.socket() as s:
        s.settimeout(2)
        check("remote debugging cannot be switched on", s.connect_ex(("127.0.0.1", 9333)) != 0)
    pages = [win.rights(p) for p in win.tree(wc.process.pid) if win.kind(p) == "renderer"]
    check("nor the sandbox off", pages and all(r and r["integrity"] == "0x0" and r["restricting"] for r in pages), pages)
    check("no secret in the log", not any(m[k] in log() for m in node.said("config") for k in ("proxy_password", "helper_token", "call_password")))
    node.end()
    until(lambda: "page: offline" in log()[at:], 15)
    check("Windows may end the session", win.user32.SendMessageW(wc.window, 0x11, 0, 0) == 1)
    win.user32.SendMessageW(wc.window, 0x16, 1, 0)
    check("and it ends in order", wc.ended() == 0, wc.process.poll())


def too_old():
    (root / "too-old.json").write_text('{"version":"0.2.0","after":"2020-01-01"}')
    at = len(log())
    wc = Wc()
    check("a version that is too old stops", logged("page: too-old", at))
    check("Update now tries, and says so when it fails", wc.press_button("Update now") and logged("update: did not work", at), log()[at:])
    time.sleep(1.5)
    picture("12-too-old")
    win.user32.SendMessageW(wc.window, 0x16, 1, 0)
    check("it ends", wc.ended() == 0)


def too_long():
    """A check that hangs says where, instead of holding the build machine."""
    faulthandler.dump_traceback()
    for p in started:
        for h in win.windows(p.pid) if p.poll() is None else []:
            if win.class_of(h) == "wc-window" and not win.answers(h):
                win.dump(p.pid, work / "hung.dmp")
    picture("hangs")
    print(log(), flush=True)
    os._exit(2)


PARTS = {"window": (bridge, keys, held_keys, sites_rule, elsewhere, sign_in_failed, print_closes, printing, away_and_back, update_ready, outside_link, quit_it),
         "links": (one_window, ends_in_print), "files": (files, files_and_sign_out, node_ends, support, lock_windows), "calls": (calls, sign_outs, processes), "shares": (shares,), "paused": (), "fix": (), "wait": (), "node": ()}
parts = sys.argv[4:] or list(PARTS)
work.mkdir(parents=True, exist_ok=True)
watch = threading.Timer(1500 * len(parts) if len(parts) < 3 else 2400, too_long)
watch.daemon = True
watch.start()
sites = servers.Sites(work)
node = servers.Node(sites)
lay_out()
if "paused" in parts:
    not_set_up()
(program / "config.json").write_text(json.dumps(CONFIG), "utf-8")
running = None
try:
    for name in parts:
        if not PARTS[name]:
            continue
        # Only here a camera and a microphone, made up: a copy of wc.dll that no package gets.
        shutil.copy(build / "wc-fake-media.dll" if name in ("calls", "shares") else package / "wc.dll", program / "wc.dll")
        for seen in (sites.jobs, node.asked, node.heard):
            seen.clear()
        running = first_start()
        if "desk" not in sites.jobs:
            raise SystemExit("without the Desk nothing else can be checked")
        for part in PARTS[name]:
            print("--", part.__name__, flush=True)
            try:
                part(running)
            except Exception as e:      # the other parts still say what they find
                check(f"{part.__name__} went through", False, f"{type(e).__name__} {e}")
                traceback.print_exc()
        if running.process.poll() is None:
            at = len(log())
            win.user32.SendMessageW(running.window, 0x16, 1, 0)
            check(f"{name}: Windows ends the session, and the program ends in order", running.ended() == 0 and "took too long" not in log()[at:], log()[at:])
        if name == "window":
            next_start()
        if name == "calls":
            together()
    shutil.copy(package / "wc.dll", program / "wc.dll")
    if "paused" in parts:
        sites.jobs.clear()
        paused()
        too_old()
    if "fix" in parts:
        paused_fix()
    if "wait" in parts:
        pause_wait()
    if "node" in parts:
        real_node()
    check("no keys and no log for a variable that somebody left", not any(pathlib.Path(f).exists() for f in LEFT.values()))
    check("the log names no site and no path", not re.search(r"example|secret|[/\\]", log()), re.findall(r".*(?:example|secret|[/\\]).*", log())[:5])
finally:
    picture("last")
    if any(p.poll() and p.returncode >= 0x80000000 for p in started):
        (work / "crashed").touch()
    print(log())
wrong = [name for name, ok in results if not ok]
print(f"{len(results) - len(wrong)} of {len(results)} passed", *wrong, sep="\n  ")
sys.exit(bool(wrong))
