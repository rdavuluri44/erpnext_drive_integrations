"""The phone's sign-out ends the person's computers at once (P198; owner, 25 December 2026).

When the sign-in of the phone app ends, wanted or by the server, every computer the person is signed in on (a thin
client, our Windows client, a PC browser) is signed out too: here on its next request, and at the sign-in service by a
job queued at once, which also ends what those sessions opened: the refresh tokens of Drive and mail, and chat's own
session (`end_there`; the work is done by integrations/authentik/browser-block, one piece for the browser block, this and
"end all sessions"). A newer computer sign-in ends the older one the same way (`end_older`: the new session starts at once, a job
does the rest and never touches what a signed-in browser uses), and so do a second device's idle time, its longest sign-in
and the network rule (`end_now`, before the sign-in service's own command, after which chat could not be told). The other places that end a person's sessions use it too: `end_everything` (an administrator's block, an
undone new phone), `end_everything_later` (an incident, a suspension, an account switched off) and `end_others` (the kill
switch: the phone itself stays signed in, its mail, chat and Drive too). What could not be ended is asked for again every
minute (`retry`). The app needs no change: it already revokes its token when a person signs out.

What counts as a sign-out (`ended`), and what does not:

* the app revokes its token (`revoke_token`), a copied token was found (`refresh_reused`), the sign-in is older than its
  maximum age, the browser sign-in it came from ended (sign-out there or at the sign-in service), the account is
  disabled, an administrator revoked or deleted the token, a new phone took the old one's place (`replaced`);
* not: a renewal, a renewal sent twice (its lost pair is revoked), an access token that ran out (the app renews it), no
  network, an empty battery, an app client switched off in the configuration, the send-only token.

One app sign-in is the pair the app got for its code and every pair renewed from it (`mobile_tokens.parent`). Its end is
claimed once (`out_at`), so a token of an ended sign-in sent again ends nothing: the person may be signed in again by
then. A sign-in of the app that a newer live one has replaced (the app installed again, a pair thrown away late) ends
nothing either. A tablet's or a second device's app sign-in is not the phone. Only who holds the token, the person's own
sign-out, the sign-in service (its signed logout token) or this server can cause an end; no call here names a person.

Never ended here: a phone, a tablet, an Apple sign-in, and a browser a signed-in app hangs on (`sso.app_browsers`). Written with AI assistance.
"""
import time

import frappe

from . import mobile, sso

NOT_THE_PHONE = ('tablet', 'qr')
JOB = 'erpnext_drive_integrations.portal.phone_signout.end_signin_sessions'
WAITS = (0, 2, 8)          # seconds before each try at the sign-in service
EVERYTHING = 'all'
OLDER = 'older,'          # before the names of sessions a newer sign-in ended: one that is in use again is left alone
UNLOCKS = 'unlocks'       # what the thin clients' lock signed in at the sign-in service
OTHERS = 'others'          # everything but what was signed in with the phone's key on the phone
OLDER_JOB = 'erpnext_drive_integrations.portal.phone_signout.end_kept'
ALL_JOB = 'erpnext_drive_integrations.portal.phone_signout.end_everything'
DONE, OPEN, ABSENT = 'done', 'open', 'absent'
KEEP_TRYING = 86400        # `retry`: every minute for an hour, then every hour, for a day
BY_HAND = 'End it by hand. The Error Log says whose: "P198: a sign-out was not finished".'
NOT_FINISHED = {OPEN: 'Chat of a person may still be open.', ABSENT: 'Chat of a person may still be open.',
                None: 'Sign-ins and chat of a person may still be open.'}   # None: the sign-in service is not reached
PHONE_SYSTEMS = ('android', 'ios', 'ipados')
LINE = '''WITH RECURSIVE up(hash,parent) AS (
    SELECT hash,parent FROM mobile_tokens WHERE hash=:hash
    UNION SELECT t.hash,t.parent FROM mobile_tokens t JOIN up ON t.hash=up.parent),
  line(hash) AS (
    SELECT hash FROM up UNION SELECT t.hash FROM mobile_tokens t JOIN line ON t.parent=line.hash)
'''


