"""Signing in on a computer with two characters from the phone app, the ERP's side (P422; docs/guides/phone-code-signin.md).

The phone proves its person at the sign-in service (integrations/authentik/phone-signin) for R, the SHA-256 of a number N it just
made, and sends N by Bluetooth. A logged-out PC of ours that hears N says so here (`heard`), proven with its own key, and opens a
field. The phone shows two characters; the person types them at the PC they mean (`typed`). Only then this side signs a note for that
PC's one browser, and the sign-in service signs that browser in. This side never sees N and can sign in nobody by itself.

* The phone's calls: `start`, `get`, `answer`, `refuse`, `sign_out`; only from the person's own key phone.
* The PC's calls: `offered`, `heard`, `typed`, `state`; nobody is signed in there. The first says only whether this way is on.
* On only while the owner's setting is on and the sign-in service said within `FRESH_SECONDS` that its rules for it stand
  (`standing`, asked every five minutes): the two can't disagree. The setting can't be switched on before that (`why_not_on`).

What is live is kept in the cache for some minutes, under one lock. In the database stand who, which PC, when, wrong tries and how it
ended (`Computer Sign-in`) and the wrong codes (`Computer Sign-in Wrong Code`): never the characters, N, a PC's secret or a note, and no
error is written down with its values. Written with AI assistance (Claude).
"""
import base64
import contextlib
import datetime
import functools
import hashlib
import hmac
import json
import math
import re
import secrets
import time
import urllib.parse

import frappe

from erpnext_drive_integrations.private_network import client_renewal
from erpnext_drive_integrations.private_network import thinclient_approval as rules

APPLICATION = 'phone-signin-commands'
LOG, WRONG = 'Computer Sign-in', 'Computer Sign-in Wrong Code'
LETTERS = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'      # no 0, O, 1, I, L
CODE_SECONDS = 15         # not a setting: the owner, 1 January 2027
LATE_SECONDS = 1          # a code typed in time may arrive this much later; nobody is shown it
TRIES = 3                 # wrong ones in all; each PC or desk has one
LIFE_SECONDS = 88         # the sign-in service keeps the proof for 90
KEPT_SECONDS = 900        # a start is remembered this long, so its number can't be used again
OUT_SECONDS = 120         # after "Sign out" a sign-in made before it opens nothing here
STRIKE_SECONDS = 95       # a strike is tried this long: afterwards the proof is too old anyway
STRIKE_TRIES = 10         # with an answer: a login that is on its way is there within seconds
FLOOD, UNPROVEN, OF_A_PC = 30000, 600, 600      # calls in a minute: all of an address; its unproven ones; one PC's or one window's
FRESH_SECONDS = 12 * 60   # the sign-in service's last yes
COUNT_DAYS = 30
SIGN_OUT_HOURS = 24
PCS = 60                  # for one start
LOCK, LOCK_SECONDS = 'p422-phone-signin', 5
CACHE = 'p422:'
STANDING = CACHE + 'standing'
JOB = 'erpnext_drive_integrations.private_network.phone_signin.strike_out'
ALERT = 'computer-sign-in-rules'
HEX64, HEX32, SIGNATURE = re.compile(r'[0-9a-f]{64}'), re.compile(r'[0-9a-f]{32}'), re.compile(r'[0-9a-f]{128}')
ENDS = {'signed_in': 'Signed in', 'unlocked': 'Unlocked', 'other_way': 'Another way', 'failed': 'Failed'}
GOOD = ('Signed in', 'Unlocked')
clock = time.time          # the tests set their own


class No(Exception):
    """A refusal with its code; `more` goes into the answer."""
    def __init__(self, code, **more):
        super().__init__(code)
        self.code, self.more = code, more


def _call(fn):
    """A refusal is an answer. An error says nothing of what was sent, here or in the error log: Frappe would write down every value."""
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        try:
            return {'ok': True, **(fn(*args, **kwargs) or {})}
        except No as no:
            return {'ok': False, 'code': no.code, **no.more}
        except frappe.RateLimitExceededError:
            raise
        except Exception as error:  # noqa: BLE001
            _failed(fn, error)
            return {'ok': False, 'code': 'not_available'}
    return inner


def _job(fn):
    """The same for what runs by the clock or in the background: a failed job's own log would hold every value too. A busy lock is no error; the
    next run does it."""
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except No:
            return None
        except Exception as error:  # noqa: BLE001
            _failed(fn, error)
            return None
    return inner


