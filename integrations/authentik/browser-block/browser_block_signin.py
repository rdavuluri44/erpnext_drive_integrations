"""The browser block at the sign-in service, so that it covers the ERP, Drive, mail and chat (P198; owner, 26 and 27 December 2026).

One switch of the owner in the ERP, for **everybody**, new accounts at once. While it is on, a person signs in only: through the
thin clients' gate, through the Windows clients' own gate, with the phone app's own signed-in key on that phone or tablet, or with
a live pass (24 hours at most). One exception, until our iPhone app and our Apple client are out: a member of the Apple group, with
their Apple Passwords key, in a browser that says it is on an iPhone or iPad, or on a Mac; one owner's switch for each. The key and
the group are certain; **the kind of device is only what the browser says**, so a member who makes a PC's browser say "Mac" gets in.
Each such login is noted in the event log. Everything else is refused: a computer's browser, a phone's browser whatever it calls itself,
Drive's desktop and phone programs, a QR sign-in outside a gate, anybody else's browser on an Apple device. **While it is off, nobody is
touched.** No administrator of the ERP can take anybody out of it.

Run inside `ak shell` on an existing authentik (written for 2026.8.7). Load this file, then call one of:

    plan(profile)                  # {"problems": [...], "changes": [...]}; changes nothing
    apply(profile, receipt_path)   # writes the before-state receipt first, then changes; nobody is stopped by it
    check(profile)                 # [] when the live state matches the profile and nothing makes a hole
    rollback(receipt_path)         # removes exactly what apply made, and every pass
    marked()                       # who has or had a pass
    browser_only(profile)          # who signed in only with an ordinary browser in the last 30 days, and with what; read only
    off()                          # THE WAY BACK: the check does nothing for anybody, at once, whatever the ERP says
    on_again()                     # the check works again
    logins_missing()               # counts only: sessions and tokens whose login event is missing (the kill switch keeps them)
    end_old_chats(profile)         # optional, once after the first set-up: ends everybody's chat sign-ins, the phones' too
    let_in(username, hours=4)      # a pass for one person; the ERP tells the owner within the hour
    unmark(username)               # takes one person's pass away

The profile (private: it holds the deployment's addresses and names; no secret):

    {"expect_base_url": "<this sign-in service's own address>",
     "thin_gate_addresses": ["10.0.1.250"],       # as gate_addresses in thinclient-only/
     "desktop_gate_addresses": ["10.0.1.251"],    # the Windows clients' own gate; never one of the above
     "caller_group": "<the group of the ERP's service account, as for the phone sign-up>",
     "erp_clients": ["erpnext", "<the ERP's gateway>"],     # with its own key the phone app signs in there,
     "app_returns": {"<mail's client id>": ["https://<ERP host>/mail-signed-in"]},     # there back to the app, and at chat; nowhere else
     "name": "browser-block",                     # optional: the start of every object's name
     "chat": {"client_id": "...", "issuer": "<MAS's UPSTREAM_ISSUER>",      # chat keeps a session of its own: it is told
              "logout_uri": "https://<chat-auth host>/upstream/backchannel-logout/<UPSTREAM_ID>"},
     "ends_otherwise": {"<client id>": "why"},    # applications without a logout address that were looked at
     "apple_group": "<the Apple exception group, as in app-keys/>",   # optional: without it nobody has the exception
     "exempt": {"<user name>": "why"}}            # accounts of no person that need a browser (the mail archive's reader)

What apply makes:
1. A deny stage right before the login stage of every flow that logs somebody in, with a policy evaluated when it runs.
2. A policy on every authorization flow (the sign-in of an application with an existing session): a session made before
   the switch, by a recovery link, with a pass that has ended, or carried to another computer, opens nothing and ends.
3. The application `<name>-commands`: the ERP's calls, `GET /api/v3/core/applications/<name>-commands/check_access/
   ?action=everybody&apple=phone,mac&reason=<why>` or `action=nobody` (the switch, and for which Apple devices the exception runs) and `?person=<pk>&action=pass&until=<epoch or 0>&reason=<why>` (a pass, or
   its end), answered `passing` or not. Only a service account in `caller_group` with its token in `Authorization: Bearer` is
   heard; an administrator or a browser's session never. No permission is given to anyone. `everybody` also ends what is open
   and not allowed, for some seconds in each call: not `passing` means ask again.
   `&action=end&sessions=<uuid,uuid or all>&at=<epoch>` ends these sessions of anybody, marked or not, also after off(): the
   phone's sign-out, a newer sign-in and "end all sessions" of the ERP. Not `passing` means: ask again.
   `&action=mine&sessions=<uuid>`: whether this session of the person came through a gate of the lists here; it changes nothing.

An administrator who acts as somebody ("impersonate") gets no application but the ERP's sign-in (which refuses it itself), whether the
switch is on or not, also after off(); the administrator's `attributes.unformat_acted_as` keeps the last ones for the ERP: [{as, at}].

The switch is `attributes.unformat_browser_block` of the group `<name>-everybody`: {on, since, by, apple, members, after, again, owed}; the last
three: how far the ending of what was open has come. A pass is the same attribute on the person: {since, until, by, reason, ended,
chat}; the last two: what was open at its end is ended here, and in chat. How a login was made is read from
authentik's own login event (its address), and from `auth_method_args.unformat_device`, which the app-keys rule (P173) writes
from the counter inside the key's signature. A User-Agent and the cookie `unformat_client` (`thin`
or `desktop`) only choose which text is shown.

An error never locks out everybody: a switch that cannot be read counts as off, and every binding lets pass when the policy breaks.
Only once the switch was read as on does an error refuse. A recovery link of the server (`ak create_recovery_key`) runs no flow, so
it always opens this service's own administration. Written with AI assistance (Claude).
"""
import ipaddress
import json
import os
import re
from pathlib import Path

ATTRIBUTE = 'unformat_browser_block'
DEVICE = 'unformat_device'
HEAD = '# P198 browser block: made by integrations/authentik/browser-block/browser_block_signin.py; do not edit here.\n'
NAME = re.compile(r'[a-z][a-z0-9-]{1,38}')
TEXTS = {
    'desktop': 'Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it.',
    'phone': 'Use our phone app to sign in. Ask your administrator if you do not have it.',
    'pass': 'Your pass has ended. Use ERP Desktop on your PC to sign in.',
    # Our own clients outside their gate: they are told apart by a cookie that decides nothing else.
    'thin-client': 'This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator.',
    'acting': 'Sign in as yourself.',      # the second sentence of the ERP's agreed text for it
    'erp-desktop': 'This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator.',
}

