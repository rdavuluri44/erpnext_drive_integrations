"""The browser is off for everybody once our Windows client is out (P198; owner, 25 to 27 December 2026): "admin cant even put
somebody on any browser ever again", then "lets allow that 24hr pass". One switch, the owner's: `browser_signin_block`, off by default.

While it is on, everybody signs in only on a thin client, in our Windows client, with our phone app, or in any browser while a pass
of at most 24 hours runs, which an administrator gives to one person ("PC Browser Block": one row for each pass). New accounts are
covered at once, and nobody can be taken out of it. The check stands in two places (below).

One exception, until our iPhone app and our Apple client are out (owner, 27 December 2026): a member of the Apple group, who signs in
with their Apple Passwords key, keeps the browser on an iPhone or iPad (`browser_apple_phone`) and on a Mac (`browser_apple_mac`).
The key and the group are certain, from the signed token; the kind of device is only what the browser says of itself. Each such
sign-in is written down (`apple_sign_ins`, for the owner).

1. **At the common sign-in service** (integrations/authentik/browser-block), so it covers the ERP, Drive, mail and chat.
   `sync` tells it the switch and the passes: at once after a new pass and every minute. When the switch is turned on, and when a
   pass ends, the sign-in service ends the browser's sessions.
2. **Here, at the ERP's own sign-in**, the second layer with the same rule, from what a browser cannot say of itself:
   * a thin client: the signed token says that the sign-in came through the thin clients' gate (`unformat_gate`);
   * our Windows client: its node signs a challenge of this one sign-in with the key an administrator approved
     (`private_network/client_renewal.py`; in the PC's security chip where the node keeps it there). That the sign-in came
     through the Windows clients' own gate (`unformat_desktop_gate`) is kept with it;
   * the phone app: the device its own key signed (`unformat_device` phone or tablet), or its OAuth client, whose sign-in
     opens no Desk. A phone's browser, whatever it calls itself, and an Apple passkey in a browser are ordinary browsers.

A program with a token of its own makes no session here, so it is never asked. How each sign-in was made, and on what kind of device,
is kept with it (`sessions.way`, `sessions.kind`), whether the block is on or not, so `report` shows beforehand whom it would refuse.
Sessions from before it was switched on end at their next request unless they were proven.

**Against everybody being locked out:** the owner can switch it on only after signing in through a client of ours (`why_not_on`); a
setting that cannot be read stops nobody; and the way back needs no browser: `bench --site <site> execute
erpnext_drive_integrations.portal.browser_block.off` switches it off here and at the sign-in service whatever the setting says
(`on_again` undoes it), `...browser_block.let_in --kwargs "{'user': ..., 'hours': 4}"` lets one person in, and with the ERP down the
sign-in service has its own `off()` and `let_in()`. The owner is told of each. Written with AI assistance (Claude).
"""
import html
import json
import re
import secrets
import time
from urllib.parse import urlencode

import frappe

from erpnext_drive_integrations.private_network import once

from . import outside_signin, sso

