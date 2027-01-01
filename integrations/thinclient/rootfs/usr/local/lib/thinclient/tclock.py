"""The session lock (owner, 21 December 2026: "we didn't build a session lock. we need it and unlocking by the passkey
again"; screens agreed 22 December 2026, Table 6: "agree all eight screens and option a").

What thinclient-lock (the root service) and tcwindow need, in one place, without a compositor or a browser, so it can
be tested:

- the agreed texts (Table 6) and the lock page's address;
- the lock's settings (/etc/thinclient/lock.json, from the signed settings);
- who may unlock: the person whose session is open. "Same person" is checked here only: the sign-in service's own
  answer about the passkey just used (its API /api/v3/core/users/me/, asked by this service with the session the lock
  browser got, never by the page) must name the same e-mail address as the session's user (the business system's
  user, which it takes from the sign-in service's e-mail at sign-in), compared without regard to case, and the same
  sign-in account (its number, "pk"): thinclient-profile-ctl's session holds only the e-mail address, so the account's
  number is noted at the session's first unlock and every later unlock of that session must give the same one (review
  of 22 December 2026: two accounts may share an address). An answer given while an administrator acts as someone else
  (authentik's "original" is filled in) never unlocks. Anything else, an empty answer or no answer is not the same
  person;
- where the sign-in service's passkey page is: found by following the Desk's own redirects without cookies (the
  gateway sends a stranger to the sign-in service's authorize address, which sends it on to its sign-in flow), never
  by loading the Desk itself: a sign-in to the business system from the lock would be a second browser session of the
  same person, which ends the first one (portal/sso.py, P172), so the lock browser only ever talks to the sign-in
  service;
- the lock browser's control channel (Chromium's --remote-debugging-pipe, browser level only: with the kiosk's policy
  DeveloperToolsAvailability 2 Chromium refuses to attach to a page, "Not allowed", checked 21 December 2026 with
  Chromium 156 in Debian 13; the browser-level calls used here answer);
- the lock state file that tcwindow reads, so no other window is focused, made full screen or brought forward while
  the screen is locked;
- P422 (owner, 1 January 2027): unlocking with the two characters the company phone app shows: the lock page's line,
  field and bar (page_url's phone part, typed_in), and the sign-in service's computer-unlock flow, run by this
  service in a cookie jar of its own that lives only in memory (code_unlock, computer_unlock). The person is then
  compared exactly as after a passkey (same_person), and that login is ended at once at the sign-in service
  (end_signin).

Written with AI assistance (Claude).
"""
import http.cookiejar
import json
import os
import re
import select
import time
import urllib.error
import urllib.parse
import urllib.request

RUN = os.environ.get('THINCLIENT_RUN', '/run/thinclient')
STATE = os.path.join(RUN, 'locked')            # root writes it while locked: {"pid": the lock browser's pid}
SOCK = os.path.join(RUN, 'lock.sock')          # "now" (the kiosk user) and the Desk's name (the consent helper)
SETTINGS = os.environ.get('THINCLIENT_LOCK_SETTINGS', '/etc/thinclient/lock.json')
PAGE = 'file:///usr/share/thinclient/pages/lock.html'
WORKSPACE = 'thinclient-lock'                  # the empty workspace shown while locked (sway config)
MODE = 'thinclient-lock'                       # sway's binding mode while locked: no key bindings at all
APP_ID = 'thinclient-lock'                     # the lock browser's --class
ME_PATH = '/api/v3/core/users/me/'             # the sign-in service's "who am I" (authentik)
DEFAULT_FLOW = '/flows/-/default/authentication/'
FLOW = re.compile(r'^/if/flow/([a-z0-9_-]{1,100})/$')
EMAIL = re.compile(r'^[^\s@]{1,64}@[^\s@]{1,253}$')

# stuck_restart_seconds (owner, 1 January 2027: "yes, restart it by itself and report why"): a kiosk that did not end
# at the session's end even when killed is waited for this much longer, the screens covered; then a fault report and
# the PC restarts. 60 to 3600 (our own numbers: at least a minute for a slow PC, at most an hour behind a grey screen).
DEFAULTS = {'idle_minutes': 15, 'unlock_seconds': 120, 'session_minutes': 60, 'save_seconds': 60,
            'stuck_restart_seconds': 300}