# What the policies run. SETTINGS and ACTIVE stand before it. Everything is read by the server from its own records.
RULE = r'''
ATTRIBUTE = "unformat_browser_block"
ACTED = "unformat_acted_as"       # on an administrator: the last refusals below, for the ERP to tell the owner
OWN_KEY = ("phone", "tablet")     # the phone app signed in with its own key on that device (P173)
PASS_SECONDS = 24 * 3600 + 300    # five minutes for two clocks
ACTED_PEOPLE = 500                # one entry for each person
GATE_DAYS = 7                     # before the switch: a gate counts as working when a login came through it in these days


def everybody():
    """The switch as the ERP set it, or None: off, never set, or switched off here."""
    from authentik.core.models import Group
    row = Group.objects.filter(name=SETTINGS["state"]).first() if ACTIVE else None
    state = (row.attributes or {}).get(ATTRIBUTE) if row is not None else None
    return state if isinstance(state, dict) and state.get("on") is True else None


def administrator(user):
    """Also after the move to integrations/authentik/full-rights, when the administrators' group gives no full rights any more."""
    return bool(user.is_superuser or user.all_groups().filter(name="authentik Admins").exists())


def outside_reader(row):
    """An outside reader whose period runs now (P409, integrations/authentik/outside-reader): they have a browser and nothing of ours. As
    `outside` and `state_of` there: the group alone is nothing, and what cannot be read is no."""
    import time
    try:
        ours = SETTINGS["outside"]
        mark = row.attributes.get("unformat_outside") if ours and row.type == "external" else None
        if (not isinstance(mark, dict) or mark.get("on") is not True or type(mark.get("starts")) is not int or type(mark.get("ends")) is not int
                or not mark["starts"] <= int(time.time()) < mark["ends"]):
            return False
        return (row.groups.filter(name=ours["group"]).exists() and not administrator(row)
                and not row.all_groups().filter(name__in=ours["staff"]).exists())
    except Exception:
        return False


def mark_of(user):
    """What is noted on this person (a pass, or {}), or None: the block does not hold for them. That is: it is off, nobody is
    signing in, an outside reader in their period, an account the operator exempted (never an administrator's), or it cannot be read (nobody is locked out by that)."""
    try:
        if not getattr(user, "pk", None) or everybody() is None:
            return None
        from authentik.core.models import User
        row = User.objects.filter(pk=user.pk).first()
        if row is None or (row.username in SETTINGS["exempt"] and not administrator(row)) or outside_reader(row):
            return None
        mark = row.attributes.get(ATTRIBUTE) if isinstance(row.attributes, dict) else None
        return mark if isinstance(mark, dict) else {}
    except Exception:
        return None


def until_of(mark):
    value = mark.get("until") if isinstance(mark, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def pass_lives(mark, now):
    return now < until_of(mark) <= now + PASS_SECONDS


def gate_of(address):
    """Which gate this address is: "thin", "desktop", or None."""
    text = str(address or "")
    for name in ("thin", "desktop"):
        if text and text in SETTINGS[name]:
            return name
    return None


def text_for(mark, http, now):
    import re
    if re.search(r"Android|iPhone|iPad|iPod", str(http.META.get("HTTP_USER_AGENT") or "")):
        return SETTINGS["texts"]["phone"]
    ours = {"thin": "thin-client", "desktop": "erp-desktop"}.get(str(getattr(http, "COOKIES", {}).get("unformat_client")))
    if ours:
        return SETTINGS["texts"][ours]
    if 0 <= now - until_of(mark) < 86400:
        return SETTINGS["texts"]["pass"]
    return SETTINGS["texts"]["desktop"]


def own_key(args):
    return isinstance(args, dict) and args.get("unformat_device") in OWN_KEY


def apple_kind(agent):
    """What an Apple device's browser says of itself: "phone" (an iPad may say "Mac"), "mac", or None. No proof of anything."""
    import re
    agent = str(agent or "")
    return "phone" if re.search(r"iPhone|iPad|iPod", agent) else "mac" if "Macintosh" in agent else None


def apple_allowed(user, args, agent):
    """The Apple group's exception: their Apple Passwords key made this login (the app-keys rule wrote it down), they are in the group
    now, and the owner's switch for this kind of device is on."""
    if not SETTINGS["apple_group"] or not isinstance(args, dict) or args.get("unformat_device") != "apple":
        return False
    state = everybody()
    return bool(state) and apple_kind(agent) in (state.get("apple") or []) and user.groups.filter(name=SETTINGS["apple_group"]).exists()


def agent_of(event):
    context = getattr(event, "context", None)
    http = context.get("http_request") if isinstance(context, dict) else None
    return http.get("user_agent") if isinstance(http, dict) else None


def login_allowed(event):
    """Whether this session's login came through a gate or from the phone app's own key: authentik's login event."""
    context = getattr(event, "context", None)
    if getattr(event, "action", None) != "login" or not isinstance(context, dict):
        return False
    return bool(gate_of(getattr(event, "client_ip", None))) or own_key(context.get("auth_method_args"))


def for_the_app(context):
    """Whether this is a sign-in the phone app itself needs with its own key: the ERP (which lets such a session finish the app's
    sign-in and nothing else), chat, and mail back to the app's own address. Everything else, Drive and the web mail too, would be
    the phone's browser. Chat's own service signs in both the app and the chat screen of the Desk: here they are one."""
    try:
        params = context.get("goauthentik.io/providers/oauth2/params")
        client = params.client_id
        return client in SETTINGS["erp_clients"] or client == (SETTINGS["chat"] or {}).get("client_id") or (
            params.redirect_uri in SETTINGS["app_returns"].get(client, []))
    except Exception:
        return False


def end_browser_tokens(user, auth, everything):
    """A session made with the phone app's key stays, but not what its browser opened besides the app's own. A mail token does not
    say which of the two asked for it, so the mail ones go with `everything` only."""
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    keep = {*SETTINGS["erp_clients"], (SETTINGS["chat"] or {}).get("client_id"), *([] if everything else SETTINGS["app_returns"])}
    for model in (RefreshToken, DeviceToken, AccessToken):
        for token in list(model.objects.filter(user=user, session=auth)):
            if getattr(getattr(token, "provider", None), "client_id", None) not in keep:
                token.delete()


def acting(http, user):
    """The administrator whose session this is, when it is not the person's own ("impersonate"), or None. What cannot be read is
    None: this check never stands in anybody's way, and the switch for it in this service is the first lock."""
    try:
        owner = http.session["authenticatedsession"].user
        return owner if owner.pk != user.pk else None
    except Exception:
        return None


def note_acting(owner, user):
    """Kept on the administrator, where the ERP reads it."""
    try:
        import time
        from django.db import transaction
        from authentik.core.models import User
        with transaction.atomic():
            row = User.objects.select_for_update().filter(pk=owner.pk).first()
            now, before, last = int(time.time()), (row.attributes or {}).get(ACTED), {}
            for one in before if isinstance(before, list) else []:
                # Only what this rule itself could have written: a planted entry must not silence the owner's notice.
                who, at = (one.get("as"), one.get("at")) if isinstance(one, dict) else (None, None)
                if isinstance(who, str) and type(at) is int and 0 < at <= now:
                    last[who] = max(at, last.get(who, 0))
            if now - last.get(user.username, 0) < 600:
                return
            last[user.username] = now
            found = [{"as": who, "at": at} for who, at in sorted(last.items(), key=lambda pair: (pair[1], pair[0] == user.username))]
            row.attributes = {**(row.attributes or {}), ACTED: found[-ACTED_PEOPLE:]}
            row.save(update_fields=["attributes"])
    except Exception:
        pass


LATER_SECONDS = 60     # the ERP's clock and this one
CHAT_SECONDS = 90 * 86400     # how long a session is remembered for chat


def made_later(moment, at):
    """Whether this sign-in is newer than the end that is asked for (again): then it stays."""
    return moment is not None and moment.timestamp() > int(at) + LATER_SECONDS


def on_the_phone(event):
    """Whether this sign-in was made with the person's phone key on the phone itself: in our app or in the phone's browser, where
    the app signs in to mail and chat. The app-keys rule wrote it into the login event."""
    context = getattr(event, "context", None)
    args = context.get("auth_method_args") if isinstance(context, dict) else None
    return isinstance(args, dict) and args.get("unformat_device") == "phone"


def app_made(token):
    """Whether the phone app got this token with its own key: the claim this service wrote into it itself. Only an application
    with the claim's scope mapping (P173) has it."""
    import json
    try:
        return json.loads(token._id_token)["claims"].get("unformat_device") in OWN_KEY
    except Exception:
        return False


def tell_chat(user, session_key=None):
    """Chat's sign-in service ends what this session opened, or without one everything of the person, the phone's chat too:
    which chat sign-in is the phone's cannot be told once its session here is over. authentik's own message goes out only
    while the application's access token lives (5 minutes), so it is sent from here."""
    chat = SETTINGS["chat"]
    if not chat:
        return chat is False        # the profile says that this site has no chat
    try:
        from authentik.lib.utils.http import get_http_session
        from authentik.providers.oauth2.id_token import IDToken
        from authentik.providers.oauth2.models import OAuth2Provider
        from authentik.providers.oauth2.utils import create_logout_token
        provider = OAuth2Provider.objects.get(client_id=chat["client_id"])
        token = create_logout_token(provider, chat["issuer"], IDToken()._resolve_sub(provider, user), session_key)
        return get_http_session().post(chat["logout_uri"], data={"logout_token": token}, timeout=5, allow_redirects=False).status_code == 200
    except Exception:
        return False


def end_session(auth):
    """One session and the tokens given through it: authentik keeps refresh and device tokens, so they go first, while they can
    still be told by their session. Answers its key, by which chat knows it."""
    from authentik.providers.oauth2.models import DeviceToken, RefreshToken
    for model in (RefreshToken, DeviceToken):
        model.objects.filter(session=auth).delete()
    key = getattr(getattr(auth, "session", None), "session_key", None)
    auth.delete()
    return key


def chats_of(user):
    """{uuid of a session: [its key, whether it is the phone's own (None: not known), when it was signed in, when this was kept]}: under these keys
    chat knows what this person signed in to. In the cache, which holds the sessions' own data too; never in an answer."""
    from django.core.cache import cache
    return dict(cache.get(f"unformat-chats-{user.pk}") or {})


def keep_chats(user, add=None, drop=()):
    import time
    from authentik.core.models import User
    from django.core.cache import cache
    from django.db import transaction
    with transaction.atomic():
        User.objects.select_for_update().filter(pk=user.pk).first()      # one after the other: none is lost
        rows = {name: row for name, row in chats_of(user).items() if name not in drop and row[3] > time.time() - CHAT_SECONDS}
        rows.update(add or {})
        cache.set(f"unformat-chats-{user.pk}", rows, CHAT_SECONDS)


def remembering_since(known=False):
    """When remember_chat began here. A chat sign-in from before is not known, so for CHAT_SECONDS end_others cannot say that all
    is done. A cache that was emptied begins again. `known`: every older chat sign-in was ended by hand (end_old_chats)."""
    import time
    from django.core.cache import cache
    if known:
        cache.set("unformat-chat-since", time.time() - CHAT_SECONDS, None)
    else:
        cache.add("unformat-chat-since", time.time(), None)
    return cache.get("unformat-chat-since") or time.time()


def remember_chat(http, user):
    """At an application's sign-in, for everybody, also where chat is not set up (end_unlocks reads it too): the key by which chat knows this session. The session may end elsewhere first
    (signed out, run out, ended by the app-keys rule), and then nobody could tell chat any more."""
    try:
        import time
        from authentik.events.signals import get_login_event
        auth = http.session["authenticatedsession"]
        remembering_since()
        if str(auth.uuid) in chats_of(user):
            return
        event = get_login_event(http)
        created = getattr(event, "created", None)
        keep_chats(user, {str(auth.uuid): [http.session.session_key, on_the_phone(event) if event is not None else None,
                                           created.timestamp() if created is not None else time.time(), time.time()]})
    except Exception:
        pass


def tell_chats(user, names):
    """Chat ends what these sessions opened, each by its own key. After one failure the rest waits for the next call."""
    rows, done = chats_of(user), []
    names = [name for name in names if name in rows]
    for name in names:
        if rows[name][0] and not tell_chat(user, rows[name][0]):
            break
        done.append(name)
    if done:
        keep_chats(user, drop=done)
    return len(done) == len(names)


def session_row(auth, at=0):
    """What chats_of keeps of a session that ends now, not the phone's."""
    import time
    return {str(auth.uuid): [getattr(getattr(auth, "session", None), "session_key", None), False, float(at or 0) or time.time(), time.time()]}


def end_unlocks(user, _at=None):
    """The sign-ins the thin clients' lock left behind: each unlock signs in here, through the gate, and opens nothing. They end
    with the Desk. One that has opened an application, is not two minutes old (somebody may be signing in), or is from before anything was remembered
    (it may be a Desk), stays."""
    import time
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    ended, opened, since = 0, chats_of(user), remembering_since()
    for auth in list(AuthenticatedSession.objects.filter(user=user).select_related("session")):
        try:
            event = get_login_event(auth)
            if (gate_of(getattr(event, "client_ip", None)) != "thin" or not since <= event.created.timestamp() <= time.time() - 120 or str(auth.uuid) in opened
                    or any(model.objects.filter(session=auth).exists() for model in (AccessToken, RefreshToken, DeviceToken))):
                continue
        except Exception:
            continue
        end_session(auth)
        ended += 1
    return ended, True


def end_named(user, names):
    """End these sessions of the person, and what each opened in chat. (how many, whether chat was told of all of them.) The key
    of an ended session, worth nothing any more, is kept until chat has answered: asking again is enough. With a thin client's
    Desk go the sign-ins its lock left."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    ended, thin = 0, False
    for name in names:
        auth = AuthenticatedSession.objects.filter(user=user, uuid=name).select_related("session").first()
        if auth is not None:
            try:
                thin = thin or gate_of(getattr(get_login_event(auth), "client_ip", None)) == "thin"
            except Exception:
                pass
            keep_chats(user, session_row(auth))
            end_session(auth)
            ended += 1
    if thin:
        ended += end_unlocks(user)[0]
    return ended, tell_chats(user, names)


def end_everything(user, at):
    """Every session and token of the person, the phone's too, and all their chat sign-ins; nothing is kept because it cannot be
    read. A sign-in made after `at` stays, and once there is one, chat is told only of the sessions before it, by their keys."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    import time
    from django.core.cache import cache
    ended, newer, slot = 0, False, f"unformat-all-{user.pk}-{at}"
    for auth in list(AuthenticatedSession.objects.filter(user=user).select_related("session")):
        try:
            moment = getattr(get_login_event(auth), "created", None)
            if made_later(moment, at) or (cache.get(slot) and moment is None):
                newer = True
                continue
        except Exception:
            pass
        keep_chats(user, session_row(auth, at))
        end_session(auth)
        ended += 1
    if not cache.get(slot):
        for model in (RefreshToken, DeviceToken, AccessToken):
            for token in list(model.objects.filter(user=user)):
                if not made_later(getattr(token, "auth_time", None), at):
                    token.delete()
        cache.set(slot, True, 2 * 86400)
    names = [name for name, row in chats_of(user).items() if row[2] <= int(at) + LATER_SECONDS]
    if newer or len(names) < len(chats_of(user)):       # also where that newer session is over by now: its chat may go on
        # A chat sign-in from before anything was remembered has no key here, so it cannot be said that all is done.
        known = not SETTINGS["chat"] or remembering_since() <= time.time() - CHAT_SECONDS
        return ended, tell_chats(user, names) and known
    told = tell_chat(user)
    if told:
        keep_chats(user, drop=names)
    return ended, told


def end_others(user, at):
    """Every session of the person but those made with the phone's key on the phone, and what each opened; also the tokens and the
    chat sign-ins whose session is over: authentik keeps the time of the login in a token, so its login event says which device
    it was. (how many, whether that is all.) A sign-in whose event is missing or cannot be read is kept and said, never guessed:
    it could be the phone's."""
    import time
    from authentik.core.models import AuthenticatedSession
    from authentik.events.models import Event
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    ended, whole = 0, True
    for auth in list(AuthenticatedSession.objects.filter(user=user).select_related("session")):
        try:
            event = get_login_event(auth)
        except Exception:
            event = None
        if event is None:
            whole = False
            continue
        if on_the_phone(event) or made_later(getattr(event, "created", None), at):
            continue
        keep_chats(user, session_row(auth, at))
        end_session(auth)
        ended += 1
    for model in (RefreshToken, DeviceToken, AccessToken):
        for token in list(model.objects.filter(user=user, session__isnull=True)):
            moment = getattr(token, "auth_time", None)
            if made_later(moment, at):
                continue
            event = Event.objects.filter(action="login", user__pk=user.pk, created=moment).first() if moment is not None else None
            if event is None:
                whole = False
            elif not on_the_phone(event):
                token.delete()
    live = {str(auth.uuid) for auth in AuthenticatedSession.objects.filter(user=user)}
    over = {name: row for name, row in chats_of(user).items() if name not in live and row[2] <= int(at) + LATER_SECONDS}
    whole = whole and all(row[1] is not None for row in over.values())
    if SETTINGS["chat"] and remembering_since() > time.time() - CHAT_SECONDS:
        whole = False       # a chat sign-in from before this was remembered may still be open
    return ended, tell_chats(user, [name for name, row in over.items() if row[1] is False]) and whole


def end_what_is_not_allowed(user, everything=False):
    """End every session of the person that no gate and no key of the phone app made, and the tokens given through it.
    `everything` (when the switch is turned on and at a pass's end): also the tokens
    whose session is over: only what the app made with its key at the ERP or chat stays; its mail asks for a sign-in once."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    ended = 0
    for auth in AuthenticatedSession.objects.filter(user=user).select_related("session"):
        try:
            event = get_login_event(auth)
            if login_allowed(event) and not gate_of(getattr(event, "client_ip", None)):
                end_browser_tokens(user, auth, everything)
            if login_allowed(event) or apple_allowed(user, event.context.get("auth_method_args"), agent_of(event)):
                continue
        except Exception:
            pass
        key = end_session(auth)
        ended += 1
        if key and not everything:
            tell_chat(user, key)
    if everything:
        for model in (RefreshToken, DeviceToken, AccessToken):
            for token in list(model.objects.filter(user=user, session__isnull=True)):
                if not (app_made(token) and getattr(getattr(token, "provider", None), "client_id", None) not in SETTINGS["app_returns"]):
                    token.delete()
    return ended


def note(http, user, **values):
    """One line in authentik's own event log; never in the way of the decision."""
    try:
        from authentik.events.models import Event
        event = Event.new("browser_block", app="browser-block", **values)
        event.from_http(http, user=user) if http is not None else event.save()
    except Exception:
        pass


def refuse_login(request):
    """Before a login stage: true shows the refusal."""
    import time
    from authentik.root.middleware import ClientIPMiddleware
    context = request.context
    http = request.http_request
    user = context.get("pending_user") or request.user
    mark = mark_of(user)
    if mark is None:
        return False
    text = SETTINGS["texts"]["desktop"]
    try:
        now = int(time.time())
        if pass_lives(mark, now) or gate_of(ClientIPMiddleware.get_client_ip(http)):
            return False
        plan = context.get("flow_plan")
        args, agent = (plan.context if plan is not None else context).get("auth_method_args"), http.META.get("HTTP_USER_AGENT")
        if own_key(args):
            return False
        if apple_allowed(user, args, agent):
            note(http, user, result="apple", where="login", device=apple_kind(agent))
            return False
        text = text_for(mark, http, now)
        plan.context["deny_message"] = text
    except Exception:
        pass
    note(http, user, result="refused", where="login", text=text)
    return True


def refuse_application(request, message):
    """On an authorization flow: true refuses the application's sign-in (the binding is negated), and the session ends."""
    import time
    from authentik.root.middleware import ClientIPMiddleware
    http, user = request.http_request, request.user
    owner, params = acting(http, user), request.context.get("goauthentik.io/providers/oauth2/params")
    # Whether the switch is on or not. The ERP refuses it itself, with the person's name, and tells the owner at once.
    if owner is not None and getattr(params, "client_id", None) not in SETTINGS["erp_clients"]:
        message(SETTINGS["texts"]["acting"])
        note(http, user, result="refused", where="acting", by=owner.username)
        note_acting(owner, user)
        return True
    remember_chat(http, user)
    mark = mark_of(user)
    if mark is None:
        return False
    text = SETTINGS["texts"]["desktop"]
    try:
        from authentik.events.signals import get_login_event
        now = int(time.time())
        if pass_lives(mark, now):
            return False
        event = get_login_event(http)
        if login_allowed(event):
            gate = gate_of(getattr(event, "client_ip", None))
            # A session made behind a gate works only behind the same gate: a cookie carried elsewhere opens nothing.
            if gate is None:
                if for_the_app(request.context):
                    return False
                text = SETTINGS["texts"]["phone"]
                message(text)
                note(http, user, result="refused", where="application", text=text)
                return True       # the session stays: the app's own sign-ins hang on it
            if gate == gate_of(ClientIPMiddleware.get_client_ip(http)):
                return False
        if event is not None and apple_allowed(user, event.context.get("auth_method_args"), http.META.get("HTTP_USER_AGENT")):
            return False
        text = text_for(mark, http, now)
    except Exception:
        pass
    message(text)
    note(http, user, result="refused", where="application", text=text)
    try:
        from django.contrib.auth import logout
        end_what_is_not_allowed(user)
        logout(http)
    except Exception:
        pass
    return True


SWEEP_SECONDS = 8     # one call's share; the ERP waits 15 seconds for an answer and asks again each minute


def for_everybody(on, by, apple=()):
    """The switch, and with it the end of what is open and not allowed: once for each person after each switching on. (why it is not
    whole yet or None, how many sessions ended.) What is not ended yet opens no application anyway (`refuse_application`)."""
    import time
    from datetime import datetime, timezone
    from django.db import transaction
    from authentik.core.models import Group, User

    def held():
        return Group.objects.select_for_update().filter(name=SETTINGS["state"]).first()

    def keep(row, state):
        row.attributes = {**(row.attributes or {}), ATTRIBUTE: state}
        row.save(update_fields=["attributes"])

    with transaction.atomic():
        row = held() or Group.objects.create(name=SETTINGS["state"], is_superuser=False, attributes={})
        state = (row.attributes or {}).get(ATTRIBUTE)
        state = dict(state) if isinstance(state, dict) else {}
        if (state.get("on") is True) != on:
            state = {"on": on, "since": datetime.now(timezone.utc).isoformat(), "by": by, "after": 0, "again": [], "owed": []}
            keep(row, state)
        if on:
            # A device's exception that is over, or a member who left the group: what they have open is looked at once more.
            members = [u.pk for u in User.objects.filter(groups__name=SETTINGS["apple_group"])] if SETTINGS["apple_group"] else []
            before = state.get("members", [])
            look = before if set(state.get("apple", [])) - set(apple) else [pk for pk in before if pk not in members]
            newer = {**state, "apple": sorted(apple), "members": members, "again": sorted({*state.get("again", []), *look})}
            if newer != state:
                state = newer
                keep(row, state)
    if not on:
        return None, 0
    if not ACTIVE:
        return "off-here", 0
    start, now, ended, chat, full = time.time(), int(time.time()), 0, True, True
    done = set()
    after, again, owed = state.get("after", 0), list(state.get("again", [])), list(state.get("owed", []))
    people = [p for p in User.objects.all().order_by("pk") if p.type in ("internal", "external") and (p.pk > after or p.pk in again or p.pk in owed)]
    for person in people:
        if time.time() - start > SWEEP_SECONDS:
            full = False
            break
        try:
            mark = (person.attributes or {}).get(ATTRIBUTE)
            if (person.username not in SETTINGS["exempt"] or administrator(person)) and not pass_lives(mark, now) and not outside_reader(person):
                if person.pk > after or person.pk in again:
                    ended += end_what_is_not_allowed(person, everything=True)
                chat = chat and bool(tell_chat(person))       # one failure is enough to wait
                if not chat and person.pk not in owed:
                    owed.append(person.pk)
            if chat and person.pk in owed:
                owed.remove(person.pk)
            if person.pk in again:
                again.remove(person.pk)
                done.add(person.pk)
        except Exception:
            if person.pk not in again:
                again.append(person.pk)
        after = max(after, person.pk)
    with transaction.atomic():
        row = held()
        now_there = (row.attributes or {}).get(ATTRIBUTE) if row is not None else None
        if isinstance(now_there, dict) and now_there.get("on") is True and now_there.get("since") == state["since"]:
            keep(row, {**now_there, "after": after, "again": sorted({*again, *now_there.get("again", [])} - done), "owed": owed})
    return ("more" if not full else "again" if again else "chat" if owed else None), ended


def command(request, message):
    """The ERP's call. Anything else that evaluates the application (a library, a policy test) is refused. The ERP's account is
    answered `passing` only; authentik shows the messages to administrators."""
    import re
    import time
    from datetime import datetime, timezone
    from django.db import transaction
    from authentik.core.models import Application, User
    http, obj = request.http_request, request.obj
    if (http is None or request.context.get("flow_plan") is not None or not isinstance(obj, Application) or obj.slug != SETTINGS["app"]
            or not str(getattr(http, "path", "")).endswith("/core/applications/" + obj.slug + "/check_access/")):
        return False
    caller, query = getattr(http, "user", None), getattr(http, "GET", {})
    # This address answers GET only, and any other call would need more rights for the ERP's account. So the header is the lock: a link or a
    # page of another site can carry somebody's cookie, never this header. An empty one leaves the session as who asks, so it is none.
    scheme, _, token = str(http.META.get("HTTP_AUTHORIZATION", "")).partition(" ")
    if not (scheme.lower() == "bearer" and token.strip() and caller is not None and getattr(caller, "is_authenticated", False) and caller.is_active
            and caller.type == "service_account" and not administrator(caller)
            and caller.all_groups().filter(name=SETTINGS["caller_group"]).exists()):
        message("BROWSER_BLOCK_REFUSED caller")
        return False
    action, reason, until = str(query.get("action", "")), str(query.get("reason", "")).strip(), str(query.get("until", "0"))
    number = str(query.get("person", ""))
    sessions, at = str(query.get("sessions", "")), str(query.get("at", ""))
    code, ended, person, now = None, 0, None, int(time.time())
    if action not in ("everybody", "nobody", "pass", "end", "mine", "gate"):
        code = "action"
    elif not reason or len(reason) > 280:
        code = "reason"
    elif not (until.isascii() and until.isdigit() and len(until) < 12 and int(until) <= now + PASS_SECONDS):
        code = "until"
    elif action in ("everybody", "nobody"):
        code, ended = for_everybody(action == "everybody", caller.username, [k for k in ("phone", "mac") if k in str(query.get("apple", "")).split(",")])
    elif action == "gate":
        # Before the switch: did a login come through this gate lately, by the addresses kept here? One wrong address would shut out
        # everybody behind it. `used`: whether the ERP saw thin clients; without any, no gate for them is needed.
        from datetime import timedelta
        from authentik.events.models import Event
        gate = str(query.get("gate", ""))
        addresses = SETTINGS[gate] if gate in ("thin", "desktop") else []
        seen = bool(addresses) and Event.objects.filter(action="login", client_ip__in=addresses,
                                                        created__gte=datetime.now(timezone.utc) - timedelta(days=GATE_DAYS)).exists()
        code = None if ACTIVE and (seen or gate == "thin" and not addresses and query.get("used") == "0") else "gate"
    elif not (number.isascii() and number.isdigit() and len(number) < 12):
        code = "person"
    elif action == "mine":
        # Before the switch: would the session the owner uses now be let in by the addresses kept here? Off here: nothing would hold.
        from authentik.core.models import AuthenticatedSession
        from authentik.events.signals import get_login_event
        auth = AuthenticatedSession.objects.filter(user__pk=int(number), uuid=sessions).first() if re.fullmatch("[0-9a-f-]{36}", sessions) else None
        event = get_login_event(auth) if auth is not None else None
        code = None if ACTIVE and login_allowed(event) and gate_of(getattr(event, "client_ip", None)) else "gate"
    elif action == "end":
        one = "[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
        whole = {"all": end_everything, "others": end_others, "unlocks": end_unlocks}.get(sessions) if at.isascii() and at.isdigit() and len(at) < 12 else None
        person = User.objects.filter(pk=int(number)).first()
        if person is None or person.type not in ("internal", "external"):
            code = "person"
        elif not whole and not re.fullmatch(one + "(?:," + one + "){0,49}", sessions):
            code = "sessions"
        else:
            ended, told = whole(person, at) if whole else end_named(person, sessions.split(","))
            code = None if told else "chat"
    else:
        with transaction.atomic():
            person = User.objects.select_for_update().filter(pk=int(number)).first()
            if person is None or person.type not in ("internal", "external"):
                code = "person"
            else:
                attributes = dict(person.attributes or {})
                before = attributes.pop(ATTRIBUTE, None)
                before = before if isinstance(before, dict) else {}
                live = pass_lives({"until": int(until)}, now)
                mark = attributes[ATTRIBUTE] = {"since": datetime.now(timezone.utc).isoformat(), "until": int(until), "by": caller.username,
                                                "reason": reason, "ended": not live and before.get("ended") is True,
                                                "chat": not live and before.get("chat") is True}
                person.attributes = attributes
                person.save(update_fields=["attributes"])
        if code is None and not live and mark_of(person) is not None:
            # Once, at each pass's end; a chat that did not answer is asked again by the ERP's next call.
            ended = end_what_is_not_allowed(person, everything=not mark["ended"])
            done = {"ended": True, "chat": mark["chat"] or tell_chat(person)}
            with transaction.atomic():
                person = User.objects.select_for_update().filter(pk=person.pk).first()
                attributes = dict(person.attributes or {})
                if attributes.get(ATTRIBUTE) == mark:
                    attributes[ATTRIBUTE] = {**mark, **done}
                    person.attributes = attributes
                    person.save(update_fields=["attributes"])
            if not done["chat"]:
                code = "chat"
    if code:
        message("BROWSER_BLOCK_REFUSED " + code)
        note(http, person or caller, result="refused", where="command", code=code, command=action[:20])
        return False
    message("BROWSER_BLOCK_OK")
    note(http, person, result="accepted", where="command", command=action, reason=reason, until=int(until), ended=ended)
    return True
'''