# The texts, agreed on 25 and 26 December 2026; the first three also stand at the sign-in service.
TEXT = 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.'
TEXT_PHONE = 'Use our phone app to sign in. Ask your administrator if you do not have it.'
TEXT_PASS = 'Your pass has ended. Use ERP Desktop on your PC to sign in.'
TEXT_WAIT = 'Signing you in\u2026'
TEXT_PC = 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.'
TEXT_THIN = 'This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.'
TRY_AGAIN = 'Try again'
ADMIN_TEXTS = {     # refusals at the switch and at a pass; the code stands beside each in the answer
    'no_windows_client': '{name} has not used ERP Desktop yet. They would be locked out. Nothing was changed.',
    'pass_too_long': 'A pass can last 24 hours at most.',
    'pass_needs_reason': 'Write why {name} needs a pass.',
    # No text of their own is agreed yet: the nearest agreed one, and the code beside it.
    'signin_service_refuses': 'They would be locked out. Nothing was changed.',
    # The gate nobody was seen to come through; the code names it until a text of its own is agreed.
    'gate_windows_not_seen': 'They would be locked out. Nothing was changed.',
    'gate_thin_not_seen': 'They would be locked out. Nothing was changed.',
    'pass_to_self': 'Choose another person. Nothing was changed.',
}
SETTING = 'browser_signin_block'
OFF_KEY = 'cloud_browser_block_off'     # site config: the way back
LIST = 'PC Browser Block'              # the passes, one row for each person who has or had one
LIST_CACHE = 'p198:browser-passes'
CLIENT_COOKIE = 'unformat_client'      # 'thin' or 'desktop': the sign-in service chooses its text by it, nothing else
GATE_CLAIM, DESKTOP_GATE_CLAIM = 'unformat_gate', 'unformat_desktop_gate'
OWN_KEY = ('phone', 'tablet')     # the phone app signed in on that very device (P173); never 'apple' or 'qr'
PHONE, PHONE_BROWSER, APP, APP_ELSEWHERE, THIN, WINDOWS, BROWSER, APPLE = 'phone', 'phone-browser', 'app', 'app-not-a-phone', 'thin-client', 'windows-client', 'browser', 'apple-browser'
PHONES = re.compile(r'Android|iPhone|iPad|iPod')
APPS = re.compile(PHONES.pattern + '|okhttp/|CFNetwork/')      # what the phone app's own calls say, not its browser's
# The phone app's sign-in may be finished in a browser, and nothing else: no Desk opens there, on a phone or a PC. The app's own calls
# carry its token and no session, so none of them comes here. The last three are the app's open pages.
APP_PATHS = ('/api/method/frappe.integrations.oauth2.authorize', '/api/method/frappe.integrations.oauth2.approve',
             '/api/method/logout', '/signed-in', '/login', '/signed-out', '/mail-signed-in', '/chat-signed-in', '/erp-mobile-invite')
END, REFUSE = 'end', 'refuse'
COOKIE = '__Secure-cloud_signin_check'
HELD, CHALLENGES = 'held-sign-in', 'desktop-client'     # the kinds in once.py
PASS_HOURS = 24
REPORT_DAYS = 30
COMMANDS = 'browser-block-commands'     # the sign-in service's application for `sync` (integrations/authentik/browser-block)
JOB = 'erpnext_drive_integrations.portal.browser_block.sync'
RETRY_REFUSED = 3600                    # seconds until a refused pass is asked for again
EVERYBODY = ''                          # the switch's own line among what the sign-in service was told
APPLE_SETTINGS = {'phone': 'browser_apple_phone', 'mac': 'browser_apple_mac'}     # the owner's switch for each kind of Apple device
KEEP_PASSES = 730                       # days the owner's lists of passes and of Apple sign-ins go back
KINDS = (('iPhone|iPod', 'iPhone'), ('iPad', 'iPad'), ('Android.*Mobile', 'Android phone'), ('Android', 'Android tablet'), ('Windows', 'Windows PC'),
         ('Macintosh', 'Mac or iPad'), ('CrOS|Linux|X11', 'Linux PC'))      # as in integrations/authentik/browser-block
APPLE_KINDS = ('iPhone', 'iPad', 'Mac or iPad')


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


def passes_now():
    """{user: the end of their pass (seconds of the real time), or ''}; the record type may not be there before the migrate."""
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
    return switched_on() and not (pass_left(passes_now().get(user)) or 0) > 0


def kind_of(agent):
    """What kind of device a browser says it is on: for `report` only, it decides nothing."""
    return next((name for sign, name in KINDS if re.search(sign, str(agent or ''))), None)


def kind_here():
    """The same of this request. Written beside a sign-in for the reports; no sign-in is accepted or refused by it."""
    return kind_of(frappe.get_request_header('User-Agent', ''))


def apple_kind():
    """What an Apple device's browser says of itself: 'phone' (an iPad may say it is a Mac), 'mac', or None. It proves nothing."""
    agent = str(frappe.get_request_header('User-Agent', '') or '')
    return 'phone' if re.search('iPhone|iPad|iPod', agent) else 'mac' if 'Macintosh' in agent else None


def apple_open(kind):
    """Whether the Apple group's exception still runs for this kind of device."""
    from erpnext_drive_integrations.custom_hr import app_settings
    return kind in APPLE_SETTINGS and app_settings.value(APPLE_SETTINGS[kind]) == 'yes'


