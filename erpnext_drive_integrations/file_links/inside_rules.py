"""Files for signed-in people (P181, P73, P74; owner, 4 December 2026): the rules, without Frappe. `inside.py`
applies them on a site.

Two things are ruled here:

* **A file sent in chat lives in Drive, and the message keeps a link.** The link is an *inside link*: a File Link
  with no secret and no public page, opened by a signed-in person who is in the room now. Where a file uploaded
  into a room is kept is `chat_home` (which Drive space) and `chat_folder` / `chat_path` (which folder and name).
* **What a chat message carries** for such a file (`message`), so every client shows the same.

The numbers are settings in `rules.py` (`fetches_per_person_hour`, `chat_files_per_person_day`, `chat_upload_mb`,
and for a file fetched in parts `part_file_mb`, `part_mb`, `parts_per_person_hour`).

**A large file in parts** (P244, #225 need 11, 13 December 2026): `fetch` with `start` and `version` answers one part
(`part_args`, `part_end`), so the phone fetches a big file over a weak signal and goes on where it stopped.
"""
import json
import re

from erpnext_drive_integrations.chat_rooms import rules as chat_rules
from erpnext_drive_integrations.file_links import file_rule
from erpnext_drive_integrations.file_links.rules import LinkError, file_name

# The folder of a project's Drive space that holds the files of that project's chat rooms. A site folder is made by
# `drive.safe_part`, which never writes a bracket, so no site folder can have this name: the photo store's rule
# (a person opens only their own site folders) keeps everyone out of it, and a chat file is opened only through its
# link, by the people in the room.
CHAT_FOLDER = 'Chat (rooms)'
# The Drive space for rooms without a project (owner "go", 4 December 2026: "a company chat folder arranged by space
# and room"), and its folder for rooms the company's list of spaces does not name.
COMPANY_SPACE = 'Chat files'
OTHER_ROOMS = 'Other rooms'
# Files of chats the business system is not in (two people, or a few): only the people named may open them.
BETWEEN_PEOPLE = 'Between people'
PEOPLE_MAX = 500
# With the server's name (rooms up to version 11), or the 43 characters of a hash alone (version 12).
ROOM_ID = re.compile(r'!(?:[A-Za-z0-9._=/+-]{1,200}:[A-Za-z0-9.-]{1,200}(?::\d{1,5})?|[A-Za-z0-9_-]{43})')
LINK_NAME = re.compile(r'[A-Za-z0-9-]{6,60}')
NAME_MAX = 120
PREVIEW_PX = 256
# The key of our part of a chat message (a Matrix event's content may carry keys of its sender's own).
MESSAGE_KEY = 'com.unformat.file_link'
CALL = '/api/method/erpnext_drive_integrations.file_links.api.chat_file'

# The sentences the calls answer, by refusal code (those of `rules.MESSAGES` are used too).
MESSAGES = {
    'room_invalid': 'This is not a chat room.',
    'room_unknown': 'Files cannot be sent in this room: the business system is not in it.',
    'not_a_member': 'You are not in this chat room.',
    'no_chat_name': 'Your account has no chat name yet. Ask the admin.',
    'chat_unavailable': 'The chat cannot be asked now. Try again in a few minutes.',
    'file_needed': 'Choose a file to send.',
    'file_empty': 'This file is empty.',
    'name_invalid': 'This file needs a name.',
    'type_refused': file_rule.PROGRAM_TEXT, 'file_locked': file_rule.LOCKED_TEXT, 'file_macros': file_rule.MACRO_TEXT,
    'infected': 'This file has a virus. It was not sent.',
    'not_scanned': 'The file could not be checked. Try again later.',
    'not_an_image': 'Only a picture has a preview.',
    'no_picture': 'This file has no picture.',
    'not_found': 'This file was not found.',
    'part_invalid': 'Name the part to fetch: where it starts in the file, and the file\'s version.',
    'log_unavailable': 'The file cannot be opened now. Try again in a few minutes.',
}