def _active(row):
    """The digests of this person's live tokens of this app client."""
    return {mobile.digest(token) for token in frappe.get_all('OAuth Bearer Token', filters={
        'client': row['client'], 'status': 'Active', 'user': row['user']}, pluck='name')}


def claim(row):
    """The digests of every pair of this app sign-in, marked as ended now; empty when it was ended before (one atomic
    step: of two at once only one gets them)."""
    with sso.registry() as db:
        db.execute('BEGIN IMMEDIATE')
        key = {'hash': row['hash'], 'now': int(time.time())}
        if db.execute(LINE + 'SELECT 1 FROM mobile_tokens WHERE hash IN (SELECT hash FROM line) AND out_at IS NOT NULL',
                      key).fetchone():
            return set()
        found = {r['hash'] for r in db.execute(LINE + 'SELECT hash FROM line', key)}
        db.execute(LINE + 'UPDATE mobile_tokens SET out_at=:now WHERE hash IN (SELECT hash FROM line)', key)
    return found


def newer_phone_sign_in(row, line, live):
    """Whether the person has a later app sign-in on a phone that still stands. A sign-in is as old as its first pair,
    not as its last renewal. One made in a computer's browser is no phone's."""
    first = LINE + 'SELECT MIN(created) c, MIN(rowid) r FROM mobile_tokens WHERE hash IN (SELECT hash FROM line)'
    with sso.registry() as db:
        mine = tuple(db.execute(first, {'hash': row['hash']}).fetchone())
        rows = [r for r in db.execute('SELECT * FROM mobile_tokens WHERE site=? AND user=? AND out_at IS NULL',
                                      (row['site'], row['user'])).fetchall()
                if r['hash'] in live - line and mobile.binding_device(r) not in NOT_THE_PHONE and sso.phones_own(db, [r])
                and tuple(db.execute(first, {'hash': r['hash']}).fetchone()) > mine]
    return any(mobile.active(r) for r in rows)


def ended(row, was_live=False):
    """This app sign-in has ended: revoke what is left of it and sign the person's computers out. `row` is one of its
    pairs; `was_live`: that pair was live until just now. Answers whether computers were asked to end. The caller
    commits."""
    if row is None or row['client'] not in mobile.clients():
        return False
    live = _active(row) | ({row['hash']} if was_live else set())
    line = claim(row)
    if sso.phone_key_only() and mobile.binding_device(row) not in ('phone', 'tablet'):
        mobile._revoke(row['user'], row['client'], line)
        return False            # without the key it was a computer: no other computer ends with it
    if not line & live:         # ended before, or dead long ago: nothing ends now
        return False
    mobile._revoke(row['user'], row['client'], line)
    if mobile.binding_device(row) in NOT_THE_PHONE or newer_phone_sign_in(row, line, live):
        return False
    end_computers(row['user'])
    return True


def safely(call, *args):
    """A sign-out never fails because of what follows from it here; the minutely `mobile.cleanup` tries again."""
    try:
        return call(*args)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='P198: the computers of a phone sign-out')
        return False


def end_computers(user):
    """Sign out every computer of the person on this site: in the registry now, at the sign-in service by a job."""
    with sso.registry() as db:
        db.execute('BEGIN IMMEDIATE')
        browsers = sso.end_computers(db, user, None, sso.ENDED_BY_PHONE)
        marks = ','.join('?' * len(browsers))
        rows = db.execute(f'SELECT DISTINCT idp FROM sessions WHERE site=? AND user=? AND browser IN ({marks})',
                          (frappe.local.site, user, *browsers)).fetchall() if browsers else []
    if browsers:
        end_later(user, {r['idp'] for r in rows if r['idp']}, any(not r['idp'] for r in rows))
    return browsers


# ---------- at the sign-in service ----------

def _ends(query=None, *values):
    """The ends that are not done yet, in the sign-in registry; the table is made here, so no migrate is needed."""
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS signin_ends (site TEXT NOT NULL, user TEXT NOT NULL, sessions TEXT NOT NULL,'
                   ' at INTEGER NOT NULL, tried INTEGER NOT NULL, PRIMARY KEY(site, user, sessions, at))')
        return [dict(row) for row in db.execute(query, values).fetchall()] if query else []


