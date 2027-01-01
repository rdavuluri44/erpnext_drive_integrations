"""End-to-end checks with the real wc.exe, its window, keys and mouse. For the build machine only: it trusts a test
certificate, opens windows and uses the mouse.
   check.py <package folder> <package-checks folder> <build folder> <empty work folder> [part ...]      parts: window, links, files, web, calls,
   paused, fix, wait, node (needs wc-node.exe and network.exe in the build folder, and a work folder inside the user's local app data); none: all"""
import faulthandler
import hashlib
import json
import os
import pathlib
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import traceback

import servers
import win

package, checks, build, work = (pathlib.Path(a).resolve() for a in sys.argv[1:5])
root = work / "installed"
program = root / "versions" / "0.1.0"
log_file = root / "data" / "app.log"
downloads = pathlib.Path.home() / "Downloads"
results, started = [], []
CONFIG = {
    "desk": "https://desk.example.com/app", "sites": ["https://app.example.com", "https://chat.example.com"], "chat_site": "https://chat.example.com", "call_server": "100.64.0.9:3478", "control_url": "https://net.example.com",
    "sign_in_site": "https://sso.example.com",
    "approval_url": "https://desk.example.com/announce",
    "hosts": ["desk.example.com:443=100.64.0.1:443", "app.example.com:443=100.64.0.1:443", "sso.example.com:443=100.64.0.1:443", "chat.example.com:443=100.64.0.1:443"], "product": "WcCheck", "name": "WC check"}


def check(name, ok, detail=""):
    results.append((name, bool(ok)))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail() if callable(detail) else detail}]" if detail != "" and not ok else ""), flush=True)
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


told = set()


def this_system(since):
    """The program says itself which version runs with which settings. When these are not the package's, every check would be about something else: it stops."""
    file = program / "config.json"
    sum_ = hashlib.sha256(file.read_bytes()).hexdigest() if file.exists() else "missing"
    if sum_ in told:
        return
    want, form = f"this system: {program.name}, settings {sum_}", r"this system: [^\r\n]*"
    until(lambda: re.search(form, log()[since:]), 40)
    got = re.findall(form, log()[since:])
    if not check("it is the package's version with the package's settings", got == [want], (got, want)):
        raise SystemExit("this is not the program that is to be checked")
    told.add(sum_)


class Wc:
    def __init__(self, *args, plain=False):
        main.line, at = None, len(log())
        self.process = subprocess.Popen([program / "wc.exe", *args], env={**os.environ, **LEFT, "WC_CHECK_PORT": str(node.control.getsockname()[1]), "WC_CHECK_MAIN": str(main.port), "WC_CHECK_SITES": str(sites.port)})
        started.append(self.process)
        this_system(at)
        if plain:
            self.window = until(lambda: next(iter(win.windows(self.process.pid)), None), 40)
            return
        until(lambda: main.line or self.process.poll() is not None, 40)
        self.window = int(until(lambda: re.fullmatch(r"[0-9]+", str(main.run("it.hwnd()", 10))), 40)[0]) if main.line else 0

    def away(self):
        return bool(win.user32.IsIconic(self.window))

    def named(self, name):
        return win.named(self.window, name)

    def press_button(self, name):
        """Clicks a button of our page with the mouse."""
        found = until(lambda: self.process.poll() is not None or [f for f in self.named(name) if f[0] == "Button"], 30)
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
        main.run("setImmediate(() => it.quit(true, false)) && 0")      # what "Quit" in the icon's menu does

    def session_ends(self):
        win.user32.SendMessageW(self.window, 0x16, 1, 0)

    def balloon(self):
        main.run("it.tray.emit('balloon-click') && 0")

    def tray(self):
        return main.run("!!it.tray && !it.tray.isDestroyed()") is True


# Somebody is in the Desk and taken for who they are: it does not load once more for them.
SETTLED = "it.holds && !!it.who.sid && !it.first && !it.mixed && !it.due && !it.wiping"


def desk(js, seconds=20):
    got = sites.run("desk", js, seconds)
    if got == "no answer from desk":
        print("lost: no answer from the Desk's page to:", js[:80], flush=True)
    return got


def picture(name):
    # The window is kept out of pictures like these, so for a moment it is not.
    main.run("(() => { for (const w of [it.window, it.markWindow]) if (w && !w.isDestroyed()) w.setContentProtection(false) })()", 3)
    win.picture(work / "pictures" / (name + ".png"))
    main.run("(() => { for (const w of [it.window, it.markWindow]) if (w && !w.isDestroyed()) w.setContentProtection(it.blocked) })()", 3)


def lay_out():
    """The real package, and the same with the build machine's own part (tests/e2e/checks.js), which all parts but "plain" run."""
    archive = lambda p: (p / "resources" / "app.asar").read_bytes()
    check("the package has nothing of the checks, their copy has", b"WC_CHECK_MAIN" not in archive(package) and b"checks.js" not in archive(package).split(b"main.js")[0] and b"WC_CHECK_MAIN" in archive(checks))
    shutil.copytree(checks, program)
    shutil.copy(build / "node-standin.exe", program / "wc-node.exe")
    (work / "pictures").mkdir()


def plain():
    """The package as it is, without a look inside: it starts, the Desk comes, its pages are sandboxed, it ends."""
    shutil.rmtree(program)
    shutil.copytree(package, program)
    shutil.copy(build / "node-standin.exe", program / "wc-node.exe")
    (program / "config.json").write_text(json.dumps(CONFIG), "utf-8")
    old = root / "data" / "profile" / "Default"      # what the version on CEF kept
    old.mkdir(parents=True)
    (old / "Cookies").write_text("old")
    at, configs = len(log()), len(node.said("config"))
    sites.signs_in = True
    wc = Wc(plain=True)
    check("the package as it is: it starts", logged("page: start", at) and wc.window, log()[at:])
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    check("the sign-in comes first", until(lambda: "login" in sites.jobs, 40), log()[at:])
    time.sleep(5)
    check("what the version on CEF kept is still there: the way back", (old / "Cookies").exists())
    sites.signs_in = False
    sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
    check("and the Desk comes", until(lambda: "desk" in sites.jobs, 40) and desk("typeof desktopClient") == "object", log()[at:])
    check("what the version on CEF kept is gone once the Desk is there", until(lambda: not old.parent.exists(), 10))
    pages = [win.rights(p) for p in win.tree(wc.process.pid) if win.kind(p) == "renderer"]
    check("every page process is sandboxed", pages and all(r and r["integrity"] == "0x0" and r["restricting"] for r in pages), pages)
    picture("0-plain")
    wc.session_ends()
    check("and it ends in order", wc.ended() == 0 and "window: ends" in log()[at:] and "took too long" not in log()[at:], log()[at:])
    archive = program / "resources" / "app.asar"
    whole = archive.read_bytes()
    # The engine checks each file as it reads it: the program's first one, and one that it reads later.
    for name, where in (("its first file", whole.index(b"// The Windows client: wc.exe [--autostart]")), ("its last file", len(whole) - 20)):
        data = bytearray(whole)
        data[where] ^= 1
        archive.write_bytes(data)
        at = len(log())
        bad = subprocess.Popen([program / "wc.exe"])
        started.append(bad)
        ended = until(lambda: bad.poll() is not None, 15)
        check(f"a changed archive, {name}: the program ends, and nothing is shown", ended and bad.poll() != 0 and "page:" not in log()[at:], (bad.poll(), log()[at:]))
        check(f"a changed archive, {name}: nothing of a changed file runs", name != "its first file" or "start:" not in log()[at:], log()[at:])
        if not ended:
            bad.kill()
    shutil.rmtree(program)
    shutil.copytree(checks, program)
    shutil.copy(build / "node-standin.exe", program / "wc-node.exe")
    (program / "config.json").write_text(json.dumps(CONFIG), "utf-8")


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
    # While nobody is known the Desk loads a second time: what a check asks the first page is lost with it.
    check("and it is there to stay", until(lambda: main.run(SETTLED) is True, 20), log()[-600:])
    check("the title is the page's", until(lambda: win.text_of(wc.window) == "Desk"), win.text_of(wc.window))
    check("the proxy's password was right the first time", node.asked and not node.wrong, (node.asked, node.wrong))
    left, top, right, bottom = win.rect(wc.window)
    check("full screen", (left, top, right, bottom) == (0, 0, win.user32.GetSystemMetrics(0), win.user32.GetSystemMetrics(1)), (left, top, right, bottom))
    check("one window, on the taskbar and in Alt+Tab", not win.user32.GetWindowLongW(wc.window, -20) & 0x80 and not win.user32.GetWindow(wc.window, 4))
    check("no row above the Desk, and no Close", strip(wc) == 0 and not wc.named("Close"), (strip(wc), wc.named("Close")))
    ours = {p: win.kind(p) for p in win.tree(wc.process.pid)}
    pages = [win.rights(p) for p, k in ours.items() if k == "renderer"]
    check("every page process is sandboxed", pages and all(r and r["integrity"] == "0x0" and r["restricting"] for r in pages), pages)
    picture("3-desk")
    return wc


def bridge(wc):
    said = desk("[desktopClient.version, Object.isFrozen(desktopClient), Object.keys(desktopClient).sort().join()]")
    # The answer itself, and how often the Desk loaded: a second question would hide what the first one met.
    check("the Desk has its bridge", said == ["v0.1.0", True, "call,can,escaped,helper,keepOffline,lock,look,notify,on,putAway,report,restartForUpdate,rights,signedOut,support,unsaved,version,web"],
          (said, log()[-900:]))
    desk("try { window.desktopClient = 1 } catch (e) {} try { delete window.desktopClient } catch (e) {} 0")
    check("what the app can do is told, and cannot be changed", desk("[desktopClient.can, Object.isFrozen(desktopClient.can)]") == [["lock", "keys-1225", "web", "support", "over-web", "put-away", "report", "full-rights"], True], desk("desktopClient.can"))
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


def report_error(wc):
    """"Report error": a grey picture with the fixed words drawn again, whatever the Desk says of the page, and no picture of the page is taken. The ERP is a stand-in."""
    main.run("""(() => { it.photos = 0; const w = it.desk.webContents, was = w.capturePage.bind(w); w.capturePage = (...a) => { it.photos++; return was(...a); }; it.reported = []; it.postReportWas = it.postReport;
      it.postReport = async (call, body) => { it.reported.push([call, body]); return call === 'open' ? { ok: true, case: 'W-1042', state: 'open', joined: false } : { ok: true }; }; })()""")
    desk("""(() => { const d = document.createElement('div'); d.id = 'seen'; d.style = 'position:fixed;left:100px;top:100px;width:200px;height:100px;background:#f00;z-index:2147483647'; document.body.append(d);
      window.reports = []; desktopClient.on('report', e => window.reports.push(e)); })()""")
    time.sleep(1)
    ask = """desktopClient.report({id: '%s', kind: 'page_not_open', page: '%s', code: 'NO_ANSWER', message: 'The page of %s did not open.', all: %s, names: [],
      boxes: [[100, 100, 100, 100].map(n => Math.round(n * devicePixelRatio))], message_box: [20, 20, 600, 40], labels: [{text: 'Try again', box: [20, 80, 200, 40]}, {text: 'Somebody', box: [20, 140, 200, 40]}]})"""
    def sent(number, page, whole):
        said = desk(ask % (number * 32, page, sites.user, whole))
        check(f"{page}: the picture is taken", said == {"ok": True}, said)
        check(f"{page}: the report, its picture and its log go to the ERP", until(lambda: main.run("it.reported.map(r => r[0] + ' ' + (r[1].part || ''))") == ["open ", "attach picture", "attach log"], 20), main.run("it.reported.map(r => r[0])"))
        check(f"{page}: the Desk hears the case", until(lambda: {"id": number * 32, "state": "sent", "case": "W-1042"} in desk("window.reports"), 5), desk("window.reports"))
        report = json.loads(main.run("it.reported[0][1].report"))
        check(f"{page}: no name in the sentence", sites.user not in report["message"] and "did not open." in report["message"], report["message"])
        log_ = main.run("Buffer.from(it.reported[2][1].data, 'base64').toString('utf8')")
        check(f"{page}: the log is there, without the person", "start:" in log_ and sites.user not in log_, len(log_))
        # [blue, green, red] of points, counted in the Desk's own pixels
        points = main.run("""(() => { const { nativeImage, screen } = require('electron'), i = nativeImage.createFromBuffer(Buffer.from(it.reported[1][1].data, 'base64')), { width } = i.getSize(), b = i.toBitmap(),
          s = width / it.desk.getBounds().width; return [[150, 150], [250, 150], [8, 400]].map(([x, y]) => { const at = (Math.round(y * s) * width + Math.round(x * s)) * 4; return [b[at], b[at + 1], b[at + 2]]; }); })()""")
        main.run("it.reported.length = 0")
        return points
    near = lambda point, want: all(abs(a - b) < 25 for a, b in zip(point, want))
    grey = [0x9a] * 3
    for number, page in (("a", "windows.start"), ("b", "desk.not_opened"), ("c", "desk.mail")):
        points = sent(number, page, "false")
        check(f"{page}: the picture is grey, whatever the Desk says", all(near(p, grey) for p in points), points)
    check("no picture of the page was taken", main.run("it.photos") == 0, main.run("it.photos"))
    check("nothing of a sent report stays", until(lambda: main.run("require('node:fs').readdirSync(it.reports.folder)") == ["key"], 5))
    # one that waits is told to the Desk that is loaded again, and then its case
    main.run("(() => { it.reported.length = 0; it.postReport = async () => null; })()")
    check("one that waits is taken", desk(ask % ("d" * 32, "desk.mail", sites.user, "true")) == {"ok": True})
    hear = "window.reports = window.reports || (() => { const all = []; desktopClient.on('report', e => all.push(e)); return all; })()"
    check("it waits", until(lambda: {"id": "d" * 32, "state": "waiting", "case": ""} in desk(hear), 10), desk(hear))
    main.run("(() => { it.loadDesk() })()")
    check("the Desk that was loaded again hears that it waits", until(lambda: desk("!document.getElementById('seen')") and {"id": "d" * 32, "state": "waiting", "case": ""} in desk(hear), 20), desk(hear))
    main.run("(() => { it.postReport = async call => call === 'open' ? { ok: true, case: 'W-1043' } : { ok: true }; it.reports.soon(); })()")
    check("and then its case", until(lambda: {"id": "d" * 32, "state": "sent", "case": "W-1043"} in desk(hear), 10), desk(hear))
    main.run("(() => { it.postReport = it.postReportWas; })()")
    desk("""(() => { window.failed = []; desktopClient.on('frame', e => window.failed.push(e));
      for (const [name, src] of [['other', 'https://other.example.com/f'], ['works', 'https://app.example.com/late?after=0&name=a&value=b'], ['down', 'https://app.example.com/down?secret=1'], ['gone', 'https://app.example.com/gone?secret=1']])
        { const f = document.createElement('iframe'); f.className = 'down'; f.name = 'place-holder-' + name; f.src = src; document.body.append(f); } })()""")
    want = [{"origin": "https://app.example.com", "code": "SERVER_ERROR", "frame": "place-holder-down"}, {"origin": "https://app.example.com", "code": "NO_ANSWER", "frame": "place-holder-gone"}]
    failed = lambda: sorted(desk("window.failed"), key=lambda f: f["frame"])
    check("a page inside the Desk that answers 502 and one without an answer are told: which frame, never the path", until(lambda: failed() == want, 15), failed())
    time.sleep(2)
    check("one that works and one that we refused are not", failed() == want, failed())
    desk("document.querySelectorAll('iframe.down').forEach(f => f.remove())")


def strip(wc):
    """Where the Desk begins."""
    return round(main.run("it.deskTop") * main.run("electron.screen.getPrimaryDisplay().scaleFactor"))


DESK_KEYS = {"ctrl+tab": "tab-next", "ctrl+shift+tab": "tab-previous", "ctrl+grave": "app-next", "ctrl+shift+grave": "app-previous", "ctrl+place": "app-next",
             "alt+space": "commands", "alt+home": "home", "alt+grave": "home", "alt+place": "home"}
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
            check(f"{where}: {combo} is {word}, once, and no page gets the key", got == ([word] + ["ctrl-up"] * combo.startswith("ctrl"), [], []), got)
        menu = [h for h in win.windows() if win.class_of(h) == "#32768"] + [h for h in win.windows(wc.process.pid) if h != wc.window]
        check(f"{where}: Alt+Space opens no menu of the window", not menu)
        got = typed("ctrl+tab+tab")
        check(f"{where}: held down it goes on", got[0] == ["tab-next", "tab-next", "ctrl-up"], got)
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
    time.sleep(1)
    menu = lambda: [h for h in win.windows(wc.process.pid) if h != wc.window]      # the engine draws it itself
    check("the right mouse button on nothing opens no menu", not menu())
    desk("document.body.insertAdjacentHTML('beforeend', '<input id=box value=text style=\"position:fixed;left:600px;top:20px;width:200px;height:40px\">'); 0")
    win.click(700, top + 40, 8)
    found = until(menu, 5)
    said = win.names(found[0]) if found else []
    picture("3-menu")
    check("in a field it has Paste, and no Reload", any("Paste" in n for n in said) and not any("Reload" in n or "Inspect" in n for n in said), said)
    win.press("escape")
    time.sleep(0.5)
    desk("document.getElementById('box').remove(); 0")


# The combinations of the box "Shortcuts" (erpnext_drive_integrations/portal/shortcuts.json) that belong to a page, and those waiting for the owner's yes:
# as the box writes them -> (pressed here, what the page hears). tests/test_desk_shortcuts.py fails for a line that is neither here nor below.
APP_KEYS = {
    "Alt + ;": ("alt+semicolon", "alt+;"), "Ctrl + D": ("ctrl+d", "ctrl+d"), "Alt + Page Up": ("alt+pageup", "alt+pageup"), "Alt + Page Down": ("alt+pagedown", "alt+pagedown"), "Alt + Down": ("alt+down", "alt+arrowdown"),
    "/": ("slash", "/"), "C": ("c", "c"), "R": ("r", "r"), "A": ("a", "a"), "Delete": ("delete", "delete"), "Ctrl + Enter": ("ctrl+enter", "ctrl+enter"), "Ctrl + K": ("ctrl+k", "ctrl+k"), "Alt + Up": ("alt+up", "alt+arrowup"),
    "Ctrl + Shift + U": ("ctrl+shift+u", "ctrl+shift+u"), "Up": ("up", "arrowup"), "M": ("m", "m"), "Ctrl + A": ("ctrl+a", "ctrl+a"), "Ctrl + C": ("ctrl+c", "ctrl+c"), "Ctrl + X": ("ctrl+x", "ctrl+x"), "Ctrl + V": ("ctrl+v", "ctrl+v"), "Space": ("space", " ")}
# The others of the box, and the check that presses them.
KEYS_ELSEWHERE = {"Ctrl + `": "keys", "Ctrl + Tab": "keys", "Shift with either": "keys", "Alt + Space": "keys", "Alt + `": "keys", "Arrows, then Enter (Ctrl held)": "popups", "Esc": "esc_twice", "Esc twice": "esc_twice",
                  "Ctrl + F": "find_and_zoom", "Ctrl + plus": "find_and_zoom", "Ctrl + minus": "find_and_zoom", "Ctrl + 0": "find_and_zoom", "Ctrl + P": "printing"}


def app_keys(wc):
    """The keys of Mail, Chat, Drive and the editor come to their page: each once, and to nobody else. What the page then does is the application's own."""
    top = strip(wc)
    bare = lambda all_: [k for k in all_ if not k.startswith("up ") and k.split("+")[-1] not in ("control", "alt", "shift")]
    # Windows' window for choosing a file (Chat) comes only from the application itself.
    ours = lambda: len(win.windows(wc.process.pid))
    sites.run("frame", "document.body.insertAdjacentHTML('beforeend', '<p id=line style=\"position:fixed;left:20px;top:100px\">some words</p><textarea id=field style=\"position:fixed;left:200px;top:100px;width:150px;height:60px\"></textarea>'); 0")
    win.click(150, top + 370)
    before = loads()
    for name, (combo, hears) in APP_KEYS.items():
        desk("got.length = 0; keys.length = 0; 0")
        sites.run("frame", "keys.length = 0; 0")
        win.press(combo)
        got = until(lambda: bare(sites.run("frame", "keys")), 3)
        time.sleep(0.2)
        got = bare(sites.run("frame", "keys")), bare(desk("keys")), words()
        check(f"{name} comes to the application, once, and to nobody else", got == ([hears], [], []) and loads() == before and ours() == 1, (got, ours()))
    # A page that takes a key only while nobody types: a field gets the letters as text. Copy, cut and paste are the field's, and with words selected the engine's.
    value = lambda: sites.run("frame", "document.getElementById('field').value")
    win.click(290, top + 325)
    for key in ("c", "r", "a", "slash", "space", "m"):
        win.press(key)
    check("somebody types: the letters are text", until(lambda: value() == "cra/ m", 3), value())
    for combo, then in (("ctrl+a", "cra/ m"), ("ctrl+x", ""), ("ctrl+v", "cra/ m"), ("ctrl+v", "cra/ mcra/ m")):
        win.press(combo)
        check(f"in a field {combo} does what it does everywhere", until(lambda: value() == then, 3), value())
    sites.run("frame", "document.getElementById('field').blur(); getSelection().selectAllChildren(document.getElementById('line')); 0")
    win.press("ctrl+c")
    time.sleep(0.3)
    check("words that are selected stay selected for the page to see", sites.run("frame", "getSelection().type") == "Range")
    sites.run("frame", "document.getElementById('field').value = ''; document.getElementById('field').focus(); 0")
    win.press("ctrl+v")
    check("and are copied", until(lambda: value() == "some words", 3), value())
    sites.run("frame", "for (const id of ['line', 'field']) document.getElementById(id).remove(); getSelection().removeAllRanges(); 0")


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
    check("and the Desk was told once", words() == ["app-next", "ctrl-up"], words())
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
            opened = lambda: [g[1] for g in desk("got") if g[0] == "open-link"]
            check("a script that leaves the Desk after a click: the question comes, and its first answer keeps the work", opened() == [] and safe(), opened())
            win.click(*places[who])
            question = lambda: [h for h in win.windows(wc.process.pid) if win.class_of(h) == "#32770" and h == win.user32.GetForegroundWindow()]
            check("the question once more", until(question, 10), [(win.class_of(h), win.text_of(h)) for h in win.windows(wc.process.pid)])
            time.sleep(1)
            win.press("tab")
            time.sleep(0.3)
            win.press("enter")
            if not check("answered once for the Desk and the app in it", time.sleep(1) is None and until(lambda: not question(), 3)):
                win.press("escape")      # a box that stays would stop the whole program
            check("the other answer opens the page in the running Desk, and the work stays too", until(lambda: opened() == [page], 5) and safe(), opened())
        got = link(who, "https://desk.example.com/app?x=1", "_top")
        check(f"{who}: a link to the Desk itself does nothing", got == [] and safe(), (got, before, loads()))
        at = len(log())
        got = link(who, "https://desk.example.com/me", "_blank")
        check(f"{who}: a page the Desk has no place for: no window, no file", got == [] and logged("window: a page the Desk has no place for", at) and safe(), log()[at:])
        at, name = len(log()), "wc-" + secrets.token_hex(4)
        got = link(who, f"https://desk.example.com/api/method/pdf?{name}", "_blank")
        check(f"{who}: a PDF goes to the Desk as a file", until(lambda: came(name) == [[f"{name}.pdf", "https://desk.example.com", 15]]) and got == [] and safe(), (came(), log()[at:]))
        sent = "wc-" + secrets.token_hex(12)
        got = link(who, f"https://desk.example.com/received-file?id={sent}", "_blank")
        check(f"{who}: a file somebody sent goes to the Desk as a file", until(lambda: came(sent) == [[f"{sent}.csv", "https://desk.example.com", 5]]) and got == [] and safe(), (came(), got))
        for state in ("archived", "ended"):
            path = f"/received-file?id={state}-{secrets.token_hex(12)}"
            link(who, "https://desk.example.com" + path, "_blank")
            check(f"{who}: one that is {state} opens its page in the Desk", until(lambda: [g[1] for g in desk("got") if g[0] == "open-link"] == [{"path": path}], 5) and safe(), desk("got"))
        at = len(log())
        link(who, "https://other.example.com/x", "_blank")
        check(f"{who}: another website: the Desk hears its host", until(lambda: ["web", {"type": "blocked", "host": "other.example.com"}] in desk("got"), 5) and safe(), (desk("got"), log()[at:]))
    picture("4-one-window")
    for h in win.windows(wc.process.pid):
        print("  window", win.class_of(h), win.text_of(h))

    # What the business system prints from "a new window".
    at = len(log())
    got = go("frame", "e.preventDefault(); window.answer = String(window.open())")
    check("an empty window of another site is refused", sites.run("frame", "window.answer") == "null" and logged("window: a page's own window was refused", at) and safe(), log()[at:])
    go("desk", "e.preventDefault(); window.answer = !!window.open('https://desk.example.com/api/method/pdf?x')")
    check("the business system does not ask for pop-ups", desk("window.answer") is True and safe())
    for name, js in (("a page it writes itself", "const p = window.open(); p.document.write('<title>r</title><p>A report</p>'); p.document.close()"),
                     ("its page for paper", "window.open('/printview?doctype=x')")):
        desk(f"document.getElementById('do').onclick = (e) => {{ e.preventDefault(); {js} }}; 0")
        win.click(*places["desk"])
        # Not asked in the page: it stands still while a print from a script is open.
        if not check(f"{name}: Windows' print window comes, and no other", until(print_window, 30), [(win.class_of(h), win.text_of(h)) for h in win.windows()]):
            picture("4-no-print")
            continue
        time.sleep(1)
        picture("4-print-" + name.split()[-1])
        win.press("escape")
        check(f"{name}: and goes again, once", until(lambda: not print_window(), 10) and time.sleep(2) is None and not print_window())
    check("the Desk still answers, with its work", desk("1 + 1") == 2 and safe())


def ends_in_print(wc):
    """Work that is not saved, in the Desk and in a frame, and Windows' print window: Windows shuts down all the same."""
    win.click(220, strip(wc) + 350)
    win.press("ctrl+p")
    check("the print window is open when Windows shuts down", until(print_window, 40))
    check("the program knows of it as an open box", main.run("it.boxes.open") is True)
    time.sleep(35)
    kept = root / "data" / "faults.json"
    check("35 seconds later no page counts as hung", "page: slow to answer" not in log()[-400:] and "page_hung" not in (kept.read_text() if kept.exists() else ""))


def print_window():
    """Windows' own, over ours."""
    return [h for h in win.windows() if win.class_of(h) == "#32770" and win.text_of(h).startswith("Print")]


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
    check("the sign-in service learns from the first page on which program asks", sites.cookies.get("sso.example.com") and all("unformat_client=desktop" in x for x in sites.cookies["sso.example.com"]), sites.cookies)
    check("and no other site does", not any("unformat_client" in x for host, all_ in sites.cookies.items() if host != "sso.example.com" for x in all_), sites.cookies)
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


def in_downloads(name):
    return [p.name for p in downloads.iterdir() if name in p.name] if downloads.exists() else []


def came(name=None):
    """The files that the Desk was given: [name, where from, size]."""
    return [[g[1].get("name"), "/".join(str(g[1].get("from")).split("/")[:3]), g[1].get("size")] for g in desk("got") if g[0] == "download" and (name is None or name in str(g[1].get("name")))]


def files(wc):
    """Every file goes to the Desk as bytes; the PC's disk gets none."""
    name, before = f"wc-{secrets.token_hex(4)}", in_downloads("")
    ours = "https://desk.example.com"
    desk("got.length = 0; var a = document.createElement('a'); document.body.append(a); 0")
    desk(f"a.href = '{ours}/{name}.csv'; a.click(); 0")
    check("a download goes to the Desk", until(lambda: came(name) == [[f"{name}.csv", ours, 5]]), (came(), log()[-300:]))
    check("with the path it came from", [g[1]["from"] for g in desk("got") if g[0] == "download"] == [f"{ours}/{name}.csv"], desk("got"))
    desk(f"a.href = '{ours}/{name}-named'; a.download = '{name}-n.csv'; a.click(); a.removeAttribute('download'); 0")
    check("a page that a link names as a file", until(lambda: came(name + "-n")), (came(), log()[-300:]))
    desk(f"a.href = URL.createObjectURL(new Blob(['abc'])); a.download = '{name}-b.csv'; a.click(); URL.revokeObjectURL(a.href); a.removeAttribute('download'); 0")
    check("a file that the Desk makes itself", until(lambda: came(name + "-b") == [[f"{name}-b.csv", ours, 3]]), came())
    desk(f"{{const d = document.createElement('a'); d.href = 'data:text/plain,abcd'; d.download = '{name}-d.txt'; d.dispatchEvent(new MouseEvent('click'))}} 0")
    check("also from a link that is in no page", until(lambda: came(name + "-d") == [[f"{name}-d.txt", ours, 4]]), came())
    sites.run("frame", f"{{const a = document.createElement('a'); a.href = '/{name}-f.csv'; document.body.append(a); a.click()}} 0")
    check("from an app's frame", until(lambda: came(name + "-f") == [[f"{name}-f.csv", "https://app.example.com", 5]]), (came(), log()[-300:]))
    desk("{const f = document.createElement('form'); f.method = 'post'; f.action = '/make'; f.innerHTML = '<input name=x value=1>'; document.body.append(f); f.submit()} 0")
    check("the answer to a form", until(lambda: came("post.csv") == [["post.csv", ours, 5]]), (came(), log()[-300:]))
    size = 64 * 65536
    desk(f"a.href = '{ours}/{name}-slow.csv'; a.click(); 0")
    check("a large one, whole", until(lambda: came(name + "-slow") == [[f"{name}-slow.csv", ours, size]], 40), (came(), log()[-300:]))
    check("the page is still there", desk("1 + 1") == 2)
    check("no file came into Downloads, nor a part of one", in_downloads("") == before, set(in_downloads("")) - set(before))
    check("and our own folder is empty", until(lambda: not list((root / "data" / "drop").iterdir()), 5), list((root / "data" / "drop").iterdir()))

    blocked = "This file was blocked. It is not from one of our sites."
    at = len(log())
    desk(f"a.href = 'https://other.example.com/{name}-x.csv'; a.download = '{name}-x.csv'; a.click(); a.removeAttribute('download'); 0")
    check("a download from another site is blocked", logged("download: blocked, not from one of our sites", at) or logged("site: blocked in a page, outside", at, 1) or logged("site: a link to another website", at, 1), log()[at:])
    link = lambda site: desk(f"a.href = 'https://{site}.example.com/{name}-y.csv'; a.textContent = 'x'; a.style = 'position:fixed;left:200px;top:20px;width:200px;height:40px;z-index:9;background:#ddd'; 0")
    for site in ("other", "desk"):
        at = len(log())
        link(site)
        win.alt_click(300, strip(wc) + 40)
        if site == "other":
            check("the same with the engine's own download of a link", logged("download: blocked, not from one of our sites", at), log()[at:])
            check("the note says that it was blocked", until(lambda: win.named(wc.window, blocked), 10))
            picture("4-blocked")
            check("its Close takes it away, not the window", wc.press_button("Close") and until(lambda: not win.named(wc.window, blocked), 5) and not wc.away())
        else:
            check("which works for our own site", until(lambda: came(name + "-y") == [[f"{name}-y.csv", ours, 5]]), (came(), log()[at:]))
    check("nothing was asked of the other site", not any(a.startswith("other.") for a in node.asked), node.asked)
    desk("a.style = ''; a.textContent = ''; 0")
    for kind in ("url", "lnk", "library-ms", "theme"):
        at = len(log())
        desk(f"got.length = 0; a.href = '{ours}/{name}.{kind}'; a.click(); 0")
        check(f"a .{kind}, for which Explorer may ask a server, is blocked, and the Desk is told", logged("download: blocked, a type that reaches out", at) and until(lambda: ["download", {"name": f"{name}.{kind}", "blocked": True}] in desk("got"), 5), (desk("got"), log()[at:]))
    at = len(log())
    desk(f"a.href = '{ours}/{name}-gone.csv?broken'; a.click(); 0")
    check("one that breaks off: the note says so", until(lambda: win.named(wc.window, "The file was not downloaded. Try again."), 20) and logged("download: did not finish", at), log()[at:])
    check("still nothing in Downloads", in_downloads("") == before, set(in_downloads("")) - set(before))
    time.sleep(1)


