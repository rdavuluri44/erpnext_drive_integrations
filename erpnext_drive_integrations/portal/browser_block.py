"""A person who has our Windows client signs in on a computer only there (P198; owner, 25 December 2026). Off by default.

With the setting `browser_signin_block` on, a person on the list ("PC Browser Block") cannot sign in to the ERP in an
ordinary browser of a computer. Phones, tablets, thin clients and our Windows client are not affected. Decided here, at
the ERP's own sign-in, from what cannot be copied to a browser on another PC:

* a thin client: the sign-in service's signed token says that the sign-in came through the thin clients' gate node, which
  the private network opens to approved thin clients only (claim `unformat_gate`, integrations/authentik/login-claim);
* our Windows client: its node signs a challenge of this one sign-in with the key an administrator approved
  (`private_network/client_renewal.py`; in the PC's TPM where the node keeps it there). The browser cannot reach that node;
* a phone, a tablet, an Apple sign-in: the device the signed token names (`unformat_device`); a phone's ordinary browser
  is let in by what it says of itself, which can be faked: it is kept and shown in the report.

How each sign-in was made is kept with it (`sessions.way`), whether the block is on or not, so `report` shows beforehand
whom it would refuse. Sessions from before it was switched on end at their next request unless they were proven.

The way back needs no browser on a computer: the setting opens on a phone; `bench --site <site> execute
erpnext_drive_integrations.portal.browser_block.off` switches the block off whatever the setting says (`on_again` undoes
it), and `...browser_block.let_in --kwargs "{'user': ..., 'hours': 4}"` lets one person in. A setting that cannot be read
is off. Written with AI assistance (Claude).
"""
import json
import re
import secrets
import time

import frappe

from . import sso

TEXT = 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.'
SETTING = 'browser_signin_block'
OFF_KEY = 'cloud_browser_block_off'     # site config: the way back
LIST = 'PC Browser Block'
LIST_CACHE = 'p198:pc-browser-block'
GATE_CLAIM = 'unformat_gate'
PHONE, PHONE_BROWSER, APP, THIN, WINDOWS, BROWSER = 'phone', 'phone-browser', 'app', 'thin-client', 'windows-client', 'browser'
PHONES = re.compile(r'Android|iPhone|iPad|iPod')
# A phone app's sign-in that names no device may be finished, and nothing else: in a PC's browser it opens no Desk.
APP_PATHS = ('/api/method/frappe.integrations.oauth2.authorize', '/api/method/frappe.integrations.oauth2.approve',
             '/api/method/logout', '/signed-in', '/login', '/signed-out')
END, REFUSE = 'end', 'refuse'
COOKIE = '__Secure-cloud_signin_check'
HELD, CHALLENGES = 'p198:held-sign-in:', 'p198:desktop-challenge:'
HELD_SECONDS = 120
HEX = re.compile(r'[0-9a-f]{64}')
PASS_HOURS = 24
REPORT_DAYS = 30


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
    """{user: the end of a pass, or ''} of everyone on the list; the record type may not be there before the migrate."""
    found = frappe.cache.get_value(LIST_CACHE)
    if not isinstance(found, dict):
        try:
            found = {row['user']: str(row['pass_until'] or '') for row in frappe.get_all(LIST, fields=['user', 'pass_until'])}
        except Exception:  # noqa: BLE001
            return {}
        frappe.cache.set_value(LIST_CACHE, found, expires_in_sec=300)
    return found


def forget_list(*_):
    frappe.cache.delete_value(LIST_CACHE)


def blocked(user):
    """Whether this person may not use an ordinary browser on a computer now."""
    people = listed()
    if user not in people or not switched_on():
        return False
    from frappe.utils import get_datetime, now_datetime
    return not (people[user] and get_datetime(people[user]) > now_datetime())


# ---------- how a sign-in was made ----------

def way(claims, app):
    """How this verified sign-in was made; BROWSER when nothing says more."""
    if sso.claim_device(claims) in sso.NOT_COMPUTERS:
        return PHONE
    if (claims or {}).get(GATE_CLAIM) is True:
        return THIN
    if PHONES.search(str(frappe.get_request_header('User-Agent', '') or '')):
        return PHONE_BROWSER
    return APP if app else BROWSER


def stops(record, path):
    """What happens to this session of a person on the list: False: nothing; END: it was made before the block was
    switched on, and nothing proved it; REFUSE: only this request is refused, because the phone app's own sign-in hangs on
    this browser and would end with it."""
    if not blocked(record['user']):
        return False
    keys = record.keys()
    if 'device' in keys and record['device'] in sso.NOT_COMPUTERS:
        return False
    made = record['way'] if 'way' in keys else None
    if made in (PHONE, PHONE_BROWSER, THIN, WINDOWS):
        return False
    if made is None and PHONES.search(str(frappe.get_request_header('User-Agent', '') or '')):
        return False
    with sso.registry() as db:
        app = made == APP or record['browser'] in sso.app_browsers(db, record['user'])
    if not app:
        return END
    return REFUSE if path.rstrip('/') not in APP_PATHS else False


