#!/usr/bin/env python3
"""The mail server's own filter for files in mails (P17): one small service beside the mail server.

The mail server hands every mail to it at the end of DATA (milter protocol; `mail_files.py` arranges that) and acts on
its answer. It does six things, each with its own switch in the ERP (File Link Settings; the refused files: the table File Rule):

* **a mail that arrives:** its files go to the ERP's store, and the mail server's script puts a link in the place of
  each (the archive's copy is made first, so the original stays as it came);
* **a mail with a file nobody can send** (`file_rule.py`: a program, a locked file), arriving or sent by us, is refused, whether files are
  taken or not and also while the ERP does not answer; for an arriving one the ERP is asked only whether it is a virus, which has an answer of its own;
* **a mail one of us sends with files as links:** the recipient's own lines come into the mail;
* **a mail one of us sends with a file attached** is refused: one switch for mails to outsiders, one for mails to colleagues;
* **a link that opens for our own people only, in a mail to an outsider**, is refused unless the app has asked;
* **a new mail that goes only to colleagues** is refused or let through as the ERP says (`inside_mail`).

It has no power but to change or refuse the mail in its hands. It keeps no file, no address and no text; on its disk are
only the switches the ERP last said. Its log holds counts and fixed words.

Every mail passes here, so no mail may hold up the others:

* each mail is read by a program of its own (`reader.py`) with a limit of memory and time;
* everything about one mail ends within `ALL_SECONDS`, the waiting for a place too. Sent mails, arriving mails with files and
  the other arriving mails wait each for places of their own;
* an arriving mail that is too much, cannot be read or meets a mistake of ours passes whole, and is counted;
* a sent mail that has files as links, or that a switched-on rule must look at, never passes unseen: "later", or refused;
* while every switch is off and the table refuses nothing, the mail server is told that no mail need be shown at all.

When the ERP does not answer about an arriving file or a sent mail, the answer is "later" and the sender's server or the app
tries again; no mail and no file is lost here. A mail that is not read exactly as others read it is left as it is.

Its configuration is a JSON file (`MAIL_FILTER_CONFIG`) made by `integrations/mail/mail_files.py`: `erp` (the ERP's
private address), `site`, `key` (signs every call), `line` (the secret name of the lines for the mail server's script).
"""
import base64
import collections
import email.utils
import hashlib
import hmac
import html
import http.client
import json
import os
import queue
import re
import secrets
import select
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import file_rule  # noqa: E402
import mime_parts  # noqa: E402

PORT = 7360
API = '/api/method/erpnext_drive_integrations.file_links.'
PART_BYTES = 4 * 1024 * 1024
MAIL_MAX = 110 * 1024 * 1024    # above it a mail is not looked into
FRAME_MAX = 4 * 1024 * 1024
LINES_SECONDS = 10
ALL_SECONDS = 100               # for everything about one mail; the mail server waits 120
PLACE_SECONDS = 20              # of these, for a free place
TRIES = 3                       # an arriving mail whose files never fit into the time passes whole at this try
READER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'reader.py')
MB = 1024 * 1024
SMALL = MB                      # a mail up to this size has room to be read whatever large mails are being read
# The container has 1 GB: mails held 200, large ones being read 450, six small ones 53 each (48 and five times the mail).
HELD_MAX, WORK_MAX, READ_BASE, READ_TIMES = 200 * MB, 450 * MB, 48 * MB, 5
READ_SECONDS, READ_SECONDS_MB = 5, 0.3
READ_SECONDS_SENT = 30          # a person waits, and the mail may not leave unseen
CACHE = '/tmp/mail-filter'      # in memory: the image has no compiled files, and compiling them for every mail takes longer than the mail
PLACES = {'sent': 2, 'files': 2, 'light': 2}    # so many mails of each sort are read at one time
BEAT_SECONDS = 30
CARRIED_MAX = 10000
LEFT_MAX = 20000                # sent mails with a file that are known when a delivery report comes back; none after a restart
CARRIED_TRIES = 20              # so often a link that went on is told again when the ERP could not note it
CODE = re.compile(r'[a-z0-9_]{1,40}')
FORWARD = re.compile(r'(?i)\s*(?:fwd?|wg|tr|rv)\s*:')
SWITCHES = ('take_files', 'put_links', 'refuse_files', 'check_inside_links', 'refuse_files_inside', 'inside_mail')
ATTACHED, ATTACHED_INSIDE = 'attached-files', 'attached-inside Send the file as a link.'     # any mail program shows this sentence
INSIDE_MAIL = 'internal-mail Write to colleagues in Chat.'
PROGRAM = "Programs can't be sent to us by email."      # the whole answer: the sender is a stranger, and no app reads a code here
KIND = re.compile(r'[a-z0-9-]{1,20}')
PROGRAM_SECONDS = 30            # so long the ERP may take to say whether a program is a virus
INSIDE_SECONDS = 5
INSIDE_COUNTS = {'refused': 'inside_refused', 'warn': 'inside_sent', 'allowed': 'inside_allowed', 'mixed': 'inside_mixed',
                 'unknown': 'inside_unchecked'}