def on_a_phone():
    """What the browser says of itself: it only chooses a text and names the sign-in in the report."""
    return bool(PHONES.search(str(frappe.get_request_header('User-Agent', '') or '')))


def by_an_app():
    """Whether this call says it comes from a program on a phone. A name, no proof: `sso.phones_own`."""
    return bool(APPS.search(str(frappe.get_request_header('User-Agent', '') or '')))


def text_for(user):
    """(the agreed text for this refused person, whether "Try again" stands under it)"""
    if on_a_phone():
        return TEXT_PHONE, False
    if frappe.request and frappe.request.cookies.get(sso.THINCLIENT_COOKIE, '') == '1':
        return TEXT_THIN, True
    left = pass_left(passes_now().get(user))
    return (TEXT_PASS if left is not None and -86400 < left <= 0 else TEXT), False


# ---------- how a sign-in was made ----------

def way(claims, app):
    """How this verified sign-in was made; BROWSER when nothing says more."""
    if sso.claim_device(claims) in OWN_KEY:
        return PHONE
    if (claims or {}).get(GATE_CLAIM) is True:
        return THIN
    if sso.claim_device(claims) == 'apple' and sso.apple_member(claims) and apple_kind():
        return APPLE
    if app:         # the app's address; a browser that does not say it is a phone's may be a computer's (or a phone's "desktop site")
        return APP if on_a_phone() else APP_ELSEWHERE
    return PHONE_BROWSER if on_a_phone() else BROWSER


def refuses(way, user):
    """Whether this sign-in needs a proof first: an ordinary browser, a phone's too."""
    if way == APPLE:
        return blocked(user) and not apple_open(apple_kind())
    if way == BROWSER and blocked(user) and outside_signin.reads_now(user):       # P414: they have a browser and nothing of ours
        return False
    return way in ((BROWSER, PHONE_BROWSER, APP, APP_ELSEWHERE) if sso.phone_key_only() else (BROWSER, PHONE_BROWSER)) and blocked(user)


def stops(record, path):
    """What happens to this session while the block holds: False: nothing; END: it was made before the block was
    switched on, and nothing proved it; REFUSE: only this request is refused, because the phone app's own sign-in hangs on
    this browser and would end with it."""
    if not blocked(record['user']):
        return False
    keys = record.keys()
    if 'device' in keys and record['device'] in OWN_KEY:
        return refuse_but_app(path)       # the key opens the app; its browser is a browser like any other
    if 'apple_group' in keys and record['device'] == 'apple' and record['apple_group'] and apple_open(apple_kind()):
        return False
    made = record['way'] if 'way' in keys else None
    if made in (THIN, WINDOWS) or made == BROWSER and outside_signin.reads_now(record['user']):
        return False
    with sso.registry() as db:
        app = made in (APP, APP_ELSEWHERE) and not sso.phone_key_only() or record['browser'] in sso.app_browsers(db, record['user'])
    return refuse_but_app(path) if app else END


def refuse_but_app(path):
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
    """What the sign-in service must hold: {EVERYBODY: 'on phone,mac' (the Apple exceptions that run), user: 'pass <until>' or 'ended <until>' (for a day, for its text)};
    nothing while it is off. It raises when the setting or the passes cannot be read: then nothing is changed there, neither way."""
    from erpnext_drive_integrations.custom_hr import app_settings
    if frappe.conf.get(OFF_KEY):
        return {}
    frappe.db.get_singles_dict(app_settings.DOCTYPE, cast=False)   # raises here; `value` would answer the default, "no"
    if app_settings.value(SETTING) != 'yes':
        return {}
    out = {EVERYBODY: 'on ' + ','.join(kind for kind in APPLE_SETTINGS if apple_open(kind))}
    for row in frappe.get_all(LIST, fields=['user', 'pass_ends']):
        left = pass_left(row['pass_ends'])
        if left is not None and left > -86400:
            out[row['user']] = f"{'pass' if left > 0 else 'ended'} {row['pass_ends']}"
    return out


def _told():
    """{user or EVERYBODY: {state, until, problem, at}} as last told (EVERYBODY's `until`: since when it is not whole); the table is made here, so no migrate is needed."""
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
    query = urlencode({**({'person': signin_service.person_pk(user)} if user else {}), 'action': action, **values, 'reason': signin_service.reason_text(reason)})
    return (signin_service._client_call('GET', f'core/applications/{COMMANDS}/check_access/?{query}') or {}).get('passing') is True


