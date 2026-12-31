"""Presses a button of the installed app with the mouse and waits for a text in its window; ends with 1 when it does not come.
press.py <pid> <button> <text>; with "-" for the button it only looks for the text. Written with AI assistance (Claude)."""
import sys
import time

import win

pid, button, text = int(sys.argv[1]), sys.argv[2], sys.argv[3]
window = next(iter(win.windows(pid)))


def until(what, seconds):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if found := what():
            return found
        time.sleep(0.5)
    return None


if button != "-":
    place = until(lambda: [f for f in win.named(window, button) if f[0] == "Button"], 30)
    if not place:
        sys.exit(f"no button {button}: {win.names(window)}")
    win.click(*place[-1][1:])
if text != "-" and not until(lambda: win.named(window, text), 40):
    sys.exit(f"no text {text}: {win.names(window)}")
