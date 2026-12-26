"""A person who has our Windows client signs in on a computer only there (P198; owner, 25 and 26 December 2026). Off by
default, and nobody is concerned who is not on the list ("PC Browser Block").

With the setting `browser_signin_block` on, a person on the list signs in only on a thin client, in our Windows client,
with our phone app, or in any browser while a pass of at most 24 hours runs. The check stands in two places:

1. **At the common sign-in service** (integrations/authentik/browser-block), so it covers the ERP, Drive, mail and chat.
   `sync` tells it who is on the list and how long a pass runs: at once after a change and every minute. When a pass
   ends, the sign-in service ends the browser's sessions.
2. **Here, at the ERP's own sign-in**, the second layer with the same rule, from what a browser cannot say of itself:
   * a thin client: the signed token says that the sign-in came through the thin clients' gate (`unformat_gate`);
   * our Windows client: its node signs a challenge of this one sign-in with the key an administrator approved
     (`private_network/client_renewal.py`; in the PC's security chip where the node keeps it there). That the sign-in came
     through the Windows clients' own gate (`unformat_desktop_gate`) is kept with it: without it nobody can be listed;
   * the phone app: the device its own key signed (`unformat_device` phone or tablet), or its OAuth client, whose sign-in
     opens no Desk. A phone's browser, whatever it calls itself, and an Apple passkey in a browser are ordinary browsers.

How each sign-in was made is kept with it (`sessions.way`), whether the block is on or not, so `report` shows beforehand
whom it would refuse. Sessions from before it was switched on end at their next request unless they were proven.

The way back needs no browser on a computer: the setting opens on a phone; `bench --site <site> execute
erpnext_drive_integrations.portal.browser_block.off` switches the block off here and at the sign-in service whatever the
setting says (`on_again` undoes it), and `...browser_block.let_in --kwargs "{'user': ..., 'hours': 4}"` lets one person in.
With the ERP down, the sign-in service has its own `off()`. A setting that cannot be read stops nobody here and changes
nothing there. Written with AI assistance (Claude).
"""
import html
import json
import re
import secrets
import time
from urllib.parse import urlencode

import frappe

from erpnext_drive_integrations.private_network import once

from . import sso

# The texts, agreed on 25 and 26 December 2026; the first three also stand at the sign-in service.
TEXT = 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.'
TEXT_PHONE = 'Use our phone app to sign in. Ask your administrator if you do not have it.'
TEXT_PASS = 'Your pass has ended. Use ERP Desktop on your PC to sign in.'
TEXT_WAIT = 'Signing you in\u2026'
TEXT_PC = 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.'
TEXT_THIN = 'This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.'
TRY_AGAIN = 'Try again'
ADMIN_TEXTS = {     # the list's own refusals; the code stands beside each in the answer
    'no_windows_client': '{name} has not used ERP Desktop yet. They would be locked out. Nothing was changed.',
    'thin_client_not_ready': "{name}'s thin client is not ready for this yet. They would be locked out. Nothing was changed.",
    'last_administrator': 'At least one administrator must still be able to sign in with a browser. Nothing was changed.',
    'pass_too_long': 'A pass can last 24 hours at most.',
    'pass_needs_reason': 'Write why {name} needs a pass.',
    'off_needs_reason': 'Write why {name} is taken off the list.',
}
SETTING = 'browser_signin_block'
OFF_KEY = 'cloud_browser_block_off'     # site config: the way back
LIST = 'PC Browser Block'
LIST_CACHE = 'p198:pc-browser-block'
CLIENT_COOKIE = 'unformat_client'      # 'thin' or 'desktop': the sign-in service chooses its text by it, nothing else
GATE_CLAIM, DESKTOP_GATE_CLAIM = 'unformat_gate', 'unformat_desktop_gate'
OWN_KEY = ('phone', 'tablet')     # the phone app signed in on that very device (P173); never 'apple' or 'qr'
PHONE, PHONE_BROWSER, APP, THIN, WINDOWS, BROWSER = 'phone', 'phone-browser', 'app', 'thin-client', 'windows-client', 'browser'
PHONES = re.compile(r'Android|iPhone|iPad|iPod')
# A phone app's sign-in that names no device may be finished, and nothing else: in a PC's browser it opens no Desk.
APP_PATHS = ('/api/method/frappe.integrations.oauth2.authorize', '/api/method/frappe.integrations.oauth2.approve',
             '/api/method/logout', '/signed-in', '/login', '/signed-out')