def _command(user, state, until):
    from erpnext_drive_integrations.custom_hr import signin_service
    if user == EVERYBODY:
        if not (ask(user, 'everybody', 'switch', apple=state.partition(' ')[2]) if state else ask(user, 'nobody', 'switch')):
            raise signin_service.Unavailable('not_whole')     # what was open is not all ended yet, or it is switched off there
        return
    if ask(user, 'pass', 'pass' if (pass_left(until) or 0) > 0 else 'pass ended', until=until):
        return
    mark = (signin_service.person(user)[1].get('attributes') or {}).get('unformat_browser_block')
    if isinstance(mark, dict) and mark.get('until') == until and mark.get('ended') is True and mark.get('chat') is False:
        raise signin_service.Unavailable('chat_open')     # the pass is over; only chat did not answer, and is asked again in a minute
    raise signin_service.Refused('refused')


def sync():
    """Every minute, and at once after a new pass. Answers the people the sign-in service could not be told about."""
    return tell_signin_service()[1]


def tell_signin_service():
    """What the sign-in service holds is made what it must hold: (`done`, `partly`, `not_read` or `not_set_up`, the people, or
    EVERYBODY, it could not be told about). A pass that has ended loses its reason, so the next needs its own."""
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        want, told = wanted(), _told()
        for user, state in want.items():
            if user != EVERYBODY and state.startswith('ended') and frappe.db.get_value(LIST, user, 'pass_reason'):
                frappe.db.set_value(LIST, user, 'pass_reason', None, update_modified=False)
    except Exception:  # noqa: BLE001 - what cannot be read changes nothing
        _once_an_hour('The browser block could not be read; the sign-in service keeps what it has')
        return 'not_read', []
    try:
        signin_service.config()
    except signin_service.Unavailable:
        return 'not_set_up', sorted({*want, *told}, key=str)     # not set up on this site: the check here stands alone, and `report` says so
    failed = []
    # Switched on: the running passes first, so that their sessions are not ended with everybody's. Switched off: everybody first.
    for user in sorted({*want, *told}, key=lambda user: ((user == EVERYBODY) == (EVERYBODY in want), user)):
        state, before = want.get(user), told.get(user)
        if before and before['state'] == state and (not before['problem'] or time.time() - before['at'] < RETRY_REFUSED
                                                    and before['problem'] == 'refused'):
            if before['problem']:
                failed.append(user)
            continue
        until = int(state.partition(' ')[2] or 0) if state and user != EVERYBODY else 0
        try:
            _command(user, state, until)
            _keep(user, state, until)
        except signin_service.Unavailable as error:     # Refused is one of them
            problem = 'refused' if isinstance(error, signin_service.Refused) else str(error) if str(error) in ('chat_open', 'not_whole') else 'unavailable'
            if user == EVERYBODY:
                until = before['until'] if before and before['problem'] else clock()
            _keep(user, state if state is not None else before['state'], until, problem)
            _once_an_hour(f'The sign-in service was not told about {user or "everybody"} ({problem})')
            failed.append(user)
    return 'partly' if failed else 'done', failed


def compare():
    """Every hour: the switch and the passes are asked for again, so what was changed, taken away or left over at the sign-in service
    is put right by the next `sync`. A pass given there from the command line stays until it ends, and the owner is told of it. So is
    the owner, once a day, while the sign-in service does not hold what the switch says (`browser_block_not_everywhere`)."""
    from erpnext_drive_integrations.custom_hr import signin_service
    told = _told()
    switch = told.pop(EVERYBODY, None)
    if switch and switch['problem'] and clock() - switch['until'] >= 3600:
        if not frappe.cache.get_value('p198:not-everywhere'):
            frappe.cache.set_value('p198:not-everywhere', 1, expires_in_sec=86400)
            tell_owner_code('browser_block_not_everywhere')
    elif switch and not switch['problem']:
        _keep(EVERYBODY, 'ask again')
    try:
        rows = signin_service.client().pages('core/users/?' + urlencode({'page_size': 200}))
    except Exception:  # noqa: BLE001 - a list that cannot be read in full changes nothing; `sync` logs what fails
        return
    tell_acted(rows)
    if not switched_on():
        return
    marks = {signin_service.username(row.get('username')): (row.get('attributes') or {}).get('unformat_browser_block') for row in rows}
    ours = {signin_service.username(user): user for user in {*told, *passes_now()}}
    for name, mark in marks.items():
        user, now = ours.get(name, name), clock()
        until = mark.get('until') if isinstance(mark, dict) and isinstance(mark.get('until'), int) else 0
        if until and mark.get('by') == 'server':
            if until > now - 86400:
                _given_at_the_signin_service(user, until)
            if until > now:
                continue
        kept = told.get(user)
        if kept and not kept['problem'] and until != kept['until']:
            _keep(user, 'unlike')
        elif not kept and until and (until > now or mark.get('ended') is not True):
            _keep(user, 'left over')


