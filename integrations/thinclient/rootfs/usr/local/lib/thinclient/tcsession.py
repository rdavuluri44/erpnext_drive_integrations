"""The session log on the thin client (P236; owner, 13 December 2026: "a log should be kept how long a user spent on
private and work profiles").

One row per session, Work or Personal, in the company's ERP: who, which thin client, which profile, the start, the end
and how it ended. Never the sites visited, page titles or anything typed. The Desk (signed in as the person) asks the
ERP for a ticket for a session id this thin client made; from then on the thin client writes the session's events
itself (start, a beat every few minutes, end), each with that ticket, so a session that ends without the Desk (idle, a
restart, restricted hours, a short session) is still recorded under the right name. The ticket is the ERP's own signature: the thin
client never sees the person's sign-in.

Events wait in a queue until the ERP answers. The queue and the list of open sessions are kept on the stick's data
partition when there is one (in memory otherwise), so a cut connection loses nothing and a session open when the power
went is closed as "unknown" at the next start. Every event carries its session id: sending one twice changes nothing.

Used by thinclient-profile-ctl. Written with AI assistance (Claude).
"""
import contextlib
import json
import os
import re
import secrets
import tempfile
import time
import urllib.error
import urllib.request

RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
DATA = os.environ.get('THINCLIENT_DATA', '/run/thinclient-data')
API = '/api/method/erpnext_drive_integrations.thinclient_sessions.api.'
REASONS = ('sign-out', 'idle', 'restart', 'short-session', 'restricted-hours', 'unknown')
KINDS = ('start', 'beat', 'end')
PROFILES = ('work', 'personal')
SESSION_ID = re.compile(r'^[0-9a-f]{32}$')
DEVICE = re.compile(r'^[a-z][a-z0-9-]{0,62}$')
TICKET = re.compile(r'^v1\.[A-Za-z0-9_-]{1,4000}\.[A-Za-z0-9_-]{20,100}$')
QUEUE_MAX = 500             # events kept while the ERP does not answer (beats are folded: one per session)
BEAT_SECONDS = 300          # how often an open session says it is still there (the ERP's live view)
SEND_SECONDS = (15, 30, 60, 120, 300)   # the wait before the next try, growing while the ERP does not answer


def device_name(prefix='thinclient', sysfs='/sys/class/net', run=RUN):
    """This thin client's name, as the private network knows it: prefix-<last six hex digits of the first wired
    card's address> (thinclient-tailnet's hostname), with "-weak" for a PC with weak IDs."""
    weak = '-weak' if os.path.exists(os.path.join(run, 'weak-pc')) else ''
    try:
        for name in sorted(os.listdir(sysfs)):
            if name == 'lo' or name.startswith(('tailscale', 'wl')):
                continue
            with open(os.path.join(sysfs, name, 'address'), encoding='utf-8') as handle:
                mac = handle.read().strip().replace(':', '')
            if re.fullmatch(r'[0-9a-f]{12}', mac) and mac != '000000000000':
                return f'{prefix}-{mac[-6:]}{weak}'
    except OSError:
        pass
    return prefix + weak


def hostname_prefix(path='/etc/thinclient/tailnet.json'):
    try:
        with open(path, encoding='utf-8') as handle:
            prefix = json.load(handle).get('hostname_prefix') or 'thinclient'
        return prefix if DEVICE.match(prefix) else 'thinclient'
    except (OSError, ValueError, AttributeError):
        return 'thinclient'


def timezone(path='/etc/timezone'):
    """The thin client's own time zone (the build profile's timezone): the ERP reads restricted hours in it."""
    try:
        with open(path, encoding='utf-8') as handle:
            zone = handle.read().strip()
        return zone if re.fullmatch(r'[A-Za-z0-9_+/-]{1,64}', zone) else 'UTC'
    except OSError:
        return 'UTC'


def new_id():
    return secrets.token_hex(16)


def desk_origin(path='/etc/thinclient/desk-origin'):
    try:
        with open(path, encoding='utf-8') as handle:
            return handle.read().strip()
    except OSError:
        return ''