def _failed(fn, error):
    """Where it broke, without a value. Nothing may come out of here: that would be written down with every value."""
    try:
        frappe.db.rollback()
        at, last = error.__traceback__, None
        while at is not None:
            last, at = at, at.tb_next
        frappe.log_error(title='Computer sign-in by phone: a call failed',
                         message=f'{fn.__name__}: {type(error).__name__}, {last.tb_frame.f_code.co_filename.rsplit("/", 1)[-1]}:{last.tb_lineno}')
    except Exception:  # noqa: BLE001
        pass


def _limited(calls):
    """For each address and minute. All PCs behind a gate share its address, so this only stops a flood; the narrower limits count after
    the signature (`_count`). Without Frappe's limiter the calls are refused: they are open to anyone."""
    def over(fn):
        try:
            from frappe.rate_limiter import rate_limit
        except ImportError:
            return lambda *a, **k: {'ok': False, 'code': 'not_available'}
        return rate_limit(limit=calls, seconds=60, ip_based=True, user_based=False)(fn)
    return over


def _cached(key):
    """From Redis itself. Frappe answers a second look in one request from its own copy: what another request ended meanwhile, also while
    this one waited for the lock, would be as it was before, and a write that was lost would look done. Frappe also answers None while
    Redis is away: that is no "not there", so the PC is told to ask again."""
    value = frappe.cache.get_value(key, use_local_cache=False)
    if value is None:
        try:
            frappe.cache.ping()
        except Exception:  # noqa: BLE001
            raise No('not_available') from None
        value = frappe.cache.get_value(key, use_local_cache=False)          # it may have come back in between
    return value


def _count(kind, what, most):
    """One more call of this minute; too many are refused as Frappe's own limiter does (HTTP 429)."""
    key = f'{CACHE}calls:{kind}:{_hash(what)}:{int(clock() // 60)}'
    calls = int(_cached(key) or 0) + 1
    frappe.cache.set_value(key, calls, expires_in_sec=120)
    if calls > most:
        raise frappe.RateLimitExceededError


def _unproven(code):
    """Counted apart, so one sender behind a gate can't close this way for the PCs there."""
    _count('unproven', getattr(frappe.local, 'request_ip', None), UNPROVEN)
    raise No(code)


def _value(key):
    from erpnext_drive_integrations.custom_hr import app_settings
    return app_settings.value(key)


def _alert(*args, **kwargs):
    from erpnext_drive_integrations.custom_hr import app_settings
    app_settings.alert(*args, **kwargs)


def _hash(text):
    return hashlib.sha256(str(text).encode()).hexdigest()


# ---------- the sign-in service ----------

def _key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from erpnext_drive_integrations.custom_hr import ownership
    return Ed25519PrivateKey.from_private_bytes(ownership._secret('phone-signin').digest())


def public_key():
    """For the profile of integrations/authentik/phone-signin, with `site`. No secret."""
    from cryptography.hazmat.primitives import serialization
    return base64.b64encode(_key().public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)).decode()


def site():
    """In everything that is signed: a test site made from a copy of this one holds the same key."""
    return str(frappe.local.site)


def _command(kind, number_hash=''):
    """Whether the sign-in service did it, or says yes. Raises signin_service.Unavailable when it gave no answer."""
    from erpnext_drive_integrations.custom_hr import signin_service
    issued = str(int(clock()))
    text = json.dumps(['unformat-phone-signin-1', site(), kind, number_hash, issued], separators=(',', ':')).encode()
    query = urllib.parse.urlencode({'kind': kind, 'number_hash': number_hash, 'issued': issued,
                                    'proof': base64.b64encode(_key().sign(text)).decode()})
    answer = signin_service._client_call('GET', f'core/applications/{APPLICATION}/check_access/?{query}') or {}
    return answer.get('passing') is True


def _whose(user):
    """The person for the note, as `signin_service.account` finds the account: by the mail address, else the one of their last sign-in."""
    from erpnext_drive_integrations.custom_hr import signin_service
    uid = frappe.db.get_value('User Social Login', {'parent': user, 'parenttype': 'User', 'provider': signin_service.PROVIDER}, 'userid')
    return {'person': signin_service.username(user), 'uid': str(uid or '')}


def _note(start, pc):
    raw = json.dumps({'kind': 'unformat-computer-signin-1', 'purpose': start['purpose'], 'site': site(), 'number_hash': start['r'], 'browser': pc['browser'],
                      'device': start['pc'], 'at': clock(), **_whose(start['user'])}, separators=(',', ':')).encode()
    return base64.b64encode(raw).decode() + '.' + base64.b64encode(_key().sign(raw)).decode()


