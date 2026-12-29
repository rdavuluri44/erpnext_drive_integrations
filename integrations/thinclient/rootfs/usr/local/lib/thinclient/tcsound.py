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

One sound card for every program at once (28 December 2026; /etc/alsa/conf.d/60-thinclient-shared.conf): ALSA's
"default" is shared (dmix for playing, dsnoop for recording), so the Desk, its lock window, a call and the Web window
play at the same time. This service adds the part that changes while the PC runs:
  - the microphone: on a laptop whose sound goes through Intel's audio DSP (SOF) the built-in microphones are a
    recording device of their own ("DMIC", usually device 6), which "default" did not reach. While the card has one and
    no microphone is plugged into a jack (a headset), recording uses it; with a headset in, device 0 (the jack), as on
    every other card. Written to /run/thinclient-sound/asound.conf (/etc/asound.conf links to it), read by each program
    when it opens the sound; a call already running keeps the microphone it opened. Each user has a microphone memory
    of their own: while one user records, another user's recording is refused on a card with one recording stream.
Personal (Guest) has no sound, as before: its unit opens no sound device (DevicePolicy=closed, the screen only), and
nothing here changes that (whether Guest gets sound is the owner's choice, open).

No package is added: ALSA's library (libasound.so.2) is already in the image (Chromium and QEMU need it); it is called
through ctypes. Written with AI assistance (Claude).
"""
import ctypes
import ctypes.util
import json
import os
import re
import time

DATA = os.environ.get('THINCLIENT_DATA', '/run/thinclient-data')
RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
SOCK = os.environ.get('THINCLIENT_SOUND_SOCK', '/run/thinclient/sound.sock')
CARDS = os.environ.get('THINCLIENT_ASOUND_CARDS', '/proc/asound/cards')
STATE_FILE = 'sound.json'
DEFAULT_LEVEL = 70          # the level until the person sets one on this PC (about -10 dB on a typical card)
MAIN = ('Master', 'PCM', 'Speaker', 'Headphone', 'Headset')   # the first one the card has is "the volume"
OTHERS = ('PCM', 'Speaker', 'Headphone', 'Front', 'Headset')   # turned on at 0 dB at a (re)start, if not the main one
# the microphone: switched on at a (re)start. Dmic0 (and "PGA10.0 10 Master" with SOF's older firmware): an SOF
# laptop's built-in microphones (alsa-ucm-conf, ucm2/Intel/sof-hda-dsp/HiFi.conf, CaptureMixerElem).
CAPTURE = ('Capture', 'Mic', 'Headset', 'Dmic0', 'PGA10.0 10 Master')
CAPTURE_LEVEL = 80

SOUND_RUN = os.environ.get('THINCLIENT_SOUND_RUN', '/run/thinclient-sound')   # every sandbox sees it (read only)
ASOUND_FILE = 'asound.conf'
PROC_ASOUND = os.environ.get('THINCLIENT_PROC_ASOUND', '/proc/asound')
CARD = 0                     # the card "default" uses (ALSA's defaults.pcm.card, as before)
MIC_IPC_KEY = 5678300        # 60-thinclient-shared.conf's thinclient_mic (dsnoop); one key per device and user
# A microphone in a jack (HDA codecs' jack controls, interface CARD): any of these "on" means record from device 0.
MIC_JACKS = ('Headset Mic Jack', 'Headphone Mic Jack', 'Mic Jack', 'Front Mic Jack', 'Rear Mic Jack')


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


def dmic_device(card=CARD, proc=None):
    """The card's built-in digital microphones' recording device (SOF's "DMIC Raw", usually 6), or None. Read from the
    kernel's list of the card's devices (/proc/asound/cardN/pcmXc/info: their id and name)."""
    base = os.path.join(proc or PROC_ASOUND, f'card{card}')
    try:
        names = os.listdir(base)
    except OSError:
        return None
    found = []
    for name in names:
        m = re.fullmatch(r'pcm(\d+)c', name)
        if not m:
            continue
        try:
            with open(os.path.join(base, name, 'info'), encoding='utf-8', errors='replace') as handle:
                text = handle.read()
        except OSError:
            continue
        ident = ' '.join(line.split(':', 1)[1] for line in text.splitlines()
                         if line.split(':', 1)[0].strip() in ('id', 'name') and ':' in line)
        if 'dmic' in ident.lower():
            found.append(int(m.group(1)))
    return min(found) if found else None


def mic_device(dmic, plugged):
    """The device "default" records from: the built-in digital microphones while there are some and no microphone is
    in a jack; else device 0 (the jack, or the card's only microphone input)."""
    return dmic if dmic is not None and dmic != 0 and not plugged else 0


IPC_PROC = '/proc/sysvipc'
SPEAKER_IPC_KEYS = (5678293, 5678294)     # thinclient_speaker (dmix): its state and its second segment
MIC_IPC_SPAN = 70000                      # thinclient_mic: MIC_IPC_KEY plus each user's number and the device
IPC_RMID = 0


def sound_ipc_key(key):
    """A key of the shared sound's memory (60-thinclient-shared.conf and the microphone file)."""
    return key in SPEAKER_IPC_KEYS or MIC_IPC_KEY <= key < MIC_IPC_KEY + MIC_IPC_SPAN


def _ipc_table(path):
    try:
        with open(path, encoding='ascii', errors='replace') as handle:
            rows = handle.read().splitlines()[1:]
    except OSError:
        return []
    return [row.split() for row in rows if row.split()]


def ipc_orphans(proc=None):
    """The shared sound's memory nobody is attached to (left by a program that ended badly, or taken by a program that
    has no business there), and its semaphores without attached memory: [(kind, id, key)]. Memory a program is
    attached to is never in it."""
    proc = proc or IPC_PROC
    shm = [(int(r[0]), int(r[1]), int(r[6])) for r in _ipc_table(os.path.join(proc, 'shm')) if len(r) > 6]
    sem = [(int(r[0]), int(r[1])) for r in _ipc_table(os.path.join(proc, 'sem')) if len(r) > 1]
    attached = {key for key, _, nattch in shm if nattch > 0}
    return ([('shm', ident, key) for key, ident, nattch in shm if sound_ipc_key(key) and nattch == 0]
            + [('sem', ident, key) for key, ident in sem if sound_ipc_key(key) and key not in attached])


def _ipc_rmid(kind, ident):
    libc = ctypes.CDLL(ctypes.util.find_library('c') or 'libc.so.6', use_errno=True)
    done = libc.shmctl(ident, IPC_RMID, None) if kind == 'shm' else libc.semctl(ident, 0, IPC_RMID)
    if done != 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))


def clear_ipc_orphans(proc=None, remove=None, log=None):
    """At every kiosk start (thinclient-sound clear): the shared sound's memory nobody is attached to goes, so leftover
    sound state, or a microphone key taken by another program, cannot hold the Desk's microphone until a restart.
    Returns the number removed; an error is logged and the rest goes on."""
    remove = remove or _ipc_rmid
    log = log or (lambda text: None)
    gone = 0
    for kind, ident, key in ipc_orphans(proc):
        try:
            remove(kind, ident)
            gone += 1
            log(f'removed the unused shared sound {kind} {key}')
        except OSError as exc:
            log(f'the unused shared sound {kind} {key} stays: {exc.strerror or exc}')
    return gone


def asound_conf(device):
    """/run/thinclient-sound/asound.conf: device 0 is 60-thinclient-shared.conf's own choice (only a note); another
    device replaces thinclient_mic, the same dsnoop on that device (its own key: never the state of another device; and,
    as there, a microphone memory of each user's own)."""
    head = ('# Written by thinclient-sound (tcsound.asound_conf); /etc/asound.conf links here. The microphone "default"\n'
            '# records from; the rest is /etc/alsa/conf.d/60-thinclient-shared.conf.\n')
    if not device:
        return head + '# Device 0: the choice of 60-thinclient-shared.conf.\n'
    return (head + f'# Device {int(device)}: the built-in digital microphones (no microphone in a jack).\n'
            'pcm.!thinclient_mic {\n'
            '\ttype dsnoop\n'
            f'\tipc_key {MIC_IPC_KEY + int(device)}\n'
            '\tipc_key_add_uid yes\n'
            '\tipc_perm 0600\n'
            '\tslave {\n'
            f'\t\tpcm {{\n\t\t\ttype hw\n\t\t\tcard {CARD}\n\t\t\tdevice {int(device)}\n\t\t}}\n'
            '\t\trate 48000\n'
            '\t\tperiod_size 1024\n'
            '\t\tperiods 16\n'
            '\t}\n'
            '}\n')


def write_asound(text, folder=None):
    """Writes the file when it changed (programs read it at every open). True when it was written."""
    path = os.path.join(folder or SOUND_RUN, ASOUND_FILE)
    try:
        with open(path, encoding='utf-8') as handle:
            if handle.read() == text:
                return False
    except OSError:
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.new'
    with open(tmp, 'w', encoding='utf-8', newline='\n') as handle:
        handle.write(text)
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)
    return True