CALLS = {
    'login': 'return refuse_login(request)\n',
    'application': 'return refuse_application(request, ak_message)\n',
    'command': 'return command(request, ak_message)\n',
}


def names(profile):
    base = profile['name']
    return {'login': f'{base}-login', 'application': f'{base}-application', 'command': f'{base}-command',
            'stage': f'{base}-refused', 'app': f'{base}-commands', 'state': f'{base}-everybody'}


def expression(profile, kind, active=True):
    settings = {'thin': sorted(profile['thin_gate_addresses']), 'desktop': sorted(profile['desktop_gate_addresses']),
                'caller_group': profile['caller_group'], 'app': names(profile)['app'], 'texts': TEXTS,
                'erp_clients': sorted(profile['erp_clients']), 'app_returns': profile['app_returns'], 'chat': profile['chat'], 'exempt': sorted(profile['exempt']), 'apple_group': profile['apple_group'], 'outside': profile['outside_readers'], 'state': names(profile)['state']}
    return f'{HEAD}ACTIVE = {bool(active)!r}\nSETTINGS = {settings!r}\n{RULE}\n{CALLS[kind]}'


def checked(profile):
    """The profile, or ValueError naming every problem."""
    problems, p = [], {'name': 'browser-block', 'chat': None, 'ends_otherwise': {}, 'no_sign_in': {}, 'exempt': {}, 'apple_group': '', 'outside_readers': None, **profile}
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key in ('thin_gate_addresses', 'desktop_gate_addresses'):
        try:
            p[key] = [str(ipaddress.ip_address(a)) for a in p.get(key, []) if isinstance(a, str) or 1 / 0]
        except (TypeError, ValueError, ZeroDivisionError):
            problems.append(f'{key}: single addresses, no networks')
            p[key] = []
    if not p['desktop_gate_addresses']:
        problems.append('desktop_gate_addresses: the Windows clients could not sign in')
    if set(p['thin_gate_addresses']) & set(p['desktop_gate_addresses']):
        problems.append('desktop_gate_addresses: never a thin clients\' gate, or "thin client only" would let Windows clients in')
    if not isinstance(p.get('caller_group'), str) or not p['caller_group'].strip():
        problems.append('caller_group: the group of the ERP\'s service account')
    if not isinstance(p.get('erp_clients'), list) or not p['erp_clients'] or not all(isinstance(v, str) and v for v in p['erp_clients']):
        problems.append('erp_clients: the client ids of the ERP and of its gateway; without them the phone app could not sign in')
        p['erp_clients'] = []
    if not isinstance(p.get('app_returns'), dict) or not all(isinstance(v, list) and v and all(isinstance(a, str) and a.startswith('https://') for a in v)
                                                             for v in p['app_returns'].values()):
        problems.append('app_returns: {client id of mail: [the address that opens the phone app]}, or {} without mail in the app')
        p['app_returns'] = {}
    if set(p['erp_clients']) & set(p['app_returns']):
        problems.append('app_returns: never a client of the ERP')
    chat = p['chat']
    if chat is not False and not (isinstance(chat, dict) and set(chat) == {'client_id', 'issuer', 'logout_uri'} and all(isinstance(v, str) and v for v in chat.values())
                                 and re.fullmatch(r'https://[^/?#]+/upstream/backchannel-logout/[0-9A-HJKMNP-TV-Z]{26}', chat['logout_uri'])):
        problems.append('chat: client_id, issuer and logout_uri (https://<chat-auth host>/upstream/backchannel-logout/<UPSTREAM_ID>), or false where this '
                        'site has no chat')
    if not isinstance(p['ends_otherwise'], dict) or not all(isinstance(v, str) and v.strip() for v in p['ends_otherwise'].values()):
        problems.append('ends_otherwise: {client id: why}')
    if not isinstance(p['no_sign_in'], dict) or not all(isinstance(v, str) and v.strip() for v in p['no_sign_in'].values()):
        problems.append('no_sign_in: {client id: why}')
    if not isinstance(p['exempt'], dict) or not all(isinstance(v, str) and v.strip() for v in p['exempt'].values()):
        problems.append('exempt: {user name: why}')
    if not isinstance(p['apple_group'], str):
        problems.append('apple_group: the name of the Apple exception group, or nothing')
    outside = p['outside_readers']
    if outside is not None and not (isinstance(outside, dict) and set(outside) == {'group', 'staff'} and isinstance(outside['group'], str) and outside['group'].strip()
                                    and isinstance(outside['staff'], list) and outside['staff'] and all(isinstance(v, str) and v.strip() for v in outside['staff'])
                                    and outside['group'] not in [*outside['staff'], p['apple_group'], p.get('caller_group')]):
        problems.append('outside_readers: {group: a group of its own, staff: [every group of the staff]}, as in outside-reader/, or nothing')
    if not isinstance(p['name'], str) or not NAME.fullmatch(p['name']):
        problems.append('name: small letters, digits and "-"')
    if problems:
        raise ValueError('; '.join(problems))
    return p