def standing():
    """Ask the sign-in service now whether its rules for this way stand, and keep the answer."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        ok = _command('standing')
    except signin_service.Unavailable:
        ok = False
    frappe.cache.set_value(STANDING, {'ok': ok, 'at': clock()}, expires_in_sec=FRESH_SECONDS)
    return ok


def ready():
    """This way is on, and the sign-in service said lately that its rules for it stand. Anything unknown is no."""
    if _value('computer_sign_in') != 'yes':
        return False
    kept = _cached(STANDING)
    return isinstance(kept, dict) and kept.get('ok') is True and 0 <= clock() - kept['at'] <= FRESH_SECONDS


def why_not_on():
    """Why the owner can't switch it on, or None. The sign-in service looks by itself whether every rule of today's sign-in stands in
    this way too, the rules of the phones' keys by name; no answer is no."""
    return None if standing() else 'sign_in_service_not_ready'


@_job
def tick():
    """Every five minutes: ask again, tell the administrators of a change, close what nobody asked for any more."""
    sweep()
    before = _cached(STANDING) or {}
    on = _value('computer_sign_in') == 'yes'
    ok = not on or standing()
    if not ok or on and before.get('ok') is not True or not on and before.get('ok') is False:
        _alert(ALERT, 'Sign-in by phone code is off', 'The sign-in service does not confirm its rules for it. Run the check of '
               'integrations/authentik/phone-signin there. QR sign-in works as before.', state='resolved' if ok else 'open')
    for row in frappe.get_all(LOG, filters={'result': 'Open', 'started_at': ['<', _ago(seconds=300)]}, fields=['name', 'number_hash', 'heard_at', 'typed_at']):
        with _locked():
            it = _load(row['number_hash'])
            if it and it.get('result') in GOOD:          # it is in; only this list missed it
                _book(it)
                continue
        frappe.db.set_value(LOG, row['name'], 'result', 'Not finished' if row['typed_at'] else 'Time over' if row['heard_at'] else 'No computer',
                            update_modified=False)


@_job
def sweep():
    """Every minute: what is over ends, though neither the phone nor the PC asks any more."""
    if _live_names():
        with _locked():
            _live()


@_job
def clean_up():
    """Daily: the log and the counted codes go after their days."""
    before = _ago(days=int(_value('computer_sign_in_keep_days')))
    frappe.db.delete(LOG, {'started_at': ['<', before]})
    frappe.db.delete(WRONG, {'at': ['<', before]})


def _strike(number_hash, until):
    """After this request: the proof is struck out at the sign-in service, and a login it already made ends there."""
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, number_hash=number_hash, until=until)


@_job
def strike_out(number_hash, until, tries=1):
    """Background: one try. True: done. What is not done is queued again, behind the jobs of others, never waited for here."""
    from erpnext_drive_integrations.custom_hr import signin_service
    answered = True
    try:
        if _command('strike', number_hash):
            return True
    except signin_service.Unavailable:
        answered = False
    if clock() > until:
        return _not_ended(number_hash, 'The sign-in service did not answer.')
    if answered and tries >= STRIKE_TRIES:
        return _not_ended(number_hash, 'The proof was used, and the sign-in service finds no login of it: a rule refused it after that, or it ended already, as every login for an unlock does.')
    time.sleep(1)
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, number_hash=number_hash, until=until, tries=tries + (1 if answered else 0))
    return False


def _not_ended(number_hash, why):
    """Never in silence: the phone says "Not signed in", and here that could not be made sure."""
    row = (frappe.get_all(LOG, filters={'number_hash': number_hash}, pluck='name', limit=1) or ['?'])[0]
    frappe.log_error(title='Computer sign-in by phone: a sign-in could not be ended for sure',
                     message=f'{why} See "{LOG}" {row}: look whether that computer is signed in or its desk open.')
    return False


# ---------- what is live ----------

def _ago(**delta):
    return client_renewal._now() - datetime.timedelta(**delta)


@contextlib.contextmanager
def _locked():
    refused = None
    with client_renewal._locked(LOCK_SECONDS, LOCK) as got:
        if not got:
            raise No('not_available')
        try:
            yield
        except No as no:            # what was written down stays, though the answer is a no
            refused = no
    if refused:
        raise refused


def _load(number_hash):
    found = _cached(CACHE + 'start:' + number_hash)
    return found if isinstance(found, dict) else None


