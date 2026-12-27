"""Native-app OAuth binding (our phone apps) to the existing approved passkey browser session.

Traefik's native-client route is forward-authenticated here; a Bearer header alone
never grants access. Frappe still validates token expiry/scopes/user and resource
permissions. Store only token/code digests in the private session registry.

Approved native clients (site config): the list `cloud_native_mobile_clients`, plus our native app's own client
`cloud_native_app.client_id` (native_app.py, P134); master switch `cloud_native_mobile_enabled`. Any other OAuth client is ignored here. The switch was called
`cloud_raven_mobile_enabled` while Raven's phone app was the first client (Raven was removed in P108): that
name is still read when the new one is absent, so a site keeps working until its config is renamed.

A native sign-in ends at the latest when it is older than the maximum age (P134; owner, 1 December 2026): counted
from the sign-in itself, not from the last refresh, set by the owner in "Native Sign-in Settings" (System
Manager only; 30 days by default, 1 to 90). Past it, a refresh is refused with the code `sign_in_expired` and that
token pair is revoked at once; the minutely cleanup revokes every other token of that sign-in; the person
signs in again. Sign-out and a disabled account end it earlier, as before.

Renewal grace and reuse (RT-1; owner, question 18 on #225; the MD's rule "automatic, no human retry"). Frappe 16
keeps a refresh token usable after it was renewed (it never revokes the old pair), so the rule is ours
(`guard_refresh` before the token endpoint, `token_created` after it): a refresh token is used once. When the answer
to a renewal is lost (a tunnel, no signal), the phone sends the old refresh token again by itself: it gets a fresh
pair and the pair the lost answer carried is revoked (`refresh_grace`), as long as that pair was never used (neither
its access token nor its refresh token) and its access token's lifetime has not passed. Any other reuse (after the
newer pair was used, after that lifetime, or of a pair revoked this way) is taken as a copied token: every pair of
that native sign-in (the same browser sign-in and app client) is revoked and the answer is `refresh_reused` (401);
the person signs in again. A sign-in that ended (sign-out, disabled account, ended sessions, a
phone whose tokens were revoked) never gets the grace (`sign_in_ended`, revoked too). An app client no longer
approved is refused `client_revoked` without revoking anything (a configuration mistake must not sign out every
phone), unless its OAuth Client record is gone. Two renewals racing never leave two live pairs: a renewal that
counted as the first use fails at its insert when a grace was given meanwhile, and a grace's insert revokes every
other pair the same old token gave.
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

def _whole(value,low,high,what,unit):
    if isinstance(value,bool) or isinstance(value,float) and not value.is_integer():
        raise ValueError(f'{what} is a whole number of {unit}.')
    try:number=int(str(value).strip()) if not isinstance(value,(int,float)) else int(value)
    except (TypeError,ValueError):raise ValueError(f'{what} is a whole number of {unit}.')
    if not low<=number<=high:
        raise ValueError(f'{what} must be {low} to {high} {unit}.')
    return number

def checked_days(value):
    """The maximum age of a native sign-in in whole days, 1 to 90; anything else is refused (ValueError)."""
    return _whole(value,SIGN_IN_DAYS_MIN,SIGN_IN_DAYS_MAX,'The maximum age of a phone sign-in','days')

def _setting(field,default,check):
    """An owner's setting, read on every check, so a change applies to the sign-ins that exist. Before the settings
    are saved (or if a stored value is somehow out of range) the default applies; a setting never stops sign-in."""
    try:value=frappe.get_cached_doc(SIGN_IN_SETTINGS).get(field)
    except Exception:  # noqa: BLE001 - the record type may not exist before the migrate
        return default
    if not value:return default
    try:return check(value)
    except ValueError as error:
        frappe.log_error(f'{SIGN_IN_SETTINGS} ignored: {error}',SIGN_IN_SETTINGS)
        return default

def max_sign_in_days():
    return _setting('max_sign_in_days',SIGN_IN_DAYS_DEFAULT,checked_days)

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
        # RT-1: the pair this one renewed, when its refresh token was first used, when its access token was first
        # used, and `reuses` (1: a grace was given for it; 2: it may never be renewed again).
        # P198: `out_at`: when this app sign-in ended (phone_signout.claim); no pair of it is live after that.
        for column in ('parent TEXT','replaced INTEGER','used INTEGER','reuses INTEGER','out_at INTEGER'):
            add_column(db,'mobile_tokens',column)
        add_column(db,'mobile_tokens','by_phone INTEGER')   # P198: 1: the token was fetched by a program that says it is on a phone
        db.execute('CREATE INDEX IF NOT EXISTS mobile_parent ON mobile_tokens(parent)')
        db.execute('CREATE INDEX IF NOT EXISTS mobile_sign_in ON mobile_tokens(browser,oidc_sid)')

def add_column(db,table,column):
    """ALTER TABLE ... ADD COLUMN, once: a column another worker added a moment earlier is not an error."""
    try:db.execute(f'ALTER TABLE {table} ADD COLUMN {column}')
    except sqlite3.OperationalError as error:
        if 'duplicate column name' not in str(error).lower():raise

def method_path(path):
    """The method an /api/ path calls, for every form Frappe 16 accepts (`/api/method/x`, `/api/v1/method/x`,
    `/api/v2/method/x`, a trailing slash, v1 with anything after it), or None."""
    return sso.method_of(path)

def active(binding):
    if not binding or binding['site']!=frappe.local.site or binding['client'] not in clients():return False
    if 'out_at' in binding.keys() and binding['out_at']:return False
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
    now=int(time.time());hash_=digest(doc.access_token)
    renewed='refresh_hash' in binding.keys()  # a renewal: the binding is the old pair's row
    note=getattr(frappe.local,'cloud_renewal',None) or 'first'
    others=set()
    from . import browser_block
    by_app=browser_block.by_an_app()
    with sso.registry() as db:  # one transaction: the race check, the other pairs and the insert
        # IMMEDIATE: the write lock first, so no grace can be given between the check and the insert.
        db.execute('BEGIN IMMEDIATE')
        # P198: signed out while this renewal ran: its pair would outlive the sign-out.
        if renewed and db.execute('SELECT out_at FROM mobile_tokens WHERE hash=?',(binding['hash'],)).fetchone()['out_at']:
            frappe.local.response['code']='sign_in_ended'
            raise frappe.AuthenticationError('This sign-in on the phone has ended. Sign in again.')
        if renewed and note=='first' and db.execute('SELECT reuses FROM mobile_tokens WHERE hash=?',
                                                      (binding['hash'],)).fetchone()['reuses']:
            # A grace was given for this old token while this renewal ran: its pair must not exist beside the
            # grace's (Frappe's insert is rolled back with this error). The app ignores `refresh_raced` when its
            # other request holds the new pair.
            frappe.local.response['code']='refresh_raced'
            raise frappe.AuthenticationError('This sign-in was renewed meanwhile by another request.')
        if renewed and note=='grace':  # the pairs the lost answers carried: never renewed, revoked below
            others={r['hash'] for r in db.execute('SELECT hash FROM mobile_tokens WHERE parent=?',(binding['hash'],))}
            db.execute('UPDATE mobile_tokens SET replaced=COALESCE(replaced,?),reuses=2 WHERE parent=?',
                       (now,binding['hash']))
        db.execute('''INSERT OR REPLACE INTO mobile_tokens
            (hash,refresh_hash,site,client,user,browser,oidc_sid,created,signed_in,device,last_seen,parent)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
            (hash_,digest(doc.refresh_token) if doc.refresh_token else None,frappe.local.site,
             doc.client,doc.user,binding['browser'],binding['oidc_sid'],now,int(signed_in_at(binding)),
             binding_device(binding),binding_last_seen(binding,now),binding['hash'] if renewed else None))
        db.execute('UPDATE mobile_tokens SET by_phone=? WHERE hash=?',(int(by_app),hash_))
    if others:
        _revoke(doc.user,doc.client,others)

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
    """A native token was used now (P172: a tablet's idle time; P311: the key phone's app opened, for the
    send-only token's `send_key_idle_days`); written at most once a minute."""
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
    if sso.method_run(frappe.request.path)!=TOKEN_METHOD or frappe.request.method!='POST':return
    form=frappe.form_dict
    if form.get('grant_type')!='refresh_token' or not form.get('refresh_token') or not clients():return
    init_state()
    with sso.registry() as db:
        row=db.execute('SELECT * FROM mobile_tokens WHERE refresh_hash=? AND site=?',
            (digest(form['refresh_token']),frappe.local.site)).fetchone()
    if not row or row['client'] not in clients() or not too_old(row):return
    from . import phone_signout
    phone_signout.safely(phone_signout.ended,row)
    frappe.db.set_value('OAuth Bearer Token',{'refresh_token':form['refresh_token'],'client':row['client']},
                        'status','Revoked',update_modified=False)
    frappe.db.commit()
    frappe.local.response['code']='sign_in_expired'
    raise frappe.AuthenticationError(f'This sign-in on the phone is older than {max_sign_in_days()} days. Sign in again.')

def _revoke(user,client,hashes):
    """Revoke the OAuth pairs of this person and app client whose access token's digest is in `hashes` (the registry
    keeps digests only). Answers how many."""
    ended=0
    for token in frappe.get_all('OAuth Bearer Token',filters={'client':client,'status':'Active','user':user},
                                pluck='name'):
        if digest(token) in hashes:
            frappe.db.set_value('OAuth Bearer Token',token,'status','Revoked',update_modified=False);ended+=1
    return ended

def revoke_sign_in(row):
    """Every pair of the native sign-in `row` belongs to (the same browser sign-in and app client; RT-1), marked so
    none of them is renewed again. Answers how many pairs were revoked."""
    with sso.registry() as db:
        where='site=? AND client=? AND user=? AND browser=? AND oidc_sid=?'
        keys=(row['site'],row['client'],row['user'],row['browser'],row['oidc_sid'])
        db.execute(f'UPDATE mobile_tokens SET replaced=COALESCE(replaced,?),reuses=2 WHERE {where}',
                   (int(time.time()),)+keys)
        hashes={r['hash'] for r in db.execute(f'SELECT hash FROM mobile_tokens WHERE {where}',keys)}
    return _revoke(row['user'],row['client'],hashes|{row['hash']})

def end_sign_in(row):
    """Every pair of the native sign-in is revoked, and it was the phone's sign-out (P198)."""
    from . import phone_signout
    phone_signout.safely(phone_signout.ended,row)
    revoke_sign_in(row)

def _refuse_refresh(row,code,message,revoke=True):
    """Refuse with the code; with `revoke`, every pair of the sign-in first, committed (the refusal rolls the
    request back)."""
    if revoke:
        end_sign_in(row)
        frappe.db.commit()
    trace_as(row,code)
    frappe.local.response['code']=code
    raise frappe.AuthenticationError(message)

def trace_as(row,code=None):
    """For the admin's trace (TR-1): the token endpoint is called without a signed-in person; this request is the
    person's of this registry row."""
    frappe.local.cloud_trace={'user':row['user'],'device':binding_device(row),'code':code}

def mark_used(binding):
    """RT-1: the pair's access token was used (once per pair: a later use changes nothing)."""
    if 'used' in binding.keys() and binding['used']:return
    with sso.registry() as db:
        db.execute('UPDATE mobile_tokens SET used=? WHERE hash=? AND used IS NULL',(int(time.time()),binding['hash']))

REUSED='refresh_reused'
REUSED_MESSAGE='For safety this sign-in on the phone has been ended. Sign in again.'
LIFETIME_DEFAULT=3600  # Frappe's access token lifetime when the token row does not say

def guard_refresh():
    """before_request, on the token endpoint only (RT-1, see the module docstring): a refresh token of our app clients
    is used once; sent again, it gets the grace while the pair it gave was never used, or the whole sign-in is
    revoked. Runs after `refuse_expired_refresh`. The first use is claimed in the registry by one atomic UPDATE, so
    two requests with the same token can never both count as the first. Notes `first` or `grace` for
    `token_created`."""
    if sso.method_run(frappe.request.path)!=TOKEN_METHOD or frappe.request.method!='POST':return
    form=frappe.form_dict
    if form.get('grant_type')!='refresh_token' or not form.get('refresh_token'):return
    init_state();now=int(time.time())
    with sso.registry() as db:
        row=db.execute('SELECT * FROM mobile_tokens WHERE refresh_hash=? AND site=?',
            (digest(form['refresh_token']),frappe.local.site)).fetchone()
        if not row:return  # not a token of our app clients: Frappe alone decides, as before
        approved=row['client'] in clients()
        first=approved and db.execute('UPDATE mobile_tokens SET replaced=? WHERE hash=? AND replaced IS NULL',
                                      (now,row['hash'])).rowcount==1
    if not approved:
        # A configuration change (the client left the list, native sign-in switched off) only refuses: switched back,
        # the phones go on. A client record that is gone ends its sign-ins.
        _refuse_refresh(row,'client_revoked','This app is not allowed to sign in now. Try again later.',
                        revoke=not frappe.db.exists('OAuth Client',row['client']))
    if row['reuses']==2:  # revoked by a grace or with its sign-in: sent again, it can only be a copy
        _refuse_refresh(row,REUSED,REUSED_MESSAGE)
    pair=frappe.db.get_value('OAuth Bearer Token',{'refresh_token':form['refresh_token'],'client':row['client']},
                             ['status','expires_in'],as_dict=True)
    if not pair or pair.status!='Active' or not active(row):
        _refuse_refresh(row,'sign_in_ended','This sign-in on the phone has ended. Sign in again.')
    if first:
        frappe.local.cloud_renewal='first'
        return trace_as(row,'refresh_ok')
    lifetime=int(pair.expires_in or LIFETIME_DEFAULT)
    with sso.registry() as db:
        db.execute('BEGIN IMMEDIATE')  # the check and the mark at once, against token_created's insert
        row=db.execute('SELECT * FROM mobile_tokens WHERE hash=?',(row['hash'],)).fetchone()  # as claimed now
        given=db.execute('SELECT used,replaced FROM mobile_tokens WHERE parent=? AND (reuses IS NULL OR reuses<2)',
                         (row['hash'],)).fetchall()
        # The grace: while no pair this token gave was used (the phone that got one would use it, never this
        # token again) and within that pair's access token lifetime.
        grace=(row['reuses']!=2 and now-int(row['replaced'])<=lifetime
               and not any(g['used'] or g['replaced'] for g in given))
        if grace:
            db.execute('UPDATE mobile_tokens SET reuses=1 WHERE hash=? AND (reuses IS NULL OR reuses=1)',
                       (row['hash'],))
    if not grace:
        _refuse_refresh(row,REUSED,REUSED_MESSAGE)
    frappe.local.cloud_renewal='grace'
    trace_as(row,'refresh_grace')

def renew_stale_browser_sign_in():
    """before_request, on the authorize endpoint for an approved native client only: when the browser's own
    sign-in is older than the maximum age, it is ended here (on this site only, as sso.before_request does for a
    revoked one) and the same address is opened again, so Frappe sends the person to sign-in, where authentik asks
    for the passkey (max_age 600). The app then gets a code counted from that new passkey sign-in."""
    if sso.method_run(frappe.request.path)!=AUTHORIZE_METHOD or frappe.request.method!='GET':return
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
    # RT-1, first, keyed on the token string only: Frappe's validate_oauth signs nobody in for a Revoked bearer
    # (validate_bearer_token), so this request is a Guest's when it reaches the auth hook. A pair a grace revoked (or
    # of a sign-in ended for a copied token) used again: whoever holds the other pairs of this sign-in may be a copy,
    # so all of them end now, whatever Frappe's status says.
    init_state()
    with sso.registry() as db:
        binding=db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',
            (digest(header[1]),frappe.local.site)).fetchone()
    if binding is not None and binding['reuses']==2 and binding['client'] in clients():
        end_sign_in(binding)
        frappe.db.commit()
        frappe.local.response['code']=REUSED
        raise frappe.AuthenticationError(REUSED_MESSAGE)
    # Called after native validate_oauth in the auth hook/whitelisted endpoint.
    if frappe.session.user in ('Guest',''):
        raise frappe.AuthenticationError('Invalid native token')
    token=frappe.db.get_value('OAuth Bearer Token',header[1],['user','client','status','expiration_time'],as_dict=True)
    if not token or token.client not in clients() or token.status!='Active' or token.user!=frappe.session.user:
        raise frappe.AuthenticationError('Invalid native mobile token')
    from frappe.utils import get_datetime, now_datetime
    if not token.expiration_time or get_datetime(token.expiration_time)<=now_datetime():
        raise frappe.AuthenticationError('Native mobile token expired')
    if not active(binding) or binding['user']!=frappe.session.user or binding['client']!=token.client:
        raise frappe.AuthenticationError('The originating SSO session has ended')
    mark_used(binding)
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
    from . import phone_signout
    init_state()
    for token in frappe.get_all('OAuth Bearer Token',filters={'client':['in',sorted(clients())],'status':'Active'},pluck='name'):
        with sso.registry() as db:
            binding=db.execute('SELECT * FROM mobile_tokens WHERE hash=? AND site=?',
                (digest(token),frappe.local.site)).fetchone()
        if binding and not active(binding):
            phone_signout.safely(phone_signout.ended,binding)  # P198: before this token's own end, which it counts
            frappe.db.set_value('OAuth Bearer Token',token,'status','Revoked',update_modified=False)
