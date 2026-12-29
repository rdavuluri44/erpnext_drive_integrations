"""How a link looks to our own people: a card with name, size, kind and a small picture (P182). The contract stands in
`docs/guides/files-and-links.md`, section 7, "File cards". Nothing here is an opening, and nothing is written into the download record.

One lookup for each kind of id answers a `_Found`; the card and the picture both go through it, so a picture follows the right of its file."""
import hashlib
import hmac
import json
import re
import time

import frappe

from erpnext_drive_integrations.file_links import kept_files, kinds, mail_sending_rules as mails, pictures, quiet, rules, service, times
from erpnext_drive_integrations.phone_app import crash, signup

MOST = 50
AGAIN = frozenset(('not_checked', 'mailbox_unknown', 'chat_unavailable', 'drive_unavailable', 'busy', 'rate_limited'))
MESSAGES = {
    'files_invalid': 'This was not found.',
    'file_unsafe': 'This file is not safe.',
    'not_checked': 'This file is still being checked.',
    'no_picture': 'This file has no picture.',
    'busy': 'Try again in a few seconds.',
}
_STATUS = {'no_access': 403, 'rate_limited': 429}


class _Found:
    """A file this person may open now. `read()` answers (an open file, a refusal's code)."""

    def __init__(self, row, read, latest=None, private=False):
        self.name, self.size, self.sha256 = row.get('file_name'), int(row.get('size') or 0), row.get('sha256')
        self.path, self.read, self.latest, self.private = row.get('path') or '', read, latest, private


def message(code):
    from erpnext_drive_integrations.file_links import inside_rules
    for words in (MESSAGES, mails.MESSAGES, rules.MESSAGES, inside_rules.MESSAGES):
        if code in words:
            return words[code]
    return mails.MESSAGES['no_access']


def _no(code, **more):
    return {'code': code, 'message': message(code), 'again': code in AGAIN, **more}


def picture_allowed(sensitive, values=None):
    """The one place that says whether a sensitive file is shown as a picture; Chat's own small preview asks here too."""
    return not sensitive or bool((values or service.settings())['card_picture_sensitive'])


# ---------- who asks ----------

def _enter():
    service.require_feature()
    user = crash.require_user()
    if not kept_files.colleague(user):
        service.refuse(mails.MESSAGES['no_access'], 'no_access', frappe.PermissionError)
    return user, service.settings()


def _wait():
    return service.HOUR - int(time.time()) % service.HOUR


# ---------- one file behind an id ----------

def _links(asked, user):
    """{id: _Found or a code} for the ids of mails."""
    from erpnext_drive_integrations.file_links import who_opens
    out, rows = {}, {}
    fields = times.fields(service.DOCTYPE, ['name', 'state', 'expires_at', 'ends_utc', 'file_name', 'size', 'sha256', 'space_id', 'path', 'file_id',
                                            'always_latest', 'chat_room'])
    for ident in asked:
        name = service.company_link(ident)
        if name:
            rows[ident] = frappe.db.get_value(service.DOCTYPE, name, fields, as_dict=True)
        else:
            row, code = kept_files.find(ident, user)
            out[ident] = ({'file_not_found': 'link_not_found', 'mailbox_unknown': 'mailbox_unknown'}.get(code, 'no_access') if code
                          else 'in_archive' if int(row.get('in_archive') or 0) else _Found(row, _kept(row)))
    said = who_opens.may_open_many([(who_opens.SENT, row.get('name')) for row in rows.values()], user) if rows else {}
    for ident, row in rows.items():
        problem = said.get(row.get('name'), 'no_access') or rules.refusal(row.get('state'), times.ends(row), times.utc_now(), 0, 1)
        out[ident] = 'link_ended' if problem == 'link_locked' else problem or _Found(row, _drive(row))
    return out


def _drive(row):
    file = frappe._dict({key: row.get(key) for key in ('space_id', 'path', 'file_id', 'sha256', 'size', 'always_latest', 'chat_room')})

    def read():
        spool, _, _, problem = service._fetch(file, service.settings())
        return spool, problem
    return read


def _kept(row):
    def read():
        try:
            return open(kept_files.path(row.get('name')), 'rb'), None
        except OSError:
            return None, 'file_gone'
    return read


def _sent(asked, user):
    """{id: _Found or a code} for files the person put into mails."""
    from erpnext_drive_integrations.file_links import mail_rules
    names = [one for one in asked if mail_rules.POINTER_NAME.fullmatch(one)]
    rows = {row['name']: row for row in frappe.get_all(mails.FILE, filters={'name': ['in', names], 'user': user}, limit=0, fields=[
        'name', 'state', 'scan', 'file_name', 'size', 'sha256', 'space_id', 'path', 'file_id'])} if names else {}
    out = {}
    for one in asked:
        row = rows.get(one)
        if not row:
            out[one] = 'no_access'
        elif row['state'] == mails.READY:
            out[one] = _Found(row, _drive(dict(row, always_latest=0)))
        else:
            out[one] = 'file_unsafe' if row['state'] == mails.GONE and row['scan'] else 'file_gone' if row['state'] in (mails.GONE, mails.REMOVED) else 'not_checked'
    return out


def _chat(asked, user):
    """{id: _Found or a code} for files sent in chat. `inside.for_cards` asks for the right, now and in the file's own room, and answers the
    same for a file that is not there and for one of another room."""
    from erpnext_drive_integrations.file_links import inside
    return {link: found if isinstance(found, str) else _Found(*found) for link, found in inside.for_cards(asked, user).items()}


_LOOK = {'mail': _links, 'sent': _sent, 'chat': _chat}