def _save(start):
    live = [r for r in _live_names() if r != start['r']]          # first: this look can fail, and then nothing is written and a repeat does all of it
    frappe.cache.set_value(CACHE + 'start:' + start['r'], start, expires_in_sec=KEPT_SECONDS)
    if start['state'] != 'ended':
        live.append(start['r'])
    frappe.cache.set_value(CACHE + 'live', live, expires_in_sec=KEPT_SECONDS)


def _live_names():
    return list(_cached(CACHE + 'live') or [])


def _live():
    """Every start that is not over, after ending those whose time is."""
    found = [start for start in map(_load, _live_names()) if start and start['state'] != 'ended']
    for start in found:
        _over(start)
    return [start for start in found if start['state'] != 'ended']


def _left(start, now=None):
    """Seconds left of what the start waits for now."""
    now, state = now or clock(), start['state']
    if state == 'computer':
        end = start['at'] + _value('computer_sign_in_wait_seconds')
    elif state == 'typing':
        end = start['heard'] + CODE_SECONDS
    elif state == 'confirm':
        end = start['asked'] + _value('computer_sign_in_answer_seconds')
    else:
        return start['noted'] + _value('computer_sign_in_finish_seconds') - now          # the note is out: the proof's age no longer matters here
    return min(end, start['at'] + LIFE_SECONDS) - now


def _over(start):
    """End it when its time is over; whoever asks next hears `too_late`."""
    if start['state'] == 'ended':
        return
    if _left(start) < -(LATE_SECONDS if start['state'] == 'typing' else 0):
        _end(start, {'computer': 'No computer', 'typing': 'Time over', 'confirm': 'No answer'}.get(start['state'], 'Not finished'))


def _end(start, result, code='too_late', strike=True):
    """Over. Without success the phone says "not signed in", so that is made true as well: whatever the PC said, a login that did happen ends."""
    if strike and result not in GOOD:          # first: should the rest fail, this is on its way, and the start is ended again by the next who asks
        _strike(start['r'], clock() + STRIKE_SECONDS)
    start.update(state='ended', result=result, code=code)
    _save(start)
    if result not in GOOD:          # a good one: `_book`
        _write(start, result=result, ended_at=client_renewal._now())


def _book(start):
    """A good end into the list, and its typing mistakes forgiven; once. Should it fail, the PC's repeat or `tick` makes up for it."""
    if start['result'] in GOOD and not start.get('booked'):
        _write(start, result=start['result'], ended_at=client_renewal._now())
        _forgive(start)
        start['booked'] = True
        _save(start)


def _write(start, **values):
    frappe.db.set_value(LOG, start['row'], values, update_modified=False)


def _shown(name):
    """(the PC's name, its desk or None) as the phone shows them."""
    pc, desk = rules.pc_of(name)
    if rules.is_desktop(name):
        pc = frappe.db.get_value(client_renewal.RECORD, {'node_name': name}, 'pc_name') or pc
    return pc, desk or None


def _where(start):
    pc, desk = _shown(start['pc'])
    return {'pc': pc, 'desk': desk, 'purpose': start['purpose']}


# ---------- the phone ----------

def _person():
    """The signed-in person, on their own key phone. What the app's start answer hides, the server refuses too."""
    from erpnext_drive_integrations.custom_hr import presence, presence_rules
    user = frappe.session.user
    if not user or user == 'Guest' or presence.request_device() != presence_rules.PHONE or not _allowed(user):
        raise No('not_allowed')
    return user


def _allowed(user):
    from erpnext_drive_integrations.custom_hr import administrators
    from erpnext_drive_integrations.outside_access import readers
    return bool(frappe.db.get_value('User', user, 'enabled')) and not administrators.paused(user) and not readers.is_outside(user)


def for_phone(user):
    """`computer_sign_in` in the app's start answer."""
    try:
        return 'yes' if ready() and _allowed(user) else 'no'
    except No:          # Redis is away: the rest of that answer goes on
        return 'no'


def _number(number_hash):
    if not isinstance(number_hash, str) or not HEX64.fullmatch(number_hash):
        raise No('bad_request')
    return number_hash


def _mine(number_hash, user):
    """This person's start; another person's and none are the same answer."""
    start = _load(_number(number_hash))
    if start is None or start['user'] != user:
        raise No('not_yours')
    _over(start)
    return start