def state_dir(data=DATA, run=RUN):
    """Where the queue and the open sessions are kept: the data partition when it is mounted, else memory."""
    return os.path.join(data, 'sessions') if os.path.ismount(data) else os.path.join(run, 'sessions')


def _write_json(path, value):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix='.tmp-')
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        json.dump(value, handle)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _read_json(path, default):
    try:
        with open(path, encoding='utf-8') as handle:
            value = json.load(handle)
        return value if isinstance(value, type(default)) else default
    except (OSError, ValueError):
        return default


class Log:
    """The open sessions and the events waiting for the ERP. Only root uses it (thinclient-profile-ctl)."""

    def __init__(self, folder, clock=time.time):
        self.folder, self.clock = folder, clock
        self.open = _read_json(os.path.join(folder, 'open.json'), {})     # sid -> {ticket, profile, user, start, beat}
        self.queue = _read_json(os.path.join(folder, 'queue.json'), [])   # [{sid, ticket, kind, at, reason}]
        self.queue = [e for e in self.queue if isinstance(e, dict) and e.get('kind') in KINDS]
        self.stuck = False          # the last send stopped at an event the ERP did not take (it is tried again later)

    def save(self):
        _write_json(os.path.join(self.folder, 'open.json'), self.open)
        _write_json(os.path.join(self.folder, 'queue.json'), self.queue)

    def _add(self, sid, ticket, kind, at, reason=None):
        if kind == 'beat':          # one beat per session is enough: the newest
            self.queue = [e for e in self.queue if not (e['sid'] == sid and e['kind'] == 'beat')]
        if any(e['sid'] == sid and e['kind'] == kind for e in self.queue if kind != 'beat'):
            return                  # already waiting (an event is never queued twice)
        self.queue.append({'sid': sid, 'ticket': ticket, 'kind': kind, 'at': int(at), 'reason': reason})
        if len(self.queue) > QUEUE_MAX:     # the oldest beats go first; starts and ends are kept
            beats = [i for i, e in enumerate(self.queue) if e['kind'] == 'beat']
            if beats:
                del self.queue[beats[0]]
            else:
                del self.queue[0]

    def begin(self, sid, ticket, profile, user=''):
        now = int(self.clock())
        self.open[sid] = {'ticket': ticket, 'profile': profile, 'user': user, 'start': now, 'beat': now}
        self._add(sid, ticket, 'start', now)
        self.save()

    def beat(self, sid):
        entry = self.open.get(sid)
        if entry:
            entry['beat'] = int(self.clock())
            self._add(sid, entry['ticket'], 'beat', entry['beat'])
            self.save()

    def end(self, sid, reason, at=None):
        entry = self.open.pop(sid, None)
        if not entry:
            return False
        reason = reason if reason in REASONS else 'unknown'
        self._add(sid, entry['ticket'], 'end', int(self.clock()) if at is None else at, reason)
        self.save()
        return True

    def end_all(self, reason):
        return [sid for sid in list(self.open) if self.end(sid, reason)]

    def left_open(self):
        """At the service's start: sessions still open were not ended (the power went, a crash): each is closed as
        "unknown", at its last beat."""
        for sid, entry in list(self.open.items()):
            self.end(sid, 'unknown', at=entry.get('beat') or entry.get('start'))

    def current(self, profile=None):
        """The newest open session (of a profile), as (sid, entry), or (None, None)."""
        found = [(e['start'], sid, e) for sid, e in self.open.items() if profile in (None, e['profile'])]
        if not found:
            return None, None
        _start, sid, entry = max(found)
        return sid, entry

    def send(self, post, lock=None):
        """Send the waiting events in order, until one fails. post(event) returns 'ok', 'drop' (the ERP refused it for
        good: a forged or unknown ticket, a bad value) or 'retry'. Returns (sent, the answers' policies by sid);
        `stuck` says whether it stopped at an event the ERP did not take.

        lock: held while the queue is read or changed, and let go while post() waits for the ERP (the caller must not
        hold it, and must keep a second send from running at the same time). Events added meanwhile go to the queue's
        end and are sent in the same run."""
        guard = lock if lock is not None else contextlib.nullcontext()
        sent, policies = 0, {}
        self.stuck = False
        while True:
            with guard:
                if not self.queue:
                    break
                event = self.queue[0]
            outcome, policy = post(event)
            with guard:
                if outcome == 'retry':
                    self.stuck = True
                    break
                if self.queue and self.queue[0] is event:
                    self.queue.pop(0)
                sent += 1
                if outcome == 'ok' and isinstance(policy, dict):
                    policies[event['sid']] = policy
        if sent:
            with guard:
                self.save()
        return sent, policies


