"""Who may view this thin client's screen (P198; owner, 25 December 2026; integrations/desktop-client/CONTRACT.md,
section 15): the owner's list in the ERP, "Who may view screens for support", holds for thin clients too.

The support gate (thinclient-vnc-gate, root) asks the ERP about the one person who connects, before the person at the
thin client is asked and every 20 seconds while a view runs:

  POST https://<site>/api/method/erpnext_drive_integrations.private_network.support_viewers.may_view
  {machine_key, name, viewer, signature}

`signature` is this start's session key (section 14, made and kept by P394's tcproof) over five lines: `tc-support-v1`,
the site, the machine key, the node name and the viewer. A session's proof (`tc-session-v1`) is never a question here,
nor the other way round. Only the gate signs this: the browser and the page never reach it.

The rules here hold whatever the private network's policy lets through:
- A node with any tag (`tag:admin` included) or without a sign-in name names no person: refused, nobody is asked.
- Only `{"ok": true, "allowed": true}` lets the person at the thin client be asked. Every other answer, an HTTP status
  other than 200, a time-out (ASK_SECONDS) or an unreadable text closes the connection, and the person sees nothing.
- While a view runs (Watch): `allowed: false` or `not_known` ends it at once; it also ends when the last
  `allowed: true` is GRACE_SECONDS old, counted on a monotonic clock from when that question was sent.

The list is empty until the owner fills it, so nobody can view before that. Written with AI assistance (Claude).
"""
import json
import os
import re
import ssl
import threading
import time
import unicodedata
import urllib.error
import urllib.request

import tcwaiting

SUPPORT_LINE = 'tc-support-v1'
PATH = '/api/method/erpnext_drive_integrations.private_network.support_viewers.may_view'
DESK_URL = os.environ.get('THINCLIENT_DESK_URL_FILE', '/etc/thinclient/desk-url')
PROC = os.environ.get('THINCLIENT_PROC', '/proc')
ASK_SECONDS = 10          # one question waits at most this long, in all
EVERY_SECONDS = 20        # while a view runs, one question every 20 seconds (from one sending to the next)
GRACE_SECONDS = 50        # a view ends when the last yes is this old (from when its question was sent)
VIEWER_MAX = 140
# Control and invisible formatting characters (and what is never text: surrogates, line and paragraph separators): the
# same classes the ERP refuses, so a name the ERP would not read is never sent.
HIDDEN = ('Cc', 'Cf', 'Cs', 'Zl', 'Zp')
MACHINE_KEY = re.compile(r'^[0-9a-f]{32}$')
CODES = ('bad_request', 'not_known', 'bad_proof', 'too_many', 'not_available')
ALLOWED, REFUSED, NO_KEY, NONE = 'allowed', 'refused', 'no key', 'none'
ENDS_AT_ONCE = (REFUSED, 'not_known')   # section 15: these end a running view at once
# The log words of section 15 (`answer` in support-log.jsonl and the journal); no screen shows them.
TAGGED, NO_PERSON = 'refused: tagged device', 'refused: no person'
NOT_LISTED, NO_ANSWER = 'not on the list', 'no answer from the ERP'


# ---------- who asks ----------

def viewer_ok(viewer):
    """A sign-in name the gate may send: 1 to 140 characters, none of them a control or invisible formatting one."""
    return (isinstance(viewer, str) and 0 < len(viewer) <= VIEWER_MAX
            and not any(unicodedata.category(ch) in HIDDEN for ch in viewer))


def refusal(who):
    """The log word for a caller that names no person ('' when it names one): any tag, `tag:admin` included, counts
    before the name, because a tagged node's sign-in name is the control server's, not a person's."""
    if who.get('tags'):
        return TAGGED
    if not viewer_ok(who.get('user')):
        return NO_PERSON
    return ''


def ended_by(result):
    """Why a view ends after this answer: 'not on the list' for a no or `not_known`, 'no answer from the ERP' for the
    rest. Before the prompt, every answer but a yes refuses; the same two words tell which."""
    return NOT_LISTED if result in ENDS_AT_ONCE else NO_ANSWER


# ---------- the bytes ----------

def support_text(site, machine_key, name, viewer):
    """The signed bytes: five lines joined by a line feed, none at the end, UTF-8."""
    return '\n'.join((SUPPORT_LINE, site, machine_key, name, viewer)).encode('utf-8')


def read_answer(status, body):
    """'allowed', 'refused', one of CODES, or 'none' (no usable answer)."""
    if status != 200:
        return NONE
    try:
        got = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, AttributeError):
        return NONE
    message = got.get('message') if isinstance(got, dict) else None
    if not isinstance(message, dict):
        return NONE
    if message.get('ok') is True and isinstance(message.get('allowed'), bool):
        return ALLOWED if message['allowed'] else REFUSED
    if message.get('ok') is False and message.get('code') in CODES:
        return message['code']
    return NONE


# ---------- what the key was kept under ----------

def tailscaled_state(proc=None):
    """tailscaled's state file, from its own command line (`--state=`, as thinclient-tailnet started it: in the vault,
    on the data partition or in memory); '' when it is not running."""
    proc = proc or PROC
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return ''
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as handle:
                argv = handle.read().split(b'\0')
        except OSError:
            continue
        if not argv or os.path.basename(argv[0]) != b'tailscaled':
            continue
        for arg in argv[1:]:
            if arg.startswith(b'--state='):
                return arg[len(b'--state='):].decode('utf-8', 'replace')
    return ''