@frappe.whitelist(methods=['POST'])
@_call
def start(number_hash=None):
    """After the proof at the sign-in service: from now on a PC that hears N may ask for the code."""
    user = _person()
    _number(number_hash)
    if not ready():
        raise No('not_allowed')
    with _locked():
        now = clock()
        key = CACHE + 'starts:' + _hash(user)
        times = [at for at in _cached(key) or [] if at > now - 600]
        most, known = int(_value('computer_sign_in_starts')), _load(number_hash)
        if known and known['user'] == user:          # the first answer was lost: the same once more, and it counts once
            _over(known)
            if known['state'] in ('computer', 'typing'):
                return {'seconds_left': _whole(_left(known))}
        if known:          # in use, or used
            raise No('too_late')
        if len(times) >= most:
            raise No('limited', retry_after=max(1, math.ceil(times[-most] + 600 - now)))
        frappe.cache.set_value(key, [*times, now], expires_in_sec=600)
        for older in _live():           # one at a time
            if older['user'] == user:
                _end(older, 'Started again')
        doc = frappe.get_doc({'doctype': LOG, 'number_hash': number_hash, 'person': user, 'started_at': client_renewal._now(), 'result': 'Open', 'wrong_tries': 0})
        doc.insert(ignore_permissions=True)
        made = {'r': number_hash, 'user': user, 'at': now, 'seen': now, 'state': 'computer', 'row': doc.name, 'pcs': {}, 'wrong': 0, 'wrong_on': None}
        _save(made)
        return {'seconds_left': _whole(_left(made))}


def _whole(seconds):
    return max(0, math.ceil(seconds))


@frappe.whitelist(methods=['POST'])
@_call
def get(number_hash=None):
    """What the phone shows now. Asked once a second while its page is open: without it no note is given."""
    user = _person()
    with _locked():
        it = _mine(number_hash, user)
        wrong = {'wrong_on': _shown(it['wrong_on'])[0]} if it['wrong_on'] else {}
        if it['state'] == 'ended':
            if it['result'] in GOOD:
                return {'done': True, **_where(it)}
            raise No(it['code'], **wrong)
        it['seen'] = clock()
        _save(it)
        if it['state'] == 'typed':
            return {'wait': 'pc', **_where(it)}
        more = {'typing': {'characters': it.get('code_'), **wrong}, 'confirm': _where(it) if it['state'] == 'confirm' else {}}.get(it['state'], {})
        return {'wait': it['state'], 'seconds_left': _whole(_left(it)), **more}


@frappe.whitelist(methods=['POST'])
@_call
def answer(number_hash=None, yes=None):
    """The person's press under "Sign in on <PC>?", asked only after several wrong codes."""
    user = _person()
    if yes not in (True, False, 'true', 'false'):
        raise No('bad_request')
    with _locked():
        it = _mine(number_hash, user)
        if it['state'] != 'confirm':
            raise No('too_late')
        if yes in (False, 'false'):
            _end(it, 'Refused on the phone')
            pc = _shown(it['pc'])[0]
            _alert('computer-sign-in-no:' + rules.pc_of(it['pc'])[0], f'Sign-in on {pc} refused on the phone'[:140], f'After several wrong codes the phone asked "Sign in on {pc}?", and the answer was No.')
            return {}
        if not ready() or not _allowed(user):          # it may have changed since the code was typed
            _end(it, 'Failed')
            raise No('too_late')
        _give(it)
        return {}


@frappe.whitelist(methods=['POST'])
@_call
def refuse(number_hash=None):
    """Cancel, or the page was left: over at once, whatever was already given."""
    user = _person()
    with _locked():
        it = _mine(number_hash, user)
        if it['state'] == 'ended':
            return {}
        given = it['state'] == 'typed'
        _end(it, 'Stopped', strike=not given)
    if given:                       # the browser may have been quicker
        _sign_out(user, number_hash)
    return {}


@frappe.whitelist(methods=['POST'])
@_call
def sign_out(number_hash=None):
    """"Sign out" under "Signed in on <PC>": the person's computer sign-in ends, and one still on its way."""
    user = _person()
    _number(number_hash)
    rows = frappe.get_all(LOG, filters={'number_hash': number_hash, 'person': user, 'started_at': ['>', _ago(hours=SIGN_OUT_HOURS)]}, pluck='name', limit=1)
    if not rows:
        raise No('not_yours')
    with _locked():
        it = _load(number_hash)
        if it and it['user'] == user:
            if it['state'] != 'ended':
                _end(it, 'Stopped', strike=False)
            it['out'] = True          # an unlock whose answer was lost opens no desk after this
            _save(it)
        frappe.db.set_value(LOG, rows[0], 'signed_out_at', client_renewal._now(), update_modified=False)
    _sign_out(user, number_hash, known=it is not None, over=bool(it) and it.get('result') in GOOD)
    return {}