def _remember(user, sessions):
    """Kept before the first try, so a job that is lost is made up for by `retry`. Answers when."""
    now = int(time.time())
    _ends()
    _ends('INSERT OR REPLACE INTO signin_ends(site,user,sessions,at,tried) VALUES(?,?,?,?,?)', frappe.local.site, user, sessions, now, now)
    return now


def _forget(user, sessions, at):
    _ends('DELETE FROM signin_ends WHERE site=? AND user=? AND sessions=? AND at=?', frappe.local.site, user, sessions, at)


def end_later(user, sessions, unknown=False):
    """A job ends these sessions (their uuids) at the sign-in service, with everything they opened."""
    sessions = sorted(sessions)
    at = _remember(user, ','.join(sessions)) if sessions else None
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=False, user=user, sessions=sessions, unknown=unknown, at=at)


def end_there(user, sessions, at, plainly=True):
    """One try. `sessions`: uuids with commas, EVERYTHING or OTHERS. DONE; OPEN: ask again (chat did not answer, or it was refused);
    ABSENT: that part of the sign-in service is not set up, so the sessions ended but not what they opened. `plainly`: where
    it cannot be done in full, at least the sessions end through authentik's own call."""
    from erpnext_drive_integrations.custom_hr import signin_service

    from . import browser_block
    result, names = OPEN, sessions.split(',')
    if sessions.startswith(OLDER):
        used = names_of(user)
        names = [name for name in names[1:] if name not in used]
        if not names:
            return DONE
    try:
        # 50 at a time, as many as one call takes; every part is asked for, whatever the one before it answered
        if all([browser_block.ask(user, 'end', 'end sessions', sessions=','.join(names[i:i + 50]), at=at) for i in range(0, len(names), 50)]):
            return DONE
    except signin_service.Unavailable as error:
        if error.status != 404:
            raise       # not `plainly` now: a session ended that way leaves its tokens, which nobody could tell any more
        result = ABSENT
        browser_block._once_an_hour('Sessions were ended, but Drive, mail and chat may stay open: the sign-in service has no '
                                    'application ' + browser_block.COMMANDS)
    if plainly and sessions not in (OTHERS, UNLOCKS):      # those the kill switch's own command ends (`signin_service.end_other_sessions`)
        signin_service.end_sessions(user, None if sessions == EVERYTHING else set(names))
    return result


def end_signin_sessions(user, sessions=(), unknown=False, at=None):
    """Background job: end these sessions of the person at the sign-in service, and what they opened. `unknown`: one was made
    before the sign-in service named its session; then every session of the person that is not on a phone or tablet system
    ends."""
    from erpnext_drive_integrations.custom_hr import signin_service
    names = ','.join(sorted(sessions))
    for number, wait in enumerate(WAITS, 1):
        if wait:
            time.sleep(wait)
        try:
            if unknown:
                found = ','.join(sorted({*sessions, *signin_service.session_names(user, PHONE_SYSTEMS)}))
                if at:
                    _forget(user, names, at)
                names, unknown, at = found, False, _remember(user, found) if found else None
            if not names or end_there(user, names, at or 0) != OPEN:
                if names and at:
                    _forget(user, names, at)
                return True
        except signin_service.Unavailable as error:
            if number < len(WAITS):
                continue
            frappe.log_error(title='P198: a phone sign-out did not reach the sign-in service', message=str(error))
            try:
                if names:       # the last try of this job: at least the sessions, should only the rest be broken
                    signin_service.end_sessions(user, set(names.split(',')))
            except signin_service.Unavailable:
                pass
    return False


def end_everything(user, at=None):
    """`end_all`, as yes or no."""
    return end_all(user, at) == DONE