_CTL_LIB = []     # libasound with the control calls' types, loaded once (Share reads the jacks every 5 seconds)


def ctl_lib():
    """libasound.so.2 for the jack controls, loaded and typed the first time only. AlsaError without the library."""
    if _CTL_LIB:
        return _CTL_LIB[0]
    name = ctypes.util.find_library('asound') or 'libasound.so.2'
    try:
        lib = ctypes.CDLL(name)
    except OSError as exc:
        raise AlsaError('no ALSA library') from exc
    vp = ctypes.c_void_p
    for fname, args in (('snd_ctl_open', [ctypes.POINTER(vp), ctypes.c_char_p, ctypes.c_int]),
                        ('snd_ctl_close', [vp]), ('snd_ctl_elem_value_malloc', [ctypes.POINTER(vp)]),
                        ('snd_ctl_elem_value_free', [vp]), ('snd_ctl_elem_read', [vp, vp]),
                        ('snd_ctl_elem_value_get_boolean', [vp, ctypes.c_uint])):
        getattr(lib, fname).argtypes = args
        getattr(lib, fname).restype = ctypes.c_int
    lib.snd_ctl_elem_value_set_interface.argtypes = [vp, ctypes.c_int]
    lib.snd_ctl_elem_value_set_interface.restype = None
    lib.snd_ctl_elem_value_set_name.argtypes = [vp, ctypes.c_char_p]
    lib.snd_ctl_elem_value_set_name.restype = None
    _CTL_LIB.append(lib)
    return lib


