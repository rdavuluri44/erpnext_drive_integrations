#!/usr/bin/env python3
"""The mail server's own filter for files in mails (P17): one small service beside the mail server.

The mail server hands every mail to it at the end of DATA (milter protocol; `mail_files.py` arranges that) and acts on
its answer. It does four things, each with its own switch in the ERP (File Link Settings):

* **a mail that arrives:** its files go to the ERP's store, and the mail server's script puts a link in the place of
  each (the archive's copy is made first, so the original stays as it came);
* **a mail one of us sends with files as links:** the recipient's own lines come into the mail;
* **a mail one of us sends to outsiders with a file attached** is refused;
* **a link that opens for our own people only, in a mail to an outsider**, is refused unless the app has asked.

It has no power but to change or refuse the mail in its hands. It keeps nothing: no file, no address, no text. Its log
holds counts and fixed words. When something it needs is not known (the ERP does not answer) the answer is "later" and
the sender's server or the app tries again; no mail and no file is lost here. A mail that is not read exactly as
others read it is left as it is.

Its configuration is a JSON file (`MAIL_FILTER_CONFIG`) made by `integrations/mail/mail_files.py`: `erp` (the ERP's
private address), `site`, `key` (signs every call), `line` (the secret name of the lines for the mail server's script).
"""
import base64
import hashlib
import hmac
import html
import json
import os
import queue
import re
import secrets
import socketserver
import struct
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mime_parts as mime  # noqa: E402

PORT = 7360
API = '/api/method/erpnext_drive_integrations.file_links.'
PART_BYTES = 4 * 1024 * 1024
MAIL_MAX = 110 * 1024 * 1024    # above it a mail is not looked into
FRAME_MAX = 4 * 1024 * 1024
LINES_SECONDS = 10
STORE_SECONDS = 100             # for all calls about one arriving mail; the mail server waits 120
BEAT_SECONDS = 30
CARRIED_MAX = 10000
INSIDE = re.compile(r'/received-file\?id=([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])')
CODE = re.compile(r'[a-z0-9_]{1,40}')
SWITCHES = ('take_files', 'put_links', 'refuse_files', 'check_inside_links')
REFERENCE, CHECKED, FULL_COPY = 'X-Cloud-Files', 'X-Cloud-Inside-Links', 'X-Cloud-Full-Copy'
DRAFT_FILES = 'X-Cloud-Draft-Files'       # the sender's own list of the files, for the drafts and the sent mail; asks for nothing
ENDINGS = {'application/pdf': '.pdf', 'image/jpeg': '.jpg', 'image/png': '.png', 'text/plain': '.txt', 'text/csv': '.csv'}


class Later(Exception):
    """Not now: the sender tries again."""


class Refused(Exception):
    """Never: the message is the fixed code the app reads."""


class Mail:
    def __init__(self):
        self.headers, self.body, self.sender, self.recipients, self.too_large = [], bytearray(), '', [], False

    def header(self, name):
        wanted = name.lower().encode()
        return [value.strip().decode('utf-8', 'replace') for key, value in self.headers if key.lower() == wanted]

    def raw(self):
        return joined(self.headers) + b'\r\n' + bytes(self.body)


def joined(headers):
    return b''.join(key + b': ' + value.strip(b' ') + b'\r\n' for key, value in headers)


class Erp:
    """The signed calls. Nothing of a question or an answer is logged."""

    def __init__(self, config):
        self.base, self.site, self.key = config['erp'].rstrip('/'), config.get('site'), config['key'].encode()

    def good(self, call, question, timeout):
        """The answer; `Refused` with its code, or `Later` for everything that is not a clear answer."""
        body = json.dumps(dict(question, v=1, at=int(time.time()))).encode()
        headers = {'Content-Type': 'application/json',
                   'X-Signature': base64.b64encode(hmac.new(self.key, body, hashlib.sha256).digest()).decode()}
        if self.site:
            headers['X-Frappe-Site-Name'] = self.site
        if timeout <= 0:
            raise Later(call + ' no time left')
        try:
            request = urllib.request.Request(self.base + API + call, data=body, headers=headers)
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                found = json.loads(answer.read(4 * 1024 * 1024))
        except (OSError, ValueError) as error:
            raise Later(call + ' ' + type(error).__name__) from None
        found = found.get('message') if isinstance(found, dict) else None
        if not isinstance(found, dict) or not isinstance(found.get('ok'), bool):
            raise Later(call + ' no answer')
        if found['ok']:
            return found
        code = str(found.get('code') or '')
        code = code if CODE.fullmatch(code) else 'refused'
        if found.get('retry') is False:
            raise Refused(code.replace('_', '-'))
        raise Later(call + ' ' + code)


