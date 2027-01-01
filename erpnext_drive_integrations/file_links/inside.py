"""Files for signed-in people (P181, P73, P74, P86, P106; owner, 4 December 2026): a project's Drive space in the
app, and a file sent in chat. The rules are in `inside_rules.py`; the calls are in `api.py`.

**Who reaches Drive how** (owner, 5 December 2026: Drive accepts the app's own sign-in token). A person's own files
and the spaces they are a member of in Drive are read and written by the app at Drive itself, with the person's own
token; this server has no part in it. What goes through the business system is what only it can decide:

1. **A project's Drive space** (the photo store's spaces). They belong to the store's Drive account and people are
   not members of them; the business system lets a person into the folders of their own sites (the photo store's
   rule). `places` lists them, the photo store's `files` lists a folder, `details` answers one file and `fetch`
   hands its bytes over, read with the store's account: the whole file, or one part of it (`fetch_part`, #225
   need 11) so a large file reaches the phone over a weak signal and goes on where it stopped. Every part checks
   the person's folders again; the first opening of a file version by a person in an hour is written in the Access
   Log.
2. **A file sent in chat.** The original is kept once, in Drive, and the message keeps a link:
   - `chat_link`: a file that is already in a project's space, which the sender may read;
   - `chat_upload`: a file from the phone, kept first in the room's folder (`inside_rules.chat_home`);
   - both write an **inside link**: a File Link with no secret and no page, sent through "Chat", with the room it
     was sent to. `chat_file` opens it for a signed-in person who is in that room now (asked of the chat server
     through the business system's bot), while the link is open and in its time. Every opening writes one row of
     the download record with the person's name. Nobody else opens it, also not with the address.

Drive's address, the store account's token and a space's id are in no answer and no log. A refusal carries a code.
"""
import hashlib
import json
import mimetypes
import secrets
import sys
import tempfile
import time
from datetime import timedelta

import frappe
from frappe.utils import get_url, now_datetime

from erpnext_drive_integrations.file_links import quiet
from erpnext_drive_integrations.chat_rooms import rules as chat_rules
from erpnext_drive_integrations.chat_rooms.matrix import ChatError
from erpnext_drive_integrations.drive_store import drive
from erpnext_drive_integrations.file_links import drive_files, incoming, inside_rules, rule_table, rules, service, times
from erpnext_drive_integrations.phone_app import crash, signup, signup_rules

DOCTYPE = rules.DOCTYPE
HOUR, DAY, MB = service.HOUR, service.DAY, service.MB
CHUNK = 256 * 1024
CHAT = 'Chat'
PRIVATE, PRIVATE_FILE = 'Private chat', 'File in a private chat'      # what the lists show of a chat between people
SPACE_FIELD = 'chat_space_id'   # File Link Settings: the company chat space's Drive id, written at its first use


def refuse(code, exc=None, message=None):
    service.refuse(message or inside_rules.MESSAGES.get(code) or rules.MESSAGES[code], code, exc)


def _enter():
    """The start of every call here: the switch, the sign-in, the settings."""
    service.require_feature()
    return crash.require_user(), service.settings()


# ---------- a project's Drive space in the app ----------

def places():
    """The projects whose Drive space the person may open, each with the folders of their own sites in it."""
    user, _ = _enter()
    from erpnext_drive_integrations.drive_store import api as store
    mine = sorted(store.allowed_sites(user))
    rows = frappe.get_all('Field Site', filters={'name': ['in', mine]},
                          fields=['name', 'site_name', 'project']) if mine else []
    projects = {}
    for row in rows:
        if row.get('project'):
            projects.setdefault(row['project'], set()).add(drive.safe_part(row.get('site_name')))
    out = []
    for project in sorted(projects):
        out.append({'project': project,
                    'label': frappe.db.get_value('Project', project, 'project_name') or project,
                    'has_files': bool(frappe.db.get_value('Drive Project Space', {'project': project}, 'space_id')),
                    'folders': sorted(projects[project])})
    return {'projects': out}