LIMITS = {'idle_minutes': (1, 120), 'unlock_seconds': (30, 600), 'session_minutes': (5, 240),
          'save_seconds': (10, 300), 'stuck_restart_seconds': (60, 3600)}

# Table 6, agreed by the owner on 22 December 2026 (the first name shown; no sign-out button).
TEXTS = {
    'locked': 'Locked. {name} is signed in.',
    'other': 'Only {name} can unlock this screen. To use this PC now, restart it.',
    'failed': 'Unlock did not work. The screen is still locked.',
    'button': 'Unlock',
    # No name known (the Desk did not say, no e-mail): agreed by the owner on 22 December 2026 ("yes, agree all four
    # texts"); never "Locked.  is signed in.".
    'locked_no_name': 'Locked.',
    'other_no_name': 'Only the person who is signed in can unlock this screen. To use this PC now, restart it.',
    # The still picture on every covered monitor while the lock page starts (owner, 1 January 2027: "a", to "Should the
    # screens show the logo with "Locked. One moment." while the lock page starts"; tclock-wait draws it).
    'waiting': 'Locked. One moment.',
}
# P422 (owner, 1 January 2027): unlocking with the two characters the company phone app shows, the same way as the
# sign-in page (the consent extension's phone-signin.js). It replaces Decision 2's two digits (22 December 2026:
# "build but dont apply until mobile app is ready"), which were never switched on and which nothing answered. Its
# switch is phone_signin.unlock ("unlocking by it", off; the old lock.phone_unlock is retired, tcsettings.RETIRED): it
# shows only while thinclient-profile-ctl's phone-offered says unlock, which holds that switch, phone_signin.sign_in and
# the server's "offered" unlock. "Initiate login on your phone" is the owner's line; the rest are our
# own short texts (owner, 1 January 2027: "skip checking texts with me. keep them short and relevant"), listed for the
# owner's review. "Show QR" starts exactly today's unlock, the sign-in service's passkey page, for everybody (owner,
# 1 January 2027: "normal qr continues to work until android app is launched / apple users will get eventually /
# guests always use it this way").
PHONE_TEXTS = {
    'line': 'Initiate login on your phone',
    'qr': 'Show QR',
    'wrong': 'Wrong code. Start again on your phone.',
    'failed': 'Not signed in. Start again on your phone.',
}
# The code (contract, "The code"): 2 to 9 and A to Z without I, L and O, 31 characters; small letters count as large.
PHONE_ALPHABET = '23456789ABCDEFGHJKMNPQRSTUVWXYZ'
PHONE_FIELD_MOST = 60           # seconds left a field may be opened with (the code lives 15; a safe upper bound)
# The lock's side of the code (contract, "Unlocking the thin client", 1 January 2027): the sign-in service's own flow
# computer-unlock, with the same steps and fields as the page's computer-signin; its note is made for unlocking, and
# each flow refuses the other's note. Through its ordinary executor address; nothing is ever put into an address: N
# and the note go in the body only.
UNLOCK_EXECUTOR = '/api/v3/flows/executor/computer-unlock/'
# The sign-in service's own end of a session (authentik's invalidation flow: its logout stage ends the session of the
# request it runs in, and only that one), asked in the same jar right after "who am I" (contract side, 1 January 2027).
END_EXECUTOR = '/api/v3/flows/executor/default-invalidation-flow/'
# The headers of the lock's calls at the sign-in service, in this one place (contract side, 1 January 2027: whether
# the executor takes a POST from a program outside a browser is being tried there: an empty jar, JSON, no Referer, no
# CSRF token). No Referer and no Origin are ever sent. FLOW_CSRF_HEADER '' sends no CSRF token; a header name (such
# as 'X-authentik-CSRF') sends the jar's FLOW_CSRF_COOKIE with each POST.
FLOW_HEADERS = {'Accept': 'application/json'}
FLOW_POST_HEADERS = {'Content-Type': 'application/json'}
FLOW_CSRF_HEADER = ''
FLOW_CSRF_COOKIE = 'authentik_csrf'
HEX32 = re.compile(r'^[0-9a-f]{32}$')
HEX16 = re.compile(r'^[0-9a-f]{16}$')
NOTE_MOST = 1000