def pdf(wc):
    """The engine's own PDF reader, and its button to save."""
    desk("{const f = document.createElement('iframe'); f.id = 'reader'; f.src = '/api/method/pdf?read'; f.style = 'position:fixed;left:650px;top:200px;width:600px;height:400px'; document.body.append(f)} 0")
    time.sleep(4)
    picture("4-pdf")
    check("a PDF shows in the Desk", main.run("it.desk.webContents.mainFrame.framesInSubtree.some((f) => f.url.startsWith('chrome-extension://'))") is True, main.run("it.desk.webContents.mainFrame.framesInSubtree.map((f) => f.url)"))
    desk("document.getElementById('reader').remove(); 0")


def files_and_sign_out(wc):
    """The next person gets nothing of the files of the one before, also none that comes later."""
    fetch = "for (const [f, d] of %s) { const a = document.createElement('a'); a.href = 'https://desk.example.com/' + f; if (d) a.download = f; document.body.append(a); a.click(); await new Promise((r) => setTimeout(r, 700)); }"
    ways = {"the Desk's own sign-out": ("desktopClient.signedOut(); 0", True), "a session that ended": ("location.href = '/login'; 0", False)}
    for way, (leave, stays) in ways.items():
        sites.jobs.pop("login", None)
        name, at, load = f"wc-{secrets.token_hex(4)}", len(log()), sites.loads.get("desk")
        desk("setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        until(lambda: sites.loads.get("desk") != load)
        time.sleep(1)
        desk("(async () => { " + fetch % f"[['{name}-done.csv', 0], ['{name}-slow.csv', 0]]" + " })(); 0")
        check(f"{way}: one file is there", until(lambda: len(came(name)) == 1), (came(), log()[at:]))
        desk(leave)
        if stays:
            desk("(async () => { " + fetch % f"[['{name}-after.csv', 0]]" + " })(); 0")
            time.sleep(1)
            check(f"{way}: none begins after it", not came(name + "-after"), came())
            desk("setTimeout(() => { location.href = '/login' }, 100); 0")
        until(lambda: "login" in sites.jobs)
        load = sites.loads.get("desk")
        sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        check(f"{way}: another signs in", until(lambda: sites.loads.get("desk") != load))
        time.sleep(20)
        check(f"{way}: no file of the one before in their time", came() == [] and not in_downloads(name), (came(), log()[at:]))
        desk("(async () => { " + fetch % f"[['{name}-new.csv', 0]]" + " })(); 0")
        check(f"{way}: their own files come", until(lambda: came(name + "-new")), (came(), log()[at:]))


def leaves_nothing(wc):
    """The next person at this PC finds nothing of the one before: not on the disk, not in the pages."""
    text, mine = secrets.token_hex(8), secrets.token_hex(8)
    profile = root / "data" / "browser"
    shut = set()      # files that the engine lets nobody read while it runs

    def on_disk(what):
        found = []
        for p in profile.rglob("*"):
            try:
                if p.is_file() and any(w in p.read_bytes() for w in (what.encode(), what.encode("utf-16-le"))):
                    found.append(str(p.relative_to(profile)))
            except FileNotFoundError:
                pass
            except PermissionError:
                shut.add(p.name)
        return found
    desk("{const f = document.createElement('iframe'); f.src = '/opened?%s'; document.body.append(f)} 0" % text)
    check("an attachment is opened", desk(f"fetch('/opened?{text}').then((r) => r.text()).then((t) => t.slice(0, 7))") == "INSIDE-")
    time.sleep(3)
    check("no copy of it on the disk", not on_disk("INSIDE-" + text.upper()), on_disk("INSIDE-" + text.upper()))
    keep = """(async () => { localStorage.who = '%s'; sessionStorage.who = '%s'; document.cookie = 'who=%s; path=/; max-age=9999'; document.cookie = 'cloud_logout_epoch=abc; path=/; max-age=9999';
      await new Promise((d) => { const o = indexedDB.open('who'); o.onupgradeneeded = () => o.result.createObjectStore('x').put('%s', 1); o.onsuccess = () => { o.result.close(); d() } });
      await (await caches.open('who')).put('/who', new Response('%s')); return 1 })()""" % ((mine,) * 5)
    has = """(async () => [localStorage.who || '', sessionStorage.who || '', document.cookie.split('; ').filter((c) => !/^(cloud_logout_epoch|fresh)=/.test(c)).join(), (await indexedDB.databases()).length, (await caches.keys()).length])()"""
    check("a page of ours keeps things", desk(keep) == 1 and desk(has)[:2] == [mine, mine], desk(has))
    sites.run("frame", "localStorage.who = '%s'; document.cookie = 'who=%s; path=/; max-age=9999'; 0" % (mine, mine))
    desk("setTimeout(() => location.reload(), 100); 0")
    load = sites.loads.get("desk")
    until(lambda: sites.loads.get("desk") != load)
    time.sleep(4)
    check("they stay while the person works, also when the Desk loads again", desk(has)[:2] == [mine, mine] and main.run("it.holds && !it.due") is True, desk(has))
    def comes_back(js="location.href = '/login'"):
        """The Desk is left without a word and comes back within the 3 seconds."""
        sites.jobs.pop("login", None)
        desk("setTimeout(() => { %s }, 100); 0" % js)
        until(lambda: "login" in sites.jobs)
        load = sites.loads.get("desk")
        sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        until(lambda: sites.loads.get("desk") != load)
        time.sleep(5)

    comes_back()
    check("the same person comes back by the sign-in: everything stays", desk(has)[0] == mine and main.run("it.holds && !it.due") is True, desk(has))
    sites.user = "two"
    comes_back()
    check("another person comes back, and nobody said that the first one left: wiped", desk(has)[0] == "" and main.run("it.holds && !it.due") is True, desk(has))

    mark = root / "data" / "signed-out"
    desk(keep)
    comes_back("desktopClient.signedOut(); location.href = '/login'")
    check("after a wipe, the mark goes", main.run("it.holds && !it.due") is True and not mark.exists() and desk(has)[0] == "", (mark.exists(), desk(has)))

    # The Desk has not finished loading (a slow frame) when somebody signs out, or a pause comes: what they kept is known all the same.
    def slowly(user):
        sites.slow, sites.user = True, user
        load = sites.loads.get("desk")
        sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        until(lambda: sites.loads.get("desk") != load)
        desk(keep)
        still = desk("document.readyState") != "complete"
        sites.slow = False
        return still

    def wiped():
        """Whoever comes while the wipe still runs gets the Desk a second time, and what a check asked the first page is lost with it."""
        time.sleep(1)
        until(lambda: main.run("!it.due && !it.wiping && !it.holds") is True, 20)

    def signs_out(js):
        sites.jobs.pop("login", None)
        desk("setTimeout(() => { %s }, 100); 0" % js)
        until(lambda: "login" in sites.jobs)

    def next_one(user):
        sites.user = user
        load = sites.loads.get("desk")
        sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        return finds(load)

    def finds(load):
        until(lambda: sites.loads.get("desk") != load, 40)
        time.sleep(5)
        until(lambda: main.run(SETTLED) is True, 20)
        got = desk(has)
        return got[0] == got[1] == "" and "who=" not in got[2] and got[3:] == [0, 0], got

    word = "desktopClient.signedOut(); location.href = '/login'"
    for name, js, rest in (("the next one is quick", word, 0), ("the next one comes later", word, 6), ("nobody said so", "location.href = '/login'", 0)):
        signs_out(word)
        wiped()
        check(f"a sign-out before the Desk has finished, {name}: it had not", slowly("slow") and main.run("!it.due && !it.wiping") is True)
        signs_out(js)
        time.sleep(rest)
        nothing, got = next_one("after")
        check(f"a sign-out before the Desk has finished, {name}: nothing of the first one is left", nothing, got)
    pauses = "(() => { it.state.paused = %s; it.stop(); it.state.retryAt = 0; it.refresh() })()"
    for user in ("slow", "after"):
        signs_out(word)
        wiped()
        slowly("slow")
        main.run(pauses % "true")
        time.sleep(1)
        sites.user, load = user, sites.loads.get("desk")
        main.run(pauses % "false")
        nothing, got = finds(load)
        check(f"a pause before the Desk has finished, then {user}: " + ("it is all there" if user == "slow" else "nothing of the first one is left"), got[0] == mine if user == "slow" else nothing, got)

    # The page of the one who left is still in the window when the Desk comes again, and goes on writing: as it goes away, or all the time.
    writes = """(async () => { const open = () => new Promise((d) => { const o = indexedDB.open('late'); o.onupgradeneeded = () => o.result.createObjectStore('x'); o.onsuccess = () => d(o.result); o.onerror = () => d(null) });
      const put = (db) => { try { localStorage.late = '%s' } catch {} try { db.transaction('x', 'readwrite').objectStore('x').put('%s', 'late') } catch {} };
      const db = await open(); %%s; return 1 })()""" % (mine, mine)
    late = "(async () => [localStorage.late || '', (await indexedDB.databases()).map((d) => d.name).join()])()"

    def comes_again(user, before=""):
        desk(f"desktopClient.signedOut(); {before} 0")
        time.sleep(1)
        sites.user, load, frame = user, sites.loads.get("desk"), sites.loads.get("frame")
        main.run("(() => { it.loadDesk() })()")
        nothing, got = finds(load)
        until(lambda: sites.loads.get("frame") != frame)
        return nothing, got

    for n, (name, how) in enumerate((("as it goes away", "addEventListener('pagehide', () => put(db))"), ("every few milliseconds", "setInterval(async () => { put(db); const x = await open(); put(x); x && x.close() }, 5)"))):
        check(f"a page writes {name}: it does", desk(writes % how) == 1 and sites.run("frame", writes % how) == 1)
        nothing, got = comes_again(f"next{n}")
        there = [desk(late), sites.run("frame", late)]
        check(f"a page writes {name}: nothing of it is left, in the Desk or in another site's frame", nothing and there == [["", ""], ["", ""]], (got, there))
    main.run("(() => { it.asked = 0; it.askLeave = () => { it.asked++; return false } })()")
    desk("addEventListener('beforeunload', (e) => { e.preventDefault(); e.returnValue = 'x' }); 0")
    main.run("it.desk.webContents.sendInputEvent({type: 'mouseDown', x: 700, y: 400, button: 'left', clickCount: 1})")
    main.run("it.desk.webContents.sendInputEvent({type: 'mouseUp', x: 700, y: 400, button: 'left', clickCount: 1})")
    desk(keep)
    nothing, got = comes_again("next2")
    check("a page of the one who left wants to stay: no question comes, and it is wiped", nothing and main.run("it.asked") == 0, (got, main.run("it.asked")))
    main.run("(() => { delete it.askLeave })()")
    desk(keep)
    nothing, got = comes_again("next3", "setTimeout(() => { for (;;); }, 300);")
    check("a page of the one who left does not answer: it is wiped all the same", nothing, got)

    # Somebody signs in and out again while the wipe for the one before still runs.
    main.run("(() => { const was = it.session.clearStorageData.bind(it.session); it.session.clearStorageData = (o) => was(o).then(() => new Promise((d) => setTimeout(d, 5000))) })()")
    signs_out(word)
    until(lambda: main.run("!!it.wiping") is True, 10)
    time.sleep(1)
    sites.user, load = "quick", sites.loads.get("desk")
    sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
    until(lambda: sites.loads.get("desk") != load)
    desk(keep)
    during = main.run("!!it.wiping")
    load = sites.loads.get("desk")
    desk("desktopClient.signedOut(); 0")
    sites.user = "after"
    main.run("(() => { delete it.session.clearStorageData })()")
    nothing, got = finds(load)
    check("a sign-out while a wipe still runs: nothing of that one is left either", during is True and nothing, (during, got))

    # An answer to the one before that comes late sets their sign-in again: before the wipe, or after it.
    late_answer = "fetch('/late?after=%s&name=%s&value=%s', {keepalive: true}).catch(() => 0); 0"
    value = lambda name: main.run("it.session.cookies.get({name: '%s'}).then((l) => l.map((c) => c.value).join())" % name)
    for after, when in ((1.5, "before the wipe"), (7, "after the wipe")):
        until(lambda: main.run(SETTLED) is True, 20)
        his = value("sid")
        desk(late_answer % (after, "sid", his))
        sites.run("frame", late_answer % (after, "token", his))
        signs_out("location.href = '/login'")      # nobody said so
        time.sleep(after + 4)
        check(f"a late answer to the one who left, {when}: their sign-in does not come back", (value("sid"), value("token")) == ("", ""), (value("sid") != "", value("token") != ""))
        sites.opened.clear()
        nothing, got = next_one(f"after{after}")
        check(f"a late answer to the one who left, {when}: the next one is not in as them", nothing and his and not any(his in c for c in sites.opened), (got, sites.opened))
    # Somebody else is in by then: the page has gone on, and the answer comes only now.
    until(lambda: main.run(SETTLED) is True, 20)
    his = value("sid")
    desk(late_answer % (20, "token", his))
    began = time.monotonic()
    signs_out("location.href = '/login'")
    nothing, got = next_one("quick")
    soon = time.monotonic() - began
    time.sleep(max(0, 23 - soon))
    check("a late answer to the one who left, when the next one is in already: it sets nothing", soon < 19 and nothing and value("token") != his, (round(soon, 1), got, value("token") == his))
    # An app's frame is a process of its own and goes a moment later than the Desk: what it still asks for then is no newcomer's.
    until(lambda: main.run(SETTLED) is True, 20)
    sites.run("frame", late_answer % (0, "own", "while-here"))
    check("while the Desk is there, an app's frame can sign in", until(lambda: value("own") == "while-here", 10), value("own"))
    sites.run("frame", "addEventListener('pagehide', () => { %s }); 0" % (late_answer % (1, "token", "as-it-goes")))
    signs_out("location.href = '/login'")
    time.sleep(6)
    check("what an app's frame asks for as it goes brings no sign-in back", value("token") == "", value("token"))
    sites.run("login", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
    until(lambda: main.run(SETTLED) is True, 30)
    signs_out("location.href = '/login'")
    sites.run("login", late_answer % (0, "sid", "of-new"))
    time.sleep(6)
    check("the sign-in of the next one, begun before the wipe, stays", value("sid") == "of-new", value("sid"))
    next_one("new")

    # Somebody else's Desk is there by redirects alone, and a slow frame keeps it from finishing: it loads again before they have begun anything.
    until(lambda: main.run(SETTLED) is True, 20)
    desk(keep)
    sites.slow, sites.user, load = True, "typing", sites.loads.get("desk")
    sites.opened.clear()
    desk("setTimeout(() => location.reload(), 100); 0")
    until(lambda: sites.loads.get("desk") != load)
    soon = until(lambda: len(sites.opened) == 2, 8)      # the frame takes 15 seconds
    sites.slow = False
    until(lambda: main.run(SETTLED) is True, 40)
    check("another person's Desk with a slow frame loads again at once, not when they are at work", soon, len(sites.opened))
    nothing, got = finds(None)
    check("and only once, without anything of the first one", nothing and len(sites.opened) == 2, (got, len(sites.opened)))

    # A server that gives the next one the sign-in of the one who left: the Desk does not open as them, and does not load without end.
    sites.same = value("sid")
    desk("desktopClient.signedOut(); 0")
    sites.opened.clear()
    # The answer to "whose is it" takes 2 seconds here, so that one can look.
    main.run("(() => { it.persons = it.person; it.person = () => it.persons().then((w) => new Promise((d) => setTimeout(d, 2000, w))); it.loadDesk() })()")
    until(lambda: sites.opened and "desk.example.com/app" in str(main.run("it.desk.webContents.mainFrame.url")), 20)
    time.sleep(0.5)
    check("a page that may be the one before's is not seen until that is known", main.run("it.desk.getVisible()") is False and "/app" in main.run("it.desk.webContents.mainFrame.url"), main.run("[it.desk.getVisible(), it.desk.webContents.mainFrame.url]"))
    main.run("(() => { delete it.person })()")
    time.sleep(12)
    check("a server that gives out an old sign-in again: the Desk does not load without end", 2 <= len(sites.opened) <= 5, len(sites.opened))
    sites.same = ""
    check("and it comes when the server has a new one, and is seen", until(lambda: main.run(SETTLED) is True and main.run("it.desk.getVisible()") is True, 45), log()[-300:])
    time.sleep(1)

    # The engine does not let go of the cookies.
    main.run("(() => { const c = it.session.cookies; it.removes = c.remove; c.remove = () => Promise.reject(new Error('no')) })()")
    desk("desktopClient.signedOut(); 0")
    load, sites.user = sites.loads.get("desk"), "after"
    main.run("(() => { it.loadDesk() })()")
    time.sleep(12)
    check("while the last one's sign-in cannot be removed, the Desk does not open", sites.loads.get("desk") == load and main.run("it.state.deskFailed") is True, main.run("it.state.deskFailed"))
    main.run("(() => { it.session.cookies.remove = it.removes })()")
    nothing, got = finds(load)
    check("it opens when it can", nothing, got)

    # A pause comes while the last person's things are being wiped. (Two such calls follow each other, and a wipe has 10 seconds before the program starts again.)
    main.run("(() => { const was = it.session.clearStorageData.bind(it.session); it.session.clearStorageData = (o) => new Promise((d) => setTimeout(d, 2000)).then(() => was(o)) })()")
    desk("desktopClient.signedOut(); 0")
    load = sites.loads.get("desk")
    main.run("(() => { it.loadDesk(); setTimeout(() => { it.state.paused = true; it.stop(); it.refresh() }, 1000) })()")
    time.sleep(14)
    check("the Desk does not load under the page that says paused", sites.loads.get("desk") == load and main.run("it.desk.webContents.getURL()") == "about:blank" and main.run("it.wiping") is None, main.run("it.desk.webContents.getURL()"))
    main.run("(() => { delete it.session.clearStorageData; it.state.paused = false; it.state.retryAt = 0; it.refresh() })()")
    check("it comes back after the pause", until(lambda: sites.loads.get("desk") != load, 40) and until(lambda: main.run("it.holds && !it.due") is True, 10), log()[-300:])
    time.sleep(3)

    # The sign-in page had begun with a cookie of before: it begins again, unless somebody is at it.
    for touch in (True, False):
        main.run("it.session.cookies.set({url: 'https://sso.example.com/', name: 'old', value: '1', expirationDate: Date.now() / 1000 + 9999})")
        sites.jobs.pop("signin", None)
        time.sleep(0.5)
        at, load = len(log()), sites.loads.get("desk")
        desk("desktopClient.signedOut(); setTimeout(() => { location.href = 'https://sso.example.com/signin' }, 100); 0")
        until(lambda: "signin" in sites.jobs)
        if touch:
            main.run("it.desk.webContents.sendInputEvent({type: 'mouseDown', x: 700, y: 400, button: 'left', clickCount: 1})")      # Windows is locked by now: no real mouse
        logged("sign-out: what our sites kept is wiped", at)
        time.sleep(3)
        check("the sign-in page stays when somebody has clicked in it" if touch else "and begins again when nobody has", (sites.loads.get("desk") == load) is touch)
        if touch:
            sites.run("signin", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
            until(lambda: sites.loads.get("desk") != load)
        time.sleep(4)
    desk(keep)

    sites.jobs.pop("login", None)
    at = len(log())
    desk("desktopClient.signedOut(); 0")
    time.sleep(1.5)
    check("the sign-out still has what it needs", desk(has)[0] == mine, desk(has))
    desk("setTimeout(() => { location.href = '/login' }, 100); 0")
    until(lambda: "login" in sites.jobs)
    sites.run("login", "document.cookie = 'fresh=1; path=/; max-age=9999'; 0")
    check("then it is wiped", logged("sign-out: what our sites kept is wiped", at) and "not all of it" not in log()[at:] and until(lambda: main.run("!it.due && !it.holds") is True, 5), log()[-400:])
    time.sleep(1)
    got = sites.run("login", has)
    check("nothing is left in the pages", got == ["", "", "", 0, 0], got)
    names = main.run("it.session.cookies.get({}).then((l) => l.map((c) => c.name).sort())")
    check("what the new sign-in has set stays, and the marks that hold nobody's data", names == ["cloud_logout_epoch", "fresh", "unformat_client"], names)
    frame = main.run("it.session.cookies.get({url: 'https://app.example.com/'}).then((l) => l.length)")
    check("an app's too", frame == 0, frame)
    check("nothing of the attachment on the disk", not on_disk("INSIDE-" + text.upper()), on_disk("INSIDE-" + text.upper()))
    print("  in the engine's own records until the next start:", on_disk(mine))
    wc.session_ends()
    wc.ended()
    for seen in (sites.jobs, node.heard):
        seen.clear()
    sites.signs_in = True
    again = Wc()
    until(lambda: node.said("config"), 30)
    node.up()
    check("the next start begins with the sign-in", until(lambda: "login" in sites.jobs, 40), log()[-400:])
    time.sleep(4)
    check("and nothing of the last person is on the disk", not on_disk(mine) and not on_disk(text.upper()), (on_disk(mine), on_disk(text.upper())))
    sites.signs_in = False
    again.session_ends()
    check("it ends in order", again.ended() == 0)
    shut.clear()
    check("nor when every file can be read", not on_disk(mine) and not on_disk(text.upper()) and not shut, (on_disk(mine), on_disk(text.upper()), shut))

    # After a restart, straight to the Desk: the ERP's sign-in is the one of before, or somebody else's.
    for user, what in (("three", ""), ("three", mine), ("four", "")):
        for seen in (sites.jobs, node.heard):
            seen.clear()
        sites.user = user
        once = Wc()
        until(lambda: node.said("config"), 30)
        node.up()
        until(lambda: "desk" in sites.jobs, 40)
        time.sleep(6)
        until(lambda: main.run(SETTLED) is True, 20)
        got = desk(has)
        check("the ERP's sign-in is known", main.run("!!it.who.sid") is True, main.run("it.session.cookies.get({}).then((l) => l.map((c) => [c.name, c.domain, c.session]))"))
        check(f"a start straight into the Desk of {user}: " + ("what this person kept is there" if what else "nothing of anybody else"), got[0] == what, got)
        desk(keep)
        time.sleep(7)      # a page's own things are written some seconds later; nothing here says beforehand that Windows ends
        once.session_ends()
        once.ended()
    # Windows ends before the Desk of somebody else has finished; that one's sign-in is on the disk, the things are four's.
    sites.user = "five"
    for sites.slow in (True, False):
        for seen in (sites.jobs, node.heard):
            seen.clear()
        once = Wc()
        until(lambda: node.said("config"), 30)
        node.up()
        until(lambda: "desk" in sites.jobs, 40)
        time.sleep(3)
        if sites.slow:
            main.run("it.session.cookies.flushStore().then(() => 0)")
        else:
            time.sleep(3)
            until(lambda: main.run(SETTLED) is True, 20)
            got = desk(has)
            check("Windows ends before the Desk of another person has finished: nothing of the first one at the next start", got[0] == "", got)
        once.session_ends()
        once.ended()


def wipe_unfinished(_):
    """The engine does not clear what the last person kept: the program starts again, once, and the folder goes before the engine opens it."""
    mine, mark, folder = secrets.token_hex(8), root / "data" / "signed-out", root / "data" / "browser" / "Partitions" / "desk"
    keep = "(() => { localStorage.who = '%s'; return 1 })()" % mine
    stub = "(() => { it.session.clearStorageData = () => %s })()"
    hangs, fails = "new Promise(() => {})", "Promise.reject(new Error('no'))"
    alive = lambda pid: f'"{pid}"' in subprocess.run(["tasklist", "/fo", "csv", "/nh", "/fi", f"PID eq {pid}"], capture_output=True, text=True).stdout

    def starts(user):
        for seen in (sites.jobs, node.heard):
            seen.clear()
        sites.user = user
        wc = Wc()
        until(lambda: node.said("config"), 30)
        node.up()
        # Before its Desk is there the program still holds the person of the last start, and that looks settled too.
        until(lambda: "desk" in sites.jobs, 40)
        time.sleep(4)
        until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 40)
        time.sleep(1)
        check("somebody is at work", desk(keep) == 1)
        return wc

    def leaves(wc, how, user):
        """Gives whether the program ended and is there again by itself, before any Desk."""
        for seen in (node.heard, sites.opened):
            seen.clear()
        main.run(stub % how)
        desk("desktopClient.signedOut(); 0")
        sites.user = user
        main.run("(() => { it.loadDesk() })()")
        again = wc.ended(40) == 0 and until(lambda: node.said("config"), 30)
        return bool(again) and not sites.opened

    def ends():
        pid, window = main.run("process.pid"), main.run("it.hwnd()")
        win.user32.SendMessageW(int(re.sub(r"[^0-9]", "", str(window)) or 0), 0x16, 1, 0)
        until(lambda: not alive(pid), 20)

    # An outside website that the last person used counts as much as our own sites.
    bank = {"id": "bank", "name": "Example Bank", "url": "https://bank.example.com/bank", "hosts": ["bank.example.com"], "media": False, "upload": False, "download": False}
    ours, web = stub, stub.replace("it.session.clearStorageData", "it.outside.session.clearData")
    for name, how, stub in (("fails", fails, ours), ("never ends", hangs, ours), ("never ends for an outside website", hangs, web)):
        wc, at = starts("first"), len(log())
        if stub is web:
            desk(f"desktopClient.web.sites([{json.dumps(bank)}]); desktopClient.web.open('bank'); 0")
            check("an outside website is open", until(lambda: "bank" in sites.jobs, 20), log()[at:])
        check(f"a wipe that {name}: the program starts again, before any Desk", leaves(wc, how, "second"), (log()[at:], len(sites.opened)))
        node.up()
        until(lambda: main.run(SETTLED) is True, 40)
        kept = desk("localStorage.who || ''")
        check(f"a wipe that {name}: once, and the next one finds nothing", kept == "" and log()[at:].count("start: 0.1.0") == 1 and not mark.exists(), (kept, log()[at:]))
        ends()

    stub = ours
    # The folder cannot go either: something else holds a file in it.
    wc, at = starts("first"), len(log())
    with open(folder / "held.txt", "w") as held:
        held.write("x")
        held.flush()
        check("a folder that cannot go: the program starts again", leaves(wc, hangs, "second"), log()[at:])
        main.run(stub % hangs)
        node.up()
        time.sleep(30)
        check("a folder that cannot go, and a wipe that never ends: the Desk stays closed, and there is no second start",
              not sites.opened and main.run("it.state.deskFailed") is True and log()[at:].count("start: 0.1.0") == 1 and mark.exists(), (len(sites.opened), log()[at:]))
        main.run("(() => { delete it.session.clearStorageData })()")
        until(lambda: main.run(SETTLED) is True, 60)
        kept = desk("localStorage.who || ''")
        check("it opens as soon as the engine can clear it", kept == "" and len(sites.opened) == 1 and not mark.exists(), (kept, log()[at:]))
        ends()


def support_leaves(wc):
    """The Desk's page goes away while a helper looks on: the picture is covered at once, then the view is closed."""
    view = iter(range(1, 99))

    def begins():
        name = f"g{next(view)}"
        until(lambda: main.run("it.state.deskReady") is True, 40)
        time.sleep(1)
        node.say(t="support_ask", id=name, name="Support person")
        node.say(t="support_started", id=name, name="Support person")
        until(lambda: win.named(wc.window, "End now"), 15)
        time.sleep(1)
        desk("desktopClient.support.cover({seq: 1, all: false, boxes: []}); 0")
        check(f"{name}: the Desk is seen", until(lambda: node.said("support_cover") and node.said("support_cover")[-1]["all"] is False, 5), node.said("support_cover")[-2:])
        return name, len(node.heard)

    said = lambda since: [m["all"] if m["t"] == "support_cover" else "close" for m in list(node.heard)[since:] if m.get("t") in ("support_cover", "support_close")]

    def over(name):
        node.say(t="support_ended", id=name, reason="lost")
        check(f"{name}: the strip goes", until(lambda: not win.named(wc.window, "End now"), 10))

    name, since = begins()
    desk("history.pushState(1, '', '/app/other'); location.hash = 'x'; history.back(); 0")
    time.sleep(3)
    check("another address in the same page: still seen, nothing is closed", said(since) == [], said(since))
    desk("setTimeout(() => { location.href = '/x.csv' }, 100); 0")
    time.sleep(5)
    check("a download: seen again after it at the latest", "close" not in said(since) and said(since)[-1:] in ([], [False]), said(since))
    over(name)

    ways = {"a new document": lambda: desk("setTimeout(() => { location.href = '/page' }, 100); 0"),
            "the same page again": lambda: desk("setTimeout(() => location.reload(), 100); 0"),
            "a page whose process crashes": lambda: main.run("it.desk.webContents.forcefullyCrashRenderer()"),
            "a page that is closed": lambda: main.run("it.desk.webContents.close()"),
            "a page that does not answer": lambda: desk("setTimeout(() => { const end = Date.now() + 45000; while (Date.now() < end); }, 100); 0")}
    for way, leave in ways.items():
        name, since = begins()
        load = sites.loads.get("desk")
        leave()
        got = until(lambda: "close" in said(since) and said(since), 60) or said(since)
        first = got[: got.index("close")] if "close" in got else got
        check(f"{way}: covered at once, then closed", "close" in got and first[-1:] == [True] and got.count("close") == 1 and False not in got[got.index(True):], got)
        time.sleep(2)
        check(f"{way}: nothing is seen after it, and it is closed once", False not in said(since)[len(first):] and said(since).count("close") == 1, said(since))
        over(name)
        if way == "a new document":
            main.run("it.loadDesk()")
        if way == "a page that does not answer":
            time.sleep(20)
        else:
            check(f"{way}: the Desk is back", until(lambda: sites.loads.get("desk") != load, 60), log()[-400:])
        time.sleep(3)

    # The two faults of the Desk's page above are told to the ERP: from the main process, signed by the node, and as codes (src/faults.js).
    kept = "JSON.parse(require('node:fs').readFileSync(it.faults.file, 'utf8')).queue"
    kinds = lambda: main.run(f"{kept}.map(r => r.kind + ' ' + r.part)") or []
    check("a crash and a page that hangs wait to be reported", {"page_crashed desk", "page_hung desk"} <= set(kinds()), kinds())

    # The editor: a frame of the Desk, in one process with another frame that stands before it. First it hangs, then its process ends.
    editor = "web-apps/apps/doc"
    desk(f"const f = document.createElement('iframe'); f.src = 'https://app.example.com/{editor}'; f.style = 'position:fixed;left:450px;top:200px;width:300px;height:200px'; document.body.append(f); 0")
    check("the editor's page is there", until(lambda: sites.run(editor, "1 + 1", 5) == 2, 30))
    frames = lambda: main.run("""it.desk.webContents.mainFrame.framesInSubtree.map(f => { try { return [f.url, f.processId, f.osProcessId, f.frameTreeNodeId, f.visibilityState]; } catch (e) { return String(e); } })""")
    shared = [f for f in frames() if isinstance(f, list) and "app.example.com" in f[0]]
    check("another frame of the same process stands before it", len(shared) > 1 and editor not in shared[0][0] and len({f[1] for f in shared}) == 1, frames())
    time.sleep(7)
    sites.run(editor, "setTimeout(() => { const end = Date.now() + 32000; while (Date.now() < end); }, 100); 0")
    check("an editor that hangs is told as the editor", until(lambda: "page_hung editor" in kinds(), 35), (kinds(), frames()))
    check("it answers again", until(lambda: sites.run(editor, "1 + 1", 5) == 2, 40))
    time.sleep(7)
    main.run("(() => { it.killed = it.desk.webContents.mainFrame.framesInSubtree.find(f => f.url.includes('/web-apps/')); process.kill(it.killed.osProcessId) })()")
    check("an editor whose process ended is told too", until(lambda: "page_crashed editor" in kinds(), 20),
          (kinds(), frames(), "the same object:", main.run("it.desk.webContents.mainFrame.framesInSubtree.includes(it.killed)"), log()[-300:]))
    main.run("(() => { delete it.killed })()")
    desk_again()

    # What is no crash: an app that is closed, and one that goes to another website, so to another process. The chat has a process of its own.
    ends = lambda: log().count("page: ended by itself, one of its frames")
    ended = ends()
    for name, leave in (("closed", "f.remove()"), ("elsewhere", "f.src = 'https://app.example.com/page'")):
        desk("window.f = document.createElement('iframe'); f.src = 'https://chat.example.com/page'; f.style = 'position:fixed;left:450px;top:200px;width:300px;height:200px'; document.body.append(f); 0")
        own = lambda: [f for f in frames() if isinstance(f, list) and "chat.example.com" in f[0] and f[1] != frames()[0][1]]
        there = until(own, 20)
        check(f"an app that is to be {name} has a process of its own", there, frames())
        runs = lambda: main.run("(() => { try { process.kill(%d, 0); return true } catch (e) { return e.code !== 'ESRCH' } })()" % there[0][2])
        time.sleep(7)
        desk(leave + "; 0")
        check(f"{name}: it has left", until(lambda: not own(), 20), frames())
        check(f"{name}: its process has ended, or the next check would say nothing", there and until(lambda: runs() is False, 30), (there, frames()))
        time.sleep(9)
        check(f"an app that is {name} is told as no crash", ends() == ended, (kinds(), frames(), log()[-300:]))
        desk("f.remove(); 0")

    # A print window stops the page that asked for it.
    slow = log().count("page: slow to answer")
    desk("setTimeout(() => print(), 100); 0")
    if check("the Desk prints: Windows' print window is open", until(print_window, 40), [(win.class_of(h), win.text_of(h)) for h in win.windows()]):
        time.sleep(25)
        check("the page behind it is not told as hung either", log().count("page: slow to answer") == slow and print_window(), (main.run("it.window.isEnabled()"), log()[-300:]))
        for h in print_window():
            win.user32.PostMessageW(h, 0x10, 0, 0)
        check("the print window goes, and the Desk goes on", until(lambda: not print_window(), 10) and until(lambda: desk("1 + 1") == 2, 20), log()[-300:])

    # A page behind an open box is not hung. A box that nobody sees is told once somebody clicks in the window behind it.
    slow, others = log().count("page: slow to answer"), win.windows()
    desk("setTimeout(() => alert('Waits'), 100); 0")
    check("a box of the Desk is open", until(lambda: main.run("it.window.isEnabled()") is False, 10))
    time.sleep(25)
    check("the page behind it is not told as hung", log().count("page: slow to answer") == slow, log()[-300:])
    left, top, right, bottom = win.rect(wc.window)
    win.click(left + 40, bottom - 40)
    time.sleep(1)
    check("a click behind a box that has just come tells nothing", "box_waits desk" not in kinds(), kinds())
    main.run("(() => { it.hangs.constructor.BOX = 1000 })()")
    win.click(left + 40, bottom - 40)
    check("a click behind one that has been there for long does", until(lambda: "box_waits desk" in kinds(), 5), kinds())
    main.run("(() => { it.hangs.constructor.BOX = 300000 })()")
    for h in win.windows():
        if h not in others and win.class_of(h) == "#32770":
            win.user32.PostMessageW(h, 0x10, 0, 0)
    check("the box goes, and the Desk goes on", until(lambda: main.run("it.window.isEnabled()") is True, 10) and until(lambda: desk("1 + 1") == 2, 20), log()[-300:])
    main.run("(() => { it.told = []; it.faults.post = (origin, body, done) => { it.told.push([origin, body]); done(200, 'ok') }; it.faults.soon() })()")
    answered = 0
    end = time.time() + 30
    while time.time() < end and not main.run("it.told.length"):
        asks = node.said("fault_sign")
        for m in asks[answered:]:
            node.say(t="fault_signed", seq=m["seq"], machine_key="ab" * 16, name="PC", signature=m["sha256"] * 2)
        answered = len(asks)
        time.sleep(0.2)
    told = main.run("it.told") or [["", "{}"]]
    body = json.loads(told[0][1])
    report = json.loads(body.get("report") or "{}")
    check("and are sent, signed, with codes and numbers only", told[0][0] == "https://desk.example.com" and body.get("signature") == hashlib.sha256(body.get("report", "").encode()).hexdigest() * 2
          and report.get("client") == "windows" and report.get("log") and all(set(e) <= {"s", "e", "n"} for e in report["log"]) and "example.com" not in body["report"], told[:1])

    for way, leave in {"the Desk's own sign-out": "desktopClient.signedOut(); 0", "a session that ended": "setTimeout(() => { location.href = '/login' }, 100); 0"}.items():
        name, since = begins()
        load = sites.loads.get("desk")
        desk(leave)
        check(f"{way} during help: the node hears of the sign-out, and first of all", until(lambda: node.said("signed_out"), 10) and not time.sleep(1)
              and [m["t"] for m in node.heard[since:] if m.get("t") in ("support_answer", "support_end", "support_close", "signed_out")][:1] == ["signed_out"], [m["t"] for m in node.heard[since:]])
        node.say(t="support_ended", id=name, reason="signed_out")
        until(lambda: not win.named(wc.window, "End now"), 10)
        main.run("it.loadDesk()")
        until(lambda: sites.loads.get("desk") != load, 20)
        until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 20)
        node.heard[:] = [m for m in node.heard if m.get("t") != "signed_out"]

    name, since = begins()
    main.run("it.desk.webContents.emit('unresponsive')")
    check("the engine calls the page slow: covered, not closed", until(lambda: said(since)[:1] == [True], 5) and "close" not in said(since), said(since))
    check("it answers again: seen again", until(lambda: said(since)[-1:] == [False], 5) and "close" not in said(since), said(since))
    over(name)

    since = len(node.heard)
    desk("desktopClient.support.open('v9'); 0")
    until(lambda: any(m.get("id") == "v9" for m in node.said("support_open")), 5)
    desk("setTimeout(() => location.reload(), 100); 0")
    check("a helper whose own page goes: closed too", until(lambda: "close" in said(since), 10), said(since))
    node.say(t="support_ended", id="v9", reason="lost")
    time.sleep(4)


def print_closes(wc):
    """Windows' print window: it opens from the Desk and from an app's frame, Esc closes it, and the Desk is then as it was."""
    top, before = strip(wc), loads()
    for who in ("desk", "frame"):
        sites.run(who, "window.work = 'not saved'; 0")
    for where, x, y in (("the Desk", 700, 500), ("an app's frame", 220, 350)):
        name = f"print window from {where}"
        win.click(x, top + y)
        win.press("ctrl+p")
        if not check(f"{name}: it opens", until(print_window, 40), [(win.class_of(h), win.text_of(h)) for h in win.windows()]):
            picture("5-no-print")
            return
        time.sleep(2)
        picture("5-print")
        # Esc goes to the window in front: only once that is the print window.
        front = lambda: win.user32.GetForegroundWindow()
        if not check(f"{name}: it has the keyboard", until(lambda: front() in print_window(), 15), lambda: (win.class_of(front()), win.text_of(front()))):
            picture("5-print-behind")
            return
        win.press("escape")
        if not check(f"{name}: it closes", until(lambda: not print_window(), 10), lambda: (win.class_of(front()), win.text_of(front()))):
            picture("5-print-stays")
            return
        time.sleep(1)
        check(f"{name}: nothing loaded again, the work is there, the window too", loads() == before and [sites.run(w, "window.work") for w in ("desk", "frame")] == ["not saved"] * 2
              and len(win.windows(wc.process.pid)) == 1 and not wc.away(), (before, loads()))
        desk("got.length = 0; keys.length = 0; 0")
        sites.run("frame", "keys.length = 0")
        for combo in ("ctrl+tab", "alt+space", "ctrl+grave", "f5", "b"):      # without a click first
            win.press(combo)
            time.sleep(0.3)
        page = {"the Desk": "desk", "an app's frame": "frame"}[where]
        check(f"{name}: the keys work again at once", words() == ["tab-next", "ctrl-up", "commands", "app-next", "ctrl-up"] and "b" in sites.run(page, "keys") and loads() == before, (words(), sites.run(page, "keys")))


def printing(wc):
    """This machine's printer is Windows' own "Microsoft Print to PDF"."""
    win.click(700, strip(wc) + 500)
    win.press("ctrl+p")
    found = until(print_window, 40)
    if not check("Ctrl+P opens Windows' print window", found):
        return
    time.sleep(3)
    target = work / "printed.pdf"
    win.press("enter")
    dialog = until(lambda: [h for h in win.windows() if win.class_of(h) == "#32770" and "Print Output" in win.text_of(h)], 30)
    picture("6-print-dialog")
    if check("Windows asks for a place", dialog, [win.text_of(h) for h in win.windows()]):
        time.sleep(1.5)
        edit = [h for h in win.windows(below=dialog[0]) if win.class_of(h) == "Edit"]
        text = win.ctypes.create_unicode_buffer(str(target))
        win.user32.SendMessageW(edit[0], 0x0C, 0, win.ctypes.addressof(text))
        win.press("enter")
        check("print to PDF makes a PDF", until(lambda: target.exists() and target.stat().st_size > 500 and target.read_bytes()[:5] == b"%PDF-", 30))


def find_and_zoom(wc):
    top = strip(wc)
    win.click(700, top + 500)
    desk("document.body.insertAdjacentHTML('beforeend', '<p id=words style=\"position:fixed;left:600px;top:300px\">needle and needle</p>'); 0")
    win.press("ctrl+f")
    check("Ctrl+F opens the find bar", logged("page: find"))
    time.sleep(1)
    for c in "needle":
        win.press(c)
    check("and it counts what it finds", until(lambda: main.run("JSON.parse(it.slots.find.state || '{}').code") == "1/2", 10), main.run("it.slots.find.state"))
    win.press("enter")
    check("Enter goes on", until(lambda: main.run("JSON.parse(it.slots.find.state || '{}').code") == "2/2", 10), main.run("it.slots.find.state"))
    picture("5-find")
    win.press("escape")
    check("Esc closes it, and the Desk has the keyboard", until(lambda: main.run("it.slots.find.page") == "", 5) and typed_now("b"))
    before = desk("innerWidth")
    win.press("ctrl+plus")
    check("Ctrl and + makes it larger", until(lambda: desk("innerWidth") < before, 5), (before, desk("innerWidth")))
    win.press("ctrl+0")
    check("Ctrl and 0 as it was", until(lambda: desk("innerWidth") == before, 5), (before, desk("innerWidth")))
    win.press("ctrl+minus")
    check("Ctrl and - makes it smaller", until(lambda: desk("innerWidth") > before, 5), (before, desk("innerWidth")))
    win.press("ctrl+0")
    check("Ctrl and 0 once more", until(lambda: desk("innerWidth") == before, 5), (before, desk("innerWidth")))
    desk("document.getElementById('words').remove(); 0")


def typed_now(key):
    desk("keys.length = 0; 0")
    win.press(key)
    return until(lambda: key in desk("keys"), 3)


def away_and_back(wc):
    left, top, right, _ = win.rect(wc.window)
    at = len(log())
    desk("desktopClient.notify('mail', 1); got.length = 0; 0")
    desk("desktopClient.putAway(); 0")
    check("the Desk's menu puts it away", until(wc.away, 5))
    check("with an icon beside the clock", until(wc.tray, 5))
    check("no notification for what was seen", "notice:" not in log()[at:])
    check("the Desk is told", until(lambda: ["visible", False] in desk("got")), desk("got"))
    desk("desktopClient.notify('mail', 2); 0")
    check("a new mail gives a notification", logged("notice: mail", at))
    time.sleep(2)
    picture("7-notification")
    wc.balloon()
    check("a click on it brings the window", until(lambda: not wc.away(), 5))
    check("and the Desk is told which", until(lambda: ["open", "mail"] in desk("got")), desk("got"))
    check("the icon is gone", until(lambda: not wc.tray(), 5))
    for kind in ("file", "signin", "help"):
        win.user32.PostMessageW(wc.window, 0x10, 0, 0)
        until(wc.away, 5)
        at = len(log())
        desk(f"desktopClient.notify('{kind}', 1); 0")
        check(f"{kind}: a notification", logged(f"notice: {kind}", at))
        time.sleep(2)
        picture(f"7-notification-{kind}")
        wc.balloon()
        check(f"{kind}: a click brings the window and tells the Desk", until(lambda: not wc.away(), 5) and until(lambda: ["open", kind] in desk("got")), desk("got"))
    # A call in Chat (owner, 31 December 2026). A runner may say that its PC is locked or that it does not know: the checks say themselves which it is.
    main.run("(() => { it.realLocked = it.locked; it.locked = () => it.sayLocked; it.sayLocked = false })() && 0")
    ringing = lambda name, room="false", left=90000: desk(f"desktopClient.call({{name: '{name}', room: {room}, left: {left}}}); 0")
    ringing("Ravi")
    at = len(log())
    time.sleep(2)
    check("a call: no notice while the window is in front", "notice: call" not in log()[at:])
    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    until(wc.away, 5)
    check("the window is put away while it rings: the notice", logged("notice: call", at))
    time.sleep(2)
    picture("7-notification-call")
    main.run("(() => { it.sayLocked = true })() && 0")
    check("the PC is locked: it is taken away", logged("notice: call, taken away", at))
    now = len(log())
    main.run("(() => { it.sayLocked = false })() && 0")
    check("unlocked while it still rings: it comes", logged("notice: call", now))
    desk("desktopClient.call(null); 0")
    check("the call is over: it is taken away", logged("notice: call, taken away", now))
    for name, what in (("the PC is locked", "it.sayLocked = true"), ("the Desk is loaded again", "it.deskSaid({ what: 'hello' })")):
        now = len(log())
        ringing("Ravi")
        logged("notice: call", now)
        desk("desktopClient.notify('mail', 0); desktopClient.notify('mail', 3); 0")
        check("a mail comes after the call's notice", logged("notice: mail", now))
        main.run(f"(() => {{ {what} }})() && 0")
        check(f"{name}: the call's notice is taken away all the same", logged("notice: call, taken away", now))
        desk("desktopClient.call(null); 0")
        main.run("(() => { it.sayLocked = false })() && 0")
    # The Desk's page goes while it rings: nobody says any more when the call is over.
    ready = lambda load: until(lambda: sites.loads.get("desk") != load and main.run("it.state.deskReady && it.state.deskLoaded") is True, 60)
    for name, what, back in (("the program is paused", "it.state.paused = true; it.stop(); it.refresh()", "it.state.paused = false; it.state.retryAt = 0; it.refresh()"),
                             ("this version is too old", "it.state.tooOld = true; it.stop(); it.refresh()", "it.state.tooOld = false; it.state.retryAt = 0; it.refresh()"),
                             ("the Desk's page crashes", "it.desk.webContents.forcefullyCrashRenderer()", ""),
                             ("the Desk does not load", "it.desk.webContents.emit('did-fail-load', {}, -106, '', it.config.deskOrigin + '/', true)", "")):
        now, load = len(log()), sites.loads.get("desk")
        ringing("Ravi")
        check(f"{name}: first the call's notice", logged("notice: call", now))
        main.run(f"(() => {{ {what} }})() && 0")
        check(f"{name}: the call's notice is taken away", logged("notice: call, taken away", now, 5), log()[now:])
        time.sleep(2)
        check(f"{name}: and it does not come again", log()[now:].count("notice: call") == 2, log()[now:])
        main.run(f"(() => {{ {back} }})() && 0")
        check(f"{name}: the Desk comes back", ready(load), log()[now:])
    now = len(log())
    ringing("Ravi")
    logged("notice: call", now)
    desk("desktopClient.notify('signin', 0); desktopClient.notify('signin', 4); 0")
    check("the question to sign in again comes after the call's notice", logged("notice: signin", now))
    desk("desktopClient.call(null); 0")
    check("the call is over: its notice goes, and that question is shown again", logged("notice: call, taken away", now) and until(lambda: log()[now:].count("notice: signin") == 2, 5), log()[now:])
    main.run("(() => { it.sayLocked = true })() && 0")
    now = len(log())
    ringing("Accounts", "true", 3000)
    time.sleep(5)
    main.run("(() => { it.sayLocked = false })() && 0")
    time.sleep(2)
    check("unlocked after the ringing: none", "notice: call" not in log()[now:], log()[now:])
    ringing("Accounts", "true")
    check("a call in a room: the notice", logged("notice: call", now))
    desk("got.length = 0; 0")
    wc.balloon()
    check("a click brings the window and tells the Desk", until(lambda: not wc.away(), 5) and until(lambda: ["open", "call"] in desk("got")), desk("got"))
    desk("desktopClient.call(null); 0")
    check("no name in the log", "Ravi" not in log()[at:] and "Accounts" not in log()[at:])
    print("the lock of this PC, as the program reads it:", main.run("it.realLocked()"), flush=True)
    main.run("(() => { delete it.locked })() && 0")
    for kind, count in (("signin", 5), ("mail", 9)):
        win.user32.PostMessageW(wc.window, 0x10, 0, 0)
        until(wc.away, 5)
        at = len(log())
        desk(f"desktopClient.notify('{kind}', {count}); setTimeout(() => {{ location.href = 'https://app.example.com/page' }}, 1000); 0")
        check(f"{kind}: a notification, and then the window leaves the Desk", logged(f"notice: {kind}", at) and until(lambda: "page" in sites.jobs))
        time.sleep(2)
        for page in ("desk", "page"):
            sites.jobs.pop(page, None)
        wc.balloon()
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
    desk("got.length = 0; desktopClient.support.open('v1'); 0")
    check("the Desk's own request goes to the node", until(lambda: node.said("support_open") == [{"t": "support_open", "id": "v1"}], 5), node.said("support_open"))
    node.say(t="support_ask", id="s1", name="Support person")
    check("the question comes", logged("page: support-ask", at))
    check("and that brings the window back", until(lambda: not wc.away(), 5))
    time.sleep(1.5)
    picture("9-support-ask")
    check("with the helper's name", until(lambda: win.named(wc.window, "Support person"), 15))
    question_waits()
    node.say(t="support_ask", id="s1", name="Support person")
    time.sleep(3)
    check("Allow goes to the node", wc.press_button("Allow") and until(lambda: {"t": "support_answer", "id": "s1", "allow": True} in node.said("support_answer")), node.said("support_answer"))
    node.say(t="support_started", id="s1", name="Support person")
    check("the strip is there", logged("page: support-bar", at))
    check("the Desk is told", until(lambda: ["support", {"type": "state", "state": "allowed", "helper": "Support person"}] in desk("got"), 5), desk("got"))
    check("the strip begins covered", until(lambda: win.named(wc.window, " can't see this page."), 10), win.names(wc.window))
    time.sleep(1.5)
    said = lambda: [(m["id"], m["shown"]) for m in node.said("support_bar")]
    check("the node hears that the strip is there, once", said() == [("s1", True)], said())
    cover = lambda seq, all_, boxes: desk(f"window.ok{seq} = 'waits'; desktopClient.support.cover({{seq: {seq}, all: {json.dumps(all_)}, boxes: {json.dumps(boxes)}}}).then((r) => {{ window.ok{seq} = r }}); 0")
    cover(1, False, [[10, 20, 100, 50]])
    scale = main.run("electron.screen.getPrimaryDisplay().scaleFactor")
    last = lambda: (node.said("support_cover") or [{"all": None}])[-1]
    until(lambda: last()["all"] is False, 5)
    got = node.said("support_cover")
    check("a box goes to the node, moved to where the Desk stands in the window", last()["all"] is False and last()["boxes"] == [[10, 20 + strip(wc), 100, 50]] and strip(wc) == round(44 * scale), (got, strip(wc)))
    check("the Desk waits for the node's ok", desk("window.ok1") == "waits")
    node.say(t="support_cover_ok", seq=last()["seq"])
    check("and gets it", until(lambda: desk("window.ok1") is True, 5), desk("window.ok1"))
    check("the strip says that the window is seen", until(lambda: win.named(wc.window, " is seeing this window."), 10), win.names(wc.window))
    picture("10-support-bar")
    cover(2, True, [])
    check("all covered: the strip says so", until(lambda: win.named(wc.window, " can't see this page."), 10), win.names(wc.window))
    picture("10-support-covered")
    node.say(t="support_cover_ok", seq=last()["seq"])
    cover(3, False, [])
    until(lambda: last()["all"] is False, 5)
    desk("desktopClient.web.show(); 0")
    check("an outside website in front: covered, whatever the Desk says", until(lambda: last()["all"] is True, 5), last())
    cover(4, False, [])
    time.sleep(0.5)
    check("also when it says it again", last()["all"] is True, last())
    desk("desktopClient.web.hide(); 0")
    check("gone again: as the Desk said last", until(lambda: last()["all"] is False and last()["boxes"] == [], 5), last())
    win.click(700, strip(wc) + 500)
    win.press("ctrl+f")
    check("the find bar is over the Desk: covered", until(lambda: last()["all"] is True, 5), last())
    time.sleep(1)
    win.press("escape")
    check("the find bar is gone: as the Desk said last", until(lambda: last()["all"] is False, 5), last())
    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    until(wc.away, 5)
    back()
    check("the strip comes back with the window, and the node hears it again", until(lambda: said() == [("s1", True)] * 2, 5), said())
    desk("document.getElementById('do').onclick = () => document.documentElement.requestFullscreen(); 0")
    win.click(300, strip(wc) + 40)
    time.sleep(2)
    check("a page over the whole screen leaves the strip in sight", main.run("it.full === it.desk && it.desk.getBounds().y") == 44 and win.named(wc.window, "End now"), main.run("[!!it.full, it.desk.getBounds()]"))
    picture("10-support-full-screen")
    desk("document.exitFullscreen(); 0")
    time.sleep(1)
    # The connection goes: the last copy comes over the Desk, below the strip, and the person can still end the view.
    at = len(log())
    node.say(t="state", state="lost", code="")
    check("no connection during a view: the last copy lies below the strip", logged("page: offline", at, 15) and main.run("[it.slots.support.view.getVisible(), it.slots.support.view.getBounds().y, it.slots.page.view.getBounds().y]") == [True, 0, 44])
    check("and the helper sees nothing of it", until(lambda: last()["all"] is True, 5), last())
    time.sleep(1)
    check("End now goes to the node", wc.press_button("End now") and until(lambda: node.said("support_end") == [{"t": "support_end", "id": "s1"}]), node.said("support_end"))
    node.say(t="support_ended", id="s1", reason="ended_person")
    time.sleep(2)
    check("the strip goes, not the window", not wc.away() and not wc.named("End now"))
    check("and the Desk hears the end", until(lambda: [g for g in desk("got") if g[0] == "support" and g[1]["type"] == "ended"], 5), desk("got"))
    desk("document.getElementById('do').onclick = null; 0")
    node.up()
    check("the connection is back: the Desk is in front", until(lambda: main.run("it.deskInFront()") is True, 10))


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


def update_ready(wc):
    (root / "update-ready.json").write_text('{"version":"0.2.0"}')
    # Read at start and every 15 minutes: the next start sees it.


def outside_link(wc):
    """Another website never opens in this PC's browser: the Desk is told its host and says what it wants."""
    mine = lambda: [g[1] for g in desk("got") if g[0] == "web" and g[1]["type"] == "blocked"]
    top, at = strip(wc) + 40, len(log())
    desk("got.length = 0; document.getElementById('do').outerHTML = '<a id=do href=\"https://other.example.com/out?secret=1\" target=_blank style=\"position:fixed;left:200px;top:20px;width:200px;height:40px;background:#ddd\">out</a>'; 0")
    win.click(300, top)
    check("a clicked link to another site: the Desk hears its host and no more", until(lambda: mine() == [{"type": "blocked", "host": "other.example.com"}], 5), (mine(), log()[at:]))
    check("nothing opened, here or outside", len(win.windows(wc.process.pid)) == 1 and not any(a.startswith("other.") for a in node.asked) and win.owner_pid(win.root_at(300, top)) == wc.process.pid)
    time.sleep(6)
    at = len(log())
    desk("got.length = 0; setTimeout(() => { window.open('https://other.example.com/script'); location.href = 'https://other.example.com/script' }, 0); 0")
    check("a script without a click asks nothing", logged("site: blocked in a page, outside", at) and mine() == [], (mine(), log()[at:]))
    desk("got.length = 0; document.getElementById('do').outerHTML = '<button id=do style=\"position:fixed;left:200px;top:20px;width:200px;height:40px\">x</button>';"
         "document.getElementById('do').onclick = () => { window.steps = 0; const to = 'https://other.example.com/', a = document.createElement('a'); a.href = to; a.target = '_blank'; document.body.append(a);"
         "[() => window.open(to), () => { location.href = to }, () => a.click(), () => window.open(to), () => { location.href = to }].forEach((go, n) => setTimeout(() => { go(); window.steps++ }, n * 800)) }; 0")
    win.click(300, top)
    time.sleep(5)
    check("one click asks once, however long a script goes on", desk("window.steps") == 5 and len(mine()) == 1, (desk("window.steps"), mine()))
    time.sleep(6)
    desk("got.length = 0; document.getElementById('do').onclick = () => { location.href = 'https://other.example.com/each' }; 0")
    for _ in range(2):
        win.click(300, top)
        time.sleep(1.2)
    check("a second click asks a second time", len(mine()) == 2, mine())


# ---- outside websites ----

def outside(wc):
    scale, top = main.run("electron.screen.getPrimaryDisplay().scaleFactor"), strip(wc)
    bank = {"id": "bank", "name": "Example Bank", "url": "https://bank.example.com/bank", "hosts": ["bank.example.com", "pay.example.com", "bank.example.net"], "media": False, "upload": False, "download": False}
    more = {"id": "post", "name": "Post", "url": "https://post.example.com/page", "hosts": ["post.example.com"], "media": False, "upload": False, "download": False}
    bad = {"id": "never", "name": "Never", "url": "https://never.example.com/page", "hosts": ["never.example.com"], "media": False, "upload": True, "download": True}
    give = lambda *sites_: desk(f"desktopClient.web.sites({json.dumps(sites_)}); desktopClient.web.mark(null); 0")
    events = lambda *kinds: [g[1] for g in desk("got") if g[0] == "web" and (not kinds or g[1]["type"] in kinds)]
    clear = lambda: desk("got.length = 0; 0")
    before, folder = in_downloads(""), root / "data" / "drop"
    asked = len(node.asked)
    clear()
    give(bank, more, bad)
    desk("desktopClient.web.show(); 0")
    check("the Desk's Sites: our own page with the tiles", logged("page: web") and until(lambda: win.named(wc.window, "Example Bank"), 15), log()[-300:])
    picture("18-sites")
    answer = lambda js: desk(f"desktopClient.web.{js}")
    tile = [f for f in win.named(wc.window, "Example Bank") if f[0] == "Button"]
    if check("the site has a tile", tile, win.names(wc.window)):
        win.click(*tile[-1][1:])
        check("a click on it opens the site, with the keyboard in it", until(lambda: main.run("!!it.outside.front && it.outside.front.webContents.isFocused()") is True, 15), main.run("it.outside.state"))
    check("a site that is not on the list: the Desk hears no", [answer("open('nobody')"), answer("open('../x')")] == [{"ok": False, "code": "not_listed"}] * 2, answer("open('nobody')"))
    check("a listed site: the Desk hears yes", answer("open('bank')") == {"ok": True})
    if not check("a listed site opens", until(lambda: "bank" in sites.jobs, 30), log()[-600:]):
        return
    check("below the Desk's bar and its own row of tabs", main.run("it.outside.front.getBounds().y") == main.run("it.deskTop + it.state.bar + 44"), main.run("it.outside.front.getBounds()"))
    check("the Desk hears its tabs", until(lambda: events("tabs")[-1:] == [{"type": "tabs", "tabs": [{"site": "bank", "active": True, "id": "bank", "title": "Example Bank", "current": True}]}], 5), events())
    picture("18-bank")
    bank_js = lambda js, seconds=20: sites.run("bank", js, seconds)
    check("nothing of ours is in it", bank_js("[typeof desktopClient, typeof wcPage, typeof require, typeof process, 'showOpenFilePicker' in window, document.pictureInPictureEnabled]") == ["undefined"] * 4 + [False, False],
          bank_js("[typeof desktopClient, typeof wcPage, typeof require, typeof process, 'showOpenFilePicker' in window, document.pictureInPictureEnabled]"))
    check("it does not go through the private network", len(node.asked) == asked, node.asked[asked:])
    reach = lambda to: bank_js(f"fetch('{to}', {{mode: 'no-cors'}}).then(() => 'reached', (e) => 'no')")
    for to in ("https://desk.example.com/page", "https://other.example.com/x", "https://never.example.com/x", f"http://127.0.0.1:{node.helper.server_port}/", "http://192.168.1.1/", "http://bank.example.com/x"):
        got = reach(to)
        check(f"it cannot reach {to.split('/')[2].split(':')[0]} {to.split(':')[0]}", got == "no", got)
    check("another listed host of it, yes", reach("https://pay.example.com/page") == "reached")
    got = bank_js("new Promise((d) => { const s = new WebSocket('wss://other.example.com/'); s.onopen = () => d('open'); s.onerror = () => d('no') })")
    check("nor by a WebSocket", got == "no", got)
    got = bank_js("new Promise(async (d) => { const c = new RTCPeerConnection({iceServers: [{urls: 'stun:192.0.2.1:3478'}]}), l = []; c.createDataChannel('x'); c.onicecandidate = (e) => { if (e.candidate) l.push(e.candidate.candidate); else d(l) }; await c.setLocalDescription(); setTimeout(() => d(l), 6000) })")
    check("a call's way tells it no address of this PC", got == [], got)
    for name, ask in (("camera", "{video: true}"), ("microphone", "{audio: true}")):
        got = bank_js("navigator.mediaDevices.getUserMedia(%s).then(() => 'given', (e) => 'no: ' + e.name)" % ask)
        check(f"{name}: not given", str(got).startswith("no: "), got)

    tab = top + round((main.run("it.state.bar") + 44) * scale)
    clear()
    click = lambda js: (bank_js(f"document.getElementById('do').onclick = (e) => {{ {js} }}; 0"), win.click(300, tab + 40), time.sleep(1.5))
    click("location.href = 'https://other.example.com/x?secret=1'")
    page = lambda: main.run("(({n, ...p}) => p)(it.outside.state.page || {})")
    check("a clicked link to an address that is not listed: our question in that tab, and nothing is sent", page() == {"kind": "ask", "url": "https://other.example.com/x?secret=1", "state": "form", "back": True} and not [e for e in events() if e["type"] != "tabs"] and bank_js("1") == 1, (page(), events()))
    main.run("it.outside.askCancel()")
    clear()
    click("location.href = 'https://never.example.com/x'")
    check("one that is never allowed, though it is listed: no question to ask", page().get("state") == "never" and not [e for e in events() if e["type"] != "tabs"], (page(), events()))
    main.run("it.outside.askCancel()")
    time.sleep(5.5)
    bank_js("setTimeout(() => { location.href = 'https://other.example.com/script' }, 0); 0")
    check("a script without a click: only blocked, the host", until(lambda: events("blocked"), 5) == [{"type": "blocked", "host": "other.example.com"}] and page() == {}, (page(), events()))

    clear()
    bank_js("const f = document.createElement('iframe'); f.src = 'https://other.example.com/x'; document.body.append(f); 0")
    check("a frame of a host that is not listed: refused without a word", logged("web: a frame was refused") and not time.sleep(1) and not events(), events())

    give({**bank, "media": True}, more, bad)
    at = len(log())
    click("window.screen_ = 'asked'; navigator.mediaDevices.getDisplayMedia({video: true}).then(() => { window.screen_ = 'given' }, (e) => { window.screen_ = 'no: ' + e.name })")
    check("a site that may have the camera asks for the screen: no, and nothing to pick", str(until(lambda: (g := bank_js("window.screen_")) != "asked" and g, 10)).startswith("no: ") and main.run("!!it.state.picking") is False, bank_js("window.screen_"))
    old_way = "navigator.mediaDevices.getUserMedia({video: {mandatory: {chromeMediaSource: 'desktop', chromeMediaSourceId: 'screen:0:0'}}}).then(() => 'given', (e) => 'no: ' + e.name)"
    got = bank_js(old_way)
    check("nor the old way", str(got).startswith("no: "), got)
    got = desk(old_way)
    check("nor the Desk's own pages that way", str(got).startswith("no: "), got)
    give(bank, more, bad)

    link = "const a = document.createElement('a'); a.href = %s; %s document.body.append(a); a.click()"
    ways = {"a file link": link % ("'/x.csv'", ""), "a link that names its file": link % ("'/page'", "a.download = 'x.html';"), "a file the page makes": link % ("URL.createObjectURL(new Blob(['abc']))", "a.download = 'made.txt';"),
            "the answer to a form": "const f = document.createElement('form'); f.method = 'post'; f.action = '/make'; document.body.append(f); f.submit()"}
    for name, js in ways.items():
        clear()
        click(js)
        check(f"downloads off, {name}: refused, and the Desk is told", until(lambda: events("download-off"), 5) and not events("download") and bank_js("1") == 1, events())
    clear()
    click("location.href = '/api/method/pdf?paper'")
    check("downloads off, a PDF: refused like every file, and the page stays", until(lambda: events("download-off"), 5) and bank_js("1") == 1, events())
    others = [h for h in win.windows() if win.class_of(h) == "#32770"]
    windows = lambda: [h for h in win.windows() if win.class_of(h) == "#32770" and h not in others]
    clear()
    win.click(260, tab + 100)
    check("uploads off: no window to choose a file, and the Desk is told", until(lambda: events("upload-off") == [{"type": "upload-off", "site": "bank"}], 5) and not windows(), (events(), windows()))
    clear()
    number = len(sites.posted)
    form = "const f = document.createElement('form'); f.method = 'post'; f.enctype = 'multipart/form-data'; f.innerHTML = '<input name=who value=me><input type=file name=paper>'; document.body.append(f); "
    bank_js(form + "f.action = '/form'; f.submit(); 0")
    check("a form whose file field is empty goes through", until(lambda: len(sites.posted) == number + 1, 5) and b'filename=""' in sites.posted[-1] and not events("upload-off"), (sites.posted[number:], events()))
    got = bank_js("(async () => { " + form + "return (await fetch('/form', {method: 'post', body: new FormData(f)})).status })()")
    check("also when a script sends it", got == 200 and len(sites.posted) == number + 2 and not events("upload-off"), (got, events()))
    bank_js("navigator.sendBeacon('/seen', new Blob(['statistics'], {type: 'text/plain'})); 0")
    got = bank_js("fetch('/seen', {method: 'post', body: new Blob(['statistics'])}).then(() => 'sent', () => 'no')")
    time.sleep(1)
    check("a page's own bytes, as statistics send them: refused, and nobody is told", got == "no" and len(sites.posted) == number + 2 and not events("upload-off"), (got, sites.posted[number:], events()))
    got = bank_js("(async () => { const d = new FormData(); d.append('paper', new File(['abc'], 'a.txt')); return fetch('/form', {method: 'post', body: d}).then(() => 'sent', () => 'no') })()")
    check("a file with a name: refused, and the Desk is told", got == "no" and until(lambda: events("upload-off"), 5) and len(sites.posted) == number + 2, (got, events()))
    clear()
    bank_js("document.body.insertAdjacentHTML('beforeend', '<textarea id=t style=\"position:fixed;left:200px;top:140px;width:200px;height:40px\"></textarea>'); window.pasted = 'nothing'; addEventListener('paste', (e) => { window.pasted = e.clipboardData.files.length }); 0")
    (work / "secret-file.txt").write_text("of this PC")
    win._powershell(f"Set-Clipboard -Path '{work / 'secret-file.txt'}'")
    win.click(300, tab + 160)
    win.press("ctrl+v")
    time.sleep(1)
    check("a pasted file does not reach the page", bank_js("window.pasted") == "nothing" and until(lambda: events("upload-off"), 3), (bank_js("window.pasted"), events()))
    for combo in ("ctrl+p", "ctrl+s"):
        win.press(combo)
        time.sleep(1.5)
        check(f"{combo}: no window of Windows'", not windows() and len(win.windows(wc.process.pid)) == 1, [win.text_of(h) for h in windows()])
    # Windows' print window can take its time to come, and is not of our own process: so this one waits for it.
    bank_js("keys.length = 0; 0")
    win.press("ctrl+p")
    check("Ctrl+P over a website: the page has the key, and nothing is printed", until(lambda: "ctrl+p" in bank_js("keys"), 3) and not until(print_window, 12) and main.run("it.window.isEnabled()") is True, (bank_js("keys"), [win.text_of(h) for h in print_window()]))
    bank_js("print(); 0")
    check("nor by the page's own print", not windows())
    prints = {"execCommand": "document.execCommand('print')", "execCommand, another spelling": "document.execCommand({toString: () => 'PRINT'})",
              "a new frame's print": "{const f = document.createElement('iframe'); document.body.append(f); f.contentWindow.print()}",
              "a new frame's execCommand": "{const f = document.createElement('iframe'); document.body.append(f); f.contentDocument.execCommand('print')}",
              "a print of the page through a new frame": "{const f = document.createElement('iframe'); document.body.append(f); f.contentWindow.Document.prototype.execCommand.call(document, 'print')}",
              "a frame of its own text": "{const f = document.createElement('iframe'); f.srcdoc = '<script>print(); document.execCommand(`print`)</' + 'script>'; document.body.append(f)}",
              "a frame found by its number": "{document.body.append(document.createElement('iframe')); window[window.length - 1].print()}"}
    for name, js in prints.items():
        bank_js(js + "; 0", 5)
        time.sleep(1.5)
        if not check(f"nor by {name}", not windows(), [(win.class_of(h), win.text_of(h)) for h in windows()]):
            for h in windows():
                win.user32.PostMessageW(h, 0x10, 0, 0)
            time.sleep(2)

    give({**bank, "download": True, "upload": True}, more, bad)
    bank_js("setTimeout(() => location.reload(), 100); 0")
    load = sites.loads.get("bank")
    until(lambda: sites.loads.get("bank") != load)
    time.sleep(1)
    for (name, js), file in zip(ways.items(), ("x.csv", "x.html", "made.txt", "post.csv")):
        clear()
        click(js)
        got = until(lambda: events("download"), 8)
        check(f"downloads on, {name}: the Desk gets it", got and got[0]["name"] == file and got[0]["site"] == "bank" and got[0]["size"] > 0, (got, events(), log()[-300:]))
    clear()
    click("location.href = '/api/method/pdf?paper'")
    got = until(lambda: events("download"), 8)
    check("downloads on, a PDF: the Desk gets it", got and got[0]["name"].endswith(".pdf") and bank_js("1") == 1, (got, events()))
    clear()
    win.click(260, tab + 100)
    check("uploads on: no window comes, and nothing the Desk does not know", logged("web: a page asks for a file") and not windows() and not events(), events())
    check("no file, no yes", answer("give({name: 'x'})") == {"ok": False, "code": "no_file"})
    check("the Desk hears yes once the page has its file", answer("give({name: 'from-drive.txt', blob: new Blob(['of the Drive'])})") == {"ok": True})
    check("the file from Drive reaches the page", until(lambda: bank_js("(async () => { const f = document.getElementById('file').files[0]; return f ? f.name + ': ' + await f.text() : '' })()") == "from-drive.txt: of the Drive", 10), (events(), log()[-300:]))
    check("and the Desk hears it for the record", until(lambda: events("uploaded") == [{"type": "uploaded", "site": "bank", "name": "from-drive.txt", "size": 12}], 5), events())
    check("and yes for one that waits for the next question", answer("give({name: 'first.txt', blob: new Blob(['1'])})") == {"ok": True})
    win.click(260, tab + 100)
    check("also one that was picked before the question", until(lambda: bank_js("document.getElementById('file').files[0].name") == "first.txt", 5))
    check("nothing on the PC's disk", in_downloads("") == before and until(lambda: not list(folder.iterdir()), 5), (set(in_downloads("")) - set(before), list(folder.iterdir())))

    click("window.other = window.open('https://pay.example.com/pay', 'x', 'width=300,height=300')")
    check("a page it opens of a listed address stands over it, in the same tab", until(lambda: "pay" in sites.jobs, 10) and len(win.windows(wc.process.pid)) == 1 and main.run("it.outside.views.length") == 2, main.run("it.outside.views.length"))
    check("and knows who opened it", sites.run("pay", "!!window.opener") is True)
    picture("18-pay")
    at = len(log())
    win.click(260, tab + 100)
    check("its question for a file opens no window either", logged("web: a page asks for a file", at) and not windows(), (log()[at:], windows()))
    sites.run("pay", "window.close(); 0")
    check("it closes itself, and the first page is there", until(lambda: main.run("it.outside.views.length") == 1, 5) and bank_js("window.other.closed") is True)

    sites.jobs.pop("pay", None)
    # What a page keeps of a new window before that window has a page of its own.
    keep = "const w = window.open(%s, 'p'), f = w.document.createElement('iframe'); w.document.documentElement.append(f); window.kept = {w, print: w.print, exec: w.document.execCommand, inner: f.contentWindow.print, f}"
    ways = {"its print": "kept.print.call(kept.w)", "its execCommand": "kept.exec.call(kept.w.document, 'print')", "its print, for this page": "kept.print.call(window)",
            "its execCommand, for this page": "kept.exec.call(document, 'print')", "a print of a frame in it": "kept.inner.call(kept.f.contentWindow)"}
    for name, where in (("an empty window", "'about:blank'"), ("a window with an address", "'/page'")):
        sites.jobs.pop("page", None)
        click(keep % where)
        if not check(f"{name} comes", until(lambda: main.run("it.outside.views.length") == 2, 5), main.run("it.outside.views.length")):
            continue
        if "address" in name:
            until(lambda: "page" in sites.jobs, 10)
        else:
            bank_js("kept.w.document.write('<title>w</title><p>A page to print'); kept.w.document.close(); 0")
        time.sleep(1)
        for way, js in ways.items():
            bank_js(f"try {{ {js} }} catch (e) {{}} 0", 5)
            time.sleep(1.5)
            if not check(f"{name}: {way} prints nothing", not windows(), [win.text_of(h) for h in windows()]):
                for h in windows():
                    win.user32.PostMessageW(h, 0x10, 0, 0)
                time.sleep(2)
        bank_js("kept.w.close(); 0")
        until(lambda: main.run("it.outside.views.length") == 1, 5)

    click("window.other = window.open('about:blank', 'y'); window.other.location = 'https://pay.example.com/pay?later'")
    check("an empty window that is led to an address at once loads it", until(lambda: "pay" in sites.jobs, 10), log()[-300:])
    main.run("it.outside.close('bank')")
    until(lambda: main.run("it.outside.views.length") == 1, 5)
    click("window.other = window.open('https://pay.example.com/alone', 'y')")
    check("a sign-in page that wants no opener loads too", until(lambda: "alone" in sites.jobs, 10), log()[-300:])
    main.run("it.outside.close('bank')")
    until(lambda: main.run("it.outside.views.length") == 1, 5)
    # The watch over its files is slow to begin: the page waits for it.
    main.run("(() => { const F = Object.getPrototypeOf(it.outside.front.webContents.files), was = F.start; F.start = function (b) { return new Promise((d) => setTimeout(d, 4000)).then(() => was.call(this, b)) }; it.unslow = () => { F.start = was } })()")
    sites.jobs.pop("pay", None)
    click("window.other = window.open('https://pay.example.com/pay', 'z')")
    time.sleep(2.5)
    check("a new window does not load before its files are watched", "pay" not in sites.jobs)
    check("but then", until(lambda: "pay" in sites.jobs, 10))
    main.run("it.unslow()")
    main.run("it.outside.close('bank')")
    until(lambda: main.run("it.outside.views.length") == 1, 5)
    clear()
    click("window.other = window.open('/paper.csv', 'v')")
    check("a new window that is a file: the Desk gets it once, and nothing stays", until(lambda: events("download"), 10) and not time.sleep(2) and len(events("download")) == 1 and not list(folder.iterdir()), (events(), list(folder.iterdir())))
    if main.run("it.outside.views.length") == 2:
        main.run("it.outside.close('bank')")
        until(lambda: main.run("it.outside.views.length") == 1, 5)

    got = bank_js("navigator.serviceWorker.register('/sw.js').then(() => 'yes', () => 'no')")
    check("no worker of a site answers in the server's place", got == "no", got)
    for key, want in (("enter", True), ("escape", False)):
        bank_js("setTimeout(() => { window.sure = 'open'; window.sure = confirm('Really?') }, 100); 0")
        if check("a site's own question comes", until(windows, 5)):
            win.press(key)
        check(f"and hears {want}", until(lambda: bank_js("window.sure", 3) is want, 5), bank_js("window.sure", 3))

    def asks(show, name):
        """The site asks. show: whether a box comes; it is closed again. The site hears no either way."""
        bank_js("setTimeout(() => { window.sure = 'open'; window.sure = confirm('Really?') }, 100); 0")
        came = until(windows, 4)
        titles = [win.text_of(h) for h in windows()]
        for h in windows():
            win.user32.PostMessageW(h, 0x10, 0, 0)
        heard = until(lambda: bank_js("window.sure", 3) is False, 5)
        check(name, bool(came) is show and heard and titles == ["bank.example.com"] * len(titles), (titles, bank_js("window.sure", 3)))
        until(lambda: not windows(), 5)

    page_click = lambda: (win.click(700, tab + 300), time.sleep(0.5))
    page_click()
    for n in range(3):
        asks(True, f"question {n + 1} of the site comes, with its host as the title")
    asks(False, "a fourth does not")
    time.sleep(11)
    asks(False, "nor one after a while")
    page_click()
    asks(True, "but one after the person has clicked in the page")
    page_click()
    win.user32.PostMessageW(wc.window, 0x10, 0, 0)
    until(wc.away, 5)
    asks(False, "none while the window is put away")
    back()
    desk("desktopClient.web.hide(); 0")
    asks(False, "none while the Desk is in front of it")
    desk("desktopClient.web.show(); 0")
    time.sleep(1)
    page_click()
    bank_js("setTimeout(() => { window.sure = 'open'; window.sure = confirm('Really?') }, 100); 0")
    until(windows, 5)
    node.say(t="support_ask", id="w1", name="Support person")
    check("a question of ours takes the site's away", until(lambda: not windows(), 5) and until(lambda: bank_js("window.sure", 3) is False, 5), bank_js("window.sure", 3))
    for h in windows():
        win.user32.PostMessageW(h, 0x10, 0, 0)
    asks(False, "none while a question of ours is open")
    node.say(t="support_ended", id="w1", reason="cancelled")
    until(lambda: not win.named(wc.window, "Decline"), 10)
    time.sleep(1)
    page_click()
    click("window.other = window.open('about:blank', 'b'); window.other.document.write('<title>Sign-in</title><scr' + 'ipt>setTimeout(() => alert(`Your sign-in has ended`), 300)</scr' + 'ipt>'); window.other.document.close()")
    time.sleep(2)
    titles = [win.text_of(h) for h in windows()]
    check("a box of an empty window never has another title than the host", titles in ([], ["bank.example.com"]), titles)
    for h in windows():
        win.user32.PostMessageW(h, 0x10, 0, 0)
    bank_js("window.other.close(); 0")
    until(lambda: main.run("it.outside.views.length") == 1, 5)
    page_click()
    bank_js("""setTimeout(() => { location.href = URL.createObjectURL(new Blob(["<title>Sign-in</title><script>setTimeout(() => alert('Your sign-in has ended'), 500)</scr" + "ipt>"], {type: 'text/html'})) }, 100); 0""")
    until(windows, 8)
    titles = [win.text_of(h) for h in windows()]
    check("a page that the site made itself: the box still has the host as its title", titles == ["bank.example.com"], (titles, main.run("it.outside.front.webContents.getURL().split(':')[0]")))
    for h in windows():
        win.user32.PostMessageW(h, 0x10, 0, 0)
    until(lambda: not windows(), 5)
    main.run("it.outside.close('bank')")
    sites.jobs.pop("bank", None)
    until(lambda: main.run("it.outside.views.length") == 0, 5)
    desk("desktopClient.web.open('bank'); 0")
    until(lambda: "bank" in sites.jobs, 20)
    bank_js("window.again = 7; 0")
    clear()

    sites.jobs.pop("page", None)
    desk("desktopClient.web.open('post'); 0")
    check("a second site has a tab of its own", until(lambda: "page" in sites.jobs, 20) and [(t["site"], t["active"], t["title"]) for t in events("tabs")[-1]["tabs"]] == [("bank", False, "Example Bank"), ("post", True, "Post")], events("tabs"))
    win.click(700, tab + 300)
    time.sleep(0.5)
    clear()
    win.press("ctrl+shift+tab")
    check("Ctrl+Shift+Tab: the Desk is asked, and the tab stays", until(lambda: words() == ["tab-previous", "ctrl-up"], 5) and main.run("it.outside.state.active") == "post", (words(), main.run("it.outside.state.active")))
    desk("desktopClient.web.tab('nobody'); 0")
    time.sleep(0.5)
    check("the Desk asks for a tab that is not there: nothing", main.run("it.outside.state.active") == "post")
    desk("desktopClient.web.tab('bank'); 0")
    check("the Desk shows the first by its id", until(lambda: main.run("it.outside.state.active") == "bank", 5), main.run("it.outside.state.active"))
    clear()
    win.press("ctrl+grave")
    check("the switcher's key goes to the Desk", until(lambda: words() == ["app-next", "ctrl-up"], 5), words())
    win.click(700, tab + 300)
    win.press("alt+space")
    check("and so does the command box's", until(lambda: "commands" in words(), 5), words())
    time.sleep(1.7)      # until then letters wait for the command box
    clear()
    check("one that is never allowed: the Desk hears no", answer("open('never')") == {"ok": False, "code": "never_allowed"})
    check("a site that is never allowed does not open, though it is listed", len(events("tabs")) == 0 and "web: that site is never allowed" in log(), events())
    clear()
    give(bank, more, bad)
    check("a Desk that sends the list again hears which sites are open", until(lambda: [[t["site"] for t in e["tabs"]] for e in events("tabs")] == [["bank", "post"]], 5), events())
    check("no open site may upload: the Desk hears no", answer("give({name: 'late.txt', blob: new Blob(['1'])})") == {"ok": False, "code": "upload_off"} and events("upload-off"), events())
    desk("desktopClient.web.hide(); 0")
    check("hidden: the Desk is in front again", until(lambda: main.run("it.outside.front") is None, 5) and typed_now("b"))
    desk("desktopClient.web.open('bank'); 0")
    check("opened again it is as it was", bank_js("window.again") == 7)
    give(more)
    check("a site that leaves the list closes", until(lambda: main.run("it.outside.state.tabs.map((t) => t.id)") == ["post"], 5), main.run("it.outside.state.tabs"))

    give(bank)
    sites.jobs.pop("bank", None)
    desk("desktopClient.web.open('bank'); 0")
    until(lambda: "bank" in sites.jobs)
    bank_js("document.cookie = 'who=me; max-age=9999'; localStorage.who = 'me'; 0")
    check("the site keeps its own things while the person works", bank_js("[document.cookie, localStorage.who]") == ["who=me", "me"])
    # Its clearing takes 5 seconds, and the next one does not wait for that: a session nobody had.
    main.run("(() => { const o = it.outside.session, clear = o.clearData.bind(o); it.lastWeb = o; it.webCleared = 0; o.clearData = () => new Promise((d) => setTimeout(d, 5000)).then(clear).then(() => { it.webCleared++ }) })()")
    at = len(log())
    desk("desktopClient.signedOut(); 0")
    check("the sign-out closes every site", until(lambda: main.run("it.outside.views.length") == 0, 5))
    check("and the next website opens in a session that nobody had, before the old one is cleared", main.run("it.outside.session !== it.lastWeb && it.webCleared === 0") is True)
    main.run("(() => { it.loadDesk() })()")
    check("the wipe waits until the old one is cleared", logged("sign-out: what our sites kept is wiped", at, 25) and main.run("it.webCleared > 0") is True, log()[at:])
    left = main.run("Promise.all([it.lastWeb.cookies.get({}), it.lastWeb.getCacheSize()])")
    check("nothing is left in it", left == [[], 0], left)
    until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 40)
    give(bank)
    sites.jobs.pop("bank", None)
    desk("desktopClient.web.open('bank'); 0")
    until(lambda: "bank" in sites.jobs)
    named = lambda who: main.run(f"{who}.cookies.get({{name: 'unformat_client'}}).then((l) => l.map((c) => [c.domain, c.value, c.secure, c.httpOnly, c.hostOnly]))")
    ours_ = [["sso.example.com", "desktop", True, True, True]]
    check("after the sign-out the sign-in service still learns which program asks", until(lambda: named("it.session") == ours_, 5), named("it.session"))
    main.run("it.session.clearStorageData()")
    check("also when a sign-out clears the session", until(lambda: named("it.session") == ours_, 5), named("it.session"))
    check("and an outside website never does", named("it.outside.session") == [] and not any("unformat_client" in x for x in sites.cookies.get("bank.example.com", [])), named("it.outside.session"))
    check("and wipes what they kept", bank_js("[document.cookie, localStorage.who === undefined]") == ["", True], bank_js("[document.cookie, localStorage.who]"))
    clear()
    main.run("it.outside.close('bank')")
    check("the last site closed: the Desk is in front again, and hears it", until(lambda: main.run("it.outside.shown") is False and events("tabs")[-1:] == [{"type": "tabs", "tabs": []}], 5), events())
    profile = root / "data" / "browser"
    check("no trace of a site on the disk", not any(b"bank.example" in p.read_bytes() for p in profile.rglob("*") if p.is_file() and readable(p)), [str(p) for p in profile.rglob("*") if p.is_file() and readable(p) and b"bank.example" in p.read_bytes()])
    took = main.run("(() => { const from = Date.now(); return it.outside.wipe().then(() => Date.now() - from) })()")
    print("measured: clearing the outside websites takes", took, "ms")
    check("the real clearing takes less than 3 seconds", isinstance(took, int) and took < 3000, took)

    # What a download left, one of it held by something else (a program that works in that folder).
    (folder / "0held").mkdir()
    (folder / "1left.txt").write_text("x")
    holds, at = subprocess.Popen([sys.executable, "-c", "input()"], cwd=folder / "0held", stdin=subprocess.PIPE), len(log())
    time.sleep(1)
    desk("desktopClient.signedOut(); 0")
    check("what a download left goes at the sign-out, but for a folder that something holds", until(lambda: [f.name for f in folder.iterdir()] == ["0held"], 5), list(folder.iterdir()))
    check("and the log says so, without a name", logged("download: 1 left behind and not deleted yet", at, 10) and "0held" not in log()[at:], log()[at:])
    holds.communicate(b"\n", timeout=10)
    main.run("(() => { it.emptyDrop() })()")
    check("it goes when nothing holds it any more", until(lambda: not list(folder.iterdir()), 5), list(folder.iterdir()))


