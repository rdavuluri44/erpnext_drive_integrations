"""A mail's parts, by their place in its bytes (P17). Standard library only; nothing here opens a connection or a file.

The filter must change one text and leave every other byte as it came, so this module finds where each part begins and
ends instead of writing the mail anew. Its reading is compared with the one of Python's `email` package. Where the two do not
agree, or anything about the mail is odd, it answers `Odd`, and the filter leaves the mail as it is.

A mail can be made to be slow to read. So this runs only in `reader.py`, a program of its own that is stopped at a limit.
"""
import base64
import binascii
import email
import email.errors
import email.header
import email.message
import email.policy
import hashlib
import os
import quopri
import re
import urllib.parse
from collections import namedtuple

PARTS_MAX = 60         # the mail server's script looks at so many parts (retention.PARTS)
DEPTH_MAX = 10
NAME_MAX = 200
HEAD_MAX = 64 * 1024    # a longer head of a mail or a part is odd before anything reads it
LEAN = 64 * 1024        # a larger file is left out where the two readings are compared
SIGNATURE_MAX = 64 * 1024
# Texts are read in these only: some others of Python's take minutes for a few megabytes, or fail on a strange name.
CHARSETS = re.compile(r'utf-?8|(us-)?ascii|iso-8859-\d{1,2}|latin-?1|(windows-|cp)125\d|koi8-[ru]|gb2312|gbk|gb18030|big5|'
                      r'shift_jis|euc-(jp|kr)|iso-2022-jp|ks_c_5601-1987|tis-620')
# Changing any part of these breaks a signature, a seal, or what the reading program needs whole.
WHOLE = frozenset(('multipart/signed', 'multipart/encrypted', 'multipart/report', 'application/pkcs7-mime',
                   'application/x-pkcs7-mime', 'application/pkcs7-signature', 'application/x-pkcs7-signature',
                   'application/pgp-encrypted', 'application/pgp-signature', 'application/ms-tnef',
                   'application/vnd.ms-tnef', 'text/calendar', 'message/rfc822', 'message/delivery-status',
                   'message/partial', 'message/external-body', 'message/global'))

Part = namedtuple('Part', 'number kind params headers head body end parent')
# kind 'text/plain'; params of the Content-Type; headers {name: value}, the first of each; head, body, end: byte places


class Odd(ValueError):
    """This mail is not read the same way by everybody: leave it whole."""


def _headers(raw, at, end):
    """({name: unfolded value}, where the body begins)."""
    found, name, stop_at = {}, None, min(end, at + HEAD_MAX)
    while at < stop_at:
        stop = raw.find(b'\n', at, stop_at)
        stop = stop_at if stop < 0 else stop + 1
        line = raw[at:stop].rstrip(b'\r\n')
        at = stop
        if not line:
            return found, at
        if line[:1] in b' \t':
            if name is None:
                raise Odd('a folded line without a header')
            if name in found and found[name][1]:
                found[name][0].append(line.strip())
            continue
        key, colon, value = line.partition(b':')
        if not colon or not key.strip() or b' ' in key.strip():
            raise Odd('not a header')
        name = key.strip().lower().decode('latin-1')
        if name in found:
            if name.startswith('content-'):
                raise Odd('a header twice')
            found[name][1] = False      # its folded lines belong to the second one
        else:
            found[name] = [[value.strip()], True]
    if stop_at < end:
        raise Odd('a head too long')
    return {}, end


def _values(found):
    return {name: b' '.join(value[0]).decode('latin-1') for name, value in found.items()}


def _kind(headers):
    """(type, params) as Python's `email` reads this one header; a missing one is text/plain."""
    message = email.message.Message()
    if 'content-type' in headers:
        message['Content-Type'] = headers['content-type']
    kind = message.get_content_type().lower()
    return kind, {str(k).lower(): v for k, v in (message.get_params(failobj=[]) or [])[1:]}


