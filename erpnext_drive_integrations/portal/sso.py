"""SSO session enforcement; extends Frappe hooks without editing framework code."""
import hashlib
import re
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import urlencode, urlsplit, parse_qsl, urlunsplit

import frappe
import jwt
from frappe.utils.oauth import get_oauth2_authorize_url, get_oauth2_flow, get_oauth_keys, get_oauth2_providers, get_redirect_uri, login_oauth_user, consume_oauth_state, create_oauth_state

BROWSER_COOKIE = "__Secure-cloud_browser"
PENDING_COOKIE = "cloud_logout_pending"
STATE_PATH = "/var/lib/cloud-integration/sessions.sqlite3"
FINISH = "https://erp.example.com/api/method/erpnext_drive_integrations.portal.sso.finish_logout"
SSO = "https://sso.example.com"
# Every logout ends on the company website. Rendered from the private profile
# (landing_url; default https://www.<domain>/). Apps reach it through the ERP's
# /login?logged_out=1 handler, so this is the only place that names it.
LANDING = "https://www.example.com/"
# A sign-in started from the ERP must be recent, but one passkey prompt is enough:
# authentik may reuse a login from the last FRESH_WINDOW seconds.
FRESH_WINDOW = 600
START = "/api/method/erpnext_drive_integrations.portal.sso.start_signin"
AGAIN_COOKIE = "cloud_signin_again"      # the sign-in was started once more by itself: not twice within a minute
BY_NAME_COOKIE = "cloud_signin_by_name"  # an outside reader signed in with this browser; it names nobody
EVENT = "http://schemas.openid.net/event/backchannel-logout"
# P284: the ERP's own OAuth authorize (Frappe), the only address `/login` sends straight on to the sign-in service,
# and only for the phone app's client (portal/native_app.py, `cloud_native_app`).
OAUTH_AUTHORIZE_PATH = "/api/method/frappe.integrations.oauth2.authorize"
SIGNIN_USERNAME_MAX = 150  # authentik's own limit for a username
# P49: the one claim that says "approved for the workspace". The sign-in provider's scope mapping must send
# exactly this name (integrations/authentik/configuration.json, tested). A deployment whose provider sends
# another name sets it in site config as cloud_approved_claim.
APPROVED_CLAIM = "cloud_approved"


def approved_claim():
    name = frappe.conf.get("cloud_approved_claim") or APPROVED_CLAIM
    if not (isinstance(name, str) and name.replace("_", "").isalnum() and name[0].isalpha()):
        raise frappe.AuthenticationError("Invalid approval claim setting")
    return name


def is_approved(claims):
    """Only a literal true counts; a missing, misspelled or string claim refuses the sign-in."""
    return claims.get(approved_claim()) is True


def enabled():
    return bool(frappe.conf.get("cloud_sso_enforced"))