BANK = {"id": "bank", "name": "Example Bank", "url": "https://bank.example.com/bank", "hosts": ["bank.example.com"], "media": False, "upload": False, "download": False}
POST = {"id": "post", "name": "Post", "url": "https://post.example.com/page", "hosts": ["post.example.com"], "media": False, "upload": False, "download": False}


def desk_again():
    """A fresh page of the Desk. The one before is ready until the new one is there: what it is told then goes with it."""
    before = sites.loads.get("desk")
    main.run("(() => { it.loadDesk() })()")
    until(lambda: sites.loads.get("desk") != before and main.run(SETTLED + " && it.state.deskReady") is True, 40)
    desk("got.length = 0; 0")


def typed_address(wc):
    """The + tab, and the question for a site that is not on the list."""
    hint, asks = "Type or paste a website address", lambda: [g[1] for g in desk("got") if g[0] == "web" and g[1]["type"] == "ask"]
    page = lambda: main.run("(({n, ...p}) => p)(it.outside.state.page || {})")
    def paste(text):
        win._powershell(f"Set-Clipboard -Value '{text}'")
        win.press("ctrl+v")
        time.sleep(0.5)
    def plus():
        found = until(lambda: [f for f in win.named(wc.window, "New tab") if f[0] == "Button"], 15)
        if check("the row of tabs ends with a +", found, win.names(wc.window)):
            win.click(*found[-1][1:])
            check("a click on it: the box, with the keyboard in it", until(lambda: page().get("kind") == "new" and main.run("it.slots.web.view.webContents.isFocused()") is True, 10), page())
            check("the box says the hint, for a screen reader too", until(lambda: any(f[0] == "Edit" for f in win.named(wc.window, hint)), 10), win.named(wc.window, hint))
    desk_again()
    desk(f"desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.mark(null); desktopClient.web.show(); 0")
    at = len(log())
    plus()
    picture("19-new-tab")
    sites.jobs.pop("bank", None)
    paste("bank.example.com/bank")
    win.press("enter")
    check("a pasted address on the list opens in that tab", until(lambda: "bank" in sites.jobs, 30) and page() == {} and not asks(), (page(), asks()))
    plus()
    paste("https://post.example.com/page?secret=7#part")
    win.press("enter")
    check("one that is not on the list: the Desk hears the full address, without what stands after the #", until(lambda: [a["url"] for a in asks()] == ["https://post.example.com/page?secret=7"], 10) and "reason" not in asks()[0], asks())
    desk(f"desktopClient.web.answered({{id: {json.dumps(asks()[0]['id'])}, state: 'no_reason'}}); 0")
    ask = lambda: until(lambda: [f for f in win.named(wc.window, "Ask admin to allow") if f[0] == "Button"], 15)
    check("our question, with the address as text", ask() and win.named(wc.window, "https://post.example.com/page?secret=7"), win.names(wc.window))
    paste("For the tender")
    picture("19-ask")
    win.click(*ask()[-1][1:])
    second = until(lambda: len(asks()) == 2 and asks()[1], 10)
    if check("a click sends the reason with it", second and second["reason"] == "For the tender" and "from_url" not in second, asks()):
        sites.run("bank", f"window.desktopClient && desktopClient.web.answered({{id: '{second['id']}', state: 'never'}}); 0")
        check("no other page can answer", page().get("state") == "sending", page())
        desk(f"desktopClient.web.answered({{id: '{second['id']}', state: 'sent'}}); 0")
        check("the answer is shown", until(lambda: win.named(wc.window, "Sent to your administrator."), 15), win.names(wc.window))
    plus()
    paste("post.example.com/page")
    win.press("enter")
    third = until(lambda: len(asks()) == 3 and asks()[2], 10)
    sites.jobs.pop("page", None)
    desk(f"desktopClient.web.answered({{id: '{third['id']}', state: 'allowed'}}); 0")
    check("allowed before the list comes: it waits", until(lambda: page().get("state") == "opening", 5) and "page" not in sites.jobs, page())
    desk(f"desktopClient.web.sites({json.dumps([BANK, POST])}); 0")
    check("and opens in that tab with the new list", until(lambda: "page" in sites.jobs, 20) and page() == {}, page())
    plus()
    paste("cheap flights")
    win.press("enter")
    check("words are no address: nothing is asked or opened", until(lambda: page().get("wrong") == 1, 5) and len(asks()) == 3, (page(), asks()))
    check("and the page says so", until(lambda: win.named(wc.window, "This is not a website address. Check it and try again."), 10), win.names(wc.window))
    for typed, path in (("https://desk.example.com/desk/task/T-1", "/desk/task/T-1"), ("desk.example.com", "/")):
        desk("got.length = 0; 0")
        plus()
        paste(typed)
        win.press("enter")
        check("an address of the Desk opens in the Desk: " + path, until(lambda: any(g[0] == "open-link" and g[1] == {"path": path} for g in desk("got")), 10) and not page() and not asks(), (desk("got"), page()))
    ddg = {"id": "ddg", "name": "Search", "url": "https://html.duckduckgo.com/html/", "hosts": ["html.duckduckgo.com"], "media": False, "upload": True, "download": True}
    desk(f"desktopClient.web.sites({json.dumps([BANK, ddg])}); 0")
    plus()
    quiet = len(log())      # the tab whose site just left the list had its last connection refused
    paste("gst portal")
    win.press("enter")
    found = until(lambda: "html/" in sites.jobs, 30)
    if check("with the search page on the list, words open it in that tab", found and sites.run("html/", "location.href") == "https://html.duckduckgo.com/html/?q=gst%20portal", (log()[at:], page())):
        area = strip(wc) + round((main.run("it.state.bar") + 44) * main.run("electron.screen.getPrimaryDisplay().scaleFactor"))
        check("it has its look, from its own host", until(lambda: sites.run("html/", "getComputedStyle(document.body).backgroundColor") == "rgb(1, 2, 3)", 10))
        check("its pictures and its counter from other hosts stay away, and nobody is told", until(lambda: sites.run("html/", "[icon, count].every((x) => x.complete && !x.naturalWidth)"), 10)
              and log()[quiet:] == "" and "duck" not in json.dumps(desk("got")), (log()[quiet:], desk("got")))
        number, load = len(sites.posted), sites.loads.get("html/")
        win.click(300, area + 40)
        win.press("g")
        win.press("enter")
        check("its own form works", until(lambda: len(sites.posted) == number + 1, 10) and sites.posted[-1] == b"q=g" and until(lambda: sites.loads.get("html/") != load, 10), sites.posted[number:])
        time.sleep(1)
        win.click(300, area + 100)
        check("a click on a result: its target is asked for as any clicked address", until(lambda: page() == {"kind": "ask", "url": "https://post.example.com/form?id=7", "state": "form", "back": True}, 10), (page(), log()[at:]))
        check("the Desk heard nothing of the words", len(asks()) == 0 and "gst" not in json.dumps(desk("got")), desk("got"))
    check("the log has no address and no word", not re.search("example|flights|tender|gst|duck", log()[at:]), log()[at:])
    # A tab that began with one website and shows another, which is then taken off the list.
    desk(f"desktopClient.web.sites({json.dumps([BANK, POST])}); desktopClient.web.open('bank'); 0")      # its tab is open still: the page does not load again
    sites.run("bank", "setTimeout(() => { location.href = 'https://post.example.com/page' }, 100); 0")
    there = lambda: main.run("it.outside.views.map((v) => v.webContents.getURL())")
    check("a page leads its tab to another website on the list", until(lambda: any("post.example.com" in u for u in there()), 20), there())
    ids = lambda: [t["site"] for t in [g[1] for g in desk("got") if g[0] == "web" and g[1]["type"] == "tabs"][-1]["tabs"]]
    check("a tab that went to another website is that website, for the Desk too", until(lambda: "post" in ids(), 10), ids())
    desk(f"desktopClient.web.sites({json.dumps([BANK])}); 0")
    check("and it goes when that one is taken off the list", until(lambda: not any("post.example.com" in u for u in there()) and "post" not in ids(), 10), (there(), ids()))
    desk("desktopClient.signedOut(); 0")
    check("nothing typed is left after the sign-out", until(lambda: main.run("it.outside.state.tabs.length === 0 && it.slots.web.view.webContents.executeJavaScript('document.querySelector(\"#own\").innerHTML')") == "", 10))
    win._powershell("Set-Clipboard -Value ' '")