def _split(raw, at, end, boundary):
    """The [begin, end) of each part between the boundary's lines. The last line, with its two dashes, must be there."""
    line = re.compile(rb'(?:^|(?<=\n))--' + re.escape(boundary) + rb'(--)?[ \t]*(?:\r?\n|\Z)')
    found, begin, place = [], None, at
    while True:
        hit = line.search(raw, place, end)
        if not hit:
            raise Odd('no end mark')
        if begin is not None:
            stop = hit.start()
            stop -= 1 if stop > begin and raw[stop - 1:stop] == b'\n' else 0
            stop -= 1 if stop > begin and raw[stop - 1:stop] == b'\r' else 0
            found.append((begin, stop))
        if hit.group(1):
            return found
        begin = place = hit.end()


def _walk(raw, at, end, parent, depth, out):
    if depth > DEPTH_MAX or len(out) >= PARTS_MAX:
        raise Odd('too many parts')
    found, body = _headers(raw, at, end)
    headers = _values(found)
    kind, params = _kind(headers)
    part = Part(len(out), kind, params, headers, at, body, end, parent)
    out.append(part)
    if kind.startswith('multipart/') and kind not in WHOLE:
        boundary = params.get('boundary')
        if not isinstance(boundary, str) or not boundary:
            raise Odd('no boundary')
        inside = _split(raw, body, end, boundary.encode('latin-1', 'strict'))
        if not inside:
            raise Odd('no parts')
        for begin, stop in inside:
            _walk(raw, begin, stop, part.number, depth + 1, out)


def parts(raw):
    """Every part, in the order the mail server's script meets them (the mail itself is number 0). Raises Odd."""
    out = []
    try:
        _walk(raw, 0, len(raw), None, 0, out)
        if whole(out):
            return out          # such a mail is never changed; its inside need not be read alike
        other = [p for p in email.message_from_bytes(_lean(raw, out), policy=email.policy.compat32).walk()]
    except (UnicodeError, LookupError, ValueError, RecursionError) as error:
        raise Odd(type(error).__name__) from None
    if len(other) != len(out) or any(a.get_content_type().lower() != b.kind or a.defects for a, b in zip(other, out)):
        raise Odd('read differently')
    return out


def _lean(raw, found):
    """The mail for the second reading, without the inside of its large files: that needs less memory and time. Only an inside
    in which no line can be a boundary is left out."""
    out, at = [], 0
    for part in found:
        if (not part.kind.startswith('multipart/') and part.end - part.body > LEAN and raw[part.body:part.body + 2] != b'--'
                and raw.find(b'\n--', part.body, part.end) < 0 and raw.find(b'\r--', part.body, part.end) < 0):
            out += [raw[at:part.body], b'x']
            at = part.end
    return b''.join(out) + raw[at:] if out else raw


_ABOUT = re.compile(rb'(?im)^content-(type|disposition):((?:[^\r\n]|\r?\n[ \t]){1,2000})')
_SIGNATURE = re.compile(rb'pkcs7-signature|pgp-signature|smime\.p7s|signature\.asc')
NEAR = 4 << 20      # a file behind more text than this is not told of


def whole(found):
    """Whether this mail must stay as it is: signed, sealed, an invitation, a report, a mail inside a mail, Outlook's own pack."""
    return any(p.kind in WHOLE or name(p).lower() == 'winmail.dat' for p in found)


def sealed_text(raw):
    return b'-----BEGIN PGP ' in raw


def names_a_file(raw):
    """Whether an attached file is named near the mail's beginning. Only for the sentence the sender reads: the signature of a signed mail
    is no file of theirs, and a name in the text or its page is none either."""
    for hit in _ABOUT.finditer(raw, 0, NEAR):
        value = hit[2].lower()
        if not _SIGNATURE.search(value) and (re.search(rb'name[*0-9\s]*=', value) or value.strip().startswith(b'attachment') or (
                hit[1].lower() == b'type' and not value.strip().startswith((b'text/', b'multipart/')))):
            return True
    return False


def _disposition(part):
    return part.headers.get('content-disposition', '').split(';')[0].strip().lower()


