"""The window side of the Web app (P219), behind one small interface.

The Web app's root service (thinclient-web-ctl) starts and stops the Web browser itself (a systemd unit) and never
talks to the compositor except through this interface:

    show_desk()     bring the Desk to the front (after Close, at the wipe, for a support request)
    show_web()      bring the Web window to the front (the Desk's "Web" button)
    web_running()   whether the Web window exists on the screen
    web_focused()   whether the Web window is the one in front (the idle time counts input there only)

The compositor in use is named in /etc/thinclient/build.json ("compositor"), written when the image is built. cage, the
kiosk's compositor until P219, shows one window only and cannot switch: with it the Web app reports itself unavailable
and the Desk shows no "Web" button. The implementation for the compositor that replaces cage is added here once the
owner has chosen it. Written with AI assistance (Claude).
"""
import json


class NotAvailable(RuntimeError):
    """The compositor cannot show a second window."""


class Compositor:
    name = 'none'
    supports_web = False

    def show_desk(self):
        """Bring the Desk to the front. Never fails: at worst the Desk is already the only window."""

    def show_web(self):
        raise NotAvailable(f'{self.name} cannot show the Web window')

    def web_running(self):
        return False

    def web_focused(self):
        return False


class Cage(Compositor):
    """cage (P166): one full-screen window, no way to switch from outside. The Web app stays off with it."""
    name = 'cage'


COMPOSITORS = {'cage': Cage}


def for_build(build):
    """The interface for the compositor this image was built with (build.json); cage when it names none."""
    return COMPOSITORS.get((build or {}).get('compositor') or 'cage', Compositor)()


def from_file(path='/etc/thinclient/build.json'):
    try:
        with open(path, encoding='utf-8') as handle:
            return for_build(json.load(handle))
    except (OSError, ValueError):
        return Cage()