def log(text):
    print(text, flush=True)


# ---------- settings ----------

def settings(path=SETTINGS):
    """The lock's settings as thinclient-settings wrote them; the defaults for anything missing or out of range."""
    out = dict(DEFAULTS)
    try:
        with open(path, encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        data = {}
    if isinstance(data, dict):
        for key, (low, high) in LIMITS.items():
            value = data.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
                out[key] = value
    return out


# ---------- who ----------

def first_name(full_name, user=''):
    """The first name to show: the first word of the full name the Desk shows; without one, the first part of the
    e-mail address before "@" (split at ".", "_" or "-"), capitalised. '' when neither is known."""
    words = (full_name or '').split() if isinstance(full_name, str) else []
    name = words[0] if words else ''
    if not name and isinstance(user, str) and '@' in user:
        name = re.split(r'[._+-]', user.split('@', 1)[0])[0].capitalize()
    name = ''.join(ch for ch in name if ch.isprintable() and ch not in '<>&"')
    return name[:40]


def account(me):
    """The sign-in account's number (authentik's user "pk") in its "who am I" answer, or None."""
    user = me.get('user') if isinstance(me, dict) else None
    pk = user.get('pk') if isinstance(user, dict) else None
    return pk if isinstance(pk, int) and not isinstance(pk, bool) else None


def same_person(session_user, me, known_account=None):
    """Whether the sign-in service's answer about the passkey just used (its /api/v3/core/users/me/ body, parsed) names
    the person whose session is open (the business system's user: their e-mail address) and, when the session's
    account is already known (noted at its first unlock), that same account. Never while an administrator acts as
    someone else (authentik's "original"). Fails closed."""
    if not isinstance(session_user, str) or not EMAIL.match(session_user.strip()):
        return False
    if not isinstance(me, dict) or me.get('original'):
        return False
    user = me.get('user')
    if not isinstance(user, dict) or user.get('is_active') is False:
        return False
    pk = account(me)
    if pk is None or (known_account is not None and pk != known_account):
        return False
    email = user.get('email')
    return isinstance(email, str) and bool(EMAIL.match(email.strip())) and \
        email.strip().lower() == session_user.strip().lower()


# ---------- the page ----------

def page_url(state, name, unlock_url='', phone=None):
    """The lock page with what it shows, in its fragment (a page opened from a file reads nothing else): the text, the
    "Unlock" link (when there is somewhere to go) and, with the phone code way on (phone: a dict, P422), its line
    "Initiate login on your phone", the button's word "Show QR" (it opens the same passkey page as Unlock), and what
    goes below the line: the field with its seconds left (seconds), a bar after the code was typed (busy) or a text at
    rest (say: 'wrong' or 'failed'). At rest while the PC keeps quiet (quiet: True, q=1), and only then, the line is a
    button with the same words; a press ends the quiet (woken_in). phone=None: exactly today's page. Neither N nor the
    note is ever given here."""
    text = TEXTS.get(state, TEXTS['locked']).format(name=name or '')
    if state in ('locked', 'other') and not name:
        text = TEXTS[state + '_no_name']
    parts = {'t': text, 'b': TEXTS['button'], 'f': TEXTS['failed']}
    if unlock_url:
        parts['u'] = unlock_url
    if phone is not None:
        parts['i'] = PHONE_TEXTS['line']
        parts['b'] = PHONE_TEXTS['qr']
        seconds = phone.get('seconds')
        if isinstance(seconds, int) and not isinstance(seconds, bool) and 0 < seconds <= PHONE_FIELD_MOST:
            parts['c'] = str(seconds)
        elif phone.get('busy') is True:
            parts['y'] = '1'
        elif phone.get('say') in ('wrong', 'failed'):
            parts['w'] = PHONE_TEXTS[phone['say']]
        if phone.get('quiet') is True and 'c' not in parts and 'y' not in parts:
            parts['q'] = '1'
    return PAGE + '#' + urllib.parse.urlencode(parts, quote_via=urllib.parse.quote)


def code_chars(text):
    """The two characters typed, in capitals, or '' unless they are exactly two of the code's 31."""
    if not isinstance(text, str):
        return ''
    up = text.strip().upper()
    return up if len(up) == 2 and all(ch in PHONE_ALPHABET for ch in up) else ''


def typed_in(url):
    """The two characters the lock page says were typed (it puts them after its own fragment as k=, with
    location.replace, so no history entry is made), or ''. Only the lock page's own address counts. The characters
    alone are worth nothing (contract: "The characters alone are never enough"); N and the note never come here."""
    if not isinstance(url, str) or not url.startswith(PAGE + '#'):
        return ''
    values = urllib.parse.parse_qs(url.split('#', 1)[1]).get('k') or []
    return code_chars(values[-1]) if len(values) == 1 else ''


def woken_in(url):
    """P422: whether the lock page says its line was pressed while the PC keeps quiet (it puts z=1 after its own
    fragment, with location.replace). Only the lock page's own address counts."""
    if not isinstance(url, str) or not url.startswith(PAGE + '#'):
        return False
    return (urllib.parse.parse_qs(url.split('#', 1)[1]).get('z') or []) == ['1']


# ---------- the sign-in service ----------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _location(url, opener, timeout):
    """(status, Location header) of one GET without cookies and without following redirects."""
    request = urllib.request.Request(url, headers={'Accept': 'text/html'})
    try:
        with opener.open(request, timeout=timeout) as answer:
            return answer.status, None
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get('Location')


def signin_url(desk_url, opener=None, timeout=8, hops=10):
    """The sign-in service's passkey page for the lock, or '' when it cannot be found now. The Desk's address is asked
    without cookies and its redirects are followed by hand (never loaded in a browser): the first https address on
    another host is the sign-in service; its flow address (/if/flow/<slug>/), when a redirect names one, is the flow the
    Desk's own sign-in uses; else the sign-in service's default sign-in flow. After the passkey the page goes on to the
    sign-in service's "who am I" (next=), where the lock reads the answer."""
    try:
        desk = urllib.parse.urlsplit(desk_url)
    except ValueError:
        return ''
    if desk.scheme != 'https' or not desk.hostname:
        return ''
    opener = opener or urllib.request.build_opener(_NoRedirect)
    url, origin, flow = desk_url, '', ''
    for _ in range(hops):
        try:
            status, location = _location(url, opener, timeout)
        except (OSError, ValueError):
            return ''
        if status not in (301, 302, 303, 307, 308) or not location:
            break
        url = urllib.parse.urljoin(url, location)
        part = urllib.parse.urlsplit(url)
        if part.scheme != 'https' or not part.hostname:
            return ''
        if part.hostname != desk.hostname:
            origin = origin or f'{part.scheme}://{part.netloc}'
            if f'{part.scheme}://{part.netloc}' == origin:
                match = FLOW.match(part.path)
                if match:
                    flow = part.path
                    break
    if not origin:
        return ''
    return origin + (flow or DEFAULT_FLOW) + '?' + urllib.parse.urlencode({'next': ME_PATH})


def origin_of(url):
    try:
        part = urllib.parse.urlsplit(url)
    except ValueError:
        return ''
    return f'{part.scheme}://{part.netloc}' if part.scheme and part.netloc else ''


def at_me(url, origin):
    """Whether the lock browser's page is the sign-in service's "who am I": the passkey was accepted."""
    try:
        part = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    return bool(origin) and f'{part.scheme}://{part.netloc}' == origin and part.path == ME_PATH


def cookie_header(cookies, origin):
    """The Cookie header for the sign-in service, from the lock browser's cookies (Storage.getCookies)."""
    host = urllib.parse.urlsplit(origin).hostname or ''
    out = []
    for c in cookies or []:
        if not isinstance(c, dict) or not isinstance(c.get('name'), str) or not isinstance(c.get('value'), str):
            continue
        domain = str(c.get('domain') or '').lstrip('.')
        if domain and (host == domain or host.endswith('.' + domain)):
            if re.fullmatch(r'[A-Za-z0-9_.-]{1,256}', c['name']) and re.fullmatch(r'[\x21-\x3a\x3c-\x7e]{0,4096}',
                                                                                 c['value']):
                out.append(f"{c['name']}={c['value']}")
    return '; '.join(out)


def whoami(origin, cookie, opener=None, timeout=10):
    """The sign-in service's answer about the session the lock browser has (its /api/v3/core/users/me/), parsed, or
    None. Asked by this service itself, so nothing on the page can change the answer."""
    if not origin or not cookie:
        return None
    request = urllib.request.Request(origin + ME_PATH, headers={'Accept': 'application/json', 'Cookie': cookie})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def flow_opener(jar):
    """The opener of the lock's calls at the sign-in service: the jar's cookies, no redirect followed, and no proxy
    (ProxyHandler({}), so no proxy setting of the environment applies). That is the way the lock browser goes today: it
    starts with no proxy flag and no proxy in its environment (start_browser), and both find the sign-in host by name
    in the system's hosts file, where thinclient-tailnet puts the sign-in gate's private-network address (P193). So
    these requests leave through the same gate, from the same address, as the lock browser's passkey step, and the
    sign-in service's "thin client only" rule sees them as it sees that step."""
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar),
                                       _NoRedirect)