def name(part):
    """The file's name as the sender wrote it, on one line, or ''."""
    message = email.message.Message()
    for header in ('content-disposition', 'content-type'):
        if header in part.headers:
            message[header] = part.headers[header]
    try:
        found = message.get_filename() or ''
        found = str(email.header.make_header(email.header.decode_header(found)))
    except (UnicodeError, LookupError, ValueError, TypeError, binascii.Error, email.errors.MessageError):
        found = ''
    return _short(found)


def _short(value):
    """On one line and not too long; the ending stays, because it says what the file is."""
    value = re.sub(r'[\x00-\x1f\x7f]+', ' ', value).strip()
    stem, dot, end = value.rpartition('.')
    if len(value) > NAME_MAX and dot and len(end) <= 20:
        return stem[:NAME_MAX - 1 - len(end)] + '.' + end
    return value[:NAME_MAX]


def is_file(part):
    """A part the person sees as an attachment: it has a name or is marked as one."""
    return not part.kind.startswith('multipart/') and (_disposition(part) == 'attachment' or bool(name(part)))


def in_text(part, raw, found):
    """A picture that stands in the HTML text (a logo in a signature): its Content-ID is used there."""
    ident = part.headers.get('content-id', '').strip().strip('<>')
    if not ident or not part.kind.startswith('image/'):
        return False
    wanted = ('cid:' + ident).lower()
    return any(wanted in text(raw, p).lower() for p in found if p.kind == 'text/html' and not is_file(p))


def files(raw, found):
    return [p for p in found if is_file(p) and not in_text(p, raw, found)]


def texts(found):
    return [p for p in found if p.kind in ('text/plain', 'text/html') and not is_file(p)]


def content(raw, part):
    """The part's decoded bytes. Raises Odd for an encoding that does not decode cleanly."""
    how = part.headers.get('content-transfer-encoding', '7bit').strip().lower()
    if how == 'base64':
        packed = raw[part.body:part.end].translate(None, b' \t\r\n')
        try:
            return base64.b64decode(packed, validate=True)
        except (binascii.Error, ValueError):
            raise Odd('base64') from None
    body = raw[part.body:part.end]
    if how == 'quoted-printable':
        return quopri.decodestring(body)
    if how in ('7bit', '8bit', 'binary', ''):
        return body
    raise Odd('encoding')


def text(raw, part):
    charset = str(part.params.get('charset') or 'utf-8').strip().lower()
    if not CHARSETS.fullmatch(charset):
        raise Odd('charset')
    try:
        return content(raw, part).decode(charset, 'strict' if charset in ('utf-8', 'us-ascii') else 'replace')
    except (LookupError, UnicodeError):
        return content(raw, part).decode('latin-1')


def server_size(raw, part):
    """The part's size as the mail server's script measures it (`mime_part_len`): a text is counted in UTF-8."""
    return len(text(raw, part).encode() if part.kind.startswith('text/') else content(raw, part))


_SIGNATURES = frozenset(('application/pkcs7-signature', 'application/x-pkcs7-signature', 'application/pgp-signature'))
_SEALED = frozenset(('application/pkcs7-mime', 'application/x-pkcs7-mime'))
_REPORTS = frozenset(('message/delivery-status', 'message/global-delivery-status', 'message/disposition-notification',
                      'message/global-disposition-notification', 'message/feedback-report', 'text/rfc822-headers', 'message/global-headers'))