# ---------- the live state ----------

def _login_bindings():
    from authentik.flows.models import FlowStageBinding
    from authentik.stages.user_login.models import UserLoginStage
    logins = set(UserLoginStage.objects.all().values_list('pk', flat=True))
    return [b for b in FlowStageBinding.objects.all().select_related('target').order_by('order') if b.stage_id in logins]


def _deny_stages():
    from authentik.stages.deny.models import DenyStage
    return set(DenyStage.objects.all().values_list('pk', flat=True))


def _authorization_flows():
    from authentik.core.models import Provider
    from authentik.flows.models import Flow
    flows = {f.pk: f for f in Flow.objects.filter(designation='authorization')}
    for provider in Provider.objects.exclude(authorization_flow=None).select_related('authorization_flow'):
        flows[provider.authorization_flow.pk] = provider.authorization_flow
    return sorted(flows.values(), key=lambda f: f.slug)


DEVICE_WRITE = 'method_args[DEVICE_CLAIM]'     # the line of app-keys/app_keys.py that writes the device into the login


def _writes_device(binding):
    """Whether a policy of this stage binding is the app-keys rule, which names the device (P173)."""
    from authentik.policies.models import PolicyBinding
    return any(DEVICE_WRITE in (getattr(b.policy, 'expression', None) or '') for b in PolicyBinding.objects.filter(target=binding, enabled=True))