def room_id(value):
    """A chat room as the app names it (its Matrix room ID), or a refusal (`room_invalid`)."""
    value = value.strip() if isinstance(value, str) else ''
    if not ROOM_ID.fullmatch(value):
        raise LinkError(MESSAGES['room_invalid'], 'room_invalid')
    return value


START = re.compile(r'[0-9]{1,15}')
# An ETag as Drive writes it, without its quotes: printable ASCII without a space or a quote (it goes into If-Match).
VERSION = re.compile(r'[!#-~]{1,200}')


def part_args(start, version):
    """The part a caller names: `start` (a byte offset, as a whole number) and `version` (as `details` answered it),
    or a refusal (`part_invalid`)."""
    start = str(start).strip() if isinstance(start, (str, int)) and not isinstance(start, bool) else ''
    version = version.strip() if isinstance(version, str) else ''
    if not START.fullmatch(start) or not VERSION.fullmatch(version):
        raise LinkError(MESSAGES['part_invalid'], 'part_invalid')
    return int(start), version


def part_end(start, size, part_bytes):
    """The last byte of the part that starts at `start` (at most `part_bytes` long, never past the file's end), or
    a refusal (`part_invalid`) for a start that is not inside the file."""
    if start >= size:
        raise LinkError(MESSAGES['part_invalid'], 'part_invalid')
    return min(start + part_bytes, size) - 1


def link_name(value):
    """A link's name as a caller sent it, or None when it cannot be one (nothing is looked up then)."""
    value = value.strip() if isinstance(value, str) else ''
    return value if LINK_NAME.fullmatch(value) else None


