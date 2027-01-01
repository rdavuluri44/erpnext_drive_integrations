"""What the checks put around wc.exe: the sites (TLS, one server for every name), the node's proxy and helper, and the
other end of the stand-in node. Everything listens on this computer only."""
import base64
import hashlib
import hmac
import http.server
import itertools
import json
import queue
import re
import socket
import ssl
import struct
import subprocess
import threading
import time
import urllib.parse

# Runs in every test page: takes a line of script, gives back what it comes to. Notes every key.
AGENT = """<script>
const who = '%s', load = Math.random(), keys = [], got = [];
for (const t of ['keydown', 'keyup']) document.addEventListener(t, (e) =>
  keys.push(`${t === 'keyup' ? 'up ' : ''}${e.ctrlKey ? 'ctrl+' : ''}${e.altKey ? 'alt+' : ''}${e.shiftKey ? 'shift+' : ''}${e.key.toLowerCase()}`), true);
(async () => { for (;;) { try {
  const r = await fetch(`/next?who=${who}&load=${load}`, {cache: 'no-store'});
  if (r.status !== 200) continue;
  const job = await r.json();
  let out; try { out = await (0, eval)(job.js); } catch (e) { out = 'error: ' + e; }
  await fetch('/said', {method: 'POST', body: JSON.stringify({id: job.id, out: out === undefined ? null : out})});
} catch (e) { await new Promise((d) => setTimeout(d, 300)); } } })();
</script>"""
PAGES = {
    "desk": "<title>Desk</title><button id=ph-home onclick='got.push(\"home\")'>h</button><button id=do style='position:fixed;left:200px;top:20px;width:200px;height:40px'>do</button>"
            "<iframe src=https://app.example.com/frame style='position:fixed;left:20px;top:200px;width:400px;height:200px'></iframe>"
            "<script>window.files = {}; const note = (n) => async (v) => { let w = v === undefined ? null : v; if (w && w.blob) { const { blob, ...rest } = w; files[w.name] = blob; w = { ...rest, size: blob.size, text: (await blob.slice(0, 40).text()) }; } got.push([n, w]); };"
            "for (const n of ['helper','open','visible','update','key','open-link','download']) window.desktopClient && desktopClient.on(n, note(n)); if (window.desktopClient) { desktopClient.web.on('web', note('web')); desktopClient.support.on('support', note('support')); if (desktopClient.rights) desktopClient.rights.on('rights', note('rights')); }</script>",
    # Outside websites.
    "bank": "<title>Bank</title><button id=do style='position:fixed;left:200px;top:20px;width:200px;height:40px'>do</button><input id=file type=file style='position:fixed;left:200px;top:80px;width:200px;height:40px'>",
    "pay": "<title>Pay</title><p>pay<input id=file type=file style='position:fixed;left:200px;top:80px;width:200px;height:40px'>",
    "alone": "<title>Pay</title><p>a sign-in that wants no opener",
    "passkey": "<title>Sign in</title><p>a page of the sign-in service",
    # As the real one: it asks for a passkey as soon as it is there.
    "if/flow/signin/": "<title>Sign in</title><p>a page of the sign-in service<script>window.passkey = ''; const ask = () => navigator.credentials.get({publicKey: {challenge: new Uint8Array(32), rpId: location.hostname, allowCredentials: [], userVerification: 'required'}})"
                       ".then((k) => { passkey = k.type }, (e) => { passkey = String(e) }); ask()</script>",
    "flows/-/default/authentication/": "<title>Sign in</title><p>a page of the sign-in service<button id=do style='position:fixed;left:200px;top:20px;width:200px;height:40px'>do</button>"
                                       "<input id=file type=file style='position:fixed;left:200px;top:80px;width:200px;height:40px'>",
    "frame": "<title>f</title><button>in the frame</button>",
    "page": "<title>Other page</title><p>page",
    # a stand-in for the search page: its form, and a result that leads over its own redirect
    "html/": "<title>gst portal at the search page</title><link rel=stylesheet href=//duckduckgo.com/dist/h.1.css><form method=post action=/html/><input id=q name=q style='position:fixed;left:200px;top:20px;width:200px;height:40px'></form>"
             "<a id=result href='//duckduckgo.com/l/?uddg=https%3A%2F%2Fpost.example.com%2Fform%3Fid%3D7&rut=1' style='position:fixed;left:200px;top:80px;width:200px;height:40px;background:#ddd'>result</a>"
             "<img id=icon width=16 height=16 alt='' src='//external-content.duckduckgo.com/ip3/post.example.com.ico'><img id=count src='//duckduckgo.com/t/sl_h?1'>",
    "printview": "<title>For paper</title><p>A page to print",
    # Chat in the Desk, and in it a frame as Element Web makes it for Element Call.
    "chat": "<title>c</title><style>*{margin:0;border:0}</style><iframe src=/call style='width:500px;height:350px' "
            "allow='microphone; camera; encrypted-media; autoplay; display-capture; clipboard-write; clipboard-read;' "
            "sandbox='allow-forms allow-popups allow-popups-to-escape-sandbox allow-same-origin allow-scripts allow-presentation allow-downloads'></iframe>",
    "call": """<title>call</title><button id=do style='position:fixed;left:10px;top:10px;width:100px;height:40px'>do</button><script>
const theirs = [{urls: 'stun:192.0.2.1:3478'}];
async function call() {
  const stream = await navigator.mediaDevices.getUserMedia({audio: true, video: {width: 320, height: 240}});
  const a = new RTCPeerConnection({iceTransportPolicy: 'relay', iceServers: theirs}), b = new RTCPeerConnection();
  b.setConfiguration({iceTransportPolicy: 'relay', iceServers: theirs});      // later, as LiveKit does
  Object.assign(window, {a, b, stream});
  // With a stand-in call server each end knows only the server's address, as in life.
  const at = (c) => { if (!c || !window.callServer) return c; const w = c.candidate.split(' '); [w[4], w[5]] = window.callServer; return {candidate: w.slice(0, 8).join(' '), sdpMid: c.sdpMid, sdpMLineIndex: c.sdpMLineIndex}; };
  a.onicecandidate = (e) => b.addIceCandidate(at(e.candidate)); b.onicecandidate = (e) => a.addIceCandidate(at(e.candidate));
  b.ontrack = (e) => { if (e.track.kind !== 'video') return; const v = document.createElement('video'); v.srcObject = e.streams[0]; v.style = 'position:fixed;top:60px;width:200px'; document.body.append(v); v.play().catch((x) => { window.silent = String(x) }); };
  for (const t of stream.getTracks()) a.addTrack(t, stream);
  return connect();
}
async function connect(again) {
  // The candidates go one by one, never inside the description, where they would keep the relay's own address.
  const bare = (d) => ({type: d.type, sdp: d.sdp.replace(/a=candidate:.*\\r\\n/g, '')});
  if (again) a.restartIce();
  await a.setLocalDescription(); await b.setRemoteDescription(bare(a.localDescription));
  await b.setLocalDescription(); await a.setRemoteDescription(bare(b.localDescription));
  if (again) await new Promise((d) => setTimeout(d, 3000));
  for (let n = 0; n < 60 && !(a.connectionState === 'connected' && b.connectionState === 'connected'); n++) await new Promise((d) => setTimeout(d, 250));
  return [a.connectionState, b.connectionState];
}
async function count() {
  const n = {}, all = await a.getStats(), pair = [...all.values()].find((s) => s.type === 'transport')?.selectedCandidatePairId;
  const used = all.get(all.get(pair)?.localCandidateId);
  all.forEach((s) => { if (s.type === 'outbound-rtp' && s.kind === 'video') n.sent = s.framesSent; if (s.type === 'media-source' && s.kind === 'audio') n.voice = s.totalAudioEnergy; if (s.id === used?.id) n.from = s.candidateType + '/' + s.relayProtocol; });
  (await b.getStats()).forEach((s) => { if (s.type !== 'inbound-rtp') return; n[s.kind] = s.packetsReceived; if (s.kind === 'audio') n.sound = s.totalAudioEnergy; else n.seen = s.framesDecoded; });
  return n;
}
</script>""",
}