END, REFUSE = 'end', 'refuse'
COOKIE = '__Secure-cloud_signin_check'
HELD, CHALLENGES = 'held-sign-in', 'desktop-client'     # the kinds in once.py
PASS_HOURS = 24
REPORT_DAYS = 30
COMMANDS = 'browser-block-commands'     # the sign-in service's application for `sync` (integrations/authentik/browser-block)
JOB = 'erpnext_drive_integrations.portal.browser_block.sync'
RETRY_REFUSED = 3600                    # seconds until a refused or failed person is asked for again


# ---------- whom it concerns ----------

def switched_on():
    if frappe.conf.get(OFF_KEY):
        return False
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        return app_settings.value(SETTING) == 'yes'
    except Exception:  # noqa: BLE001 - a setting that cannot be read locks nobody out
        frappe.log_error(title='P198: the browser block could not be read; it is off')
        return False


def listed():
    """{user: the end of a pass (seconds of the real time), or ''} of everyone on the list; the record type may not be there before the migrate."""
    found = frappe.cache.get_value(LIST_CACHE)
    if not isinstance(found, dict):
        try:
            found = {row['user']: str(row['pass_ends'] or '') for row in frappe.get_all(LIST, fields=['user', 'pass_ends'])}
        except Exception:  # noqa: BLE001
            return {}
        frappe.cache.set_value(LIST_CACHE, found, expires_in_sec=300)
    return found


def forget_list(*_):
    frappe.cache.delete_value(LIST_CACHE)


def clock():
    return int(time.time())


def pass_left(ends):
    """Seconds until this pass ends, negative after it; None without one. ends: the row's `pass_ends`, seconds of the real
    time, which `PC Browser Block` writes. Never its `pass_until`: that follows the time zone in the System Settings, so a new
    zone would make a pass longer."""
    return int(ends) - clock() if ends else None


def blocked(user):
    """Whether this person may not use an ordinary browser now."""
    people = listed()
    if user not in people or not switched_on():
        return False
    return not (pass_left(people[user]) or 0) > 0


def on_a_phone():
    """What the browser says of itself: it only chooses a text and names the sign-in in the report."""
    return bool(PHONES.search(str(frappe.get_request_header('User-Agent', '') or '')))


def text_for(user):
    """(the agreed text for this refused person, whether "Try again" stands under it)"""
    if on_a_phone():
        return TEXT_PHONE, False
    if frappe.request and frappe.request.cookies.get(sso.THINCLIENT_COOKIE, '') == '1':
        return TEXT_THIN, True
    left = pass_left(listed().get(user))
    return (TEXT_PASS if left is not None and -86400 < left <= 0 else TEXT), False


# ---------- how a sign-in was made ----------

def way(claims, app):
    """How this verified sign-in was made; BROWSER when nothing says more."""
    if sso.claim_device(claims) in OWN_KEY:
        return PHONE
    if (claims or {}).get(GATE_CLAIM) is True:
        return THIN
    if app:
        return APP
    return PHONE_BROWSER if on_a_phone() else BROWSER


def refuses(way, user):
    """Whether this sign-in needs a proof first: an ordinary browser, a phone's too, of a person on the list."""
    return way in (BROWSER, PHONE_BROWSER) and blocked(user)


def stops(record, path):
    """What happens to this session of a person on the list: False: nothing; END: it was made before the block was
    switched on, and nothing proved it; REFUSE: only this request is refused, because the phone app's own sign-in hangs on
    this browser and would end with it."""
    if not blocked(record['user']):
        return False
    keys = record.keys()
    if 'device' in keys and record['device'] in OWN_KEY:
        return False
    made = record['way'] if 'way' in keys else None
    if made in (THIN, WINDOWS):
        return False
    with sso.registry() as db:
        app = made == APP or record['browser'] in sso.app_browsers(db, record['user'])
    if not app:
        return END
    # guard.refuse_rpc_cmd refuses `cmd` everywhere before this; here again, because one kept path must not carry another call
    return REFUSE if path.rstrip('/') not in APP_PATHS or 'cmd' in (frappe.form_dict or {}) else False


def refuse_request(path):
    text = text_for(frappe.session.user)[0]
    frappe.local.response['code'] = 'browser_signin_blocked'
    if path.startswith('/api/') or frappe.request.method != 'GET':
        raise frappe.AuthenticationError(text)
    answer(page_of(text), 403)


