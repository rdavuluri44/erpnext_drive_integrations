"""The person asks the admin to allow a website (owner, 27 December 2026: "can we allow user to add another tab like a
regular browser and type the url. he gets blocked msg and build a 'ask admin to allow' button so that the address and any
other info will be shared to admin"; "yes, build the + tab and ask admin button").

The Web window's own extension shows our page for an address the policy refuses (typed in a + tab, or a link inside an
allowed site). Its "Ask admin to allow" goes, like the counts of refused addresses (tcblocked.py), from the extension to
its native helper (thinclient-web-bt-host, inside the Web browser's sandbox, as tcweb), which adds the ask to ASKS_FILE in
the Web browser's runtime folder. thinclient-web-ctl (root) takes that file every second, sends each ask to the ERP with
the Work session's ticket (thinclient-profile-ctl's "work-ticket"), and writes the answer to ANSWERS_FILE in the same
folder, where the native helper reads it for the page. The ERP's call: CONTRACT section 16, `web_sites_api.ask_from_pc`
(POST, guest, the ticket; `url`, `from_url` only when a link led there, `client` "thin", `reason`); the server takes the
host from the address.

The address: http or https only, at most URL_MAX characters, never one with a user name or password in it; the part
after "#" is dropped before it is sent. The full address and the reason go only to the ERP: our log holds the host
name only, never the address, its "?" or "#" part, or the reason. Written with AI assistance (Claude).
"""
import json
import os
import re
import secrets
import stat
import urllib.error
import urllib.request
from urllib.parse import urlsplit

ASKS_FILE = 'asks.json'             # the native helper's asks, in the Web browser's runtime folder
ANSWERS_FILE = 'answers.json'       # thinclient-web-ctl's answers, in the same folder
FILE_MAX = 64 * 1024
ASKS_MAX = 5                        # asks waiting at once; more are refused (the page says it did not work)
ANSWERS_MAX = 20                    # answers kept (the newest)
URL_MAX = 2000                      # CONTRACT section 16
REASON_MAX = 300                    # the reason box (the agreed screen, and the ERP's limit)
ID = re.compile(r'^[a-f0-9]{16,32}$')
API = '/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.ask_from_pc'
POLL_SECONDS = 1                    # how often thinclient-web-ctl looks for asks
# What the page shows for each answer (web-extension/blocked.js maps these to the agreed texts):
STATES = ('sent', 'waiting', 'allowed', 'never')
ERRORS = ('no_reason', 'too_many', 'not_address')
# 'unknown': a 404 (the ERP does not have the call yet), a 403 other than `tc_session_ended` (the ticket refused, the
# account switched off) or an answer we do not know: the page stays as it is. 'failed', treated as no connection (the
# page's TEXTS.failed): no ticket, no answer, the ERP's `failed` (500: it could not take the request, nothing kept),
# 403 `tc_session_ended` (the session ended there, is somebody else's or is not known), 429, any other server error.
FAILED_ERRORS = ('failed', 'tc_session_ended', 'ws_unavailable')


def clean_url(url):
    """The address as it may be sent: http or https, a host, no user name or password, without the part after "#",
    at most URL_MAX characters. None when it is not such an address."""
    if not isinstance(url, str) or not url or len(url) > URL_MAX or any(ord(c) < 33 or ord(c) == 127 for c in url):
        return None
    try:
        parts = urlsplit(url)
        host = parts.hostname
        parts.port      # noqa: B018 - a port that is not a number raises here
    except ValueError:
        return None
    if parts.scheme not in ('http', 'https') or not host or '@' in parts.netloc:
        return None
    return url.split('#', 1)[0]


def host_of(url):
    """The host name of an address, for our log (never the path, the "?" or the "#" part); '' when there is none."""
    try:
        return (urlsplit(url).hostname or '') if isinstance(url, str) else ''
    except ValueError:
        return ''


def clean_reason(text):
    """The reason as the person typed it: control characters become spaces, at most REASON_MAX characters, trimmed."""
    if not isinstance(text, str):
        return ''
    return ''.join(' ' if ord(c) < 32 or ord(c) == 127 else c for c in text)[:REASON_MAX].strip()


def clean_ask(item):
    """A well-formed ask from the sandbox, {id, url, from_url, reason}, or None."""
    if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not ID.match(item['id']):
        return None
    url = clean_url(item.get('url'))
    if not url:
        return None
    from_url = clean_url(item.get('from_url')) if item.get('from_url') else None
    return {'id': item['id'], 'url': url, 'from_url': from_url, 'reason': clean_reason(item.get('reason'))}