def refuse_request(path):
    frappe.local.response['code'] = 'browser_signin_blocked'
    if path.startswith('/api/') or frappe.request.method != 'GET':
        raise frappe.AuthenticationError(TEXT)
    answer(page_of(TEXT), 403)


# ---------- the proof of our Windows client ----------

def proven(challenge, machine_key, name, signature):
    """The approved Windows client that signed this challenge, or None. It stands for the PC, not for a person."""
    from erpnext_drive_integrations.private_network import client_renewal, thinclient_approval
    origin = client_renewal.site_origin()
    if (not origin or not isinstance(challenge, str) or not HEX.fullmatch(challenge) or not isinstance(machine_key, str)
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


def take(key):
    """What was kept under this key, once: of two requests with the same key only one gets it."""
    kept = frappe.cache.get_value(key)
    if not isinstance(kept, dict) or not frappe.cache.set(frappe.cache.make_key(key + ':used'), 1, nx=True,
                                                          ex=2 * HELD_SECONDS):
        return None
    frappe.cache.delete_value(key)
    return kept


def hold(email, info, claims, redirect_to):
    """The sign-in waits, without a session, for the proof that this is our Windows client: the page asks its node, and a
    browser without one gets the agreed text."""
    secret, challenge = secrets.token_hex(32), secrets.token_hex(32)
    frappe.cache.set_value(HELD + sso.digest(secret), {
        'email': email, 'info': info, 'claims': claims, 'redirect_to': redirect_to, 'challenge': challenge,
        'reset': bool(frappe.flags.get('cloud_reset_local_browser'))}, expires_in_sec=HELD_SECONDS)
    sso.cookie(COOKIE, secret, max_age=HELD_SECONDS)
    data = getattr(frappe.session, 'data', None) or {}
    answer(page(challenge, data.get('csrf_token') or ''), 200)


def _held():
    raw = frappe.request.cookies.get(COOKIE, '')
    if not HEX.fullmatch(raw or ''):
        return None
    sso.cookie(COOKIE, '', max_age=0)
    return take(HELD + sso.digest(raw))


def refused(kept, code):
    """The sign-in is dropped: no session here, and the one just made at the sign-in service ends, so Drive, mail and
    chat do not open with it either."""
    from . import phone_signout
    session = sso.claim_session(kept['claims'])
    if session:
        frappe.enqueue(phone_signout.JOB, queue='short', enqueue_after_commit=False, user=kept['email'], sessions=[session])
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
        answer(page_of('wc_not_proven'), 403)
    frappe.flags.cloud_reset_local_browser = kept['reset']
    sso.ensure_app_user(kept['email'], kept['info'], kept['claims'])    # again: switched off meanwhile, or not kept by the GET
    sso.complete_signin(kept['email'], kept['info'], kept['claims'], kept['redirect_to'], WINDOWS)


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
    and switching it on ends no session there."""
    record = sso.current_record() if sso.computer_session() else None
    if not record or 'way' not in record.keys() or record['way'] in (THIN, WINDOWS):
        return {'ok': False, 'code': 'not_needed'}
    value = secrets.token_hex(32)
    frappe.cache.set_value(CHALLENGES + sso.digest(value), {'session': record['hash']}, expires_in_sec=HELD_SECONDS)
    return {'ok': True, 'challenge': value}


@frappe.whitelist(methods=['POST'])
def prove_session(challenge=None, machine_key=None, name=None, signature=None):
    session = sso.computer_session()
    kept = take(CHALLENGES + sso.digest(challenge)) if isinstance(challenge, str) and HEX.fullmatch(challenge) else None
    if not session or not kept or kept['session'] != session:
        return {'ok': False, 'code': 'bad_challenge'}
    if not proven(challenge, machine_key, name, signature):
        return {'ok': False, 'code': 'wc_not_proven'}
    with sso.registry() as db:
        db.execute('UPDATE sessions SET way=? WHERE site=? AND hash=?', (WINDOWS, frappe.local.site, session))
    return {'ok': True}


# ---------- pages ----------

def answer(html, status):
    from werkzeug.exceptions import HTTPException
    from werkzeug.wrappers import Response
    raise HTTPException(response=Response(html, status=status, mimetype='text/html'))


def page_of(text, hidden=False, script=''):
    """No </head>: sso.after_request adds its session check to pages that have one, and this page has no session."""
    return ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            '<title>ERP</title><body style="margin:0;background:#fff;color:#1f2937;font:17px/1.5 system-ui,sans-serif">'
            f'<p id="t" role="alert"{" hidden" if hidden else ""} style="max-width:440px;margin:20vh auto 0;padding:0 16px">'
            f'{text}</p>{script}')


def page(challenge, csrf):
    data = json.dumps({'challenge': challenge, 'csrf': csrf}).replace('<', '\\u003c')
    return page_of(TEXT, True, '<script>(async()=>{const D=' + data + r""";
const api='/api/method/erpnext_drive_integrations.portal.browser_block.',c=window.desktopClient,wait=ms=>new Promise(r=>setTimeout(r,ms));
if(!c||typeof c.helper!=='function'){document.getElementById('t').hidden=false;
 fetch(api+'no_client',{method:'POST',credentials:'same-origin',keepalive:true,headers:{'X-Frappe-CSRF-Token':D.csrf}}).catch(()=>{});return;}
let p={};for(let i=0;i<40&&!p.signature;i++){if(i)await wait(500);const h=c.helper();if(!h)continue;
 try{const r=await fetch(h.base+'/renewal/proof',{method:'POST',cache:'no-store',credentials:'omit',body:JSON.stringify({challenge:D.challenge}),
  headers:{'Content-Type':'application/json','X-Thinclient-Web-Token':h.token}});p=r.ok?await r.json():{};}catch(_){}}
const f=document.createElement('form');f.method='post';f.action=api+'prove';
for(const[k,v]of Object.entries({challenge:D.challenge,csrf_token:D.csrf,machine_key:p.machine_key,name:p.name,signature:p.signature})){
 const e=document.createElement('input');e.type='hidden';e.name=k;e.value=v||'';f.append(e);}
document.body.append(f);HTMLFormElement.prototype.submit.call(f);})();</script><noscript>""" + TEXT + '</noscript>')


# ---------- the administrator ----------

def why_not(user):
    """Why this person may not be put on the list, as a code, or None: nobody is locked out by the list itself."""
    from erpnext_drive_integrations.private_network import client_renewal
    if not frappe.db.exists(client_renewal.RECORD, {'person': user}):
        return 'no_windows_client'
    ways = {row['way'] for row in sign_ins(user)}
    from frappe.utils import add_days, now_datetime
    if THIN not in ways and frappe.db.exists('Thin Client Session', {'user': user, 'started_at': ['>', add_days(
            now_datetime(), -REPORT_DAYS)]}):
        return 'thin_client_not_ready'
    if 'System Manager' in frappe.get_roles(user):
        others = {row for row in frappe.get_all('Has Role', filters={'role': 'System Manager', 'parenttype': 'User'}, pluck='parent')
                  if row not in ('Administrator', 'Guest', user) and row not in listed()
                  and frappe.db.get_value('User', row, 'enabled')}
        if not others:
            return 'last_administrator'
    return None


def sign_ins(user):
    """This person's sign-ins of the last days on this site: how each was made, when, and whether it is still open."""
    with sso.registry() as db:
        return [dict(row) for row in db.execute(
            'SELECT s.way, s.device, s.created, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser'
            ' WHERE s.site=? AND s.user=? AND s.created>? ORDER BY s.created DESC',
            (frappe.local.site, user, int(time.time()) - REPORT_DAYS * 86400)).fetchall()]