def name_over(wc):
    """The name and the time over the outside websites: a window of its own that no page, mouse or key reaches."""
    desk_again()
    scale, sent, bar = main.run("electron.screen.getPrimaryDisplay().scaleFactor"), 1700000000, 44
    mark = lambda: int(main.run("it.markWindow && !it.markWindow.isDestroyed() ? String(it.markWindow.getNativeWindowHandle().readBigUInt64LE(0)) : '0'"))
    shows = lambda: main.run("!!it.markWindow && !it.markWindow.isDestroyed() && it.markWindow.isVisible()") is True
    line = lambda: str(main.run("it.slots.mark.view.webContents.executeJavaScript('decodeURIComponent(document.getElementById(\"mark\").style.backgroundImage)')"))
    events = lambda kind: [g[1] for g in desk("got") if g[0] == "web" and g[1]["type"] == kind]
    sites.jobs.pop("bank", None)
    seen = lambda: sites.run("bank", "document.visibilityState") == "visible" and main.run("it.webCovered") is False
    at = len(log())
    desk(f"desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.open('bank'); 0")
    check("a website opens before the Desk has said whose name stands over it: it is not to be seen", until(lambda: "bank" in sites.jobs, 20) and not seen())
    check("after 10 seconds it is, and the log says so once", logged("web: the Desk did not say in time", at) and until(seen, 5) and log()[at:].count("did not say in time") == 1, log()[at:])
    desk("desktopClient.web.hide(); 0")
    desk(f"desktopClient.web.mark({{name: 'A. <Person>', strength: 3, now: {sent}}}); 0")
    time.sleep(1)
    check("no name while the Desk is in front", not shows())
    desk("desktopClient.web.open('bank'); 0")
    if not check("a website in front: the name is over it", until(lambda: "bank" in sites.jobs, 20) and until(shows, 10), log()[-400:]):
        return
    bank_js = lambda js, seconds=20: sites.run("bank", js, seconds)
    check("the line of the server's time, as text", until(lambda: "A. &#60;Person&#62; \u00b7 " in line() and "2023" in line(), 10), line()[:300])
    picture("20-name")
    owner, style = win.style(mark())
    check("ours is its owner, it is not above other programs, and takes neither mouse nor keyboard", owner == wc.window and not style & 0x8 and style & 0x20 and style & 0x08000000, (owner, wc.window, hex(style)))
    same = lambda: main.run("(() => { const a = it.window.getContentBounds(), b = it.markWindow.getBounds(), y = it.deskTop + it.state.bar; return b.x === a.x && b.y === a.y + y && b.width === a.width && b.height === a.height - y })()") is True
    where = lambda: main.run("[it.window.getContentBounds(), it.markWindow.getBounds()]")
    check("from below the Desk's bar down", same(), where())
    check("no copy of the screen has either", (win.affinity(wc.window), win.affinity(mark())) == (17, 17), (win.affinity(wc.window), win.affinity(mark())))
    sites.copies = False
    main.run("it.askCopies().then(() => 0)")
    check("copies allowed: both", until(lambda: (win.affinity(wc.window), win.affinity(mark())) == (0, 0), 5), (win.affinity(wc.window), win.affinity(mark())))
    sites.copies = True
    main.run("it.askCopies().then(() => 0)")
    check("copies blocked again: both", until(lambda: (win.affinity(wc.window), win.affinity(mark())) == (17, 17), 5), (win.affinity(wc.window), win.affinity(mark())))
    sites.copies = None

    tab = strip(wc) + round((main.run("it.state.bar") + bar) * scale)
    clicked = lambda: (bank_js("window.hits = 0; document.getElementById('do').onclick = () => { window.hits++ }; 0"), win.click(300, tab + 40), time.sleep(0.7), bank_js("window.hits"))[-1]
    check("a click reaches the page below", clicked() == 1)
    check("Windows finds our main window at that place, for a dragged file too", win.root_at(300, tab + 40) == wc.window, win.root_at(300, tab + 40))
    check("a screen reader finds the page's button there", win.under(300, tab + 40)[0] == "Button", win.under(300, tab + 40))
    bank_js("document.body.insertAdjacentHTML('beforeend', '<div id=long style=\"position:fixed;left:500px;top:100px;width:200px;height:200px;overflow:auto\"><p style=\"height:3000px\">x</p></div>'); 0")
    win.wheel(600, tab + round(200 * scale), -240)
    check("so does the wheel", until(lambda: bank_js("document.getElementById('long').scrollTop") > 0, 5))
    desk("got.length = 0; 0")
    win.click(260, tab + 100)
    check("and the box for a file", until(lambda: events("upload-off"), 5), events("upload-off"))
    bank_js("document.body.insertAdjacentHTML('beforeend', '<input id=words style=\"position:fixed;left:200px;top:180px;width:200px;height:40px\">'); 0")
    win.click(300, tab + round(200 * scale))
    win.press("a")
    check("the keyboard stays with the page", until(lambda: bank_js("document.getElementById('words').value") == "a", 5), bank_js("document.getElementById('words').value"))
    check("a page's own script finds nothing of it", bank_js("[document.documentElement.outerHTML.includes('Person'), window.length, typeof wcPage]") == [False, 0, "undefined"])
    main.run("(() => { const v = it.probe = new electron.WebContentsView(); v.setBackgroundColor('#00000000'); it.window.contentView.addChildView(v); v.setBounds(it.outside.front.getBounds()) })()")
    time.sleep(1)
    print("measured: with a view of the engine above the page, a click reaches the page", clicked(), "times")
    main.run("(() => { it.window.contentView.removeChildView(it.probe); it.probe.webContents.close() })()")
    check("the way back from that", clicked() == 1)
    bank_js("document.getElementById('do').onclick = () => { document.documentElement.requestFullscreen() }; 0")
    win.click(300, tab + 40)
    check("a page that fills its area: the name stays over it", until(lambda: bank_js("!!document.fullscreenElement") is True, 5) and shows() and same(), where())
    bank_js("document.exitFullscreen().then(() => 0)")
    time.sleep(1)

    whole = main.run("it.window.isFullScreen()")
    main.run("(() => { it.window.setFullScreen(false); it.window.setBounds({x: 60, y: 50, width: 900, height: 600}) })()")
    check("our window gets smaller: the name with it", until(lambda: main.run("it.window.getBounds().width") == 900 and same(), 5), where())
    main.run("(() => { it.window.setPosition(90, 80) })()")
    check("and moves: the name too", until(lambda: main.run("it.window.getBounds().x") == 90 and same(), 5), where())
    main.run("(() => { it.fit() })()")
    screen = main.run("electron.screen.getPrimaryDisplay().bounds")
    low = round((screen["height"] - 8) * scale)
    check("and is whole again, over the taskbar too", until(lambda: main.run("it.window.getBounds()") == screen and same() and win.root_at(300, low) == wc.window, 5), (where(), win.root_at(300, low), wc.window))
    print("measured: the engine calls the window full screen, before and after", whole, main.run("it.window.isFullScreen()"))
    main.run("(() => { it.window.minimize() })()")
    check("put away: the name does not stay behind alone", until(lambda: wc.away() and not win.user32.IsWindowVisible(mark()), 5))
    back()
    check("and comes back with it", until(lambda: win.user32.IsWindowVisible(mark()) and same(), 10), where())
    plus = [f for f in win.named(wc.window, "New tab") if f[0] == "Button"]
    win.click(*plus[-1][1:])
    check("our own page in a tab: the name is over it too, and the + is reached through it", until(lambda: main.run("(it.outside.state.page || {}).kind") == "new", 5) and shows())
    desk("desktopClient.web.hide(); 0")
    check("the Desk in front: no name of ours", until(lambda: not shows(), 5))
    desk("desktopClient.web.open('bank'); 0")
    check("the website again, with its name", until(lambda: shows() and seen(), 5))
    node.say(t="support_ask", id="m1", name="Support person")
    check("a page of ours over everything: no name over it", until(lambda: not shows(), 10))
    node.say(t="support_ended", id="m1", reason="cancelled")
    check("and back", until(shows, 10))

    # Another program in front: its window is over ours and over the name, also over a new window of the name.
    other = subprocess.Popen([sys.executable, "-c", "import tkinter as t; r = t.Tk(); r.geometry('500x400+150+150'); r.attributes('-topmost', 1); r.after(4000, lambda: r.attributes('-topmost', 0)); r.mainloop()"])
    started.append(other)
    theirs = until(lambda: next(iter(win.windows(other.pid)), None), 20)
    win.click(400, 350)
    time.sleep(5)
    order = lambda: [{theirs: "other", mark(): "name", wc.window: "ours"}.get(h) for h in win.windows() if h in (theirs, mark(), wc.window)]
    check("another program in front of ours: it is over the name too", order() == ["other", "name", "ours"], order())
    at = len(log())
    main.run("(() => { it.markWindow.destroy() })()")
    time.sleep(12)
    check("a new window of the name does not appear while it is there, and no website without the name", order() == ["other", "ours"] and not seen() and "shown without" not in log()[at:], (order(), log()[at:]))
    other.kill()
    other.wait(10)
    back()
    check("with ours in front again both are there", until(lambda: shows() and seen() and same(), 15), (log()[at:], main.run("[it.window.isFocused(), it.markDrawn, it.webCovered, it.outside.state.active]")))

    at = len(log())
    main.run("(() => { it.makeMark = () => { throw new Error('no') }; it.markWindow.destroy() })()")
    check("the name's window cannot be made: the website goes", until(lambda: not seen(), 5))
    check("and is shown after some tries, and the log says so once", logged("window: the name could not be shown", at) and until(seen, 5) and log()[at:].count("has no window") == 1, log()[at:])
    main.run("(() => { delete it.makeMark })()")
    check("it is still tried", until(shows, 5) and seen())

    at = len(log())
    main.run("(() => { it.slots.mark.view.webContents.forcefullyCrashRenderer() })()")
    check("its page ends by itself: it comes again", logged("its process ended by itself", at) and until(lambda: "Person" in line(), 15) and shows(), log()[at:])
    main.run("(() => { it.markWindow.destroy() })()")
    check("its window goes: a new one", until(lambda: shows() and "Person" in line() and same(), 15), log()[at:])
    check("still with its protection", win.affinity(mark()) == 17)
    check("the log never has the name", "Person" not in log())
    desk("desktopClient.web.mark(null); 0")
    check("the Desk takes it back", until(lambda: not shows(), 5))
    desk(f"desktopClient.web.mark({{name: 'A. Person', strength: 1, now: {sent}}}); 0")
    until(shows, 5)
    desk("desktopClient.signedOut(); 0")
    check("gone with the sign-out", until(lambda: not shows() and main.run("it.nameMark") is None and "Person" not in line(), 5), line()[:200])
    desk_again()