# ---------- the proof of our Windows client ----------

def proven(challenge, machine_key, name, signature):
    """The approved Windows client that signed this challenge, or None. It stands for the PC, not for a person."""
    from erpnext_drive_integrations.private_network import client_renewal, thinclient_approval
    origin = client_renewal.site_origin()
    if (not origin or not isinstance(challenge, str) or not once.WORD.fullmatch(challenge) or not isinstance(machine_key, str)
            or not thinclient_approval.MACHINE_KEY.fullmatch(machine_key)
            or not frappe.db.exists(client_renewal.RECORD, machine_key)):
        return None
    doc = frappe.get_doc(client_renewal.RECORD, machine_key)
    from frappe.utils import now_datetime
    if doc.until and str(doc.until)[:10] < now_datetime().date().isoformat():
        return None
    if name != doc.node_name or not client_renewal.signed(
            doc.renew_key, signature, client_renewal.message(origin, challenge, doc.machine_key, doc.node_name)):
        return None
    return doc.node_name


def _remember(session, machine_key):
    """P347: which of our Windows clients this session is on, for a request for help. Without it nobody can be helped there; the
    sign-in itself goes on."""
    try:
        from erpnext_drive_integrations.support_help import devices
        devices.keep(session, machine_key)
    except Exception:  # noqa: BLE001
        frappe.log_error(title='Help: the Windows client of a sign-in was not kept')


def hold(email, info, claims, redirect_to):
    """The sign-in waits, without a session, for the proof that this is our Windows client: the page asks its node, and a
    browser without one gets the agreed text. A phone's browser has no node to ask: refused at once."""
    text, again = text_for(email)
    if on_a_phone():
        refused({'email': email, 'claims': claims}, 'browser_signin_blocked')
        answer(page_of(text), 403)
    challenge = secrets.token_hex(32)
    secret = once.keep(HELD, {
        'email': email, 'info': info, 'claims': claims, 'redirect_to': redirect_to, 'challenge': challenge,
        'reset': bool(frappe.flags.get('cloud_reset_local_browser'))})
    sso.cookie(COOKIE, secret, max_age=once.SECONDS)
    data = getattr(frappe.session, 'data', None) or {}
    answer(page(challenge, data.get('csrf_token') or '', text, once_more(redirect_to) if again else ''), 200)


def _held():
    raw = frappe.request.cookies.get(COOKIE, '')
    if raw:
        sso.cookie(COOKIE, '', max_age=0)
    return once.take(HELD, raw)


def refused(kept, code):
    """The sign-in is dropped: no session here, and the one just made at the sign-in service ends, so Drive, mail and
    chat do not open with it either."""
    from . import phone_signout
    session = sso.claim_session(kept['claims'])
    if session:
        phone_signout.end_later(kept['email'], [session])
    try:
        frappe.logger('browser_block').info(f"{code}: {kept['email']}")
    except Exception:  # noqa: BLE001
        pass


@frappe.whitelist(allow_guest=True, methods=['POST'])
def prove(challenge=None, machine_key=None, name=None, signature=None, **_):
    """The held sign-in's page brings the node's signature: signed in, or refused. Used once either way."""
    kept = _held()
    if not kept or challenge != kept['challenge']:
        raise frappe.AuthenticationError('Your sign-in attempt is invalid or expired')
    if not proven(challenge, machine_key, name, signature):
        refused(kept, 'wc_not_proven')
        frappe.local.response['code'] = 'wc_not_proven'
        answer(page_of(TEXT_PC, once_more(kept['redirect_to'])), 403)
    frappe.flags.cloud_reset_local_browser = kept['reset']
    sso.ensure_app_user(kept['email'], kept['info'], kept['claims'])    # again: switched off meanwhile, or not kept by the GET
    sso.complete_signin(kept['email'], kept['info'], kept['claims'], kept['redirect_to'], WINDOWS)
    _remember(sso.digest(frappe.session.sid), machine_key)


@frappe.whitelist(allow_guest=True, methods=['POST'])
def no_client(**_):
    """The page found no Windows client around it: an ordinary browser."""
    kept = _held()
    if kept:
        refused(kept, 'browser_signin_blocked')
    return {'ok': True}


# ---------- the same proof for a session that is already open ----------

