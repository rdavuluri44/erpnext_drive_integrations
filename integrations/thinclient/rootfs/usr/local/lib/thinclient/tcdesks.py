"""The desks of a multi-desk PC (P281) and their PC: what a desk takes from its host over its channel.

Each desk enrols by itself, as any thin client does: its own one-time approval code on its own monitor until an
administrator approves it, then its saved state at every later start. The desks' keys service of P295 (a PC got
single-use keys for its desks from a service on the private-network server, which needed a Headscale API key with
full control kept on the server) was removed completely (owner, 19 December 2026: "i wanted that undone completely at
the server level and at the client level", "go, remove it completely").

What a desk still takes from its host, over the channel (thinclient-desk run on the desk, thinclient-host on the PC):
  1. A Universal Client's desk takes the PC's enrolment ({"enrol": "want"}; P295), so it shows no first-start page:
     the PC's company and server are the desk's. It then enrols with its own approval code.
  2. Its node name (owner, 19 December 2026, "go A"): a desk is named <PC's node name>-d<N>, so an administrator sees
     which PC it belongs to. thinclient-tailnet in the desk leaves PCNAME_WANTED, the channel sends
     {"pcname": "want"}, the host answers with the name its own thinclient-tailnet wrote (tchost.PC_NAME_FILE) or
     "none"; the desk waits for it at most PCNAME_WAIT seconds. ~~then takes its own name~~ (replaced 25 December
     2026, P394: a session's device is the node's name and never one made from a network card): without its PC's name
     the desk does not join yet and asks again at the join's next try (30 seconds later).

No screen text here. Written with AI assistance (Claude Code).
"""
import base64
import json
import os
import re

import tchost

RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
ENROL_WANTED = os.path.join(RUN, 'desk-enrol-wanted')    # thinclient-enrol in a desk: it has no company yet
ENROL_FILE = os.path.join(RUN, 'desk-enrol.json')         # the PC's enrolment, from the host
PCNAME_WANTED = os.path.join(RUN, 'desk-pcname-wanted')  # thinclient-tailnet in a desk: it waits for the PC's name
PCNAME_FILE = os.path.join(RUN, 'desk-pcname.json')       # the PC's node name, from the host ({"name": ...} or {})
# seconds a desk waits for its PC's name at each try (owner, 19 December 2026); P394: it never joins under its own
PCNAME_WAIT = 30
ENROL_BASES = (os.environ.get('THINCLIENT_VAULT', '/run/thinclient-vault'),
               os.environ.get('THINCLIENT_DATA', '/run/thinclient-data'), os.path.join(RUN, 'memory'))
ENROL_FOLDER = 'enrolment'          # tcenrol.FOLDER, read here without importing the enrolment's checks
NAME = re.compile(r'^[a-z][a-z0-9-]{0,62}$')
SOURCES = ('approved', 'migrated', 'host')


# ---------- the host: what it passes to its desks ----------

def host_enrolment(bases=ENROL_BASES):
    """The PC's own enrolment as kept by thinclient-enrol (the bundle, its signature, the code, the server, where it
    came from), for its desks; None when the PC has none (an image built for one company) or it is too big."""
    for base in bases:
        folder = os.path.join(base, ENROL_FOLDER)
        try:
            with open(os.path.join(folder, 'enrol.json'), 'rb') as handle:
                bundle = handle.read(96 * 1024 + 1)
            with open(os.path.join(folder, 'enrolment.json'), encoding='utf-8') as handle:
                info = json.load(handle)
        except (OSError, ValueError):
            continue
        try:
            with open(os.path.join(folder, 'enrol.json.sig'), 'rb') as handle:
                signature = handle.read(64 * 1024 + 1)
        except OSError:
            signature = b''
        if not isinstance(info, dict) or len(bundle) > 96 * 1024:
            return None
        out = {'bundle': base64.b64encode(bundle).decode('ascii'),
               'signature': base64.b64encode(signature).decode('ascii'),
               'code': str(info.get('code') or ''), 'server': str(info.get('server') or ''),
               'source': str(info.get('source') or '')}
        if len(tchost.agent_message('enrol', out)) > tchost.AGENT_LINE_MAX:
            return None
        return out
    return None


