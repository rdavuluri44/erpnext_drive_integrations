"""The version that was sent stays available (P182; owner, 4 December 2026: "locked sent version kept 7 years"; how: 29
December 2026). A link points at a file in a project's Drive space and no copy is made. Drive's own history gives the sent
version when the file was changed, renamed or moved. A copy is made only when the file is deleted: then this job takes the
sent version out of the bin into the company's space "Mail files", and the link goes on from there.

* **`Sent File`**: one record for each version that went out, kept for the mail archive's keeping time.
* **`Sent File Rescue`**: one record for each item the job took out of a bin. It is written before anything moves.

**Taking a file out of the bin.** Drive reads nothing in the bin and puts nothing back into another space
(`drive_history`). So: put back under a name only this job uses, copy, give it its old name, delete it again. Then the bin
shows it as before. A deleted folder goes back and away as a whole, because a file taken out of it alone would be missing
when somebody puts the folder back.

* The bin is touched only when a sent file lies in it, once for each item.
* **At once or at night:** a single file goes at once; a folder waits for `sent_folder_hour`, because computers that sync
  look at Drive every 30 seconds and would load a large folder and remove it again.
* **Cheap to watch:** one call a minute tells which spaces changed; only the bins of changed spaces that hold sent files
  are looked at.
* **It may break off anywhere.** Under the job's own name an item is certainly ours. Once it has its old name back it is
  deleted only when its id and content mark are the same and no deletion is on Drive's list since: else a person
  put it back, and it stays. Where Drive does not say, it stays too and the administrators are told.
* Drive shows the store's account as the one who deleted; the record keeps the first person's name.

**What ends a sent version** (docs/guides/files-and-links.md): a manager who deletes and empties the bin before the job
came, a space that is switched off or deleted, and `ocis revisions purge`.
"""
import hashlib
import re
import tempfile
import time
from datetime import datetime, timedelta, timezone

import frappe
from frappe.utils import get_datetime, now_datetime

from erpnext_drive_integrations.drive_store import drive
from erpnext_drive_integrations.file_links import drive_files, drive_history as history, intake, rules, service, times

SENT, RESCUE = 'Sent File', 'Sent File Rescue'
IN_DRIVE, KEPT, GONE, OVER = 'In Drive', 'Kept', 'Gone', 'Over'
TAKING, BACK, GOING, DONE, LEFT = 'Taking', 'Back', 'Going', 'Done', 'Left'
OPEN = (TAKING, BACK, GOING)
SPACE_NAME, SPACE_FIELD = 'Mail files', 'mail_space_id'
OUR_NAME = '.sent-version-'
STUCK = timedelta(minutes=30)
CHECKED = 1000                        # sent files looked for in one night, those not seen for longest first
READY_TRIES, READY_WAIT = 20, 0.5     # Drive takes a moment before a file just stored can be read (425)
LOCK, MARKS, FOLDERS, NIGHT = 'sent_files', 'sent-files-marks', 'sent-files-folders-seen', 'sent-files-night'


# ---------- the record ----------

def _write(doc):
    doc.flags.file_links_service = True
    if doc.get('name'):
        doc.save(ignore_permissions=True)
    else:
        doc.insert(ignore_permissions=True)
    return doc


def ready():
    """The tables are there (new code may run for some minutes before `bench migrate`)."""
    return bool(frappe.db.exists('DocType', RESCUE))


def went_out(space_id, file_id, path, name, sha256, size):
    """A version of a file in a project's space goes out with a link: it is looked after from now on. Sent again, it is
    kept from the later day."""
    if not file_id or not ready():
        return None
    until = times.utc_now() + timedelta(days=intake.keep_days())
    known = frappe.db.get_value(SENT, {'file_id': file_id, 'sha256': sha256}, 'name')
    if known:
        doc = frappe.get_doc(SENT, known, for_update=True)
        doc.keep_until_utc = until
        return _write(doc).name
    return _write(frappe.get_doc({
        'doctype': SENT, 'state': IN_DRIVE, 'space_id': space_id, 'file_id': file_id, 'path': path, 'file_name': name,
        'sha256': sha256, 'size': size, 'sent_at': now_datetime(), 'keep_until_utc': until})).name


