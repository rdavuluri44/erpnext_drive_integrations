"""The ERP's own mails carry links, not files (P17, P182; owner, 29 December 2026): the rules, without Frappe. `erp_queue.py` applies them.

A mail waits in Frappe's queue as one text (MIME). Here its files are taken out, the lines with the links are put in for one recipient, or, in a
full copy for a legal reason, exactly the recorded files are put back. Nothing here knows people, Drive or the database.
Written with AI assistance (Claude).
"""
import base64
import hashlib
import mimetypes
import re
import unicodedata
from datetime import datetime
from email import encoders
from email.charset import QP, Charset
from email.mime.base import MIMEBase
from email.parser import Parser
from email.policy import SMTP

MAIL, FILE = 'ERP Mail', 'ERP Mail File'
WAITING, LINKED = 'Waiting', 'Linked'
SLIP = 'Salary Slip'
FULL_COPY_HEADER = 'X-Cloud-Full-Copy'
CHECKED_HEADER = 'X-Cloud-Inside-Links'       # the filter's word for: this link for our own people may go to an address outside
FOOTER = 'email-footer-cell'
SLIP_TEXT = 'Your payslip for {month} is ready.'
REPORT_TEXT = '{report} is ready.'
# Trying again does not help: somebody has to look.
FINAL = {'file_needed': 'A file of this mail is empty.',
         'file_too_large': 'A file of this mail is too large.',
         'file_gone': 'A file of this mail is gone.',
         'not_a_file': 'An attachment of this mail is only a web address.',
         'payslip_other': 'A payslip can go only to its employee.',
         'payslip_address': 'The mail address for this payslip is not the employee\'s alone.',
         'payslip_two_addresses': 'The employee record has more than one mail address in one field.',
         'recipient_changed': 'The recipient of this mail was changed after it was written.',
         'waited_too_long': 'A file of this mail could not be prepared.',
         'waited': 'This mail could not be prepared.',
         'still_attached': 'A file of this mail could not be taken out.',
         'full_copy_differs': 'The files of this full copy are not the recorded ones.'}
WAITS = 'The files of this mail could not be taken out yet.'      # on the queue's own row, while nothing is kept beside it
_QUOTED = re.compile(r'"(?:[^"\\]|\\.)*"@\S*')        # "any, text"@x.example: nobody's here, and its text is no address
_ADDRESS = re.compile(r'[^\'\s<>,;:"()\[\]\\]+@[^\s<>,;:"()\[\]\\]+')      # cut only at signs no address has without quotes
_POLICY = SMTP.clone(refold_source='none')      # as Frappe's queue reads it


def wait_minutes(tries):
    """After a first failure one minute, then two, four ... at most an hour."""
    return min(2 ** max(int(tries) - 1, 0), 60)


def addresses(text):
    """Every mail address in a field a person filled: 'a@x.example, Name <b@x.example>'. Never a piece of one: `d'souza@` is not `souza@`."""
    found = _ADDRESS.findall(_QUOTED.sub(' ', unicodedata.normalize('NFC', str(text or ''))))
    return {(one[1:] if one[0] == "'" and one[-1] == "'" else one).rstrip("'.").lower() for one in found}


def waits(moment):
    """The queue row's own note of a mail whose files could not be taken out, with the first time (UTC)."""
    return f'{WAITS} First tried: {moment:%Y-%m-%d %H:%M:%S} UTC.'


def waits_since(note):
    found = re.fullmatch(re.escape(WAITS) + r' First tried: (\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC\.', str(note or '').strip())
    return datetime.strptime(found[1], '%Y-%m-%d %H:%M:%S') if found else None


def plain(address):
    """`family+pay@` and `family@` are one mailbox."""
    name, _, domain = str(address).strip().lower().rpartition('@')
    return f"{name.partition('+')[0] or name}@{domain}"


def about(text, doctype, name):
    return f'{doctype} {name}: {text}'


def without_word(message):
    """A mail that comes into the queue never carries the word for the mail server's filter: only `with_links` gives it, when the mail leaves."""
    if CHECKED_HEADER.lower() not in re.split(r'\r?\n\r?\n', str(message or ''), maxsplit=1)[0].lower():
        return message
    mail = read(message)
    del mail[CHECKED_HEADER]
    return mail.as_string()


def read(message):
    return Parser(policy=_POLICY).parsestr(str(message or ''))


def _is_mail(part):
    return part.get_content_maintype() == 'message'


def _holds(part):
    """Whether it is a container of this mail. A mail that is attached is one file, whatever is in it."""
    return part.is_multipart() and not _is_mail(part)


def _leaves(mail):
    return [leaf for each in mail.get_payload() for leaf in _leaves(each)] if _holds(mail) else [mail]