def pc_name(path=None):
    """The PC's own private-network node name as its thinclient-tailnet wrote it after joining, or '' (not joined yet,
    or not a valid name)."""
    try:
        with open(path or tchost.PC_NAME_FILE, encoding='utf-8') as handle:
            name = handle.read(200).strip()
    except OSError:
        return ''
    return name if NAME.match(name) and len(name) <= 60 else ''


def desk_name(pc, desk):
    """Desk N's node name after its PC: <PC's node name>-d<N>, or '' when the PC's name is not a valid one."""
    name = f'{pc}-d{int(desk)}' if pc else ''
    return name if NAME.match(name) else ''


# ---------- the desk: what the host answered ----------

def _write(path, text, mode=0o600):
    os.makedirs(os.path.dirname(path), mode=0o755, exist_ok=True)
    fd = os.open(path + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(text)
    os.replace(path + '.new', path)


def _remove(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def wanted():
    """What the desk's own services wait for from the host: 'enrol', 'pcname'."""
    return [kind for kind, flag in (('enrol', ENROL_WANTED), ('pcname', PCNAME_WANTED)) if os.path.exists(flag)]


def answer(line):
    """The host's answer about the enrolment or the PC's name, (kind, value), or None. An enrolment {"enrol": {...}},
    {"enrol": "none"} when the PC has none; the PC's name {"pcname": "<name>"}, {"pcname": "none"} when it knows
    none."""
    try:
        msg = json.loads(line)
    except ValueError:
        return None
    if not isinstance(msg, dict) or len(msg) != 1:
        return None
    kind, value = next(iter(msg.items()))
    if kind == 'enrol' and value == 'none':
        return 'enrol', None
    if kind == 'enrol' and isinstance(value, dict) and set(value) == {'bundle', 'signature', 'code', 'server', 'source'} \
            and all(isinstance(v, str) for v in value.values()) and value['source'] in SOURCES:
        return 'enrol', value
    if kind == 'pcname' and value == 'none':
        return 'pcname', None
    if kind == 'pcname' and isinstance(value, str) and NAME.match(value) and len(value) <= 60:
        return 'pcname', value
    return None


def take(kind, value):
    """Keep the host's answer where the desk's services wait for it. Returns True when something was kept."""
    if kind == 'enrol' and os.path.exists(ENROL_WANTED):
        _write(ENROL_FILE, json.dumps(value if value is not None else {'none': True}) + '\n')
        _remove(ENROL_WANTED)
        return True
    if kind == 'pcname' and os.path.exists(PCNAME_WANTED):
        _write(PCNAME_FILE, json.dumps({'name': value} if value else {}) + '\n', 0o644)
        _remove(PCNAME_WANTED)
        return True
    return False


def pc_name_for_desk(desk, wait=PCNAME_WAIT, sleep=None, clock=None):
    """In desk VM N (thinclient-tailnet, before it joins): its node name after its PC, <PC's node name>-d<N>, asked of
    the host through the channel; '' when the host knows none or does not answer within `wait` seconds (P394: the desk
    then does not join yet). A name is kept for this start, so a restarted thinclient-tailnet asks no more; an answer
    without one is not kept, so the next try asks again."""
    import time
    sleep = sleep or time.sleep
    clock = clock or time.monotonic
    deadline = clock() + wait
    if not os.path.exists(PCNAME_FILE):
        _write(PCNAME_WANTED, '', 0o644)
        while not os.path.exists(PCNAME_FILE) and clock() < deadline:
            sleep(1)
        _remove(PCNAME_WANTED)
    name = kept_desk_name(desk)
    if not name:
        _remove(PCNAME_FILE)   # P394: "none" or no answer is asked again at the next try
    return name


def kept_desk_name(desk):
    """Desk N's node name from the PC's name its host gave at this start, without asking or waiting; '' when none."""
    try:
        with open(PCNAME_FILE, encoding='utf-8') as handle:
            got = json.load(handle)
    except (OSError, ValueError):
        return ''
    pc = got.get('name') if isinstance(got, dict) else ''
    return desk_name(pc, desk) if isinstance(pc, str) and NAME.match(pc) and len(pc) <= 60 else ''


def desk_number(line=None):
    value = tchost.cmdline_value(line if line is not None else tchost.cmdline(), 'tc_desk')
    return int(value) if value and value.isdigit() and 1 <= int(value) <= tchost.DESKS_LIMIT else 0
