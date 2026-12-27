"""The thin client's side of "Get help" with the ERP (P198, P347; owner, 26 December 2026;
integrations/desktop-client/CONTRACT.md, section 17, on the road of section 15).

A helper (a manager above the person, or an administrator) sees the person's screen inside their own Desk, through
our relay. The Desk only names the view's id; the support gate (thinclient-vnc-gate, root) believes no page and asks
the ERP itself, over the private network, signed with this start's session key (section 14, made and kept by P394's
tcproof; `tcproof.sign_with_session_key`). Without that key: no view.

  POST https://<site>/api/method/erpnext_drive_integrations.support_help.device_api.view
  {machine_key, name, view, signature}
      signed: five lines joined by a line feed, none at the end: tc-support-view-v1, the site, machine_key, name, view
      message: {ok: true, allowed, state, helper, kind, until, seconds, attempt, relay, challenge} or {ok: false, code}

  POST https://<site>/api/method/erpnext_drive_integrations.support_help.device_api.answer
  {machine_key, name, view, challenge, answer, signature}
      signed: seven lines: tc-support-answer-v1, the site, machine_key, name, view, challenge, answer
      answer: allow, decline, no_answer or ended:<reason>
      message: {ok: true} or {ok: false, code} (a used or old challenge is bad_proof)

Same site, the normal TLS check, no cookie, no redirect followed, 10 seconds in all (section 15's road). The codes are
section 15's: bad_request, not_known, bad_proof, too_many, not_available. Another HTTP status, a time-out or an
unreadable text is no usable answer. Exact forms (section 17): the view's id is 32 lower-case hex, a challenge 64;
`until` is seconds since 1970 (0 before the Allow) and `seconds` the time left, and the view ends at the earlier of
`seconds` and the gate's own 60 minutes. After `no_answer` the helper may ask again with the same id.

The attempt (owner, 27 December 2026, "no, in this build only"; it replaces the one-time secret and its
`secret_sha256`, which is no longer read): `attempt` is a whole number, 1 to 9999, while `allowed` is true, and 0 with
`allowed: false`. The ERP raises it whenever a helper takes the request or asks again (also when a helper drops it and
another takes it), so the gate only ever compares it for "the same as when the person was asked". `allowed: true`
without a usable attempt (missing, 0, text, a boolean, over 9999) means no view (section 17): result 'no attempt',
which ends a view at once, like `allowed: false`, and before the question lets nobody be asked. The relay's first line is
`support-v1 <view> <attempt>\n`, the attempt in decimal without a leading zero (`relay_line` reads it; the forms
are kept in this one place so they are easy to adjust).

The relay's name (contract section 17, after the Windows client's security review, 27 December 2026): `relay` is the
relay's own full name on the private network, lower case, no dot at the end. The gate takes a connection only from the
node the network itself gives this name (`tailscale whois`, `Node.Name`, compared by `node_name`) and that has the tag,
so a stray node that was given the same tag cannot stand in for the relay. `allowed: true` without a usable `relay`
(`relay_ok`: lower-case labels of a-z, 0-9 and '-', 1 to 63 each, at least one dot, 1 to 253 characters, no dot at the
end) means no view, as a missing attempt does: result 'no relay'.

While the prompt is open and while a view runs (Watch), `view` is asked every 20 seconds: `allowed: false`,
`not_known` or `allowed: true` without a usable attempt or relay name ends the view at once; without a usable answer it ends when the last `allowed: true` is 50 seconds old,
counted on a monotonic clock from when that question was sent. The challenge of an answer is good once, for 60
seconds; `Watch.take_challenge` hands out only a fresh, unused one.

This replaces section 15's `may_view` and the owner's list of viewers (section 13), and with them the direct viewers:
a viewer's own device names no one here any more; the relay connects, and only for a view the ERP allowed.
Written with AI assistance (Claude).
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

import tcproof   # P394 (CONTRACT.md section 14): the site, the node's name and this start's session key
import tcwaiting

VIEW_LINE = 'tc-support-view-v1'
ANSWER_LINE = 'tc-support-answer-v1'
API = '/api/method/erpnext_drive_integrations.support_help.device_api.'
VIEW_PATH = API + 'view'
ANSWER_PATH = API + 'answer'
DESK_URL = os.environ.get('THINCLIENT_DESK_URL_FILE', '/etc/thinclient/desk-url')
PROC = os.environ.get('THINCLIENT_PROC', '/proc')
ASK_SECONDS = 10          # one question waits at most this long, in all
EVERY_SECONDS = 20        # one `view` every 20 seconds (from one sending to the next)
GRACE_SECONDS = 50        # a view ends when the last yes is this old (from when its question was sent)
CHALLENGE_SECONDS = 60    # the contract: a challenge is good once, for 60 seconds
CHALLENGE_USE = 45        # used only while younger than this, so it still counts when it reaches the ERP
VIEW_MINUTES = 60         # the contract: a view lasts 60 minutes at most
HELPER_MAX = 140
# Control and invisible formatting characters (and what is never text: surrogates, line and paragraph separators):
# a helper name with one of them is never shown to the person.
HIDDEN = ('Cc', 'Cf', 'Cs', 'Zl', 'Zp')
MACHINE_KEY = re.compile(r'^[0-9a-f]{32}$')
# Section 17, "Exact forms": a view's id is 32 lower-case hex; a challenge is 64 lower-case hex.
VIEW_ID = re.compile(r'^[0-9a-f]{32}\Z')
CHALLENGE = re.compile(r'^[0-9a-f]{64}\Z')
# The attempt (owner, 27 December 2026): 1 to 9999; in the relay's first line in decimal, without a leading zero.
ATTEMPT_MIN, ATTEMPT_MAX = 1, 9999
ATTEMPT_TEXT = re.compile(r'^[1-9][0-9]{0,3}\Z')
RELAY_LINE = 'support-v1'   # the relay's first line: `support-v1 <view> <attempt>`
# The relay's full name on the private network: lower-case DNS labels, at least one dot, none at the end.
RELAY_LABEL = re.compile(r'^[a-z0-9-]{1,63}\Z')
RELAY_NAME_MAX = 253
CODES = ('bad_request', 'not_known', 'bad_proof', 'too_many', 'not_available')
# The ERP's reasons a view ends (section 17); the device sends `ended:<reason>` with one of them.
REASONS = ('cancelled', 'declined', 'no_answer', 'ended_person', 'ended_helper', 'lost', 'time_limit', 'not_allowed',
           'cover_failed', 'signed_out')
ANSWERS = ('allow', 'decline', 'no_answer')
ALLOWED, REFUSED, NO_KEY, NONE, OK = 'allowed', 'refused', 'no key', 'none', 'ok'
NO_ATTEMPT = 'no attempt'   # `allowed: true` without a usable attempt: no view (section 17; owner, 27 December 2026)
NO_RELAY = 'no relay'       # `allowed: true` without a usable relay name: no view (section 17, 27 December 2026)
ENDS_AT_ONCE = (REFUSED, 'not_known', NO_ATTEMPT, NO_RELAY)   # these end a view at once
# Why a view ends, in the gate's log (`answer` in support-log.jsonl and the journal); no screen shows them.
NOT_ALLOWED, NO_ANSWER = 'not allowed', 'no answer from the ERP'


# ---------- what may be sent ----------

def helper_ok(helper):
    """A helper name the person may be shown: 1 to 140 characters, none of them a control or invisible one."""
    return (isinstance(helper, str) and 0 < len(helper) <= HELPER_MAX
            and not any(unicodedata.category(ch) in HIDDEN for ch in helper))


def view_ok(view):
    return isinstance(view, str) and bool(VIEW_ID.fullmatch(view))


def attempt_ok(attempt):
    """A usable attempt from the ERP: a whole number, 1 to 9999; never a boolean (Python's bool is an int)."""
    return isinstance(attempt, int) and not isinstance(attempt, bool) and ATTEMPT_MIN <= attempt <= ATTEMPT_MAX


def relay_ok(name):
    """A usable relay name from the ERP: lower-case labels of a-z, 0-9 and '-' (1 to 63 each), at least one dot, 1 to
    253 characters, no dot at the end."""
    if not isinstance(name, str) or not 0 < len(name) <= RELAY_NAME_MAX or '.' not in name:
        return False
    return all(RELAY_LABEL.fullmatch(label) for label in name.split('.'))


def node_name(name):
    """A node's name as the private network gives it (`whois`, `Node.Name`, "name.domain."), made comparable with the
    ERP's `relay`: lower case, one dot at the end taken off; '' when there is none."""
    if not isinstance(name, str):
        return ''
    name = name.lower()
    return name[:-1] if name.endswith('.') else name


def relay_line(line):
    """The relay's first line (without its line feed), `support-v1 <view> <attempt>`: (view, attempt), or None when it
    is not exactly that form (a view's id of 32 lower-case hex, an attempt 1 to 9999 in decimal, no leading zero)."""
    parts = line.split(' ') if isinstance(line, str) else []
    if len(parts) != 3 or parts[0] != RELAY_LINE or not view_ok(parts[1]) or not ATTEMPT_TEXT.fullmatch(parts[2]):
        return None
    return parts[1], int(parts[2])


def answer_ok(answer):
    if answer in ANSWERS:
        return True
    return isinstance(answer, str) and answer.startswith('ended:') and answer[len('ended:'):] in REASONS


def erp_reason(result):
    """The ERP's reason for a view that ends after this answer: `not_allowed` for a no or `not_known`, `lost` for
    the rest (no usable answer)."""
    return 'not_allowed' if result in ENDS_AT_ONCE else 'lost'


def log_reason(result):
    return NOT_ALLOWED if result in ENDS_AT_ONCE else NO_ANSWER


# ---------- the bytes ----------

def view_text(site, machine_key, name, view):
    """The signed bytes of `view`: five lines joined by a line feed, none at the end, UTF-8."""
    return '\n'.join((VIEW_LINE, site, machine_key, name, view)).encode('utf-8')


def answer_text(site, machine_key, name, view, challenge, answer):
    """The signed bytes of `answer`: seven lines joined by a line feed, none at the end, UTF-8."""
    return '\n'.join((ANSWER_LINE, site, machine_key, name, view, challenge, answer)).encode('utf-8')


def _message(status, body):
    if status != 200:
        return None
    try:
        got = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, ValueError, AttributeError):
        return None
    message = got.get('message') if isinstance(got, dict) else None
    return message if isinstance(message, dict) else None