def attached(raw):
    """Every attached file as (name, type, bytes, stands in the text) of any mail, also a signed or an odd one: this is
    for refusing, where a part that is hard to read must count and not pass. So every part that is not a text counts, with a
    name or without. Not counted: the signature of a signed mail, the report itself in a report (not a mail it brings along), an
    invitation, and an encrypted mail, whose inside nobody here can see; each only where it belongs and as long as it is what its label says."""
    message = email.message_from_bytes(raw, policy=email.policy.compat32)
    htmls = [(part.get_payload(decode=True) or b'').lower() for part in message.walk()
             if part.get_content_type() == 'text/html' and not part.get_filename()]
    out, todo = [], [(message, '')]
    while todo:
        part, above = todo.pop()
        kind = part.get_content_type().lower()
        if kind in _REPORTS and above == 'multipart/report' and len(part.as_bytes()) <= SIGNATURE_MAX:
            continue
        if kind.startswith('message/'):
            out.append((_plain(part.get_filename()) or 'mail.eml', kind, part.as_bytes(), False))
            continue
        if part.is_multipart():
            if kind != 'multipart/encrypted':
                todo += [(inner, kind) for inner in reversed(part.get_payload())]
            continue
        file = part.get_filename() or part.get_content_disposition() == 'attachment'
        if not file and (kind in ('text/plain', 'text/html') or kind.startswith('multipart/')):
            continue
        data = part.get_payload(decode=True) or b''
        if kind in _SIGNATURES and above == 'multipart/signed' and len(data) <= SIGNATURE_MAX:
            continue
        if kind in _SEALED and part is message and data[:1] == b'0':
            continue
        if kind == 'text/calendar' and data.lstrip(b'\xef\xbb\xbf \t\r\n')[:15].upper() == b'BEGIN:VCALENDAR':
            continue
        ident = str(part.get('Content-ID') or '').strip().strip('<>').lower().encode('utf-8', 'replace')
        inside = bool(ident and kind.startswith('image/') and any(b'cid:' + ident in text for text in htmls))
        out.append((_plain(part.get_filename()), kind, data, inside))
    return out


def _plain(value):
    try:
        value = str(email.header.make_header(email.header.decode_header(value or '')))
    except (UnicodeError, LookupError, ValueError, TypeError, email.errors.MessageError):
        value = str(value or '')
    return _short(value)


LINE_MAX = 8192         # no mail program writes a longer Content-Type or Content-Disposition; the patterns below read no longer one
HEADS_MAX = 10000       # beside a line that is too long somewhere: more places for a head are made to hold up the reading
_PICTURE = (b'\x89PNG\r\n', b'\xff\xd8\xff', b'GIF8')
_NAME = re.compile(r'(?is)(filename|name)([*\d\s]*)=("(?:\\.|[^"\\])*"?|[^;]*)')
_LINE = re.compile(rb'(?i)-(?:(?<=[\r\n]content-)|(?<=^content-))(?:type|disposition)[ \t]*:')     # it looks for the hyphen: many times faster
_NEXT, _BLANK = re.compile(rb'(?:^|[\r\n])--'), re.compile(rb'\n[\r\n]|\r\r|^[\r\n]')
_WORD = re.compile(r'=\?([^?]*)\?([bq])\?([^?]*)\?=', re.I)
# A file that stays in the mail: its number or None, every name it has, its type, its bytes, and in a returned mail that mail's id.
# `odd`: nobody can say what it is, and it is made so.
# `sealed`: the text of an encrypted mail, where such a mail has it.
Look = namedtuple('Look', 'number names kind data returned odd sealed', defaults=(False,))
ODD = Look(None, [], '', b'unreadable', None, True)


def _heads(raw):
    """(begin, end) of whatever could be the head of the mail or of a part: what stands before the first empty line of the mail, after a line that
    could be a boundary, and after the head of an attached mail."""
    at, digest = 0, re.search(rb'(?i)/digest', raw)
    while at < len(raw):
        blank = _BLANK.search(raw, at)
        end = blank.start() + 1 if blank else len(raw)
        yield at, end
        if digest or re.search(rb'(?i)message/', memoryview(raw)[at:end]):     # in a digest a part that says nothing is an attached mail
            at = end
            while raw[at:at + 1] in (b'\r', b'\n'):
                at += 1
            if raw[at:at + 2] != b'--':
                continue
        hit = _NEXT.search(raw, end - 1)
        if not hit:
            return
        at = hit.end()


def too_long(raw):
    """Whether a line that names a file is longer than any mail program writes it. Asked before anything else reads such a line. What a text
    of the mail quotes is no such line."""
    if not _long_line(raw):
        return False
    for number, (begin, end) in enumerate(_heads(raw)):
        if number == HEADS_MAX or (end - begin > LINE_MAX and _long_line(raw[begin:end])):
            return True
    return False