def _read(path, remove):
    """A JSON file of ours, never through a link; None when there is none or it is not one of ours."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return None
    try:
        info = os.fstat(fd)
        data = os.read(fd, FILE_MAX + 1) if stat.S_ISREG(info.st_mode) and info.st_size <= FILE_MAX else b''
    finally:
        os.close(fd)
    if remove:
        try:
            os.unlink(path)
        except OSError:
            pass
    try:
        return json.loads(data.decode('utf-8')) if data else None
    except (UnicodeDecodeError, ValueError):
        return None


def _write(path, data, owner=None):
    """The whole file under a new random name (never over a link), then moved in place; `owner` (uid, gid) when root
    writes a file the Web user reads."""
    tmp = f'{path}.{secrets.token_hex(6)}.new'
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o644)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(data, handle)
            if owner is not None and hasattr(os, 'fchown'):
                os.fchown(handle.fileno(), owner[0], owner[1])
        os.replace(tmp, path)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def add_ask(folder, item):
    """thinclient-web-bt-host: one ask added to ASKS_FILE in `folder`. False when it is not well formed or too many
    wait already."""
    ask = clean_ask(item)
    if not ask:
        return False
    path = os.path.join(folder, ASKS_FILE)
    current = [a for a in (clean_ask(x) for x in (_read(path, remove=False) or [])) if a]
    if len(current) >= ASKS_MAX:
        return False
    current = [a for a in current if a['id'] != ask['id']] + [ask]
    _write(path, current)
    return True


def take_asks(folder):
    """thinclient-web-ctl: the waiting asks (the file taken away)."""
    data = _read(os.path.join(folder, ASKS_FILE), remove=True)
    return [a for a in (clean_ask(x) for x in (data if isinstance(data, list) else [])[:ASKS_MAX]) if a]


def read_answer(folder, ask_id):
    """thinclient-web-bt-host: the answer to one ask, or None while there is none yet."""
    data = _read(os.path.join(folder, ANSWERS_FILE), remove=False)
    got = data.get(ask_id) if isinstance(data, dict) and isinstance(ask_id, str) else None
    return got if isinstance(got, dict) else None


def write_answer(folder, ask_id, answer, owner=None):
    """thinclient-web-ctl: one answer added to ANSWERS_FILE (the newest ANSWERS_MAX kept)."""
    path = os.path.join(folder, ANSWERS_FILE)
    data = _read(path, remove=False)
    data = {k: v for k, v in (data.items() if isinstance(data, dict) else []) if isinstance(k, str) and ID.match(k)}
    data.pop(ask_id, None)
    data[ask_id] = answer
    _write(path, dict(list(data.items())[-ANSWERS_MAX:]), owner)


def body(ticket, ask):
    """The ERP call's fields (CONTRACT section 16); `from_url` only when a link led there."""
    out = {'ticket': ticket, 'url': ask['url'], 'client': 'thin', 'reason': ask['reason']}
    if ask.get('from_url'):
        out['from_url'] = ask['from_url']
    return out


def read_answer_of(data):
    """The ERP's answer (Frappe's {"message": {...}}) as the page's: {state}, {error} or {result: 'unknown'}."""
    message = data.get('message') if isinstance(data, dict) else None
    if isinstance(message, dict):
        if message.get('ok') is True and message.get('state') in STATES:
            return {'state': message['state']}
        if message.get('ok') is False and message.get('error') in ERRORS:
            return {'error': message['error']}
        if message.get('ok') is False and message.get('error') in FAILED_ERRORS:
            return {'result': 'failed'}
    return {'result': 'unknown'}


def post(origin, ticket, ask, timeout=10, opener=None):
    """One ask to the ERP. The one place the call is made, so a change of its shape is a change here only."""
    if not origin or not ticket:
        return {'result': 'failed'}
    request = urllib.request.Request(origin + API, data=json.dumps(body(ticket, ask)).encode('utf-8'), method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        # 404: the ERP has no such call yet; 403: the ticket refused or the account switched off (as for `blocked`),
        # except `tc_session_ended`, which counts as no connection, as the ERP's 500 `failed` does
        if exc.code not in (403, 404):
            return {'result': 'failed'}
        try:
            refusal = json.loads(exc.read(65536).decode('utf-8') or '{}')
        except (OSError, ValueError, AttributeError):
            refusal = {}
        answer = read_answer_of(refusal)
        return answer if answer.get('result') == 'failed' or 'error' in answer else {'result': 'unknown'}
    except (OSError, ValueError):
        return {'result': 'failed'}
    return read_answer_of(data)


class Asker:
    """thinclient-web-ctl's side: every POLL_SECONDS the waiting asks are taken, sent and answered."""

    def __init__(self, log=print, poster=post):
        self.log, self.poster = log, poster

    def run_once(self, folder, ticket_fn, origin, owner=None, timeout=None):
        """timeout: seconds per ask (the sign-out's last round sends what waits with a shorter wait)."""
        asks = take_asks(folder)
        for ask in asks:
            ticket = ''
            try:
                ticket = ticket_fn() or ''
            except Exception:   # noqa: BLE001 - no ticket: the page says it did not work
                ticket = ''
            if not ticket:
                answer = {'result': 'failed'}
            elif timeout is None:
                answer = self.poster(origin, ticket, ask)
            else:
                answer = self.poster(origin, ticket, ask, timeout=timeout)
            what = answer.get('state') or answer.get('error') or answer.get('result')
            self.log(f'ask: a person asked for a website ({host_of(ask["url"])}): {what}')
            try:
                write_answer(folder, ask['id'], answer, owner)
            except OSError as exc:
                self.log(f'ask: the answer could not be written ({type(exc).__name__})')
        return len(asks)