def _bytes(part):
    if not _is_mail(part):
        return part.get_payload(decode=True) or b''
    inner = part.get_payload()      # read as a mail, also when Frappe wrote it as base64
    text = inner if isinstance(inner, str) else ''.join(each.as_string() for each in inner)
    if str(part.get('Content-Transfer-Encoding') or '').strip().lower() == 'base64':
        return base64.b64decode(re.sub(r'\s', '', text))
    return text.encode('utf-8', 'surrogateescape')


def _body(part):
    return part.get_content_type() in ('text/html', 'text/plain') and part.get_content_disposition() != 'attachment' and not part.get_filename()


def _text(part):
    return (part.get_payload(decode=True) or b'').decode('utf-8', 'replace')


def _is_file(part, shown, picture_max):
    if _body(part):
        return False
    ident = str(part.get('Content-ID') or '').strip().strip('<>')
    small = part.get_content_maintype() == 'image' and len(part.get_payload(decode=True) or b'') <= picture_max
    return not (small and ident and f'cid:{ident}' in shown)


def files_in(message, picture_max):
    """[(name, bytes)] of every attached part, in order. Only small pictures the text shows are none (the mail server counts the same way)."""
    mail = read(message)
    shown = ''.join(_text(part) for part in _leaves(mail) if part.get_content_type() == 'text/html')
    return [(_name(part), _bytes(part)) for part in _leaves(mail) if _is_file(part, shown, picture_max)]


def _name(part):
    name = part.get_filename()
    return str(name) if name else 'file' + (mimetypes.guess_extension(part.get_content_type()) or '')


def without_files(message, picture_max):
    mail = read(message)
    shown = ''.join(_text(part) for part in _leaves(mail) if part.get_content_type() == 'text/html')

    def thin(part):
        if _holds(part):
            kept = [each for each in part.get_payload() if _holds(each) or not _is_file(each, shown, picture_max)]
            part.set_payload(kept)
            for each in kept:
                thin(each)
    thin(mail)
    return mail.as_string()


def _write(part, text):
    """As Frappe writes a text (quoted-printable): what it fills in later, for example the address to unsubscribe, is written for that."""
    charset = Charset('utf-8')
    charset.body_encoding = QP
    del part['Content-Transfer-Encoding']
    part.set_payload(re.sub(r'\r?\n', '\n', text), charset)


def _with_html(text, block):
    """After the mail's own text and before the footer; a page without our frame gets it before its end."""
    footer = text.find(FOOTER)
    at = text.rfind('</div>', 0, footer) if footer >= 0 else -1
    if at >= 0:
        at += len('</div>')
    else:
        found = list(re.finditer(r'</body\s*>', text, re.IGNORECASE))
        at = found[-1].start() if found else len(text)
    return f'{text[:at]}\n{block}\n{text[at:]}'


def with_links(message, block_html, block_text, to_outside=False):
    """The mail with the lines of its links in both of its texts. ValueError: it has no text to put them in. `to_outside`: the links are for one of
    our own people, at an address outside; the mail server's filter needs our word for that. A text that has such a link already gets no word."""
    mail, done = read(message), 0
    del mail[CHECKED_HEADER]
    if to_outside and not any('/received-file' in _text(part) for part in _leaves(mail) if _body(part)):
        mail[CHECKED_HEADER] = 'checked'
    for part in _leaves(mail):
        if not _body(part):
            continue
        kind = part.get_content_type()
        _write(part, _with_html(_text(part), block_html) if kind == 'text/html' else f'{_text(part).rstrip()}\n\n{block_text}\n')
        done += 1
    if not done:
        raise ValueError('no text')
    return mail.as_string()


def with_files(message, files, record):
    """The one mail that carries its files: a full copy, with its record's name in one header line. Every file is base64, so the mail server
    counts and compares the bytes that were recorded."""
    mail = read(message)
    if mail.get_content_type() != 'multipart/mixed':
        raise ValueError('no place for a file')
    for name, content in files:
        kind = (mimetypes.guess_type(name)[0] or 'application/octet-stream').split('/', 1)
        if kind[0] == 'message':        # an attached mail may not be base64, and then its bytes would not be the recorded ones
            kind = ['application', 'octet-stream']
        part = MIMEBase(*kind)
        part.set_payload(content)
        encoders.encode_base64(part)
        part.add_header('Content-Disposition', 'attachment', filename=re.sub(r'[\r\n]', '', name))
        mail.attach(part)
    del mail[FULL_COPY_HEADER]
    mail[FULL_COPY_HEADER] = record
    return mail.as_string()


def digest(content):
    return hashlib.sha256(content).hexdigest()


def as_recorded(files, recorded):
    """Whether each of [(size, sha256)] is in a Full Copy Record's lines (name, size, SHA-256). The one comparison, for the ERP before it sends and
    for the mail server's question."""
    known = {tuple(line.split('\t')[1:3]) for line in str(recorded or '').split('\n') if line.count('\t') == 2}
    return bool(files) and all((str(size), str(sha256).lower()) in known for size, sha256 in files)