def _read(pieces, sha256, limit, into):
    """Read into `into`; True when it is exactly the sent version."""
    into.seek(0)
    into.truncate()
    digest, size = hashlib.sha256(), 0
    for piece in pieces:
        size += len(piece)
        if size > limit:
            return False
        digest.update(piece)
        into.write(piece)
    return digest.hexdigest() == sha256


def sent_version(file_id, sha256, size, limit, into, deleted=True):
    """The version that was sent, wherever it is now: the copy in "Mail files", the file by its id, or one of its older
    versions. Writes it into `into` and answers True, or False when it is nowhere. Without `deleted`, a file that lies in the
    bin or is gone counts as nowhere, although its copy is kept. Raises `drive.DriveError`."""
    if deleted and ready():
        kept = frappe.db.get_value(SENT, {'file_id': file_id, 'sha256': sha256, 'state': KEPT}, ['kept_space', 'kept_path'],
                                   as_dict=True)
        if kept:
            return _read(drive_files.stream(kept.kept_space, kept.kept_path), sha256, limit, into)
    now = file_id and history.by_id(file_id)
    if not now:
        return False
    if now['size'] == int(size) and _read(history.read(file_id), sha256, limit, into):
        return True
    return any(_read(history.read(file_id, key), sha256, limit, into)
               for key, length in history.versions(file_id) if length == int(size))


def rights():
    """Whether our account may do this work in every project's space: [(project, space id, 'ok' | 'no editor' | 'no access')].
    To run by hand before the feature is switched on (docs/guides/files-and-links.md):
    `bench --site <site> execute erpnext_drive_integrations.file_links.sent_files.rights`. It changes nothing."""
    there, out = history.marks(), []
    for row in frappe.get_all('Drive Project Space', fields=['project', 'space_id']):
        said = history.may(row['space_id']) if row['space_id'] in there else None
        out.append((row['project'], row['space_id'], 'no access' if said is None else 'ok' if said else 'no editor'))
    return sorted(out, key=lambda one: (one[2] == 'ok', str(one[0])))


# ---------- the job ----------

def every_minute():
    """One run at a time; what fails is logged and tried again with the next run."""
    if not service.feature_on() or not ready():
        return
    from frappe.utils.file_lock import LockTimeoutError
    from frappe.utils.synchronization import filelock
    try:
        with filelock(LOCK, timeout=1):
            watch()
    except LockTimeoutError:
        return


def _rows(**filters):
    return frappe.get_all(SENT, filters=dict(filters, state=IN_DRIVE, keep_until_utc=['>', times.utc_now()]),
                          fields=['name', 'file_id', 'path', 'size'])


def watch():
    for name in frappe.get_all(RESCUE, filters={'state': ['in', OPEN]}, pluck='name'):
        _safely(lambda name=name: carry_on(name))
    spaces = set(frappe.get_all(SENT, filters={'state': IN_DRIVE, 'keep_until_utc': ['>', times.utc_now()]}, pluck='space_id',
                                distinct=True))
    if spaces:
        _safely(lambda: _look(spaces))
    late = times.utc_now() - STUCK
    stuck = frappe.get_all(RESCUE, filters={'state': ['in', OPEN], 'started_utc': ['<', late]}, pluck='name')
    intake.tell_admins('sent-files-stuck', bool(stuck), 'A deleted file that was sent could not be kept yet; it may be visible in '
                                                        'Drive again')


def _safely(step):
    """Answers whether it worked."""
    try:
        step()
        frappe.db.commit()
        return True
    except Exception as error:  # noqa: BLE001 - one item that fails stops no other; the next run goes on with it
        frappe.db.rollback()
        intake.log('Sent files: a step failed and is tried again', error)
        return False