def _file(found, values):
    return {'name': found['name'], 'path': found['path'], 'size': found['size'], 'modified': found['modified'],
            'type': found['type'], 'version': found['etag'], 'image': drive.is_image(found['path']),
            'sensitive': rules.sensitive(found['path'], rules.lines(values['sensitive_words'])),
            'too_large': found['size'] > values['max_file_mb'] * MB,
            'part_bytes': values['part_mb'] * MB, 'too_large_for_parts': found['size'] > values['part_file_mb'] * MB}


def details(project=None, path=None):
    """What Drive says about one file the person may read."""
    user, values = _enter()
    return dict(_file(service.readable_file(user, project, path), values), project=project)


def fetch(project=None, path=None):
    """One file the person may read, as an open temporary spool: `{file, name, size, sha256}`. The caller sends it
    and closes it."""
    user, values = _enter()
    signup.limited('file-fetch', user, HOUR, values['fetches_per_person_hour'])
    found = service.readable_file(user, project, path)
    spool = tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY)
    try:
        sha256, size = service.proof(found, values, into=spool)
        _opened(user, project, found)
    except Exception:
        spool.close()
        raise
    spool.seek(0)
    return {'file': spool, 'name': rules.file_name(found['path']), 'size': size, 'sha256': sha256}


def fetch_part(project=None, path=None, start=None, version=None):
    """One part of a file the person may read: bytes `start` to the end of the part (`part_mb`) of the version
    `version` (as `details` answered it), as an open temporary spool: `{file, name, size, sha256, start, total,
    version, checksum}` (`size` and `sha256` are the part's; `total` and `checksum`, Drive's own, the whole file's).
    A file changed since `version` is refused (`file_changed`); the caller starts again. The caller sends it and
    closes it."""
    user, values = _enter()
    signup.limited('file-fetch-part', user, HOUR, values['parts_per_person_hour'])
    try:
        start, version = inside_rules.part_args(start, version)
    except rules.LinkError as error:
        service.refuse_error(error)
    found = service.readable_file(user, project, path)
    if found['etag'] != version:
        refuse('file_changed', message='The file was changed in Drive while it came. Open it again.')
    if found['size'] > values['part_file_mb'] * MB:
        refuse('file_too_large', message=f"This file is larger than {values['part_file_mb']} MB, the most the "
                                         'phone fetches.')
    try:
        end = inside_rules.part_end(start, found['size'], values['part_mb'] * MB)
    except rules.LinkError as error:
        service.refuse_error(error)
    if start == 0 or not frappe.cache.get_value(_opening_key(user, project, found)):
        # An opening counts against the files a person opens in an hour, as a whole fetch does: a small file in one
        # part never goes around that limit. A resumed download (a later part of an opened version) does not.
        signup.limited('file-fetch', user, HOUR, values['fetches_per_person_hour'])
    spool, digest = tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY), hashlib.sha256()
    try:
        try:
            for piece in drive_files.part(found['space_id'], found['path'], start, end, version):
                digest.update(piece)
                spool.write(piece)
        except drive_files.FileChanged:
            refuse('file_changed', message='The file was changed in Drive while it came. Open it again.')
        except drive_files.FileGone:
            refuse('file_not_found', frappe.DoesNotExistError, 'This file was not found in Drive.')
        except (drive.DriveError, ValueError) as error:
            quiet.log('File links: Drive could not hand over a part of a file', error)
            refuse('drive_unavailable')
        _opened(user, project, found)
    except Exception:
        spool.close()
        raise
    spool.seek(0)
    return {'file': spool, 'name': rules.file_name(found['path']), 'size': end - start + 1,
            'sha256': digest.hexdigest(), 'start': start, 'total': found['size'], 'version': version,
            'checksum': found.get('checksum') or ''}