def host_only_cookie():
    """Keep a test or separately hosted portal's cookie on its own hostname."""
    return bool(frappe.conf.get("cloud_cookie_host_only"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextmanager
def registry():
    db = sqlite3.connect(STATE_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_state():
    with registry() as db:
        db.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS browsers (id TEXT PRIMARY KEY, user TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (site TEXT NOT NULL, hash TEXT NOT NULL, browser TEXT NOT NULL, oidc_sid TEXT NOT NULL, user TEXT NOT NULL, created INTEGER NOT NULL, PRIMARY KEY(site, hash));
        CREATE INDEX IF NOT EXISTS session_oidc ON sessions(oidc_sid);
        CREATE TABLE IF NOT EXISTS revoked_oidc (sid TEXT PRIMARY KEY, created INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS logout_events (jti TEXT PRIMARY KEY, created INTEGER NOT NULL);
        ''')
        # P141 review: the sign-in service's subject (`sub`) of each session, so a right bound to a person's sign-in
        # identity (the owner, custom_hr access.is_owner) cannot be taken by renaming or recreating an ERP account.
        # P172: the device the sign-in service says the session is on (`unformat_device`), and a second device's last
        # use and address (idle time, hard cap, the network rule).
        for column in ('sub TEXT', 'device TEXT', 'last_seen INTEGER', 'last_address TEXT', 'apple_group INTEGER',
                       'auth_time INTEGER', 'amr TEXT', 'login TEXT', 'login_at INTEGER', 'idp TEXT', 'way TEXT', 'gate INTEGER',
                       'client TEXT',      # P347: which of our Windows clients it proved to be (support_help.devices)
                       'kind TEXT',        # the kind of device the browser said it ran on (browser_block.report)
                       'passkey TEXT', 'asked INTEGER',      # P236: which passkey, and when Guest asked for this sign-in (guest_signin)
                       'bound TEXT',       # P415: the hash of an outside reader's browser key (outside_access/browser_key.py)
                       'signin_name TEXT', 'acting INTEGER'):      # same_person.py; acting: 0, or empty when the claim did not come
            add_column(db, 'sessions', column)
        # P172 (one computer session per person): why a browser was ended (ENDED_BY_NEWER_SIGNIN), so the computer it
        # was on can say so on its sign-in page.
        add_column(db, 'browsers', 'ended TEXT')
        add_column(db, 'browsers', 'ended_at INTEGER')   # when: a sign-in there must be newer (fresh passkey)
        # P172: the key phone's last heartbeat (the network rule): where the server saw it, and what it said.
        db.execute('''CREATE TABLE IF NOT EXISTS phone_beats (site TEXT NOT NULL, user TEXT NOT NULL,
            address TEXT NOT NULL, network TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(site, user))''')


def add_column(db, table, column):
    """ALTER TABLE ... ADD COLUMN once, at migrate and deploy; a busy registry is retried, not fatal, and a column
    another worker added a moment earlier is not an error."""
    for attempt in range(5):
        try:
            db.execute(f'ALTER TABLE {table} ADD COLUMN {column}')
            return
        except sqlite3.OperationalError as error:
            text = str(error).lower()
            if 'duplicate column name' in text:
                return
            if 'database is locked' not in text or attempt == 4:
                raise
            time.sleep(0.2 * (attempt + 1))


def cookie(name, value, *, httponly=True, max_age=None):
    pending = frappe.flags.get("cloud_cookies") or []
    pending.append((name, value, httponly, max_age))
    frappe.flags.cloud_cookies = pending


def browser_id():
    raw = frappe.request.cookies.get(BROWSER_COOKIE, "")
    return digest(raw) if len(raw) == 64 else None


def test_identity_origin():
    if frappe.conf.get("cloud_test_copy") is not True:
        return None
    origin = frappe.conf.get("cloud_test_identity_origin")
    if not origin:
        return None
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname
            or parsed.path or parsed.query or parsed.fragment):
        raise frappe.AuthenticationError("Invalid test SSO origin")
    return origin


def issuer():
    value = frappe.conf.get("cloud_oidc_issuer")
    origin = test_identity_origin() or SSO
    if not value or not value.startswith(origin + "/application/o/"):
        raise frappe.AuthenticationError("SSO issuer configuration is missing")
    return value


def decode_token(token, *, logout=False):
    expected_issuer = issuer()
    client_id = get_oauth_keys("authentik")["client_id"]
    # The trusted issuer and key endpoint are configured, never taken from a token.
    key = jwt.PyJWKClient(expected_issuer + "jwks/", timeout=10).get_signing_key_from_jwt(token).key
    options = {"require": ["iss", "aud", "iat"] + (["jti", "events"] if logout else ["exp", "sub", "sid"])}
    claims = jwt.decode(token, key, algorithms=["RS256", "ES256"], audience=client_id, issuer=expected_issuer, options=options, leeway=15)
    if logout:
        if EVENT not in claims.get("events", {}) or "nonce" in claims or not claims.get("sid"):
            raise frappe.AuthenticationError("Invalid logout event")
        if abs(time.time() - claims["iat"]) > 300:
            raise frappe.AuthenticationError("Expired logout event")
    return claims


@frappe.whitelist(allow_guest=True, methods=["GET"])
def callback(code, state):
    if not enabled():
        from frappe.integrations.oauth2_logins import custom
        return custom(code, state)
    if not is_callback(frappe.request.path):
        raise frappe.AuthenticationError("Only Authentik sign-in is permitted")
    redirect_to = consume_oauth_state(state)
    if redirect_to is None:
        # Frappe keeps a started sign-in for 10 minutes; the passkey page may stand open for hours (P198). Once more from the start, with
        # the login that was just made at the sign-in service: nothing of this answer is used.
        if frappe.session.user == "Guest" and not frappe.request.cookies.get(AGAIN_COOKIE):
            cookie(AGAIN_COOKIE, "1", max_age=60)
            guest = frappe.cache.get_value(GUEST_KEY + digest(state))
            redirect(START + "?guest=1" if guest else START)       # Guest was chosen: it stays Guest, and asks for the passkey anew
        raise frappe.AuthenticationError("Your sign-in attempt is invalid or expired")
    flow = get_oauth2_flow("authentik")
    session = flow.get_auth_session(data={"code": code, "redirect_uri": get_redirect_uri("authentik"), "grant_type": "authorization_code"}, decoder=lambda b: json.loads(b.decode()))
    token_data = json.loads(session.access_token_response.text)
    claims = decode_token(token_data["id_token"])
    fresh_key = "cloud:fresh-login:" + digest(state)
    requested_at = frappe.cache.get_value(fresh_key)
    if requested_at is not None:
        frappe.cache.delete_value(fresh_key)
        if int(claims.get("auth_time") or 0) < int(requested_at) - FRESH_WINDOW:
            raise frappe.AuthenticationError("Fresh passkey authentication is required. Start sign-in again.")
    guest_key = GUEST_KEY + digest(state)
    frappe.flags.cloud_guest_asked = frappe.cache.get_value(guest_key)
    frappe.cache.delete_value(guest_key)
    provider = get_oauth2_providers()["authentik"]
    response = session.get(provider["api_endpoint"], params=provider.get("api_endpoint_args"), timeout=10)
    response.raise_for_status()
    info = response.json()
    email = str(info.get("email", "")).lower()
    from . import browser_block, outside_signin, same_person
    # P414: an outside reader is not approved for the workspace; the token says so in a claim of its own.
    if not (is_approved(claims) or outside_signin.claimed(claims)) or not email or info.get("sub") != claims["sub"]:
        raise frappe.AuthenticationError("This identity is not approved")
    same_person.refuse_acting(email, claims)       # an administrator acting as this person: nothing of it is stored
    app = bool(native_app_authorize_target(redirect_to, native_client_id(), frappe.conf.get("host_name")))
    way = browser_block.way(claims, app)
    outside_signin.check(email, claims, way)
    # An outside reader's browser is asked for the laptop's own passkey at once the next time.
    if outside_signin.claimed(claims) and claims[outside_signin.MARK]["place"] == "laptop":       # on a computer of ours nothing of them stays, not even this
        cookie(BY_NAME_COOKIE, "1", max_age=90 * 86400)
    elif frappe.request.cookies.get(BY_NAME_COOKIE):
        cookie(BY_NAME_COOKIE, "", max_age=0)
    bid = browser_id()
    if bid:
        with registry() as db:
            old = db.execute("SELECT user,revoked FROM browsers WHERE id=?", (bid,)).fetchone()
        if old and old["revoked"] and ended_at(bid) is not None:
            # P172: this computer was signed out because the person signed in on another one, or (P198) because the
            # person's phone was signed out. Its next sign-in must
            # be a fresh passkey (never the sign-in service's older login on this computer, one click away); then it
            # starts a new browser id.
            require_signin_after_end(bid, claims, redirect_to)
            frappe.flags.cloud_reset_local_browser = True
        else:
            if old and old["revoked"] and host_only_cookie():
                # The ERP logout endpoint cannot clear a cookie on a different
                # hostname. Only a freshly verified OIDC callback may replace it.
                frappe.flags.cloud_reset_local_browser = True
            elif old and (old["revoked"] or old["user"] != email):
                redirect(FINISH)
    ensure_app_user(email, info, claims)
    if outside_signin.claimed(claims):      # P415: only the one browser of their laptop, or a proven computer of ours; nobody is signed in before it has signed
        from erpnext_drive_integrations.outside_access import browser_key
        browser_key.hold(email, info, claims, way)
    # P198: in an ordinary browser nobody is let in, when that is switched on.
    if browser_block.refuses(way, email):
        browser_block.hold(email, info, claims, redirect_to)   # the page that asks for the proof; nobody is signed in
    complete_signin(email, info, claims, redirect_to, way, app)


def complete_signin(email, info, claims, redirect_to, way, app=False):
    """The session of a verified and approved sign-in: from `callback`, or once our Windows client has proven itself."""
    frappe.flags.cloud_oidc_claims = claims
    frappe.flags.cloud_signin_way = way
    # P172: the phone app's own sign-in (it comes back to the business system's OAuth authorize for the app's client)
    # is never counted as a computer, whatever device claim it carries.
    frappe.flags.cloud_app_signin = app
    login_oauth_user(info, provider="authentik", state=create_oauth_state(redirect_to))
    remember_signin_username(email, info)


def signin_username(info):
    """P284: the person's sign-in username, the verified userinfo's `preferred_username` (authentik sends the
    username there); None when it is missing, empty, too long or not plain printable text."""
    name = info.get("preferred_username") if isinstance(info, dict) else None
    if (isinstance(name, str) and 0 < len(name) <= SIGNIN_USERNAME_MAX and name == name.strip()
            and name.isprintable()):
        return name
    return None


def remember_signin_username(email, info):
    """P284: keep the sign-in username on the person's linked sign-in account (User Social Login, provider
    `authentik`, the same subject). Frappe stores only the subject for this provider, and only once; this runs at
    every verified sign-in, so a renamed sign-in account is followed. The phone app reads it as bootstrap's
    `signin_user` to tell the ERP user and the phone key's sign-in user apart from a different person.

    The callback is a GET, and Frappe commits at the end of a request only for POST, PUT, DELETE and PATCH
    (`frappe.app.sync_database`), so the write is committed here (found by the developer's test of #407). A failure is
    logged and never stops the sign-in: the app reads a missing name as null."""
    name = signin_username(info)
    sub = info.get("sub") if isinstance(info, dict) else None
    if not name or not isinstance(sub, str) or not sub:
        return
    from .signin_name import PROVIDER
    filters = {"parent": email, "parenttype": "User", "provider": PROVIDER, "userid": sub}
    try:
        if frappe.db.get_value("User Social Login", filters, "username") != name:
            frappe.db.set_value("User Social Login", filters, "username", name, update_modified=False)
            frappe.db.commit()
    except Exception:
        frappe.db.rollback()
        frappe.log_error(title="P284: the sign-in username was not kept")


def native_client_id():
    """P284: the phone app's OAuth client ID while native sign-in is on (`cloud_native_mobile_enabled` and a valid
    `cloud_native_app`), else None."""
    if not frappe.conf.get("cloud_native_mobile_enabled"):
        return None
    from .native_app import CONFIG_KEY, ConfigError, read
    try:
        app = read(frappe.conf.get(CONFIG_KEY))
    except ConfigError:
        return None
    return app["client_id"] if app else None


def native_app_authorize_target(target, client_id, host_name):
    """P284: a `/login` `redirect-to` that is the ERP's own OAuth authorize for the phone app's client, as a relative
    address, or None for anything else.

    Frappe's authorize sends a signed-out caller to `/login?redirect-to=<the request's full address>`. Accepted:
    exactly `OAUTH_AUTHORIZE_PATH`, relative or on this site's own https host, no user info or fragment, exactly one
    `client_id` equal to the phone app's and exactly one `response_type=code`. The query is returned unchanged, byte
    for byte, so `state`, `code_challenge` and `redirect_uri` come back to the authorize as the app sent them."""
    if not (isinstance(target, str) and target and isinstance(client_id, str) and client_id):
        return None
    if any(ch in target for ch in "\\\r\n\t ") or not target.isprintable():
        return None
    parts = urlsplit(target)
    if parts.fragment or "@" in parts.netloc:
        return None
    if parts.scheme or parts.netloc:
        own = urlsplit(str(host_name or ""))
        if parts.scheme != "https" or own.scheme != "https" or not own.netloc or parts.netloc != own.netloc:
            return None
    if parts.path != OAUTH_AUTHORIZE_PATH or not parts.query:
        return None
    pairs = parse_qsl(parts.query, keep_blank_values=True)
    if [v for k, v in pairs if k == "client_id"] != [client_id]:
        return None
    if [v for k, v in pairs if k == "response_type"] != ["code"]:
        return None
    return parts.path + "?" + parts.query


def ensure_app_user(email, info, claims):
    """Provision basic Suite access only after a verified, approved OIDC callback."""
    if frappe.conf.get("cloud_combined_site"):
        from .combined import ensure_user
        ensure_user(email, info, claims)
        return
    if frappe.db.exists("User", email):
        if not frappe.db.get_value("User", email, "enabled"):
            raise frappe.AuthenticationError("This account is disabled on this app")
        return
    if (frappe.local.site != "suite.internal"
            or not frappe.conf.get("cloud_sso_auto_provision")
            or not is_approved(claims)
            or info.get("sub") != claims.get("sub")
            or info.get("email_verified") is not True
            or str(info.get("email", "")).lower() != email):
        raise frappe.AuthenticationError("This account is not enabled on this app")
    user = frappe.get_doc({
        "doctype": "User", "email": email,
        "first_name": info.get("given_name") or info.get("name") or email.split("@")[0],
        "enabled": 1, "user_type": "System User", "send_welcome_email": 0,
        "roles": [{"role": "Desk User"}],
    })
    user.insert(ignore_permissions=True)
    # App hooks must not grant extra roles during first-time provisioning.
    frappe.db.delete("Has Role", {"parent": email, "parenttype": "User", "role": ["!=", "Desk User"]})


def on_login(login_manager):
    if enabled() and frappe.request and login_manager.user != "Guest" and not frappe.flags.get("cloud_oidc_claims"):
        raise frappe.AuthenticationError("Sign in through Authentik with your personal passkey")


def on_session_creation(login_manager):
    claims = frappe.flags.get("cloud_oidc_claims")
    if not enabled() or not claims or login_manager.user == "Guest":
        return
    if claims.get(ACTING_CLAIM) is True:        # refused in `callback` already (same_person.refuse_acting)
        raise frappe.AuthenticationError("This identity is not approved")
    if computer_signin(claims):         # P422: made before this person pressed "Sign out" on the phone
        from erpnext_drive_integrations.private_network import phone_signin
        if phone_signin.ended_on_the_phone(login_manager.user, auth_time(claims, int(time.time()))):
            raise frappe.AuthenticationError("Start a new SSO session")
    from . import browser_block
    ended = []
    raw = "" if frappe.flags.get("cloud_reset_local_browser") else frappe.request.cookies.get(BROWSER_COOKIE, "")
    if len(raw) != 64:
        raw = secrets.token_hex(32)
    bid = digest(raw)
    with registry() as db:
        db.execute("INSERT OR IGNORE INTO browsers(id,user,created) VALUES(?,?,?)", (bid, login_manager.user, int(time.time())))
        old = db.execute("SELECT user,revoked FROM browsers WHERE id=?", (bid,)).fetchone()
        if old["revoked"] or old["user"] != login_manager.user:
            raise frappe.AuthenticationError("Start a new SSO session")
        now = int(time.time())
        row = (frappe.local.site, digest(frappe.session.sid), bid, claims["sid"], login_manager.user, now)
        try:
            # P172: the device comes only from the verified ID token's claim; anything but the four names is none.
            # P217 (S10, O5): how the sign-in was made (the verified ID token's `amr`), for the new phone's re-key.
            db.execute("INSERT OR REPLACE INTO sessions(site,hash,browser,oidc_sid,user,created,sub,device,last_seen,"
                       "apple_group,auth_time,amr) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                       row + (str(claims.get("sub") or "") or None, claim_device(claims), now,
                              int(apple_member(claims)), auth_time(claims, now), claim_amr(claims)))
        except sqlite3.OperationalError as error:
            # Before the migrate that adds the columns (init_state): the session without them, as before; such a
            # session proves no sign-in subject (session_subject answers None), so it is never the owner, and no
            # device (session_device answers None), so it is never the key phone.
            if "no column named" not in str(error).lower():
                raise
            db.execute("INSERT OR REPLACE INTO sessions(site,hash,browser,oidc_sid,user,created) VALUES(?,?,?,?,?,?)", row)
        # P198: that this sign-in used a passkey (claim_login), and when by the token itself (never this session's start,
        # as auth_time falls back to); on its own, so a registry before the migrate keeps the rest.
        try:
            db.execute("UPDATE sessions SET login=?, login_at=? WHERE site=? AND hash=?",
                       (claim_login(claims), claim_login_at(claims), *row[:2]))
        except sqlite3.OperationalError as error:
            if "no such column" not in str(error).lower():
                raise
        # P198: the sign-in service's own name of this session, so that exactly this one can be ended there; and how the
        # sign-in was made (browser_block.way).
        try:
            db.execute("UPDATE sessions SET idp=?, way=? WHERE site=? AND hash=?",
                       (claim_session(claims), frappe.flags.get("cloud_signin_way"), *row[:2]))
            if claims.get("unformat_desktop_gate") is True:   # browser_block.DESKTOP_GATE_CLAIM
                db.execute("UPDATE sessions SET gate=1 WHERE site=? AND hash=?", row[:2])
            db.execute("UPDATE sessions SET signin_name=?, acting=? WHERE site=? AND hash=?",   # same_person
                       (signin_username(claims), None if claims.get(ACTING_CLAIM) is None else 0, *row[:2]))
            db.execute("UPDATE sessions SET kind=? WHERE site=? AND hash=?",
                       (browser_block.kind_here(), *row[:2]))
            db.execute("UPDATE sessions SET passkey=?, asked=? WHERE site=? AND hash=?",      # the newest columns last
                       (claim_passkey(claims), frappe.flags.get("cloud_guest_asked"), *row[:2]))
        except sqlite3.OperationalError as error:
            if "no such column" not in str(error).lower():
                raise
        # P172: one second device at a time: a new laptop, desktop, thin client or tablet ends the person's older
        # second-device browsers here (the sign-in service ends its own); the phone's sign-in is never pushed out.
        if claim_device(claims) in SECOND_DEVICES:
            try:
                found = db.execute("SELECT DISTINCT b.id FROM browsers b JOIN sessions s ON s.browser=b.id WHERE s.site=? AND"
                                   " s.user=? AND s.device IN ('tablet','qr') AND b.id!=? AND b.revoked=0",
                                   (frappe.local.site, login_manager.user, bid)).fetchall()
                ended += [r["id"] for r in found]
                db.execute("UPDATE browsers SET revoked=1 WHERE id IN (SELECT browser FROM sessions WHERE site=? AND"
                           " user=? AND device IN ('tablet','qr') AND browser!=?)",
                           (frappe.local.site, login_manager.user, bid))
            except sqlite3.OperationalError as error:  # before the migrate that adds `device`: none to end
                if "no such column" not in str(error).lower():
                    raise
        # P172 (owner, 24 December 2026): one computer session per person; the phone app is not counted.
        if computer_signin(claims):
            ended += end_older_computers(db, login_manager.user, bid)
    if frappe.flags.get("cloud_signin_way") == browser_block.APPLE:       # P198: the owner's list of these sign-ins
        try:
            browser_block.keep_apple(login_manager.user, browser_block.kind_here())
        except Exception:  # noqa: BLE001 - how it was made stands with the session too
            frappe.log_error(title="P198: a sign-in by the Apple exception was not written into the owner's list")
    if ended:       # P198: also what they opened (Drive, mail, chat), by a job: this sign-in does not wait for it
        from . import phone_signout
        phone_signout.safely(phone_signout.end_older, login_manager.user, ended)
    cookie(BROWSER_COOKIE, raw)
    cookie(PENDING_COOKIE, "", httponly=False, max_age=0)
    cookie(ELSEWHERE_COOKIE, "", httponly=False, max_age=0)   # the next sign-in here: the line goes


def current_record():
    if frappe.session.user == "Guest":
        return None
    with registry() as db:
        return db.execute("SELECT s.*, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser WHERE s.site=? AND s.hash=?", (frappe.local.site, digest(frappe.session.sid))).fetchone()


def newest_signin_name(user):
    """The sign-in service's name in the person's newest sign-in that was not ended here, for a call without a session (a
    thin client's ticket), else None."""
    with registry() as db:
        row = db.execute("SELECT s.signin_name FROM sessions s JOIN browsers b ON b.id=s.browser WHERE s.site=? AND s.user=? AND"
                         " b.revoked=0 AND s.signin_name IS NOT NULL ORDER BY s.created DESC, s.rowid DESC LIMIT 1",
                         (frappe.local.site, user)).fetchone()
    return row["signin_name"] if row else None


def session_subject():
    """The sign-in service's subject of this request's session: only for a live session made by a verified sign-in
    (a password session has none), else None."""
    if not enabled():
        return None
    try:
        record = current_record()
    except Exception:  # noqa: BLE001 - no registry: no proof of who signed in
        return None
    if not record or revoked(record) or record["user"] != frappe.session.user or "sub" not in record.keys():
        return None
    return record["sub"] or None


# P172: the sign-in service's claim that says which device a sign-in is on (phone, tablet, qr, apple).
DEVICE_CLAIM = "unformat_device"
DEVICES = ("phone", "tablet", "qr", "apple")
SECOND_DEVICES = ("tablet", "qr")
# P172, one computer session per person (owner, 24 December 2026: "we dont want to keep people signedin in more than
# one sessions, not counting mobile client"). A computer is a browser sign-in without the device claim (a thin client
# or a PC browser, signed in by passkey) or by the phone's QR code (`qr`). The phone (`phone`), a tablet with its own
# key (`tablet`) and an Apple sign-in (`apple`) are not computers, and neither is the phone app's own sign-in.
COMPUTER_DEVICES = (None, "qr")
NOT_COMPUTERS = ("phone", "tablet", "apple")
ENDED_BY_NEWER_SIGNIN = "newer-sign-in"
ENDED_BY_PHONE = "phone-sign-out"      # P198 (portal/phone_signout.py)
ENDED_BY_BLOCK = "browser-block"        # P198 (portal/browser_block.py)
# The computer that was signed out shows the agreed line on its sign-in page until the next sign-in there (screens
# agreed by the owner, 24 December 2026). The mark is a cookie the page may read (no secret in it); the next sign-in
# on that computer clears it. ELSEWHERE_MAX_AGE only bounds how long an unused mark is kept.
ELSEWHERE_COOKIE = "cloud_signed_out_elsewhere"
ELSEWHERE_TEXT = "You signed in on another computer, so you were signed out here."
ELSEWHERE_MAX_AGE = 30 * 86400
# A thin client whose kiosk started again after such an end (its browser is new) opens the Desk with this mark.
ELSEWHERE_PARAM = "signed_out"
ELSEWHERE_VALUE = "other-computer"
THINCLIENT_COOKIE = "cloud_thinclient"   # set by the Desk page on a thin client (www/place_holder.html)


def claim_device(claims):
    """The device the verified ID token names, or None: a missing, misspelled or other value is no device."""
    value = (claims or {}).get(DEVICE_CLAIM)
    return value if isinstance(value, str) and value in DEVICES else None


def computer_signin(claims):
    """P172: whether this verified sign-in is on a computer (COMPUTER_DEVICES) and not the phone app's own."""
    return claim_device(claims) in COMPUTER_DEVICES and not (frappe.flags.get("cloud_app_signin") and not phone_key_only())


PHONE_KEY_SETTING = "phone_key_only"


def phone_key_only():
    """P198 (owner, 27 December 2026): only the phone app's own key proves a phone; a sign-in of the app without it counts as a
    computer. Off by default; a setting that cannot be read is off. browser_block.phones_without_key counts whom it would meet."""
    try:
        from erpnext_drive_integrations.custom_hr import app_settings
        return app_settings.value(PHONE_KEY_SETTING) == "yes"
    except Exception:  # noqa: BLE001
        return False


def end_older_computers(db, user, keep):
    """P172: a newer computer sign-in ends this person's older computer browsers on this site."""
    return end_computers(db, user, keep, ENDED_BY_NEWER_SIGNIN)


APP_CODE_SECONDS = 60   # the app fetches its token the moment the browser hands it the code
PROVEN_COMPUTERS = ("thin-client", "windows-client")   # browser_block.way; the next line: with nothing that says a phone
SEEN_AS_COMPUTERS = ("browser", "app-not-a-phone")


def phones_own(db, rows):
    """Of these app tokens or codes (`mobile_tokens`, `mobile_codes`), those of a phone or tablet, not of a computer. Proof is the
    device the sign-in service names, by the app's own key. Without it: `by_phone`, who fetched the token (the app itself, whatever
    its browser showed), then how its browser signed in. These two rest on the name a program gives itself, which can be faked. A
    code nobody has fetched yet counts, for its minute. With `phone_key_only` on, only the first counts."""
    out, key_only = [], phone_key_only()
    for row in rows:
        keys = row.keys()
        if "device" in keys and row["device"] in ("phone", "tablet"):
            out.append(row)
            continue
        if key_only:
            continue
        seen = db.execute("SELECT * FROM sessions WHERE site=? AND user=? AND browser=?", (row["site"], row["user"], row["browser"])).fetchall()
        ways = {s["way"] for s in seen if "way" in s.keys()}
        if ways & set(PROVEN_COMPUTERS):
            continue
        qr = any("device" in s.keys() and s["device"] == "qr" for s in seen) and "app" not in ways
        if "refresh_hash" not in keys or ("by_phone" in keys and row["by_phone"]) or not (qr or ways & set(SEEN_AS_COMPUTERS)):
            out.append(row)
    return out


def app_browsers(db, user):
    """The browsers of this person on this site that a signed-in phone app hangs on: ending one would sign the app out. Only
    while its token lives (or its code was made a moment ago), and never a computer's browser: a token that was signed out,
    or one made in a computer's own browser, keeps no computer signed in."""
    from . import mobile
    site, there = frappe.local.site, {row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    found = []
    if "mobile_codes" in there:
        found += db.execute("SELECT * FROM mobile_codes WHERE site=? AND user=? AND created>?",
                            (site, user, int(time.time()) - APP_CODE_SECONDS)).fetchall()
    if "mobile_tokens" in there:
        rows = db.execute("SELECT * FROM mobile_tokens WHERE site=? AND user=?", (site, user)).fetchall()
        # a code that was fetched: its token says more
        found = [code for code in found if not any(row["browser"] == code["browser"] and row["created"] >= code["created"] for row in rows)]
        rows = [row for row in rows
                if not ("out_at" in row.keys() and row["out_at"]) and not mobile.too_old(row)]
        live = {digest(token) for token in frappe.get_all("OAuth Bearer Token", filters={"user": user, "status": "Active"},
                                                          pluck="name")} if rows else set()
        found += [row for row in rows if row["hash"] in live]
    return {row["browser"] for row in phones_own(db, found)}


def end_computers(db, user, keep, why):
    """This person's computer browsers on this site end (P172; P198: also at the phone's sign-out). Never ended: the
    browser signing in now (`keep`: another tab of the same browser, or signing in again on it), a browser that holds a
    phone, tablet or Apple session, and a browser a signed-in phone app hangs on (`app_browsers`). Each ended browser is marked with `why`. Before the migrate that adds the device
    column nothing is ended (no session can then be told from the phone's). Answers the browsers ended."""
    site = frappe.local.site
    try:
        rows = db.execute("""SELECT DISTINCT s.browser FROM sessions s JOIN browsers b ON b.id=s.browser
            WHERE s.site=? AND s.user=? AND b.revoked=0 AND s.browser<>? AND (s.device IS NULL OR s.device='qr')""",
                          (site, user, keep or '')).fetchall()
        marks = ",".join("?" * len(NOT_COMPUTERS))
        kept = {row["browser"] for row in db.execute(
            f"SELECT DISTINCT browser FROM sessions WHERE site=? AND user=? AND device IN ({marks})",
            (site, user, *NOT_COMPUTERS)).fetchall()}
    except sqlite3.OperationalError as error:
        if "no such column" not in str(error).lower():
            raise
        return []
    ended = sorted({row["browser"] for row in rows} - kept - app_browsers(db, user))
    for browser in ended:
        try:
            db.execute("UPDATE browsers SET revoked=1, ended=?, ended_at=? WHERE id=?",
                       (why, int(time.time()), browser))
        except sqlite3.OperationalError as error:   # before the migrate that adds `ended`: ended without the line
            if "no such column" not in str(error).lower():
                raise
            db.execute("UPDATE browsers SET revoked=1 WHERE id=?", (browser,))
    return ended


def ended_by_newer_signin(bid):
    """P172: whether this browser was ended because its person signed in on another computer."""
    if not bid:
        return False
    try:
        with registry() as db:
            row = db.execute("SELECT revoked, ended FROM browsers WHERE id=?", (bid,)).fetchone()
    except sqlite3.OperationalError as error:
        if "no such column" not in str(error).lower():
            raise
        return False
    return bool(row and row["revoked"] and row["ended"] == ENDED_BY_NEWER_SIGNIN)


def ended_at(bid):
    """When this browser was ended by a newer sign-in elsewhere (P172) or by the phone's sign-out or the browser block (P198),
    in seconds, or None."""
    try:
        with registry() as db:
            row = db.execute("SELECT ended, ended_at FROM browsers WHERE id=?", (bid,)).fetchone()
    except sqlite3.OperationalError as error:
        if "no such column" not in str(error).lower():
            raise
        return None
    return int(row["ended_at"] or 0) if row and row["ended"] in (ENDED_BY_NEWER_SIGNIN, ENDED_BY_PHONE, ENDED_BY_BLOCK) else None


REASK_KEY = "cloud:p172-reask:"


def require_signin_after_end(bid, claims, redirect_to):
    """P172: a sign-in on a computer that a newer sign-in elsewhere ended must have been made after that end (the
    verified ID token's `auth_time`). An older one (the sign-in service still had this computer's login) is sent back
    to the sign-in service with `prompt=login`, which asks for the passkey once more (authentik 2026.8 re-asks only
    until a new login, so never twice). A second old answer is refused, never sent round again."""
    end = ended_at(bid)
    if end is None:
        return
    try:
        signed_in = int((claims or {}).get("auth_time") or 0)
    except (TypeError, ValueError):
        signed_in = 0
    key = REASK_KEY + digest(bid)
    if signed_in > end:
        frappe.cache.delete_value(key)
        return
    if frappe.cache.get_value(key):
        frappe.cache.delete_value(key)
        raise frappe.AuthenticationError("Fresh passkey authentication is required. Start sign-in again.")
    frappe.cache.set_value(key, 1, expires_in_sec=FRESH_WINDOW)
    url = get_oauth2_authorize_url("authentik", redirect_to or "/place_holder")
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query.pop("max_age", None)
    query["prompt"] = "login"
    redirect(urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)))


def documents_follow(bid):
    """P198: the documents (DMS) keep a session of their own that ends when this cookie changes. A computer that was ended from
    elsewhere gets a new value on the page it lands on, always the same one, so two open tabs do not chase each other. Not
    earlier: the Desk must first leave in its own way (session.js)."""
    with registry() as db:
        row = db.execute("SELECT revoked FROM browsers WHERE id=?", (bid,)).fetchone()
    value = digest("signed-out:" + bid)[:32]
    if row and row["revoked"] and frappe.request.cookies.get("cloud_logout_epoch", "") != value:
        cookie("cloud_logout_epoch", value, httponly=False, max_age=604800)


def signed_out_elsewhere():
    """P172: this browser shows the line on its sign-in page (the mark set now, or already there)."""
    request = getattr(frappe, "request", None)
    cookies = getattr(request, "cookies", None) or {}
    return bool(frappe.flags.get("cloud_signed_out_elsewhere") or cookies.get(ELSEWHERE_COOKIE) == "1")


def note_signed_out_elsewhere():
    """P172: the ended browser keeps its id (its next sign-in must be newer than the end, and then makes a new one,
    instead of the sign-out every other revoked browser goes through) and the mark that shows the line until then."""
    cookie(PENDING_COOKIE, "", httponly=False, max_age=0)
    cookie(ELSEWHERE_COOKIE, "1", httponly=False, max_age=ELSEWHERE_MAX_AGE)
    frappe.flags.cloud_signed_out_elsewhere = True


def desk_page():
    """The Desk, where a sign-in comes back to; a thin client keeps its mark, or the Desk takes it for an ordinary PC.
    `thinclient=0` in the address wins over the cookie and goes on to the Desk, which takes the mark off: so it can be asked for while nobody is
    signed in."""
    if frappe.form_dict.get("thinclient") == "0":
        return "/place_holder?thinclient=0"
    request = getattr(frappe, "request", None)
    cookies = getattr(request, "cookies", None) or {}
    thin = cookies.get(THINCLIENT_COOKIE) == "1" or frappe.form_dict.get("thinclient") == "1"
    return "/place_holder?thinclient=1" if thin else "/place_holder"


def signin_page():
    """P172: the sign-in page an ended computer shows: the business system's own (`/login`), which comes back to
    the Desk after the sign-in; a thin client keeps its mark through it."""
    return "/login?" + urlencode({"redirect-to": desk_page()})


ELSEWHERE_HTML = ('<div id="cloud-signed-out-elsewhere" role="status" style="box-sizing:border-box;max-width:440px;'
                  'margin:24px auto 0;padding:12px 16px;border-radius:8px;background:#1f3a5f;color:#fff;'
                  'font:15px/1.4 system-ui,sans-serif;text-align:center">' + ELSEWHERE_TEXT + '</div>')


def show_elsewhere_line(html):
    """P172: the sign-in page with the agreed line at its top (once)."""
    if 'id="cloud-signed-out-elsewhere"' in html:
        return html
    found = re.search(r"<body[^>]*>", html, re.IGNORECASE)
    return html[:found.end()] + ELSEWHERE_HTML + html[found.end():] if found else html


def auth_time(claims, now):
    """P172: the sign-in's own time (the ID token's `auth_time`; a second device's hard cap counts from it), never
    later than now; the session's start when it is missing."""
    try:
        value = int((claims or {}).get("auth_time") or 0)
    except (TypeError, ValueError):
        value = 0
    return min(value, now) if value > 0 else now


def claim_amr(claims):
    """P217: the verified ID token's `amr` (how the sign-in was made), as JSON text of its short words, or None."""
    value = (claims or {}).get("amr")
    if not isinstance(value, list):
        return None
    words = [w for w in value if isinstance(w, str) and 0 < len(w) <= 32][:10]
    return json.dumps(words) if words else None


APPLE_GROUP_KEY = "cloud_apple_exception_group"


def apple_member(claims):
    """P172: the verified ID token says the person is in the Apple exception group: its `groups` claim (the profile
    mapping sends it) holds the group the site config `cloud_apple_exception_group` names (the name is in the
    private companion). No site config, no member."""
    group = frappe.conf.get(APPLE_GROUP_KEY)
    groups = (claims or {}).get("groups")
    return bool(isinstance(group, str) and group.strip() and isinstance(groups, list) and group in groups)


def session_apple_member(record=None):
    """Whether this request's cookie session was signed in as a member of the Apple exception group."""
    if session_device(record) != "apple":
        return False
    record = record or current_record()
    return bool(record and "apple_group" in record.keys() and record["apple_group"])


def session_device(record=None):
    """The device of this request's cookie session, made by a verified sign-in: None for a password session, a
    session made before P172, a revoked one, or another person's."""
    if not enabled():
        return None
    try:
        record = record or current_record()
    except Exception:  # noqa: BLE001 - no registry: no proof of the device
        return None
    if not record or revoked(record) or record["user"] != frappe.session.user or "device" not in record.keys():
        return None
    value = record["device"]
    return value if value in DEVICES else None


def computer_session():
    """P198: the registry key of this request's session when it is a live sign-in on a computer (P172's
    COMPUTER_DEVICES), else None."""
    if not enabled():
        return None
    record = current_record()
    if not record or record["user"] != frappe.session.user or not computer_session_live(record["hash"], record["user"]):
        return None
    return record["hash"]


def computer_session_live(key, user):
    """P198: whether that sign-in still stands: not signed out, not ended by a newer computer sign-in (P172), not ended
    at the sign-in service."""
    if not enabled():
        return False
    with registry() as db:
        record = db.execute("SELECT s.*, b.revoked FROM sessions s JOIN browsers b ON b.id=s.browser WHERE s.site=? AND s.hash=?"
                            " AND s.user=?", (frappe.local.site, key, user)).fetchone()
    return bool(record and "device" in record.keys() and record["device"] in COMPUTER_DEVICES and not revoked(record))


def computer_session_current(key, user):
    """P198: whether that sign-in still stands and the person signed in on no other computer since, also where that did not end
    this one (`end_computers` leaves some browsers alone) or is over by now. The phone app's own sign-ins are no computers,
    as in `computer_signin`."""
    if not computer_session_live(key, user):
        return False
    with registry() as db:
        newer = db.execute("SELECT n.* FROM sessions n JOIN sessions m ON m.site=n.site AND m.user=n.user WHERE m.site=? AND m.hash=?"
                           " AND n.browser<>m.browser AND (n.created>m.created OR n.created=m.created AND n.rowid>m.rowid)",
                           (frappe.local.site, key)).fetchall()
    apps = () if phone_key_only() else ("app", "app-not-a-phone")      # browser_block.way
    return not any(row["device"] in COMPUTER_DEVICES and row["way"] not in apps for row in newer)


LOGIN_CLAIM = "unformat_login"


def claim_login(claims):
    """P198: `passkey` when the verified ID token says that this sign-in used one (integrations/authentik/login-claim),
    else None: no other word, form or claim counts, `amr` neither."""
    return "passkey" if (claims or {}).get(LOGIN_CLAIM) == "passkey" else None


PASSKEY_CLAIM = "unformat_passkey"
GUEST_KEY = "cloud:guest-login:"


def claim_passkey(claims):
    """P236: which passkey this sign-in used (a SHA-256 the sign-in service makes), or None."""
    value = (claims or {}).get(PASSKEY_CLAIM)
    return value if claim_login(claims) and isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) else None


SESSION_CLAIM = "unformat_session"
ACTING_CLAIM = "unformat_acting"      # an administrator of the sign-in service acts as this person: true or false (portal/same_person.py)


def claim_session(claims):
    """P198: the sign-in service's own name (a UUID, no key) of the session this verified ID token was made in, or None."""
    value = (claims or {}).get(SESSION_CLAIM)
    return value if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) else None


def claim_login_at(claims):
    """P198: the verified ID token's own `auth_time`, as it stands, or None: no fallback, unlike `auth_time` above. A
    sign-in without a new passkey (single sign-on) keeps the time of the real one."""
    value = (claims or {}).get("auth_time")
    return value if type(value) is int and 0 < value < 2**53 else None


def passkey_signed_in_at():
    """P198: when this request's live passkey sign-in was made, by the token (epoch seconds), else None."""
    record = current_record() if signed_in_by_passkey() else None
    return record["login_at"] if record and "login_at" in record.keys() else None


def guest_signin():
    """P236: (which passkey, this one sign-in, when) for a live passkey sign-in through the thin clients' gate that was asked for after
    Guest was chosen and is newer than that, so no login the sign-in service still held; else None."""
    from .browser_block import THIN
    if not signed_in_by_passkey():
        return None
    record = current_record()
    keys = record.keys()
    if not all(name in keys and record[name] for name in ("passkey", "asked", "login_at", "idp", "way")) \
            or record["way"] != THIN:
        return None
    if record["login_at"] < record["asked"]:
        early = int(record["asked"]) - int(record["login_at"])
        if early <= 60:      # an older one is a login that was held, as it can happen
            frappe.log_error(title="P236: Guest keeps nothing: the sign-in service's clock may be behind the ERP's", defer_insert=True,
                             message=f"The passkey was used {early} s before Guest asked for it, by the two clocks. Compare their time; it can also be a login that was still held.")
        return None
    return record["passkey"], digest(f"{record['idp']}:{record['login_at']}"), record["login_at"]


def signed_in_by_passkey():
    """P198: whether this request's live computer sign-in was made with a passkey, as the sign-in service said in the
    verified ID token. False for a sign-in kept without it: made before the claim, or before the column."""
    if not computer_session():
        return False
    record = current_record()
    return "login" in record.keys() and record["login"] == "passkey"


TOUCH_EVERY = 60  # seconds: a session's last use is written at most once a minute


def touch(record, address):
    """A second device's session was used now, from this address."""
    now = int(time.time())
    keys = record.keys()
    if ("last_seen" in keys and record["last_seen"] and now - int(record["last_seen"]) < TOUCH_EVERY
            and "last_address" in keys and record["last_address"] == address):
        return
    with registry() as db:
        db.execute("UPDATE sessions SET last_seen=?, last_address=? WHERE site=? AND hash=?",
                   (now, address, record["site"], record["hash"]))


def end_sessions(user, devices=None):
    """End this person's browser sessions on this site: all of them, or only those on `devices`. The browser is
    marked revoked, so the next request is signed out (before_request) and a new sign-in needs the sign-in service.
    Answers how many browsers were ended."""
    with registry() as db:
        if devices is None:
            rows = db.execute("SELECT DISTINCT browser FROM sessions WHERE site=? AND user=?",
                              (frappe.local.site, user)).fetchall()
        else:
            marks = ",".join("?" * len(devices))
            rows = db.execute(f"SELECT DISTINCT browser FROM sessions WHERE site=? AND user=? AND device IN ({marks})",
                              (frappe.local.site, user, *devices)).fetchall()
        for row in rows:
            db.execute("UPDATE browsers SET revoked=1 WHERE id=?", (row["browser"],))
    return len(rows)


def other_sessions(user, keep_device):
    """This person's live sessions on this site that are not on `keep_device` (P183, the kill switch): every other
    device, and every session with no device at all (a password session's registry row, one made before P172).
    Rows: hash, browser, device, created, last_seen, auth_time."""
    with registry() as db:
        return db.execute("""SELECT s.hash, s.browser, s.device, s.created, s.last_seen, s.auth_time
            FROM sessions s JOIN browsers b ON b.id=s.browser
            WHERE s.site=? AND s.user=? AND b.revoked=0 AND (s.device IS NULL OR s.device<>?)
            ORDER BY s.created""", (frappe.local.site, user, keep_device)).fetchall()


def end_other_sessions(user, keep_device, keep_browser=None):
    """End every browser of this person on this site that holds a session not on `keep_device` (P183). A browser
    that also holds a `keep_device` session, or is `keep_browser` (the one asking), is never ended. Answers the
    rows ended (`other_sessions`)."""
    with registry() as db:
        kept = {row["browser"] for row in db.execute(
            "SELECT DISTINCT browser FROM sessions WHERE site=? AND user=? AND device=?",
            (frappe.local.site, user, keep_device)).fetchall()}
    if keep_browser:
        kept.add(keep_browser)
    rows = [row for row in other_sessions(user, keep_device) if row["browser"] not in kept]
    with registry() as db:
        for browser in sorted({row["browser"] for row in rows}):
            db.execute("UPDATE browsers SET revoked=1 WHERE id=?", (browser,))
    return rows


def second_sessions(user, devices):
    """This person's live sessions on these devices (for the network rule): (hash, last_address, created)."""
    marks = ",".join("?" * len(devices))
    with registry() as db:
        return db.execute(f"""SELECT s.hash, s.last_address, s.created FROM sessions s JOIN browsers b ON b.id=s.browser
            WHERE s.site=? AND s.user=? AND s.device IN ({marks}) AND b.revoked=0""",
                          (frappe.local.site, user, *devices)).fetchall()


def revoked(record):
    if not record or record["revoked"]:
        return True
    with registry() as db:
        return db.execute("SELECT 1 FROM revoked_oidc WHERE sid=?", (record["oidc_sid"],)).fetchone() is not None


def active_browser_session():
    bid = browser_id()
    if not bid:
        return False
    with registry() as db:
        return db.execute("""SELECT 1 FROM browsers b JOIN sessions s ON s.browser=b.id
            LEFT JOIN revoked_oidc r ON r.sid=s.oidc_sid
            WHERE b.id=? AND b.revoked=0 AND r.sid IS NULL LIMIT 1""", (bid,)).fetchone() is not None


# Frappe runs the FIRST part after /method/ and drops the rest (`handle_rpc_call`: "/api/method/a.b/anything" runs a.b);
# /api/v2/method/x/y is y of the document type x, so only the short form names a method there.
CALL = re.compile(r'/api/(?:v1/)?method/([A-Za-z0-9_.]+)(?:/.*)?|/api/v2/method/([A-Za-z0-9_.]+)/*', re.DOTALL)


def method_of(path):
    """The method this path runs, or None. Never decide by how a path ends."""
    match = CALL.fullmatch(str(path or ''))
    return (match.group(1) or match.group(2)) if match else None


BACKCHANNEL = "erpnext_drive_integrations.portal.sso.backchannel"
FINISH_CALL = "erpnext_drive_integrations.portal.sso.finish_logout"


def is_callback(path):
    """The sign-in service's way back: the method and its provider, nothing before, between or after."""
    return method_of(path) == "frappe.integrations.oauth2_logins.custom" and path.endswith(".custom/authentik")


SIGN_OUTS = (FINISH_CALL, "logout", "web_logout", "frappe.handler.logout", "frappe.handler.web_logout")


def from_outside(request):
    """Whether a page of another site sent the browser here. Our apps and the sign-in service are the same site; where the
    sign-in service has a domain of its own, its way back is known by its address in Referer, which no page can make up."""
    if request.headers.get("Sec-Fetch-Site") != "cross-site" or request.cookies.get(PENDING_COOKIE):
        return False    # an older browser does not say; a sign-out the person began goes on
    try:
        sent, ours = urlsplit(request.headers.get("Referer") or ""), urlsplit(issuer())
    except (ValueError, frappe.AuthenticationError):
        return True
    return (sent.scheme, sent.netloc) != ("https", ours.netloc)


def end_session_here():
    """Frappe's session of this request goes, on this site only (`cloud_local_clear`). A page sends several calls at once, and each
    of them finds its sign-in ended: the database then refuses all but the first ("Record has changed since last read", or a
    deadlock). So it is done again on the rows as they stand now, three times at most; nothing else is written before it."""
    for left in (2, 1, 0):
        try:
            frappe.local.login_manager.logout()
            frappe.db.commit()
            return
        except frappe.QueryDeadlockError:
            frappe.db.rollback()
            if not left:
                raise


def before_request():
    if not enabled():
        return
    path = frappe.request.path
    # A sign-out is a GET and the cookies come along with a link, so a link on another site would sign the person out here.
    if method_of(path) in SIGN_OUTS and from_outside(frappe.request):
        redirect("/")
    # Signed-out landing is public and must never silently resume a session.
    # The landing page cannot be framed (frame-ancestors none). A portal frame that
    # discovers the sign-out must show the ERP's own, frameable sign-out page; its
    # Sign in button leaves the frame. Top-level navigations go to the landing page.
    framed = frappe.request.headers.get("Sec-Fetch-Dest") in ("iframe", "frame")
    # P172: a computer signed out because its person signed in on another one. Its session ends here (only here: the
    # sign-in service and the other computer are not touched), and a page load goes to the sign-in page with the line;
    # a call is refused as for any ended session, and the Desk then leaves for /signed-out, which leads to the same.
    bid = browser_id()
    method = method_of(path)
    callback_call = is_callback(path)
    if bid and path in ("/login", "/signed-out") and frappe.request.method == "GET" and not frappe.request.cookies.get(PENDING_COOKIE):
        documents_follow(bid)
    if (bid and not callback_call and method != BACKCHANNEL
            and ended_by_newer_signin(bid)):
        if frappe.session.user != "Guest":
            frappe.flags.cloud_local_clear = True
            frappe.flags.cloud_logout_cleanup = True
            end_session_here()
        note_signed_out_elsewhere()
        if path == "/login" and frappe.request.method == "GET":
            return   # the sign-in page itself, with the line (after_request)
        if not path.startswith("/api/") and frappe.request.method == "GET":
            redirect(signin_page())
        raise frappe.AuthenticationError("Your SSO session has ended. Sign in again.")
    if path == "/signed-out":
        if frappe.session.user != "Guest":
            redirect(FINISH)
        # A session the server ended comes here without /finish_logout: what this browser kept for the person goes here too. The
        # thin client's mark is also a cookie, which stays (www/place_holder.html).
        frappe.flags.cloud_logout_cleanup = True
        if not framed and signed_out_elsewhere():
            redirect(signin_page())
        if not framed:
            redirect(LANDING)
    if path == "/login" and frappe.form_dict.get("logged_out"):
        redirect("/signed-out" if framed else LANDING)
    # Only top-level bare Desk navigations go to the portal Home.
    # Native iframe navigation and deep ERP links keep their existing behavior.
    if (frappe.conf.get("cloud_combined_site") and frappe.request.method == "GET"
            and path.rstrip("/") == "/desk"
            and frappe.request.headers.get("Sec-Fetch-Dest") == "document"):
        redirect("https://erp.example.com/")
    # A deep ERP page opened on its own (new tab, pasted link, bookmark) lacks
    # the portal's left-edge app menu. Open it inside the portal at the same
    # page. Pages already inside the portal frame have Sec-Fetch-Dest iframe.
    if (frappe.conf.get("cloud_combined_site") and frappe.request.method == "GET"
            and portal_app_path(path) and path != "/desk/cloud-apps"
            and frappe.request.headers.get("Sec-Fetch-Dest") == "document"
            and frappe.session.user != "Guest"):
        redirect("/?" + urlencode({"open": portal_open_target(path, frappe.request.query_string)}))
    if frappe.conf.get("cloud_combined_site") and path == "/desk/cloud-apps":
        redirect("/desk")
    # An old application cookie must not prevent a verified fresh OAuth login.
    # Clear it locally; the callback still requires a signed approved ID token.
    if path == "/login" or callback_call:
        if frappe.session.user != "Guest" and revoked(current_record()):
            frappe.flags.cloud_local_clear = True
            end_session_here()
        if callback_call:
            return
    if frappe.conf.get("cloud_dashboard_host") and path in ("/", "/suite", "/apps"):
        redirect("https://erp.example.com/desk")
    if path == "/login" and frappe.request.method == "GET":
        if host_only_cookie():
            bid = browser_id()
            with registry() as db:
                old = db.execute("SELECT revoked FROM browsers WHERE id=?", (bid,)).fetchone() if bid else None
            if frappe.request.cookies.get(PENDING_COOKIE) or (old and old["revoked"]):
                cookie(BROWSER_COOKIE, "", max_age=0)
                cookie(PENDING_COOKIE, "", httponly=False, max_age=0)
                redirect("/login?logged_out=1")
        if frappe.request.cookies.get(PENDING_COOKIE):
            redirect(FINISH)
        # P284: the phone app's sign-in. Frappe's OAuth authorize sends a signed-out phone here, where the page waits
        # for a tap and the sign-in never comes back to the app. For exactly the phone app's own authorize address it
        # goes straight on to the sign-in service, which comes back to that same address (its state, PKCE and return
        # link untouched). Every other /login is unchanged: a signed-out browser still waits for a person's choice.
        if frappe.session.user == "Guest" and not frappe.form_dict.get("logged_out"):
            target = native_app_authorize_target(frappe.form_dict.get("redirect-to"), native_client_id(),
                                                 frappe.conf.get("host_name"))
            if target:
                redirect(get_oauth2_authorize_url("authentik", target))
        # A participating app may reuse an active browser SSO session. A logged-out
        # browser always stays at the login page until a person chooses sign-in.
        if (frappe.conf.get("cloud_combined_site")
                and not frappe.form_dict.get("logged_out") and active_browser_session()):
            target = frappe.form_dict.get("redirect-to") or frappe.conf.get("cloud_default_app") or "/"
            parsed = urlsplit(target)
            expected_host = urlsplit(frappe.conf.get("host_name") or "").netloc
            if parsed.scheme == "https" and parsed.netloc == expected_host:
                target = parsed.path + (("?" + parsed.query) if parsed.query else "")
            elif not target.startswith("/") or target.startswith("//"):
                target = "/"
            redirect(get_oauth2_authorize_url("authentik", target))
    if method == BACKCHANNEL:
        # Native IdP backchannel calls cannot carry a browser CSRF token.
        return
    if method == FINISH_CALL:
        return
    if frappe.request.cookies.get(PENDING_COOKIE) and frappe.request.method == "GET" and not path.startswith("/api/"):
        redirect(FINISH)
    if frappe.session.user != "Guest":
        record = current_record()
        from . import browser_block
        stopped = not revoked(record) and browser_block.stops(record, path)
        if stopped == browser_block.REFUSE:
            browser_block.refuse_request(path)
        if stopped:
            with registry() as db:
                db.execute("UPDATE browsers SET revoked=1, ended=?, ended_at=? WHERE id=?",
                           (ENDED_BY_BLOCK, int(time.time()), record["browser"]))
        from . import same_person
        other = not stopped and not revoked(record) and same_person.ends(record)
        if other:       # also at the sign-in service and its gateway (FINISH), or the same two names would meet again
            with registry() as db:
                db.execute("UPDATE browsers SET revoked=1 WHERE id=?", (record["browser"],))
            cookie(PENDING_COOKIE, "1", httponly=False, max_age=600)
        if stopped or other or revoked(record):
            frappe.flags.cloud_local_clear = True
            frappe.flags.cloud_logout_cleanup = True
            end_session_here()
            if not path.startswith("/api/") and frappe.request.method == "GET":
                redirect(FINISH if other else "/login")
            raise frappe.AuthenticationError("Your SSO session has ended. Sign in again.")


def phone_browser_over(**which):
    """P198: when the phone app's sign-in came from this browser sign-in, the phone is signed out with it."""
    from . import phone_signout
    return phone_signout.safely(lambda: phone_signout.browser_over(**which))


def on_logout(login_manager):
    if not enabled() or frappe.flags.get("cloud_local_clear") or frappe.session.user == "Guest":
        return
    record = current_record()
    if record:
        with registry() as db:
            db.execute("UPDATE browsers SET revoked=1 WHERE id=?", (record["browser"],))
        phone_browser_over(browser=record["browser"])
        if "way" in record.keys() and record["way"] == PROVEN_COMPUTERS[0]:     # a thin client: the sign-ins its lock left
            from . import phone_signout
            phone_signout.safely(phone_signout.end_unlocks, record["user"])
    frappe.flags.cloud_logout_cleanup = True
    cookie(PENDING_COOKIE, "1", httponly=False, max_age=600)
    cookie("cloud_logout_epoch", secrets.token_hex(16), httponly=False, max_age=604800)
    frappe.local.response["cloud_logout_url"] = FINISH


# Same-origin apps shown in portal frames: Desk pages and the Insights
# single-page app.
PORTAL_APP_ROOTS = ("/insights",)


def portal_app_path(path):
    return path.startswith("/desk/") or any(path == root or path.startswith(root + "/") for root in PORTAL_APP_ROOTS)


def portal_open_target(path, query=b""):
    """Same-origin app path (with its query) for the portal's ?open= deep link."""
    if not portal_app_path(path) or path.startswith("//") or "\\" in path:
        raise ValueError("Only portal app paths can be opened in the portal")
    query = query.decode() if isinstance(query, bytes) else (query or "")
    return path + ("?" + query if query else "")


def redirect(url):
    from werkzeug.exceptions import HTTPException
    from werkzeug.utils import redirect as http_redirect
    raise HTTPException(response=http_redirect(url, code=302))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def finish_logout():
    if frappe.session.user != "Guest":
        frappe.local.login_manager.logout()
        frappe.db.commit()
    bid = browser_id()
    if bid:
        with registry() as db:
            db.execute("UPDATE browsers SET revoked=1 WHERE id=?", (bid,))
        if phone_browser_over(browser=bid):
            frappe.db.commit()   # a GET is not committed by Frappe
    cookie(BROWSER_COOKIE, "", max_age=0)
    cookie(PENDING_COOKIE, "", httponly=False, max_age=0)
    cookie("cloud_logout_epoch", secrets.token_hex(16), httponly=False, max_age=604800)
    if test_identity_origin():
        redirect(issuer() + "end-session/")
    redirect("https://erp.example.com/outpost.goauthentik.io/sign_out")


@frappe.whitelist(allow_guest=True, methods=["POST"])
def backchannel(logout_token):
    try:
        claims = decode_token(logout_token, logout=True)
    except jwt.PyJWTError:
        from werkzeug.exceptions import BadRequest
        raise BadRequest("Invalid logout token") from None
    with registry() as db:
        if not db.execute("SELECT 1 FROM logout_events WHERE jti=?", (claims["jti"],)).fetchone():
            db.execute("INSERT INTO logout_events VALUES(?,?)", (claims["jti"], int(time.time())))
            db.execute("INSERT OR IGNORE INTO revoked_oidc VALUES(?,?)", (claims["sid"], int(time.time())))
            db.execute("UPDATE browsers SET revoked=1 WHERE id IN (SELECT browser FROM sessions WHERE oidc_sid=?)", (claims["sid"],))
    phone_browser_over(oidc_sid=claims["sid"])
    return {"status": "ok"}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def session_status():
    return {"authenticated": frappe.session.user != "Guest", "logout_pending": bool(frappe.request.cookies.get(PENDING_COOKIE))}


def after_request(response, request):
    for name, value, httponly, max_age in frappe.flags.get("cloud_cookies") or []:
        response.set_cookie(name, value, domain=None if host_only_cookie() else "example.com", secure=True, httponly=httponly, samesite="Lax", max_age=max_age)
    if enabled() and request.path in ("/login", "/place_holder"):
        from . import browser_block
        try:
            browser_block.mark_client(response, request)
        except Exception:  # noqa: BLE001 - it only chooses a text
            pass
    if frappe.flags.get("cloud_logout_cleanup"):
        # P415: on an outside reader's own laptop the browser's key lies in the storage; without it they would need a new link after every sign-out.
        own = request.cookies.get(BY_NAME_COOKIE) == "1"
        response.headers["Clear-Site-Data"] = '"cache"' if own else '"cache", "storage"'
    if enabled() and response.content_type and "text/html" in response.content_type and not response.direct_passthrough:
        html = response.get_data(as_text=True)
        script = '<script defer src="/assets/erpnext_drive_integrations/session.js?v=20261229-reload"></script>'
        if "</head>" in html and "/assets/erpnext_drive_integrations/session.js" not in html:
            html = html.replace("</head>", script + "</head>", 1)
        # P172: the sign-in page of a computer signed out by a newer sign-in elsewhere shows the agreed line.
        if request.path == "/login" and response.status_code == 200 and signed_out_elsewhere():
            html = show_elsewhere_line(html)
        if html != response.get_data(as_text=True):
            response.set_data(html)
    if request.path.rstrip("/") == "/mail-signed-in":      # the Desk's silent question comes back here: nobody else frames it
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'"
    if enabled() and not request.path.startswith("/assets/"):
        response.headers["Cache-Control"] = "no-store, private"
        response.headers["Pragma"] = "no-cache"


def signin_way():
    """What the sign-in page is told in the address (integrations/authentik/signin-page): `anybody`: nobody is signed in here, so
    anybody's key is taken, also while a login is still held there; `way`: an outside reader's browser goes to their own passkey page.
    Neither lets anybody in: both ways have the same guards."""
    way = {}
    if frappe.session.user == "Guest":
        way["anybody"] = "1"
    if frappe.request.cookies.get(BY_NAME_COOKIE) == "1":
        way["way"] = "email"
    return way


def with_way(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode({**dict(parse_qsl(parts.query)), **signin_way()}), parts.fragment))


@frappe.whitelist(allow_guest=True, methods=["GET"])
def start_signin(guest=None):
    """A deliberate sign-in requires a recent IdP authentication (FRESH_WINDOW).

    prompt=login with max_age=0 made authentik ask for the passkey twice (a login
    that took a second was already "too old"); max_age=FRESH_WINDOW asks once.

    guest=1 (P236): the thin client after Guest was chosen. The passkey is asked for also when the sign-in service still holds a
    login (prompt=login; our own sign-in page asks once, authentik's twice), and the time is kept with this sign-in (`guest_signin`).
    """
    url = get_oauth2_authorize_url("authentik", desk_page())
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    query.pop("prompt", None)
    query.update({"prompt": "login"} if guest == "1" else {"max_age": str(FRESH_WINDOW)})
    if guest == "1":
        query.pop("max_age", None)
    query.update(signin_way())
    state = query.get("state")
    if not state:
        raise frappe.AuthenticationError("Unable to start secure sign-in")
    frappe.cache.set_value("cloud:fresh-login:" + digest(state), int(time.time()), expires_in_sec=600)
    if guest == "1":
        # A day, as long as the passkey page lives: `callback` reads the time only while the sign-in's own ten minutes run, later only that it was Guest.
        frappe.cache.set_value(GUEST_KEY + digest(state), int(time.time()), expires_in_sec=86400)
    redirect(urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)))