@frappe.whitelist(methods=['POST'])
def challenge():
    """For the Desk in our Windows client, once per load: so the report knows this PC before the block is switched on,
    and switching it on ends no session there. A session proven already is asked again while the ERP does not know which client
    it is on (P347); it stays proven meanwhile, and only a good proof changes anything."""
    record = sso.current_record() if sso.computer_session() else None
    if not record or 'way' not in record.keys() or record['way'] == THIN or (
            record['way'] == WINDOWS and ('client' not in record.keys() or record['client'])):
        return {'ok': False, 'code': 'not_needed'}
    return {'ok': True, 'challenge': once.keep(CHALLENGES, {'session': record['hash']})}


@frappe.whitelist(methods=['POST'])
def prove_session(challenge=None, machine_key=None, name=None, signature=None):
    session = sso.computer_session()
    kept = once.take(CHALLENGES, challenge)
    if not session or not kept or kept['session'] != session:
        return {'ok': False, 'code': 'bad_challenge'}
    if not proven(challenge, machine_key, name, signature):
        return {'ok': False, 'code': 'wc_not_proven'}
    with sso.registry() as db:
        db.execute('UPDATE sessions SET way=? WHERE site=? AND hash=?', (WINDOWS, frappe.local.site, session))
    _remember(session, machine_key)
    return {'ok': True}


# ---------- pages ----------

def answer(html, status):
    from werkzeug.exceptions import HTTPException
    from werkzeug.wrappers import Response
    raise HTTPException(response=Response(html, status=status, mimetype='text/html'))


def once_more(redirect_to):
    """The address of "Try again": the same sign-in from its beginning."""
    target = redirect_to if isinstance(redirect_to, str) and re.match(r'/(?![/\\])', redirect_to) else '/place_holder'
    return '/login?' + urlencode({'redirect-to': target})


def page_of(text, again='', hidden=False, script=''):
    """No </head>: sso.after_request adds its session check to pages that have one, and this page has no session."""
    link = (f'<br><a href="{html.escape(again)}" style="display:inline-block;margin-top:16px;padding:8px 16px;border:1px solid '
            f'#6b7280;border-radius:6px;color:inherit;text-decoration:none">{TRY_AGAIN}</a>') if again else ''
    wait = f'<p id="w" role="status" style="max-width:440px;margin:20vh auto 0;padding:0 16px">{TEXT_WAIT}</p>' if hidden else ''
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f'<title>ERP</title><body style="margin:0;background:#fff;color:#1f2937;font:17px/1.5 system-ui,sans-serif">{wait}'
            f'<p id="t" role="alert"{" hidden" if hidden else ""} style="max-width:440px;margin:20vh auto 0;padding:0 16px">'
            f'{html.escape(text)}{link}</p>{script}')


def page(challenge, csrf, text=TEXT, again=''):
    data = json.dumps({'challenge': challenge, 'csrf': csrf}).replace('<', '\\u003c')
    return page_of(text, again, True, '<script>(async()=>{const D=' + data + r""";
const api='/api/method/erpnext_drive_integrations.portal.browser_block.',c=window.desktopClient,wait=ms=>new Promise(r=>setTimeout(r,ms));
if(!c||typeof c.helper!=='function'){document.getElementById('w').hidden=true;document.getElementById('t').hidden=false;
 fetch(api+'no_client',{method:'POST',credentials:'same-origin',keepalive:true,headers:{'X-Frappe-CSRF-Token':D.csrf}}).catch(()=>{});return;}
let p={};for(let i=0;i<40&&!p.signature;i++){if(i)await wait(500);const h=c.helper();if(!h)continue;
 try{const r=await fetch(h.base+'/renewal/proof',{method:'POST',cache:'no-store',credentials:'omit',body:JSON.stringify({challenge:D.challenge}),
  headers:{'Content-Type':'application/json','X-Thinclient-Web-Token':h.token}});p=r.ok?await r.json():{};}catch(_){}}
const f=document.createElement('form');f.method='post';f.action=api+'prove';
for(const[k,v]of Object.entries({challenge:D.challenge,csrf_token:D.csrf,machine_key:p.machine_key,name:p.name,signature:p.signature})){
 const e=document.createElement('input');e.type='hidden';e.name=k;e.value=v||'';f.append(e);}
document.body.append(f);HTMLFormElement.prototype.submit.call(f);})();</script><noscript>""" + html.escape(text) + '</noscript>')