def _opening_key(user, project, found):
    """The cache key of one opening: this person, this file version, this hour (keyed with the site's key, so it
    names nobody)."""
    opening = '|'.join((user, project, found['path'], found['etag']))
    return signup_rules.count_key(signup.secret(), 'file-open', opening, str(int(time.time()) // HOUR))


def _opened(user, project, found):
    """The Access Log (Frappe's `make_access_log`, as the person): one row per person, file version and hour, so a
    file fetched in parts is one row, not one a part. The opening is marked only after the row is written: a log
    that cannot be written fails the call, and the next try writes it."""
    key = _opening_key(user, project, found)
    if frappe.cache.get_value(key):
        return
    from frappe.core.doctype.access_log.access_log import make_access_log
    try:
        make_access_log(doctype='Project', document=project, method='file_links.fetch',
                        file_type=found['path'].rsplit('.', 1)[-1][:10] if '.' in found['path'] else '',
                        page=found['path'])
    except Exception as error:  # noqa: BLE001 - nothing is handed over without its row; a code tells the app to try again
        quiet.log('File links: the Access Log could not be written', error)
        refuse('log_unavailable')
    frappe.cache.set_value(key, 1, expires_in_sec=HOUR + 60)


# ---------- the chat room ----------

def _bot():
    from erpnext_drive_integrations.chat_rooms import sync
    return sync.bot()


def _chat_name(user):
    from erpnext_drive_integrations.chat_rooms import sync
    return frappe.db.get_value('User', user, sync.CHAT_NAME_FIELD)


def _chat_down():
    quiet.log('File links: the chat server could not be asked about a room', sys.exc_info()[1])
    refuse('chat_unavailable')


def member_of(user, room, chat=None, describe=False, absent_ok=False):
    """The person is in this room now, by the chat server's own word (asked through the bot); else a refusal.
    With `absent_ok`, None for a room the bot is not in. With `describe`, answers the room's fixed address (without its server) and its name."""
    try:
        room = inside_rules.room_id(room)
    except rules.LinkError as error:
        service.refuse_error(error)
    chat = chat or _bot()
    if not chat:
        refuse('chat_unavailable')
    name = _chat_name(user)
    if not chat_rules.valid_chat_name(name):
        refuse('no_chat_name', frappe.PermissionError)
    try:
        state = chat.membership(room, chat_rules.user_id(name, chat.server))
    except ChatError as error:
        if error.status in (403, 404):
            if absent_ok:
                return None
            refuse('room_unknown', frappe.PermissionError)
        _chat_down()
    if state != 'join':
        refuse('not_a_member', frappe.PermissionError)
    if not describe:
        return room, None, None
    try:
        return room, inside_rules.local_alias(chat.alias(room), chat.server), chat.name(room) or ''
    except ChatError:
        _chat_down()


def _audience(user, room, people):
    """Who may open a file sent in this chat: `(room, alias, room name, None)` for a room the business system is in (its
    people, asked at every opening), else `(room, None, None, [accounts])`: the sender names the people of a chat the bot
    is not in, as with a mail, and only they and the sender ever open the file. The names cannot be checked against the
    chat. Somebody without an active account here is left out: they could not sign in to open it."""
    known = member_of(user, room, describe=True, absent_ok=True)
    if known:
        return (*known, None)
    from erpnext_drive_integrations.chat_rooms import sync
    names = inside_rules.people_names(people)
    if names is None:
        refuse('room_unknown', frappe.PermissionError)
    accounts = {user} | {frappe.db.get_value('User', {sync.CHAT_NAME_FIELD: name, 'enabled': 1}, 'name')
                         for name in names if chat_rules.valid_chat_name(name)}
    return inside_rules.room_id(room), None, None, sorted(accounts - {None})


def _link(user, room, room_name, found, sha256, size, values, always_latest, request_id, project=None, people=None):
    """Write the inside link of a file sent in a room and answer it with the message to post. Of a chat between people the
    record's lists show neither the file (name, size, fingerprint) nor who may open it: that is what a private chat says. It is kept in
    `chat_private`, which no role reads, and not in the kept answer either (`sent` adds it for the sender)."""
    now = now_datetime()
    life = values['chat_link_days']
    ends = now + timedelta(days=life) if life else None
    name = found.get('name') or rules.file_name(found['path'])
    kind = found.get('type') or mimetypes.guess_type(name)[0] or ''
    proof = {'file_id': found.get('file_id'), 'size': size, 'sha256': sha256, 'drive_etag': found.get('etag'), 'drive_checksum': found.get('checksum')}
    private = people and {'people': people, 'name': name, 'path': found['path'], 'type': kind, 'room': room, **proof}
    doc = service._insert(frappe.get_doc({
        'doctype': DOCTYPE, 'state': rules.OPEN, 'made_by': user, 'made_at': now,
        'for_whom': PRIVATE if private else f'Chat room: {room_name or room}'[:rules.FOR_WHOM_MAX],
        'sent_through': CHAT, 'chat_private': json.dumps(private) if private else None,
        'inside_only': 1, 'chat_room': None if private else room, 'chat_room_name': (room_name or '')[:140],
        'project': None if private else project, 'space_id': found['space_id'], 'path': None if private else found['path'],
        **({key: None for key in proof} if private else proof), 'file_name': PRIVATE_FILE if private else name, 'days': life,
        'expires_at': ends, 'ends_utc': times.real(ends) if ends else None, 'downloads_allowed': 0, 'downloads_used': 0, 'needs_code': 0,
        'always_latest': 1 if rules.flag(always_latest) else 0, 'code_tries_used': 0, 'request_id': request_id,
        # No secret: the page's calls find a link by the keyed hash of one, and this is none.
        'token_seed': None, 'token_digest': 'inside-' + secrets.token_hex(24)}))
    if private:
        return {'link': doc.name, 'private': True}
    return _answer(doc, name, kind, room, room_name)


def _answer(row, name, kind, room, room_name=None):
    ends, link = times.shown(row), row.get('name')
    address = inside_rules.inside_address(get_url(), link)
    valid_text = rules.valid_text(int(row.get('days') or 0), ends) if ends else ''
    size, until = int(row.get('size') or 0), str(ends or '')
    return {'link': link, 'state': rules.SHOWN[rules.OPEN], 'inside': True, 'room': room,
            'room_name': room_name or None, 'file_name': name, 'size': size, 'sha256': row.get('sha256'), 'type': kind,
            'image': drive.is_image(name), 'valid_until': until, 'valid_text': valid_text,
            'always_latest': bool(row.get('always_latest')), 'address': address,
            'message': inside_rules.message(link, name, size, kind, until, valid_text, address)}


def sent(answer):
    """The answer of `chat_link` or `chat_upload`, also of a repeat. For a file between people only its name was kept."""
    if not answer.get('private'):
        return answer
    fields = times.fields(DOCTYPE, ['name', 'expires_at', 'ends_utc', 'days', 'always_latest', 'chat_private'])
    row = frappe.db.get_value(DOCTYPE, {'name': answer['link'], 'made_by': frappe.session.user}, fields, as_dict=True)
    if not row or not row.get('chat_private'):        # `made_by`: only the sender is told
        refuse('not_found', frappe.DoesNotExistError)
    kept = json.loads(row.get('chat_private'))
    return {**{key: value for key, value in answer.items() if key != 'private'},
            **_answer({**{field: row.get(field) for field in fields}, 'size': kept['size'], 'sha256': kept['sha256']}, kept['name'], kept['type'], kept['room'])}


def chat_link(room=None, project=None, path=None, always_latest=None, request_id=None, people=None):
    """A file that is already in a project's Drive space, sent in a room: the sender is in the room and may read
    the file. Nothing is copied."""
    user, values = _enter()
    signup.limited('chat-file', user, DAY, values['chat_files_per_person_day'])
    room, _, name, people = _audience(user, room, people)
    found = service.readable_file(user, project, path)
    with tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY) as spool:
        sha256, size = service.proof(found, values, into=spool)
        rule_table.check('chat', spool, found['name'])
    return _link(user, room, name, found, sha256, size, values, always_latest, request_id, project=project, people=people)


def take_upload(upload, limit_mb):
    """The uploaded file read through once into a temporary spool, with its SHA-256 and size: `(spool, sha256,
    size)`. Refused without a file, empty, or larger than `limit_mb`."""
    stream = getattr(upload, 'stream', None) if upload is not None else None
    if stream is None:
        refuse('file_needed')
    spool, digest, size, limit = tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY), hashlib.sha256(), 0, limit_mb * MB
    while True:
        piece = stream.read(CHUNK)
        if not piece:
            break
        size += len(piece)
        if size > limit:
            spool.close()
            refuse('file_too_large', message=f'This file is larger than {limit_mb} MB, the most that is sent in chat.')
        digest.update(piece)
        spool.write(piece)
    if not size:
        spool.close()
        refuse('file_empty')
    spool.seek(0)
    return spool, digest.hexdigest(), size


