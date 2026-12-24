"""Says where wc.exe crashed: starts it in Windows' debugger and prints the stack.  crash.py <package> <folder with wc.pdb>"""
import pathlib
import subprocess
import sys
import threading
import time

import win

cdb = pathlib.Path(r"C:\Program Files (x86)\Windows Kits\10\Debuggers\x64\cdb.exe")
if not cdb.exists():
    sys.exit("no cdb.exe here")
stop = '.echo CRASHED; .lastevent; r rip; lm m wc; k 60; qq'
run = subprocess.Popen([cdb, "-G", "-o", "-y", sys.argv[2], "-c", f'sxd ibp; sxe -c "{stop}" av; sxe -c "{stop}" c0000409; g', pathlib.Path(sys.argv[1]) / "wc.exe", *sys.argv[3:]],
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, text=True, errors="replace")


def end_it():
    time.sleep(40)
    for pid, (_, name) in win.processes().items():
        for window in win.windows(pid) if name == "wc.exe" else []:
            if win.class_of(window) == "wc-window":
                win.user32.PostMessageW(window, 0x16, 1, 0)      # as when Windows ends the session


threading.Thread(target=end_it, daemon=True).start()
try:
    out, _ = run.communicate(timeout=600)
except subprocess.TimeoutExpired:
    subprocess.run(["taskkill", "/f", "/t", "/pid", str(run.pid)], capture_output=True)
    out, _ = run.communicate()
lines = out.splitlines()
at = next((i for i, line in enumerate(lines) if line.startswith("CRASHED")), None)
print("\n".join(lines[at:at + 80] if at is not None else ["no crash"] + lines[-40:]))