def tell_acted(rows):
    """Drive, mail and chat are refused at the sign-in service to an administrator who acts as somebody; it keeps that on the
    administrator, and the owner is told here, each time once."""
    from erpnext_drive_integrations.custom_hr import ownership, signin_service
    from . import same_person
    people = {signin_service.username(row.get('username')): row.get('name') for row in rows}
    for row in rows:
        kept = (row.get('attributes') or {}).get('unformat_acted_as')
        for one in kept if isinstance(kept, list) else ():
            try:
                who, at = one['as'], int(one['at'])
                name = people.get(signin_service.username(who)) or ownership.full_name(who)
                same_person.keep_acting(who, name, {'name': row.get('name'), 'username': row.get('username')}, at)
            except Exception:  # noqa: BLE001 - one odd note hides no other
                frappe.log_error(title='An administrator who acted as somebody was refused at the sign-in service, the owner was not told')


def _once_an_hour(what):
    key = 'p198:browser-block-log'
    if not frappe.cache.get_value(key):
        frappe.cache.set_value(key, 1, expires_in_sec=3600)
        frappe.log_error(title='P198: the browser block at the sign-in service', message=what)


def changed():
    """After a new pass: forget what was read, now and once the change is kept (another request may have read the old rows in
    between), and then tell the sign-in service."""
    forget_list()
    frappe.db.after_commit.add(forget_list)
    frappe.enqueue(JOB, queue='short', enqueue_after_commit=True)


# ---------- the administrator ----------

def _passes_table(db):
    """The owner's list of passes: in the registry, which no screen of an administrator can change or empty."""
    db.execute('CREATE TABLE IF NOT EXISTS browser_passes (site TEXT NOT NULL, user TEXT NOT NULL, given_by TEXT NOT NULL, reason TEXT NOT NULL,'
               ' given INTEGER NOT NULL, until INTEGER NOT NULL, PRIMARY KEY(site, user, given_by, until))')


def pass_given(user, until, at, reason, by=None):
    """A pass was given: it stands in the owner's list and in the weekly report (`passes_between`). Since 27 December 2026 the owner is told
    at once only of a pass for an administrator, the HR Head or the owner: that account opens everything, and a week is too long there.
    Nobody is told during set-up and in a window the owner opened (`installed.quiet`).
    until: seconds of the real time; at: the site's own time of day, for the text."""
    from erpnext_drive_integrations.custom_hr import installed, ownership
    by = by or frappe.session.user
    with sso.registry() as db:
        _passes_table(db)
        db.execute('DELETE FROM browser_passes WHERE site=? AND given<?', (frappe.local.site, clock() - KEEP_PASSES * 86400))
        if not db.execute('INSERT OR IGNORE INTO browser_passes(site,user,given_by,reason,given,until) VALUES(?,?,?,?,?,?)',
                          (frappe.local.site, user, by, reason, clock(), int(until))).rowcount:
            return
    if installed.holds_power(user) and not installed.quiet(by) and not ownership.tell(ownership.users(), 'notice_browser_pass', by=ownership.full_name(by), name=ownership.full_name(user), until=at, reason=reason):
        # No owner is named, or no notice could be sent: whoever did it must know, and the administrators.
        frappe.local.response['code'] = 'owner_not_told'
        from erpnext_drive_integrations.custom_hr import app_settings, owner_rules
        said = owner_rules.text('notice_pass_untold', name=ownership.full_name(user))
        frappe.msgprint(html.escape(said))
        app_settings.alert('browser-pass-untold-' + sso.digest(user)[:16], said[:140], '')