NOT_AT_ALL = 0x01 | 0x02 | 0x04 | 0x08 | 0x10 | 0x20 | 0x40 | 0x200     # milter: show nothing of a mail
REFERENCE, CHECKED, FULL_COPY = 'X-Cloud-Files', 'X-Cloud-Inside-Links', 'X-Cloud-Full-Copy'
FORWARDED = 'X-Cloud-Forwarded'           # our apps say so of a forward; an answer has the usual In-Reply-To
DRAFT_FILES = 'X-Cloud-Draft-Files'       # the sender's own list of the files, for the drafts and the sent mail; asks for nothing
FILES = re.compile(rb'(?i)name[*0-9\s]*=|disposition:\s*attachment|content-type:(?!\s*(?:text|multipart)/)')     # what a mail with an attached file has somewhere
ENDINGS = {'application/pdf': '.pdf', 'image/jpeg': '.jpg', 'image/png': '.png', 'text/plain': '.txt', 'text/csv': '.csv'}


class Later(Exception):
    """Not now: the sender tries again."""


class Refused(Exception):
    """Never: the message is the fixed code the app reads."""


class NotAllowed(Refused):
    """A file nobody can send is attached. `kind` is a kind of `file_rule`, the message what it is, for the log and the counts."""

    def __init__(self, kind, detail):
        super().__init__(detail if KIND.fullmatch(detail) else 'other')
        self.kind = kind


class TooSlow(Later):
    """The time for this mail is over."""


class Gone(Exception):
    """The mail server has hung up; nobody waits for this answer."""


class Left(Exception):
    """This mail is not looked into to the end. The word says why and is counted."""

    def __init__(self, word):
        super().__init__(word)
        self.word = word


class Mail:
    """One mail. Its bytes are in a file in memory that `reader.py` gets, not in this process."""

    def __init__(self, room=None):
        self.headers, self.sender, self.recipients = [], '', []
        self.room, self.file, self.size, self.missing, self.heads = room, None, 0, None, 0

    def add(self, data):
        if self.missing:
            return
        if self.file is None:
            data = joined(self.headers) + b'\r\n' + data
        if self.size + len(data) > MAIL_MAX:
            self.leave('large')
        elif self.room and not self.room.hold(len(data)):
            self.leave('busy')
        else:
            self.size += len(data)
            self.file = self.file or in_memory()
            self.file.write(data)

    def leave(self, word):
        self.close()
        self.missing = word

    def close(self):
        if self.file:
            self.file.close()
        if self.room:
            self.room.give(self.size)
        self.file, self.size = None, 0

    def header(self, name):
        wanted = name.lower().encode()
        return [value.strip().decode('utf-8', 'replace') for key, value in self.headers if key.lower() == wanted]


def in_memory():
    if hasattr(os, 'memfd_create'):
        return os.fdopen(os.memfd_create('mail'), 'w+b', buffering=0)
    return tempfile.TemporaryFile(buffering=0)


