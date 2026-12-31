"""Reads one mail for the filter (P17), in a process of its own: a mail can be made to be slow or large to read, and this
process is stopped at its limits of memory and time without any other mail noticing.

    reader.py FILE-NUMBER MEMORY SECONDS

The mail is in the open file with this number; the question comes as JSON on the input and the answer goes as JSON to the
output. Large answers (the mail's decoded files, a new body) take the place of the mail in the open file. It opens nothing
else and has no key. If it ends without an answer, the mail counts as not readable.
"""
import hashlib
import html
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mime_parts as mime  # noqa: E402
import programs  # noqa: E402

INSIDE = re.compile(r'/received-file\?id=([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])')
OUTSIDE = re.compile(r'/file-link#([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])')        # the address an outsider gets for a colleague's file
LINKS_MAX = 50
# Where the older mail begins. A reply in which none of these stands counts as a quote as a whole: then nobody is let in by mistake.
QUOTE = {'text/plain': re.compile(r'(?m)^[ \t]*(?:>|-{5,}|_{10,})'),
         'text/html': re.compile(r'(?i)<blockquote|data-quoted-html|gmail_quote|divRplyFwdMsg|appendonsend|moz-cite-prefix|yahoo_quoted|'
                                 r'border-top: ?solid|-{5,}')}


def limit(memory, seconds):
    try:
        import resource
    except ImportError:     # Windows, where only tests could run
        return
    resource.setrlimit(resource.RLIMIT_DATA, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (seconds, seconds))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def digests(texts):
    """The kept files whose links stand in these texts, by the fingerprint the ERP knows them by."""
    return sorted({hashlib.sha256(ident.encode()).hexdigest() for text in texts for form in (INSIDE, OUTSIDE)
                   for ident in form.findall(text)})[:LINKS_MAX]


def told(texts, reply):
    """What a mail that leaves says about links, from its [(kind, text)]: `links`, all of them; `quoted`: those a reply has only in
    its quoted part; `inside`: whether one is only for our own people."""
    links, quoted = digests(text for _, text in texts), []
    if reply:
        begins = [(text, QUOTE[kind].search(text)) for kind, text in texts]
        own = digests(text[:at.start()] for text, at in begins if at)
        quoted = [one for one in links if one not in own]
    return {'links': links, 'quoted': quoted, 'inside': any(INSIDE.search(text) for _, text in texts)}


class Out:
    """The open file, written from its beginning."""

    def __init__(self, file):
        self.file, self.at = file, 0

    def put(self, data):
        if not self.at:
            os.lseek(self.file, 0, os.SEEK_SET)
        begin, left = self.at, memoryview(data)
        while left:
            left = left[os.write(self.file, left):]
        self.at += len(data)
        return begin


RETURNED_MAX = 20       # programs in mails a delivery report brings back: whether each left from here only the filter knows


def programs_in(found, out, room):
    """The programs among files that stay in the mail, [{program, returned, name, kind, size, sha256, at}]. One is enough, but not one in a mail
    that a delivery report brings back."""
    rows = []
    for one in found:
        kind = 'unreadable' if one.odd else programs.program(io.BytesIO(one.data), one.names, room)
        if kind and one.returned not in {row['returned'] for row in rows}:
            rows.append({'program': kind, 'returned': one.returned, 'name': (one.names or [''])[0], 'kind': one.kind, 'size': len(one.data),
                         'sha256': hashlib.sha256(one.data).hexdigest(), 'at': out.put(one.data)})
            if one.returned is None or len(rows) > RETURNED_MAX:
                break
    return rows