def keep_apple(user, kind):
    """A sign-in by the Apple group's exception, for the owner's list."""
    with sso.registry() as db:
        _apple_table(db)
        db.execute('DELETE FROM browser_apple WHERE site=? AND at<?', (frappe.local.site, clock() - KEEP_PASSES * 86400))
        db.execute('INSERT INTO browser_apple(site,user,kind,at) VALUES(?,?,?,?)', (frappe.local.site, user, kind or 'not known', clock()))


def _apple_table(db):
    db.execute('CREATE TABLE IF NOT EXISTS browser_apple (site TEXT NOT NULL, user TEXT NOT NULL, kind TEXT NOT NULL, at INTEGER NOT NULL)')


def _given_at_the_signin_service(user, until):
    from datetime import timedelta

    from frappe.utils import now_datetime
    try:
        pass_given(user, until, (now_datetime() + timedelta(seconds=until - clock())).strftime('%H:%M'), 'From the command line', by='Administrator')
    except Exception:  # noqa: BLE001 - the comparison goes on; the pass stands in the owner's list
        frappe.log_error(title='P198: a pass of the sign-in service was not told to the owner')


def tell_owner_code(code):
    """The owner, and the administrators' alert inbox, hear of it at once: the agreed text, or the code while there is none."""
    from erpnext_drive_integrations.custom_hr import app_settings, owner_rules, ownership
    said = owner_rules.TEXTS.get(code, code)
    app_settings.alert(code.replace('_', '-'), said[:140], '')
    try:
        return ownership.tell(ownership.users(), code, line=said)
    except Exception:  # noqa: BLE001 - the way back never fails because of a notice
        frappe.log_error(title='P198: the owner was not told: ' + code)
        return 0


def refuse_admin(code, user):
    from erpnext_drive_integrations.custom_hr import ownership
    frappe.local.response['code'] = code
    frappe.throw(ADMIN_TEXTS[code].format(name=html.escape(ownership.full_name(user))))   # the Desk shows it as HTML


def not_to_oneself(user):
    """Another administrator or the owner gives a pass; with one administrator only the owner, or the server (`let_in`)."""
    from erpnext_drive_integrations.custom_hr import owner_rules
    if owner_rules.one_account(user, frappe.session.user):
        refuse_admin('pass_to_self', user)


def why_not_on(user):
    """Why the owner may not switch it on yet, as a code, or None: a computer of ours must have brought them here in the last
    days, through its own gate, or nobody could be sure of a way to switch it off again. And the sign-in service must say, by its own
    list of gates, that it would let in the very session the owner uses now, and that somebody came through each gate in use in the last
    days: a wrong address there would lock out everybody behind it. No answer is no."""
    if not any(row['way'] == THIN or row['way'] == WINDOWS and row['gate'] for row in sign_ins(user)):
        return 'no_windows_client'
    from erpnext_drive_integrations.custom_hr import signin_service
    try:
        signin_service.config()
    except signin_service.Unavailable:
        return None         # not set up on this site: it refuses nobody, and the check here stands alone
    try:
        record = sso.current_record()
        if not (record and record['user'] == user and record['idp'] and ask(user, 'mine', 'before the switch', sessions=record['idp'])):
            return 'signin_service_refuses'
        if not ask(None, 'gate', 'before the switch', gate='desktop'):
            return 'gate_windows_not_seen'
        if not ask(None, 'gate', 'before the switch', gate='thin', used=int(_thin_clients_used())):
            return 'gate_thin_not_seen'
    except Exception:  # noqa: BLE001
        return 'signin_service_refuses'
    return None


def _thin_clients_used():
    with sso.registry() as db:
        return bool(db.execute('SELECT 1 FROM sessions WHERE site=? AND way=? AND created>? LIMIT 1',
                               (frappe.local.site, THIN, int(time.time()) - REPORT_DAYS * 86400)).fetchone())