class Sites:
    """https://<name>.example.com, all from here. run(who, js) runs a line in the page that was loaded last."""

    def __init__(self, folder):
        cert, key = folder / "cert.pem", folder / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=wc check", "-addext",
                        "subjectAltName=DNS:*.example.com,DNS:localhost,DNS:html.duckduckgo.com", "-keyout", key, "-out", cert], check=True, capture_output=True)
        subprocess.run(["certutil", "-f", "-addstore", "Root", cert], check=True, capture_output=True)
        self.cookies = {}      # host -> every Cookie header it got
        self.jobs, self.loads, self.answers, self.number, self.status = {}, {}, {}, itertools.count(1), 200
        self.posted = []
        self.copies_status = 200
        self.copies = None      # the setting for copies of the screen; None: this server does not know it
        self.same = ""      # a server that gives everybody the same sign-in
        self.opened = []      # the Cookie header of each time the Desk's page was asked for
        self.user = "one"      # who is signed in, as the ERP's own cookie says
        self.slow = False      # the Desk has a frame that takes 15 seconds, so its page does not finish before
        self.real = None      # the Desk's own page, its applications' page and the server's answers, in place of the small one
        self.out, self.outs = True, []      # whether the sign-out reaches the server; the Cookie header of each that did or tried
        self.next, self.nexts, self.next_up = "", [], True      # where the sign-out leads: the sign-in service's own; the Cookie header of each; whether it answers
        self.signs_in = False      # the Desk's address leads to the sign-in
        self.signed, self.garbles = set(), False      # browsers the sign-in service has signed in; its answer to the note is lost on the way
        self.flow, self.flows = {}, []      # the sign-in with the phone's characters: F of each browser, and what came: (method, address, headers, body)
        sites = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def give(self, status, body=b"", kind="text/html; charset=utf-8", **more):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                if body:
                    self.send_header("Content-Type", kind)
                for name, value in more.items():
                    for one in value if isinstance(value, list) else [value]:
                        self.send_header(name.replace("_", "-"), one)
                self.end_headers()
                self.wfile.write(body)

            def real(self, url):
                host = self.headers.get("Host", "").split(":")[0]
                if host not in ("desk.example.com", "app.example.com") or url.path.endswith("desktop_client_api.settings"):
                    return False
                if url.path == "/app":
                    self.give(200, sites.real["page"].replace("<head>", "<head>" + AGENT % "desk", 1).encode(), Set_Cookie=[f"user_id={sites.user}; Path=/", f"sid={sites.sid(self.headers.get('Cookie') or '')}; Path=/; Max-Age=9999; HttpOnly"])
                elif url.path.startswith("/api/"):
                    self.give(200, json.dumps({"message": next((v for k, v in sites.real["says"].items() if url.path.endswith(k)), {"items": []})}).encode(), "application/json")
                elif url.path.endswith("inbox.js"):
                    self.give(200, sites.real["inbox"].encode(), "text/javascript; charset=utf-8")
                elif url.path.startswith("/assets/") or url.path.endswith(".svg"):
                    self.give(404)
                else:
                    self.give(200, sites.real["app"].encode())
                return True

            def computer(self, body=None):
                """The flow computer-signin: F belongs to this browser's cookie; only the right note and number for it sign it in."""
                sites.flows.append((self.command, self.path, dict(self.headers), body))
                mine = next((c[18:] for c in (self.headers.get("Cookie") or "").split("; ") if c.startswith("authentik_session=")), None)
                if body is None:
                    mine = mine or f"browser{len(sites.flows)}"
                    sites.signed.discard(mine)      # whoever gets to the sign-in page is not signed in
                    sites.flow[mine] = f"{next(sites.number):032x}"
                    fields = [{"field_key": "browser", "initial_value": sites.flow[mine]}, {"field_key": "note"}, {"field_key": "number"}]
                    return self.give(200, json.dumps({"component": "ak-stage-prompt", "fields": fields}).encode(), "application/json", Set_Cookie=f"authentik_session={mine}; Path=/; Secure; HttpOnly; SameSite=Lax")
                right = {"component": "ak-stage-prompt", "browser": sites.flow.get(mine), "note": "the.note", "number": "0102030405060708"}
                if json.loads(body) == right:
                    sites.signed.add(mine)
                if sites.garbles:
                    return self.give(502, b"<html>bad gateway")
                self.give(200, json.dumps({"component": "xak-flow-redirect" if json.loads(body) == right else "ak-stage-access-denied", "to": "/"}).encode(), "application/json")

            def do_GET(self):
                if self.path.startswith("/api/v3/flows/executor/"):
                    return self.computer()
                if self.path == "/api/v3/core/users/me/":
                    mine = re.search(r"authentik_session=([^;]+)", self.headers.get("Cookie") or "")
                    inside = bool(mine) and mine[1] in sites.signed
                    return self.give(200 if inside else 403, json.dumps({"user": {"username": "a.person"}} if inside else {}).encode(), "application/json")
                sites.cookies.setdefault(self.headers.get("Host", "").split(":")[0], set()).add(self.headers.get("Cookie") or "")
                url = urllib.parse.urlsplit(self.path)
                ask = dict(urllib.parse.parse_qsl(url.query))
                if url.path == "/app":
                    sites.opened.append(self.headers.get("Cookie") or "")
                if url.path == "/next":
                    who = ask["who"]
                    if sites.loads.get(who) != ask["load"]:
                        sites.loads[who], sites.jobs[who] = ask["load"], queue.Queue()
                    try:
                        self.give(200, json.dumps(sites.jobs[who].get(timeout=15)).encode(), "application/json")
                    except queue.Empty:
                        self.give(204)
                elif url.path.endswith("portal.sso.finish_logout"):
                    sites.outs.append(self.headers.get("Cookie") or "")
                    if sites.out is True:
                        self.give(302, Location=sites.next or "/login")
                    elif sites.out:      # with a page and without one in turn
                        self.give(sites.out, b"<!doctype html><title>x</title>" if len(sites.outs) % 2 else b"")
                    else:      # no answer at all
                        self.close_connection = True
                elif url.path == "/outpost.goauthentik.io/sign_out" or url.path.endswith("/end-session/"):
                    sites.nexts.append(self.headers.get("Cookie") or "")
                    if sites.next_up:
                        self.give(302, Location="https://desk.example.com/login")
                    else:
                        self.close_connection = True
                elif url.path == "/app" and sites.signs_in:
                    self.give(302, Location="/login")
                elif sites.real and self.real(url):
                    pass
                elif url.path == "/received-file":      # a file somebody sent: here, in the archive, or ended
                    if ask["id"].startswith("archived"):
                        self.give(200, b"<!doctype html><title>r</title><p>In the archive")
                    elif ask["id"].startswith("ended"):
                        self.give(404, b"<!doctype html><title>r</title><p>This link has ended.")
                    else:
                        self.give(302, Location=f"/{ask['id']}.csv")
                elif url.path == "/sw.js":
                    self.give(200, b"0", "text/javascript")
                elif url.path == "/opened":      # an attachment that a page shows; the engine may keep it for a year
                    self.give(200, b"INSIDE-" + url.query.upper().encode() + b" of the file\r\n" * 4000, "text/plain", Cache_Control="max-age=31536000", ETag='"1"')
                elif "oauth2_logins" in url.path:
                    self.give(403, b"refused")
                elif url.path.endswith((".wctest", ".md", ".url", ".lnk", ".library-ms", ".theme")):
                    self.give(200, b"text\r\n", "application/octet-stream", Content_Disposition=f'attachment; filename="{url.path[1:]}"')
                elif url.path == "/api/method/pdf":
                    self.give(200, b"%PDF-1.4\n%%EOF\n", "application/pdf", Content_Disposition=f'inline; filename="{url.query}.pdf"')
                elif url.path == "/down":
                    self.give(502, b"down", "text/plain")
                elif url.path == "/gone":      # no answer at all
                    self.close_connection = True
                elif url.path == "/slow":
                    time.sleep(15)
                    self.give(200, b"slow", "text/plain")
                elif url.path.endswith("desktop_client_api.settings") and sites.copies is not None:
                    self.give(sites.copies_status, json.dumps({"message": {"screen_copies_blocked": sites.copies}}).encode(), "application/json")
                elif url.path == "/late":      # an answer that takes its time and sets a sign-in's cookie again
                    time.sleep(float(ask["after"]))
                    self.give(200, b"late", "text/plain", Set_Cookie=f"{ask['name']}={ask['value']}; Path=/; Max-Age=9999; HttpOnly")
                elif url.path == "/dist/h.1.css":
                    self.give(200, b"body{background:rgb(1,2,3)}", "text/css")
                elif url.path.endswith("portal.sso.start_signin"):      # "Sign in" on a page of ours
                    self.give(302, Location="https://sso.example.com/signin")
                elif url.path == "/away":
                    self.give(302, Location="https://other.example.com/")
                elif url.path.endswith("-slow.csv"):      # 16 seconds long
                    self.send_response(200)
                    for line in (("Content-Length", str(64 * 65536)), ("Content-Type", "text/csv"), ("Content-Disposition", f'attachment; filename="{url.path[1:]}"')):
                        self.send_header(*line)
                    self.end_headers()
                    for _ in range(64):
                        self.wfile.write(b"a,b\r\n---" * 8192)
                        time.sleep(0.25)
                elif url.path.endswith("-late.csv"):      # nothing at all for 8 seconds
                    time.sleep(8)
                    self.give(200, b"a,b\r\n", "text/csv", Content_Disposition=f'attachment; filename="{url.path[1:]}"')
                elif url.query == "broken":      # says more than comes
                    self.send_response(200)
                    for line in (("Content-Length", "9999"), ("Content-Type", "text/csv"), ("Content-Disposition", 'attachment; filename="x.csv"')):
                        self.send_header(*line)
                    self.end_headers()
                    self.wfile.write(b"a,b")
                    self.close_connection = True
                elif url.path.endswith(".csv"):
                    self.give(200, b"a,b\r\n", "text/csv", Content_Disposition=f'attachment; filename="{url.path[1:]}"')
                else:
                    who = "desk" if url.path == "/app" else url.path[1:]
                    self.give(sites.status if who == "desk" else 200, ("<!doctype html>" + AGENT % who + PAGES.get(who, "") + ("<iframe src=/slow></iframe>" if who == "desk" and sites.slow else "")).encode(),
                              **({"Set_Cookie": [f"user_id={sites.user}; Path=/", f"sid={sites.sid(self.headers.get('Cookie') or '')}; Path=/; Max-Age=9999; HttpOnly"]} if who == "desk" else {"Cross_Origin_Opener_Policy": "same-origin-allow-popups"} if who == "alone" else {}))

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path.startswith("/api/v3/flows/executor/"):
                    return self.computer(body)
                if self.path == "/html/":
                    sites.posted.append(body)
                    self.give(200, ("<!doctype html>" + AGENT % "html/" + PAGES["html/"]).encode())
                    return
                if self.path != "/said" and sites.real and self.real(urllib.parse.urlsplit(self.path)):
                    return
                if self.path != "/said":
                    sites.posted.append(body)
                    self.give(200, b"a,b\r\n", "text/csv", Content_Disposition='attachment; filename="post.csv"')
                    return
                answer = json.loads(body)
                sites.answers.setdefault(answer["id"], queue.Queue()).put(answer["out"])
                self.give(204)

            def log_message(self, *_):
                pass

        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.handle_error = lambda *_: None
        self.server.socket = context.wrap_socket(self.server.socket, server_side=True, do_handshake_on_connect=False)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def sid(self, cookies):
        """As the ERP does it: the sign-in that came is set again with every answer, and a new one has a value that never was."""
        own = f"of-{self.user}-"
        return self.same or next((c[4:] for c in cookies.split("; ") if c.startswith("sid=" + own)), None) or own + str(next(self.number))

    def fresh(self):
        """The way to the pages broke: what waits on it may no longer take a job."""
        self.jobs = {who: queue.Queue() for who in self.jobs}

    def run(self, who, js, seconds=20):
        number = next(self.number)
        waiting = self.answers.setdefault(number, queue.Queue())
        if who not in self.jobs:
            return f"no page {who}"
        self.jobs[who].put({"id": number, "js": js})
        try:
            return waiting.get(timeout=seconds)
        except queue.Empty:
            return f"no answer from {who}"


