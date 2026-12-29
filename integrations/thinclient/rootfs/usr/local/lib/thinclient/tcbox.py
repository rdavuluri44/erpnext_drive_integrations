"""A message box of the Desk is never left behind the Browser window (28 December 2026, after the freeze of that day;
the conditions agreed between the thin-client and Windows-client windows the same evening).

A JavaScript box (alert, confirm, prompt, or the browser's "Leave site?" question) is drawn inside the window of the
page that asked for it, never as a window of its own, and it stops the whole page until it is answered. When the Desk
raised one while the Browser (the Web app's window) was in front, the box sat behind the Browser: the Desk stood still,
and nobody could see why (the virtual PC, 28 December 2026: only the box's top edge showed above the Browser).

What happens now:

- The consent extension marks every box in the Desk's window, from any frame (box-main.js in the page's own world wraps
  alert, confirm, prompt and the "beforeunload" handlers; box.js hands the mark to the extension's background, which
  passes the marks to its helper and so to thinclient-web-ctl): "open" with its kind and its place, "closed". The
  extension runs in the kiosk window only (the Desk's window), so Guest and the Browser never mark anything. Every page
  of that window counts, whatever its address (review of 28 December 2026: the start page's box stayed behind the
  Browser in the virtual PC because only the Desk's own address counted); the place is only "Desk", "local page" (a
  page of ours on this computer, or any other address the kiosk window shows) or "embedded page" (another site's
  frame), never an address.
- The net under the marks (review of 29 December 2026): a page can lose box-main.js's watch (document.open(),
  document.write() on a finished page, a function kept from a fresh about:blank frame). The extension's background asks
  every frame of the Desk's window every 2 s whether it answers (alive.js); a frame that answered before and stays
  silent for 6 s is told as a box of no known kind ("other"), and
  "closed" when it answers again. A Desk that is only busy that long comes forward too. Its keys stay off as for
  "Leave site?".
- When a box opens while the Browser is in front, the Desk comes to the front at once (the Web windows go to sway's
  scratchpad, as with Ctrl+`).
- No key meant for the Browser answers the box: for KEYS_OFF_SECONDS after the Desk comes forward, sway is in the mode
  "thinclient-box", in which Enter, Space, Esc and Tab do nothing (sway takes them); a key already held down when the
  Desk gets the keyboard reaches no page (Wayland gives the new window the keys only as "already down", and Chromium
  makes no key press of them). For "Leave site?" the keys stay off for LEAVE_KEYS_OFF_SECONDS: its Enter leaves the
  page, and with it what was not saved (review of 29 December 2026).
- Never over the lock screen, Guest (the personal workspace in front) or a support question (the consent prompt in the
  Desk's page): then nothing moves; the box is there when the person goes back to the Desk.
- When the box closes, the window that was in front before (the Browser) comes back.
- A page that opens box after box does not take the Browser away for good: after RAISES_MAX raises within
  RAISES_WINDOW_SECONDS, boxes are only noted for QUIET_SECONDS. A box still open after STAYS_SECONDS comes forward
  even then (review of 29 December 2026: a page that asks "Leave site?" again after each "Stay" would otherwise leave
  its box hidden for five minutes).

This module holds the rules (kinds, the count); thinclient-web-ctl decides and tcwindow moves the windows. Nothing of a
box's text, a page's address or a title is read, logged or kept. Written with AI assistance (Claude).
"""
import collections

KINDS = ('alert', 'confirm', 'prompt', 'leave')
KEYS_OFF_SECONDS = 1.0
LEAVE_KEYS_OFF_SECONDS = 2.5
RAISES_MAX = 3
RAISES_WINDOW_SECONDS = 60
QUIET_SECONDS = 300
STAYS_SECONDS = 5               # the web-ctl tick (every 5 s) brings it forward
MODE = 'thinclient-box'         # sway's mode without the keys that answer a box (sway config)
# 29 December 2026 (review): whether a Desk that does not answer (the net's kind "other") comes forward, with sway's way
# back (DEAF_MODE, Ctrl+` taken by sway). Both together or neither: without the way back a hung Desk would take the
# Browser away for good. Off until the owner says yes (it changes the key list of 25 December 2026: "sway never binds"
# Ctrl+`); while off, such a Desk is only logged. An owner's decision about behaviour: a constant, not a setting.
NET_RAISE = False
DEAF_MODE = 'thinclient-deaf'   # sway's mode while a Desk that does not answer is in front: Ctrl+` brings the Browser
DEAF_BINDING = 'nop thinclient-web-back'   # the binding's command there, as sway reports it (the watch)


PLACES = {'desk': 'Desk', 'local': 'local page', 'embedded': 'embedded page'}


def place_of(value):
    """The box's place as told by the extension; anything else is "desk" (an extension of before the place)."""
    return value if value in PLACES else 'desk'


def keys_off_seconds(kind):
    """How long Enter, Space, Esc and Tab do nothing after the Desk comes forward for a box of this kind."""
    return LEAVE_KEYS_OFF_SECONDS if kind in ('leave', 'other') else KEYS_OFF_SECONDS


def kind_of(value):
    """The box's kind as told by the extension; anything else is "other"."""
    return value if value in KINDS else 'other'


class Raises:
    """How often the Desk was brought forward for a box: a page that opens box after box is let be after RAISES_MAX
    raises within RAISES_WINDOW_SECONDS, for QUIET_SECONDS."""

    def __init__(self, clock):
        self.clock = clock
        self.times = collections.deque()
        self.quiet_until = None

    def may_raise(self):
        now = self.clock()
        if self.quiet_until is not None and now < self.quiet_until:
            return False
        while self.times and now - self.times[0] >= RAISES_WINDOW_SECONDS:
            self.times.popleft()
        if len(self.times) >= RAISES_MAX:
            self.quiet_until = now + QUIET_SECONDS
            self.times.clear()
            return False
        return True

    def raised(self):
        self.times.append(self.clock())