def _steps_before(login, ours):
    """The orders of this flow's other steps before the login stage, and the last one that says who or with which device."""
    from authentik.flows.models import FlowStageBinding
    denies = _deny_stages()
    others = [b for b in FlowStageBinding.objects.filter(target=login.target) if b.order < login.order and (ours is None or b.pk != ours.pk)]
    return {b.order for b in others}, max([b.order for b in others if b.stage_id not in denies or _writes_device(b)], default=-1)


def _place(login, ours):
    """The free order nearest before the login stage and after every step that says who or with which device; None: there is none."""
    taken, least = _steps_before(login, ours)
    return next((order for order in range(login.order - 1, least, -1) if order not in taken), None)


def _in_place(profile, login, ours):
    return ours is not None and _login_binding_ok(profile, ours) and _steps_before(login, ours)[1] < ours.order < login.order


def _policies(profile):
    from authentik.policies.expression.models import ExpressionPolicy
    return {kind: ExpressionPolicy.objects.filter(name=names(profile)[kind]).first() for kind in CALLS}


def _look(profile):
    """(problems, changes): what is not as the profile wants it. A problem stops apply."""
    from authentik.core.models import Application, Group, User
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.models import PolicyBinding
    from authentik.providers.oauth2.models import OAuth2Provider
    from authentik.stages.deny.models import DenyStage
    n, problems, changes = names(profile), [], []
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != profile['expect_base_url'].rstrip('/'):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if not Group.objects.filter(name=profile['caller_group']).exists():
        problems.append(f'no group {profile["caller_group"]!r}: the ERP could switch nothing')
    elif not any(u.all_groups().filter(name=profile['caller_group']).exists()       # as `command` asks
                 and not (u.is_superuser or u.all_groups().filter(name='authentik Admins').exists())
                 for u in User.objects.filter(is_active=True, type='service_account')):
        problems.append(f'nobody in the group {profile["caller_group"]!r} may call: it needs an active service account (type '
                        'service_account) that is no administrator; without one every call of the ERP is refused')
    for name in sorted(profile['exempt']):
        account = User.objects.filter(username=name).first()
        if account is None or account.is_superuser or account.all_groups().filter(name__in=['authentik Admins', profile['caller_group']]).exists():
            problems.append(f'exempt: {name!r} is no account, or an administrator or the ERP\'s own account, which are never exempt')
    for name in [profile['outside_readers']['group'], *profile['outside_readers']['staff']] if profile['outside_readers'] else []:
        if not Group.objects.filter(name=name).exists():
            problems.append(f'no group {name!r} (outside_readers): apply outside-reader/ first')
    if profile['apple_group'] and not Group.objects.filter(name=profile['apple_group']).exists():
        problems.append(f'no group {profile["apple_group"]!r}: nobody would have the Apple exception')
    providers = {p.client_id: p for p in OAuth2Provider.objects.all()}
    for client in [*profile['erp_clients'], *profile['app_returns']]:
        if client not in providers:
            problems.append(f'no application has the client id {client!r} (erp_clients, app_returns): the phone app could not sign in there')
    for client, returns in profile['app_returns'].items():
        for missing in set(returns) - {getattr(uri, 'url', uri) for uri in getattr(providers.get(client), 'redirect_uris', None) or returns}:
            problems.append(f'{client} does not return to {missing} (app_returns)')
    chats = {p.client_id for p in providers.values() for uri in getattr(p, 'redirect_uris', None) or [] if '/upstream/callback/' in str(getattr(uri, 'url', uri))}
    if chats and not profile['chat']:
        problems.append(f'chat is false, but {", ".join(sorted(chats))} returns to a chat sign-in service')
    elif profile['chat'] and profile['chat']['client_id'] not in providers:
        problems.append(f'no application has the client id {profile["chat"]["client_id"]!r} (chat)')
    policies = _policies(profile)
    for kind, policy in policies.items():
        if policy is not None and not policy.expression.startswith(HEAD):
            problems.append(f'a policy {policy.name} exists that this tool did not make')
        elif policy is None or policy.expression != expression(profile, kind) or policy.execution_logging:
            changes.append(f'{"make" if policy is None else "renew"} the policy {n[kind]}')
    stage = DenyStage.objects.filter(name=n['stage']).first()
    if stage is None or stage.deny_message != TEXTS['desktop']:
        changes.append(f'{"make" if stage is None else "renew"} the deny stage {n["stage"]}')
    logins = _login_bindings()
    if not logins:
        problems.append('no flow logs anyone in: nothing to bind')
    if not any(_writes_device(b) for b in FlowStageBinding.objects.filter(target__in=[b.target for b in logins])):
        problems.append('no sign-in flow names the device (app-keys, P173): the phone app of everybody would be refused')
    for login in logins:
        ours = FlowStageBinding.objects.filter(target=login.target, stage=stage).first() if stage else None
        if not _in_place(profile, login, ours):
            changes.append(f'{login.target.slug}: the refusal right before the login stage')
            if _place(login, ours) is None:
                problems.append(f'{login.target.slug}: no free place between the step that names the device and the login stage; give the '
                                'login stage a higher order')
    for flow in _authorization_flows():
        others = PolicyBinding.objects.filter(target=flow, enabled=True).exclude(policy=policies['application']) if policies['application'] \
            else PolicyBinding.objects.filter(target=flow, enabled=True)
        if others.exists() and flow.policy_engine_mode != 'all':
            problems.append(f'{flow.slug} has other policies in mode {flow.policy_engine_mode!r}: ours must hold on its own (mode all)')
        if flow.policy_engine_mode != 'all' or not _flow_binding_ok(policies['application'], flow):
            changes.append(f'{flow.slug}: the check on the application\'s sign-in')
    app = Application.objects.filter(slug=n['app']).first()
    if app is None or app.provider_id or app.policy_engine_mode != 'all' or not policies['command'] \
            or [(b.policy_id, b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=app)] \
            != [(policies['command'].pk, True, False, False)]:
        changes.append(f'the application {n["app"]} for the ERP\'s calls')
    if _policy_cache_seconds():
        problems.append('authentik keeps policy results (AUTHENTIK_CACHE__TIMEOUT_POLICIES is not 0): an ended pass would go on')
    return problems, changes