def empty_view(result):
    return {'result': result, 'state': '', 'helper': '', 'kind': '', 'until': None, 'seconds': None,
            'answer_seconds': None, 'attempt': 0, 'relay': '', 'challenge': ''}


def read_view(status, body):
    """The answer of `view`: {'result': 'allowed' | 'refused' | 'no attempt' | 'no relay' | one of CODES | 'none',
    'state', 'helper', 'kind', 'relay',
    'until', 'seconds', 'answer_seconds', 'attempt', 'challenge'}. A field that cannot be read is empty ('', None or
    0); the gate decides what it needs (a helper name before the prompt, a challenge before an answer). `allowed: true`
    without a usable attempt is 'no attempt', without a usable relay name 'no relay': section 17 says there is no view
    then, so either ends one at once."""
    message = _message(status, body)
    if message is None:
        return empty_view(NONE)
    if message.get('ok') is False and message.get('code') in CODES:
        return empty_view(message['code'])
    if message.get('ok') is not True or not isinstance(message.get('allowed'), bool):
        return empty_view(NONE)
    if message['allowed'] and not attempt_ok(message.get('attempt')):
        return empty_view(NO_ATTEMPT)
    if message['allowed'] and not relay_ok(message.get('relay')):
        return empty_view(NO_RELAY)
    out = empty_view(ALLOWED if message['allowed'] else REFUSED)
    out['attempt'] = message['attempt'] if message['allowed'] else 0   # with `allowed: false` the ERP sends 0
    out['relay'] = message['relay'] if message['allowed'] else ''
    for key in ('state', 'kind'):
        value = message.get(key)
        out[key] = value if isinstance(value, str) and re.fullmatch(r'[a-z_]{1,32}', value) else ''
    out['helper'] = message['helper'] if helper_ok(message.get('helper')) else ''
    challenge = message.get('challenge')
    out['challenge'] = challenge if isinstance(challenge, str) and CHALLENGE.fullmatch(challenge) else ''
    # `until`: seconds since 1970, 0 before the Allow; `seconds`: the time left, for a device whose clock is wrong
    # (section 17, "Exact forms"). Only `seconds` is used: counted on the monotonic clock from when its question was sent.
    # `answer_seconds`: the ERP's time for the question (its setting support_help_answer_seconds); the gate checks its range.
    for key in ('until', 'seconds', 'answer_seconds'):
        value = message.get(key)
        out[key] = value if isinstance(value, (int, float)) and not isinstance(value, bool) and value >= 0 else None
    return out