class Filter:
    def __init__(self, config, erp=None):
        self.erp, self.line = erp or Erp(config), config['line']
        self.settings = None        # what the ERP last said; None until it has answered once
        self.carried, self.wake = queue.Queue(CARRIED_MAX), threading.Event()
        self.work = threading.BoundedSemaphore(3)   # so many mails are looked into at one time
        self.counts, self.lock = {}, threading.Lock()

    # ---------- the ERP's switches, and that we are here ----------

    def beat(self):
        """"The filter is here", the links seen in passing mails, and back the switches. Answers whether the ERP took it."""
        seen = []
        while len(seen) < 200 and not self.carried.empty():
            seen.append(self.carried.get_nowait())
        with self.lock:
            counts, self.counts = self.counts, {}
        try:
            found = self.erp.good('mail_arrivals.beat', {'carried': seen, 'counts': counts}, 20)
            self.settings = {'switches': {name: found['switches'].get(name) is True for name in SWITCHES},
                             'domains': frozenset(str(d).lower() for d in found['domains']),
                             'picture_bytes': int(found['picture_kb']) * 1024}
            return True
        except (Later, Refused, KeyError, TypeError, ValueError, AttributeError) as error:
            for item in seen:
                self.remember(item)
            for name, count in counts.items():
                self.count(name, count)
            say('the ERP did not take the report', type(error).__name__)
            return False

    def beats(self):
        while True:
            taken = self.beat()
            if taken and not self.carried.empty():
                continue
            self.wake.wait(BEAT_SECONDS if taken else 5)
            self.wake.clear()

    def remember(self, item):
        try:
            self.carried.put_nowait(item)
        except queue.Full:
            self.count('carried_lost')

    def count(self, name, more=1):
        with self.lock:
            self.counts[name] = self.counts.get(name, 0) + more

    def switch(self, name):
        if self.settings is None:
            raise Later('the switches are not known yet')
        return self.settings['switches'][name]

    # ---------- one mail ----------

    def decide(self, mail, user):
        """The answer as a list of (command, data) for the mail server, the last one the decision."""
        try:
            with self.work:
                changes = self.sent(mail, user) if user else self.arrived(mail)
            self.count('changed' if changes else 'passed')
            return changes + [(b'c', b'')]
        except Refused as error:
            self.count('refused')
            say('refused', str(error))
            return [(b'y', b'554 5.7.1 ' + str(error).encode() + b'\0')]
        except Later as error:
            self.count('later')
            say('later', str(error))
            return [(b'y', b'451 4.3.0 later\0')]

    def arrived(self, mail):
        """Nothing in the mail itself is changed here: the script does that, after the archive has its copy."""
        if mail.too_large:
            self.count('left_large')
            return []
        raw = mail.raw()
        self.notice(raw, mail)
        try:
            found = mime.parts(raw)
            if mime.whole(found) or mime.sealed_text(raw):
                self.count('left_whole')
                return []
            data = {part.number: mime.content(raw, part) for part in mime.files(raw, found)}
            files = [part for part in found if data.get(part.number)]
            sizes = {part.number: mime.server_size(raw, part) for part in files}
        except mime.Odd:
            self.count('left_odd')
            return []
        if not files or not self.switch('take_files'):
            return []
        changes = []
        for number, (link, name) in self.store(mail, files, data).items():
            line = (f'{sizes[number]} <p><a href="{html.escape(link)}">{html.escape(name)}</a> '
                    f'({size_text(len(data[number]))})</p>')
            changes.append((b'h', f'{self.line}-{number}\0'.encode() + line.encode('ascii', 'xmlcharrefreplace') + b'\0'))
        if changes:
            changes.append((b'h', f'{self.line}\0{len(found)}\0'.encode()))
        return changes

    def store(self, mail, files, data):
        """{part number: (address, name)}; a file the ERP does not take stays in the mail."""
        ends, upload, listed = time.monotonic() + STORE_SECONDS, secrets.token_hex(16), []
        for part in files:
            whole = data[part.number]
            for start in range(0, len(whole), PART_BYTES):
                self.erp.good('mail_arrivals.part', {
                    'upload': upload, 'number': part.number, 'start': start,
                    'data': base64.b64encode(whole[start:start + PART_BYTES]).decode()}, ends - time.monotonic())
            listed.append({'number': part.number, 'name': mime.name(part) or 'file' + ENDINGS.get(part.kind, ''),
                           'size': len(whole), 'sha256': hashlib.sha256(whole).hexdigest()})
        answer = self.erp.good('mail_arrivals.finish', {
            'upload': upload, 'files': listed, 'from': mail.sender, 'recipients': mail.recipients,
            'message_id': message_id(mail)}, ends - time.monotonic())
        try:
            return {int(row['number']): (str(row['address']), str(row['name']))
                    for row in answer['files'] if row.get('address')}
        except (KeyError, TypeError, ValueError, AttributeError):
            raise Later('finish form') from None

    def notice(self, raw, mail, user=''):
        """Links to kept files that travel on in this mail: the ERP keeps the file as long as this mail, and
        a colleague who forwards a file shares it."""
        try:
            texts = [mime.text(raw, part) for part in mime.texts(mime.parts(raw))]
        except mime.Odd:
            texts = [raw.decode('latin-1')]
        links = sorted({hashlib.sha256(ident.encode()).hexdigest() for text in texts for ident in INSIDE.findall(text)})
        if links:
            self.remember({'links': links[:50], 'recipients': mail.recipients, 'by': user})
            self.wake.set()
        return bool(links)

    def outside(self, mail):
        domains = self.settings['domains'] if self.settings else ()
        return any(address.rpartition('@')[2] not in domains for address in mail.recipients)

    def sent(self, mail, user):
        reference, checked, full_copy = (mail.header(name) for name in (REFERENCE, CHECKED, FULL_COPY))
        changes = [(b'm', struct.pack('>I', n) + name.encode() + b'\0\0')
                   for name, values in ((REFERENCE, reference), (CHECKED, checked), (FULL_COPY, full_copy),
                                        (DRAFT_FILES, mail.header(DRAFT_FILES)))
                   for n in range(len(values), 0, -1)]
        outside = self.outside(mail)
        if mail.too_large:
            if reference or (outside and self.switch('refuse_files')):
                raise Refused('attached-files')
            return changes
        raw = mail.raw()
        question = {'sender': user, 'from': mail.sender, 'recipients': mail.recipients, 'message_id': message_id(mail)}
        if outside:
            self.check_attached(raw, question, full_copy)
        if reference:
            if not self.switch('put_links'):
                raise Refused('not-available')
            if len(reference) != 1:
                raise Refused('reference-unknown')
            found = self.erp.good('mail_server.lines', dict(question, reference=reference[0]), LINES_SECONDS)
            body, headers = self.lines(raw, found, outside)
            if body is not None:
                names = {name.lower().encode() for name in headers}
                have = {key.lower() for key, _ in mail.headers}
                for name, value in headers.items():
                    line = f'{name}\0{value}\0'.encode()
                    changes.append((b'm', struct.pack('>I', 1) + line) if name.lower().encode() in have else (b'h', line))
                changes += [(b'b', body[at:at + 65535]) for at in range(0, len(body), 65535)]
                raw = joined([(k, v) for k, v in mail.headers if k.lower() not in names] + [
                    (name.encode(), value.encode()) for name, value in headers.items()]) + b'\r\n' + body
        if self.notice(raw, mail, user) and outside and checked != ['checked'] and self.switch('check_inside_links'):
            raise Refused('inside-link')
        return changes

    def check_attached(self, raw, question, full_copy):
        found = mime.attached(raw)
        if not found or not self.switch('refuse_files'):
            return
        found = [(name, data) for name, _, data, inside in found
                 if not (inside and len(data) <= self.settings['picture_bytes'])]
        if not found:
            return
        if len(full_copy) != 1:
            raise Refused('attached-files')
        self.erp.good('mail_server.lines', dict(question, full_copy=full_copy[0], attachments=[
            {'name': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()} for name, data in found]),
            LINES_SECONDS)

    @staticmethod
    def lines(raw, found, outside):
        """(new body or None, headers of the mail to change): the recipient's lines in the place of the app's block."""
        try:
            replace = {'text/plain': found['replace']['text'], 'text/html': found['replace']['html']}
            blocks = {kind: tuple(str(row[k]).replace('\r\n', '\n') for k in ('find', 'put')) for kind, row in replace.items()}
            swaps = [(str(row['find']), str(row['put'])) for row in found.get('swap') or []] if outside else []
        except (KeyError, TypeError):
            raise Later('lines form') from None
        try:
            parts = mime.parts(raw)
            if mime.whole(parts) or mime.sealed_text(raw):
                raise Refused('cannot-change')
            texts = [(part, mime.text(raw, part).replace('\r\n', '\n')) for part in mime.texts(parts)]
        except mime.Odd:
            raise Refused('cannot-change') from None
        if any(find for find, _ in blocks.values()) and not texts:
            raise Refused('block-missing')
        changed = []
        for part, old in texts:
            new, (find, put) = old, blocks[part.kind]
            if find:
                before, there, after = new.rpartition(find)
                if not there:
                    raise Refused('block-missing')
                new = before + put + after
            for inside, own in swaps:
                if part.kind == 'text/html':
                    new, own = new.replace(html.escape(inside), html.escape(own)), html.escape(own)
                new = new.replace(inside, own)
            if new != old:
                changed.append((part, new))
        return mime.with_texts(raw, changed) if changed else (None, {})