def arrived(raw, question, out):
    """What `_arrived` finds, and `partly`: a limit was reached, so that something in a zip of this mail was not looked at."""
    # A zip in a zip is no larger than the mail as long as it does not unpack to more. The reader may use five times the mail and 48 MB.
    room = programs.Room(size=(64 << 20) + len(raw), one=(8 << 20) + len(raw) * 4 // 5)
    found = _arrived(raw, question, out, room)
    return {**found, 'partly': room.unseen}


def _arrived(raw, question, out, room):
    """{links, left: why the mail stays whole or None, parts, files, programs}. A file that is a program has its kind as `program`; `programs` are
    the ones among the files that stay in the mail. The archive's check (`archive_check.py`) asks too, only for the files.
    A mail that stays whole has no `files` at all: that says nothing about what it holds."""
    question = {'take': True, 'look': False, 'report': False, **question}

    def stays(links, why):
        look = question['files'] and question['look']
        return {'links': links, 'left': why, 'programs': programs_in(mime.every_file(raw, question['report']), out, room) if look else []}
    if question['files'] and question['look'] and mime.too_long(raw):
        return {'links': digests([raw.decode('latin-1')]), 'left': 'odd', 'programs': programs_in([mime.ODD], out, room)}
    try:
        found = mime.parts(raw)
        links = digests(mime.text(raw, part) for part in mime.texts(found))
    except mime.Odd:
        return stays(digests([raw.decode('latin-1')]), 'odd')
    if not question['files']:
        return {'links': links, 'left': None, 'files': [], 'programs': []}
    if not question['take']:
        return stays(links, None)
    if mime.whole(found) or mime.sealed_text(raw):
        return stays(links, 'whole')
    files = []
    try:
        # Everything is read once before the first file is written: a mail that is odd in its last part stays whole.
        wanted = [(part, mime.server_size(raw, part)) for part in mime.files(raw, found) if mime.content(raw, part)]
    except mime.Odd:
        return stays(links, 'odd')
    for part, size in wanted:
        data = mime.content(raw, part)
        files.append({'number': part.number, 'kind': part.kind, 'name': mime.name(part), 'counted': size, 'size': len(data),
                      'sha256': hashlib.sha256(data).hexdigest(), 'at': out.put(data),
                      'program': programs.program(io.BytesIO(data), mime.part_names(part), room) if question['look'] else None})
    look = programs_in(mime.staying(raw, found, [part for part, _ in wanted]), out, room) if question['look'] else []
    return {'links': links, 'left': None, 'parts': len(found), 'files': files, 'programs': look}


def sent(raw, question, out):
    """{links, quoted, inside, attached}: what a mail that leaves has in it."""
    try:
        texts = [(part.kind, mime.text(raw, part)) for part in mime.texts(mime.parts(raw))]
    except mime.Odd:
        texts = [('text/plain', raw.decode('latin-1'))]
    return {**told(texts, question.get('reply')), 'attached': [
        {'name': name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(), 'inside': inside}
        for name, _, data, inside in (mime.attached(raw) if question['attached'] else [])]}


def lines(raw, question, out):
    """The recipient's lines in the place of the app's block: {refused} or {links, quoted, inside, headers, body: its length or None}."""
    blocks = {kind: tuple(text.replace('\r\n', '\n') for text in block) for kind, block in question['blocks'].items()}
    try:
        found = mime.parts(raw)
        if mime.whole(found) or mime.sealed_text(raw):
            return {'refused': 'cannot-change'}
        texts = [(part, mime.text(raw, part).replace('\r\n', '\n')) for part in mime.texts(found)]
    except mime.Odd:
        return {'refused': 'cannot-change'}
    if any(find for find, _ in blocks.values()) and not texts:
        return {'refused': 'block-missing'}
    changed, last = [], []
    for part, old in texts:
        new, (find, put) = old, blocks[part.kind]
        if find:
            before, there, after = new.rpartition(find)
            if not there:
                return {'refused': 'block-missing'}
            new = before + put + after
        for inside, own in question['swaps']:
            if part.kind == 'text/html':
                new, own = new.replace(html.escape(inside), html.escape(own)), html.escape(own)
            new = new.replace(inside, own)
        last.append((part.kind, new))
        if new != old:
            changed.append((part, new))
    if not changed:
        return {**told(last, question.get('reply')), 'headers': {}, 'body': None}
    body, headers = mime.with_texts(raw, changed)
    out.put(body)
    return {**told(last, question.get('reply')), 'headers': headers, 'body': len(body)}


WORK = {'arrived': arrived, 'sent': sent, 'lines': lines}


def main(argv):
    file, memory, seconds = map(int, argv)
    limit(memory, seconds)
    question = json.loads(sys.stdin.buffer.read())
    os.lseek(file, 0, os.SEEK_SET)
    pieces = []
    while piece := os.read(file, 1 << 24):
        pieces.append(piece)
    raw = b''.join(pieces)
    del pieces, piece
    if len(raw) > 1 << 20 and hasattr(os, 'nice'):
        os.nice(10)         # the small mails beside it go first
    sys.stdout.write(json.dumps(WORK[question['work']](raw, question, Out(file))))
    sys.stdout.flush()


if __name__ == '__main__':
    main(sys.argv[1:])