def mark_client(response, request):
    """A thin client's browser carries `unformat_client=thin` to the sign-in service too, which then shows the thin client's
    text. ERP Desktop sets `desktop` itself. The Domain is what the two addresses share; without one it is not set."""
    if request.cookies.get(sso.THINCLIENT_COOKIE, '') != '1' or request.cookies.get(CLIENT_COOKIE):
        return
    from urllib.parse import urlsplit
    here = (urlsplit(frappe.conf.get('host_name') or '').hostname or '').split('.')
    there = (urlsplit(frappe.db.get_value('Social Login Key', 'authentik', 'base_url') or '').hostname or '').split('.')
    shared = []
    while here and there and here[-1] == there[-1]:
        shared.insert(0, here.pop())
        there.pop()
    if len(shared) > 1:
        response.set_cookie(CLIENT_COOKIE, 'thin', domain='.'.join(shared), secure=True, httponly=True, samesite='Lax')


# ---------- telling the sign-in service ----------


def wanted():
    """{user: what the sign-in service must hold}: '' refused, 'pass <until>', 'ended <until>' (for a day, for its text). It
    raises when the setting or the list cannot be read: then nothing is changed there, neither way."""
    from erpnext_drive_integrations.custom_hr import app_settings
    if frappe.conf.get(OFF_KEY):
        return {}
    frappe.db.get_singles_dict(app_settings.DOCTYPE, cast=False)   # raises here; `value` would answer the default, "no"
    if app_settings.value(SETTING) != 'yes':
        return {}
    out = {}
    for row in frappe.get_all(LIST, fields=['user', 'pass_ends']):
        left = pass_left(row['pass_ends'])
        out[row['user']] = '' if left is None or left <= -86400 else f"{'pass' if left > 0 else 'ended'} {row['pass_ends']}"
    return out


def _told():
    """{user: {state, until, problem, at}} as last told; the table is made here, so no migrate is needed."""
    with sso.registry() as db:
        db.execute('CREATE TABLE IF NOT EXISTS browser_block (site TEXT NOT NULL, user TEXT NOT NULL, state TEXT NOT NULL,'
                   ' until INTEGER NOT NULL, problem TEXT, at INTEGER NOT NULL, PRIMARY KEY(site, user))')
        return {row['user']: dict(row) for row in db.execute('SELECT * FROM browser_block WHERE site=?', (frappe.local.site,))}


def _keep(user, state, until=0, problem=None):
    with sso.registry() as db:
        if state is None:
            db.execute('DELETE FROM browser_block WHERE site=? AND user=?', (frappe.local.site, user))
        else:
            db.execute('INSERT OR REPLACE INTO browser_block(site,user,state,until,problem,at) VALUES(?,?,?,?,?,?)',
                       (frappe.local.site, user, state, until, problem, int(time.time())))


def ask(user, action, reason, **values):
    """One call of the sign-in service's part: yes or no. authentik gives this account no reason."""
    from erpnext_drive_integrations.custom_hr import signin_service
    query = urlencode({'person': signin_service.person_pk(user), 'action': action, **values, 'reason': signin_service.reason_text(reason)})
    return (signin_service._client_call('GET', f'core/applications/{COMMANDS}/check_access/?{query}') or {}).get('passing') is True


def _command(user, action, until, reason):
    from erpnext_drive_integrations.custom_hr import signin_service
    if ask(user, action, reason, until=until):
        return
    mark = (signin_service.person(user)[1].get('attributes') or {}).get('unformat_browser_block') if action == 'block' else None
    if isinstance(mark, dict) and mark.get('until') == until and mark.get('ended') is True and mark.get('chat') is False:
        raise signin_service.Unavailable('chat')     # the person is marked; only chat did not answer, and is asked again in a minute
    raise signin_service.Refused('refused')


def sync():
    """Every minute, and at once after a change of the list. Answers the people the sign-in service could not be told about."""
    return tell_signin_service()[1]