def _long_line(raw):
    at = 0
    while hit := _LINE.search(raw, at):
        end = hit.end()
        while end - hit.start() <= LINE_MAX:
            stop = raw.find(b'\n', end, hit.start() + LINE_MAX + 1)
            if stop < 0:
                if len(raw) - hit.start() <= LINE_MAX:
                    return False
                return True
            end = stop + 1
            if raw[end:end + 1] not in (b' ', b'\t'):
                break
        else:
            return True
        at = end
    return False


_BASE64 = b'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/='
_NO_BASE64 = bytes(one for one in range(256) if one not in _BASE64)


def _loose_base64(data):
    """What the lenient mail programs read: every character that is no base64 is passed over."""
    data, out = data.translate(None, _NO_BASE64), bytearray()
    for hit in re.finditer(rb'[^=]+', data):
        begin, end = hit.span()
        end -= (end - begin) % 4 == 1
        full = end - (end - begin) % 4
        first = binascii.a2b_base64(memoryview(data)[begin:full])
        if full == end and not out and data.find(b'=', full) < 0:
            return first        # one long piece, as nearly always: held once
        out += first
        if full < end:
            out += binascii.a2b_base64(data[full:end] + b'=' * (4 - end + full))
    return bytes(out)


class Runs:
    """Python's `email` holds each line of a mail by itself, several times the mail. So long stretches of a body are taken out before it reads the
    mail, and a line nobody can guess stands for each; `back` puts them in again. A stretch begins with a line that is neither a header nor a folded
    one, so no head goes on there, and ends before any line that could be a boundary."""
    LINES = re.compile(rb'(?m)^(?!From )[^\s:-][^:\r\n]*+\r?+\n(?:(?!--)[^\r\n]*+\r?+\n)*+')

    def __init__(self):
        self.mark, self.kept = os.urandom(16).hex().encode(), []
        self.line = re.compile(self.mark + rb'(\d{8})')

    def read(self, raw):
        out, at = [], 0
        for hit in self.LINES.finditer(raw):
            begin, end = hit.span()
            if end - begin > LEAN:
                end -= 2 if raw[end - 2:end - 1] == b'\r' else 1
                out += [raw[at:begin], self.mark, b'%08d' % len(self.kept)]
                self.kept.append(memoryview(raw)[begin:end])
                at = end
        return email.message_from_bytes(b''.join(out) + raw[at:] if out else raw, policy=email.policy.compat32)

    def back(self, data):
        pieces = self.line.split(data)
        return data if len(pieces) == 1 else b''.join(self.kept[int(one)] if at % 2 else one for at, one in enumerate(pieces))


def _spelled(data, charset):
    """Bytes of a name as text: in the character set it says, when there is one, and in any case so that its ending can be read."""
    out = []
    for one in (charset, 'utf-8', 'latin-1'):
        try:
            out.append(data.decode(one))
        except (LookupError, UnicodeError, ValueError):
            pass
    return out


def _word(hit):
    data = hit[3].encode('latin-1', 'replace')
    data = _loose_base64(data) if hit[2] in 'bB' else quopri.decodestring(data.replace(b'_', b' '))
    return _spelled(data, hit[1].partition('*')[0].strip())


def _readings(text):
    yield text
    joined = re.sub(r'\?=\s+=\?', '?==?', text)
    if _WORD.search(joined):
        yield _WORD.sub(lambda hit: _word(hit)[0], joined)
        yield _WORD.sub(lambda hit: _word(hit)[-1], joined)
    charset, _, rest = text.partition("'")
    rest = rest.partition("'")[2] if "'" in rest else text
    if '%' in rest or rest != text:
        yield from _spelled(urllib.parse.unquote_to_bytes(rest.encode('latin-1', 'replace')), charset.strip() if rest != text else 'utf-8')