def _sign_out(user, number_hash, known=True, over=False):
    """First nothing new can come, then what is there ends. A login that came at the same instant is ended by the strike, which goes on until it
    found it; only that one, so a sign-in the person makes meanwhile stays. `over`: the PC said it was in, so a login not found has ended already."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        struck = not known or _command('strike', number_hash) or over
    except signin_service.Unavailable:
        struck = False
    _end_now(user)
    if not struck:
        _strike(number_hash, clock() + STRIKE_SECONDS)


def _end_now(user):
    from erpnext_drive_integrations.portal import phone_signout
    frappe.cache.set_value(CACHE + 'out:' + _hash(user), math.ceil(clock()), expires_in_sec=OUT_SECONDS)
    phone_signout.end_computers(user)
    phone_signout.end_others(user)          # what does not succeed there is tried again every minute (`phone_signout.retry`)


def ended_on_the_phone(user, signed_in_at):
    """For `portal.sso`, at a new session on a computer: it comes from a sign-in made before the person pressed "Sign out"."""
    try:
        at = _cached(CACHE + 'out:' + _hash(user))
    except No:          # Redis is away: no reason to refuse anybody's login
        return False
    return at is not None and int(signed_in_at or 0) <= int(at)


# ---------- the PC ----------

def _pc(line, fields, machine_key, name, signature):
    """An approved PC of ours signed exactly this, or a refusal. `line`: `heard` or `typed`."""
    from erpnext_drive_integrations.support_help import devices
    if not (isinstance(machine_key, str) and rules.MACHINE_KEY.fullmatch(machine_key) and isinstance(name, str) and len(name) <= 80
            and isinstance(signature, str) and SIGNATURE.fullmatch(signature)):
        raise No('bad_request')
    origin = client_renewal.site_origin()
    if not origin:
        raise No('not_available')
    kind = 'wc' if rules.is_desktop(name) else 'tc'
    text = '\n'.join((f'{kind}-{line}-v1', origin, machine_key, name, *fields)).encode()
    key = devices.key(machine_key, name)
    if not key or not client_renewal.signed(key, signature, text):
        _unproven('not_proven')
    _count('pc', name, OF_A_PC)


@frappe.whitelist(allow_guest=True, methods=['GET'])
@_limited(FLOOD)
@_call
def offered():
    """Whether a PC shows this way at all. The same for everybody, and nothing else."""
    on = ready()
    return {'sign_in': on, 'unlock': on and _value('computer_unlock') == 'yes', 'minimum_signal': int(_value('computer_sign_in_signal'))}


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_limited(FLOOD)
@_call
def heard(machine_key=None, name=None, number_hash=None, place=None, signature=None):  # noqa: A002 - the contract's names
    """A PC whose screen is on heard this phone. Its window opens only on `show`; a no has no reason."""
    _number(number_hash)
    if place not in ('out', 'locked') or place == 'locked' and rules.is_desktop(name):
        raise No('bad_request')
    _pc('heard', (number_hash, place), machine_key, name, signature)
    if not ready():
        return {'show': False}
    with _locked():
        it = _load(number_hash)
        if it:
            _over(it)
        if it is None or it['state'] not in ('computer', 'typing') or _left(it) <= 0:
            return {'show': False}
        if place == 'locked' and not _own_desk(name, it['user']):
            return {'show': False}
        pc = it['pcs'].get(name)
        if pc and pc['tried']:
            return {'show': False}
        if pc is None or pc['place'] != place or pc['key'] != machine_key:
            if len(it['pcs']) >= PCS:
                return {'show': False}
            pc = it['pcs'][name] = {'secret': secrets.token_hex(32), 'place': place, 'key': machine_key, 'tried': False}
            frappe.cache.set_value(CACHE + 'secret:' + _hash(pc['secret']), {'r': it['r'], 'name': name}, expires_in_sec=KEPT_SECONDS)
        if it['state'] == 'computer':
            taken = {other.get('code_') for other in _live() if other['state'] == 'typing'}
            while (code := ''.join(secrets.choice(LETTERS) for _ in range(2))) in taken:
                pass
            it.update(state='typing', heard=clock(), code_=code)
            _write(it, heard_at=client_renewal._now())
        _save(it)
        return {'show': True, 'secret': pc['secret'], 'seconds_left': _whole(_left(it))}


def _own_desk(name, user):
    """The session that is open on this thin client is this person's."""
    if _value('computer_unlock') != 'yes':
        return False
    rows = frappe.get_all('Thin Client Session', filters={'device': name, 'status': 'open'}, fields=['user'], order_by='creation desc', limit=1)
    return bool(rows) and rows[0]['user'] == user