def _keeps_its_own_session(profile):
    """The applications this sign-in service cannot tell that a session is over. Not a fault of ours, so apply goes on; look at
    how each one ends and write that into `ends_otherwise`."""
    from authentik.providers.oauth2.models import OAuth2Provider
    chat, out = (profile['chat'] or {}).get('client_id'), []
    providers = list(OAuth2Provider.objects.all())
    for provider in providers:
        if not provider.logout_uri and provider.client_id != chat and provider.client_id not in profile['ends_otherwise']:
            out.append(f'{provider.name} ({provider.client_id}): no logout address; a browser signed in there may stay so')
    return out


# The ways to a token that run an authorization flow, and with it our check, or that only renew what one gave.
THROUGH_A_SIGN_IN = {'authorization_code', 'implicit', 'hybrid', 'refresh_token', 'urn:ietf:params:oauth:grant-type:device_code'}


def _opens_without_a_sign_in(profile):
    """The applications that may give a token for a user name and an app password, which any account can make for itself in this
    service: no flow is known to run then, so our check would not either. Take those grant types away, or say in `no_sign_in` why
    it does no harm."""
    from authentik.providers.oauth2.models import OAuth2Provider
    out = []
    for provider in OAuth2Provider.objects.all():
        grants = set(getattr(provider, 'grant_types', None) or [])
        if (not grants or grants - THROUGH_A_SIGN_IN) and provider.client_id not in profile['no_sign_in']:
            out.append(f'{provider.name} ({provider.client_id}): may give a token without a sign-in ({", ".join(sorted(grants - THROUGH_A_SIGN_IN)) or "it names no grant types"})')
    return out