def read_reply(status, body):
    """The answer of `answer`: 'ok', one of CODES, or 'none'."""
    message = _message(status, body)
    if message is None:
        return NONE
    if message.get('ok') is True:
        return OK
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


# ---------- the questions ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is no answer (another HTTP status is no usable answer)."""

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
    """The two questions to the ERP about one view. `view(id)` gives read_view's dict ('no key' as its result when
    this thin client cannot sign: the session key is not made or does not count, tcproof's `no-key`);
    `answer(id, challenge, answer)` gives 'ok', one of CODES, 'no key' or 'none'."""

    def __init__(self, proof=tcproof, machine_key_fn=machine_key, desk_url_fn=desk_url, post_fn=post,
                 seconds=ASK_SECONDS):
        self.proof = proof
        self.machine_key, self.desk_url, self.post, self.seconds = machine_key_fn, desk_url_fn, post_fn, seconds

    def _who(self):
        site = self.proof.site(self.desk_url())
        key, name = self.machine_key(), self.proof.node_device()
        if not site or not MACHINE_KEY.fullmatch(key or '') or not name:
            return None
        return site, key, name

    def _sign(self, data):
        try:
            signed = self.proof.sign_with_session_key(data)
        except (self.proof.Refused, OSError):
            return None
        signature = (signed or {}).get('signature') if isinstance(signed, dict) else None
        return signature if isinstance(signature, str) and re.fullmatch(r'[0-9a-f]{128}', signature) else None

    def view_fields(self, view):
        """(site, the four fields), or None when this thin client cannot sign the question."""
        who = self._who() if view_ok(view) else None
        if who is None:
            return None
        site, key, name = who
        signature = self._sign(view_text(site, key, name, view))
        if signature is None:
            return None
        return site, {'machine_key': key, 'name': name, 'view': view, 'signature': signature}

    def answer_fields(self, view, challenge, answer):
        """(site, the six fields), or None when this thin client cannot sign the answer."""
        if not (view_ok(view) and isinstance(challenge, str) and CHALLENGE.fullmatch(challenge) and answer_ok(answer)):
            return None
        who = self._who()
        if who is None:
            return None
        site, key, name = who
        signature = self._sign(answer_text(site, key, name, view, challenge, answer))
        if signature is None:
            return None
        return site, {'machine_key': key, 'name': name, 'view': view, 'challenge': challenge, 'answer': answer,
                      'signature': signature}

    def _call(self, site, path, fields):
        body = json.dumps(fields).encode('utf-8')
        return within(lambda: self.post(site + path, body, self.seconds), self.seconds)

    def view(self, view):
        got = self.view_fields(view)
        if got is None:
            return empty_view(NO_KEY)
        answer = self._call(got[0], VIEW_PATH, got[1])
        return read_view(*answer) if answer else empty_view(NONE)

    def answer(self, view, challenge, answer):
        got = self.answer_fields(view, challenge, answer)
        if got is None:
            return NO_KEY
        reply = self._call(got[0], ANSWER_PATH, got[1])
        return read_reply(*reply) if reply else NONE