def post_event(origin, event, timeout=10, opener=None):
    """One event to the ERP. ('ok', policy), ('drop', None) or ('retry', None). No cookies; the ticket is the proof."""
    if not origin:
        return 'retry', None
    body = json.dumps({'ticket': event['ticket'], 'kind': event['kind'], 'at': event['at'],
                       **({'reason': event['reason']} if event.get('reason') else {})}).encode('utf-8')
    request = urllib.request.Request(origin + API + 'event', data=body, method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        # 400 and 403: refused for good (sending it again would be refused again); 429 and 5xx: later.
        return ('drop', None) if exc.code in (400, 403, 404, 409, 410, 417) else ('retry', None)
    except (OSError, ValueError):
        return 'retry', None
    message = data.get('message') if isinstance(data, dict) else None
    if isinstance(message, dict) and message.get('ok'):
        return 'ok', message.get('policy') if isinstance(message.get('policy'), dict) else {}
    return 'drop', None


def get_offer(origin, device, zone, timeout=8, opener=None, was=''):
    """Whether the company offers Personal on this thin client now (before anyone signs in). {'personal', 'until',
    'answered', 'ticket_proof'}; Personal is offered only on the ERP's word. 'answered' (single update, 13 December
    2026): the ERP answered, yes or no (an HTTP error, such as an ERP without this call, is an answer too); False only
    when it could not be reached, so the start page knows whether to wait for it. was (P394, CONTRACT.md section 14):
    the old name made from the network card when it differs from the node's name (`device`), so a site or hours set
    under the old name still count; not signed. 'ticket_proof' (P394): the ERP's switch, read by `proof_switch`, in an
    answer of the ERP's (missing = "off")."""
    if not origin:
        return {'personal': False, 'until': None, 'answered': True}
    from urllib.parse import urlencode
    query = {'device': device, 'tz': zone}
    if was and was != device and DEVICE.fullmatch(was):
        query['was'] = was
    url = origin + API + 'offer?' + urlencode(query)
    request = urllib.request.Request(url, headers={'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(4096).decode('utf-8') or '{}')
    except urllib.error.HTTPError:
        return {'personal': False, 'until': None, 'answered': True}
    except ValueError:
        return {'personal': False, 'until': None, 'answered': True}
    except OSError:
        return {'personal': False, 'until': None, 'answered': False}
    message = data.get('message') if isinstance(data, dict) else None
    if not isinstance(message, dict):
        return {'personal': False, 'until': None, 'answered': True}
    until = message.get('until')
    return {'personal': message.get('personal') is True, 'answered': True,
            'until': until if isinstance(until, int) and not isinstance(until, bool) else None,
            'ticket_proof': proof_switch(message)}


PROOF_SWITCH = ('off', 'on')


def proof_switch(message):
    """P394: the ERP's switch `thinclient_ticket_proof` as `offer` gives it ("ticket_proof": "on" | "off"; the ERP
    reports its "watch" as "off"; agreed 25 December 2026 with the server's side, to be written into CONTRACT.md
    section 14). Missing or anything else (an older ERP): "off". The one place that reads it."""
    got = message.get('ticket_proof') if isinstance(message, dict) else None
    return got if got in PROOF_SWITCH else 'off'