def _look(spaces):
    now = history.marks()
    before = dict(frappe.cache.get_value(MARKS) or {})
    intake.tell_admins('sent-files-space', bool(spaces - set(now)),
                       'A Drive space with files that were sent is switched off, or our account is no longer in it')
    night, all_good = _night(), True
    for space_id in sorted(spaces & set(now)):
        if not night and now[space_id] == before.get(space_id):
            continue
        # A space's mark is kept only when its bin was done, so a run that breaks off looks at the rest again.
        if _bin(space_id, night):
            before[space_id] = now[space_id]
            frappe.cache.set_value(MARKS, before)
        else:
            all_good = False
    if night:
        _safely(lambda: intake.tell_admins('sent-files-rights', any(said != 'ok' for _, _, said in rights()),
                                           'Our account is not an editor in every project space of Drive'))
        _forget()
        _missing()
    if night and all_good:
        frappe.cache.set_value(NIGHT, str(now_datetime().date()))


def _forget():
    """Past the keeping time our copies go, and the files that came from a person's computer into "Mail files"
    (`mail_sending.py`). A file in a project's space is the project's and stays."""
    old = {'keep_until_utc': ['<', times.utc_now()]}
    ours = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, SPACE_FIELD)
    names = frappe.get_all(SENT, filters=dict(old, state=KEPT), pluck='name')
    if ours:
        names += frappe.get_all(SENT, filters=dict(old, state=IN_DRIVE, space_id=ours), pluck='name')
    for name in names:
        def over(name=name):
            row = frappe.get_doc(SENT, name, for_update=True)
            history.destroy(*((row.kept_space, row.kept_path) if row.state == KEPT else (row.space_id, row.path)))
            row.state = OVER
            _write(row)
        _safely(over)


def _missing():
    """Sent files that are neither in Drive nor in a bin the job could take them from: the bin was emptied first, or the file
    lies renamed and changed in a deleted folder. A record stays as it is, because a file that is put back is found again."""
    rows = frappe.get_all(SENT, filters={'state': IN_DRIVE}, fields=['name', 'file_id'], order_by='looked_utc asc',
                          limit_page_length=CHECKED)
    for row in rows:
        def look(row=row):
            gone = 0 if history.by_id(row['file_id']) else 1
            frappe.db.set_value(SENT, row['name'], {'missing': gone, 'looked_utc': times.utc_now()}, update_modified=False)
        if not _safely(look):
            return
    intake.tell_admins('sent-files-missing', bool(frappe.get_all(SENT, filters={'state': IN_DRIVE, 'missing': 1}, pluck='name',
                                                                  limit_page_length=1)),
                       'A file that was sent is no longer in Drive, and no copy could be made')


def _night():
    """Whether this is the hour of the day's look at deleted folders, and it is not done yet."""
    now = now_datetime()
    return now.hour == service.settings()['sent_folder_hour'] and frappe.cache.get_value(NIGHT) != str(now.date())


def _bin(space_id, folders):
    try:
        items = history.bin_items(space_id)
    except drive.DriveError as error:
        intake.log('Sent files: a bin could not be read', error)
        return False
    # What has an open record already goes on with that one (`watch`).
    busy = set(frappe.get_all(RESCUE, filters={'state': ['in', OPEN], 'space_id': space_id}, pluck='item'))
    items, good = [item for item in items if item['key'] not in busy], True
    files = [f"{space_id}!{item['key']}" for item in items if not item['folder']]
    rows = {history.node(row['file_id']): row for row in (_rows(file_id=['in', files]) if files else ())}
    for item in items:
        if not item['folder'] and item['key'] in rows:
            good = _safely(lambda item=item: take(space_id, item, _named(space_id, item))) and good
    return (_folders(space_id, items) and good) if folders else good


def _named(space_id, item):
    """Every version of this file that was sent."""
    return [row['name'] for row in _rows(file_id=f"{space_id}!{item['key']}")]


