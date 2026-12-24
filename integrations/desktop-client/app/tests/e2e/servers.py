"""What the checks put around wc.exe: the sites (TLS, one server for every name), the node's proxy and helper, and the
other end of the stand-in node. Everything listens on this computer only."""
import base64
import http.server
import itertools
import json
import queue
import socket
import ssl
import subprocess
import threading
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
            "<script>for (const n of ['helper','open','visible','update']) window.desktopClient && desktopClient.on(n, (v) => got.push([n, v === undefined ? null : v]))</script>",
    "frame": "<title>f</title><button>in the frame</button>",
    "page": "<title>Other page</title><p>page",
}


class Sites:
    """https://<name>.example.com, all from here. run(who, js) runs a line in the page that was loaded last."""

    def __init__(self, folder):
        cert, key = folder / "cert.pem", folder / "key.pem"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=wc check", "-addext",
                        "subjectAltName=DNS:*.example.com", "-keyout", key, "-out", cert], check=True, capture_output=True)
        subprocess.run(["certutil", "-f", "-addstore", "Root", cert], check=True, capture_output=True)
        self.jobs, self.loads, self.answers, self.number, self.status = {}, {}, {}, itertools.count(1), 200
        sites = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def give(self, status, body=b"", kind="text/html; charset=utf-8", **more):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                if body:
                    self.send_header("Content-Type", kind)
                for name, value in more.items():
                    self.send_header(name.replace("_", "-"), value)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                url = urllib.parse.urlsplit(self.path)
                ask = dict(urllib.parse.parse_qsl(url.query))
                if url.path == "/next":
                    who = ask["who"]
                    if sites.loads.get(who) != ask["load"]:
                        sites.loads[who], sites.jobs[who] = ask["load"], queue.Queue()
                    try:
                        self.give(200, json.dumps(sites.jobs[who].get(timeout=15)).encode(), "application/json")
                    except queue.Empty:
                        self.give(204)
                elif "oauth2_logins" in url.path:
                    self.give(403, b"refused")
                elif url.path.endswith(".wctest"):
                    self.give(200, b"text\r\n", "application/octet-stream", Content_Disposition=f'attachment; filename="{url.path[1:]}"')
                elif url.path == "/away":
                    self.give(302, Location="https://other.example.com/")
                elif url.path.endswith(".csv"):
                    self.give(200, b"a,b\r\n", "text/csv", Content_Disposition=f'attachment; filename="{url.path[1:]}"')
                else:
                    who = "desk" if url.path == "/app" else url.path[1:]
                    self.give(sites.status if who == "desk" else 200, ("<!doctype html>" + AGENT % who + PAGES.get(who, "")).encode())

            def do_POST(self):
                answer = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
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
        self.password = self.token = ""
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
        self.say(t="ports", proxy=self.proxy.getsockname()[1], helper=self.helper.server_port)

    def end(self):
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
                    self.starts += 1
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