@frappe.whitelist(methods=['GET'])
def report(everyone=0):
    """The dry run: for each person on the list (or everyone who signed in lately) what the block does or would do.
    `refused`: how many of their sign-ins it would not have let in; `not_known`: made before ways were kept."""
    frappe.only_for('System Manager')
    from erpnext_drive_integrations.private_network import client_renewal
    people = set(listed())
    if str(everyone) in ('1', 'true', 'True'):
        with sso.registry() as db:
            people |= {row['user'] for row in db.execute('SELECT DISTINCT user FROM sessions WHERE site=? AND created>?', (
                frappe.local.site, int(time.time()) - REPORT_DAYS * 86400)).fetchall()}
    out = []
    for user in sorted(people):
        count, last = {}, {}
        for row in sign_ins(user):
            kind = row['way'] or (PHONE if row['device'] in sso.NOT_COMPUTERS else 'not_known')
            count[kind] = count.get(kind, 0) + 1
            last.setdefault(kind, row['created'])
        out.append({'user': user, 'listed': user in listed(), 'sign_ins': count, 'last': last, 'refused': count.get(BROWSER, 0),
                    'not_known': count.get('not_known', 0), 'may_be_listed': why_not(user) or 'yes',
                    'windows_clients': len(frappe.get_all(client_renewal.RECORD, filters={'person': user}, pluck='name'))})
    return {'on': switched_on(), 'days': REPORT_DAYS, 'people': out}


def off():
    """From the server's command line, when nobody can sign in: the block is off, whatever the setting says."""
    from frappe.installer import update_site_config
    update_site_config(OFF_KEY, 1)
    return 'The browser block is off on this site.'


def on_again():
    from frappe.installer import update_site_config
    update_site_config(OFF_KEY, 'None')
    return 'The setting decides again.'


def let_in(user, hours=4):
    """From the command line: a pass for one person (`PC Browser Block` checks it as from the Desk)."""
    from frappe.utils import add_to_date, now_datetime
    doc = frappe.get_doc(LIST, user)
    doc.pass_until, doc.pass_reason = add_to_date(now_datetime(), hours=int(hours)), 'From the command line'
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    return f'{user} may use a browser until {doc.pass_until}.'