class Node:
    """The other end of the stand-in node, with a real password proxy and a small helper."""

    def __init__(self, sites):
        self.sites, self.heard, self.asked, self.wrong, self.starts, self.line = sites, [], [], 0, 0, None
        self.password = self.token = self.call_password = ""
        self.relay = Relay(lambda: self.call_password)
        self.control = socket.create_server(("127.0.0.1", 0))
        self.proxy = socket.create_server(("127.0.0.1", 0))
        for loop in (self._control, self._proxy):
            threading.Thread(target=loop, daemon=True).start()
        node = self

        class Helper(http.server.BaseHTTPRequestHandler):
            def do_OPTIONS(self):
                self.answer(204)

            def do_GET(self):
                self.answer(200 if self.headers["X-Thinclient-Web-Token"] == node.token else 403)

            def answer(self, status):
                self.send_response(status)
                self.send_header("Access-Control-Allow-Origin", "https://desk.example.com")
                self.send_header("Access-Control-Allow-Headers", "x-thinclient-web-token")
                self.send_header("Access-Control-Allow-Private-Network", "true")
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass
        self.helper = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Helper)
        threading.Thread(target=self.helper.serve_forever, daemon=True).start()

    def say(self, **message):
        self.line.sendall((json.dumps(message) + "\n").encode())

    def up(self):
        self.say(t="state", state="connected", code="")
        self.say(t="ports", proxy=self.proxy.getsockname()[1], helper=self.helper.server_port, calls=self.relay.port)

    def end(self):
        self.relay.anew()
        self.line.sendall(b"end\n")

    def said(self, kind):
        return [m for m in list(self.heard) if m.get("t") == kind]

    def _control(self):
        while True:
            line, _ = self.control.accept()
            self.line = line
            threading.Thread(target=self._hear, args=(line,), daemon=True).start()

    def _hear(self, line):
        try:
            for text in line.makefile("r", encoding="utf-8"):
                message = json.loads(text)
                if message["t"] == "config":
                    self.password, self.token = message["proxy_password"], message["helper_token"]
                    self.call_password = message["call_password"]
                    self.starts += 1
                if message["t"] == "signed_out" and "call_password" in message:
                    self.call_password = message["call_password"]      # its relay goes on with a running call, unlike the node's: the app has to end it too
                self.heard.append(message)
        except OSError:
            pass

    def _proxy(self):
        while True:
            client, _ = self.proxy.accept()
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        try:
            while True:
                head = b""
                while b"\r\n\r\n" not in head:
                    more = client.recv(4096)
                    if not more:
                        return
                    head += more
                lines = head.decode("latin-1").split("\r\n")
                given = [h.split(None, 2)[-1] for h in lines if h.lower().startswith("proxy-authorization: basic ")]
                if given and base64.b64decode(given[0]).decode() == "wc:" + self.password:
                    break
                self.wrong += bool(given)
                client.sendall(b'HTTP/1.1 407 No\r\nProxy-Authenticate: Basic realm="wc"\r\nContent-Length: 0\r\n\r\n')
            self.asked.append(lines[0].split()[1])
            server = socket.create_connection(("127.0.0.1", self.sites.port))
            client.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
            threading.Thread(target=self._pass, args=(server, client), daemon=True).start()
            self._pass(client, server)
        except OSError:
            pass

    @staticmethod
    def _pass(a, b):
        try:
            while data := a.recv(65536):
                b.sendall(data)
        except OSError:
            pass
        for s in (a, b):
            s.close()


