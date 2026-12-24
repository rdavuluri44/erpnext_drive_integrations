"""Addresses a listed site's page needed and the Web window's policy refused (P374; owner, 24 December 2026: "if the
site is blocked on user for want of dependent site, its captured and shown on admin panel so admin can add it", then
"go").

The Web window's own extension counts each refused request a listed site's own page made (never a page the person
typed or followed, never a request from another host's page): the host name, the site, how many times and when. Its
native helper (thinclient-web-bt-host, inside the Web browser's sandbox, as tcweb) adds the counts to FILE_NAME in the
Web browser's runtime folder. thinclient-web-ctl (root) takes that file every few seconds, keeps the counts in memory
and sends them to the ERP with the Work session's ticket, the same way the session's beats and LocalSend's transfer
reports go (thinclient-profile-ctl's "work-ticket"; the ERP checks the ticket and keeps no name: only the address,
the site, the count and the time). Nothing is shown to the person. Written with AI assistance (Claude).
"""
import json
import os
import re
import stat
import urllib.error
import urllib.request

FILE_NAME = 'blocked.json'          # in the Web browser's runtime folder (XDG_RUNTIME_DIR)
FILE_MAX = 64 * 1024                # a larger file is dropped unread
ITEMS_MAX = 200                     # addresses kept at once; more are dropped
COUNT_MAX = 1000000
API = '/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.blocked'
SEND_SECONDS = 60                   # how often waiting counts are sent
HOST = re.compile(r'^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$')
SITE = re.compile(r'^[a-z][a-z0-9-]{0,31}$')
IPV4 = re.compile(r'^[0-9.]+$')


def clean(items):
    """The well-formed entries of a list from the sandbox: [{site, host, count, last}]."""
    out = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        site, host, count, last = item.get('site'), item.get('host'), item.get('count'), item.get('last')
        if not (isinstance(site, str) and SITE.match(site) and isinstance(host, str) and HOST.match(host)
                and not IPV4.match(host)):
            continue
        if isinstance(count, bool) or not isinstance(count, int) or count < 1:
            continue
        if isinstance(last, bool) or not isinstance(last, int) or last < 0:
            continue
        out.append({'site': site, 'host': host, 'count': min(count, COUNT_MAX), 'last': last})
        if len(out) >= ITEMS_MAX:
            break
    return out


def merge(into, items):
    """Add the counts of `items` to the dict `into` ({(site, host): {...}}); at most ITEMS_MAX addresses."""
    for item in clean(items):
        key = (item['site'], item['host'])
        got = into.get(key)
        if got:
            got['count'] = min(got['count'] + item['count'], COUNT_MAX)
            got['last'] = max(got['last'], item['last'])
        elif len(into) < ITEMS_MAX:
            into[key] = dict(item)
    return into


def add_to_file(folder, items):
    """thinclient-web-bt-host: the new counts added to FILE_NAME in `folder` (written whole, then moved in place)."""
    path = os.path.join(folder, FILE_NAME)
    current = {}
    merge(current, read_file(path, remove=False))
    merge(current, items)
    tmp = path + '.new'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(list(current.values()), handle)
    os.replace(tmp, path)
    return path


def read_file(path, remove=True):
    """The file's entries (and, with remove, the file taken away), never following a link; [] when there is none or
    it is not one of ours."""
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    try:
        fd = os.open(path, flags)
    except OSError:
        return []
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > FILE_MAX:
            data = b''
        else:
            data = os.read(fd, FILE_MAX + 1)
    finally:
        os.close(fd)
    if remove:
        try:
            os.unlink(path)
        except OSError:
            pass
    try:
        return clean(json.loads(data.decode('utf-8'))) if data else []
    except (UnicodeDecodeError, ValueError):
        return []


def post(origin, ticket, items, timeout=10, opener=None):
    """One report to the ERP: 'ok', 'drop' (refused for good) or 'retry' (no answer, a server error)."""
    if not origin or not ticket:
        return 'retry'
    body = json.dumps({'ticket': ticket, 'items': items}).encode('utf-8')
    request = urllib.request.Request(origin + API, data=body, method='POST',
                                     headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
    try:
        with (opener or urllib.request.urlopen)(request, timeout=timeout) as answer:
            data = json.loads(answer.read(65536).decode('utf-8') or '{}')
    except urllib.error.HTTPError as exc:
        return 'drop' if exc.code in (400, 403, 404, 409, 410, 417) else 'retry'
    except (OSError, ValueError):
        return 'retry'
    message = data.get('message') if isinstance(data, dict) else None
    return 'ok' if isinstance(message, dict) and message.get('ok') else 'drop'


class Reporter:
    """thinclient-web-ctl's side: collect() takes the sandbox's file; send() sends what waits, with the Work session's
    ticket. Thread-safe enough for one collecting tick and one sending thread (the dict is swapped under a lock)."""

    def __init__(self, lock):
        self.lock = lock
        self.pending = {}

    def collect(self, folder):
        items = read_file(os.path.join(folder, FILE_NAME))
        if items:
            with self.lock:
                merge(self.pending, items)
        return len(items)

    def send(self, ticket, origin, poster=post):
        with self.lock:
            items, self.pending = list(self.pending.values()), {}
        if not items:
            return 'ok'
        result = poster(origin, ticket, items)
        if result == 'retry':
            with self.lock:
                merge(self.pending, items)
        return result