def _chat_not_reached(profile):
    """[] when chat's sign-in service answers here, at the address and ID of the profile. It is sent something that is no logout
    token, which it refuses (400) and which ends nothing; a wrong ID is 404. Not a problem for apply: it may be down just now."""
    if not profile['chat']:
        return []
    try:
        from authentik.lib.utils.http import get_http_session
        answer = get_http_session().post(profile['chat']['logout_uri'], data={'logout_token': 'check'}, timeout=5, allow_redirects=False).status_code
    except Exception as error:
        answer = type(error).__name__
    return [] if answer == 400 else [f'chat: its sign-in service does not answer from here as it should ({answer}, not 400): nothing could end chat']


def _policy_cache_seconds():
    from authentik.lib.config import CONFIG
    return CONFIG.get_int('cache.timeout_policies')


def _login_binding_ok(profile, binding):
    from authentik.policies.models import PolicyBinding
    policy = _policies(profile)['login']
    return bool(policy) and not binding.evaluate_on_plan and binding.re_evaluate_policies and binding.policy_engine_mode == 'all' and [
        (b.policy_id, b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=binding)] == [(policy.pk, True, False, False)]


def _flow_binding_ok(policy, flow):
    from authentik.policies.models import PolicyBinding
    return bool(policy) and [(b.enabled, b.negate, b.failure_result) for b in PolicyBinding.objects.filter(target=flow, policy=policy)] == [(True, True, True)]


def plan(profile):
    profile = checked(profile)
    problems, changes = _look(profile)
    return {'problems': problems, 'changes': changes, 'stay_signed_in': _keeps_its_own_session(profile), 'no_sign_in': _opens_without_a_sign_in(profile),
            'chat': _chat_not_reached(profile)}


def check(profile):
    """[] when everything is in place. Run it after every change of a flow, a provider or authentik's version."""
    profile = checked(profile)
    problems, changes = _look(profile)
    return problems + changes + _keeps_its_own_session(profile) + _opens_without_a_sign_in(profile) + _chat_not_reached(profile)


# ---------- changing it ----------