def tell_signin_service():
    """What the sign-in service holds is made what it must hold: (`done`, `partly`, `not_read` or `not_set_up`, the people it
    could not be told about). A pass that has ended loses its reason, so the next needs its own."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        want, told = wanted(), _told()
        for user, state in want.items():
            if state.startswith('ended') and frappe.db.get_value(LIST, user, 'pass_reason'):
                frappe.db.set_value(LIST, user, 'pass_reason', None, update_modified=False)
    except Exception:  # noqa: BLE001 - what cannot be read changes nothing
        _once_an_hour('The browser block could not be read; the sign-in service keeps what it has')
        return 'not_read', []
    try:
        signin_service.config()
    except signin_service.Unavailable:
        return 'not_set_up', sorted({*want, *told})     # not set up on this site: the check here stands alone, and `report` says so
    failed = []
    for user in sorted({*want, *told}):
        state, before = want.get(user), told.get(user)
        if before and before['state'] == state and (not before['problem'] or time.time() - before['at'] < RETRY_REFUSED
                                                    and before['problem'] == 'refused'):
            if before['problem']:
                failed.append(user)
            continue
        until = int(state.partition(' ')[2] or 0) if state else 0
        left = pass_left(until)
        try:
            _command(user, 'unblock' if state is None else 'block', until, 'pass' if left and left > 0 else 'list')
            _keep(user, state, until)
        except signin_service.Unavailable as error:     # Refused is one of them
            problem = 'refused' if isinstance(error, signin_service.Refused) else 'chat_open' if str(error) == 'chat' else 'unavailable'
            _keep(user, state if state is not None else before['state'], until, problem)
            _once_an_hour(f'The sign-in service was not told about {user} ({problem})')
            failed.append(user)
    return 'partly' if failed else 'done', failed


def compare():
    """Every hour: a mark that was taken away, changed or left over at the sign-in service is put right by the next `sync`.
    A pass given there from the command line stays until it ends."""
    from erpnext_drive_integrations.custom_hr import signin_service
    told = _told()
    if not told and not switched_on():
        return
    try:
        rows = signin_service.client().pages('core/users/?' + urlencode({'page_size': 200}))
    except Exception:  # noqa: BLE001 - a list that cannot be read in full changes nothing; `sync` logs what fails
        return
    marks = {signin_service.username(row.get('username')): (row.get('attributes') or {}).get('unformat_browser_block') for row in rows}
    ours = {signin_service.username(user): user for user in {*told, *listed()}}
    for name, mark in marks.items():
        user, now = ours.get(name, name), int(time.time())
        until = mark.get('until') if isinstance(mark, dict) else 0
        if isinstance(mark, dict) and mark.get('by') == 'server' and isinstance(until, int) and until > now:
            continue
        kept = told.get(user)
        if kept and not kept['problem'] and (not mark or until != kept['until']):
            _keep(user, None) if not mark else _keep(user, 'unlike')
        elif mark and not kept:
            _keep(user, 'left over')


def _once_an_hour(what):
    key = 'p198:browser-block-log'
    if not frappe.cache.get_value(key):
        frappe.cache.set_value(key, 1, expires_in_sec=3600)
        frappe.log_error(title='P198: the browser block at the sign-in service', message=what)


def changed():
    """After a change of the list: forget it, now and once the change is kept (another request may have read the old list in
    between), and then tell the sign-in service."""
    forget_list()
    frappe.db.after_commit.add(forget_list)
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=True)


# ---------- the administrator ----------

def tell_owner(code, user, **values):
    """The owner hears at once who let whom use any browser, and why."""
    from erpnext_drive_integrations.custom_hr import ownership
    if not ownership.tell(ownership.users(), code, by=ownership.full_name(frappe.session.user), name=ownership.full_name(user), **values):
        # No owner is named, or no notice could be sent: whoever did it must know. No text is agreed yet, so the code.
        frappe.local.response['code'] = 'owner_not_told'
        frappe.msgprint('owner_not_told')


def refuse_admin(code, user):
    from erpnext_drive_integrations.custom_hr import ownership
    frappe.local.response['code'] = code
    frappe.throw(ADMIN_TEXTS[code].format(name=html.escape(ownership.full_name(user))))   # the Desk shows it as HTML


def why_not(user):
    """Why this person may not be put on the list, as a code, or None: nobody is locked out by the list itself."""
    from erpnext_drive_integrations.private_network import client_renewal
    rows = sign_ins(user)
    # Seen through the Windows clients' own gate too: a client that does not use it is refused at the sign-in service.
    if not frappe.db.exists(client_renewal.RECORD, {'person': user}) or not any(row['gate'] for row in rows):
        return 'no_windows_client'
    ways = {row['way'] for row in rows}
    from frappe.utils import add_days, now_datetime
    if THIN not in ways and frappe.db.exists('Thin Client Session', {'user': user, 'started_at': ['>', add_days(
            now_datetime(), -REPORT_DAYS)]}):
        return 'thin_client_not_ready'
    if 'System Manager' in frappe.get_roles(user):
        # Read and locked in the table itself: two administrators who list each other at once wait for one another.
        on_the_list = {row[0] for row in frappe.db.sql(f'SELECT user FROM `tab{LIST}` FOR UPDATE')}
        others = {row for row in frappe.get_all('Has Role', filters={'role': 'System Manager', 'parenttype': 'User'}, pluck='parent')
                  if row not in ('Administrator', 'Guest', user) and row not in on_the_list
                  and frappe.db.get_value('User', row, 'enabled')}
        if not others:
            return 'last_administrator'
    return None


def sign_ins(user):
    """This person's sign-ins of the last days on this site: how each was made, when, and whether it is still open."""
    with sso.registry() as db:
        return [dict(row) for row in db.execute(
            'SELECT s.way, s.gate, s.device, s.created, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser'
            ' WHERE s.site=? AND s.user=? AND s.created>? ORDER BY s.created DESC',
            (frappe.local.site, user, int(time.time()) - REPORT_DAYS * 86400)).fetchall()]


