"""The thin client's sound level (owner, 22 December 2026: "give speaker icon to left of time / with dropdown volume ctrl
with zero as mute"; "make sure cam, mic, speaker work. we might use matrix voice calls and video conference in
future"). Used by thinclient-sound (the root service) and tested on its own.

What it does:
  - sets the sound card's playback level, 0 to 100, on ALSA's "default" card (the one Chromium plays to: no sound
    server runs on the thin client). 0 is mute: the playback switch goes off and the icon on the Desk shows muted;
  - keeps the level per PC across restarts: in TC_DATA (/run/thinclient-data/sound.json) when the stick's data
    partition is mounted, else in memory (/run/thinclient/sound.json, lost at the next start). A desk VM keeps its own,
    on its own data disk;
  - at every start, and whenever the set of sound cards changes (a USB headset plugged in, a USB sound device lent to a
    desk), sets the level again, turns the other playback controls (PCM, Speaker, Headphone, Front) on at 0 dB, and the
    microphone (Capture) on, so a fresh card that the kernel left muted plays and records;
  - answers the kiosk's consent helper on /run/thinclient/sound.sock (the kiosk user's group): one JSON line in,
    {"get": true} or {"set": N}, one JSON line out, {"ok": true, "available": bool, "level": N}.

Where the level takes effect: on a PC without desks, on the PC's own card. In a desk VM, on the desk's own card (the
desk's emulated sound card, or a USB sound device the PC lent it); QEMU scales the desk's sound by the desk's level
before it reaches the PC's card (QEMU's mixing engine; its ALSA output has no volume of its own), so each desk sets its
own level. The PC under its desks keeps its own card at its stored level (DEFAULT_LEVEL until one is stored; nobody sets
it from a page there).

No package is added: ALSA's library (libasound.so.2) is already in the image (Chromium and QEMU need it); it is called
through ctypes. Written with AI assistance (Claude).
"""
import ctypes
import ctypes.util
import json
import os
import time

DATA = os.environ.get('THINCLIENT_DATA', '/run/thinclient-data')
RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
SOCK = os.environ.get('THINCLIENT_SOUND_SOCK', '/run/thinclient/sound.sock')
CARDS = os.environ.get('THINCLIENT_ASOUND_CARDS', '/proc/asound/cards')
STATE_FILE = 'sound.json'
DEFAULT_LEVEL = 70          # the level until the person sets one on this PC (about -10 dB on a typical card)
MAIN = ('Master', 'PCM', 'Speaker', 'Headphone', 'Headset')   # the first one the card has is "the volume"
OTHERS = ('PCM', 'Speaker', 'Headphone', 'Front', 'Headset')   # turned on at 0 dB at a (re)start, if not the main one
CAPTURE = ('Capture', 'Mic', 'Headset')                         # the microphone: switched on at a (re)start
CAPTURE_LEVEL = 80


def clamp(level):
    """A level as the page may send it: a whole number 0 to 100, or None."""
    if isinstance(level, bool) or not isinstance(level, (int, float)):
        return None
    if level != level:      # NaN
        return None
    return max(0, min(100, int(round(level))))


def state_path(data=None, run=None):
    data = DATA if data is None else data
    run = RUN if run is None else run
    return os.path.join(data if os.path.ismount(data) else run, STATE_FILE)


def load_level(path=None):
    """The level stored on this PC, or DEFAULT_LEVEL."""
    try:
        with open(path or state_path(), encoding='utf-8') as handle:
            level = clamp(json.load(handle).get('level'))
    except (OSError, ValueError, AttributeError):
        level = None
    return DEFAULT_LEVEL if level is None else level


def save_level(level, path=None):
    path = path or state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.new'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump({'level': level}, handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def cards_seen(path=None):
    """The sound cards' list as the kernel shows it ('' when there is none: no driver, or no sound card)."""
    try:
        with open(path or CARDS, encoding='utf-8', errors='replace') as handle:
            text = handle.read()
    except OSError:
        return ''
    return '' if 'no soundcards' in text else text.strip()


class AlsaError(Exception):
    pass