def _by_secret(secret):
    """(the start, the PC's or desk's name) this secret was made for."""
    if not isinstance(secret, str) or not HEX64.fullmatch(secret):
        raise No('bad_request')
    found = _cached(CACHE + 'secret:' + _hash(secret))
    it = _load(found['r']) if isinstance(found, dict) else None
    if it is None:
        raise No('not_yours')
    return it, found['name']


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_limited(FLOOD)
@_call
def typed(machine_key=None, name=None, secret=None, characters=None, browser=None, signature=None):  # noqa: A002
    """The two characters, typed at this PC, for the one browser F."""
    if not (isinstance(characters, str) and re.fullmatch(r'[0-9A-Z]{2}', characters) and isinstance(browser, str) and HEX32.fullmatch(browser)
            and isinstance(secret, str) and HEX64.fullmatch(secret)):
        raise No('bad_request')
    _pc('typed', (secret, characters, browser), machine_key, name, signature)
    again, same = CACHE + 'typed:' + _hash(secret), _hash(characters + browser)
    with _locked():
        before = _cached(again)
        if isinstance(before, dict):                        # a lost answer, or a second try
            if before['same'] == same and before['answer']:
                return before['answer']
            raise No(before['code'] if before['same'] == same else 'wrong_code')
        try:
            found = _typed(machine_key, name, secret, characters, browser)
        except No as no:
            if no.code not in ('not_available', 'not_yours'):
                frappe.cache.set_value(again, {'same': same, 'answer': None, 'code': no.code}, expires_in_sec=KEPT_SECONDS)
            raise
        frappe.cache.set_value(again, {'same': same, 'answer': found}, expires_in_sec=KEPT_SECONDS)
        return found


def _typed(machine_key, name, secret, characters, browser):
    own, whose = _by_secret(secret)
    if whose != name or own['pcs'].get(name, {}).get('key') != machine_key:
        raise No('not_yours')
    # Only the starts this very PC or desk reported itself, with a try left.
    here = [it for it in _live() if it['state'] == 'typing' and it['pcs'].get(name, {}).get('key') == machine_key and not it['pcs'][name]['tried']]
    if not any(it['r'] == own['r'] for it in here):
        raise No('too_late')
    it = next((each for each in here if hmac.compare_digest(each['code_'], characters)), None)
    if it is None:
        _wrong(here, name)
        raise No('wrong_code')
    if not ready() or not _allowed(it['user']) or it['pcs'][name]['place'] == 'locked' and not _own_desk(name, it['user']):
        _end(it, 'Failed')
        raise No('too_late')
    if clock() - it['seen'] > _value('computer_sign_in_silent_seconds'):        # the phone is gone: no note
        _end(it, 'Phone silent')
        raise No('too_late')
    it.update(pc=name, purpose='unlock' if it['pcs'][name]['place'] == 'locked' else 'sign_in')
    it['pcs'][name]['browser'] = browser
    pc, desk = rules.pc_of(name)
    _write(it, pc=pc, desk=desk, purpose=it['purpose'], typed_at=client_renewal._now())
    if _suspicious(pc, it['user']):
        it.update(state='confirm', asked=clock())
        _save(it)
        _write(it, asked=1)
        _alert('computer-sign-in-wrong:' + pc, f'Several wrong sign-in codes at {_shown(name)[0]}'[:140], 'The phone is asked first before somebody is signed in there. Look who works at that computer; '
               'the codes are in the list "Computer Sign-in Wrong Code".')
        return {'number_hash': it['r'], 'wait': True}
    return {'number_hash': it['r'], 'note': _give(it)}


def _give(it):
    """The note, for the one browser at the PC where the code was typed."""
    it.update(state='typed', noted=clock())
    it['note'] = _note(it, it['pcs'][it['pc']])
    _save(it)
    return it['note']


