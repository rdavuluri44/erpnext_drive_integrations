"""Native-app OAuth binding (our phone apps) to the existing approved passkey browser session.

Traefik's native-client route is forward-authenticated here; a Bearer header alone
never grants access. Frappe still validates token expiry/scopes/user and resource
permissions. Store only token/code digests in the private session registry.

Approved native clients (site config): the list `cloud_native_mobile_clients`, plus our native app's own client
`cloud_native_app.client_id` (native_app.py, P134); master switch `cloud_native_mobile_enabled`. Any other OAuth client is ignored here. The switch was called
`cloud_raven_mobile_enabled` while Raven's phone app was the first client (Raven was removed in P108): that
name is still read when the new one is absent, so a site keeps working until its config is renamed.

A native sign-in ends at the latest when it is older than the maximum age (P134; owner, 1 December 2026): counted
from the sign-in in the browser, not from the last refresh, set by the owner in "Native Sign-in Settings" (System
Manager only; 30 days by default, 1 to 90). Past it, a refresh is refused with the code `sign_in_expired` and that
token pair is revoked at once; the minutely cleanup revokes every other token of that sign-in; the app signs in
again through the browser and authentik. Sign-out and a disabled account end it earlier, as before.
"""
import hashlib
import re
import sqlite3
import time
import frappe
from . import sso

SIGN_IN_SETTINGS='Native Sign-in Settings'
SIGN_IN_DAYS_DEFAULT,SIGN_IN_DAYS_MIN,SIGN_IN_DAYS_MAX=30,1,90
DAY=24*60*60
TOKEN_METHOD='frappe.integrations.oauth2.get_token'
AUTHORIZE_METHOD='frappe.integrations.oauth2.authorize'
METHOD_PATH=re.compile(r'/api/(?:v[12]/)?method/([A-Za-z0-9_.]+)')

def checked_days(value):
    """The maximum age of a native sign-in in whole days, 1 to 90; anything else is refused (ValueError)."""
    if isinstance(value,bool) or isinstance(value,float) and not value.is_integer():
        raise ValueError('The maximum age of a phone sign-in is a whole number of days.')
    try:days=int(str(value).strip()) if not isinstance(value,(int,float)) else int(value)
    except (TypeError,ValueError):raise ValueError('The maximum age of a phone sign-in is a whole number of days.')
    if not SIGN_IN_DAYS_MIN<=days<=SIGN_IN_DAYS_MAX:
        raise ValueError(f'The maximum age of a phone sign-in must be {SIGN_IN_DAYS_MIN} to {SIGN_IN_DAYS_MAX} days.')
    return days

def max_sign_in_days():
    """The owner's setting, read on every check, so a change applies to the sign-ins that exist. Before the settings
    are saved (or if a stored value is somehow out of range) the default applies; a setting never stops sign-in."""
    try:value=frappe.get_cached_doc(SIGN_IN_SETTINGS).get('max_sign_in_days')
    except Exception:  # noqa: BLE001 - the record type may not exist before the migrate
        return SIGN_IN_DAYS_DEFAULT
    if not value:return SIGN_IN_DAYS_DEFAULT
    try:return checked_days(value)
    except ValueError as error:
        frappe.log_error(f'{SIGN_IN_SETTINGS} ignored: {error}',SIGN_IN_SETTINGS)
        return SIGN_IN_DAYS_DEFAULT

def signed_in_at(binding):
    """When the person signed in in the browser: kept on every token row and carried over at each refresh. A row
    written before P134 has only its own time, which is then used (later than the sign-in, never earlier)."""
    keys=binding.keys()
    return binding['signed_in'] if 'signed_in' in keys and binding['signed_in'] else binding['created']

def too_old(binding,now=None):
    return (now or time.time())-signed_in_at(binding)>max_sign_in_days()*DAY

def enabled():
    value=frappe.conf.get('cloud_native_mobile_enabled')
    return bool(frappe.conf.get('cloud_raven_mobile_enabled') if value is None else value)

def clients():
    if not enabled():return frozenset()
    ids=frappe.conf.get('cloud_native_mobile_clients') or []
    if isinstance(ids,str):ids=[ids]
    # Our native app's own client, made by native_app.ensure_client from the profile (P134), counts as listed here.
    from . import native_app
    return frozenset([str(i) for i in ids if i]+[i for i in [native_app.client_id()] if i])