class Relay:
    """A small TURN server over TCP, as the node's: what its users send each other passes through this program and nowhere
    else. Its addresses are made up, so a picture that arrives came through here."""
    ADDRESS = "100.64.0.9"

    def __init__(self, password):
        self.password, self.bytes, self.good, self.wrong, self.users, self.next = password, 0, 0, 0, {}, 40000
        self.lock, self.lines, self.server = threading.Lock(), [], None
        self.anew()

    def anew(self):
        """As when the node starts again: every connection ends, and the port is another one."""
        old, self.server = self.server, socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, args=(self.server,), daemon=True).start()
        for line in [old, *self.lines] if old else []:
            try:
                line.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            line.close()
        self.lines = []

    def _accept(self, server):
        while True:
            try:
                line, _ = server.accept()
            except OSError:
                return
            self.lines.append(line)
            line.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            threading.Thread(target=self._serve, args=(line,), daemon=True).start()

    @staticmethod
    def _attributes(body):
        found, at = {}, 0
        while at + 4 <= len(body):
            kind, size = struct.unpack_from("!HH", body, at)
            found.setdefault(kind, (body[at + 4:at + 4 + size], at))
            at += 4 + (size + 3 & ~3)
        return found

    @staticmethod
    def _message(kind, number, attributes, key=None):
        body = b"".join(struct.pack("!HH", k, len(v)) + v + bytes(-len(v) % 4) for k, v in attributes)
        if key:
            head = struct.pack("!HHI", kind, len(body) + 24, 0x2112A442) + number
            body += struct.pack("!HH", 8, 20) + hmac.new(key, head + body, hashlib.sha1).digest()
        return struct.pack("!HHI", kind, len(body), 0x2112A442) + number + body

    def _place(self, port, address=ADDRESS):
        return struct.pack("!BBHI", 0, 1, port ^ 0x2112, struct.unpack("!I", socket.inet_aton(address))[0] ^ 0x2112A442)

    def _peer(self, value):
        return struct.unpack("!H", value[2:4])[0] ^ 0x2112

    def _serve(self, line):
        user = {"line": line, "channels": {}, "port": 0, "lock": threading.Lock()}
        try:
            data = line.makefile("rb")
            while head := data.read(4):
                kind, size = struct.unpack("!HH", head)
                if kind >= 0x4000:
                    body = data.read(size + 3 & ~3)[:size]
                    self._pass(user, user["channels"].get(kind), body)
                    continue
                rest = data.read(16 + size)
                number, body = rest[4:16], rest[16:]
                self._answer(user, kind, number, body, head + rest[:16])
        except (OSError, struct.error):
            pass
        with self.lock:
            self.users.pop(user["port"], None)
        line.close()

    def _say(self, user, message):
        with user["lock"]:
            user["line"].sendall(message)

    def _answer(self, user, kind, number, body, head):
        has = self._attributes(body)
        if kind == 0x0016:
            self._pass(user, self._peer(has[0x12][0]), has[0x13][0])
            return
        if kind == 0x0001:
            self._say(user, self._message(0x0101, number, [(0x20, self._place(9, "127.0.0.1"))]))
            return
        if kind not in (3, 4, 8, 9):
            return
        key = hashlib.md5(f"wc:wc:{self.password()}".encode()).digest()
        right = False
        if 8 in has:
            given, at = has[8]
            signed = head[:2] + struct.pack("!H", at + 24) + head[4:] + body[:at]
            right = has.get(6, (b"",))[0] == b"wc" and hmac.compare_digest(given, hmac.new(key, signed, hashlib.sha1).digest())
            self.good, self.wrong = self.good + right, self.wrong + (not right)
        if not right:
            self._say(user, self._message(kind | 0x110, number, [(9, b"\0\0\x04\x01Unauthorized"), (0x14, b"wc"), (0x15, b"once")]))
            return
        more = []
        if kind == 3:
            with self.lock:
                self.next += 1
                user["port"] = self.next
                self.users[self.next] = user
            more = [(0x16, self._place(user["port"])), (0x20, self._place(9, "127.0.0.1")), (0x0D, struct.pack("!I", 600))]
        elif kind == 4:
            more = [(0x0D, has.get(0x0D, (struct.pack("!I", 600),))[0])]
        elif kind == 9:
            user["channels"][struct.unpack("!H", has[0x0C][0][:2])[0]] = self._peer(has[0x12][0])
        self._say(user, self._message(kind | 0x100, number, more, key))

    def _pass(self, user, to, body):
        with self.lock:
            other = self.users.get(to)
        if not other:
            return
        self.bytes += len(body)
        channel = next((c for c, port in other["channels"].items() if port == user["port"]), None)
        try:
            if channel:
                self._say(other, struct.pack("!HH", channel, len(body)) + body + bytes(-len(body) % 4))
            else:
                self._say(other, self._message(0x0017, bytes(12), [(0x12, self._place(user["port"])), (0x13, body)]))
        except OSError:
            pass