def machine_key(proc=None):
    """The machine key the session key was kept under: the same 32 hex digits the thin client gives tpm.prove and
    waiting.announce (tcwaiting.machine_key_fingerprint of tailscaled's state file); '' when it cannot be read."""
    path = tailscaled_state(proc)
    return tcwaiting.machine_key_fingerprint(path) if path else ''


def desk_url(path=None):
    try:
        with open(path or DESK_URL, encoding='utf-8') as handle:
            return handle.read().strip()
    except OSError:
        return ''


def session_proof():
    """P394's module (CONTRACT.md section 14): the site, the node's name and this start's session key, all from one
    place. None until that part is in the image: then no question can be signed and nobody can view."""
    try:
        import tcproof
    except ImportError:
        return None
    return tcproof


# ---------- the question ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is no answer (section 15: another HTTP status is no usable answer)."""

    def redirect_request(self, *args, **kwargs):
        return None


def post(url, body, timeout):
    """(status, body) of one POST, JSON, no cookie, the normal TLS check, no redirect."""
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    request = urllib.request.Request(url, data=body, method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with opener.open(request, timeout=timeout) as response:
            return response.status, response.read(65536)
    except urllib.error.HTTPError as error:
        return error.code, b''


def within(fn, seconds):
    """fn() if it returns within `seconds` in all (connect, TLS, sending and reading together), else None."""
    box = {}

    def run():
        try:
            box['value'] = fn()
        except Exception:   # noqa: BLE001 any failure of one question is no answer
            box['value'] = None
    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(seconds)
    return None if worker.is_alive() else box.get('value')


class Asker:
    """One question to the ERP about one viewer: 'allowed', 'refused', one of CODES, 'no key' (this thin client cannot
    sign: no session key counts yet, or P394's part is missing) or 'none' (no usable answer in time)."""

    def __init__(self, proof=None, machine_key_fn=machine_key, desk_url_fn=desk_url, post_fn=post,
                 seconds=ASK_SECONDS):
        self.proof = proof if proof is not None else session_proof()
        self.machine_key, self.desk_url, self.post, self.seconds = machine_key_fn, desk_url_fn, post_fn, seconds

    def fields(self, viewer):
        """The four fields, or None when this thin client cannot sign the question."""
        if self.proof is None or not viewer_ok(viewer):
            return None
        site = self.proof.site(self.desk_url())
        key, name = self.machine_key(), self.proof.node_device()
        if not site or not MACHINE_KEY.fullmatch(key or '') or not name:
            return None
        try:
            signed = self.proof.sign_with_session_key(support_text(site, key, name, viewer))
        except (getattr(self.proof, 'Refused', OSError), OSError):
            return None
        signature = (signed or {}).get('signature') if isinstance(signed, dict) else None
        if not (isinstance(signature, str) and re.fullmatch(r'[0-9a-f]{128}', signature)):
            return None
        return site, {'machine_key': key, 'name': name, 'viewer': viewer, 'signature': signature}

    def __call__(self, viewer):
        got = self.fields(viewer)
        if got is None:
            return NO_KEY
        site, fields = got
        body = json.dumps(fields).encode('utf-8')
        answer = within(lambda: self.post(site + PATH, body, self.seconds), self.seconds)
        if not answer:
            return NONE
        return read_answer(*answer)


# ---------- while a view runs ----------

class Watch:
    """The first question before the prompt, then one every EVERY_SECONDS beside the copying of the picture, never
    blocking it (its own thread). `reason()` says why the view must end now, or ''. The asking goes on while the
    person's prompt is open, so the last yes is fresh when the view starts."""

    def __init__(self, ask, every=EVERY_SECONDS, grace=GRACE_SECONDS, clock=time.monotonic):
        self.ask, self.every, self.grace, self.clock = ask, every, grace, clock
        self.lock = threading.Lock()
        self.last_yes = None      # when the question of the last `allowed: true` was sent (monotonic)
        self.over = ''
        self.last = ''            # the last answer, for the log
        self.stopped = threading.Event()
        self.thread = None

    def question(self):
        sent = self.clock()
        got = self.ask()
        with self.lock:
            self.last = got
            if got == ALLOWED:
                self.last_yes = sent if self.last_yes is None else max(self.last_yes, sent)
            elif got in ENDS_AT_ONCE and not self.over:
                self.over = NOT_LISTED
        return got, sent

    def start(self, first_sent):
        def run():
            following = first_sent + self.every
            while not self.stopped.wait(max(0.0, following - self.clock())):
                _got, sent = self.question()
                if self.over:
                    return
                following = sent + self.every
        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()

    def reason(self):
        """'not on the list', 'no answer from the ERP' (the last yes is GRACE_SECONDS old), or ''."""
        with self.lock:
            if self.over:
                return self.over
            if self.last_yes is None or self.clock() - self.last_yes >= self.grace:
                return NO_ANSWER
            return ''

    def stop(self):
        self.stopped.set()