def digest(value):return hashlib.sha256(str(value).encode()).hexdigest()

def init_state():
    sso.init_state()
    with sso.registry() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS mobile_codes (
            hash TEXT PRIMARY KEY, site TEXT NOT NULL, client TEXT NOT NULL,
            user TEXT NOT NULL, browser TEXT NOT NULL, oidc_sid TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS mobile_tokens (
            hash TEXT PRIMARY KEY, refresh_hash TEXT, site TEXT NOT NULL, client TEXT NOT NULL,
            user TEXT NOT NULL, browser TEXT NOT NULL, oidc_sid TEXT NOT NULL, created INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS mobile_refresh ON mobile_tokens(refresh_hash);
        ''')
        # P134: the time of the passkey sign-in itself, on the code and carried from token to token. An older
        # registry gets the columns at the migrate (portal hooks); two workers adding one at once is harmless.
        for table in ('mobile_codes','mobile_tokens'):
            add_column(db,table,'signed_in INTEGER')
            # P172: the device of the browser sign-in the app's sign-in came from (sso.claim_device), carried from
            # code to token to every refresh; a row without it is no device, never the key phone.
            add_column(db,table,'device TEXT')
        add_column(db,'mobile_tokens','last_seen INTEGER')

def add_column(db,table,column):
    """ALTER TABLE ... ADD COLUMN, once: a column another worker added a moment earlier is not an error."""
    try:db.execute(f'ALTER TABLE {table} ADD COLUMN {column}')
    except sqlite3.OperationalError as error:
        if 'duplicate column name' not in str(error).lower():raise

def method_path(path):
    """The method an /api/ path calls, for every form Frappe 16 accepts (`/api/method/x`, `/api/v1/method/x`,
    `/api/v2/method/x`, a trailing slash), or None."""
    match=METHOD_PATH.fullmatch(str(path or '').rstrip('/'))
    return match.group(1) if match else None

def active(binding):
    if not binding or binding['site']!=frappe.local.site or binding['client'] not in clients():return False
    if too_old(binding):return False
    if not frappe.db.get_value('User',binding['user'],'enabled'):return False
    with sso.registry() as db:
        browser=db.execute('SELECT user,revoked FROM browsers WHERE id=?',(binding['browser'],)).fetchone()
        revoked=db.execute('SELECT 1 FROM revoked_oidc WHERE sid=?',(binding['oidc_sid'],)).fetchone()
    return bool(browser and browser['user']==binding['user'] and not browser['revoked'] and not revoked)

def made_by_us(client):
    """An OAuth client our code made (portal/native_app.py marks it with its software_id), whatever the site config
    says. When it cannot be read, the answer is yes: the PKCE rule below fails closed."""
    from . import native_app
    try:
        return frappe.db.get_value('OAuth Client',client,'software_id')==native_app.SOFTWARE_ID
    except Exception:  # noqa: BLE001 - fail closed
        return True

def code_created(doc,method=None):
    listed=doc.client in clients()
    # PKCE S256 for every app client of ours: those the site config lists and those our code made (P141 review), so
    # a change of the site config cannot switch the rule off. Frappe 16.60.2 alone does not require PKCE (FRAPPE-32).
    if listed or made_by_us(doc.client):
        if str(doc.code_challenge_method).lower()!='s256' or not doc.code_challenge:
            raise frappe.AuthenticationError('Mobile sign-in requires PKCE S256')
    if not listed:return
    record=sso.current_record()
    if not record or sso.revoked(record) or record['user']!=doc.user:
        raise frappe.AuthenticationError('Authorize the mobile app through a fresh Authentik passkey session')
    # The age counts from the passkey sign-in of the browser session (sessions.created), not from this
    # authorization: with "Skip Authorization" a live browser session would otherwise give the app a fresh age
    # without a passkey. A browser session older than the maximum age gives no code (renew_stale_browser_sign_in
    # sends the person to the passkey first).
    now=int(time.time());signed_in=min(now,int(record['created']))
    if now-signed_in>max_sign_in_days()*DAY:
        frappe.local.response['code']='sign_in_expired'
        raise frappe.AuthenticationError('Sign in again with your passkey, then open the app')
    init_state()
    device=record['device'] if 'device' in record.keys() and record['device'] in sso.DEVICES else None
    with sso.registry() as db:
        db.execute('''INSERT OR REPLACE INTO mobile_codes (hash,site,client,user,browser,oidc_sid,created,signed_in,device)
            VALUES(?,?,?,?,?,?,?,?,?)''',
            (digest(doc.authorization_code),frappe.local.site,doc.client,doc.user,record['browser'],record['oidc_sid'],now,signed_in,device))

def token_binding():
    init_state();form=frappe.form_dict
    with sso.registry() as db:
        if form.get('grant_type')=='authorization_code' and form.get('code'):
            row=db.execute('SELECT * FROM mobile_codes WHERE hash=?',(digest(form['code']),)).fetchone()
            if row and time.time()-row['created']>600:return None
            return row
        if form.get('grant_type')=='refresh_token' and form.get('refresh_token'):
            return db.execute('SELECT * FROM mobile_tokens WHERE refresh_hash=? AND site=?',
                (digest(form['refresh_token']),frappe.local.site)).fetchone()
    return None

def token_created(doc,method=None):
    if doc.client not in clients():return
    binding=token_binding()
    # A code or refresh grant issued to one app can never mint tokens for another.
    if not active(binding) or binding['user']!=doc.user or binding['client']!=doc.client:
        raise frappe.AuthenticationError('Mobile authorization has expired or was signed out; start again')
    now=int(time.time())
    with sso.registry() as db:
        db.execute('''INSERT OR REPLACE INTO mobile_tokens
            (hash,refresh_hash,site,client,user,browser,oidc_sid,created,signed_in,device,last_seen)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
            (digest(doc.access_token),digest(doc.refresh_token) if doc.refresh_token else None,frappe.local.site,
             doc.client,doc.user,binding['browser'],binding['oidc_sid'],now,int(signed_in_at(binding)),
             binding_device(binding),binding_last_seen(binding,now)))

def binding_device(binding):
    """The device a code or token row carries (P172), or None."""
    value=binding['device'] if binding is not None and 'device' in binding.keys() else None
    return value if value in sso.DEVICES else None

def binding_last_seen(binding,now):
    """A refresh keeps the last use of the token it replaces (P172: a second device's idle time is not reset by the
    app refreshing in the background); a first token starts now."""
    keys=binding.keys() if binding is not None else ()
    if 'refresh_hash' in keys and 'last_seen' in keys and binding['last_seen']:
        return int(binding['last_seen'])
    return now

def touch(binding):
    """A tablet's native token was used now (P172: idle time); written at most once a minute."""
    now=int(time.time())
    if 'last_seen' in binding.keys() and binding['last_seen'] and now-int(binding['last_seen'])<sso.TOUCH_EVERY:return
    with sso.registry() as db:
        db.execute('UPDATE mobile_tokens SET last_seen=? WHERE hash=? AND site=?',(now,binding['hash'],binding['site']))

def end_tokens(user,devices=None):
    """Revoke this person's native tokens on this site: all, or those on `devices` (P172). Answers how many."""
    if not clients():return 0
    init_state();ended=0
    for token in frappe.get_all('OAuth Bearer Token',filters={'client':['in',sorted(clients())],'status':'Active',
                                                             'user':user},pluck='name'):
        with sso.registry() as db:
            binding=db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',(digest(token),frappe.local.site)).fetchone()
        if devices is None or (binding is not None and binding_device(binding) in devices):
            frappe.db.set_value('OAuth Bearer Token',token,'status','Revoked',update_modified=False);ended+=1
    return ended

def end_other_tokens(user,keep_device):
    """Revoke this person's native tokens on this site that are not on `keep_device` (P183, the kill switch): a
    token on another device, with no device, or with no binding at all. Answers how many."""
    if not clients():return 0
    init_state();ended=0
    for token in frappe.get_all('OAuth Bearer Token',filters={'client':['in',sorted(clients())],'status':'Active',
                                                             'user':user},pluck='name'):
        with sso.registry() as db:
            binding=db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',(digest(token),frappe.local.site)).fetchone()
        if binding is None or binding_device(binding)!=keep_device:
            frappe.db.set_value('OAuth Bearer Token',token,'status','Revoked',update_modified=False);ended+=1
    return ended

def refuse_expired_refresh():
    """before_request, on the token endpoint only: a refresh of a native sign-in older than the maximum age is refused
    with the code `sign_in_expired` (401), and its token pair is revoked and committed before the refusal, so the
    revocation stays although the request fails. Other grants and other OAuth clients are not touched."""
    if method_path(frappe.request.path)!=TOKEN_METHOD or frappe.request.method!='POST':return
    form=frappe.form_dict
    if form.get('grant_type')!='refresh_token' or not form.get('refresh_token') or not clients():return
    init_state()
    with sso.registry() as db:
        row=db.execute('SELECT * FROM mobile_tokens WHERE refresh_hash=? AND site=?',
            (digest(form['refresh_token']),frappe.local.site)).fetchone()
    if not row or row['client'] not in clients() or not too_old(row):return
    frappe.db.set_value('OAuth Bearer Token',{'refresh_token':form['refresh_token'],'client':row['client']},
                        'status','Revoked',update_modified=False)
    frappe.db.commit()
    frappe.local.response['code']='sign_in_expired'
    raise frappe.AuthenticationError(f'This sign-in on the phone is older than {max_sign_in_days()} days. Sign in again.')

def renew_stale_browser_sign_in():
    """before_request, on the authorize endpoint for an approved native client only: when the browser's own
    sign-in is older than the maximum age, it is ended here (on this site only, as sso.before_request does for a
    revoked one) and the same address is opened again, so Frappe sends the person to sign-in, where authentik asks
    for the passkey (max_age 600). The app then gets a code counted from that new passkey sign-in."""
    if method_path(frappe.request.path)!=AUTHORIZE_METHOD or frappe.request.method!='GET':return
    if frappe.session.user in ('Guest',''):return
    if str(frappe.form_dict.get('client_id') or '') not in clients():return
    record=sso.current_record()
    if not record or time.time()-int(record['created'])<=max_sign_in_days()*DAY:return
    frappe.flags.cloud_local_clear=True
    frappe.local.login_manager.logout()
    frappe.db.commit()
    sso.redirect(frappe.request.url)

def checked_token():
    if not clients():raise frappe.AuthenticationError('Native mobile access is not enabled')
    header=frappe.get_request_header('Authorization','').split()
    if len(header)!=2 or header[0].lower()!='bearer' or len(header[1])>4096:
        raise frappe.AuthenticationError('A native mobile token is required')
    # Called after native validate_oauth in the auth hook/whitelisted endpoint.
    if frappe.session.user in ('Guest',''):
        raise frappe.AuthenticationError('Invalid native token')
    token=frappe.db.get_value('OAuth Bearer Token',header[1],['user','client','status','expiration_time'],as_dict=True)
    if not token or token.client not in clients() or token.status!='Active' or token.user!=frappe.session.user:
        raise frappe.AuthenticationError('Invalid native mobile token')
    from frappe.utils import get_datetime, now_datetime
    if not token.expiration_time or get_datetime(token.expiration_time)<=now_datetime():
        raise frappe.AuthenticationError('Native mobile token expired')
    init_state()
    with sso.registry() as db:
        binding=db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',
            (digest(header[1]),frappe.local.site)).fetchone()
    if not active(binding) or binding['user']!=frappe.session.user or binding['client']!=token.client:
        raise frappe.AuthenticationError('The originating SSO session has ended')
    return binding