def every_name(values):
    """Every name these Content-Type and Content-Disposition lines can be read to give the file, as written and decoded. Mail programs
    choose differently between two names, and a name one of them cannot read another one can. Of a name in pieces the first one and all together."""
    found = []
    for value in values:
        value, pieces = re.sub(r'[\r\n]+', '', value[:LINE_MAX]), {}
        for hit in _NAME.finditer(value):
            text = hit[3].strip()
            quoted = text.startswith('"')
            if quoted:
                text = text[1:-1] if text.endswith('"') and len(text) > 1 else text[1:]
            text = re.sub(r'\\(.)', r'\1', text)
            number = re.fullmatch(r'\*0*(\d+)\*?', re.sub(r'\s+', '', hit[2]))
            place = number and (int(number[1]) if len(number[1]) < 5 else 9999)
            if number and place not in pieces.setdefault(hit[1].lower(), {}):
                pieces[hit[1].lower()][place] = text
            else:
                found += [text] + ([] if quoted or not text else text.split()[:1])
        for one in pieces.values():
            found += [one[min(one)], ''.join(text for _, text in sorted(one.items()))]
    read = (_short(name) for text in dict.fromkeys(found) for name in _readings(text))
    return list(dict.fromkeys(name for name in read if name))


def part_names(part):
    """The same for a part of `parts`, the usual name first."""
    first = name(part)
    return list(dict.fromkeys(([first] if first else []) + every_name(
        part.headers.get(header, '') for header in ('content-disposition', 'content-type'))))


def _names(message):
    values = [str(value).encode('utf-8', 'surrogateescape').decode('latin-1') for key, value in message.raw_items()
              if key.lower() in ('content-disposition', 'content-type')]
    try:
        first = _plain(message.get_filename())
    except Exception:  # noqa: BLE001 - a name made to be unreadable; the other readings remain
        first = ''
    return list(dict.fromkeys(([first] if first else []) + every_name(values)))


def _a_picture(names, data):
    """What it is and says it is: most mails have such ones in their text, and nobody need look at them."""
    return data.startswith(_PICTURE) and all(one.lower().endswith(('.png', '.jpg', '.jpeg', '.gif')) for one in names)


def staying(raw, found, taken):
    """The parts that stay in this mail and are neither its text nor a plain picture, as `Look`, one after the other."""
    numbers = {part.number for part in taken}
    for part in found:
        if part.kind.startswith('multipart/') or part.number in numbers:
            continue
        names = part_names(part)
        if not names and _disposition(part) != 'attachment' and part.kind in ('text/plain', 'text/html'):
            continue
        try:
            data = content(raw, part)
        except Odd:
            data = raw[part.body:part.end]
            data = _loose_base64(data) or data
        if data and not _a_picture(names, data):
            yield Look(part.number, names, part.kind, data, None, False)


def _bytes(message, runs):
    """A part's bytes as a lenient mail program reads them."""
    payload = message.get_payload()
    how = str(message.get('Content-Transfer-Encoding') or '').lower()
    if 'base64' in how and isinstance(payload, str):
        return _loose_base64(runs.back(payload.encode('ascii', 'ignore'))) or payload.encode('utf-8', 'replace')
    try:
        if runs.kept:       # its bytes as they stand there, and only then decoded
            del message['Content-Transfer-Encoding']
            whole = runs.back(message.get_payload(decode=True) or b'')
            if how.strip() in ('', '7bit', '8bit', 'binary'):
                return whole
            message['Content-Transfer-Encoding'] = how
            message.set_payload(whole.decode('ascii', 'surrogateescape'))
        return message.get_payload(decode=True) or b''
    except Exception:  # noqa: BLE001 - whatever its encoding is: then as it stands there
        return str(payload).encode('utf-8', 'replace')


def _attached_mail(message, runs):
    """(bytes to look at, the mail read again when it was encoded) of a message/* part. What is labelled as a mail may be any file."""
    inner = message.get_payload()[0]
    how = str(message.get('Content-Transfer-Encoding') or '').lower()
    encoded = 'base64' in how or 'quoted' in how
    if inner.keys() and not encoded:
        return b'a mail', None      # its files are looked at one by one
    data = runs.back(b''.join(one.as_bytes() for one in message.get_payload())).lstrip(b'\r\n')
    if encoded:
        data = (_loose_base64(data) if 'base64' in how else quopri.decodestring(data)) or data
        if too_long(data):
            raise Odd('a line of an attached mail')
        return data, runs.read(data)
    return data, None