class Jacks:
    """The card's jack controls (interface CARD), through libasound's control interface (the library loaded once,
    ctl_lib). Opened for one read."""

    def __init__(self, lib=None, card=CARD):
        lib = lib or ctl_lib()
        self.lib = lib
        self.handle = ctypes.c_void_p()
        if lib.snd_ctl_open(ctypes.byref(self.handle), f'hw:{card}'.encode(), 0) < 0:
            raise AlsaError('no sound card')

    def close(self):
        self.lib.snd_ctl_close(self.handle)

    def on(self, name):
        """True when the jack control exists and reports something plugged in."""
        value = ctypes.c_void_p()
        if self.lib.snd_ctl_elem_value_malloc(ctypes.byref(value)) < 0:
            return False
        try:
            self.lib.snd_ctl_elem_value_set_interface(value, 0)    # SND_CTL_ELEM_IFACE_CARD
            self.lib.snd_ctl_elem_value_set_name(value, name.encode())
            if self.lib.snd_ctl_elem_read(self.handle, value) < 0:
                return False
            return bool(self.lib.snd_ctl_elem_value_get_boolean(value, 0))
        finally:
            self.lib.snd_ctl_elem_value_free(value)


def mic_plugged(jacks=Jacks):
    """True when a microphone is in one of the card's jacks (a headset). False without a card or jack controls."""
    try:
        j = jacks()
    except AlsaError:
        return False
    try:
        return any(j.on(name) for name in MIC_JACKS)
    finally:
        j.close()


class Share:
    """What the shared sound needs while the PC runs (watch calls it every round): the microphone's file, written only
    when it changed. Nothing here stops the service or the watch: every error is tried again next round, and logged
    when it differs from the last round's (a lasting one once, not every 5 seconds)."""

    def __init__(self, folder=None, proc=None, jacks=Jacks, log=None):
        self.folder, self.proc, self.jacks = folder, proc, jacks
        self.log = log or (lambda text: None)
        self.mic = None
        self.error = None

    def __call__(self):
        try:
            dmic = dmic_device(proc=self.proc)
            mic = mic_device(dmic, mic_plugged(self.jacks) if dmic is not None else False)
            if mic != self.mic:
                write_asound(asound_conf(mic), self.folder)
                self.log(f'microphone: device {mic}' + (' (built-in digital microphones)' if mic else ''))
                self.mic = mic
            self.error = None
        except Exception as exc:     # never ends the thread: it also sets the level again when a card comes
            error = f'microphone file: {type(exc).__name__}'
            if error != self.error:
                self.log(error)
                self.error = error


def watch(sound, every=5.0, sleep=time.sleep, cards=cards_seen, rounds=None, share=None):
    """Sets the level again whenever the set of sound cards changes (also the first time a card appears); share (a
    Share) keeps the microphone's file up to date in the same rounds."""
    seen = None
    n = 0
    while rounds is None or n < rounds:
        now = cards()
        if now != seen:
            if not now or sound.apply(fresh=True):
                seen = now
        if share is not None:
            share()
        n += 1
        sleep(every)