class Room:
    """How many mails are read at one time, and how much memory all of them have."""

    def __init__(self):
        self.free, self.held, self.work = dict(PLACES), 0, 0
        self.change = threading.Condition()

    def hold(self, size):
        with self.change:
            if self.held + size > HELD_MAX:
                return False
            self.held += size
            return True

    def give(self, size):
        with self.change:
            self.held -= size
            self.change.notify_all()

    def take(self, sort, memory, ends, gone):
        with self.change:
            while not self.free[sort] or self.work + memory > WORK_MAX:
                if gone():
                    raise Gone
                if time.monotonic() >= ends:
                    raise Left('busy')
                self.change.wait(0.25)
            self.free[sort] -= 1
            self.work += memory

    def leave(self, sort, memory):
        with self.change:
            self.free[sort] += 1
            self.work -= memory
            self.change.notify_all()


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
            raise TooSlow(call + ' no time left')
        try:
            request = urllib.request.Request(self.base + API + call, data=body, headers=headers)
            with urllib.request.urlopen(request, timeout=timeout) as answer:
                found = json.loads(answer.read(4 * 1024 * 1024))
        except (OSError, ValueError, http.client.HTTPException) as error:
            slow = isinstance(error, TimeoutError) or isinstance(getattr(error, 'reason', None), TimeoutError)
            raise (TooSlow if slow else Later)(call + ' ' + type(error).__name__) from None
        return self.told(found.get('message') if isinstance(found, dict) else None, call)

    @staticmethod
    def told(found, call):
        if not isinstance(found, dict) or not isinstance(found.get('ok'), bool):
            raise Later(call + ' no answer')
        if found['ok']:
            return found
        code = str(found.get('code') or '')
        code = code if CODE.fullmatch(code) else 'refused'
        if code == 'limit':
            raise Left('limit')
        if found.get('retry') is False and code in file_rule.KINDS:
            raise NotAllowed(code, str(found.get('kind') or ''))
        if found.get('retry') is False:
            raise Refused(code.replace('_', '-'))
        raise Later(call + ' ' + code)