def end_all(user, at=None):
    """"End all sessions": every session and token of the person at the sign-in service, the phone's and a tablet's too, and all
    their chat sign-ins. One try now. DONE; OPEN: not all of it, `retry` goes on; None: the sign-in service was not reached, `retry`
    goes on; ABSENT: that part is not set up there, nothing goes on."""
    from erpnext_drive_integrations.custom_hr import signin_service
    if at and not _ends('SELECT 1 FROM signin_ends WHERE site=? AND user=? AND sessions=? AND at=?', frappe.local.site, user, EVERYTHING, at):
        return DONE     # done by `retry` before this job ran
    at = at or _remember(user, EVERYTHING)
    try:
        result = end_there(user, EVERYTHING, at)
    except signin_service.Unavailable:
        return None
    if result != OPEN:
        _forget(user, EVERYTHING, at)
    return result


# ---------- a newer sign-in, and a second device's limits ----------

def names_of(user, browsers=None, devices=None):
    """The sign-in service's names of the sessions of these browsers, or of every browser of the person that is still signed in
    (only those on `devices`)."""
    where, values = 'b.revoked=0', []
    if browsers is not None:
        where, values = f's.browser IN ({",".join("?" * len(browsers))})', list(browsers)
    elif devices is not None:
        where, values = f'b.revoked=0 AND s.device IN ({",".join("?" * len(devices))})', list(devices)
    with sso.registry() as db:
        return {row['idp'] for row in db.execute('SELECT DISTINCT s.idp FROM sessions s JOIN browsers b ON b.id=s.browser WHERE s.site=?'
                                                 f' AND s.user=? AND s.idp IS NOT NULL AND {where}', (frappe.local.site, user, *values)).fetchall()}


def _later(user, sessions):
    frappe.enqueue(OLDER_JOB, queue='short', enqueue_after_commit=False, user=user, sessions=sessions, at=_remember(user, sessions))


def end_older(user, browsers):
    """These browsers were ended by a newer sign-in: a job ends what they had opened. Never the new session's own, also where both
    are one session of the sign-in service (the same computer with its cookies cleared), and never one in use again by then."""
    names = names_of(user, browsers) - names_of(user)
    if names:
        _later(user, OLDER + ','.join(sorted(names)))
    return names


def end_unlocks(user):
    """A thin client's Desk was signed out: the sign-ins its lock left at the sign-in service end too."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        signin_service.config()
    except signin_service.Unavailable:
        return
    _later(user, UNLOCKS)


def end_kept(user, sessions, at):
    """Background job: one try; `retry` goes on."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        done = end_there(user, sessions, at) != OPEN
    except signin_service.Unavailable:
        return False
    if done:
        _forget(user, sessions, at)
    return done


def end_now(user, names):
    """A second device's time is over: its sessions end there with what they opened, before the sign-in service's own command does
    it in its way. One try, `retry` goes on. None: the sign-in service was not reached."""
    from erpnext_drive_integrations.custom_hr import signin_service
    if not names:
        return DONE
    sessions = ','.join(sorted(names))
    at = _remember(user, sessions)
    try:
        result = end_there(user, sessions, at, plainly=False)
    except signin_service.Unavailable:
        return None
    if result != OPEN:
        _forget(user, sessions, at)
    return result