def _mail_id(message):
    return hashlib.sha256(str(message.get('Message-ID') or '').strip().strip('<> ')[:900].encode('utf-8', 'replace')).hexdigest()


def every_file(raw, report):
    """The same for a mail that stays whole, signed or odd or with another mail in it, whose files count too. Each part by itself: one that is
    made to be unreadable hides none of the others. `report`: the mail has no sender, as delivery reports have; `returned` then says which
    mail such a report brings back, so that a colleague still learns that their mail did not arrive."""
    runs = Runs()
    try:
        todo = [(runs.read(raw), '', None)]
    except RecursionError:      # hundreds of parts, one in the other
        yield ODD
        return
    while todo:
        part, above, returned = todo.pop()
        try:
            kind, names, data = part.get_content_type().lower(), _names(part), b''
        except Exception:  # noqa: BLE001 - whatever its head is made to be
            yield ODD._replace(returned=returned)
            kind, names, data = 'multipart/mixed', [], b''
        if part.is_multipart():
            inner = list(part.get_payload())
            if kind.startswith('message/'):
                if report and above == 'multipart/report' and returned is None:
                    returned = _mail_id(inner[0])
                try:
                    data, again = _attached_mail(part, runs)
                    inner = [again] if again else inner
                except Odd:
                    yield ODD._replace(returned=returned)
                    continue
                except Exception:  # noqa: BLE001 - its name still counts, and so do its files
                    data = b'unreadable'
                if not names and inner[0].keys():
                    data = b''      # an attached mail without a name of its own: only its files matter
            todo += [(one, kind, returned) for one in reversed(inner)]
        elif names or part.get_content_disposition() == 'attachment' or kind not in ('text/plain', 'text/html'):
            data = _bytes(part, runs)
        if data and not _a_picture(names, data):
            yield Look(None, names, kind, data, returned, False, above == 'multipart/encrypted')


def _new_type(part):
    value = part.headers.get('content-type') or part.kind
    value = re.sub(r';\s*charset\s*=\s*("[^"]*"|[^;\s]*)', '', value, flags=re.I)
    return value.rstrip('; ') + '; charset=utf-8'


def with_texts(raw, changed):
    """The mail with new texts: `changed` is [(part, new text)]. Answers (body from the mail's first empty line on, headers of
    the mail to set). Every byte outside these texts stays. The new text is UTF-8 in base64, so no line is too long."""
    top, out, at = {}, [], None
    begin = None
    for part, new in sorted(changed, key=lambda row: row[0].body):
        coded = base64.encodebytes(re.sub(r'\r\n|\r|\n', '\r\n', new).encode()).replace(b'\n', b'\r\n')
        if part.number == 0:
            return coded, {'Content-Type': _new_type(part), 'Content-Transfer-Encoding': 'base64'}
        if begin is None:
            begin = at = _headers(raw, 0, len(raw))[1]
        head = _without(raw[part.head:part.body], ('content-type', 'content-transfer-encoding'))
        out += [raw[at:part.head], f'Content-Type: {_new_type(part)}\r\nContent-Transfer-Encoding: base64\r\n'.encode(), head,
                coded[:-2] if coded.endswith(b'\r\n') else coded]
        at = part.end
    return b''.join(out) + raw[at:], top


def _without(head, names):
    """A part's head, its empty line included, without these headers."""
    kept, skip = [], False
    for line in head.splitlines(keepends=True):
        if line[:1] not in (b' ', b'\t'):
            skip = line.partition(b':')[0].strip().lower().decode('latin-1') in names
        if not skip:
            kept.append(line)
    joined = b''.join(kept)
    return joined if joined.endswith((b'\r\n\r\n', b'\n\n')) or joined in (b'\r\n', b'\n') else joined + b'\r\n'