def _scanned(spool, user):
    """P273 (16 December 2026): a file sent in chat is scanned before it is kept, and refused when it is infected or when
    the scanner did not read it. The chat server did this while it kept the files; Drive's own scan comes only afterwards.
    A scanner that hangs is given up after 45 seconds; two at once (`incoming.in_turn`). Nothing is kept of an infected file, so it has no
    record: the row in the Error Log names the account it came from, and neither the file nor the chat."""
    found, detail = incoming.in_turn(lambda: incoming.scan_stream(spool))
    spool.seek(0)
    if found == incoming.INFECTED:
        quiet.log('File links: a file sent in chat had a virus; it was refused', virus=detail, reference_doctype='User', reference_name=user)
        refuse('infected')
    if found != incoming.CLEAN:
        quiet.log('File links: a file sent in chat could not be scanned')
        refuse('not_scanned')


def _sha1(spool):
    """The file's checksum as Drive writes its own: a small picture is checked against it without reading the whole file."""
    digest = hashlib.sha1(usedforsecurity=False)
    while piece := spool.read(CHUNK):
        digest.update(piece)
    spool.seek(0)
    return 'SHA1:' + digest.hexdigest()


def _same_file(row, found):
    """Whether Drive still holds the file that was sent, by its size and Drive's checksum."""
    sums = [next((word[5:].lower() for word in str(text or '').split() if word.upper().startswith('SHA1:')), None)
            for text in (row.get('drive_checksum'), found.get('checksum'))]
    return int(row.get('size') or 0) == int(found.get('size') or 0) and (None in sums or sums[0] == sums[1])