class Filter:
    def __init__(self, config, erp=None):
        self.erp, self.line = erp or Erp(config), config['line']
        self.state = config.get('state')        # a file for the last known switches
        self.key = hashlib.sha256(config.get('key', '').encode()).hexdigest()[:12]
        self.carried, self.wake, self.room = queue.Queue(CARRIED_MAX), threading.Event(), Room()
        self.counts, self.totals, self.tries, self.left = {}, {}, collections.OrderedDict(), collections.OrderedDict()
        self.lock = threading.Lock()
        self.settings = self.last_known()       # None: the ERP has never answered

    # ---------- the ERP's switches, and that we are here ----------

    def last_known(self):
        try:
            with open(self.state, encoding='utf-8') as handle:
                return self.form(json.load(handle))
        except (OSError, TypeError, ValueError, KeyError, AttributeError):
            return None

    @staticmethod
    def form(found):
        return {'switches': {name: found['switches'].get(name) is True for name in SWITCHES},
                'domains': frozenset(str(d).lower() for d in found['domains']), 'picture_kb': int(found['picture_kb']),
                'may_attach': frozenset(str(d).lower() for d in found.get('may_attach') or ()),
                'refused': sorted(set(found.get('refused', file_rule.DEFAULT)) & set(file_rule.KINDS)),
                'more': [str(end) for end in found.get('more') or ()]}

    def keep(self):
        """`at`: when the ERP last took our report; `key`: which key it was signed with. `mail_files.py` reads this."""
        if not self.state:
            return
        with self.lock:
            totals = dict(self.totals)
        try:
            with open(self.state + '.new', 'w', encoding='utf-8') as out:
                json.dump(dict(self.settings, domains=sorted(self.settings['domains']), may_attach=sorted(self.settings['may_attach']),
                               at=int(time.time()), key=self.key, counts=totals), out)
            os.replace(self.state + '.new', self.state)
        except OSError as error:
            say('the switches could not be kept', type(error).__name__)

    def beat(self):
        """"The filter is here", the links seen in passing mails, and back the switches. Answers whether the ERP took all of it."""
        seen = []
        while len(seen) < 200 and not self.carried.empty():
            seen.append(self.carried.get_nowait())
        with self.lock:
            counts, self.counts = self.counts, {}
        try:
            answer = self.erp.good('mail_arrivals.beat', {'carried': seen, 'counts': counts}, 20)
            self.settings, again = self.form(answer), {int(n) for n in answer.get('again') or []}
        except Exception as error:  # noqa: BLE001 - whatever it is, we ask again
            for item in seen:
                self.remember(item)
            for name, count in counts.items():
                self.count(name, count, False)
            say('the ERP did not take the report', type(error).__name__)
            return False
        self.keep()
        for n in again & set(range(len(seen))):
            seen[n]['tries'] = seen[n].get('tries', 0) + 1
            if seen[n]['tries'] < CARRIED_TRIES:
                self.remember(seen[n])
            else:
                self.count('carried_lost')
        return not again

    def beats(self):
        while True:
            try:
                taken = self.beat()
                if taken and not self.carried.empty():
                    continue
            except Exception as error:  # noqa: BLE001 - without this thread nobody would know the switches any more
                taken = False
                say('the report failed', type(error).__name__)
            self.wake.wait(BEAT_SECONDS if taken else 5)
            self.wake.clear()

    def remember(self, item):
        try:
            self.carried.put_nowait(item)
        except queue.Full:
            self.count('carried_lost')

    def count(self, name, more=1, new=True):
        with self.lock:
            self.counts[name] = self.counts.get(name, 0) + more
            if new:
                self.totals[name] = self.totals.get(name, 0) + more

    def on(self, *names):
        return bool(self.settings) and any(self.settings['switches'][name] for name in names)

    def idle(self):
        """Every switch is known to be off: no mail need be shown to us. The mail server's own script still refuses a mail
        of ours that has files as links."""
        return self.settings is not None and not self.on(*SWITCHES) and not self.settings['refused']

    def rule(self):
        """The table of files nobody can send, as the reader takes it; the one that ships until the ERP has told its own."""
        known = self.settings or {'refused': sorted(file_rule.DEFAULT), 'more': []}
        return {'refused': known['refused'], 'more': known['more']}

    # ---------- one mail ----------

    def decide(self, mail, user, gone=lambda: False):
        """The answer as a list of (command, data) for the mail server, the last one the decision."""
        ends = time.monotonic() + ALL_SECONDS
        own = self.own_headers(mail) if user else []
        try:
            mail.add(b'')
            if user:
                self.leaves(mail)
            changes = own + self.sent(mail, user, ends, gone) if user else self.arrived(mail, ends, gone)
            self.count('changed' if changes else 'passed')
            return changes + [(b'c', b'')]
        except NotAllowed as error:
            self.count(f'refused_{error.kind}')
            self.count(f'refused_{error.kind}_{error}')
            return self.refuse(self.sentence(error.kind, user), f'{error.kind} {error}')
        except Refused as error:
            return self.refuse(str(error))
        except Gone:
            self.count('gone')
            raise ConnectionError from None
        except Later as error:
            if user or not isinstance(error, TooSlow) or not self.tried(mail):
                self.count('later')
                say('later', str(error))
                return [(b'y', b'451 4.3.0 later\0')]
            word = 'late'
        except Left as error:
            word = error.word
        except Exception as error:  # noqa: BLE001 - a mistake of ours; the mail would meet it again at every try
            say('a mail could not be handled', type(error).__name__)
            word = 'error'
        # `unknown`: it was looked at with the table that ships, and no switch had been told yet.
        if user and word != 'unknown' and self.needed(mail, user):
            if word != 'busy' and (word != 'slow' or self.tried(mail)):
                cannot = f'cannot-change {file_rule.UNCHECKED_TEXT}' if shows_files(mail) else 'cannot-change'
                return self.refuse(self.no_files(mail, user) or cannot if word == 'large' and not mail.header(REFERENCE) else cannot, f'cannot-change {word}')
            self.count('later')
            say('later', word)
            return [(b'y', b'451 4.3.0 later\0')]
        self.count('left_' + word)
        say('passed without a look', word)
        return own + [(b'c', b'')]

    @staticmethod
    def sentence(kind, user):
        """A stranger reads the whole answer; our own apps read its first word, and every other mail program shows the sentence."""
        if user:
            return f"{'program' if kind == file_rule.PROGRAM else 'macros' if kind == file_rule.MACRO else 'locked'}-file {file_rule.text(kind)}"
        return PROGRAM if kind == file_rule.PROGRAM else file_rule.text(kind)

    def refuse(self, word, log=None):
        self.count('refused')
        say('refused', log or word)
        return [(b'y', b'554 5.7.1 ' + word.encode() + b'\0')]

    def leaves(self, mail):
        """Which mails with a file our people sent: only a fingerprint of each Message-ID, in memory, for the delivery reports about them.
        A mail without a file needs no such mark: nothing it brings back could be a program of ours."""
        ident = message_id(mail)
        if ident and has_files(mail):
            with self.lock:
                self.left[hashlib.sha256(ident.encode('utf-8', 'replace')).digest()[:8]] = True
                while len(self.left) > LEFT_MAX:
                    self.left.popitem(last=False)

    def left_from_here(self, returned):
        with self.lock:
            return bool(returned) and bytes.fromhex(returned)[:8] in self.left

    def tried(self, mail):
        """Whether this mail has now had all its tries. After a restart of ours they are counted anew."""
        key = hashlib.sha256('\n'.join([message_id(mail), mail.sender, *sorted(mail.recipients)]).encode()).digest()
        with self.lock:
            count = self.tries.pop(key, 0) + 1
            if count < TRIES:
                self.tries[key] = count
            while len(self.tries) > 5000:
                self.tries.popitem(last=False)
        return count >= TRIES

    def read(self, mail, sort, question, ends, gone):
        """What `reader.py` finds in this mail."""
        if mail.missing:
            raise Left(mail.missing)
        limit = min(READ_BASE + READ_TIMES * mail.size, WORK_MAX)
        memory = limit if mail.size > SMALL else 0
        seconds = (READ_SECONDS_SENT if sort == 'sent' else READ_SECONDS) + READ_SECONDS_MB * mail.size / MB
        self.room.take(sort, memory, min(ends, time.monotonic() + PLACE_SECONDS), gone)
        try:
            found = ask_reader(mail.file.fileno(), question, limit, min(seconds, ends - time.monotonic()), gone)
        finally:
            self.room.leave(sort, memory)
        if found.get('short'):
            raise Left('slow')      # it needs more memory than one look has: the same few tries as for one that is too slow
        return found

    def arrived(self, mail, ends, gone):
        """Nothing in the mail itself is changed here: the script does that, after the archive has its copy."""
        # Before the ERP has ever told its switches only the table that ships counts.
        known = self.settings is not None
        if self.idle():
            return []
        if mail.missing:
            raise Left(mail.missing)
        take, rule = known and self.on('take_files'), self.rule()
        files = (take or bool(rule['refused'])) and has_files(mail)
        found = self.read(mail, 'files' if files else 'light', {'work': 'arrived', 'files': files, 'take': take, 'rule': rule, 'report': not mail.sender},
                          ends, gone)
        taken = found.get('files') or []
        refused = [row for row in found['refused'] if not self.left_from_here(row['returned'])]
        no = next((row['no'] for row in taken + refused if row['no']), None)
        if no:
            try:
                self.store(mail, taken + refused, min(ends, time.monotonic() + PROGRAM_SECONDS), gone)
            except (Later, Left, NotAllowed):
                pass        # nobody says that it is a virus
            raise NotAllowed(*no)
        if found.get('partly'):
            self.count('left_partly')
            say('not looked at to the end')
        if not known:
            raise Left('unknown')       # so soon after the first start that nothing else can have been switched on for long
        self.notice(found['links'], mail)
        if found['left']:
            self.count('left_' + found['left'])
            return []
        if not taken:
            return []
        files = {row['number']: row for row in taken}
        changes = []
        for number, (link, name) in self.store(mail, taken, ends, gone).items():
            row = files[number]
            line = (f'{row["counted"]} <p><a href="{html.escape(link)}">{html.escape(name)}</a> '
                    f'({size_text(row["size"])})</p>')
            changes.append((b'h', f'{self.line}-{number}\0'.encode() + line.encode('ascii', 'xmlcharrefreplace') + b'\0'))
        if changes:
            changes.append((b'h', f'{self.line}\0{found["parts"]}\0'.encode()))
        return changes

    def store(self, mail, files, ends, gone):
        """{part number: (address, name)}; a file the ERP does not take stays in the mail. The ERP knows the files by their place in this list."""
        upload, listed = secrets.token_hex(16), []

        def ask(call, question):
            if gone():
                raise Gone
            return self.erp.good(call, dict(question, upload=upload), ends - time.monotonic())
        for number, row in enumerate(files):
            for start in range(0, row['size'], PART_BYTES):
                data = piece(mail, row['at'] + start, min(PART_BYTES, row['size'] - start))
                ask('mail_arrivals.part', {'number': number, 'start': start, 'data': base64.b64encode(data).decode()})
            listed.append({'number': number, 'name': row['name'] or 'file' + ENDINGS.get(row['kind'], ''),
                           'size': row['size'], 'sha256': row['sha256'], **({'refused': row['no'][0], 'program': row['no'][1]} if row.get('no') else {})})
        answer = ask('mail_arrivals.finish', {'files': listed, 'from': mail.sender, 'recipients': mail.recipients,
                                              'message_id': message_id(mail)})
        try:
            return {files[int(row['number'])]['number']: (str(row['address']), str(row['name']))
                    for row in answer['files'] if row.get('address')}
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            raise Later('finish form') from None

    def notice(self, links, mail, user='', quoted=()):
        """Links to kept files that travel on in this mail: the ERP keeps the file as long as this mail, and
        a colleague who forwards a file shares it."""
        if links:
            self.remember({'links': links, 'recipients': mail.recipients, 'by': user, 'quoted': list(quoted)})
            self.wake.set()

    def ours(self, address):
        """Whether an address is in one of our domains or under one: the ERP's rule (`mail_rules.outside`)."""
        domain = address.rpartition('@')[2].lower()
        return any(domain == own or domain.endswith('.' + own) for own in (self.settings['domains'] if self.settings else ()))

    def outside(self, mail):
        return not all(self.ours(address) for address in mail.recipients)

    def no_files(self, mail, user):
        """The answer to a file attached to this sent mail; '' when it may go. The accounts on the list may attach files for
        colleagues, never for outsiders."""
        if self.on('refuse_files') and self.outside(mail):
            return ATTACHED
        inside = any(self.ours(address) for address in mail.recipients)
        return ATTACHED_INSIDE if self.on('refuse_files_inside') and inside and not self.may_attach(user) else ''

    def may_attach(self, user):
        def short(login):
            name, _, domain = login.partition('@')
            return name if domain in self.settings['domains'] else login
        return short(user) in {short(login) for login in self.settings['may_attach']}

    def needed(self, mail, user):
        """Whether this sent mail may leave only after a look into it: a rule asks for it, or it has files and the table refuses some."""
        return bool(mail.header(REFERENCE) or self.no_files(mail, user) or (self.rule()['refused'] and has_files(mail))
                    or (self.on('check_inside_links') and self.outside(mail)))

    @staticmethod
    def own_headers(mail):
        """Our own headers leave with no mail."""
        return [(b'm', struct.pack('>I', n) + name.encode() + b'\0\0')
                for name in (REFERENCE, CHECKED, FULL_COPY, DRAFT_FILES, FORWARDED)
                for n in range(len(mail.header(name)), 0, -1)]

    def sent(self, mail, user, ends, gone):
        reference = mail.header(REFERENCE)
        if self.settings is None:
            if reference:
                raise Later('the switches are not known yet')
            self.allowed(self.read(mail, 'sent', {'work': 'sent', 'attached': False, 'rule': self.rule()}, ends, gone))
            raise Left('unknown')
        if reference and not self.on('put_links'):
            raise Refused('not-available')
        if len(reference) > 1:
            raise Refused('reference-unknown')
        if self.idle():
            return []
        outside, changes = self.outside(mail), []
        question = {'sender': user, 'from': mail.sender, 'recipients': mail.recipients, 'message_id': message_id(mail)}
        self.inside_mail(mail, dict(question, reference=reference[0] if reference else None), outside)
        no_files = self.no_files(mail, user)
        found = self.read(mail, 'sent', {'work': 'sent', 'attached': bool(no_files), 'reply': reply(mail), 'rule': self.rule() if has_files(mail) else None}, ends, gone)
        self.allowed(found)
        self.check_attached(found['attached'], question, mail.header(FULL_COPY), no_files)
        if reference:
            answer = self.erp.good('mail_server.lines', dict(question, reference=reference[0]), LINES_SECONDS)
            found = self.read(mail, 'sent', dict(self.lines(answer, outside), reply=reply(mail)), ends, gone)
            if found.get('refused'):
                raise Refused(found['refused'])
            if found['body'] is not None:
                have = {key.lower() for key, _ in mail.headers}
                for name, value in found['headers'].items():
                    line = f'{name}\0{value}\0'.encode()
                    changes.append((b'm', struct.pack('>I', 1) + line) if name.lower().encode() in have else (b'h', line))
                body = piece(mail, 0, found['body'])
                changes += [(b'b', body[at:at + 65535]) for at in range(0, len(body), 65535)]
        if found['inside'] and outside and mail.header(CHECKED) != ['checked'] and self.on('check_inside_links'):
            raise Refused('inside-link')
        self.notice(found['links'], mail, user, found['quoted'])
        return changes

    def allowed(self, found):
        """Refuses a mail of ours with a file nobody can send."""
        if found['refused']:
            raise NotAllowed(*found['refused'][0]['no'])
        if found.get('unchecked'):
            raise Left('slow' if found['unchecked'] == 'memory' else 'unread')
        if found.get('partly'):
            self.count('left_partly')
            say('not looked at to the end')

    def inside_mail(self, mail, question, outside):
        """A new mail only to colleagues. That it is an answer or a forward we take from the app. When the ERP does not say, it goes: this is
        a rule about habit, and no fault of ours may stop it."""
        if not self.on('inside_mail') or not mail.recipients:
            return
        if outside:
            to = [address for _, address in email.utils.getaddresses(mail.header('To')) if address]
            if to and all(self.ours(address) for address in to):
                self.count('inside_copy')
            return
        if any(any(mail.header(name)) for name in ('In-Reply-To', 'References', FORWARDED)):
            self.count('inside_answer')
            return
        if any(kind.lower().startswith('multipart/report') for kind in mail.header('Content-Type')):
            return          # a receipt that a mail was read
        try:
            verdict = self.erp.good('inside_mail.may_send', question, INSIDE_SECONDS).get('verdict')
        except (Later, Left, Refused):
            verdict = 'unknown'
        if verdict in INSIDE_COUNTS:
            self.count(INSIDE_COUNTS[verdict])
        if verdict == 'refused':
            raise Refused(INSIDE_MAIL)

    def check_attached(self, found, question, full_copy, no_files):
        found = [row for row in found if not (row['inside'] and row['size'] <= self.settings['picture_kb'] * 1024)]
        if not found:
            return
        if len(full_copy) != 1:
            raise Refused(no_files)
        self.erp.good('mail_server.lines', dict(question, full_copy=full_copy[0], attachments=[
            {name: row[name] for name in ('name', 'size', 'sha256')} for row in found]), LINES_SECONDS)

    @staticmethod
    def lines(answer, outside):
        """The ERP's lines as `reader.py` puts them in."""
        try:
            blocks = {kind: [str(answer['replace'][form][k]) for k in ('find', 'put')]
                      for kind, form in (('text/plain', 'text'), ('text/html', 'html'))}
            swaps = [[str(row['find']), str(row['put'])] for row in answer.get('swap') or []] if outside else []
        except (KeyError, TypeError):
            raise Later('lines form') from None
        return {'work': 'lines', 'blocks': blocks, 'swaps': swaps}