def sign_ins(user):
    """This person's sign-ins of the last days on this site: how each was made, when, and whether it is still open."""
    with sso.registry() as db:
        return [dict(row) for row in db.execute(
            'SELECT s.way, s.gate, s.device, s.kind, s.apple_group, s.created, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser'
            ' WHERE s.site=? AND s.user=? AND s.created>? ORDER BY s.created DESC',
            (frappe.local.site, user, int(time.time()) - REPORT_DAYS * 86400)).fetchall()]


@frappe.whitelist(methods=['GET'])
def report():
    """The dry run, before the switch is turned on: everyone who signed in here in the last days, and what it does or would do.
    `browser_only`: nothing but ordinary browsers, so they could not work any more; `devices`: what those browsers ran on (iPhones
    too). `refused`: how many of their sign-ins it would not have let in (`app_without_key` are among them: the sign-in service
    knows the phone app only by its own key); `not_known`: made before ways were kept; `desktop_gate`: a sign-in through the Windows
    clients' gate was seen; `apple_only`: nothing but Apple devices; `in_apple_group`: as the last sign-in said, so who is in the
    group and has no Apple device is `in_apple_group` without `apple_device`. Drive, mail and chat opened without the Desk are not seen here: `browser_only()` at the sign-in service.
    `signin_service`: `told`, `not_told`, `not_whole`, or `unavailable`."""
    frappe.only_for('System Manager')
    from erpnext_drive_integrations.private_network import client_renewal
    with sso.registry() as db:
        people = {row['user'] for row in db.execute('SELECT DISTINCT user FROM sessions WHERE site=? AND created>?', (
            frappe.local.site, int(time.time()) - REPORT_DAYS * 86400)).fetchall()}
    out, there = [], {user: row['problem'] or 'told' for user, row in _told().items()}
    for user in people:
        count, last, devices = {}, {}, {}
        rows = sign_ins(user)
        for row in rows:
            way = row['way'] or (PHONE if row['device'] in OWN_KEY else 'not_known')
            count[way] = count.get(way, 0) + 1
            last.setdefault(way, row['created'])
            if way in (BROWSER, PHONE_BROWSER):
                kind = row['kind'] or 'not known'
                devices[kind] = devices.get(kind, 0) + 1
        without_key = count.get(APP, 0) + count.get(APP_ELSEWHERE, 0)
        refused = count.get(BROWSER, 0) + count.get(PHONE_BROWSER, 0) + without_key
        left = pass_left(passes_now().get(user))
        if not apple_open('phone') and not apple_open('mac'):
            refused += count.get(APPLE, 0)
        apple = {row['kind'] in APPLE_KINDS for row in rows if row['kind']}
        out.append({'user': user, 'apple_only': apple == {True}, 'apple_device': True in apple, 'in_apple_group': bool(rows and rows[0]['apple_group']), 'browser_only': bool(devices) and sum(devices.values()) == len(rows), 'devices': devices, 'sign_ins': count, 'last': last,
                    'refused': refused, 'app_without_key': without_key, 'not_known': count.get('not_known', 0), 'pass': bool(left and left > 0),
                    'desktop_gate': any(row['gate'] for row in rows),
                    'windows_clients': len(frappe.get_all(client_renewal.RECORD, filters={'person': user}, pluck='name'))})
    return {'on': switched_on(), 'days': REPORT_DAYS, 'signin_service': there.get(EVERYBODY, 'not_told'),
            'people': sorted(out, key=lambda row: (not row['browser_only'], row['user']))}


def passes_between(first, until):
    """For the weekly report (a program's call, no person's): the passes given between two moments (seconds), oldest first: `user`,
    `given_by`, `reason`, `given`, `until`. One from the command line or made at the sign-in service is by `Administrator`."""
    with sso.registry() as db:
        _passes_table(db)
        return [dict(row) for row in db.execute('SELECT user, given_by, reason, given, until FROM browser_passes WHERE site=? AND given>=? AND given<?'
                                                ' ORDER BY given, rowid', (frappe.local.site, int(first), int(until))).fetchall()]