def message_id(mail):
    return (mail.header('Message-ID') or [''])[0].strip('<> ')[:900]


def size_text(size):
    return f'{size / 1048576:.1f} MB' if size >= 1048576 else f'{max(1, round(size / 1024))} KB'


def say(what, detail=''):
    print(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), what, detail, flush=True)


class Session(socketserver.BaseRequestHandler):
    """One conversation with the mail server (milter protocol, version 6). What is not understood closes it, and the
    mail server then answers the sender "later"."""

    def setup(self):
        self.request.settimeout(300)

    def read(self, count):
        data = bytearray()
        while len(data) < count:
            piece = self.request.recv(min(1 << 20, count - len(data)))
            if not piece:
                raise ConnectionError
            data += piece
        return bytes(data)

    def answer(self, code, data=b''):
        self.request.sendall(struct.pack('>I', len(data) + 1) + code + data)

    def handle(self):
        try:
            self.talk()
        except (OSError, struct.error):
            pass
        except Exception as error:  # noqa: BLE001 - the connection closes, so the mail is tried again; no text of it here
            say('a mail could not be handled', type(error).__name__)

    def talk(self):
        mail, macros = Mail(), {}
        while True:
            size, = struct.unpack('>I', self.read(4))
            if not 1 <= size <= FRAME_MAX:
                raise ConnectionError
            frame = self.read(size)
            code, data = frame[:1], frame[1:]
            if code == b'O':
                # Version 6; may add headers, change the body, change headers; takes every step of the protocol.
                self.answer(b'O', struct.pack('>III', 6, 0x01 | 0x02 | 0x10, 0))
            elif code == b'D':
                words = data[1:].split(b'\0')
                macros.update(zip(words[::2], words[1::2]))
            elif code == b'Q':
                return
            elif code == b'A':
                mail = Mail()
            elif code == b'E':
                user = macros.get(b'{auth_authen}', b'').decode('utf-8', 'replace').strip().lower()
                for command, value in self.server.filter.decide(mail, user):
                    self.answer(command, value)
                mail = Mail()
            else:
                self.step(code, data, mail)
                self.answer(b'c')

    @staticmethod
    def step(code, data, mail):
        if code == b'M':
            mail.__init__()
            mail.sender = address(data)
        elif code == b'R':
            mail.recipients.append(address(data))
        elif code == b'L':
            key, value = data.split(b'\0')[:2]
            mail.headers.append((key, value))
        elif code == b'B' and not mail.too_large:
            mail.body += data
            if len(mail.body) > MAIL_MAX:
                mail.too_large, mail.body = True, bytearray()


def address(data):
    return data.split(b'\0')[0].decode('utf-8', 'replace').strip('<> ').lower()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(config, host='0.0.0.0', port=PORT, erp=None):
    server = Server((host, port), Session)
    server.filter = Filter(config, erp)
    return server


def main():
    with open(os.environ.get('MAIL_FILTER_CONFIG', '/run/secrets/mail-filter.json'), encoding='utf-8') as handle:
        config = json.load(handle)
    if not config.get('key'):
        say('not set up yet (integrations/mail/mail_files.py)')
        while True:
            time.sleep(3600)
    server = serve(config)
    threading.Thread(target=server.filter.beats, daemon=True).start()
    say('ready')
    server.serve_forever()


if __name__ == '__main__':
    main()