def end_everything_later(user):
    """The same by a job, for a request that must not wait. Remembered first, so a job that is lost is made up for by `retry`."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        signin_service.config()
    except signin_service.Unavailable:
        return          # no sign-in service on this site: nothing was opened there
    frappe.enqueue(ALL_JOB, queue='short', enqueue_after_commit=False, user=user, at=_remember(user, EVERYTHING))


def end_others(user):
    """The kill switch: every session of the person but the phone's ends at the sign-in service with what it opened. One try now:
    asked before that service's own `end_other_sessions`, after which nobody could tell what a session had opened. False: not
    all of it; `retry` goes on, unless that part is not set up there."""
    from erpnext_drive_integrations.custom_hr import signin_service
    at = _remember(user, OTHERS)
    try:
        result = end_there(user, OTHERS, at)
    except signin_service.Unavailable:
        return False
    if result != OPEN:
        _forget(user, OTHERS, at)
    return result == DONE


def _give_up(key):
    """A day is over. "Everything" is tried once more, so the alert says what is left. The row goes last, after a commit that
    succeeded; when that fails, the next minute tries again. (`app_settings.alert` keeps its own errors to itself.)"""
    user, sessions, _at = key
    if sessions == EVERYTHING:
        from erpnext_drive_integrations.custom_hr import admin_tools, app_settings
        try:
            left = end_there(*key, plainly=False)
        except Exception:  # noqa: BLE001 - not reached, or broken: told all the same, and the others go on
            left = None
        if left == DONE:
            _forget(*key)
            return
    try:
        if sessions == EVERYTHING:
            app_settings.alert(f'sign-out-not-finished-{admin_tools.person_mark(user, "sign-out")}', NOT_FINISHED[left], BY_HAND, severity='critical')
        frappe.log_error(title='P198: a sign-out was not finished', message=f'{user}: end their sessions at the sign-in service and in chat by hand')
        frappe.db.commit()
    except Exception:  # noqa: BLE001 - the others go on
        frappe.log_error(title='P198: the alert about a sign-out was not written')
        return
    _forget(*key)


def retry():
    """Every minute: the ends that did not succeed. A sign-in made since then is never ended by it: sessions are named by their
    uuid, and "everything" is known at the sign-in service by its time. "Everything" goes only when it is done: where that part is
    gone there meanwhile (ABSENT), it is asked for again, and told after the day."""
    from erpnext_drive_integrations.custom_hr import signin_service
    _ends()
    now, failed = int(time.time()), 0
    for row in _ends('SELECT * FROM signin_ends WHERE site=? AND tried<=? ORDER BY tried', frappe.local.site, now - 50):
        key = (row['user'], row['sessions'], row['at'])
        if now - row['at'] > KEEP_TRYING:
            _give_up(key)
            continue
        if now - row['at'] > 3600 and now - row['tried'] < 3600:
            continue
        _ends('UPDATE signin_ends SET tried=? WHERE site=? AND user=? AND sessions=? AND at=?', now, frappe.local.site, *key)
        try:
            result = end_there(*key, plainly=row['sessions'] != EVERYTHING)
            if result == DONE or (result == ABSENT and row['sessions'] != EVERYTHING):
                _forget(*key)
        except signin_service.Unavailable:
            failed += 1
            if failed == 3:     # it is down: the others wait for the next minute
                return


# ---------- where a sign-in of the app ends ----------

def _row(token):
    with sso.registry() as db:
        return db.execute('SELECT * FROM mobile_tokens WHERE site=? AND (hash=? OR refresh_hash=?)',
                          (frappe.local.site, mobile.digest(token), mobile.digest(token))).fetchone()


@frappe.whitelist(allow_guest=True, methods=['POST'])
def revoke_token(*args, **kwargs):
    """Frappe's own token revocation, for every client as before; a token of the phone app is a sign-out."""
    def signed_out():
        token = frappe.form_dict.get('token')
        if token and isinstance(token, str) and len(token) <= 4096 and mobile.clients():
            mobile.init_state()
            if ended(_row(token)):
                frappe.db.commit()
    safely(signed_out)
    from frappe.integrations.oauth2 import revoke_token as native
    return native(*args, **kwargs)


def browser_over(browser=None, oidc_sid=None):
    """A browser sign-in ended (signed out there, or at the sign-in service): the app sign-ins it carried end with it."""
    if not mobile.clients():
        return False
    mobile.init_state()
    with sso.registry() as db:
        rows = db.execute('SELECT * FROM mobile_tokens WHERE site=? AND out_at IS NULL AND (browser=? OR oidc_sid=?)',
                          (frappe.local.site, browser, oidc_sid)).fetchall()
    return any([ended(row) for row in rows])


def token_changed(doc, method=None):
    """An administrator (or the person, on Frappe's page of allowed apps) revoked or deleted a token record."""
    if doc.client not in mobile.clients():
        return
    before = doc if method == 'on_trash' else doc.get_doc_before_save()
    if not before or before.status != 'Active' or (method != 'on_trash' and doc.status != 'Revoked'):
        return

    def signed_out():
        mobile.init_state()
        row = _row(doc.name)
        if row is None or row['replaced']:      # renewed since: not the pair the phone uses
            return
        ended(row, was_live=True)
    safely(signed_out)


def replaced(user):
    """A new phone was enrolled in the place of the old one."""
    if user and mobile.clients():
        mobile.init_state()
        end_computers(user)