def _company_space():
    """The Drive space for rooms without a project, made at its first use by the store's account."""
    existing = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, SPACE_FIELD)
    if existing:
        return existing
    # ponytail: two first uploads at the same moment can create two spaces; the second id wins and the first
    # space stays with its one file, which its link still opens. Add a lock if that is ever seen.
    space_id = drive.create_space(inside_rules.COMPANY_SPACE, 'Files sent in chat rooms without a project (ERPNext)')
    frappe.db.set_single_value(rules.SETTINGS_DOCTYPE, SPACE_FIELD, space_id)
    return space_id


def _home(alias, room):
    """Which Drive space and folder keep this room's files (`inside_rules.chat_home`)."""
    sites = frappe.get_all('Field Site', fields=['name', 'project'])
    try:
        spaces = chat_rules.wanted_spaces(frappe.conf.get('chat_spaces') or [])
    except chat_rules.RuleError:
        spaces = []
    home = inside_rules.chat_home(alias, room, sites, spaces)
    if home['project']:
        from erpnext_drive_integrations.drive_store import api as store
        return home, store.project_space(home['project'])
    return home, _company_space()


def chat_upload(room=None, name=None, upload=None, always_latest=None, request_id=None, taken=None, people=None):
    """A file from the phone, sent in a room: kept first in the room's folder in Drive, then linked. `taken` is
    the upload already read (`take_upload`), when the caller read it for the request's fingerprint."""
    user, values = _enter()
    signup.limited('chat-file', user, DAY, values['chat_files_per_person_day'])
    spool = None
    try:
        room, alias, room_name, people = _audience(user, room, people)
        try:
            kept_as = inside_rules.upload_name(name, rule_table.names_refused('chat'))
        except rules.LinkError as error:
            service.refuse_error(error)
        spool, sha256, size = taken or take_upload(upload, values['chat_upload_mb'])
        _scanned(spool, user)
        rule_table.check('chat', spool, kept_as)
        kind = mimetypes.guess_type(kept_as)[0] or 'application/octet-stream'
        try:
            home, space_id = ({'project': None, 'folder': inside_rules.BETWEEN_PEOPLE}, _company_space()) if people \
                else _home(alias, room)
            path = inside_rules.chat_path(home['folder'], now_datetime(), request_id or secrets.token_hex(4), kept_as)
            sha1 = _sha1(spool)
            file_id = drive_files.store(space_id, path, spool, kind)
        except (drive.DriveError, ValueError) as error:
            quiet.log('File links: Drive could not keep a file sent in chat', error)
            refuse('drive_unavailable')
        found = {'space_id': space_id, 'path': path, 'file_id': file_id, 'type': kind, 'name': kept_as,
                 'checksum': sha1}
        return _link(user, room, room_name, found, sha256, size, values, always_latest, request_id,
                     project=home['project'], people=people)
    finally:
        if spool is not None:
            spool.close()