class Mixer:
    """ALSA's simple mixer on the "default" card, through libasound.so.2 (ctypes). Opened for one change and closed."""

    def __init__(self, lib=None, device=b'default'):
        if lib is None:
            name = ctypes.util.find_library('asound') or 'libasound.so.2'
            try:
                lib = ctypes.CDLL(name)
            except OSError as exc:
                raise AlsaError('no ALSA library') from exc
            self._types(lib)
        self.lib = lib
        self.handle = ctypes.c_void_p()
        if lib.snd_mixer_open(ctypes.byref(self.handle), 0) < 0:
            raise AlsaError('mixer open')
        if (lib.snd_mixer_attach(self.handle, device) < 0 or lib.snd_mixer_selem_register(self.handle, None, None) < 0
                or lib.snd_mixer_load(self.handle) < 0):
            lib.snd_mixer_close(self.handle)
            raise AlsaError('no sound card')

    @staticmethod
    def _types(lib):
        vp, lp, ip = ctypes.c_void_p, ctypes.POINTER(ctypes.c_long), ctypes.POINTER(ctypes.c_int)
        for name, args in (('snd_mixer_open', [ctypes.POINTER(vp), ctypes.c_int]),
                           ('snd_mixer_attach', [vp, ctypes.c_char_p]),
                           ('snd_mixer_selem_register', [vp, vp, vp]), ('snd_mixer_load', [vp]),
                           ('snd_mixer_close', [vp]), ('snd_mixer_selem_id_malloc', [ctypes.POINTER(vp)]),
                           ('snd_mixer_selem_id_free', [vp]), ('snd_mixer_selem_id_set_index', [vp, ctypes.c_uint]),
                           ('snd_mixer_selem_id_set_name', [vp, ctypes.c_char_p]),
                           ('snd_mixer_selem_has_playback_volume', [vp]), ('snd_mixer_selem_has_playback_switch', [vp]),
                           ('snd_mixer_selem_has_capture_volume', [vp]), ('snd_mixer_selem_has_capture_switch', [vp]),
                           ('snd_mixer_selem_get_playback_volume_range', [vp, lp, lp]),
                           ('snd_mixer_selem_get_capture_volume_range', [vp, lp, lp]),
                           ('snd_mixer_selem_get_playback_volume', [vp, ctypes.c_int, lp]),
                           ('snd_mixer_selem_get_playback_switch', [vp, ctypes.c_int, ip]),
                           ('snd_mixer_selem_set_playback_volume_all', [vp, ctypes.c_long]),
                           ('snd_mixer_selem_set_capture_volume_all', [vp, ctypes.c_long]),
                           ('snd_mixer_selem_set_playback_switch_all', [vp, ctypes.c_int]),
                           ('snd_mixer_selem_set_capture_switch_all', [vp, ctypes.c_int]),
                           ('snd_mixer_selem_set_playback_dB_all', [vp, ctypes.c_long, ctypes.c_int])):
            fn = getattr(lib, name)
            fn.argtypes = args
            fn.restype = ctypes.c_int
        lib.snd_mixer_find_selem.argtypes = [vp, vp]
        lib.snd_mixer_find_selem.restype = vp

    def close(self):
        self.lib.snd_mixer_close(self.handle)

    def find(self, name):
        sid = ctypes.c_void_p()
        if self.lib.snd_mixer_selem_id_malloc(ctypes.byref(sid)) < 0:
            return None
        try:
            self.lib.snd_mixer_selem_id_set_index(sid, 0)
            self.lib.snd_mixer_selem_id_set_name(sid, name.encode())
            return self.lib.snd_mixer_find_selem(self.handle, sid) or None
        finally:
            self.lib.snd_mixer_selem_id_free(sid)

    def main(self):
        """The control that is "the volume": the first of MAIN with a playback volume."""
        for name in MAIN:
            elem = self.find(name)
            if elem and self.lib.snd_mixer_selem_has_playback_volume(elem):
                return name, elem
        return None, None

    def _range(self, elem, capture=False):
        lo, hi = ctypes.c_long(), ctypes.c_long()
        fn = self.lib.snd_mixer_selem_get_capture_volume_range if capture else \
            self.lib.snd_mixer_selem_get_playback_volume_range
        fn(elem, ctypes.byref(lo), ctypes.byref(hi))
        return lo.value, hi.value

    @staticmethod
    def raw(lo, hi, level):
        return lo + round((hi - lo) * level / 100)

    def set_level(self, elem, level):
        lo, hi = self._range(elem)
        self.lib.snd_mixer_selem_set_playback_volume_all(elem, self.raw(lo, hi, level))
        if self.lib.snd_mixer_selem_has_playback_switch(elem):
            self.lib.snd_mixer_selem_set_playback_switch_all(elem, 1 if level > 0 else 0)

    def get_level(self, elem, near=None):
        """The card's level 0 to 100 (0 when switched off). near: the level last set, returned when the card is still
        at its raw step (a card has fewer steps than 100, so reading back would give 69 for 70)."""
        lo, hi = self._range(elem)
        raw, on = ctypes.c_long(), ctypes.c_int(1)
        self.lib.snd_mixer_selem_get_playback_volume(elem, 0, ctypes.byref(raw))
        if self.lib.snd_mixer_selem_has_playback_switch(elem):
            self.lib.snd_mixer_selem_get_playback_switch(elem, 0, ctypes.byref(on))
        if not on.value or hi <= lo:
            return 0
        if near is not None and near > 0 and raw.value == self.raw(lo, hi, near):
            return near
        return clamp((raw.value - lo) * 100 / (hi - lo))

    def open_up(self, main_name):
        """At a (re)start: the other playback controls on at 0 dB (or full where the card has no dB scale), and the
        microphone on."""
        for name in OTHERS:
            elem = self.find(name)
            if not elem or name == main_name:
                continue
            if self.lib.snd_mixer_selem_has_playback_volume(elem):
                if self.lib.snd_mixer_selem_set_playback_dB_all(elem, 0, -1) < 0:
                    lo, hi = self._range(elem)
                    self.lib.snd_mixer_selem_set_playback_volume_all(elem, hi)
            if self.lib.snd_mixer_selem_has_playback_switch(elem):
                self.lib.snd_mixer_selem_set_playback_switch_all(elem, 1)
        for name in CAPTURE:
            elem = self.find(name)
            if not elem:
                continue
            if self.lib.snd_mixer_selem_has_capture_volume(elem):
                lo, hi = self._range(elem, capture=True)
                self.lib.snd_mixer_selem_set_capture_volume_all(elem, lo + (hi - lo) * CAPTURE_LEVEL // 100)
            if self.lib.snd_mixer_selem_has_capture_switch(elem):
                self.lib.snd_mixer_selem_set_capture_switch_all(elem, 1)


class Sound:
    """The level as the page sees it. mixer: a function that opens a Mixer (tests give a fake)."""

    def __init__(self, mixer=Mixer, path=None):
        self.mixer = mixer
        self.path = path
        self.level = load_level(path)
        self.chosen = False     # the person set a level since this service started

    def _with(self, work):
        try:
            m = self.mixer()
        except AlsaError:
            return None
        try:
            name, elem = m.main()
            if not elem:
                return None
            return work(m, name, elem)
        finally:
            m.close()

    def apply(self, fresh=False):
        """Sets the stored level on the card (fresh: also the other controls and the microphone). True when a card
        took it."""
        if fresh and not self.chosen:
            self.level = load_level(self.path)      # TC_DATA may have been mounted after this service started
        def work(m, name, elem):
            if fresh:
                m.open_up(name)
            m.set_level(elem, self.level)
            return True
        return bool(self._with(work))

    def get(self):
        """{"available", "level"}: the level the card has now (another program may have changed it)."""
        level = self._with(lambda m, name, elem: m.get_level(elem, self.level))
        return {'available': level is not None, 'level': self.level if level is None else level}

    def set(self, level):
        level = clamp(level)
        if level is None:
            return {'available': False, 'level': self.level, 'error': 'bad-level'}
        self.level = level
        self.chosen = True
        try:
            save_level(level, self.path)
        except OSError:
            pass            # the level still applies until the next start
        took = self.apply()
        return {'available': took, 'level': level}

    def answer(self, request):
        """One request from the consent helper: {"get": true} or {"set": N}."""
        if not isinstance(request, dict):
            return {'ok': False, 'error': 'bad-request'}
        if 'set' in request:
            return dict(self.set(request.get('set')), ok=True)
        return dict(self.get(), ok=True)


def watch(sound, every=5.0, sleep=time.sleep, cards=cards_seen, rounds=None):
    """Sets the level again whenever the set of sound cards changes (also the first time a card appears)."""
    seen = None
    n = 0
    while rounds is None or n < rounds:
        now = cards()
        if now != seen:
            if not now or sound.apply(fresh=True):
                seen = now
        n += 1
        sleep(every)