def popups(wc):
    """The Desk's popups over a website: its keys while Ctrl is held, the Desk above the website, and the ways back."""
    desk_again()
    for who in ("bank", "page"):
        sites.jobs.pop(who, None)
    desk(f"desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.mark(null); 0")
    events = lambda kind: [g[1] for g in desk("got") if g[0] == "web" and g[1]["type"] == kind]
    clear = lambda: desk("got.length = 0; keys.length = 0; 0")
    check("over(true) with no website in front: no", desk("desktopClient.web.over(true)") == {"ok": False, "code": "not_now"})
    desk("desktopClient.web.open('bank'); 0")
    if not check("a website in front", until(lambda: "bank" in sites.jobs and main.run("it.webCovered") is False, 20), log()[-400:]):
        return
    bank_js = lambda js, seconds=20: sites.run("bank", js, seconds)
    bank_js("document.body.style.background = 'rgb(0,200,0)'; window.hits = 0; document.getElementById('do').onclick = () => { window.hits++ }; 0")
    tab = strip(wc) + round((main.run("it.state.bar") + 44) * main.run("electron.screen.getPrimaryDisplay().scaleFactor"))
    mine = lambda: win.user32.GetForegroundWindow() == wc.window

    def held(*keys, first="grave"):
        win.click(700, tab + 300)
        time.sleep(0.4)
        clear()
        bank_js("keys.length = 0; 0")
        win.hold("ctrl", True)
        win.press(first)
        time.sleep(0.4)
        for key in keys:
            win.press(key)
    bare = lambda all_: [k for k in all_ if k.split("+")[-1].removeprefix("up ") not in ("control", "alt", "shift")]
    for first, word in (("grave", "app-next"), ("tab", "tab-next")):
        held("left", "right", "up", "down", "enter", first=first)
        win.hold("ctrl", False)
        want = [word, "left", "right", "up", "down", "enter", "ctrl-up"]
        check(f"{word}: arrows, Enter and Ctrl's release are the Desk's", until(lambda: words() == want, 5), words())
        check(f"{word}: and no page hears one", bare(bank_js("keys")) == [] and bare(desk("keys")) == [], (bank_js("keys"), desk("keys")))
    for key, word in (("enter", "enter"),):
        held()
        for _ in range(3):
            win.hold(key, True)
        win.hold("ctrl", False)
        time.sleep(0.5)
        for _ in range(5):      # still held down, and the website has the keyboard again
            win.hold(key, True)
        win.hold(key, False)
        time.sleep(0.4)
        check(f"{word}, held down: once for the Desk, and its repeats reach no page", words() == ["app-next", word, "ctrl-up"] and not [k for k in bare(bank_js("keys")) + bare(desk("keys")) if not k.startswith("up ")], (words(), bank_js("keys"), desk("keys")))
    time.sleep(1.7)
    win.press("b")
    check("the website has the keyboard again", until(lambda: "b" in bank_js("keys"), 5), bank_js("keys"))
    clear()
    win.hold("ctrl", True)
    win.hold("ctrl", False)
    time.sleep(0.4)
    check("Ctrl alone says nothing", words() == [], words())
    main.run("(() => { it.switching.begins('app-next') })()")      # as if nobody had heard that Ctrl was let go
    bank_js("keys.length = 0; 0")
    win.press("ctrl+left")
    check("a release nobody heard: the next Ctrl ends it, and its arrow is the website's", until(lambda: words() == ["ctrl-up"], 5) and "ctrl+arrowleft" in bank_js("keys"), (words(), bank_js("keys")))

    held()
    win.press("escape")
    time.sleep(0.7)
    win.hold("ctrl", False)
    check("Ctrl+Esc cancels; Windows opens its Start menu too", until(lambda: words() == ["app-next", "cancel"], 5), words())
    print("measured: after Ctrl+Esc our window is in front:", mine(), "| in front:", win.text_of(win.user32.GetForegroundWindow()))
    if not mine():
        win.press("escape")      # closes the Start menu
        time.sleep(1)
        back()
    check("our window is in front again", until(mine, 10), win.text_of(win.user32.GetForegroundWindow()))
    held()
    main.run("(() => { it.window.minimize() })()")
    check("the window goes while Ctrl is held: cancel", until(lambda: words()[-1:] == ["cancel"], 5), words())
    win.hold("ctrl", False)
    back()

    win.click(700, tab + 300)
    time.sleep(0.4)
    clear()
    bank_js("keys.length = 0; 0")
    win.press("alt+grave")
    check("Alt and the key above Tab, in a website: Home, and the website sees no key", until(lambda: words() == ["home"], 5) and bare(bank_js("keys")) == [], (words(), bank_js("keys")))
    back()

    over = lambda: main.run("!!it.over")
    look = lambda: win.seen(wc.window, 700, tab + 300)
    up_ = lambda: desk("desktopClient.web.over(true)")
    win.click(700, tab + 300)
    clear()
    bank_js("keys.length = 0; hits = 0; 0")
    check("over(true): yes", up_() == {"ok": True} and over() is True)
    check("copies of the screen stay blocked", win.affinity(wc.window) == 17)
    main.run("(() => { it.window.setContentProtection(false) })()")
    time.sleep(1)
    got = look()
    main.run("(() => { it.window.setContentProtection(it.blocked) })()")
    check("the website is still seen below", got.get("screen") == "0,200,0", got)
    win.click(300, tab + 40)
    win.press("k")
    time.sleep(0.5)
    check("a click and a key are the Desk's, not the website's", bank_js("[hits, keys.length]") == [0, 0] and "k" in desk("keys"), (bank_js("[hits, keys]"), desk("keys")))
    check("over(false): yes, and the website has both again", desk("desktopClient.web.over(false)") == {"ok": True} and over() is False)
    win.click(300, tab + 40)
    win.press("m")
    check("the website works as before", until(lambda: bank_js("[hits, keys.includes('m')]") == [1, True], 5), bank_js("[hits, keys]"))
    check("the Desk's own end is no news for it", events("over") == [], events("over"))
    up_()
    node.say(t="support_ask", id="o1", name="Support person")
    check("a question of ours ends it, and the Desk hears so", until(lambda: over() is False and events("over") == [{"type": "over", "on": False}], 5), events("over"))
    check("and not again while the question is there", up_() == {"ok": False, "code": "not_now"})
    node.say(t="support_ended", id="o1", reason="cancelled")
    until(lambda: main.run("it.question.open") is False, 10)
    time.sleep(1)
    clear()
    check("once more", up_() == {"ok": True})
    win.press("escape")
    check("an Esc that nothing used ends it", until(lambda: over() is False and events("over"), 5), events("over"))
    clear()
    check("once more, and the Desk goes to an address that is a file", up_() == {"ok": True})
    desk("setTimeout(() => { location.href = '/x.csv' }, 100); 0")
    check("it stays, and hears that it is no longer above", until(lambda: over() is False and events("over"), 5), events("over"))
    time.sleep(2)
    check("before the Desk hangs", up_() == {"ok": True})
    at = time.monotonic()
    desk("setTimeout(() => { const end = Date.now() + 12000; while (Date.now() < end); }, 100); 0")
    done = until(lambda: over() is False, 10)
    print("measured: a Desk that hangs lies over the website for", round(time.monotonic() - at, 1), "seconds")
    check("a Desk that hangs: the website is back by itself within 5 seconds", done and time.monotonic() - at < 5.5)
    win.click(300, tab + 40)
    check("and takes a click while the Desk still hangs", until(lambda: bank_js("hits") >= 2, 3), bank_js("hits"))
    time.sleep(12)

    ways = lambda: main.run("(({back, forward, reload}) => [back, forward, reload])(it.outside.state.tabs[0])")
    clear()
    check("back, forward and reload at the first page", ways() == [False, False, True], ways())
    bank_js("setTimeout(() => { location.href = '/page' }, 100); 0")
    check("another page of it", until(lambda: "page" in sites.jobs and ways() == [True, False, True], 15), ways())
    sites.jobs.pop("bank", None)
    check("Back goes back", wc.press_button("Back") and until(lambda: ways() == [False, True, True] and "bank" in sites.jobs, 15), ways())
    sites.jobs.pop("page", None)
    check("Forward goes forward", wc.press_button("Forward") and until(lambda: ways() == [True, False, True] and "page" in sites.jobs, 15), ways())
    load = sites.loads.get("page")
    check("Reload loads it again", wc.press_button("Reload") and until(lambda: sites.loads.get("page") != load, 15))
    picture("22-tabs")
    desk("desktopClient.web.hide(); 0")


def hears_esc():
    """What the program hears of each Esc from here on, for a check that fails: it.heard, each with its time in ms."""
    main.run("""(() => {
      if (it.heard) return;
      const e = it.escapes, all = it.heard = [], at = () => Math.round(performance.now());
      const { press, said, clear } = e;
      e.press = (now, waits) => { const r = press.call(e, now, waits); all.push([at(), 'press', Math.round(now), waits.join(), r]); return r; };
      e.said = (who, used, when) => { const r = said.call(e, who, used, when); all.push([at(), who, Math.round(when || 0), used, r]); return r; };
      e.clear = (...a) => { all.push([at(), 'clear']); return clear.apply(e, a); };
    })()""")


def esc_twice(wc):
    """Two Esc that nothing used put the window away; every other two do not."""
    desk_again()
    top = strip(wc)
    desk("window.uses = false; document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && window.uses !== null) desktopClient.escaped(window.uses) }); 0")
    check("the page that is there now answers for the Desk", desk("window.uses") is False)
    sites.jobs.pop("bank", None)
    hears_esc()

    def twice(name, where, goes, pause=0.3, keys=("escape", "escape")):
        if where:
            win.click(*where)
        time.sleep(0.4)
        main.run("(() => { it.heard.length = 0 })()")
        for key in keys:
            win.press(key)
            time.sleep(pause)
        went = until(wc.away, 2) is not None and wc.away()
        check(f"{name}: {'away' if goes else 'the window stays'}", went is goes, (main.run("it.heard"), log()[-200:]))
        if wc.away():
            back()
        time.sleep(2.2)
    the_desk, frame = (700, top + 500), (220, top + 350)
    twice("in the Desk", the_desk, True)
    twice("one Esc", the_desk, False, keys=("escape",))
    twice("2.5 seconds between", the_desk, False, 2.5)
    twice("another key between", the_desk, False, keys=("escape", "a", "escape"))
    desk("uses = true; 0")
    twice("the Desk used it", the_desk, False)
    desk("uses = null; 0")
    twice("the Desk says nothing", the_desk, False)
    desk("uses = false; 0")
    twice("in an app's frame", frame, True)
    sites.run("frame", "window.no = (e) => { if (e.key === 'Escape') e.preventDefault() }; addEventListener('keydown', no); 0")
    twice("the app used it", frame, False)
    sites.run("frame", "removeEventListener('keydown', no); document.body.insertAdjacentHTML('beforeend', '<dialog id=box>x</dialog>'); document.getElementById('box').showModal(); 0")
    twice("the first closes a box of the app's", frame, False)
    sites.run("frame", "document.getElementById('box').remove(); 0")
    main.run("(() => { it.callAt = Infinity })()")
    twice("while a call runs", the_desk, False)
    main.run("(() => { it.callAt = -Infinity })()")
    desk(f"desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.mark(null); desktopClient.web.open('bank'); 0")
    until(lambda: "bank" in sites.jobs and main.run("it.webCovered") is False, 20)
    twice("in a website", the_desk, True)
    sites.run("bank", "addEventListener('keydown', (e) => { if (e.key === 'Escape') e.stopPropagation() }, true); 0")
    twice("the website kept it to itself", the_desk, False)
    desk("desktopClient.web.hide(); 0")
    main.run("(() => { it.showPage('page', 'offline', {items: {inbox: [], tasks: []}}); it.focus() })()")
    twice("on a page of ours that covers the Desk", None, True)
    main.run("(() => { it.refresh() })()")
    node.say(t="support_ask", id="e1", name="Support person")
    time.sleep(1)
    twice("on the support question", None, False)
    node.say(t="support_ended", id="e1", reason="cancelled")
    time.sleep(1)


def real_desk(wc):
    """The Desk's own page from this repository, with stand-ins for the server's answers: its popups over a website."""
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[5]))
    from tests import test_desk_windows_client as page
    ours = lambda text: text.replace("https://erp.example.com", "https://desk.example.com")
    apps = [page.APPS[0], {**page.APPS[1], "url": "https://app.example.com/files"}]
    two = {**POST, "name": "Example Post"}
    sites.real = {"page": ours(page.render(apps)), "app": ours(page.APP_PAGE), "inbox": page.INBOX,
                  "says": {"web_sites_api.sites": {"sites": [BANK, two]}, "inbox.home": page.HOME, "desk.counts": {"approvals": 0, "tasks": 0, "overdue": 0}}}
    try:
        hears_esc()
        # The real page's own answer to Esc, as soon as it is there: nothing clicked, nothing waited for.
        for turn in ("just loaded", "loaded once more"):
            desk_again()
            until(lambda: desk("document.readyState !== 'loading'") is True, 10)
            main.run("(() => { it.heard.length = 0 })()")
            for _ in range(2):
                win.press("escape")
                time.sleep(0.3)
            went = until(wc.away, 3) is not None
            print("measured: from the first byte of the Desk's page until its keys are heard, at most", desk("(() => { const n = performance.getEntriesByType('navigation')[0]; return Math.round(n.domInteractive - n.responseStart) })()"), "ms")
            check(f"the real Desk, {turn}: Esc twice puts the window away", went, (main.run("it.heard"), log()[-300:]))
            if wc.away():
                back()
        sites.jobs.pop("bank", None)
        time.sleep(3)
        desk("document.getElementById('ph-web').click(); 0")
        tile = until(lambda: [f for f in win.named(wc.window, "Example Bank") if f[0] == "Button"], 20)
        if not check("the real Desk: its browser with the tiles", tile, desk("document.body.className + ' ' + document.getElementById('ph-web').hidden")):
            picture("23-real-desk")
            return
        win.click(*tile[-1][1:])
        if not check("a website in front", until(lambda: "bank" in sites.jobs and main.run("it.webCovered") is False, 30), log()[-300:]):
            return
        bank_js = lambda js, seconds=20: sites.run("bank", js, seconds)
        bank_js("document.body.style.background = 'rgb(0,200,0)'; window.hits = 0; window.ups = 0; document.getElementById('do').onclick = () => { hits++ }; addEventListener('mouseup', () => { ups++ }, true); 0")
        width, height = win.user32.GetSystemMetrics(0), win.user32.GetSystemMetrics(1)
        tab = strip(wc) + round((main.run("it.state.bar") + 44) * main.run("electron.screen.getPrimaryDisplay().scaleFactor"))
        over, free = (lambda: main.run("!!it.over")), (lambda on: main.run(f"(() => {{ it.window.setContentProtection({'false' if on else 'it.blocked'}) }})()"))

        def watched(what):
            """The colours seen at one place of the website while something happens, away from any box."""
            free(True)
            time.sleep(0.5)
            got, go = [], [True]

            def look():
                while go[0]:
                    got.append(win.pixel(30, height - 60))
            t = threading.Thread(target=look)
            t.start()
            try:
                what()
                time.sleep(0.5)
            finally:
                go[0] = False
                t.join()
                free(False)
            return got, sorted(set(got))
        green = lambda all_: all(g > r + 40 and g > b + 40 for r, g, b in all_)

        def box():
            win.press("alt+space")
            until(over, 5)
            time.sleep(0.5)
            win.press("escape")
            until(lambda: not over(), 5)
        win.click(700, tab + 300)
        got, seen = watched(lambda: (box(), box(), box()))
        print("measured: the website's colours while the command box opened and closed three times:", len(got), "looks,", seen)
        check("the command box: the website never flickers", len(got) > 30 and green(seen), seen)
        win.press("alt+space")
        check("the command box lies above the website", until(over, 5) and desk("document.getElementById('ph-commands').open || !document.getElementById('ph-commands').hidden"))
        time.sleep(0.7)
        picture("23-real-commands")
        win.press("q")
        time.sleep(0.4)
        check("its letters are not the website's", "q" not in bank_js("keys"), bank_js("keys"))
        bank_js("hits = ups = 0; 0")
        win.user32.SetCursorPos(230, tab + 40)      # beside the box, above the website's button
        time.sleep(0.2)
        win.mouse(True)
        time.sleep(0.6)
        print("measured: with the button held down outside the box, the Desk is still above:", over())
        win.mouse(False)
        time.sleep(0.8)
        print("measured: the release of that button reached the website", bank_js("ups"), "times")
        check("a click outside closes the box, and the website gets no click of it", until(lambda: over() is False, 5) and bank_js("hits") == 0, (over(), bank_js("hits")))
        win.click(300, tab + 40)
        check("the next click is the website's", until(lambda: bank_js("hits") == 1, 5), bank_js("hits"))
        win.hold("ctrl", True)
        win.press("grave")
        check("the switcher lies above the website", until(over, 5))
        time.sleep(0.5)
        picture("23-real-switcher")
        for key in ("right", "left"):
            win.press(key)
        time.sleep(0.4)
        win.hold("ctrl", False)
        check("Ctrl let go: it closes", until(lambda: over() is False, 5))
        time.sleep(1.5)
        print("measured: then the browser is in front:", main.run("it.outside.shown"))
        desk("document.getElementById('ph-web').click(); 0")
        until(lambda: main.run("it.outside.shown && it.webCovered === false") is True, 10)
        desk("desktopClient.web.open('post'); 0")
        check("a second tab", until(lambda: main.run("it.outside.state.active") == "post", 15))
        time.sleep(1.5)
        win.click(700, tab + 300)
        win.press("ctrl+tab")
        check("a quick Ctrl+Tab: the tab before", until(lambda: main.run("it.outside.state.active") == "bank", 5) and not over(), main.run("it.outside.state.active"))
        win.hold("ctrl", True)
        win.press("tab")
        check("held: the browser's tabs above the website", until(over, 5))
        time.sleep(0.5)
        picture("23-real-tabs")
        win.press("enter")
        time.sleep(0.3)
        win.hold("ctrl", False)
        check("Enter shows the chosen one", until(lambda: main.run("it.outside.state.active") == "post", 5) and until(lambda: over() is False, 5), main.run("it.outside.state.active"))
        # A quick swap to the application before, and back.
        time.sleep(1)
        win.press("ctrl+grave")
        check("a quick swap leaves the website", until(lambda: main.run("it.outside.shown") is False, 5))
        time.sleep(1)
        win.press("ctrl+grave")
        check("and another comes back to it", until(lambda: main.run("it.outside.shown") is True, 5))
        # The same after the Desk's page has crashed: its tiles and popups are new ones.
        load = sites.loads.get("desk")
        main.run("(() => { it.desk.webContents.forcefullyCrashRenderer() })()")
        until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 60)
        time.sleep(2)
        print("measured: after the crash the browser has", main.run("[it.outside.shown, it.outside.state.active, it.outside.views.length]"))
        desk("document.getElementById('ph-web').click(); 0")
        sites.jobs.pop("bank", None)
        tile = until(lambda: [f for f in win.named(wc.window, "Example Bank") if f[0] == "Button"], 20)
        if check("after a crash: the tiles are there again", tile or main.run("it.outside.front !== null"), win.names(wc.window)):
            desk("desktopClient.web.open('bank'); 0")
            until(lambda: main.run("it.outside.shown && it.webCovered === false && it.outside.state.active === 'bank'") is True, 15)
            desk("desktopClient.web.open('post'); 0")
            until(lambda: main.run("it.outside.state.active") == "post", 15)
            time.sleep(1.5)
            win.click(700, tab + 300)
            win.press("ctrl+tab")
            check("after a crash: a quick Ctrl+Tab is the tab before", until(lambda: main.run("it.outside.state.active") == "bank", 5), main.run("it.outside.state"))
            time.sleep(1)
            win.press("ctrl+grave")
            check("after a crash: a quick swap leaves the website", until(lambda: main.run("it.outside.shown") is False, 5))
            time.sleep(1)
            win.press("ctrl+grave")
            check("after a crash: and another comes back to it", until(lambda: main.run("it.outside.shown") is True, 5))
    finally:
        win.hold("ctrl", False)
        sites.real = None
        desk_again()