class Main:
    """The line to checks.js in the running app: run(js) looks into its main program ("it" is the App of src/app.js)."""

    def __init__(self):
        self.server, self.line, self.answers, self.number = socket.create_server(("127.0.0.1", 0)), None, {}, itertools.count(1)
        self.port = self.server.getsockname()[1]
        self.errors = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            line, _ = self.server.accept()
            threading.Thread(target=self._hear, args=(line,), daemon=True).start()

    def _hear(self, line):
        try:
            for text in line.makefile("r", encoding="utf-8"):
                said = json.loads(text)
                if "pid" in said:
                    self.line = line
                elif "error" in said:
                    self.errors.append(said["error"])
                    print("  ERROR in the app:", said["error"], flush=True)
                else:
                    self.answers.setdefault(said["id"], queue.Queue()).put(said["out"])
        except OSError:
            pass

    def run(self, js, seconds=20):
        number = next(self.number)
        waiting = self.answers.setdefault(number, queue.Queue())
        try:
            self.line.sendall((json.dumps({"id": number, "js": js}) + "\n").encode())
            return waiting.get(timeout=seconds)
        except (queue.Empty, OSError, AttributeError):
            return "no answer from the app"


class Network:
    """The private network for the real node (network/main.go)."""

    def __init__(self, program, folder, port):
        self.bytes = 0
        self.process = subprocess.Popen([program, folder / "cert.pem", folder / "key.pem", str(port)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        first = json.loads(self.process.stdout.readline())
        self.ip, self.control = first["ip"], first["control"]
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.bytes = json.loads(line)["bytes"]