def validate():
    if not clients():return
    header=frappe.get_request_header('Authorization','').split()
    if len(header)!=2 or header[0].lower()!='bearer':return
    # Do not change other OAuth clients. Only approved native apps get the session-bound checks.
    owner=frappe.db.get_value('OAuth Bearer Token',header[1],'client')
    if owner in clients():
        # The retired Suite role guard was re-applied here; Suite is gone and the
        # remaining before_request hooks are host / browser-navigation checks only.
        # P172: the checked binding is kept for this request, so the device rules read the token's device from it.
        frappe.local.cloud_native_binding=checked_token()

def token_binding_now():
    """The checked native-app binding of this request (validate), or None for any other request."""
    return getattr(frappe.local,'cloud_native_binding',None)

@frappe.whitelist(methods=['GET','POST'])
def check_access():
    checked_token()
    return {'authorized':True}

def cleanup():
    """Also revoke native refresh grants for known ended SSO bindings."""
    if not clients():return
    init_state()
    for token in frappe.get_all('OAuth Bearer Token',filters={'client':['in',sorted(clients())],'status':'Active'},pluck='name'):
        with sso.registry() as db:
            binding=db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',
                (digest(token),frappe.local.site)).fetchone()
        if binding and not active(binding):
            frappe.db.set_value('OAuth Bearer Token',token,'status','Revoked',update_modified=False)
