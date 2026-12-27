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
import threading
import time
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
ROUND_SECONDS = 30                  # one round of asks in all (each ask's own wait, the name lookup too, inside it)
# What the page shows for each answer (web-extension/blocked.js maps these to the agreed texts):
STATES = ('sent', 'waiting', 'allowed', 'never')
ERRORS = ('no_reason', 'too_many', 'not_address')
# 'unknown': a 404 (the ERP does not have the call yet), a 403 other than `tc_session_ended` (the ticket refused, the
# account switched off) or an answer we do not know: the page stays as it is.
# 'failed' only when it is certain nothing was kept (the page's TEXTS.failed, "Could not send. Nothing was sent."): no
# ticket (nothing sent), no connection at all (refused, a name not found, the network down, a connect that timed out,
# the secure connection not made), the ERP's 500 `failed`, 403 `tc_session_ended`, 429 (refused before it was looked
# at), 503 `ws_unavailable`.
# 'unsure' when the request went out and no usable answer came (a read that timed out, a connection cut while waiting,
# a 502, 504 or other server error from a proxy, a 503 without `ws_unavailable`, an answer that is not JSON): no
# sentence, the question stands again with the reason kept (a second ask for the same site does no harm: the server
# answers `waiting`). (Coordinator, 27 December 2026, as the Windows client and the Desk do.)
FAILED_ERRORS = ('failed', 'tc_session_ended', 'ws_unavailable')
FAILED_STATUS = (429, 500)          # refused or rolled back by the ERP itself: nothing kept, whatever the body says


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


def without_words(url):
    """A DuckDuckGo page (results, search form) as its host alone, never the words searched for (27 December 2026, as
    the extension and the Windows client do)."""
    host = host_of(url) if url else ''
    return f'https://{host}/' if host == 'duckduckgo.com' or host.endswith('.duckduckgo.com') else url


def clean_ask(item):
    """A well-formed ask from the sandbox, {id, url, from_url, reason}, or None."""
    if not isinstance(item, dict) or not isinstance(item.get('id'), str) or not ID.match(item['id']):
        return None
    url = without_words(clean_url(item.get('url')))
    if not url:
        return None
    from_url = without_words(clean_url(item.get('from_url'))) if item.get('from_url') else None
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
    """thinclient-web-ctl: the waiting asks (the file taken away). It is first moved to a name of its own in the same
    folder, then read and removed: an asks file written meanwhile is a new file and waits for the next round."""
    taken = os.path.join(folder, f'.asks-{secrets.token_hex(8)}.taken')
    try:
        os.rename(os.path.join(folder, ASKS_FILE), taken)
    except OSError:
        return []
    data = _read(taken, remove=True)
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
            try:
                data = json.loads(answer.read(65536).decode('utf-8') or '{}')
            except (OSError, ValueError):
                return {'result': 'unsure'}     # it went out; the answer did not come whole
    except urllib.error.HTTPError as exc:
        return http_answer(exc)
    except urllib.error.URLError:
        # no connection at all: refused, a name not found, the network down, a connect that timed out, no secure
        # connection; urllib raises these before the request is sent
        return {'result': 'failed'}
    except (OSError, ValueError):
        return {'result': 'unsure'}             # a read that timed out, a connection cut while waiting
    return read_answer_of(data)


def http_answer(exc):
    """An HTTP refusal as the page's answer: 404 and a 403 other than `tc_session_ended` keep the page as it is
    ('unknown'); 429, 500 and the ERP's own refusals that keep nothing are 'failed'; every other refusal (a proxy's 502
    or 504, a 503 without `ws_unavailable`) is 'unsure'."""
    try:
        refusal = json.loads(exc.read(65536).decode('utf-8') or '{}')
    except (OSError, ValueError, AttributeError, TypeError):
        refusal = {}
    answer = read_answer_of(refusal)
    if exc.code in FAILED_STATUS:
        return {'result': 'failed'}
    if exc.code in (403, 404):
        return answer if answer.get('result') == 'failed' or 'error' in answer else {'result': 'unknown'}
    if exc.code == 503 and answer.get('result') == 'failed':
        return answer                           # 503 `ws_unavailable`: the ERP refused it before keeping anything
    return {'result': 'unsure'}


class Asker:
    """thinclient-web-ctl's side: every POLL_SECONDS the waiting asks are taken, sent and answered. A round ends by
    `deadline` (ROUND_SECONDS in all) or as soon as `stop` is set (the sign-out, the idle wipe): an ask it did not send
    is answered 'failed' (nothing sent); one that went out and has no answer yet, 'unsure'."""

    def __init__(self, log=print, poster=post):
        self.log, self.poster = log, poster
        self.stop = threading.Event()

    def _post(self, origin, ticket, ask, timeout, until):
        """The call in a thread of its own, so nothing (not even the name lookup, which no timeout covers) holds the
        round past `until` or past `stop`."""
        got = {}

        def call():
            try:
                got['answer'] = self.poster(origin, ticket, ask) if timeout is None else \
                    self.poster(origin, ticket, ask, timeout=timeout)
            except Exception:   # noqa: BLE001 - a fault of the call: it may have gone out
                got['answer'] = {'result': 'unsure'}
        worker = threading.Thread(target=call, daemon=True)
        worker.start()
        while worker.is_alive() and time.monotonic() < until and not self.stop.is_set():
            worker.join(0.1)
        return got.get('answer') or {'result': 'unsure'}

    def run_once(self, folder, ticket_fn, origin, owner=None, timeout=None, total=ROUND_SECONDS):
        """timeout: seconds per ask (the sign-out's last round sends what waits with a shorter wait); total: the whole
        round."""
        until = time.monotonic() + total
        asks = take_asks(folder)
        for ask in asks:
            left = until - time.monotonic()
            ticket = ''
            if left > 0 and not self.stop.is_set():
                try:
                    ticket = ticket_fn() or ''
                except Exception:   # noqa: BLE001 - no ticket: the page says it did not work
                    ticket = ''
            if not ticket or left <= 0 or self.stop.is_set():
                answer = {'result': 'failed'}        # not sent
            else:
                wait = left if timeout is None else min(timeout, left)
                answer = self._post(origin, ticket, ask, None if timeout is None else wait, time.monotonic() + wait)
            what = answer.get('state') or answer.get('error') or answer.get('result')
            self.log(f'ask: a person asked for a website ({host_of(ask["url"])}): {what}')
            try:
                write_answer(folder, ask['id'], answer, owner)
            except OSError as exc:
                self.log(f'ask: the answer could not be written ({type(exc).__name__})')
        return len(asks)