# ---------- opening a file sent in chat ----------

CARD_SECONDS = 8       # for all the questions about the rooms and files of one answer; what is left over is asked again later


def _inside_link(link):
    return _chat_row(link) or refuse('not_found', frappe.DoesNotExistError)


def _chat_row(link):
    name = inside_rules.link_name(link)
    fields = times.fields(DOCTYPE, ['name', 'state', 'inside_only', 'sent_through', 'expires_at', 'ends_utc', 'chat_room', 'chat_private', 'space_id',
                                    'path', 'file_name', 'sha256', 'size', 'always_latest', 'days', 'drive_checksum'])
    row = name and frappe.db.get_value(DOCTYPE, {'name': name, 'inside_only': 1, 'sent_through': CHAT}, fields, as_dict=True)
    if not row:
        return None
    kept = row.get('chat_private')
    if kept:
        kept = json.loads(kept)
        row = {**{field: row.get(field) for field in fields}, 'chat_private': None, 'people': kept['people'], 'path': kept['path'], 'file_name': kept['name'],
               'size': kept['size'], 'sha256': kept['sha256'], 'drive_checksum': kept['drive_checksum']}
    return row


def chat_file(link=None, preview=None):
    """A file sent in chat, for a person who is in its room now. Answers `{file, name, size, sha256}` (an open
    temporary spool) or, with `preview`, `{preview: bytes, name}` (a small picture made by Drive). A refusal after
    the room check writes its row in the download record."""
    user, values = _enter()
    if rules.flag(preview):
        signup.limited('chat-preview', user, HOUR, values['previews_per_person_hour'])
    else:
        signup.limited('file-fetch', user, HOUR, values['fetches_per_person_hour'])
    row = _inside_link(link)
    people = row.get('people')
    if people:
        if user not in people:
            refuse('not_found', frappe.DoesNotExistError)
    else:
        member_of(user, row.get('chat_room'))
    name = row.get('name')
    state, ends = service.life(row)
    problem = inside_rules.inside_refusal(state, ends, times.utc_now(), row.get('days') if values['chat_link_days'] else 0)
    if problem:
        return _refused(name, user, problem, bool(people))
    if rules.flag(preview):
        if not drive.is_image(row.get('file_name') or ''):
            refuse('not_an_image')
        from erpnext_drive_integrations.file_links import cards
        if not cards.picture_allowed(rules.sensitive(f"{row.get('path') or ''}/{row.get('file_name')}", rules.lines(values['sensitive_words'])), values):
            refuse('no_picture')
        try:
            if not row.get('always_latest') and not _same_file(row, drive_files.resolve(row.get('space_id'), row.get('path'))):
                return _refused(name, user, 'file_changed', bool(people))
            content = drive.read_file(row.get('space_id'), row.get('path'), inside_rules.PREVIEW_PX)
        except (drive.DriveError, ValueError) as error:
            if isinstance(error, drive_files.FileGone) or ' 404 ' in str(error):
                return _refused(name, user, 'file_gone', bool(people))
            quiet.log('File links: Drive could not make a preview', error)
            refuse('drive_unavailable')
        return {'preview': content, 'name': row.get('file_name')}
    spool, sha256, size, problem = _bytes(row, values)
    if problem:
        return _refused(name, user, problem, bool(people))
    service._event(name, rules.DOWNLOAD, 'ok', rules.CODE_NONE, sha256, size, opened_by=user, private=bool(people))
    return {'file': spool, 'name': row.get('file_name'), 'size': size, 'sha256': sha256}


def _bytes(row, values):
    """The file as Drive has it now, `(open spool, sha256, size, None)`, or `(None, None, None, a refusal's code)`."""
    sha256 = size = problem = None
    spool = tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY)
    try:
        sha256, size = drive_files.fingerprint(row.get('space_id'), row.get('path'), values['max_file_mb'] * MB,
                                               into=spool)
    except drive_files.TooLarge:
        problem = 'file_too_large'
    except drive_files.FileGone:
        problem = 'file_gone'
    except (drive.DriveError, ValueError) as error:
        quiet.log('File links: Drive could not hand over a file sent in chat', error)
        problem = 'drive_unavailable'
    if not problem and not row.get('always_latest') and rules.changed(row.get('sha256'), row.get('size'), sha256, size):
        problem = 'file_changed'
    if problem:
        spool.close()
        return None, None, None, problem
    spool.seek(0)
    return spool, sha256, size, None