@frappe.whitelist(methods=['GET'])
def passes(days=90):
    """For the owner only: how often each administrator gave a pass, to whom, and each one with its reason, newest first."""
    from erpnext_drive_integrations.custom_hr import access, ownership
    if not access.is_owner(frappe.session.user):
        ownership.refuse('owner_only')
    days = min(max(int(days), 1), KEEP_PASSES)
    with sso.registry() as db:
        _passes_table(db)
        rows = [dict(row) for row in db.execute('SELECT user, given_by, reason, given, until FROM browser_passes WHERE site=? AND given>?'
                                                ' ORDER BY given DESC, rowid DESC', (frappe.local.site, clock() - days * 86400)).fetchall()]
    by = {}
    for row in rows:
        row['to_themself'] = row['user'] == row['given_by']
        one = by.setdefault(row['given_by'], {'by': row['given_by'], 'name': ownership.full_name(row['given_by']), 'passes': 0, 'to_themself': 0, 'to': {}})
        one['passes'] += 1
        one['to_themself'] += row['to_themself']
        one['to'][row['user']] = one['to'].get(row['user'], 0) + 1
    return {'days': days, 'administrators': sorted(by.values(), key=lambda one: -one['passes']), 'passes': rows}


@frappe.whitelist(methods=['GET'])
def phones_without_key():
    """For the owner, before `phone_key_only` is switched on; read only, numbers without names. Of the phone app's sign-ins of the
    last days: how many had no key of their own, of how many people, and how many of those are still signed in."""
    from erpnext_drive_integrations.custom_hr import access, ownership
    if not access.is_owner(frappe.session.user):
        ownership.refuse('owner_only')
    from . import mobile
    mobile.init_state()
    with sso.registry() as db:
        rows = db.execute('SELECT * FROM mobile_tokens WHERE site=? AND parent IS NULL AND created>?',
                          (frappe.local.site, int(time.time()) - REPORT_DAYS * 86400)).fetchall()
        live = {row['user'] for row in db.execute('SELECT * FROM mobile_tokens WHERE site=? AND out_at IS NULL', (frappe.local.site,)).fetchall()
                if row['device'] not in OWN_KEY and mobile.active(row)}
    without = [row for row in rows if row['device'] not in OWN_KEY]
    return {'on': sso.phone_key_only(), 'days': REPORT_DAYS, 'sign_ins': len(rows), 'without_key': len(without),
            'people_without_key': len({row['user'] for row in without}), 'people_signed_in_without_key': len(live)}


@frappe.whitelist(methods=['GET'])
def apple_sign_ins(days=90):
    """For the owner only: every sign-in here by the Apple group's exception, newest first: who, when, what the browser said it ran
    on. A sign-in to Drive, mail or chat alone stands in the sign-in service's event log (`browser_block`, result `apple`)."""
    from erpnext_drive_integrations.custom_hr import access, ownership
    if not access.is_owner(frappe.session.user):
        ownership.refuse('owner_only')
    days = min(max(int(days), 1), KEEP_PASSES)
    with sso.registry() as db:
        _apple_table(db)
        rows = [dict(row) for row in db.execute('SELECT user, kind, at FROM browser_apple WHERE site=? AND at>? ORDER BY at DESC, rowid DESC',
                                                (frappe.local.site, clock() - days * 86400)).fetchall()]
    return {'days': days, 'phone': apple_open('phone'), 'mac': apple_open('mac'), 'sign_ins': rows}


def off():
    """From the server's command line, when nobody can sign in: the block is off, whatever the setting says."""
    from frappe.installer import update_site_config
    update_site_config(OFF_KEY, 1)
    frappe.conf[OFF_KEY] = 1
    how, left = tell_signin_service()
    tell_owner_code('browser_block_off')
    frappe.db.commit()
    return 'The browser block is off on this site' + {
        'done': ' and at the sign-in service.',
        'partly': '. The sign-in service still holds ' + ', '.join(user or 'everybody' for user in left) + ': it is asked again every minute, or use off() there.',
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
    doc = frappe.get_doc(LIST, user) if frappe.db.exists(LIST, user) else frappe.get_doc({'doctype': LIST, 'user': user})
    now = now_datetime()
    doc.pass_until, doc.pass_reason = add_to_date(now, hours=int(hours)), f'From the command line at {now:%H:%M:%S}'
    doc.save(ignore_permissions=True)
    frappe.db.commit()
    sync()
    return f'{user} may use a browser until {doc.pass_until}.'