# ---------- while the prompt is open and a view runs ----------

class Watch:
    """The first `view` before the prompt, then one every EVERY_SECONDS on its own thread, beside the copying of the
    picture and never blocking it. `reason()` says why the view must end now ('not allowed', 'no answer from the ERP')
    or ''. `last` is the newest answer (read_view's dict); `take_challenge()` hands out its challenge once, while it is
    fresh. `on_answer(view)` is called after each answer (the gate tells the Desk the state)."""

    def __init__(self, ask, every=EVERY_SECONDS, grace=GRACE_SECONDS, clock=time.monotonic, on_answer=None):
        self.ask, self.every, self.grace, self.clock = ask, every, grace, clock
        self.on_answer = on_answer
        self.lock = threading.Lock()
        self.last_yes = None      # when the question of the last `allowed: true` was sent (monotonic)
        self.over = ''
        self.last = empty_view(NONE)
        self.result = ''          # the last answer's result, for the log
        self.attempt = 0          # the newest attempt the ERP gave with `allowed: true`
        self.relay = ''           # the newest relay name the ERP gave with `allowed: true`
        self.helper = ''          # the newest helper name the ERP gave
        self.challenge = ('', 0.0, True)   # (challenge, when its question was sent, used)
        self.ends_at = None       # the ERP's end of the view after the Allow (`seconds` from when its question was sent)
        self.stopped = threading.Event()
        self.thread = None

    def question(self):
        sent = self.clock()
        got = self.ask()
        if not isinstance(got, dict):
            got = empty_view(NONE)
        with self.lock:
            self.last, self.result = got, got.get('result', NONE)
            if self.result == ALLOWED:
                self.last_yes = sent if self.last_yes is None else max(self.last_yes, sent)
                if attempt_ok(got.get('attempt')):
                    self.attempt = got['attempt']
                if relay_ok(got.get('relay')):
                    self.relay = got['relay']
                if got.get('helper'):
                    self.helper = got['helper']
                if got.get('until') and got.get('seconds') is not None:   # after the Allow: until > 0
                    self.ends_at = sent + got['seconds']
            elif self.result in ENDS_AT_ONCE and not self.over:
                self.over = NOT_ALLOWED
            if got.get('challenge'):
                self.challenge = (got['challenge'], sent, False)
        if self.on_answer is not None:
            try:
                self.on_answer(got)
            except Exception:   # noqa: BLE001 telling the Desk never stops the asking
                pass
        return got, sent

    def take_challenge(self):
        """The newest challenge, once, while it is younger than CHALLENGE_USE seconds; '' otherwise."""
        with self.lock:
            challenge, sent, used = self.challenge
            if used or not challenge or self.clock() - sent >= CHALLENGE_USE:
                return ''
            self.challenge = (challenge, sent, True)
            return challenge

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
        """'not allowed', 'no answer from the ERP' (the last yes is GRACE_SECONDS old), or ''."""
        with self.lock:
            if self.over:
                return self.over
            if self.last_yes is None or self.clock() - self.last_yes >= self.grace:
                return NO_ANSWER
            return ''

    def stop(self):
        self.stopped.set()