# ---------- the cards of files sent in chat ----------

def for_cards(asked, user):
    """For `cards.py`: {link: (row, read, latest, private)} for each file this person may open now, else {link: a refusal's code}.

    The right is the one of an opening, asked now: the person is in the file's own room, by the chat server's word, or is one of the
    people its sender named. A file that is not there and one of another chat have the same answer, also while the chat server cannot
    be asked: then it is `chat_unavailable` for both. Nothing of the file goes with a refusal, and nothing is written."""
    values, now = service.settings(), times.utc_now()
    until = time.monotonic() + CARD_SECONDS
    out, rows, rooms, strange = {}, {}, {}, []
    for link in asked:
        row = _chat_row(link)
        people = row and row.get('people')
        if not row or (people and user not in people):
            strange.append(link)
        elif people:
            rows[link] = row
        else:
            rooms.setdefault(row.get('chat_room'), {})[link] = row
    there = _in_rooms(user, list(rooms), bool(strange), until)
    for room, files in rooms.items():
        if there[room]:
            rows.update(files)
        else:
            strange += [link for link in files if there[room] is False]
            out.update({link: 'chat_unavailable' for link in files if there[room] is None})
    out.update(dict.fromkeys(strange, 'chat_unavailable' if there.get(None, False) is None else 'no_access'))
    for link, row in rows.items():
        state, ends = service.life(row)
        out[link] = inside_rules.inside_refusal(state, ends, now, row.get('days') if values['chat_link_days'] else 0) \
            or _for_card(row, values, until)
    return out


def _left(until):
    return max(1, until - time.monotonic())


def _in_rooms(user, rooms, strange, until):
    """{room: whether the person is in it, or None when that cannot be known now}. With `strange` the chat server is asked something
    also for the files that have no room for this person, under None: their answer then tells nobody that a file exists."""
    chat, name = _bot(), _chat_name(user)
    wanted, out = [*rooms, *([None] if strange else [])], {}
    if chat and not chat_rules.valid_chat_name(name):
        return dict.fromkeys(wanted, False)
    for room in wanted:
        out[room] = None
        if not chat or time.monotonic() > until:
            continue
        person, chat.timeout = chat_rules.user_id(name, chat.server), _left(until)
        try:
            out[room] = chat.membership(room, person) == 'join' if room else bool(chat.exists(person)) and False
        except ChatError as error:
            if error.status in (403, 404):
                out[room] = False       # the business system is not in this room, so nobody opens its files
            else:
                quiet.log('File links: the chat server could not be asked about a room', error)
                chat = None             # not once more for each of the others
    return out


def _for_card(row, values, until):
    """A file sent as "always the latest" is asked for in Drive: its card names the version of now."""
    latest, row = None, dict(row)
    if row.get('always_latest'):
        if time.monotonic() > until:
            return 'drive_unavailable'
        try:
            found = drive_files.resolve(row.get('space_id'), row.get('path'), _left(until))
        except drive_files.FileGone:
            return 'file_gone'
        except (drive.DriveError, ValueError) as error:
            quiet.log('File links: Drive could not be asked about a file', error)
            return 'drive_unavailable'
        latest = f"{row['name']}:{found.get('checksum') or found.get('etag')}:{found.get('size')}"
        row.update(sha256=None, size=found.get('size'))

    def read():
        spool, _, _, problem = _bytes(row, values)
        # The card says what our record knows; a file that was changed since has no picture, and its opening refuses it.
        return spool, 'no_picture' if problem in ('file_changed', 'file_too_large') else problem
    return row, read, latest, bool(row.get('people'))


def _refused(link, user, code, private=False):
    """A refusal that stays on record: an ordinary answer `{ok: false, code, message}`, so its row is saved."""
    service._event(link, rules.REFUSED, code, opened_by=user, private=private)
    response = getattr(frappe.local, 'response', None)
    if isinstance(response, dict):
        response['code'] = code
    return {'ok': False, 'code': code, 'message': rules.MESSAGES[code]}