def has_files(mail):
    """Whether this mail has, or may have, an attached file."""
    return bool(mail.missing or mail.size > SMALL or FILES.search(piece(mail, 0, mail.size)))


def shows_files(mail):
    """Whether the sender is told about a file. Of a mail that was too large to hold only its own headers are known."""
    if mail.missing:
        kind = (mail.header('content-type') or ['text/plain'])[0].lower()
        return not kind.startswith(('text/', 'multipart/alternative'))
    return mime_parts.names_a_file(piece(mail, 0, min(mail.size, mime_parts.NEAR)))


def piece(mail, at, size):
    mail.file.seek(at)
    out = bytearray()
    while len(out) < size:
        more = mail.file.read(size - len(out))
        if not more:
            break
        out += more
    return bytes(out)


COMPILED = ['-B']        # `main` lets the readers keep compiled files


def ask_reader(file, question, memory, seconds, gone):
    if seconds <= 0:
        raise Left('slow')
    ends, given = time.monotonic() + seconds, json.dumps(question).encode()
    more = {'pass_fds': (file,)} if os.name == 'posix' else {'close_fds': False}
    run = subprocess.Popen([sys.executable, '-IS', *COMPILED, READER, str(file), str(memory), str(int(seconds) + 1)],
                           stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **more)
    try:
        while True:
            try:
                answer, _ = run.communicate(given, timeout=max(0.01, min(0.25, ends - time.monotonic())))
                break
            except subprocess.TimeoutExpired:
                given = None        # it is on its way
                if gone():
                    raise Gone from None
                if time.monotonic() >= ends:
                    raise Left('slow') from None
    finally:
        if run.poll() is None:
            run.kill()
            run.communicate()
    try:
        return json.loads(answer) if run.returncode == 0 else no_answer()
    except ValueError:
        return no_answer()