@frappe.whitelist(methods=['GET'])
def report(everyone=0):
    """The dry run: for each person on the list (or everyone who signed in lately) what the block does or would do.
    `refused`: how many of their sign-ins it would not have let in; `not_known`: made before ways were kept; `desktop_gate`:
    a sign-in through the Windows clients' gate was seen; `signin_service`: `told`, `not_told`, `refused`, `unavailable`, or
    `chat_open`: marked there, but chat did not answer and may still be open."""
    frappe.only_for('System Manager')
    from erpnext_drive_integrations.private_network import client_renewal
    people = set(listed())
    if str(everyone) in ('1', 'true', 'True'):
        with sso.registry() as db:
            people |= {row['user'] for row in db.execute('SELECT DISTINCT user FROM sessions WHERE site=? AND created>?', (
                frappe.local.site, int(time.time()) - REPORT_DAYS * 86400)).fetchall()}
    out, there = [], {user: row['problem'] or 'told' for user, row in _told().items()}
    for user in sorted(people):
        count, last = {}, {}
        for row in sign_ins(user):
            kind = row['way'] or (PHONE if row['device'] in OWN_KEY else 'not_known')
            count[kind] = count.get(kind, 0) + 1
            last.setdefault(kind, row['created'])
        out.append({'user': user, 'listed': user in listed(), 'sign_ins': count, 'last': last, 'refused': count.get(BROWSER, 0) + count.get(PHONE_BROWSER, 0),
                    'desktop_gate': any(row['gate'] for row in sign_ins(user)), 'signin_service': there.get(user, 'not_told'),
                    'not_known': count.get('not_known', 0), 'may_be_listed': why_not(user) or 'yes',
                    'windows_clients': len(frappe.get_all(client_renewal.RECORD, filters={'person': user}, pluck='name'))})
    return {'on': switched_on(), 'days': REPORT_DAYS, 'people': out}


def off():
    """From the server's command line, when nobody can sign in: the block is off, whatever the setting says."""
    from frappe.installer import update_site_config
    update_site_config(OFF_KEY, 1)
    frappe.conf[OFF_KEY] = 1
    how, left = tell_signin_service()
    return 'The browser block is off on this site' + {
        'done': ' and at the sign-in service.',
        'partly': '. The sign-in service still holds ' + ', '.join(left) + ': it is asked again every minute, or use off() there.',
        'not_read': '. What the sign-in service holds could not be read and was not changed: use off() there.',
        'not_set_up': '. The sign-in service is not set up on this site and was not asked: if it blocks anybody, use off() there.'}[how]


def on_again():
    from frappe.installer import update_site_config
    update_site_config(OFF_KEY, 'None')
    frappe.conf.pop(OFF_KEY, None)
    return 'The setting decides again.'


def let_in(user, hours=4):
    """From the command line: a pass for one person (`PC Browser Block` checks it as from the Desk)."""
    from frappe.utils import add_to_date, now_datetime
    doc = frappe.get_doc(LIST, user)
    now = now_datetime()
    doc.pass_until, doc.pass_reason = add_to_date(now, hours=int(hours)), f'From the command line at {now:%H:%M:%S}'
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    sync()
    return f'{user} may use a browser until {doc.pass_until}.'