def _flow_step(opener, url, body, csrf, timeout):
    """One call of the sign-in service's flow executor: GET (body None) or POST with a JSON body; its answer, parsed,
    or None (an error, a redirect, another status, unreadable text). The headers come from FLOW_HEADERS and
    FLOW_POST_HEADERS only."""
    headers = dict(FLOW_HEADERS)
    data = None
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers.update(FLOW_POST_HEADERS)
        if FLOW_CSRF_HEADER and csrf:
            headers[FLOW_CSRF_HEADER] = csrf
    request = urllib.request.Request(url, data=data, headers=headers, method='POST' if data is not None else 'GET')
    try:
        with opener.open(request, timeout=timeout) as answer:
            if getattr(answer, 'status', 200) != 200:
                return None
            parsed = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except (OSError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def flow_browser(challenge):
    """F: the initial value of the field "browser" of the flow's prompt (32 small hex digits), or ''."""
    if not isinstance(challenge, dict) or challenge.get('component') != 'ak-stage-prompt':
        return ''
    for field in challenge.get('fields') or []:
        if isinstance(field, dict) and field.get('field_key') == 'browser':
            value = field.get('initial_value')
            return value if isinstance(value, str) and HEX32.match(value) else ''
    return ''


def jar_cookie(jar, origin):
    """The Cookie header for the sign-in service from a cookie jar (http.cookiejar's cookies), as cookie_header."""
    return cookie_header([{'name': c.name, 'value': c.value, 'domain': c.domain} for c in jar], origin)


def computer_unlock(origin, characters, ask_note, opener, jar, timeout=10):
    """P422: the computer-unlock flow, run by this service itself at the sign-in service (origin), in the jar of
    code_unlock: the lock browser has no extension and its control channel is browser level only (it cannot run a
    page's script), so it cannot send a body itself. Only after the two characters were typed (contract: a GET
    replaces a running plan): GET the flow (ak-stage-prompt; F, of this very run, from the field "browser");
    ask_note(F) asks the root helper (typed, and state after wait) and gives its answer: {note, number} (N, 16 small
    hex digits, of the start the note belongs to) or {code}; POST {component, browser, note, number} in the body.
    ('signed_in', Cookie header) only for xak-flow-redirect, whose "to" is not followed; ('wrong_code', '') when the
    helper refused the characters; ('failed', '') for anything else. This signs nobody in to the business system. N
    and the note are in no address, no log and no answer of this function."""
    characters = code_chars(characters)
    if not characters or origin_of(origin) != origin or not origin.startswith('https://'):
        return 'failed', ''
    url = origin + UNLOCK_EXECUTOR
    browser = flow_browser(_flow_step(opener, url, None, '', timeout))
    if not browser:
        return 'failed', ''
    try:
        answer = ask_note(browser)
    except Exception:                       # noqa: BLE001 - whatever went wrong, nobody is signed in
        answer = None
    if not isinstance(answer, dict):
        return 'failed', ''
    if answer.get('code') == 'wrong_code':
        return 'wrong_code', ''
    note, number = answer.get('note'), answer.get('number')
    if not (isinstance(note, str) and 0 < len(note) <= NOTE_MOST and isinstance(number, str) and HEX16.match(number)):
        return 'failed', ''
    csrf = next((c.value for c in jar if c.name == FLOW_CSRF_COOKIE), '')
    last = _flow_step(opener, url, {'component': 'ak-stage-prompt', 'browser': browser, 'note': note,
                                    'number': number}, csrf, timeout)
    if not isinstance(last, dict) or last.get('component') != 'xak-flow-redirect':
        return 'failed', ''
    cookie = jar_cookie(jar, origin)
    return ('signed_in', cookie) if cookie else ('failed', '')


def _nobody(origin, opener, timeout):
    """Whether the sign-in service says nobody is signed in in the jar: its "who am I" refused (401 or 403). Any other
    answer, or none, is a doubt."""
    request = urllib.request.Request(origin + ME_PATH, headers=dict(FLOW_HEADERS))
    try:
        with opener.open(request, timeout=timeout) as answer:
            answer.read(65536)
    except urllib.error.HTTPError as exc:
        exc.close()
        return exc.code in (401, 403)
    except (OSError, ValueError):
        return False
    return False


END_TRIES = 2      # the end of the lock's login: tried once more when it did not take (contract side, 1 January 2027)


def end_signin(origin, opener, jar, timeout=10):
    """P422 (contract side, 1 January 2027): the login a code unlock made is ended at once, with the sign-in service's
    own end of a session: its invalidation flow (END_EXECUTOR), asked in the same jar. authentik's logout stage ends
    the session of the request it runs in, so only this jar's login goes: never the Desk's sign-in behind the lock,
    nor the phone's. When the service does not then say that nobody is signed in in the jar (the invalidation call
    failed, or "who am I" still answers), both are asked once more (END_TRIES). The jar is emptied afterwards, whatever
    happened. True only when the service says nobody is signed in in the jar; True also for a jar the service never
    gave a cookie (there is nothing to end). False does not keep the desk locked by itself: the person is proven, the
    jar is emptied and the login lasts 60 seconds at most at the sign-in service (thinclient-lock then unlocks the same
    person all the same, with a log line). (Today's passkey unlock does not do this: it only deletes the lock browser's
    cookies, and its login stays at the sign-in service until it lapses.)"""
    try:
        if not any(True for _ in jar):
            return True
        for _ in range(END_TRIES):
            _flow_step(opener, origin + END_EXECUTOR, None, '', timeout)
            if _nobody(origin, opener, timeout):
                return True
        return False
    finally:
        jar.clear()


def code_unlock(origin, characters, ask_note, opener=None, jar=None, timeout=10):
    """P422: the whole code unlock at the sign-in service, for thinclient-lock: computer_unlock, then "who am I" with
    the login it got (as today), then end_signin, which runs also after an error, a refusal or a time-out. The jar is
    an http.cookiejar.CookieJar in memory, made here for this one run and emptied at its end: no file, no log, no
    other process (no command line) ever holds F, N, the note or a cookie. (outcome, me, ended): outcome as
    computer_unlock's; me, the answer of "who am I" or None; ended, end_signin's answer. The caller unlocks only for
    'signed_in' and the same person; ended False alone (the end failed twice) does not keep the desk locked."""
    jar = http.cookiejar.CookieJar() if jar is None else jar
    opener = opener or flow_opener(jar)
    outcome, me, ended = 'failed', None, False
    try:
        outcome, cookie = computer_unlock(origin, characters, ask_note, opener, jar, timeout)
        if outcome == 'signed_in':
            me = whoami(origin, cookie, opener=opener.open, timeout=timeout)
    finally:
        ended = end_signin(origin, opener, jar, timeout)
    return outcome, me, ended


# ---------- when ----------

def due(locked, signed_in, user, idle_seconds, s):
    """What the idle time calls for: 'end' (the session ends: web.idle_minutes without input, then the Web app's save
    time), 'lock' (lock.idle_minutes without input while someone whose name is known is signed in), or None."""
    if signed_in and idle_seconds >= s['session_minutes'] * 60 + s['save_seconds']:
        return 'end'
    if not locked and signed_in and user and idle_seconds >= s['idle_minutes'] * 60:
        return 'lock'
    return None


# ---------- the state tcwindow reads ----------

def locked_pid(path=STATE):
    """The lock browser's pid while the screen is locked (0: locked, no window yet), or None when not locked."""
    try:
        with open(path, encoding='utf-8') as handle:
            pid = json.load(handle).get('pid', 0)
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        return 0                # a broken file still means locked
    return pid if isinstance(pid, int) and not isinstance(pid, bool) and pid > 0 else 0


def write_state(pid, path=STATE):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.new', 'w', encoding='utf-8') as handle:
        json.dump({'pid': int(pid or 0)}, handle)
    os.chmod(path + '.new', 0o644)
    os.replace(path + '.new', path)


def clear_state(path=STATE):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def while_locked(command):
    """A sway command from another service while the screen is locked: every part that would bring a window forward,
    give it the keyboard, make it full screen, switch the workspace or show a bar is left out (moving a window to its
    workspace or the scratchpad, or hiding a bar, stays). '' when nothing is left."""
    keep = []
    for part in command.split(';'):
        words = part.strip()
        bare = re.sub(r'^\[[^\]]*\]\s*', '', words)
        if (bare == 'focus' or bare.startswith('focus ') or bare.startswith('workspace ') or
                bare.startswith('fullscreen enable') or bare.startswith('fullscreen toggle') or
                bare.startswith('mode ') or bare.startswith('scratchpad show') or
                (bare.startswith('bar ') and not bare.endswith(' mode invisible'))):
            continue
        if words:
            keep.append(words)
    return '; '.join(keep)


# ---------- the lock browser's control channel ----------

class Cdp:
    """Chromium's DevTools protocol over --remote-debugging-pipe (fd 3 in, fd 4 out, messages ending in NUL), browser
    level only. send() returns the message id; poll() returns the messages that arrived."""

    def __init__(self, write_fd, read_fd):
        self.write_fd, self.read_fd = write_fd, read_fd
        self.next_id = 0
        self.buffer = b''
        self.closed = False

    def send(self, method, params=None):
        self.next_id += 1
        data = json.dumps({'id': self.next_id, 'method': method, 'params': params or {}}).encode('utf-8') + b'\0'
        try:
            os.write(self.write_fd, data)
        except OSError:
            self.closed = True
        return self.next_id

    def poll(self, seconds=0.0):
        out = []
        if self.closed:
            return out
        try:
            ready = select.select([self.read_fd], [], [], seconds)[0]
        except (OSError, ValueError):
            self.closed = True
            return out
        if ready:
            try:
                chunk = os.read(self.read_fd, 1 << 20)
            except OSError:
                chunk = b''
            if not chunk:
                self.closed = True
            self.buffer += chunk
        while b'\0' in self.buffer:
            raw, self.buffer = self.buffer.split(b'\0', 1)
            try:
                msg = json.loads(raw.decode('utf-8'))
            except ValueError:
                continue
            if isinstance(msg, dict):
                out.append(msg)
        return out

    def call(self, method, params=None, seconds=5.0, clock=time.monotonic):
        """Send and wait for the answer (other messages that arrive meanwhile are returned too): (result, others)."""
        wanted, others, end = self.send(method, params), [], clock() + seconds
        while not self.closed and clock() < end:
            for msg in self.poll(0.2):
                if msg.get('id') == wanted:
                    return msg.get('result'), others
                others.append(msg)
        return None, others

    def close(self):
        for fd in (self.write_fd, self.read_fd):
            try:
                os.close(fd)
            except OSError:
                pass
        self.closed = True