def _folders(space_id, items):
    # What lies in a deleted folder does not change until it is put back, so it is looked through once for each deletion.
    seen = list(frappe.cache.get_value(FOLDERS) or ())
    fresh = [item for item in items if item['folder'] and _deletion(item) not in seen]
    if not fresh:
        return True
    good, taken, sent = True, [], _rows(space_id=space_id)
    for item in fresh:
        def look(item=item):
            held = history.inside(space_id, item['key'])
            names = [row['name'] for row in _likely(held, sent) if not history.by_id(row['file_id'])]
            if names:
                taken.append(item['key'])
                take(space_id, item, names)
        if _safely(look):
            seen.append(_deletion(item))
        else:
            good = False
    # Our own deleting gave them a new time.
    if taken:
        _safely(lambda: seen.extend(_deletion(item) for item in history.bin_items(space_id) if item['key'] in taken))
    frappe.cache.set_value(FOLDERS, seen[-5000:])
    return good


def _deletion(item):
    return f"{item['key']} {item['deleted_at']}"


def _likely(held, sent):
    """The sent files that may be among those of a deleted folder. The bin names no ids there, so the name or the size speaks
    for a file; after putting back, the id decides."""
    names, sizes = {item['home'].rpartition('/')[2] for item in held}, {item['size'] for item in held}
    return [row for row in sent if str(row['path']).rpartition('/')[2] in names or int(row['size'] or 0) in sizes]


# ---------- out of the bin and back ----------

def _step(doc, **values):
    """Written and saved for good before the next thing moves in Drive."""
    for key, value in values.items():
        doc.set(key, value)
    _write(doc)
    frappe.db.commit()


def take(space_id, item, names):
    when = _bin_time(item['deleted_at'])
    person, last = _who(space_id, item['home'], when)
    doc = frappe.get_doc({'doctype': RESCUE, 'state': TAKING, 'space_id': space_id, 'item': item['key'], 'home': item['home'],
                          'is_folder': 1 if item['folder'] else 0, 'files': '\n'.join(names), 'started_utc': times.utc_now(),
                          'deleted_by': person, 'deleted_utc': when, 'last_deletion': last})
    _write(doc)
    frappe.db.commit()
    carry_on(doc.name)


def _bin_time(value):
    return datetime.fromtimestamp(int(value), timezone.utc).replace(tzinfo=None) if str(value).isdigit() else None


def _who(space_id, home, when):
    """The person who deleted it, and the time of the latest deletion of that name, as Drive's activity list has them;
    '' when it does not say."""
    try:
        said = [(person, at) for name, _, person, at in history.deletions(space_id) if name == home.rpartition('/')[2]]
        near = [person for person, at in said if not when or abs((_time(at) - when).total_seconds()) < 120]
    except Exception:  # noqa: BLE001 - a name that cannot be read stops nothing
        return '', ''
    return near[-1][:140] if near else '', max((at for _, at in said), key=_time, default='')


def _time(text):
    """Drive's own time (nanoseconds, Z) as UTC."""
    return datetime.fromisoformat(re.sub(r'(\.\d{6})\d*', r'\1', text).replace('Z', '+00:00')).astimezone(timezone.utc).replace(tzinfo=None)


def carry_on(name):
    """One item, from wherever it stands."""
    doc = frappe.get_doc(RESCUE, name, for_update=True)
    ours = OUR_NAME + doc.name
    if doc.state == TAKING:
        there = history.mark(doc.space_id, ours)
        if not there:
            if not history.put_back(doc.space_id, doc.item, ours):
                return _step(doc, state=DONE)       # a person put it back or emptied the bin first
            there = history.mark(doc.space_id, ours)
        if not there or history.node(there[0]) != doc.item:
            return _step(doc, state=LEFT)
        _step(doc, state=BACK, content_mark=there[1])
    if doc.state == BACK:
        for one in rules.lines(doc.files):
            _keep(one)
        _step(doc, state=GOING, going_utc=times.utc_now())
    if doc.state == GOING:
        _away(doc, ours)
    return None