def people_names(value):
    """The chat names a sender gave for a chat the business system is not in: a list (or its JSON), without repeats.
    Empty for a chat its sender is alone in. None for anything else and for more than `PEOPLE_MAX`: the file is then refused."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            return None
    if not isinstance(value, list) or not all(isinstance(name, str) for name in value):
        return None
    names = sorted({name.strip() for name in value} - {''})
    return names if len(names) <= PEOPLE_MAX else None


def local_alias(alias, server):
    """A room's fixed address without its server (`#site-north:chat.example.com` -> `site-north`); None for a room
    without one, or one on another server."""
    alias = str(alias or '')
    if not alias.startswith('#') or not alias.endswith(':' + str(server)):
        return None
    return alias[1:-len(server) - 1] or None


def _safe(text, fallback):
    """A folder name part (the photo store's rule: letters, digits, space, _ . - only; never empty)."""
    cleaned = re.sub(r'[^A-Za-z0-9 _.-]+', '-', str(text or '')).strip(' .-')[:80]
    return cleaned or fallback


def _site_of(alias, sites):
    """The site a room of the bot belongs to, from its fixed address (`chat_rooms.rules`: `site-<site>`,
    `team-<site>-<chat name>`, `dept-<site>-<department>`), or None. A chat name holds no hyphen, so a team room
    names its site exactly; a department room takes the longest site name that fits."""
    best = None
    for site in sites or []:
        try:
            whole, short = chat_rules.site_alias(site['name']), chat_rules.slug(site['name'], 30)
        except chat_rules.RuleError:
            continue
        team = re.fullmatch(r'team-(.+)-([^-]+)', alias)
        if alias == whole or (team and team.group(1) == short):
            return site
        if alias.startswith(f'dept-{short}-') and (best is None or len(short) > best[0]):
            best = (len(short), site)
    return best[1] if best else None


def chat_home(alias, room, sites, spaces):
    """Where the files of one chat room are kept (the one rule for it): `{'project', 'folder'}`.

    * A room of a site that has a project (its site, team and department rooms): that project's Drive space, in
      `Chat (rooms)/<room address>`.
    * Every other room: the company chat space (`project` None), arranged by space and room:
      `<space>/<room>` for a room of the company's list of spaces, `<space>` for a space itself, and
      `Other rooms/<room address or ID>` for the rest.

    `alias` is the room's fixed address without its server (or None), `room` its ID, `sites` the field sites
    ([{'name', 'project'}]) and `spaces` what `chat_rooms.rules.wanted_spaces` answers."""
    alias = str(alias or '')
    site = _site_of(alias, sites) if alias else None
    if site and site.get('project'):
        return {'project': site['project'], 'folder': f'{CHAT_FOLDER}/{_safe(alias, "room")}'}
    for space in spaces or []:
        if alias and alias == space['alias']:
            return {'project': None, 'folder': _safe(space['name'], 'space')}
        for child in space['rooms']:
            if alias and alias == child['alias']:
                return {'project': None, 'folder': f"{_safe(space['name'], 'space')}/{_safe(child['name'], 'room')}"}
    return {'project': None, 'folder': f'{OTHER_ROOMS}/{_safe(alias or room, "room")}'}


def chat_path(folder, when, mark, name):
    """The place of one uploaded file: `<folder>/<YYYY-MM>/<DD-HHMMSS>-<mark>-<name>`. `mark` is a few characters of
    the request's ID (or random ones), so two files of the same name sent in the same second do not meet; Drive is
    also told never to write over a file that is there."""
    mark = re.sub(r'[^A-Za-z0-9]', '', str(mark or ''))[:8] or 'file'
    return f'{folder}/{when:%Y-%m}/{when:%d-%H%M%S}-{mark}-{name}'


def upload_name(value, refused_types):
    """The name an uploaded file is kept under: the last part of what the app sent, without control characters,
    quotes or slashes, at most 120 characters with its ending kept. Refused without a name (`name_invalid`) or with
    an ending of the admin's list (`type_refused`)."""
    last = str(value or '').replace(chr(92), '/').rsplit('/', 1)[-1].strip()
    stem, dot, ending = last.rpartition('.')
    if not (dot and stem and len(ending) <= 10):
        stem, ending = last, ''
    name = file_name(stem[:NAME_MAX - len(ending) - 1] + ('.' + ending if ending else ''))
    if not last or name == 'file':
        raise LinkError(MESSAGES['name_invalid'], 'name_invalid')
    ending = name.rpartition('.')[2] if '.' in name else ''
    refused = {str(t).strip().lstrip('.').lower() for t in refused_types or ()}
    if ending.lower() in refused - {''}:
        raise LinkError(MESSAGES['type_refused'], 'type_refused')
    return name


def inside_refusal(state, expires_at, now, days=None):
    """Why an inside link opens nothing, as a refusal code, or None while it is open and in time. An inside link
    counts no downloads and asks for no code: the people in the room are signed in. `days` 0: it was made without an end."""
    if state == 'Revoked':
        return 'link_revoked'
    if state == 'Open' and expires_at is None and days == 0:
        return None
    if state != 'Open' or expires_at is None or now > expires_at:
        return 'link_ended'
    return None


def size_text(size):
    """A file's size as a person reads it."""
    size = int(size or 0)
    if size < 1024:
        return f'{size} B'
    if size < 1024 * 1024:
        return f'{size / 1024:.0f} KB'
    return f'{size / (1024 * 1024):.1f} MB'


def inside_address(base_url, link):
    """The address an inside link opens at: a signed-in call of the business system. It holds no secret: without
    a sign-in and a place in the room it opens nothing."""
    return f"{str(base_url).rstrip('/')}{CALL}?link={link}"


def message(link, name, size, kind, valid_until, valid_text, address):
    """What the chat message carries for a file kept in Drive: a text every client shows (the name and size, the
    address, the validity line) and our own part, from which the phone app draws the file. Never the file."""
    return {'msgtype': 'm.text', 'body': f'{name} ({size_text(size)})\n{address}\n{valid_text}'.rstrip(),
            MESSAGE_KEY: {'link': link, 'name': name, 'size': int(size or 0), 'type': kind or '',
                          'valid_until': valid_until}}
