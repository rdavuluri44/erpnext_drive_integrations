#!/usr/bin/env python3
"""Our filter in front of the chat alert gateway (P146, C7; owner, 1 December 2026; register CHAT-15).

Only a room's and an event's IDs, the unread counts and the phone's own push details may reach Google. Synapse
leaves a message's body out (`push.include_content: false`), but to a pusher that did not ask for `event_id_only` it
still sends the sender, their display name and the room's name. A phone app chooses that format itself, so the
server cannot rely on it: this filter receives every alert Synapse sends, keeps only the fields below and passes
the rest of the way to Sygnal. Sygnal is on a network of its own (`alerts-inner`) that Synapse is not on, so an app
cannot register Sygnal's address to go around the filter.

It runs in the Sygnal image we already pin (its Python, standard library only), as an unprivileged user on a
read-only file system. It logs no content and no address, only the method and the status.
"""
import json
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PATH = '/_matrix/push/v1/notify'
UPSTREAM = 'http://alerts-sygnal:5000' + PATH
PORT = 5000
LIMIT = 64 * 1024
TIMEOUT = 10
NOTIFICATION_KEEP = ('event_id', 'room_id', 'counts', 'prio', 'devices')
COUNTS_KEEP = ('unread', 'missed_calls')
DEVICE_KEEP = ('app_id', 'pushkey', 'pushkey_ts', 'data', 'tweaks')
# What the app put in its pusher's data that the gateway uses; the address Synapse called is not passed on.
DATA_KEEP = ('format', 'default_payload')


def strip(body):
    """The alert as Sygnal may see it. Raises ValueError for anything that is not an alert."""
    notification = body.get('notification') if isinstance(body, dict) else None
    if not isinstance(notification, dict) or not isinstance(notification.get('devices'), list):
        raise ValueError('not an alert')
    kept = {key: notification[key] for key in NOTIFICATION_KEEP if key in notification}
    counts = kept.get('counts')
    if isinstance(counts, dict):
        kept['counts'] = {key: counts[key] for key in COUNTS_KEEP if isinstance(counts.get(key), int)}
    else:
        kept.pop('counts', None)
    devices = []
    for device in notification['devices']:
        if not isinstance(device, dict):
            continue
        one = {key: device[key] for key in DEVICE_KEEP if key in device}
        if isinstance(one.get('data'), dict):
            one['data'] = {key: one['data'][key] for key in DATA_KEEP if key in one['data']}
        devices.append(one)
    kept['devices'] = devices
    for key in ('event_id', 'room_id', 'prio'):
        if key in kept and not isinstance(kept[key], str):
            del kept[key]
    return {'notification': kept}


class Handler(BaseHTTPRequestHandler):
    server_version = 'alerts-filter'
    sys_version = ''

    def answer(self, status, payload):
        data = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # noqa: N802 (the library's name)
        if self.path == '/health':
            self.answer(200, {'ok': True})
        else:
            self.answer(404, {'errcode': 'M_NOT_FOUND'})

    def do_POST(self):  # noqa: N802
        if self.path != PATH:
            self.answer(404, {'errcode': 'M_NOT_FOUND'})
            return
        try:
            length = int(self.headers.get('Content-Length') or 0)
        except ValueError:
            length = -1
        if not 0 < length <= LIMIT:
            self.answer(400, {'errcode': 'M_BAD_JSON'})
            return
        try:
            alert = strip(json.loads(self.rfile.read(length)))
        except (ValueError, RecursionError):
            self.answer(400, {'errcode': 'M_BAD_JSON'})
            return
        request = urllib.request.Request(UPSTREAM, data=json.dumps(alert).encode(), method='POST',
                                         headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
                status, data = response.status, response.read(LIMIT)
        except urllib.error.HTTPError as error:
            status, data = error.code, error.read(LIMIT)
        except OSError:
            self.answer(502, {'errcode': 'M_UNKNOWN'})
            return
        try:
            payload = json.loads(data or b'{}')
        except ValueError:
            payload = {}
        # Sygnal answers {"rejected": [push keys]}; nothing else is passed back.
        rejected = payload.get('rejected') if isinstance(payload, dict) else None
        self.answer(status, {'rejected': [key for key in rejected if isinstance(key, str)]}
                    if isinstance(rejected, list) else {})

    def log_message(self, format, *args):  # noqa: A002 (the library's name)
        # Only the method and the status: no address, no path parameters, no content.
        if len(args) >= 2:
            sys.stdout.write('%s %s\n' % (str(args[0]).split(' ')[0], args[1]))
            sys.stdout.flush()


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        # The library would print the caller's address and a traceback; say only that a request failed.
        failure = sys.exc_info()[0]
        sys.stdout.write('request failed: %s\n' % (failure.__name__ if failure else 'unknown'))
        sys.stdout.flush()


def main():
    server = Server(('0.0.0.0', PORT), Handler)
    server.serve_forever()


if __name__ == '__main__':
    main()