def _away(doc, ours):
    if history.mark(doc.space_id, ours):
        name = doc.home.rpartition('/')[2]
        for place in dict.fromkeys((doc.home, _beside(doc.home, doc.name), _beside(name, doc.name))):
            _step(doc, back_at=place)
            if history.move(doc.space_id, ours, place):
                break
        else:
            _step(doc, back_at=ours)
    elif not doc.back_at or _was_deleted(doc):
        return _step(doc, state=DONE)               # deleted already; what is there now, a person put there
    there = history.mark(doc.space_id, doc.back_at)
    if there and (history.node(there[0]) != doc.item or there[1] != doc.content_mark):
        return _step(doc, state=LEFT)               # somebody made or changed something there meanwhile
    if there:
        history.delete(doc.space_id, doc.back_at)
    return _step(doc, state=DONE)


def _was_deleted(doc):
    """Whether Drive lists a deletion of that name after the one that began this: ours, or a person's. Either way, what
    lies there now was put there by a person. Only Drive's own times are compared, never this server's clock. When Drive
    cannot say, this raises and the next run asks again; after half an hour the administrators hear of it."""
    name = str(doc.back_at).rpartition('/')[2]
    return any(called == name and (not doc.last_deletion or _time(at) > _time(doc.last_deletion))
               for called, _, _, at in history.deletions(doc.space_id))


def _beside(home, unique):
    """A free name beside the old one, for when that is taken or its folder is gone."""
    folder, _, name = home.rpartition('/')
    stem, dot, ending = name.rpartition('.')
    stem, ending = (stem, dot + ending) if stem else (name, '')
    return f"{folder + '/' if folder else ''}{stem} ({unique[:6]}){ending}"


def _keep(name):
    """Copy the sent version into "Mail files" while the file is back."""
    row = frappe.get_doc(SENT, name, for_update=True)
    if row.state != IN_DRIVE or not history.by_id(row.file_id):
        return                                      # not in this folder after all, or kept already
    limit = max(int(row.size or 0), 1)
    with tempfile.SpooledTemporaryFile(max_size=service.SPOOL_MEMORY) as spool:
        if not sent_version(row.file_id, row.sha256, row.size, limit, spool):
            row.state = GONE
            _write(row)
            intake.tell_admins('sent-files-lost', True, 'The version of a file that was sent is no longer in Drive')
            return
        spool.seek(0)
        space_id, path = _space(), f'{get_datetime(row.sent_at):%Y-%m}/{row.name}/{rules.file_name(row.file_name)}'
        try:
            drive_files.store(space_id, path, spool)
        except drive_files.FileThere:
            pass                                    # a run that broke off had stored it; the next line proves it
    if _stored(space_id, path) != (row.sha256, int(row.size or 0)):
        raise drive.DriveError('The kept copy is not the file that was sent.')
    row.state, row.kept_space, row.kept_path, row.kept_at = KEPT, space_id, path, now_datetime()
    _write(row)
    frappe.db.commit()


def _stored(space_id, path):
    """The kept copy's fingerprint. Waiting here is shorter than the minute until the next run, in which people would see
    the deleted file."""
    for _ in range(READY_TRIES):
        try:
            return drive_files.fingerprint(space_id, path)
        except drive.DriveError as error:
            if ' 425 ' not in str(error):
                raise
            time.sleep(READY_WAIT)
    return drive_files.fingerprint(space_id, path)


def _space():
    """The space "Mail files", which only the store's account is in; made at its first use."""
    existing = frappe.db.get_single_value(rules.SETTINGS_DOCTYPE, SPACE_FIELD)
    if existing:
        return existing
    space_id = drive.create_space(SPACE_NAME, 'Files sent by mail (ERPNext)')
    frappe.db.set_single_value(rules.SETTINGS_DOCTYPE, SPACE_FIELD, space_id)
    frappe.db.commit()
    return space_id