def apply(profile, receipt_path):
    from django.db import transaction
    from authentik.core.models import Application
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    p = checked(profile)
    n = names(p)
    receipt = Path(receipt_path)
    problems, todo = _look(p)
    if problems:
        raise RuntimeError('; '.join(problems))
    if receipt.exists():                      # a rerun keeps the first before-state
        said = json.loads(receipt.read_text(encoding='utf-8'))
        if (said['for'], said['name']) != (p['expect_base_url'], p['name']):
            raise RuntimeError('the receipt was written for another sign-in service')
        modes = said['modes']
    else:
        said, modes = {'for': p['expect_base_url'], 'name': p['name']}, {}
        receipt.touch(mode=0o600)
    for flow in _authorization_flows():
        modes.setdefault(flow.slug, flow.policy_engine_mode)
    receipt.write_text(json.dumps({**said, 'modes': modes}, indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        policies = {kind: ExpressionPolicy.objects.update_or_create(name=n[kind], defaults={
            'expression': expression(p, kind), 'execution_logging': False})[0] for kind in CALLS}
        stage, _ = DenyStage.objects.update_or_create(name=n['stage'], defaults={'deny_message': TEXTS['desktop']})
        flows = {b.target.pk for b in _login_bindings()}
        for stale in FlowStageBinding.objects.filter(stage=stage).exclude(target__in=flows):
            stale.delete()
        for login in _login_bindings():
            ours = FlowStageBinding.objects.filter(target=login.target, stage=stage).first()
            if _in_place(p, login, ours):
                continue
            order = _place(login, ours)
            if ours is not None:
                ours.delete()                 # its policy bindings go with it
            binding = FlowStageBinding.objects.create(target=login.target, stage=stage, order=order, evaluate_on_plan=False,
                                                      re_evaluate_policies=True, policy_engine_mode='all')
            # An error lets pass: the policy itself refuses when something breaks while the switch is on.
            PolicyBinding.objects.create(target=binding, policy=policies['login'], order=0, enabled=True, negate=False, failure_result=False)
        for flow in _authorization_flows():
            if flow.policy_engine_mode != 'all':
                flow.policy_engine_mode = 'all'
                flow.save(update_fields=['policy_engine_mode'])
            if not _flow_binding_ok(policies['application'], flow):
                PolicyBinding.objects.filter(target=flow, policy=policies['application']).delete()
                last = PolicyBinding.objects.filter(target=flow).order_by('-order').first()
                # Negated: "refused" is true, so an empty or broken answer lets pass, as failure_result does.
                PolicyBinding.objects.create(target=flow, policy=policies['application'], order=last.order + 1 if last else 0,
                                             enabled=True, negate=True, failure_result=True)
        app, _ = Application.objects.update_or_create(slug=n['app'], defaults={
            'name': 'Browser block: the ERP\'s calls', 'provider': None, 'meta_launch_url': '', 'policy_engine_mode': 'all'})
        PolicyBinding.objects.filter(target=app).delete()
        PolicyBinding.objects.create(target=app, policy=policies['command'], order=0, enabled=True, negate=False, failure_result=False)
        _forget_plans()
        left = sum(_look(p), [])
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    _forget_plans()
    return todo


def _forget_plans():
    """authentik keeps planned flows: without this the old plan, without the refusal, would be used until it runs out."""
    from django.core.cache import cache
    keys = cache.keys('goauthentik.io/flows/planner/*') if hasattr(cache, 'keys') else []
    if keys:
        cache.delete_many(keys)


def rollback(receipt_path):
    from django.db import transaction
    from authentik.core.models import Application, Group
    from authentik.flows.models import FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.stages.deny.models import DenyStage
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != said['for'].rstrip('/'):
        raise RuntimeError('the receipt was written for another sign-in service')
    n = names(said)
    with transaction.atomic():
        for name in marked():
            unmark(name)
        for group in Group.objects.filter(name=n['state']):
            group.delete()
        for app in Application.objects.filter(slug=n['app']):
            app.delete()
        for stage in DenyStage.objects.filter(name=n['stage']):
            for binding in FlowStageBinding.objects.filter(stage=stage):
                binding.delete()
            stage.delete()
        for flow in _authorization_flows():
            others = PolicyBinding.objects.filter(target=flow).exclude(policy__name=n['application'])
            if not others.exists() and said['modes'].get(flow.slug, flow.policy_engine_mode) != flow.policy_engine_mode:
                flow.policy_engine_mode = said['modes'][flow.slug]
                flow.save(update_fields=['policy_engine_mode'])
        for kind in CALLS:
            for policy in ExpressionPolicy.objects.filter(name=n[kind]):
                policy.delete()               # its bindings go with it
    _forget_plans()
    return 'rolled back'


# ---------- the way back, from the server ----------

def marked():
    from authentik.core.models import User
    return sorted(u.username for u in User.objects.all() if (u.attributes or {}).get(ATTRIBUTE))


KINDS = (('iPhone|iPod', 'iPhone'), ('iPad', 'iPad'), ('Android.*Mobile', 'Android phone'), ('Android', 'Android tablet'), ('Windows', 'Windows PC'),
         ('Macintosh', 'Mac or iPad'), ('CrOS|Linux|X11', 'Linux PC'))      # as in the ERP's portal/browser_block.py
APPLE_KINDS = ('iPhone', 'iPad', 'Mac or iPad')


def kind_of(agent):
    return next((name for sign, name in KINDS if re.search(sign, str(agent or ''))), 'not known')


def browser_only(profile, days=30):
    """Read only, before the switch. `refused`: the active people whose every login of these days would have been refused, in any
    application, {user name: {logins, last, devices}}, those of the Apple group not among them where their exception covers it;
    `apple_only`: who used nothing but Apple devices, and whether they are in the group; `group_without_apple`: who is in the
    group and used none. It reads the login events, so it sees no further back than they are kept."""
    from datetime import datetime, timedelta, timezone
    from authentik.core.models import User
    from authentik.events.models import Event
    profile, space, found, allowed = checked(profile), {}, {}, set()
    exec(compile(expression(profile, 'login').rpartition('\nreturn ')[0], 'rule', 'exec'), space)
    since = datetime.now(timezone.utc) - timedelta(days=days)
    members = {u.pk for u in User.objects.filter(groups__name=profile['apple_group'])} if profile['apple_group'] else set()
    for event in Event.objects.filter(action='login', created__gte=since).order_by('created'):
        pk = event.user.get('pk')
        args = (event.context or {}).get('auth_method_args')
        if space['login_allowed'](event) or pk in members and isinstance(args, dict) and args.get('unformat_device') == 'apple' \
                and space['apple_kind'](space['agent_of'](event)):
            allowed.add(pk)
        row = found.setdefault(pk, {'logins': 0, 'last': None, 'devices': {}})
        kind = kind_of(space['agent_of'](event))
        row['logins'] += 1
        row['last'] = event.created.isoformat()
        row['devices'][kind] = row['devices'].get(kind, 0) + 1
    people = [u for u in User.objects.filter(is_active=True).order_by('username') if u.type in ('internal', 'external') and u.username not in profile['exempt']]
    apple = {u.pk: {kind in APPLE_KINDS for kind in found[u.pk]['devices']} for u in people if u.pk in found}
    return {'refused': {u.username: found[u.pk] for u in people if u.pk in found and u.pk not in allowed},
            'apple_only': {u.username: {'in_group': u.pk in members, 'devices': found[u.pk]['devices']} for u in people if apple.get(u.pk) == {True}},
            'group_without_apple': [u.username for u in people if u.pk in members and True not in apple.get(u.pk, ())]}


def end_old_chats(profile):
    """Optional, by the operator, never by itself: every person's chat sign-ins end once, the phones' too, so none is left that
    nobody remembers. Answers the people whose chat did not answer: run it again until there are none."""
    from authentik.core.models import User
    profile, space = checked(profile), {}
    if not profile['chat']:
        return []
    exec(compile('SETTINGS = ' + repr({'chat': profile['chat']}) + '\n' + RULE, 'rule', 'exec'), space)
    left = [user.username for user in User.objects.filter(is_active=True) if user.type in ('internal', 'external') and not space['tell_chat'](user)]
    if not left:
        space['remembering_since'](known=True)
    return left


def logins_missing():
    """Read-only, for the test site and after an update of authentik: how many sessions have no login event, and how many tokens
    whose session is over match none. Both must be 0: the kill switch keeps such a sign-in and says that it is not done."""
    from authentik.core.models import AuthenticatedSession
    from authentik.events.models import Event
    from authentik.events.signals import get_login_event
    from authentik.providers.oauth2.models import DeviceToken, RefreshToken
    sessions = list(AuthenticatedSession.objects.all().select_related('session'))
    tokens = [t for model in (RefreshToken, DeviceToken) for t in model.objects.filter(session__isnull=True)]
    return {'sessions': len(sessions), 'sessions_without': sum(get_login_event(a) is None for a in sessions), 'tokens': len(tokens),
            'tokens_without': sum(not Event.objects.filter(action='login', user__pk=t.user.pk, created=t.auth_time).exists() for t in tokens)}


def _switch(active):
    from authentik.policies.expression.models import ExpressionPolicy
    done = 0
    for policy in ExpressionPolicy.objects.all():
        if policy.expression.startswith(HEAD):
            text = policy.expression.replace(f'\nACTIVE = {not active!r}\n', f'\nACTIVE = {active!r}\n', 1)
            if text != policy.expression:
                policy.expression = text
                policy.save(update_fields=['expression'])
            done += 1
    return done


def off():
    """Nobody is stopped any more, at once. The ERP notices within the hour and tells the owner; its switch cannot undo it: only on_again() (or apply)."""
    if not _switch(False):
        return 'there is no browser block on this sign-in service'
    return 'the browser block is off at the sign-in service'


def on_again():
    from authentik.core.models import Group
    if not _switch(True):
        return 'there is no browser block on this sign-in service'
    for group in Group.objects.all():          # what was opened meanwhile ends too, with the ERP's next call
        state = (group.attributes or {}).get(ATTRIBUTE)
        if group.name.endswith('-everybody') and isinstance(state, dict):
            group.attributes = {**group.attributes, ATTRIBUTE: {**state, 'after': 0}}
            group.save(update_fields=['attributes'])
    return 'the browser block works again'


def _change(username, change):
    from django.db import transaction
    from authentik.core.models import User
    with transaction.atomic():
        user = User.objects.select_for_update().get(username=username)
        attributes = dict(user.attributes or {})
        change(attributes)
        user.attributes = attributes
        user.save(update_fields=['attributes'])


def let_in(username, hours=4):
    import time
    from datetime import datetime, timezone
    if not 0 < hours <= 24:
        raise ValueError('a pass can last 24 hours at most')
    until = int(time.time() + hours * 3600)

    def change(attributes):
        attributes[ATTRIBUTE] = {'since': datetime.now(timezone.utc).isoformat(), 'until': until, 'by': 'server',
                                 'reason': 'From the command line', 'ended': False, 'chat': False}
    _change(username, change)
    return f'{username} may use any browser for {hours} hours'


def unmark(username):
    _change(username, lambda attributes: attributes.pop(ATTRIBUTE, None))
    return f'{username} has no pass any more'