def _look(asked, user):
    """{id as asked: _Found or a code}; one bad id never spoils the others."""
    out, groups = {}, {}
    for whole in asked:
        kind, _, ident = str(whole).partition(':')
        if isinstance(whole, str) and kind in _LOOK and re.fullmatch(r'[A-Za-z0-9_-]{4,140}', ident):
            groups.setdefault(kind, {})[ident] = whole
        else:
            out[whole] = 'link_not_found'
    for kind, idents in groups.items():
        found, none = _LOOK[kind](list(idents), user), 'no_access' if kind == 'chat' else 'link_not_found'
        out.update({whole: found.get(ident) or none for ident, whole in idents.items()})
    return out


# ---------- cards ----------

def _number(found):
    """The same content has the same number everywhere; a file that is always the latest has one of its own, for each version."""
    what = f'latest:{found.latest}' if found.latest else f'file:{found.sha256}'
    return hmac.new(rules._key(service.secret(), 'file-card'), what.encode(), hashlib.sha256).hexdigest()


def _sensitive(found, values):
    return rules.sensitive(f'{found.path}/{found.name}', rules.lines(values['sensitive_words']))


def _picture_problem(found, word, values):
    """Why there is no picture, known before the file is read. An unread file may have one: it is read then."""
    if not picture_allowed(_sensitive(found, values), values) or found.size > values['card_picture_source_mb'] * service.MB:
        return 'no_picture'
    if word and word not in pictures.KINDS:
        return 'no_picture'
    if not word and kinds.describe(found.name, None)['kind'] not in ('picture', 'pdf'):
        return 'no_picture'
    return 'no_picture' if not found.private and not found.latest and pictures.kept(found.sha256) == b'' else None


def _asked(files):
    if isinstance(files, str):
        try:
            files = json.loads(files)
        except ValueError:
            files = None
    if not isinstance(files, list) or not 1 <= len(files) <= MOST or not all(isinstance(one, str) and len(one) <= 160 for one in files):
        service.refuse(MESSAGES['files_invalid'], 'files_invalid')
    return files


@frappe.whitelist(methods=['POST'])
@quiet.call
def cards(files=None):
    """{cards: [one for each id, in the order asked]}. Refusals: not_available, not_signed_in, no_access, rate_limited (with `wait`),
    files_invalid."""
    user, values = _enter()
    asked = _asked(files)
    if not (signup.count('file-cards', user, service.HOUR, values['cards_per_person_hour'])
            and signup.count('file-card-ids', user, service.HOUR, values['card_ids_per_person_hour'], by=len(asked))):
        return _refused('rate_limited', wait=_wait())
    found = _look(list(dict.fromkeys(asked)), user)
    known = kinds.known([one.sha256 for one in found.values() if isinstance(one, _Found)])
    return {'cards': [_card(ident, found[ident], known, values) for ident in asked]}


def _card(ident, found, known, values):
    if not isinstance(found, _Found):
        return {'id': ident, 'may_open': False, **_no(found)}
    word = known.get(found.sha256)
    if word == 'program':
        return {'id': ident, 'may_open': False, **_no('file_unsafe')}
    return {'id': ident, 'may_open': True, 'again': False, 'file': _number(found), 'name': found.name, 'size': found.size,
            **kinds.describe(found.name, word), 'picture': not _picture_problem(found, word, values)}


# ---------- the picture ----------

def _refused(code, **more):
    """JSON, never with status 200."""
    frappe.local.response['http_status_code'] = _STATUS.get(code, 503 if code in AGAIN else 404)
    return {'ok': False, **_no(code, **more)}


@frappe.whitelist(methods=['POST'])
@quiet.call
def picture(id=None):  # noqa: A002 - the name the contract gives it
    """A JPEG of at most 256 by 256 pixels, or {ok: false, code, message, again} with 403, 404, 429 or 503."""
    user, values = _enter()
    if not signup.count('chat-preview', user, service.HOUR, values['previews_per_person_hour']):
        return _refused('rate_limited', wait=_wait())
    found = _look([id], user)[id] if isinstance(id, str) else 'link_not_found'
    if not isinstance(found, _Found):
        return _refused(found)
    word = kinds.known([found.sha256]).get(found.sha256)
    problem = _picture_problem(found, word, values)
    if problem:
        return _refused(problem)
    keep = not found.private and not found.latest
    made = pictures.kept(found.sha256) if keep else None
    if made is None:
        frappe.db.commit()      # nothing of ours is written yet; a snapshot is not held while the file is fetched
        try:
            with pictures.place(user):
                made, problem = _make(found, keep, values)
        except pictures.Busy:
            return _refused('busy', wait=pictures.WAIT)
    if problem:
        return _refused(problem)
    return _jpeg(made) if made else _refused('no_picture')


def _make(found, keep, values):
    stream, problem = found.read()
    if problem:
        return None, problem
    with stream:
        if stream.seek(0, 2) > values['card_picture_source_mb'] * service.MB:
            return None, 'no_picture'       # "always the latest" may have grown
        stream.seek(0)
        head = stream.read(kinds.HEAD)
        word = kinds.remember(found.sha256, head) if not found.latest else kinds.family(head)
        try:
            made = pictures.make(stream) if word in pictures.KINDS else b''
        except pictures.Stopped:
            if keep:
                pictures.leave(found.sha256)
            return None, 'no_picture'
        except (RuntimeError, OSError) as error:
            quiet.log('File cards: the picture maker broke', error)
            return None, 'no_picture'       # not remembered: the next one tries again
    if keep:
        pictures.keep(found.sha256, made)
    return made, None


def _jpeg(content):
    from werkzeug.wrappers import Response
    response = Response(content, status=200, content_type='image/jpeg')
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