def no_answer():
    raise Left('unread')


def message_id(mail):
    return (mail.header('Message-ID') or [''])[0].strip('<> ')[:900]


def reply(mail):
    """Whether this mail answers another one. A forward says so in its subject; one that says it unreadably counts as a reply."""
    return bool(mail.header('In-Reply-To') or mail.header('References')) and not FORWARD.match((mail.header('Subject') or [''])[0])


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

    def gone(self):
        """Whether the mail server has hung up while we work on its mail."""
        try:
            return bool(select.select([self.request], [], [], 0)[0]) and not self.request.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True

    def talk(self):
        self.mail = Mail(self.server.filter.room)
        try:
            self.steps()
        finally:
            self.mail.close()

    def steps(self):
        macros, idle, room = {}, False, self.server.filter.room
        while True:
            size, = struct.unpack('>I', self.read(4))
            if not 1 <= size <= MAIL_MAX:
                raise ConnectionError
            frame = self.read(min(size, FRAME_MAX))
            code, data = frame[:1], frame[1:]
            if size > FRAME_MAX:        # one endless header line: such a mail is too large to look into, not one to try again
                for left in range(size - FRAME_MAX, 0, -FRAME_MAX):
                    self.read(min(left, FRAME_MAX))
                self.mail.leave('large')
                self.answer(b'c')
                continue
            if code == b'O':
                # Version 6; may add headers, change the body, change headers; takes every step of the protocol.
                idle = self.server.filter.idle()
                self.answer(b'O', struct.pack('>III', 6, 0x01 | 0x02 | 0x10, NOT_AT_ALL if idle else 0))
            elif code == b'D':
                words = data[1:].split(b'\0')
                macros.update(zip(words[::2], words[1::2]))
            elif code == b'Q':
                return
            elif code == b'A':
                self.mail.close()
                self.mail = Mail(room)
            elif code == b'E':
                user = macros.get(b'{auth_authen}', b'').decode('utf-8', 'replace').strip().lower()
                # Told to show nothing, the mail server showed nothing, whatever was switched on since.
                for command, value in [(b'c', b'')] if idle else self.server.filter.decide(self.mail, user, self.gone):
                    self.answer(command, value)
                self.mail.close()
                self.mail = Mail(room)
            else:
                self.step(code, data, self.mail)
                self.answer(b'c')

    @staticmethod
    def step(code, data, mail):
        if code == b'M':
            mail.sender = address(data)
        elif code == b'R':
            mail.recipients.append(address(data))
        elif code == b'L':
            key, value = data.split(b'\0')[:2]
            mail.heads += len(data)
            if mail.heads <= FRAME_MAX:
                mail.headers.append((key, value))
            else:
                mail.leave('large')
        elif code == b'B':
            mail.add(data)


def address(data):
    return data.split(b'\0')[0].decode('utf-8', 'replace').strip('<> ').lower()


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True
    request_queue_size = 128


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
    server = serve(dict(config, state=os.environ.get('MAIL_FILTER_STATE', '/state/mail-filter.json')))
    COMPILED[:] = ['-X', 'pycache_prefix=' + CACHE]
    threading.Thread(target=server.filter.beats, daemon=True).start()
    say('ready')
    server.serve_forever()


if __name__ == '__main__':
    main()