def person_starts(wc):
    """Another program has the front, and a person double-clicks our shortcut in an Explorer window: Explorer has the click, so Windows lets the program that it
    starts pass the front on. Without a box our window comes, with one the box."""
    desk_again()
    top, others = strip(wc), set(win.windows())
    front = lambda: win.user32.GetForegroundWindow()
    open_ = lambda: [h for h in win.windows() if h not in others and win.class_of(h) == "#32770"]
    # The real package beside the running one: Explorer knows nothing of the checks' settings. The same folder above it makes it a second start.
    second = root / "versions" / "0.1.0-second"
    shutil.copytree(package, second)
    shutil.copy(program / "config.json", second)
    folder = work / "shortcut"
    folder.mkdir()
    link = folder / "Start ours.lnk"
    win._powershell(f"$l = (New-Object -ComObject WScript.Shell).CreateShortcut('{link}'); $l.TargetPath = '{second / 'wc.exe'}'; $l.WorkingDirectory = '{second}'; $l.Save()")
    subprocess.Popen(["explorer.exe", str(folder)])
    shelf = until(lambda: next((h for h in win.windows() if h not in others and win.class_of(h) == "CabinetWClass"), None), 30)
    if not check("an Explorer window with the shortcut", shelf and until(lambda: win.named(shelf, "Start ours") or win.named(shelf, "Start ours.lnk"), 20), shelf and win.names(shelf)[:40]):
        return
    win.place(shelf, -2, 100, 100, 700, 500, 0x50)
    time.sleep(1)
    seen = lambda: (win.class_of(front()), win.text_of(front()), "ours" if front() == wc.window else "", len(open_()))

    def shelf_front():
        for _ in range(4):
            if front() == shelf:
                return True
            win.press("alt+tab")
            time.sleep(1)
        return front() == shelf

    def started(want, name):
        if not check(f"{name}: Explorer has the front", shelf_front(), seen()):
            return
        found = win.named(shelf, "Start ours") or win.named(shelf, "Start ours.lnk")
        win.click(*found[0][1:])
        win.click(*found[0][1:])
        check(name, until(want, 20), seen())
        time.sleep(1)
        check(f"{name}: and it stays so", want(), seen())
    started(lambda: front() == wc.window, "a double click on the shortcut brings our window")
    win.click(900, top + 700)
    for kind, opens in (("a message", lambda: sites.run("desk", "setTimeout(() => { window.said = confirm('Really?') }, 100); window.said = 'open'; 0")),
                        ("a file window", lambda: win.click(640, top + 20))):
        if kind == "a file window":
            desk("document.body.insertAdjacentHTML('beforeend', '<input id=box type=file style=\"position:fixed;left:600px;top:5px;width:200px;height:40px\">'); 0")
        opens()
        if check(f"{kind} is open", until(lambda: open_() and front() in open_(), 20), seen()):
            time.sleep(1)
            for n in ("", ", again"):
                started(lambda: open_() and front() in open_(), f"{kind} is open: a double click on the shortcut brings it{n}")
        for h in open_():
            win.user32.PostMessageW(h, 0x10, 0, 0)
        until(lambda: not open_(), 10)
        time.sleep(1)
        win.click(900, top + 700)
    win.user32.PostMessageW(shelf, 0x10, 0, 0)


def in_order(wc):
    """What the part before left behind: another program's window in front, or our question over the Desk. It is said once and put away, so the next part
    checks its own things. False: the program has ended, and nothing more can be checked."""
    if wc.process.poll() is not None:
        return check("the program still runs", False, log()[-300:])
    front = win.user32.GetForegroundWindow()
    asks = main.run("it.state.asking") is True
    if front != wc.window or asks:
        print("left behind:", win.class_of(front), win.text_of(front), "| our question is open:", asks, "| our window takes the mouse:", main.run("it.window.isEnabled()"), flush=True)
        main.run("(() => { it.act('keep_working'); it.bring() })()")
        time.sleep(1)
    return True


def boxes(wc):
    """An open box of Windows (a page's own message, a file window) is in front of our window, over a website too, whatever else asks for the front."""
    desk_again()
    top, others = strip(wc), set(win.windows())
    front = lambda: win.user32.GetForegroundWindow()
    open_ = lambda: [h for h in win.windows() if h not in others and win.class_of(h) == "#32770"]
    seen = lambda: (win.class_of(front()), win.text_of(front()), "ours" if front() == wc.window else "", "away" if wc.away() else "", len(open_()))
    in_front = lambda seconds=6: until(lambda: open_() and front() in open_() and not wc.away(), seconds)

    def shut():
        for h in open_():
            win.user32.PostMessageW(h, 0x10, 0, 0)
        return until(lambda: not open_() and main.run("it.window.isEnabled()") is True, 10)

    # Another program with a window of its own, at the bottom on the left, where no check of ours clicks. It gets the front as a person gives it.
    other = subprocess.Popen(["notepad.exe"])
    pad = until(lambda: next((h for h in win.windows() if win.class_of(h) == "Notepad"), None), 20)
    others.add(pad)
    check("the other program's window can be placed", win.place(pad, -2, 40, 500, 500, 200, 0x50) and win.rect(pad)[:2] == (40, 500), win.rect(pad))
    never = []

    def elsewhere_():
        if front() != pad:
            win.press("alt+tab")
            until(lambda: front() == pad, 5)
            time.sleep(0.5)      # the list of Alt+Tab goes
        if front() != pad:
            never.append(seen())
        return front() == pad
    elsewhere_()

    def ways(name):
        """Everything that brings the window to the front brings the box."""
        # A second start and the icon's Open come here from the checks and not from a person's click, so Windows would not let them take the front from another program:
        # they are tried with the box in front. With another program in front: the second start in person_starts, the others on a real PC (docs/guides/desktop-client.md).
        if not check(f"{name}: the box has the keyboard", in_front(), seen()):
            picture("24-box-" + name.replace(" ", "-"))
        left, _, right, bottom = win.rect(wc.window)
        for what, does in {"a click on the window behind it": lambda: win.click(right - 60, bottom - 60), "the same after another program was in front": lambda: (elsewhere_(), win.click(right - 60, bottom - 60)),
                           "a second start": lambda: subprocess.run([program / "wc.exe"], timeout=30), "the icon's Open": lambda: main.run("(() => { it.bring() })()"),
                           "a notification that is clicked, with the window put away": lambda: (main.run("(() => { it.putAway() })()"), until(wc.away, 5), until(wc.tray, 5), main.run("(() => { it.notice('inbox') })()"), wc.balloon())}.items():
            does()
            check(f"{name}: {what} brings it", in_front(), seen())
        desk("got.length = 0; keys.length = 0; 0") if name.startswith("a file") else None
        # Not Alt+Space: the box has the keyboard, and Windows opens the box's own menu with it.
        for combo in ("ctrl+grave", "ctrl+tab"):
            win.press(combo)
            time.sleep(0.3)
        check(f"{name}: the keys of the Desk change nothing", in_front(), seen())

    def site():
        desk(f"desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.mark(null); desktopClient.web.open('bank'); 0")
        return until(lambda: "bank" in sites.jobs and main.run("[it.outside.shown, it.webCovered]") == [True, False], 20)

    for who, name in (("desk", "Desk"), ("frame", "embedded page")):
        check(f"{name}: a website is on top", site())
        win.click(700, top + 400)
        at = len(log())
        sites.run(who, "setTimeout(() => { window.said = confirm('Really?') }, 100); window.said = 'open'; 0")
        ways(f"a box of the {name}")
        check(f"{name}: the log says whose it is", re.findall(r"box: .*", log()[at:])[:1] == [f"box: open, {name}"], log()[at:])
        win.press("enter")
        check(f"{name}: and it takes the answer", until(lambda: not open_(), 5) and until(lambda: sites.run(who, "window.said", 5) is True, 5), seen())
        check(f"{name}: the website is as it was, with the keyboard", until(lambda: main.run("it.window.isEnabled()") is True and front() == wc.window, 5) and main.run("it.outside.front.webContents.isFocused()") is True, seen())
        shut()

    # Two at once: the second waits for the first and is not lost behind the window.
    at = len(log())
    sites.run("desk", "setTimeout(() => { window.said = confirm('One?') }, 100); window.said = 'open'; 0")
    until(open_, 10)
    sites.run("frame", "setTimeout(() => { window.said = confirm('Two?') }, 100); window.said = 'open'; 0")
    time.sleep(2)
    check("two boxes at once: one is seen, and it is in front", len(open_()) == 1 and in_front(), (seen(), [win.style(h)[0] == wc.window for h in open_()]))
    for h in open_()[:1]:
        win.press("enter")
    check("then the other, in front too", logged("box: open, embedded page", at) and in_front() and len(open_()) == 1, seen())
    win.press("enter")
    check("both have their answer", until(lambda: [sites.run(w, "window.said", 3) for w in ("desk", "frame")] == [True, True], 8), seen())
    shut()

    desk("desktopClient.web.hide(); 0")
    desk("document.body.insertAdjacentHTML('beforeend', '<input id=box type=file style=\"position:fixed;left:600px;top:20px;width:200px;height:40px\">'); 0")
    # A box closes with the other program right behind our window. The box had the front: our window has it then. The other program had it: it keeps it.
    def file_window():
        win.click(640, top + 40)
        return until(open_, 20) and in_front() and time.sleep(1) is None      # until it takes keys

    def message():
        sites.run("desk", "setTimeout(() => { window.said = confirm('Really?') }, 100); window.said = 'open'; 0")
        return until(open_, 20) and in_front() and time.sleep(1) is None

    def box_closes(opens, person):
        """Who has the front when the box has closed; person: where the person is by then."""
        elsewhere_()
        win.click(700, top + 400)
        if not until(lambda: front() == wc.window, 5) or not opens():
            return "did not open", seen()
        if person != "at the box" and not elsewhere_():
            return "not in the other program", seen()
        if person == "types there":
            win.press("left")
        if person == "came back":
            left, high, right, _ = win.rect(open_()[0])
            win.click((left + right) / 2, high + 12)
            in_front()
        if person in ("at the box", "came back"):
            win.press("escape")
        else:
            for h in open_():
                win.user32.PostMessageW(h, 0x10, 0, 0)
        if not until(lambda: not open_(), 10):
            return "did not close", seen()
        time.sleep(1)
        return "ours" if front() == wc.window else "the other" if front() == pad else seen()
    for name, opens in (("a file window", file_window), ("a message", message)):
        for person, times, who_ in (("at the box", 4, "ours"), ("came back", 2, "ours"), ("in the other program", 4, "the other"), ("types there", 2, "the other")):
            got = []
            for _ in range(times):
                got.append(box_closes(opens, person))
                shut()
            check(f"{name} closes, {times} times, the person {'is ' if person[:2] in ('at', 'in') else ''}{person}: {who_} has the front", got == [who_] * times, got)
    win.click(700, top + 400)
    until(lambda: front() == wc.window, 5)
    win.click(640, top + 40)
    if check("a file window opens", until(open_, 20), seen()):
        time.sleep(2)
        picture("24-file-window")
        ways("a file window")
        check("a file window: the Desk heard none of the keys", words() == [], words())
        desk("desktopClient.unsaved(['Drive']); 0")
        main.run("(() => { it.quit(true, false) })()")
        check("a file window: a question of our own page behind it: still the file window", in_front(), seen())
        win.press("escape")
        # Seen on 29 December 2026 and 1 January 2027, not at every run: Windows gave the front to the other program (boxes.js, closed). Should it come again, this says what is needed.
        check("a file window: Esc closes it, and the window has the keyboard", until(lambda: not open_() and front() == wc.window, 8),
              lambda: (seen(), "takes the mouse:", main.run("it.window.isEnabled()"), "at our button:", win.class_of(win.root_at(400, 412)), "left open:", [(win.class_of(h), win.text_of(h)) for h in win.windows(wc.process.pid)]))
        win.user32.PostMessageW(pad, 0x10, 0, 0)      # the other program has done its part: it is not in the way of what follows
        until(lambda: pad not in win.windows(), 5)
        check("then our question is there", until(lambda: win.named(wc.window, "Keep working"), 10), win.names(wc.window))
        check("Keep working: the question goes", wc.press_button("Keep working") and until(lambda: main.run("it.state.asking") is False, 5), lambda: (seen(), main.run("it.window.isEnabled()")))
        desk("desktopClient.unsaved([]); 0")
    shut()
    check("the other program had the front each time the checks gave it to it", not never, never)
    other.terminate()
    for h in [pad]:
        win.user32.PostMessageW(h, 0x10, 0, 0)
    desk_again()


def keys_after_crash(wc):
    """Both pairs of keys, after a page or a frame has ended by itself."""
    desk_again()
    top = strip(wc)

    def pressed(name, x=700, y=500):
        win.click(x, top + y)
        time.sleep(0.4)
        desk("got.length = 0; keys.length = 0; 0")
        for combo in ("ctrl+grave", "ctrl+tab", "ctrl+shift+grave", "ctrl+shift+tab"):
            win.press(combo)
            time.sleep(0.3)
        want = ["app-next", "ctrl-up", "tab-next", "ctrl-up", "app-previous", "ctrl-up", "tab-previous", "ctrl-up"]
        check(f"{name}: both pairs of keys are the Desk's, each once", until(lambda: words() == want, 4), words())

    def crashes(name, js, held=False):
        load = sites.loads.get("desk")
        if held:
            win.click(700, top + 500)
            win.hold("ctrl", True)
            win.press("grave")
        main.run(js)
        back_ = until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 60)
        if held:
            win.hold("ctrl", False)
        check(f"{name}: the Desk is back", back_, log()[-400:])
        time.sleep(1)
    crash = "(() => { it.desk.webContents.forcefullyCrashRenderer() })()"
    crashes("the Desk's page crashed", crash)
    pressed("the Desk's page crashed")
    crashes("it crashed while the keys were held", crash, held=True)
    pressed("it crashed while the keys were held")

    editor = "web-apps/apps/doc"
    desk(f"const f = document.createElement('iframe'); f.src = 'https://chat.example.com/{editor}'; f.style = 'position:fixed;left:450px;top:200px;width:300px;height:200px'; document.body.append(f); 0")
    if check("an editor in a process of its own", until(lambda: sites.run(editor, "1 + 1", 5) == 2, 30)):
        time.sleep(6)       # the pages in front are looked through every 5 seconds
        win.click(550, top + 300)
        main.run("(() => { process.kill(it.desk.webContents.mainFrame.framesInSubtree.find(f => f.url.includes('/web-apps/')).osProcessId) })()")
        time.sleep(3)
        desk("got.length = 0; keys.length = 0; 0")
        win.press("ctrl+grave")
        win.press("ctrl+tab")
        got = until(lambda: words() == ["app-next", "ctrl-up", "tab-next", "ctrl-up"], 4)
        check("the editor crashed with the keyboard in it: the keys work without a click", got, words())
        pressed("the editor crashed, a click on what is left of it", 550, 300)
        pressed("the editor crashed, a click on the Desk")
    desk_again()

    desk(f"desktopClient.web.sites({json.dumps([BANK, POST])}); desktopClient.web.mark(null); 0")
    for name, two in (("the website crashed", False), ("one of two websites crashed", True)):
        for who in ("bank", "page"):
            sites.jobs.pop(who, None)
        if two:
            desk("desktopClient.web.open('post'); 0")
            until(lambda: "page" in sites.jobs, 20)
        desk("desktopClient.web.open('bank'); 0")
        until(lambda: "bank" in sites.jobs and main.run("it.webCovered") is False, 20)
        win.click(700, top + 400)
        at = len(log())
        main.run("(() => { it.outside.front.webContents.forcefullyCrashRenderer() })()")
        check(f"{name}: it is told", logged("web: a page ended by itself", at))
        time.sleep(2)
        desk("got.length = 0; keys.length = 0; 0")
        win.press("ctrl+grave")
        win.press("ctrl+tab")
        check(f"{name}: the keys work without a click", until(lambda: words() == ["app-next", "ctrl-up", "tab-next", "ctrl-up"], 4), (words(), main.run("[it.outside.shown, it.outside.state]")))
        pressed(name)
    desk("desktopClient.web.hide(); 0")


ANSWERS = """desktopClient.on('key', (k) => { if (k && k.id && !window.silent) postMessage({source: 'desk', type: 'key-taken', id: k.id}, location.origin); });
postMessage({source: 'desk', type: 'hello', can: ['key-taken']}, location.origin); 0"""


def silent_desk(wc):
    """Ctrl + the key above Tab while the Desk's page hangs: after 6 seconds our box asks whether to wait or to load the Desk again (CONTRACT.md, section 9)."""
    top, others = strip(wc), set(win.windows())
    page_box = lambda: [h for h in win.windows() if h not in others and win.class_of(h) == "#32770"]
    box = lambda: [h for h in win.windows(wc.process.pid) if h not in others and win.class_of(h) == "Chrome_WidgetWin_1" and win.style(h)[0] == wc.window]
    front = lambda: win.user32.GetForegroundWindow()
    seen = lambda: ([(win.class_of(h), win.text_of(h)) for h in box()], win.class_of(front()), log()[-300:])
    crashes = lambda: main.run("JSON.parse(require('node:fs').readFileSync(it.faults.file, 'utf8')).queue.filter(r => r.kind === 'page_crashed' && r.part === 'desk').length") or 0

    def fresh(knows=True):
        """A Desk that runs; one that we made to hang for good ends first, and comes back by itself as after a crash."""
        nonlocal hangs
        if hangs:
            load, hangs = sites.loads.get("desk"), False
            main.run("(() => { it.desk.webContents.forcefullyCrashRenderer() })()")
            check("the Desk runs again", until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 40), seen())
        desk_again()
        if knows:
            desk(ANSWERS)
            check("the client knows that this Desk answers", until(lambda: main.run("it.state.takesKeys") is True, 5))
        win.click(700, top + 500)
        time.sleep(0.5)

    def settled():
        """The box takes keys only after its first second."""
        time.sleep(1.5)

    def hang(seconds):
        nonlocal hangs
        hangs = seconds >= 600
        desk(f"setTimeout(() => {{ const end = Date.now() + {seconds * 1000}; while (Date.now() < end); }}, 100); 0")
        time.sleep(0.5)

    def at_button(words_):
        """Where the page of the box has this button, on the screen."""
        return main.run(f"""it.asks && it.asks.webContents.executeJavaScript(`(() => {{ const r = [...document.querySelectorAll('button')].find(b => b.innerText === '{words_}').getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2] }})()`).then(at => {{ const b = it.asks.getContentBounds(); return [Math.round(b.x + at[0]), Math.round(b.y + at[1])] }})""")

    def asked(name):
        """One press, and the seconds until the box."""
        nonlocal shown_at
        at = time.monotonic()
        win.press("ctrl+grave")
        came = until(box, 12)
        shown_at = time.monotonic()
        took = time.monotonic() - at
        print(f"measured: {name}: the box after {took:.1f} seconds", flush=True)
        check(f"{name}: one press, and the box comes after 6 seconds", came and 5.5 < took < 9, (took, seen()))
        check(f"{name}: it is in front", until(lambda: box() and front() == box()[0], 5), seen())
        return bool(came)

    hangs, shown_at = False, 0
    pid = wc.process.pid
    fresh()
    win.press("ctrl+grave")
    got = until(lambda: [k["key"] if isinstance(k, dict) else k for k in words()] == ["app-next", "ctrl-up"], 5)
    check("a Desk that runs gets the key once, with an id, then the release", got, words())
    check("and has answered: nothing waits", until(lambda: main.run("it.silent.waits") is False, 3))
    desk("got.length = 0; 0")
    hang(3)
    win.press("ctrl+grave")
    win.press("ctrl+shift+grave")
    time.sleep(9)
    check("busy for 3 seconds: no box, and the Desk has all keys in their order", not box() and [k["key"] if isinstance(k, dict) else k for k in words()] == ["app-next", "ctrl-up", "app-previous", "ctrl-up"], (words(), seen()))

    fresh()
    load = sites.loads.get("desk")
    hang(25)
    if asked("busy for 25 seconds"):
        picture("25-the-desk-is-not-answering")
        words_in = lambda: str(win.names(box()[0])) if box() else ""
        check("the agreed words", until(lambda: all(t in words_in() for t in ("The Desk isn't answering.", "What isn't saved will be lost.", "Wait", "Load again")), 15), words_in)
        check("one box", len(box()) == 1, seen())
        check("it goes by itself when the Desk answers", until(lambda: not box(), 25), seen())
        check("nothing was loaded again", sites.loads.get("desk") == load and desk("1 + 1") == 2)
        check("our window has the front", until(lambda: front() == wc.window, 5), seen())

    # A key held down: its many answers come all at once when the Desk wakes up.
    fresh()
    hang(12)
    main.run("(() => { for (let n = 0; n < 200; n++) it.deskKey('app-next', 'desk') })()")
    check("200 repeats: one box", until(box, 9) and len(box()) == 1, seen())
    check("and it goes when they are answered", until(lambda: not box(), 15), seen())
    time.sleep(7)
    check("and no other comes", not box() and main.run("it.silent.waits") is False, seen())

    fresh()
    load_before = sites.loads.get("desk")
    hang(600)
    if asked("hangs for good"):
        for k in ("enter", "escape", "tab", "space"):
            win.press(k)
        time.sleep(0.3)
        check("keys meant for the Desk do nothing in its first second", box() and sites.loads.get("desk") == load_before, seen())
        settled()
        win.press("enter")
        check("Wait has the keyboard, and closes it", until(lambda: not box(), 5), seen())
        time.sleep(8)
        check("it does not come by itself", not box(), seen())
        asked("after Wait")
        settled()
        win.press("escape")
        check("Esc is the same as Wait", until(lambda: not box(), 5) and "loads the Desk again" not in log(), seen())
        asked("once more")
        button = at_button("Wait")
        if check("the button Wait is there", button, seen()):
            win.click(*button)
            early = time.monotonic() - shown_at
            check(f"Wait takes the mouse at once, here after {early:.1f} seconds", until(lambda: not box(), 3) and "loads the Desk again" not in log(), (early, seen()))

    def loads_again(name):
        """From the box; the client, and what else is open in it, goes on."""
        nonlocal hangs
        load, at, kept = sites.loads.get("desk"), len(log()), crashes()
        button = at_button("Load again")
        if not check(f"{name}: the button is there", button, seen()):
            return
        win.click(*button)
        early = time.monotonic() - shown_at
        time.sleep(1.5)
        if early < 0.9:
            if not check(f"{name}: a click in the first second does nothing, and is not kept", box() and sites.loads.get("desk") == load, (early, seen())):
                return
        else:
            print(f"not tried: {name}: a click in the first second, it came after {early:.1f} seconds", flush=True)
        begins = time.monotonic()
        if box():      # else that one counted already, as it should
            win.click(*button)
        back_ = until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 40)
        print(f"measured: {name}: the Desk is there again after {time.monotonic() - begins:.1f} seconds", flush=True)
        check(f"{name}: the Desk is there again", back_, seen())
        hangs = hangs and not back_
        first = sites.loads.get("desk")
        time.sleep(4)
        check(f"{name}: loaded once, no box and no question is left", sites.loads.get("desk") == first and not box() and main.run("[it.window.isEnabled(), it.state.asking, it.again]") == [True, False, False], seen())
        check(f"{name}: the same program, and no crash is told", wc.process.poll() is None and wc.process.pid == pid and crashes() == kept and "ended by itself" not in log()[at:], (crashes(), log()[at:]))
        win.click(700, top + 500)
        desk("got.length = 0; 0")
        win.press("ctrl+grave")
        check(f"{name}: the keys work", until(lambda: words() == ["app-next", "ctrl-up"], 4), words())

    # What would hold a page up that leaves by itself: unsaved work, a question of the page's own, a request and a file on their way.
    fresh()
    win.click(300, top + 40)
    desk("desktopClient.unsaved(['Drive']); addEventListener('beforeunload', (e) => { e.preventDefault(); e.returnValue = 'x'; }); fetch('/next?who=nobody&load=1'); const up = new FormData(); up.append('f', new Blob([new Uint8Array(3e7)])); fetch('/said', {method: 'POST', body: up}); 0")
    hang(600)
    if asked("unsaved work, a request and a file on their way"):
        loads_again("unsaved work, a request and a file on their way")

    # The keyboard in an application that has a process of its own.
    fresh()
    editor = "web-apps/apps/doc"
    sites.jobs.pop(editor, None)
    desk(f"const f = document.createElement('iframe'); f.src = 'https://chat.example.com/{editor}'; f.style = 'position:fixed;left:450px;top:200px;width:300px;height:200px'; document.body.append(f); 0")
    check("an application in a process of its own", until(lambda: editor in sites.jobs and sites.run(editor, "1 + 1", 5) == 2, 30))
    win.click(550, top + 300)
    time.sleep(0.5)
    hang(600)
    check("that application still runs", sites.run(editor, "document.hasFocus()", 5) is True)
    if asked("the keyboard in an application"):
        loads_again("the keyboard in an application")

    # A website in front of the Desk that hangs.
    fresh()
    sites.jobs.pop("bank", None)
    desk(f"desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.mark(null); desktopClient.web.open('bank'); 0")
    check("a website is in front", until(lambda: "bank" in sites.jobs and main.run("[it.outside.shown, it.webCovered]") == [True, False], 20))
    win.click(700, top + 400)
    hang(600)
    if asked("a website in front"):
        loads_again("a website in front")
        check("the website is still open", main.run("it.outside.state.tabs.length") == 1 and sites.run("bank", "1 + 1", 5) == 2, main.run("it.outside.state"))

    # A page that crashes under the box: as always, after 2 seconds, and the box goes.
    fresh()
    load = sites.loads.get("desk")
    hang(600)
    if asked("it crashes under the box"):
        hangs = False
        main.run("(() => { it.desk.webContents.forcefullyCrashRenderer() })()")
        check("the box goes with the page", until(lambda: not box(), 5), seen())
        check("and the Desk comes back by itself", until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 40), seen())

    # Another box over the Desk: ours waits for it, and begins anew.
    fresh()
    desk("window.silent = true; 0")
    win.press("ctrl+grave")
    time.sleep(2)
    desk("setTimeout(() => { window.said = confirm('Really?') }, 100); 0")
    check("a question of the page is open", until(page_box, 5), seen())
    time.sleep(6)
    check("no second box over it", len(page_box()) == 1 and not box(), seen())
    win.press("enter")
    time.sleep(3)
    check("and none at once after it", not box(), seen())
    check("but 6 seconds after it", until(box, 6), seen())
    settled()
    win.press("escape")
    until(lambda: not box(), 5)

    # An older Desk, which knows nothing of this.
    fresh(knows=False)
    hang(12)
    win.press("ctrl+grave")
    time.sleep(9)
    check("an older Desk: never the box", not box(), seen())
    check("and it gets the word alone", until(lambda: words() == ["app-next", "ctrl-up"], 10), words())
    desk_again()


def no_connection(wc):
    """The page of the last copy goes when the connection is back, whatever happened to it; and a sign-out without a connection reaches the server later."""
    desk_again()
    keep = "desktopClient.keepOffline([{title: 'Leave request', detail: 'Two days'}], []); 0"
    seen = lambda: main.run("[it.deskInFront(), it.slots.page.view.getVisible(), it.pageNow()[0]]")
    shows = lambda: any("Leave request" in n for n in win.names(wc.window))
    lost = lambda: (node.say(t="state", state="lost", code=""), logged("page: offline", at, 15))[1]
    crash = "(() => { it.slots.page.view.webContents.forcefullyCrashRenderer() })()"

    at = len(log())
    desk(keep)
    check("no connection: the last copy is shown", lost() and until(shows, 15))
    at = len(log())
    main.run(crash)
    check("its page crashed: it comes again", logged("page: offline", at, 10) and until(shows, 15))
    main.run(crash)
    node.up()
    time.sleep(3)
    check("its page crashed as the connection came back: the Desk is in front", seen() == [True, False, ""], seen())
    desk("got.length = 0; keys.length = 0; 0")
    win.press("ctrl+grave")
    check("and has the keyboard", until(lambda: words() == ["app-next", "ctrl-up"], 4), words())

    at = len(log())
    check("no connection again", lost())
    sites.jobs.pop("login", None)
    desk("setTimeout(() => { location.href = '/login' }, 50); 0")
    time.sleep(0.3)
    node.up()
    check("the Desk went to the sign-in as the connection came back: the sign-in is in front", until(lambda: "login" in sites.jobs and seen() == [True, False, ""], 15), seen())
    check("what our sites kept is wiped", logged("sign-out: what our sites kept is wiped", at))
    here = "login"

    out = "https://desk.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout"
    for name, answer in (("no answer", False), ("the way in is down", 502)):
        time.sleep(4)
        load = sites.loads.get("desk")
        sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        if not check(f"sign-out, {name}: the Desk is there", until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 40)):
            return
        time.sleep(1)
        desk(keep)
        check(f"sign-out, {name}: there is a copy", main.run("it.offline.empty") is False)
        sites.out, sites.outs[:], asked, at = answer, [], len(sites.opened), len(log())
        sites.jobs.pop("login", None)
        desk(f"desktopClient.signedOut(); {keep}; setTimeout(() => {{ location.href = '{out}' }}, 300); 0")
        time.sleep(0.2)
        check(f"sign-out, {name}: the copy is gone at once, and one that comes late is not taken", main.run("it.offline.empty") is True)
        check(f"sign-out, {name}: the page says that there is no connection", logged("page: offline", at, 15) and not shows())
        until(lambda: len(sites.outs) >= 3, 30)
        check(f"sign-out, {name}: it is tried again, as the one who leaves", len(sites.outs) >= 3 and all("sid=" in c for c in sites.outs), len(sites.outs))
        check(f"sign-out, {name}: never the Desk, and nothing is wiped before", len(sites.opened) == asked and "kept is wiped" not in log()[at:], log()[at:])
        sites.out = True
        check(f"sign-out, {name}: it arrives, then the sign-in", until(lambda: "login" in sites.jobs, 40) and "sid=" in sites.outs[-1] and len(sites.opened) == asked)
        check(f"sign-out, {name}: then what our sites kept is wiped", logged("sign-out: what our sites kept is wiped", at))
        here = "login"
    # The server answers every time with an error of its own: that ends too, or nobody could sign in on this PC. The page says nothing before it goes there.
    time.sleep(4)
    load = sites.loads.get("desk")
    sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
    if not check("sign-out, only errors: the Desk is there", until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 40)):
        return
    time.sleep(1)
    mark = root / "data" / "signed-out"
    check("sign-out, only errors: no mark before", not mark.exists())
    sites.out, sites.outs[:], asked, at = 500, [], len(sites.opened), len(log())
    sites.jobs.pop("login", None)
    sites.signs_in = True
    desk(f"setTimeout(() => {{ location.href = '{out}' }}, 50); 0")
    check("sign-out without a word: the mark for the next start is there, before the server has answered well", until(mark.exists, 10) and main.run("!!it.out && it.due.told") is True)
    until(lambda: len(sites.outs) >= 4, 60)
    check("sign-out, only errors: nothing is wiped while it is tried", "kept is wiped" not in log()[at:] and len(sites.opened) == asked, log()[at:])
    check("sign-out, only errors: after the fifth it ends, with the wipe", logged("sign-out: the server answers with errors only", at, 60) and logged("sign-out: what our sites kept is wiped", at, 20), log()[at:])
    check("sign-out, only errors: then the sign-in, and nobody is signed in", until(lambda: "login" in sites.jobs, 40) and len(sites.outs) == 5 and not any("sid=" in c for c in sites.opened[asked:]), (len(sites.outs), len(sites.opened) - asked))
    sites.out, sites.signs_in = True, False
    here = "login"
    # Half done: the business system has ended its sign-in, and the connection goes before the sign-in service hears of it.
    for name, host, path in (("the Desk's address", "desk", "/outpost.goauthentik.io/sign_out"), ("the sign-in service", "sso", "/application/o/suite/end-session/")):
        time.sleep(4)
        load = sites.loads.get("desk")
        sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        if not check(f"half a sign-out, {name}: the Desk is there", until(lambda: sites.loads.get("desk") != load and main.run(SETTLED + " && it.state.deskReady") is True, 40)):
            return
        time.sleep(1)
        desk(keep)
        main.run(f"it.session.cookies.set({{ url: 'https://{host}.example.com', name: 'known', value: '1', secure: true, expirationDate: Date.now() / 1000 + 9999 }}).then(() => 1)")
        sites.next, sites.next_up, sites.nexts[:], sites.outs[:], asked, at = f"https://{host}.example.com{path}", False, [], [], len(sites.opened), len(log())
        sites.jobs.pop("login", None)
        desk(f"desktopClient.signedOut(); setTimeout(() => {{ location.href = '{out}' }}, 300); 0")
        check(f"half a sign-out, {name}: the page says that there is no connection, without the copy", logged("page: offline", at, 15) and main.run("it.offline.empty") is True and not shows())
        until(lambda: len(sites.nexts) >= 3, 30)
        check(f"half a sign-out, {name}: that address is tried again, as the one it knows, and not the first", len(sites.nexts) >= 3 and all("known=1" in c for c in sites.nexts) and len(sites.outs) == 1, (len(sites.nexts), len(sites.outs)))
        check(f"half a sign-out, {name}: never the Desk before", len(sites.opened) == asked and "kept is wiped" not in log()[at:], log()[at:])
        sites.next_up = True
        check(f"half a sign-out, {name}: it arrives, then the sign-in, and still no Desk", until(lambda: "login" in sites.jobs, 40) and "known=1" in sites.nexts[-1] and len(sites.opened) == asked)
        gone = "it.session.cookies.get({ name: 'known' }).then((c) => c.length)"
        check(f"half a sign-out, {name}: everything is wiped before a Desk comes", logged("sign-out: what our sites kept is wiped", at) and main.run(gone) == 0 and len(sites.opened) == asked)
        sites.next = ""
    time.sleep(4)
    sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
    check("the next sign-in works", until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 40))