def _wrong(here, name):
    """A wrong try counts for every start this PC or desk has open."""
    pc, desk = rules.pc_of(name)
    this = frappe.generate_hash(length=20)
    for it in here:
        frappe.get_doc({'doctype': WRONG, 'this_try': this, 'pc': pc, 'desk': desk, 'person': it['user'], 'at': client_renewal._now(),
                        'several': int(len({each['user'] for each in here}) > 1), 'pc_forgiven': 0, 'person_forgiven': 0}).insert(ignore_permissions=True)
        it['pcs'][name]['tried'] = True
        it.update(wrong=it['wrong'] + 1, wrong_on=name)
        _write(it, wrong_tries=it['wrong'])
        if it['wrong'] >= TRIES:
            _end(it, 'Wrong code', 'wrong_code')
        else:
            _save(it)


def _suspicious(pc, user):
    """So many wrong codes lately, not forgiven, at this PC or for this person, that the phone is asked first."""
    since = _ago(days=COUNT_DAYS)
    at_pc = frappe.get_all(WRONG, filters={'pc': pc, 'pc_forgiven': 0, 'at': ['>', since]}, pluck='this_try')
    of_person = frappe.get_all(WRONG, filters={'person': user, 'person_forgiven': 0, 'at': ['>', since]}, pluck='this_try')
    return len(set(at_pc)) >= _value('computer_sign_in_wrong_pc') or len(set(of_person)) >= _value('computer_sign_in_wrong_person')


def _forgive(it):
    """An ordinary typing mistake: the person whose code was live is in at the same PC soon after. Were other people's codes live as well,
    the PC is forgiven once in the counted days for each person, so nobody covers guesses with their own sign-in."""
    pc = rules.pc_of(it['pc'])[0]
    rows = frappe.get_all(WRONG, filters={'pc': pc, 'person': it['user'], 'person_forgiven': 0, 'at': ['>', _ago(minutes=int(_value('computer_sign_in_forgive_minutes')))]},
                          fields=['name', 'this_try', 'several'])
    for row in rows:
        frappe.db.set_value(WRONG, row['name'], 'person_forgiven', 1, update_modified=False)
        if row['several']:
            if frappe.get_all(WRONG, filters={'pc': pc, 'forgiven_by': it['user'], 'at': ['>', _ago(days=COUNT_DAYS)]}, pluck='name', limit=1):
                continue
            frappe.db.set_value(WRONG, row['name'], 'forgiven_by', it['user'], update_modified=False)
        for same in frappe.get_all(WRONG, filters={'this_try': row['this_try']}, pluck='name'):
            frappe.db.set_value(WRONG, same, 'pc_forgiven', 1, update_modified=False)


def _ended(it, name, end):
    if not end:
        return {'state': 'ended'}
    good = it['result'] in GOOD and ENDS[end] == it['result'] and it.get('pc') == name and not it.get('out')
    if good:
        kept = _load(it['r'])          # a lost write raises nothing; the phone must read what this PC is told
        if not kept or kept.get('result') != it['result']:
            raise No('not_available')
        _book(it)
    return {'state': 'ended', 'accepted': good}


@frappe.whitelist(allow_guest=True, methods=['POST'])
@_limited(FLOOD)
@_call
def state(secret=None, end=None):
    """How a start stands, for a PC that opened its window for it; `end`: how it ended there. Only with `accepted` does the phone say that it is
    in, and it is final: a thin client opens the desk on it, and stays locked without it."""
    if end is not None and not (isinstance(end, str) and end in ENDS):
        raise No('bad_request')
    try:
        _by_secret(secret)          # before the lock: a made-up secret waits for nobody
    except No as no:
        _unproven(no.code)
    _count('window', secret, OF_A_PC)
    with _locked():
        it, name = _by_secret(secret)
        _over(it)
        if it['state'] == 'ended':
            return _ended(it, name, end)
        here = it['state'] in ('typed', 'confirm') and it['pc'] == name
        if it['state'] == 'confirm' and here and end:       # the PC gave up: the question on the phone has nothing left to decide
            _end(it, 'Another way' if end == 'other_way' else 'Failed')
            return _ended(it, name, end)
        if it['state'] == 'typed' and here and end:
            good = {'signed_in': 'sign_in', 'unlocked': 'unlock'}.get(end) == it['purpose']
            _end(it, ENDS[end] if good or end not in ('signed_in', 'unlocked') else 'Failed')
            return _ended(it, name, end)
        if it['state'] == 'typed':
            return {'state': 'typed', **({'note': it['note']} if here and it.get('asked') else {})}
        return {'state': 'typed' if it['state'] == 'confirm' and not here else 'waiting'}
