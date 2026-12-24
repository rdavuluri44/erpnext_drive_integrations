"""End-to-end checks with the real wc.exe. For the build machine: it opens a real window.
   check.py <package folder> <empty work folder>"""
import http.server
import pathlib
import subprocess
import sys
import threading
import time

import win

package, work = pathlib.Path(sys.argv[1]).resolve(), pathlib.Path(sys.argv[2]).resolve()
work.mkdir(parents=True, exist_ok=True)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""), flush=True)


def until(test, seconds=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if value := test():
            return value
        time.sleep(0.2)
    return None


said = []
PAGE = b"<!doctype html><title>t</title><script>fetch('/said',{method:'POST',body:navigator.userAgent})</script>"


class Pages(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(PAGE)

    def do_POST(self):
        said.append(self.rfile.read(int(self.headers["Content-Length"])).decode())
        self.send_response(204)
        self.end_headers()

    def log_message(self, *_):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pages)
threading.Thread(target=server.serve_forever, daemon=True).start()
app = subprocess.Popen([package / "wc.exe", f"--page=http://127.0.0.1:{server.server_port}/", f"--profile={work / 'profile'}"])
try:
    check("the page loads", until(lambda: said, 60), said[0] if said else f"exit {app.poll()}")
    ours = {p: win.kind(p) for p in win.tree(app.pid)}
    for pid, kind in ours.items():
        print("  process", pid, kind, win.rights(pid), flush=True)
    pages = [win.rights(p) for p, k in ours.items() if k == "renderer"]
    check("every page process is sandboxed (untrusted, restricted)",
          pages and all(r and r["integrity"] == "0x0" and r["restricting"] for r in pages))
    check("no process was started with the sandbox off", not any("--no-sandbox" in win.command_line(p) for p in ours))
finally:
    app.kill()
print(f"{sum(results)} of {len(results)} passed")
sys.exit(not all(results))