def colours(wc):
    """The window and its pages have the colour of the person's Desk, and only while that person is there."""
    desk_again()
    theme = lambda: main.run("it.theme")
    of = lambda slot: main.run(f"it.slots.{slot}.view.webContents.executeJavaScript('[document.documentElement.dataset.colour, document.documentElement.dataset.theme, getComputedStyle(document.body).backgroundColor]')")
    rgb = lambda name, dark, which: "rgb(%d, %d, %d)" % tuple(bytes.fromhex(main.run(f"require('./colours.js').deskColours('{name}', {str(dark).lower()}).{which}")[1:]))
    check("the default first", theme()["colour"] == "unformat", theme())
    desk(f"desktopClient.web.sites({json.dumps([BANK, POST])}); desktopClient.web.mark(null); 0")
    for name, dark in (("ocean", False), ("plum", True)):
        mode = "dark" if dark else "light"
        desk(f"desktopClient.look('{name}', {str(dark).lower()}); 0")
        check(f"{name}, {mode}: the window", until(lambda: theme() == {"colour": name, "dark": dark}, 5), theme())
        desk("desktopClient.web.open('bank'); 0")
        time.sleep(2)
        picture(f"21-{name}-{mode}-website")
        main.run("(() => { it.outside.newTab(); it.focus() })()")
        check(f"{name}, {mode}: the tabs and the box", until(lambda: of("web") == [name, mode, rgb(name, dark, "canvas")], 5), of("web"))
        time.sleep(1)
        picture(f"21-{name}-{mode}-new-tab")
        main.run("(() => { it.outside.go('other.example.com/form?id=7') })()")
        time.sleep(1)
        picture(f"21-{name}-{mode}-ask")
        main.run("(() => { it.outside.close(it.outside.state.active) })()")
        main.run("(() => { it.showPage('page', 'offline', {items: {inbox: [], tasks: []}}) })()")
        check(f"{name}, {mode}: a page of ours that comes later", until(lambda: of("page") == [name, mode, rgb(name, dark, "canvas")], 5), of("page"))
        time.sleep(1)
        picture(f"21-{name}-{mode}-offline")
        main.run("(() => { it.refresh() })()")
    desk("desktopClient.look('no-such-name', true); 0")
    check("a name that is not on the list: the default", until(lambda: theme() == {"colour": "unformat", "dark": True}, 5), theme())
    desk("desktopClient.look('ocean', true); 0")
    until(lambda: theme()["colour"] == "ocean", 5)
    desk("desktopClient.signedOut(); desktopClient.look('ocean', true); 0")
    time.sleep(1)
    check("after the sign-out the default, whatever the page of the one who left says", theme()["colour"] == "unformat", theme())
    desk_again()
    check("the next Desk may say its own", desk("desktopClient.look('forest', false); 1") == 1 and until(lambda: theme()["colour"] == "forest", 5), theme())
    at = len(sites.opened)
    desk("setTimeout(() => { location.href = 'https://desk.example.com/login' }, 100); 0")
    check("a sign-in page: the default", until(lambda: theme()["colour"] == "unformat", 10), theme())
    until(lambda: main.run("it.desk.webContents.getURL()") == "https://desk.example.com/login", 10)
    desk_again()


def readable(path):
    try:
        return path.read_bytes() is not None
    except OSError:
        return False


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
    desk("desktopClient.unsaved(['Mail', 'Drive']); 0")
    check("more unsaved work while it asks: it names both", until(lambda: "You have unsaved work in Mail, Drive." in main.run("it.slots.page.view.webContents.executeJavaScript('document.body.innerText')"), 5))
    desk("desktopClient.unsaved(['Drive']); 0")
    check("one of them is saved: it names the other", until(lambda: "You have unsaved work in Drive." in main.run("it.slots.page.view.webContents.executeJavaScript('document.body.innerText')"), 5))
    desk("desktopClient.unsaved([]); 0")
    check("all is saved: the question goes by itself, and the Desk is there", until(lambda: main.run("[it.state.asking, it.deskInFront()]") == [False, True], 5) and wc.ended(2) is None and desk("1 + 1") == 2)
    desk("desktopClient.unsaved(['Mail']); 0")
    wc.quit_from_tray()
    until(lambda: win.named(wc.window, "Keep working"), 15)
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
    before = len(sites.opened), sites.loads.get("desk")
    said = desk("""for (const [src, left, sandbox] of [['https://chat.example.com/chat', 450, 1], ['https://app.example.com/mail', 960, 0]]) {
      const f = document.createElement('iframe'); f.src = src; f.style = `position:fixed;left:${left}px;top:200px;width:500px;height:350px;border:0`;
      f.allow = 'fullscreen; clipboard-read; clipboard-write; camera; microphone; display-capture; autoplay';
      if (sandbox) f.sandbox = 'allow-same-origin allow-scripts allow-forms allow-popups allow-popups-to-escape-sandbox allow-downloads allow-modals allow-top-navigation-by-user-activation';
      document.body.append(f); } 0""")
    return check("Chat, a call in it and another site are there", until(lambda: {"chat", "call", "mail"} <= set(sites.jobs)),
                 lambda: (said, before, (len(sites.opened), sites.loads.get("desk")), sorted(sites.jobs), main.run("[it.page, it.veiled, it.desk.webContents.isLoading(), it.state.deskReady, ...it.desk.webContents.mainFrame.framesInSubtree.map((f) => f.url)]"), log()[-600:]))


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


def sounds(wc):
    """Chat and a website that may have the microphone, at the same time, and several sounds at once. Only told: what is right here is the coordinator's to say."""
    if "chat" not in sites.jobs and not open_chat():
        return
    top = strip(wc)
    MIC = """(async () => { try { const s = await navigator.mediaDevices.getUserMedia({audio: true}), c = new AudioContext(), a = c.createAnalyser(); c.createMediaStreamSource(s).connect(a); window.mic = s; window.loud = async () => {
      await c.resume(); let top = 0; const d = new Float32Array(a.fftSize), end = Date.now() + 2500; while (Date.now() < end) { a.getFloatTimeDomainData(d); for (const v of d) top = Math.max(top, Math.abs(v)); await new Promise((r) => setTimeout(r, 20)); }
      const t = s.getAudioTracks()[0]; return [t.readyState, t.muted, top > 0.01]; }; return 'given'; } catch (e) { return 'no: ' + e.name; } })()"""
    PLAY = "(async () => { const c = window.tone = new AudioContext(), o = c.createOscillator(), g = c.createGain(); g.gain.value = 0.2; o.connect(g).connect(c.destination); o.start(); await Promise.race([c.resume(), new Promise((r) => setTimeout(r, 2000))]); return c.state })()"
    win.click(300, top + 40)
    chat = sites.run("chat", MIC, 20)
    sites.jobs.pop("bank", None)
    desk(f"desktopClient.web.sites({json.dumps([{**BANK, 'media': True}])}); desktopClient.web.mark(null); desktopClient.web.open('bank'); 0")
    until(lambda: "bank" in sites.jobs and main.run("it.webCovered") is False, 20)
    win.click(700, top + 400)
    bank = sites.run("bank", MIC, 20)
    print("measured: the microphone, Chat first:", chat, "| then the website:", bank)
    levels = {}
    ask = [threading.Thread(target=lambda w=w: levels.update({w: sites.run(w, "loud()", 20)})) for w in ("chat", "bank")]
    [t.start() for t in ask]
    [t.join() for t in ask]
    print("measured: both at the same moment [state, muted, a sound comes in]:", levels)
    check("Chat and the website: neither loses the microphone to the other", (chat, bank) == ("given", "given") and levels == {"chat": ["live", False, True], "bank": ["live", False, True]}, (chat, bank, levels))
    states = {who: sites.run(who, PLAY, 20) for who in ("bank", "chat", "mail", "desk")}
    time.sleep(3)
    heard = main.run("({ desk: it.desk.webContents.isCurrentlyAudible(), website: it.outside.front.webContents.isCurrentlyAudible() })")
    print("measured: sounds at once:", states, heard)
    check("several pages play at once", set(states.values()) == {"running"}, (states, heard))
    for who in ("bank", "chat", "mail", "desk"):
        sites.run(who, "tone.close(); window.mic && mic.getTracks().forEach((t) => t.stop()); 0")
    desk("desktopClient.web.hide(); 0")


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
    check(f"Chat at {name}: found and emptied", until(lambda: main.run("it.emptying.size === 0 && !it.state.chatsGo"), 5), (main.run("[...it.emptying]"), log()[at:]))
    check(f"Chat at {name}: the Desk's page stays", sites.loads.get("desk") == load)
    sites.jobs["chat"] = servers.queue.Queue()
    left = sites.run("chat", "1", 3)
    check(f"Chat at {name}: it is gone", "no answer" in str(left), left)


def moved_blank(wc):
    moved(wc, False)


def waits(wc):
    """The Desk still loads something, so the app waits longer for Chat to go: no link opens in that time either."""
    if not move_chat():
        return
    desk("document.getElementById('do').onclick = () => { window.clicks = (window.clicks || 0) + 1; window.open('https://app.example.com/page') }; got.length = 0;"
         "const f = document.createElement('iframe'); f.src = 'https://app.example.com/slow'; document.body.append(f); 0")
    back()
    sites.run("chat", "setTimeout(() => { const end = Date.now() + 40000; while (Date.now() < end); }, 200); 0")
    time.sleep(1)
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
        if leave == "desktopClient.signedOut(); 0":      # the Desk leaves by itself then
            sites.jobs.pop("login", None)
            desk("setTimeout(() => { location.href = '/login' }, 100); 0")
            check(f"{name}: what our sites kept is wiped", logged("sign-out: what our sites kept is wiped", at), log()[at:])
            until(lambda: "login" in sites.jobs)
            time.sleep(6)      # for 5 seconds after a sign-out no page may open a window
        here = "login" if "desktopClient.signedOut(); 0" == leave else re.search(r"/(login|page|signin)'", leave)[1]


def processes(wc):
    """All need the Desk with Chat in it."""
    for here, part in (("signin", apart), ("desk", refuses), ("desk", moved), ("desk", moved_blank), ("desk", waits)):
        for who in ("chat", "call", "mail"):
            sites.jobs.pop(who, None)
        load = sites.loads.get("desk")
        sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        there = until(lambda: sites.loads.get("desk") != load)
        until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 20)      # after a sign-out it comes twice: what the last person left goes first
        time.sleep(1)
        if check(f"{part.__name__}: the Desk is there", there) and open_chat():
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
    return check(f"the window still answers {when}", win.answers(wc.window))


def screen(wc, top):
    ask = "document.getElementById('do').onclick = () => { window.shared = 'asked'; navigator.mediaDevices.getDisplayMedia({video: true}).then((s) => { window.shared = s.getVideoTracks()[0].getSettings().displaySurface; window.shown = s }, (e) => { window.shared = 'no: ' + e.name }) }; 0"
    items = lambda: main.run("it.state.picking && it.state.picking.items.map((i) => i.title)")
    desk(ask)
    win.click(300, top + 40)
    check("the Desk may not share the screen", until(lambda: desk("window.shared") == "no: NotAllowedError", 10), desk("window.shared"))
    check("and gets no picker", not items())
    sites.run("call", ask)
    for turn in range(4):
        sites.run("call", "window.shared = ''")
        win.click(510, top + 230)
        offered = until(items, 15)
        if not check(f"Chat gets our page with what can be shared, turn {turn}", offered and sites.run("call", "window.shared") == "asked", (offered, sites.run("call", "window.shared"))):
            return
        time.sleep(1.5)
        picture(f"14-picker-{turn}")
        if turn == 0:
            check("our own window is not offered", "Desk" not in offered, offered)
            check("Close: nothing is shared", wc.press_button("Close"))
            got = until(lambda: (s := sites.run("call", "window.shared")) != "asked" and s, 10)
            check("without a pick nothing is shared", str(got).startswith("no: "), got)
            continue
        kind = "window" if turn == 2 and len(offered) > 1 else "monitor"
        wc.press_button(offered[0 if kind == "monitor" else -1])
        got = until(lambda: (s := sites.run("call", "window.shared")) != "asked" and s, 15)
        check(f"what was picked is shared, a {kind}", got == kind, got)
        alive(wc, "after a pick")
        time.sleep(1)
        sites.run("call", "window.shown && window.shown.getTracks().forEach((t) => t.stop()); 0")


# ---- with the real node, on a private network of its own ----

def real_node():
    network = servers.Network(build / "network.exe", work, sites.port)
    node.relay = network      # what the call server's stand-in carried
    shutil.copy(build / "wc-node.exe", program / "wc-node.exe")
    os.environ["WC_FAKE_MEDIA"] = "1"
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
        there = until(lambda: sites.loads.get("desk") != load)
        until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 20)      # it comes twice: what the last person left goes first
        time.sleep(1)
        if there and open_chat():
            win.click(300, strip(wc) + 40)
            got = sites.run("call", f"window.callServer = ['{network.ip}', '7882']; call()", 60)
            check("real node: a call of the next person works", got == ["connected", "connected"], got)
            flows("real node: and carries sound and picture", 5)
        check("real node: no address, name or password in the log", not re.search(r"100\.64|localhost|turn:", log()))
    finally:
        picture("16-real-node-end")
        wc.session_ends()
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
    wc.session_ends()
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
    wc.session_ends()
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
        wc.session_ends()
        wc.ended()

    def work_day():
        sites.jobs.clear()
        noted.unlink(missing_ok=True)
        configs = len(node.said("config"))
        wc = Wc()
        until(lambda: len(node.said("config")) > configs, 20)
        node.up()
        check("a day's work: the Desk is there", until(lambda: "desk" in sites.jobs, 40))
        # Nobody was known here, so the Desk comes a second time, after the wipe: the work begins in that one.
        until(lambda: main.run(SETTLED) is True, 20)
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
    check("the window starts put away, as it was", wc.away() and until(wc.tray, 10))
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


def restart_now():
    """"Restart now" in the Desk, against every answer of the updater, and what a person does while it still looks (the table in update/README.md)."""
    shutil.copy(build / "update-standin.exe", program / "update.exe")
    noted, ready = program / "update.log", root / "update-ready.json"
    no, held, late, silent = (program / f"update.{n}" for n in ("no", "held", "late", "silent"))
    notes = lambda what: noted.read_text().split().count(what) if noted.exists() else 0
    press = lambda: desk("desktopClient.restartForUpdate(); 0")
    box = lambda: next((h for h in win.windows(wc.process.pid) if h != wc.window and win.class_of(h) == "#32770"), None)
    works = lambda: wc.process.poll() is None and desk("1 + 1") == 2

    def says(name, text, seconds=15):
        """The box comes with this sentence, and goes with its button."""
        h = until(box, seconds)
        got = win.names(h) if h else []
        check(name, h and any(text in n for n in got) and until(lambda: win.named(h, "OK"), 5), (got, log()[-300:]))
        if h:
            for found in win.named(h, "OK")[:1]:
                win.click(*found[1:])
        check(f"{name}: then the person works on", until(lambda: not box(), 10) and works())

    def day():
        sites.jobs.clear()
        noted.unlink(missing_ok=True)
        ready.write_text('{"version":"0.2.0"}')
        configs = len(node.said("config"))
        wc = Wc()
        until(lambda: len(node.said("config")) > configs, 20)
        node.up()
        check("the Desk is there", until(lambda: "desk" in sites.jobs, 40))
        until(lambda: main.run(SETTLED) is True, 20)
        return wc

    def download():
        at = len(log())
        desk("{const a = document.createElement('a'); a.href = 'https://desk.example.com/before-update.csv'; document.body.append(a); a.click()} 0")
        check("a file is downloaded first", logged("download: given to the Desk", at), log()[at:])

    wc = day()
    download()
    for number, text in ((10, "The disk is full. Nothing was changed."), (12, "The file is damaged. Nothing was changed."), (14, "An update is running. Try again in a minute."), (1, "It did not work. Nothing was changed.")):
        no.write_text(str(number))
        press()
        says(f"Restart now, and a no with {number}", text)
    no.unlink()
    held.touch()
    press()
    says("Restart now, and a file stays held", "The program is still open. Restart the PC.")
    held.unlink()
    silent.touch()
    press()
    says("Restart now, and no answer for a minute", "It did not work. Nothing was changed.", 80)
    silent.unlink()
    check("nothing was switched in all of this", notes("apply") == 6 and not notes("yes") and not notes("switched"), noted.read_text())

    late.touch()
    at = len(log())
    press()
    press()
    time.sleep(2)
    desk("desktopClient.unsaved(['Drive']); 0")
    check("new work while the updater looks: at its yes the question comes again", logged("page: unsaved", at, 15) and notes("yes") == 1, log()[at:])
    check("two presses are one update", notes("apply") == 7, noted.read_text())
    check("Keep working: the Desk is as it was", wc.press_button("Keep working") and works())
    time.sleep(10)
    check("and the updater was ended before it switched", works() and not notes("switched"), noted.read_text())

    desk("addEventListener('beforeunload', (e) => e.preventDefault()); desktopClient.unsaved([]); 0")
    win.click(700, strip(wc) + 500)      # the engine asks only for a page that somebody has used
    press()
    time.sleep(1)
    desk("desktopClient.unsaved(['Drive']); setTimeout(() => location.reload(), 100); 0")
    h = until(box, 10)
    check("the page is left while the updater looks: the engine's question comes", h and any("You have unsaved work in Drive" in n for n in win.names(h)), log()[-300:])
    time.sleep(17)
    check("a person who takes long to answer is not ended", wc.process.poll() is None and notes("yes") == 1 and not notes("switched"), noted.read_text())
    for found in win.named(h, "Keep working")[:1] if h else []:
        win.click(*found[1:])
    check("Keep working: the page stays", until(lambda: not box(), 10) and works())

    desk("desktopClient.unsaved(['Drive']); 0")
    at = len(log())
    press()
    check("Restart now with unsaved work asks first", logged("page: unsaved", at) and notes("apply") == 8, noted.read_text())
    held.touch()
    wc.press_button("Close anyway")
    says("Close anyway, and then a no", "The program is still open. Restart the PC.")
    held.unlink()
    for way, does in (("Quit", wc.quit_from_tray), ("Restart now", press)):
        at = len(log())
        does()
        check(f"the work is still there, so {way} asks again", logged("page: unsaved", at) and wc.process.poll() is None and notes("apply") == 9, log()[at:])
        if way == "Quit":
            wc.press_button("Keep working")
            time.sleep(1)
    wc.press_button("Close anyway")
    until(lambda: notes("apply") == 10, 10)
    wc.quit_from_tray()
    check("the program is closed while the updater looks: it ends", wc.ended() == 0)
    time.sleep(8)
    check("and nothing starts it again: the update waits for the next start", notes("yes") == 1 and not notes("switched") and ready.exists(), noted.read_text())

    (root / "update-status.json").write_text(json.dumps({"last_good": "2027-03-01T12:00:00Z", "reason": "ok"}), "utf-8")
    pause(True)
    noted.unlink()
    sites.jobs.clear()
    configs, at = len(node.said("config")), len(log())
    wc = Wc()
    check("paused: it installs by itself", until(lambda: notes("apply") == 1, 20))
    pause(False)
    main.run("(() => { it.readUpdateFiles() })()")
    check("the pause ends while the updater looks: that is stopped", logged("update: stopped", at, 5), log()[at:])
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    check("the Desk comes back, and stays", until(lambda: "desk" in sites.jobs, 40) and time.sleep(8) is None and works() and not notes("yes") and not box(), noted.read_text())
    wc.session_ends()
    wc.ended()

    late.unlink()
    wc = day()
    download()
    press()
    check("Restart now, and a yes: it ends for the update", wc.ended(20) == 0 and until(lambda: notes("switched") == 1, 15), noted.read_text())
    ready.unlink()


def pause_wait():
    """A pause waits for unsaved work, but not for ever. Here 50 seconds in place of 30 minutes, in the checks' own build."""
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
    wc.session_ends()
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
    for more in ("--remote-debugging-port=9333", "--no-sandbox", "--inspect=9333", "--js-flags=--expose-gc", "https://other.example.com/"):
        ended = subprocess.run([program / "wc.exe", "--autostart", more], env={**os.environ, "WC_CHECK_MAIN": str(main.port), "WC_CHECK_SITES": str(sites.port)}, timeout=60).returncode
        check(f"a start with {more} ends at once", ended == 4, ended)
    check("and says so", log()[at:].count("start: refused") == 5 and "page:" not in log()[at:], log()[at:])
    at = len(log())
    front = win.user32.GetForegroundWindow()
    wc = Wc("--autostart")
    check("--autostart comes up put away, with its icon", until(wc.away, 10) and until(wc.tray, 10), (wc.away(), wc.tray()))
    now = win.user32.GetForegroundWindow()
    check("and leaves the front window alone", not now or win.owner_pid(now) != wc.process.pid, [(win.class_of(h), win.text_of(h), win.owner_pid(h) == wc.process.pid, win.rect(h)) for h in (front, now) if h])
    until(lambda: len(node.said("config")) > configs, 20)
    node.up()
    check("the Desk loads while put away", until(lambda: "desk" in sites.jobs, 40), log()[at:])
    check("the update is announced", until(lambda: ["update", {"version": "0.2.0"}] in desk("got"), 10), desk("got"))
    # The engine starts a page's process at a low level and takes the rest away before any page runs in it: one that has just begun gets a moment.
    pages = lambda: [win.rights(p) for p in win.tree(wc.process.pid) if win.kind(p) == "renderer"]
    check("the pages are sandboxed", until(lambda: (now := pages()) and all(r and r["integrity"] == "0x0" and r["restricting"] for r in now), 5), pages())
    check("no secret in the log", not any(m[k] in log() for m in node.said("config") for k in ("proxy_password", "helper_token", "call_password")))
    node.end()
    until(lambda: "page: offline" in log()[at:], 15)
    check("Windows may end the session", win.user32.SendMessageW(wc.window, 0x11, 0, 0) == 1)
    wc.session_ends()
    check("and it ends in order", wc.ended() == 0, wc.process.poll())


def too_old():
    (root / "too-old.json").write_text('{"version":"0.2.0","after":"2020-01-01"}')
    at = len(log())
    wc = Wc()
    check("a version that is too old stops", logged("page: too-old", at))
    check("Update now tries, and says so when it fails", wc.press_button("Update now") and logged("update: did not work", at), log()[at:])
    time.sleep(1.5)
    picture("12-too-old")
    updater = program / "update.exe"
    before = updater.read_bytes() if updater.exists() else None
    shutil.copy(build / "update-standin.exe", updater)
    for end, text in ((10, "The disk is full. Nothing was changed."), (11, "No connection. Nothing was changed."), (12, "The file is damaged. Nothing was changed."),
                      (13, "The program is still open. Restart the PC."), (14, "An update is running. Try again in a minute."), (2, "It did not work. Nothing was changed.")):
        (program / "update.end").write_text(str(end))
        check(f"its cause, by how the updater ends: {text}", wc.press_button("Try again") and until(lambda: wc.named(text), 15), win.names(wc.window))
        time.sleep(1)
    (program / "update.end").unlink()
    ready, held = root / "update-ready.json", program / "update.held"
    offered = ready.read_bytes() if ready.exists() else None
    ready.write_text('{"version":"0.2.0"}')
    held.touch()
    check("a file of the update stays held: the app says so", wc.press_button("Try again") and until(lambda: wc.named("The program is still open. Restart the PC."), 15), win.names(wc.window))
    time.sleep(6)
    check("and it is still open", wc.process.poll() is None and wc.named("The program is still open. Restart the PC."), wc.process.poll())
    held.unlink()
    ready.unlink() if offered is None else ready.write_bytes(offered)
    (program / "update.log").unlink(missing_ok=True)
    updater.unlink() if before is None else updater.write_bytes(before)
    wc.session_ends()
    check("it ends", wc.ended() == 0)


def too_long():
    """A check that hangs says where, instead of holding the build machine."""
    faulthandler.dump_traceback()
    picture("hangs")
    print(log(), flush=True)
    os._exit(2)


def shield(wc):
    """No other program gets a picture of the window, but for the time a whole screen is shared or a helper looks."""
    top, x = strip(wc), 220
    y = top + 300
    GREEN = "0,200,0"

    def lays_out():
        for who in ("chat", "call", "mail"):      # those of a page that has gone take no job
            sites.jobs.pop(who, None)
        ok = open_chat()
        desk("{ const g = document.createElement('div'); g.style = 'position:fixed;left:20px;top:200px;width:400px;height:200px;background:rgb(0,200,0);z-index:9'; document.body.append(g) } 0")
        sites.run("call", "document.getElementById('do').onclick = () => { window.shared = 'asked'; navigator.mediaDevices.getDisplayMedia({video: true}).then((s) => { window.stream = s; window.video = document.createElement('video'); video.muted = true; video.srcObject = s; video.play(); window.shared = 'given' }, (e) => { window.shared = 'no: ' + e.name }) }; 0")
        return ok
    green = lambda c: isinstance(c, str) and len(c.split(",")) == 3 and all(abs(int(a) - b) < 12 for a, b in zip(c.split(","), (0, 200, 0)))
    theirs = lambda: win.seen(wc.window, x, y)
    shared = lambda: sites.run("call", "(() => { const c = document.createElement('canvas'); c.width = video.videoWidth; c.height = video.videoHeight; const g = c.getContext('2d'); g.drawImage(video, 0, 0); const q = video.videoWidth / screen.width; return [...g.getImageData(Math.floor(%d * q), Math.floor(%d * q), 1, 1).data].slice(0, 3).join() })()" % (x, y))
    itself = "it.desk.webContents.capturePage().then((p) => { const z = p.getSize(), m = p.toBitmap(), i = (220 + 300 * z.width) * 4; return [m[i + 2], m[i + 1], m[i]].join() })"
    blocked = lambda: win.affinity(wc.window) == 17
    opens, shuts = (lambda: until(lambda: not blocked(), 6)), (lambda: until(blocked, 6))

    def shares(kind):
        sites.run("call", "window.shared = ''")
        win.click(510, top + 230)
        items = until(lambda: main.run("it.state.picking && it.state.picking.items.map((i) => i.title)"), 15) or []
        wanted = items[:1] if kind == "screen" else items[-1:] if len(items) > 1 else []
        return bool(wanted) and wc.press_button(wanted[0]) and until(lambda: sites.run("call", "window.shared") == "given", 15)

    if not lays_out():
        return
    time.sleep(1)
    got = theirs()
    print("  other programs:", got)
    check("from the start the window is kept out of copies", blocked() and got.get("affinity") == "17", got)
    check("a copy of the screen, of the window and of its small live picture has nothing of it", got.keys() >= {"screen", "window", "thumbnail"} and not any(green(got[k]) for k in ("screen", "window", "thumbnail")), got)
    check("it is drawn all the same", green(main.run(itself)), main.run(itself))
    if check("another window is shared", shares("window")):
        time.sleep(3)
        check("another window is shared: no pause", blocked())
        sites.run("call", "stream.getTracks().forEach((t) => t.stop()); 0")
    check("a whole screen is shared", shares("screen"))
    check("a whole screen is shared: the pause comes", opens())
    time.sleep(3)
    got = theirs()
    check("and the Desk is seen in it", green(shared()), shared())
    print("  other programs during the pause:", got)
    check("the ways of looking work: now each sees it", all(green(got.get(k)) for k in ("screen", "window", "thumbnail")), got)
    time.sleep(5)
    check("the pause lasts as long as the share", not blocked())
    sites.run("call", "stream.getTracks().forEach((t) => t.stop()); 0")
    check("the share ends: blocked again", shuts())
    sites.run("call", "window.stream = null; 0")
    time.sleep(4)
    check("and stays so", blocked())

    ends = {"Chat goes": lambda: desk("document.querySelectorAll('iframe').forEach((f) => { if (f.src.includes('chat')) f.remove() }); 0"),
            "the Desk loads again": lambda: desk("setTimeout(() => location.reload(), 50); 0"),
            "the page crashes": lambda: main.run("(() => { it.desk.webContents.forcefullyCrashRenderer() })()"),
            "the sign-out": lambda: desk("desktopClient.signedOut(); 0")}
    for name, how in ends.items():
        if name != "Chat goes":
            until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 60)
            time.sleep(1)
            lays_out()
        if check(f"shared once more, before: {name}", shares("screen") and opens()):
            how()
            check(f"blocked again: {name}", shuts())
        if name == "Chat goes":
            desk("setTimeout(() => location.reload(), 50); 0")
            time.sleep(3)
    main.run("(() => { it.loadDesk() })()")
    time.sleep(3)
    until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 60)
    lays_out()

    # Help: the node reads the window with PrintWindow.
    node.say(t="support_ask", id="p1", name="Support person")
    time.sleep(1)
    check("a question alone is no pause", blocked())
    node.say(t="support_started", id="p1", name="Support person")
    check("a helper looks: the pause comes", opens())
    time.sleep(1.5)
    got = theirs()
    check("and the node can read the window", got.get("window") not in (None, "0,0,0"), got)
    node.say(t="support_ended", id="p1", reason="ended")
    check("the view ends: blocked again", shuts())
    node.say(t="support_started", id="p2", name="Support person")
    if check("a second view", opens()):
        node.end()
        check("the node goes: blocked again", shuts())
    until(lambda: main.run("!!it.node") is True, 20)
    time.sleep(6)
    node.up()

    # The setting is the server's.
    until(lambda: main.run(SETTLED + " && it.state.deskReady") is True, 60)
    for value, name, is_blocked in ((False, "copies are allowed", False), (True, "copies are blocked", True), (False, "allowed once more", False), ("no", "nonsense changes nothing", False)):
        sites.copies = value
        asked = lambda: main.run("it.session.fetch('https://desk.example.com/api/method/erpnext_drive_integrations.thinclient_sessions.desktop_client_api.settings', {cache: 'no-store', signal: AbortSignal.timeout(3000)}).then((r) => r.json()).catch(() => null)")
        until(lambda: asked() == {"message": {"screen_copies_blocked": value}}, 40)      # the way there may still be coming back
        main.run("it.askCopies().then(() => 0)")
        check(f"the server says: {name}", until(lambda: blocked() is is_blocked, 5), lambda: (win.affinity(wc.window), log()[-400:]))
    asks = lambda: main.run("it.askCopies().then(() => 0)")
    for status in (403, 500):
        sites.copies, sites.copies_status = False, 200
        asks()
        check(f"copies are allowed, before the {status}", until(lambda: not blocked(), 5))
        sites.copies_status = status
        asks()
        check(f"one {status}: nothing changes, and it asks again within a minute", not blocked() and main.run("it.copiesAt - require('node:os').uptime() * 1000 < 61000") is True, lambda: log()[-300:])
        asks()
        check(f"two {status} in a row: blocked again", shuts())
    sites.copies_status = 200
    asks()
    check("the server answers again: allowed", until(lambda: not blocked(), 5))
    desk("desktopClient.signedOut(); 0")
    check("a sign-out: blocked until the next person's server says something else", shuts())
    sites.copies = None
    main.run("(() => { it.loadDesk() })()")
    until(lambda: main.run(SETTLED) is True, 40)
    main.run("it.askCopies().then(() => 0)")
    check("a server that does not know the setting: blocked", blocked())


# A question for a passkey in a page: the software key of this check answers it, or Windows would.
KEY_MADE = """(async () => { const it = await navigator.credentials.create({publicKey: {rp: {id: location.hostname, name: 'x'}, user: {id: new Uint8Array([1]), name: 'a', displayName: 'a'},
 challenge: new Uint8Array(32), pubKeyCredParams: [{type: 'public-key', alg: -7}], authenticatorSelection: {userVerification: 'required'}}}); window.keyId = it.rawId; return it.type; })().catch((e) => String(e))"""
KEY_USED = """(async () => { const it = await navigator.credentials.get({publicKey: {challenge: new Uint8Array(32).fill(7), rpId: location.hostname, allowCredentials: [{type: 'public-key', id: window.keyId}], userVerification: 'required'}});
 return [JSON.parse(new TextDecoder().decode(it.response.clientDataJSON)).origin, !!(new Uint8Array(it.response.authenticatorData)[32] & 4), it.response.signature.byteLength > 60]; })().catch((e) => String(e))"""


def passkey_in_a_space(wc):
    """The proof before anything is built on it: a page of the sign-in service in our window, in a view whose session is its own and only in memory."""
    before = desk("document.cookie")
    main.run("""(async () => { const s = electron.session.fromPartition('proof-1', { cache: false });
      if (it.config.hostNames.length) await s.setProxy({ mode: 'pac_script', pacScript: it.proxy.address() });
      const v = it.proof = new electron.WebContentsView({ webPreferences: { session: s, sandbox: true, contextIsolation: true, nodeIntegration: false } });
      it.window.contentView.addChildView(v); v.setBounds({ x: 0, y: 100, width: 900, height: 500 });
      await v.webContents.loadURL('https://sso.example.com/passkey'); v.webContents.focus(); })()""", 40)
    if not check("a page of the sign-in service opens in a space of its own", until(lambda: "passkey" in sites.jobs, 30), log()[-600:]):
        return
    key = lambda js, seconds=20: sites.run("passkey", js, seconds)
    check("the engine offers passkeys there", key("[isSecureContext, typeof PublicKeyCredential]") == [True, "function"], lambda: key("[isSecureContext, typeof PublicKeyCredential]"))
    main.run("""(async () => { const d = it.proof.webContents.debugger; d.attach('1.3'); await d.sendCommand('WebAuthn.enable');
      await d.sendCommand('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } }); })()""")
    made = key(KEY_MADE, 30)
    check("a passkey is made there (software key)", made == "public-key", made)
    used = key(KEY_USED, 30)
    check("it is asked for and answers, for the sign-in service's own address, with the person checked", used == ["https://sso.example.com", True, True], used)
    # Without the software key the question goes to Windows. Nobody answers here: only what appears is written down.
    main.run("(() => { it.proof.webContents.debugger.detach() })()")
    known = set(win.windows())
    key("window.stop1 = new AbortController(); window.end1 = ''; navigator.credentials.get({signal: stop1.signal, publicKey: {challenge: new Uint8Array(32), rpId: location.hostname, userVerification: 'required'}})"
        ".then(() => { end1 = 'answered' }, (e) => { end1 = String(e) }); 0")
    time.sleep(6)
    new = [(win.text_of(w), win.class_of(w), win.style(w)[0] == wc.window) for w in win.windows() if w not in known]
    print("INFO a question without the software key: windows that came (name, class, over ours):", new, "the page heard:", key("end1"), flush=True)
    picture("60-passkey-windows")
    key("stop1.abort(); 0")
    check("the Desk's own cookies are as they were", desk("document.cookie") == before)
    main.run("(() => { it.window.contentView.removeChildView(it.proof); it.proof.webContents.close(); delete it.proof; it.focus(); })()")


FLOW = "flows/-/default/authentication/"


def rights_open(case="C1"):
    """The space with its page, as the Desk opens it: no address is said."""
    sites.jobs.pop(FLOW, None)
    desk("got.length = 0; 0")
    said = desk(f"desktopClient.rights.open('{case}')")
    return said == {"ok": True} and bool(until(lambda: FLOW in sites.jobs, 30))


def rights_events(kind):
    return [g[1]["case"] for g in desk("got") if g[0] == "rights" and g[1]["type"] == kind]


def full_rights(wc):
    """Full rights in the sign-in service, below the Desk's bar (CONTRACT.md 22)."""
    before, asked = desk("document.cookie"), len(node.asked)
    sites.cookies.pop("sso.example.com", None)
    desk("desktopClient.web.mark({name: 'A. Person', strength: 1, now: 1700000000}); 0")
    if not check("full rights open in our own window", rights_open(), log()[-800:]):
        return
    key = lambda js, seconds=20: sites.run(FLOW, js, seconds)
    check("at the sign-in service, by way of the full-rights flow", key("location.href") == "https://sso.example.com/flows/-/default/authentication/?next=%2Fif%2Fflow%2Ffull-rights%2F", key("location.href"))
    check("through the node", any(a.startswith("sso.example.com") for a in node.asked[asked:]), node.asked[asked:])
    check("the keyboard is in it", until(lambda: main.run("!!it.rights.front && it.rights.front.webContents.isFocused()") is True, 15), lambda: main.run("[it.window.isFocused(), it.webCovered, !!it.rights.front, it.desk.webContents.isFocused()]"))
    ours = [(win.text_of(w), win.class_of(w)) for w in win.windows(wc.process.pid)]
    check("no window but ours and the one of the name", len(ours) <= 2, ours)
    check("below the Desk's bar and our strip", main.run("it.rights.view.getBounds().y") == main.run("it.deskTop + it.state.bar + 44"), main.run("it.rights.view.getBounds()"))
    check("the name stands over it", until(lambda: main.run("!!it.markWindow && it.markWindow.isVisible() && !it.webCovered") is True, 12))
    check("the strip says what it is, with the way to end it", until(lambda: wc.named("Full rights for a short time") and wc.named("End full rights now"), 15), win.names(wc.window))
    check("no time that nobody has said", not any("Time left" in n for n in win.names(wc.window)))
    check("no copy of the screen has it", win.affinity(wc.window) == 17, win.affinity(wc.window))
    check("the Desk is asked whether it goes on", until(lambda: rights_events("beat")[:1] == ["C1"], 15), desk("got"))
    desk("desktopClient.rights.time('C1', 1500); 0")
    check("the time left runs", until(lambda: any("24:5" in n for n in win.names(wc.window)), 15), win.names(wc.window))
    picture("61-full-rights")
    seen = sites.cookies.get("sso.example.com") or set()
    check("it has none of the Desk's cookies", not any("sid=" in c or "user_id=" in c for c in seen), len(seen))
    check("nothing of ours is in it", key("[typeof desktopClient, typeof wcPage, typeof require, typeof process, 'showOpenFilePicker' in window]") == ["undefined"] * 4 + [False])
    # The passkey, with a software key as in the proof; the engine's interface is already in use there.
    main.run("""(async () => { const d = it.rights.view.webContents.debugger; await d.sendCommand('WebAuthn.enable');
      await d.sendCommand('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } }); })()""")
    made, used = key(KEY_MADE, 30), key(KEY_USED, 30)
    check("a passkey is made and asked for in it, with all our locks on", (made, used) == ("public-key", ["https://sso.example.com", True, True]), (made, used))
    for to in ("https://desk.example.com/page", "https://other.example.com/x", f"http://127.0.0.1:{node.helper.server_port}/"):
        got = key(f"fetch('{to}', {{mode: 'no-cors'}}).then(() => 'reached', () => 'no')")
        check(f"it cannot reach {to.split('/')[2].split(':')[0]}", got == "no", got)
    for name, ask in (("camera", "navigator.mediaDevices.getUserMedia({video: true})"), ("microphone", "navigator.mediaDevices.getUserMedia({audio: true})"), ("reading the clipboard", "navigator.clipboard.readText()")):
        got = key(ask + ".then(() => 'given', (e) => 'no: ' + e.name)")
        check(f"{name}: not given", str(got).startswith("no: "), got)
    top, scale = strip(wc), main.run("electron.screen.getPrimaryDisplay().scaleFactor")
    at_page = lambda y: top + round((main.run("it.state.bar") + 44 + y) * scale)
    windows, known = len(win.windows(wc.process.pid)), len(log())
    key("document.getElementById('do').onclick = () => { window.other = window.open('https://sso.example.com/page') }; 0")
    win.click(round(300 * scale), at_page(40))
    check("no window from it", until(lambda: key("window.other === null") is True, 8) and len(win.windows(wc.process.pid)) == windows)
    key("document.getElementById('do').onclick = () => { navigator.clipboard.writeText('copied in the space').then(() => { window.copied = 'yes' }, (e) => { window.copied = String(e) }) }; 0")
    win.click(round(300 * scale), at_page(40))
    check("copying text works", until(lambda: key("window.copied") == "yes", 8), key("window.copied"))
    win.click(round(300 * scale), at_page(100))
    time.sleep(2)
    check("no file chooser", len(win.windows(wc.process.pid)) == windows and key("document.getElementById('file').files.length") == 0)
    key("setTimeout(() => { location.href = 'https://sso.example.com/list.csv' }, 0); 0")
    check("no download", logged("rights: a download was refused", known) and not in_downloads("list"), log()[known:])
    key("setTimeout(() => { location.href = 'https://other.example.com/page' }, 0); 0")
    check("no other address", logged("rights: another address was refused", known) and key("location.host") == "sso.example.com", log()[known:])
    # Its page may open no message at all (the sandbox of src/web.js); the tick against more of them (src/boxes.js) is there should that change.
    got = key("new Promise((done) => setTimeout(() => { const at = Date.now(), yes = confirm('Really?'); done([yes, Date.now() - at < 1000]) }, 100))")
    check("it can open no message box", got == [False, True] and not [w for w in win.windows(wc.process.pid) if win.class_of(w) == "#32770"], got)
    # The Desk's menus lie below its bar: it lets the space step aside, and it comes back as it was.
    load_ = sites.loads.get(FLOW)
    desk("desktopClient.rights.hide(); 0")
    check("it steps aside for the Desk", until(lambda: main.run("!it.rights.front && it.desk.webContents.isFocused()") is True, 8))
    desk("desktopClient.rights.show(); 0")
    check("and comes back as it was", until(lambda: main.run("!!it.rights.front && it.rights.front.webContents.isFocused()") is True, 8) and sites.loads.get(FLOW) == load_)
    desk("got.length = 0; 0")
    check("the button is there", wc.press_button("End full rights now"))
    check("it asks the Desk to end them at the server, once", until(lambda: rights_events("end") == ["C1"], 8), desk("got"))
    check("until that is done the space stays", main.run("!!it.rights.view") is True)
    desk("desktopClient.rights.close('C1'); 0")
    check("then it goes, and its session with it", until(lambda: main.run("!it.rights.view && !it.slots.rights.page") is True, 8), main.run("[!!it.rights.view, it.slots.rights.page]"))
    check("the Desk was never touched", desk("document.cookie") == before and main.run("it.desk.webContents.isFocused()") is True)


def full_rights_end(wc):
    """Every way out of the Desk takes it along."""
    if not check("a second one opens, signed in as nobody", rights_open("C2") and sites.run(FLOW, "document.cookie") == "", log()[-500:]):
        return
    at = len(log())
    main.run("(() => { it.rights.view.webContents.forcefullyCrashRenderer() })()")
    check("its page breaks: the space goes, and the Desk ends them", until(lambda: main.run("!it.rights.view") is True and rights_events("end") == ["C2"], 10), log()[at:])
    if check("a third one", rights_open("C3"), log()[-500:]):
        desk("desktopClient.rights.time('C3', 3); 0")
        check("the time is over: it goes by itself", until(lambda: main.run("!it.rights.view") is True and rights_events("over") == ["C3"], 10), log()[-300:])
    if check("a fourth one", rights_open("C4"), log()[-500:]):
        load_ = sites.loads.get("desk")
        desk("setTimeout(() => location.reload(), 0); 0")
        check("the Desk loads again: it hears that one is open", until(lambda: sites.loads.get("desk") != load_, 20) and until(lambda: rights_events("open") == ["C4"], 10), log()[-500:])
        at = len(log())
        desk("desktopClient.signedOut(); 0")
        check("a sign-out: it is gone at once", until(lambda: main.run("!it.rights.view") is True, 5) and logged("rights: closed", at), log()[at:])


def sign_in_again(wc):
    """"Sign in" on /admin-computer and /data-window leads the whole window to the sign-in service. What the person loses by it, for one who is back
    within 3 seconds and for one who takes 10, as with a passkey: measured and written down, so that nobody has to guess."""
    # Somebody signed out just before this: what still ends with that is waited for.
    sites.jobs.pop("login", None)
    desk("setTimeout(() => { location.href = '/login' }, 100); 0")
    until(lambda: "login" in sites.jobs)
    time.sleep(8)
    here = "login"
    for seconds in (0, 10):
        for who in ("chat", "call", "mail", "bank", "signin", FLOW):
            sites.jobs.pop(who, None)
        load = sites.loads.get("desk")
        sites.run(here, "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 100); 0")
        here = "desk"
        if not until(lambda: sites.loads.get("desk") != load, 30) or not until(lambda: main.run(SETTLED) is True, 20) or not open_chat():
            check("sign in again: the Desk is there", False, log()[-500:])
            return
        desk(f"desktopClient.web.mark({{name: 'A. Person', strength: 1, now: 1700000000}}); desktopClient.web.sites({json.dumps([BANK])}); desktopClient.web.open('bank'); 0")
        until(lambda: "bank" in sites.jobs, 20)
        sites.run("bank", "document.cookie = 'bank=1; path=/'; 0")
        desk("desktopClient.web.hide(); localStorage.kept = 'yes'; sessionStorage.kept = 'yes'; window.typed = 'yes'; 0")
        sites.run("mail", "localStorage.kept = 'yes'; 0")
        main.run("(async () => { for (const at of ['https://sso.example.com', 'https://app.example.com']) await it.session.cookies.set({ url: at, name: 'theirs', value: '1', secure: true }); })()")
        kept = """(async () => { const has = async (url, name) => { const [c] = await it.session.cookies.get({ url, name }); return c ? c.value : ''; };
          return { websites: it.outside.views.length, 'sign-in at the Desk': await has(it.config.deskOrigin, 'sid'), 'cookie of the sign-in service': await has('https://sso.example.com', 'theirs'), 'cookie of an application': await has('https://app.example.com', 'theirs') }; })()"""
        def now():
            got = main.run(kept)
            got.update(zip(("kept for good in the Desk", "kept for this window in the Desk", "typed and not sent"), desk("[localStorage.kept || '', sessionStorage.kept || '', window.typed || '']")))
            got["applications open in the Desk"] = desk("[...document.querySelectorAll('iframe')].filter((f) => /chat|mail/.test(f.src)).length")
            return got
        before, at = now(), len(log())
        node.heard.clear()
        load = sites.loads.get("desk")
        desk("setTimeout(() => { const a = document.createElement('a'); a.href = '/api/method/erpnext_drive_integrations.portal.sso.start_signin'; a.target = '_top'; document.body.append(a); a.click(); }, 100); 0")
        if not check(f"sign in again, {seconds} s: the sign-in service stands in the Desk's place", until(lambda: "signin" in sites.jobs, 20), log()[at:]):
            return
        time.sleep(seconds)
        meanwhile = main.run(kept)
        sites.run("signin", "setTimeout(() => { location.href = 'https://desk.example.com/app' }, 0); 0")
        until(lambda: sites.loads.get("desk") != load, 40)
        time.sleep(6)
        until(lambda: main.run(SETTLED) is True, 20)
        after = now()
        lost = {k: "lost" if not v else "another one" for k, v in after.items() if v != before[k]}
        print(f"INFO sign in again, {seconds} s away: LOST {lost}; STAYS {[k for k in after if k not in lost]}; while away {meanwhile}; the node was told of a sign-out: {bool(node.said('signed_out'))}", flush=True)
        check(f"sign in again, {seconds} s: all of it was there before", all(before.values()), before)
        check(f"sign in again, {seconds} s: the person is in the Desk again", main.run(SETTLED) is True, log()[at:])


def phone_sign_in(wc):
    """Two characters from the phone: the node and the sign-in service are stand-ins, the window, the page and the browser's requests are real."""
    page, window = "if/flow/signin/", "aabbccddeeff0011"
    note, number = "the.note", "0102030405060708"
    line, again = "Initiate login on your phone", "Not signed in. Start again on your phone."
    got = lambda: sites.run(page, "passkey")
    reached = lambda: got() or main.run("it.passkeys") or None      # the page's question is with the engine, or was

    def goes():
        load = sites.loads.get(page)
        main.run(f"(() => {{ it.desk.webContents.loadURL('https://sso.example.com/{page}').catch(() => {{}}) }})()")
        return until(lambda: page in sites.jobs and sites.loads.get(page) != load, 20)

    def types(two):
        node.heard.clear()
        until(lambda: wc.named("Show QR"))
        node.say(t="phone_window", id=window, seconds=15)
        time.sleep(1.5)
        picture("71-phone-type")
        for c in two:
            win.press(c)
        return until(lambda: node.said("phone_typed"), 15)

    main.run("(() => { it.checks.bluetooth = async () => 'on' })()")      # this machine has none, and the page that says so would lie over everything
    # The software key answers what gets through to the engine.
    main.run("""(async () => { const d = it.desk.webContents.debugger; if (!d.isAttached()) d.attach('1.3'); await d.sendCommand('WebAuthn.enable');
      await d.sendCommand('WebAuthn.addVirtualAuthenticator', { options: { protocol: 'ctap2', transport: 'internal', hasResidentKey: true, hasUserVerification: true, isUserVerified: true, automaticPresenceSimulation: true } }); })()""")
    node.say(t="phone_way", on=False, known=True)
    check("the way is off: the sign-in page comes", goes(), log()[-400:])
    made, key = sites.run(page, KEY_MADE, 30), sites.run(page, "[...new Uint8Array(window.keyId)].join()")
    check("a passkey is made there (software key)", made == "public-key", made)
    servers.PAGES[page] = servers.PAGES[page].replace("allowCredentials: []", f"allowCredentials: [{{type: 'public-key', id: new Uint8Array([{key}])}}]")      # without a name Electron wants the app to pick one
    at = len(log())
    goes()
    check("the way is off: today's page asks for its passkey by itself", until(reached, 15), got())
    check("and the software key answers", until(lambda: got() == "public-key", 20), got())
    time.sleep(4)
    check("and nothing of ours is there", "phone" not in log()[at:] and not wc.named("Show QR") and not sites.flows, log()[at:])
    check("the node is asked about the way, never to listen", {m["at"] for m in node.said("phone")} in ({"page"}, {"page", ""}) and node.said("phone")[-1]["at"] == "page", node.said("phone"))

    node.say(t="phone_way", on=True, known=True)
    at = len(log())
    goes()
    check("the way is on: our part stands on the page", logged("page: phone", at), log()[at:])
    time.sleep(2)
    check("and the passkey waits", got() == "" and main.run("it.passkeys") == 0, got())
    check("the node may listen", until(lambda: node.said("phone")[-1]["at"] == "held", 5), node.said("phone"))
    node.say(t="phone_deaf", why="no_radio")
    time.sleep(1)
    check("no radio: only the QR", wc.named("Show QR") and not wc.named(line), win.names(wc.window))
    node.say(t="phone_hears")
    check("the radio is back: the line too", until(lambda: wc.named(line)), win.names(wc.window))
    picture("70-phone-rest")
    check("the line is plain text", not [f for f in wc.named(line) if f[0] == "Button"], wc.named(line))
    node.say(t="phone_quiet", on=True)
    check("this PC is quiet: a press on the line goes to the node", wc.press_button(line) and until(lambda: node.said("phone_press"), 5))
    node.say(t="phone_quiet", on=False)
    check("and it is plain text again", until(lambda: wc.named(line) and not [f for f in wc.named(line) if f[0] == "Button"], 10), wc.named(line))
    check("Show QR starts the page's own question", wc.press_button("Show QR") and until(reached, 15), got())
    check("and it is answered as ever", until(lambda: got() == "public-key", 20), got())
    check("no sign-in came of it: our part is back", until(lambda: wc.named("Show QR"), 15), log()[at:])
    load = sites.loads.get(page)
    check("once more: the page is loaded again and asks at once", wc.press_button("Show QR") and until(lambda: sites.loads.get(page) != load and reached(), 20), got())

    goes()
    for why, text in (("wrong_code", "Wrong code. Start again on your phone."), ("failed", again)):
        typed = types("9z")
        check(f"{why}: the two characters go to the node, with this browser's number", typed and typed[0]["characters"] == "9Z" and typed[0]["browser"] in sites.flow.values(), typed)
        node.say(t="phone_refused", id=window, why=why)
        check(f"{why}: the page says so", until(lambda: wc.named(text)), win.names(wc.window))
    picture("72-phone-failed")

    # Whatever the app gives to a page, and whatever a script of the sign-in page can get at.
    main.run("""(() => { it.told = []; for (const v of [it.desk, it.slots.phone.view]) { const w = v.webContents;
      for (const name of ['send', 'postMessage', 'executeJavaScript']) { const was = w[name].bind(w); w[name] = (...x) => { it.told.push(JSON.stringify(x)); return was(...x); }; } } })()""")
    sites.run(page, """(() => { window.spied = []; const note = (x) => { try { spied.push(typeof x === 'string' ? x : JSON.stringify(x)); } catch (e) { spied.push(String(x)); } };
      addEventListener('message', (e) => note(e.data)); for (const k of ['keydown', 'keyup', 'input', 'beforeinput', 'storage']) addEventListener(k, (e) => note([e.key, e.data, e.newValue]), true);
      for (const [o, k] of [[window, 'fetch'], [JSON, 'parse'], [JSON, 'stringify'], [XMLHttpRequest.prototype, 'open'], [XMLHttpRequest.prototype, 'send']]) { const was = o[k]; o[k] = function (...x) { spied.push(String(x[0])); return was.apply(this, x); }; }
      new PerformanceObserver((l) => { for (const e of l.getEntries()) spied.push(e.name); }).observe({type: 'resource', buffered: true}); return 1; })()""")
    readable = """[...spied, document.documentElement.outerHTML, document.cookie, location.href, ...Object.entries(localStorage).flat(), ...Object.entries(sessionStorage).flat(),
      ...Object.getOwnPropertyNames(window).map((k) => { try { return typeof window[k] === 'string' ? window[k] : ''; } catch (e) { return ''; } })].join('\\n')"""

    opened = len(sites.opened)
    for n, no, end in (("another.note", number, "failed"), (note, "0102030405060709", "failed"), ("lost.note", number, "failed"), (note, number, "signed_in")):
        sites.flows.clear()
        sites.garbles = n == "lost.note"
        typed = types("k7")
        sites.jobs.pop("desk", None)
        node.say(t="phone_note", id=window, note=n, number=no)
        ended = until(lambda: node.said("phone_end"), 15)
        check(f"{n} with {no}: {end}", typed and ended and ended[0]["end"] == end, (typed, ended, log()[-300:]))
        check("the number and the note only in the body of one request", [f[0] for f in sites.flows] == ["GET", "POST"] and not any(x in str(f[:3]) for f in sites.flows for x in (n, no)), [f[:3] for f in sites.flows])
        if sites.garbles:
            left = main.run("it.session.cookies.get({ domain: 'sso.example.com' }).then(all => all.map(c => c.name))")
            check("its answer was lost and nobody is in: nothing of the sign-in service is left in this window, only our own word which program asks", left == ["unformat_client"], left)
            sites.garbles = False
        if end == "failed":
            read = sites.run(page, readable)
            browser = typed[0]["browser"] if typed else "-"
            check("a script on the page can read neither the note, the number, the characters nor the browser's number", "a page of the sign-in service" in str(read)
                  and not any(x in str(read) for x in (n, no, browser, "K7", '"k"', '"7"')), str(read)[-600:])
            check("nobody is signed in, and the page goes on", until(lambda: wc.named(again)) and len(sites.opened) == opened, win.names(wc.window))
    check("signed in: the Desk comes by its ordinary way", until(lambda: "desk" in sites.jobs, 30), log()[-400:])
    check("our part has gone", until(lambda: not wc.named("Show QR"), 10), win.names(wc.window))
    check("the node no longer listens", until(lambda: node.said("phone") and node.said("phone")[-1]["at"] == "", 10), node.said("phone"))
    goes()
    sites.garbles = True
    typed = types("k7")
    sites.jobs.pop("desk", None)
    node.say(t="phone_note", id=window, note=note, number=number)
    ended = until(lambda: node.said("phone_end"), 15)
    check("its answer was lost, but the person is in: signed in, and the Desk comes", typed and ended and ended[0]["end"] == "signed_in" and until(lambda: "desk" in sites.jobs, 30), (typed, ended, log()[-300:]))
    sites.garbles = False
    told = main.run("it.told")
    check("and the app told no page any of them", told and not any(x in t for t in told for x in ("another.note", note, number, "0102030405060709", "K7", *sites.flow.values())), told)
    secrets = ("K7", "k7", "9Z", number, note, *sites.flow.values())
    check("neither the characters nor the number, the note or the browser's number in the log", not any(x in log() for x in secrets))
    check("nor in an address", not any(x in f[1] for f in sites.flows for x in secrets))


PARTS = {"phone": (phone_sign_in,), "window": (bridge, report_error, keys, app_keys, held_keys, find_and_zoom, sites_rule, elsewhere, sign_in_failed, print_closes, printing, away_and_back, update_ready, outside_link, quit_it),
         "links": (esc_twice, one_window, ends_in_print), "files": (files, pdf, files_and_sign_out, node_ends, support, support_leaves, lock_windows, leaves_nothing, wipe_unfinished), "web": (outside, typed_address, name_over, popups, colours, real_desk), "shield": (shield,), "boxes": (boxes, keys_after_crash, silent_desk, person_starts, no_connection), "rights": (full_rights, full_rights_end, sign_in_again, passkey_in_a_space), "calls": (calls, sounds, sign_outs, processes), "paused": (), "fix": (), "restart": (), "wait": (), "node": ()}
parts = sys.argv[5:] or list(PARTS)
work.mkdir(parents=True, exist_ok=True)
watch = threading.Timer(1500 * len(parts) if len(parts) < 3 else 2400, too_long)
watch.daemon = True
watch.start()
sites = servers.Sites(work)
main = servers.Main()
node = servers.Node(sites)
lay_out()
if "paused" in parts:
    not_set_up()
if "window" in parts:
    plain()
(program / "config.json").write_text(json.dumps(CONFIG), "utf-8")
running = None
try:
    for name in parts:
        if not PARTS[name]:
            continue
        # Only here a camera and a microphone, made up.
        os.environ.pop("WC_FAKE_MEDIA", None)
        if name == "calls":
            os.environ["WC_FAKE_MEDIA"] = "1"
        for seen in (sites.jobs, node.asked, node.heard):
            seen.clear()
        running = first_start()
        if "desk" not in sites.jobs:
            raise SystemExit("without the Desk nothing else can be checked")
        for part in PARTS[name]:
            print("--", part.__name__, flush=True)
            if name == "boxes" and not in_order(running):
                break
            try:
                part(running)
            except Exception as e:      # the other parts still say what they find
                check(f"{part.__name__} went through", False, f"{type(e).__name__} {e}")
                traceback.print_exc()
        if running.process.poll() is None:
            at = len(log())
            running.session_ends()
            check(f"{name}: Windows ends the session, and the program ends in order", running.ended() == 0 and "took too long" not in log()[at:], log()[at:])
        if name == "window":
            next_start()
    os.environ.pop("WC_FAKE_MEDIA", None)
    if "paused" in parts:
        sites.jobs.clear()
        paused()
        too_old()
    if "fix" in parts:
        paused_fix()
    if "restart" in parts:
        restart_now()
    if "wait" in parts:
        pause_wait()
    if "node" in parts:
        real_node()
    check("no error inside the app", not main.errors, main.errors)
    check("no keys and no log for a variable that somebody left", not any(pathlib.Path(f).exists() for f in LEFT.values()))
    check("the log names no site and no path", not re.search(r"example|secret|[/\\]", log()), re.findall(r".*(?:example|secret|[/\\]).*", log())[:5])
finally:
    picture("last")
    print(log())
wrong = [name for name, ok in results if not ok]
print(f"{len(results) - len(wrong)} of {len(results)} passed", *wrong, sep="\n  ")
sys.exit(bool(wrong))
