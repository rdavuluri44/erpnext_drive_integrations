"""Outside readers (auditors, a client's inspector) sign in with a passkey of their own laptop, for a time, to the ERP only (P198).

Run in `ak shell` with a private profile (README.md):

    plan(profile)                  # what would change, and what stands in the way; changes nothing
    apply(profile, receipt_path)   # writes the state before into the receipt, then changes
    check(profile)                 # [] while everything is in place
    rollback(receipt_path)         # every outside reader is out, and all of this is gone

An outside reader is an account that all of this says: made by this tool's own command, of the type `external`, in the group of
the outside readers, with the period on it (`unformat_outside`), and in no staff or administrators' group. Anything else is an
ordinary account, and nothing here gives an ordinary account anything.

* **The way in is a flow of its own,** `<name>-signin`, and nobody has to type a name. Three ways lead there: the page that asks for the passkey at once
  (`../signin-page`), at once in a browser the ERP knows as an outside reader's, and behind the key when the one proven there is an outside reader's; and the
  ordinary page that asks for the name, one step after that. Whichever it was, only the one key made for this person and place counts (`key`). The ordinary flow's own checks and its list of passkeys stay as they are, so a laptop's own key (Windows Hello) opens
  nothing for anybody else. In the own flow only one key counts: the one made with the invitation.
* **Our own computers** (P415), for whom the ERP says so (`ways`): through a gate of ours only a passkey in the person's phone counts. The first time, the
  ERP's own page checks the computer and the code from the mail, and only then asks for a link for that place; the laptop's own never counts there, and the phone's never outside a gate. The phone's key hangs on an account of its own, the holder: switched
  off, without a mail address, in no group, so nobody signs in as it. It exists because a phone replaces a passkey by a new one for the same account:
  on an iPhone and a Mac with one Apple account the laptop's would be gone. Whoever signs in is always the person's one account.
* **One link, one use.** `<name>-passkey`: the link is used up when it is opened. A new one takes the old key away first.
* **The ERP only.** Every application's sign-in asks `refuse_application`, also applications that are added later.
* **And once more without code.** Every other application also refuses the group itself: by its staff group, or by a plain rule "not this group"
  (`_others`). authentik answers that rule itself, so it holds when our check breaks.
* **The period** is asked at the sign-in and at each application, by this service's own clock, so it also ends while the ERP is down.
* **The ERP's calls** are signed by the ERP for this site, for one person and one moment. Whoever only holds the token of the ERP's
  account can let nobody in.

Which device made a key is what the device says of itself (README.md). Written with AI assistance (Claude).
"""
import ast
import base64
import json
import os
import re
from pathlib import Path

HEAD = '# Made by integrations/authentik/outside-reader/outside_reader.py; do not edit here.\n'
NAME = re.compile(r'[a-z0-9][a-z0-9-]{0,40}')
HOURS, MOST_HOURS = 8, 8                 # a session's length: 1 to 8, the owner's limit
DAYS, MOST_DAYS = 90, 90                 # the longest period
ADMINS = 'authentik Admins'

# tools/sync_passkey_providers.py writes this list from passkey-providers.json (`outside_readers`).
ALLOWED_AAGUIDS = {
    '08987058-cadc-4b81-b6e1-30de50dcbe96',     # Windows Hello
    '9ddd1817-af5a-4672-a2b9-3e3dd95000a9',     # Windows Hello
    '6028b017-b1d4-4c02-b4b3-afcdafc96bb2',     # Windows Hello
    'fbfc3007-154e-4ecc-8c0b-6e020557d7bd',     # Apple Passwords (iCloud Keychain)
    'dd4ec289-e01d-41c9-bb89-70fa845d4bf2',     # Apple Passwords (managed iCloud Keychain)
    'adce0002-35bc-c60a-648b-0b25f1f05503',     # Chrome on Mac
}

# The same tool writes this list from `outside_readers_phones`: a passkey in the person's phone, on our own computers only.
PHONE_AAGUIDS = {
    'fbfc3007-154e-4ecc-8c0b-6e020557d7bd',     # Apple Passwords (iCloud Keychain)
    'dd4ec289-e01d-41c9-bb89-70fa845d4bf2',     # Apple Passwords (managed iCloud Keychain)
    'ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4',     # Google Password Manager
}

# The only words of this folder a person reads. In use as proposed; the owner reviews them later, with all other new words (29 December 2026).
TEXTS = {
    'outside_link': 'This link no longer works. Ask for a new one.',
    'outside_not_yet': 'Your access has not started yet.',
    'outside_ended': 'Your access has ended.',
    'outside_key': "Use this laptop's own fingerprint, face or PIN.",
    'outside_key_phone': 'Use the phone you started with. Or ask for a new code.',
    'outside_other': 'This is not open to you.',
    'outside_again': 'Sign in again.',
    'outside_passkey_title': 'Make a passkey on this laptop',
    'outside_only_office': 'Use a computer in our office.',
    'outside_only_laptop': 'Use the browser on your own laptop.',
}

# Who is an outside reader. Every policy has this, and the claim for the ERP: so it passes on no attributes and runs nothing.
CORE = '''
ATTRIBUTE = "unformat_outside"


def staff(row):
    return bool(row.is_superuser or row.all_groups().filter(name__in=SETTINGS["staff"]).exists())


def outside(user):
    """The period on this account when it is an outside reader's, else None."""
    from authentik.core.models import User
    if not getattr(user, "pk", None):
        return None
    row = User.objects.filter(pk=user.pk).first()
    if row is None or row.type != "external" or not row.groups.filter(name=SETTINGS["group"]).exists() or staff(row):
        return None
    mark = row.attributes.get(ATTRIBUTE)
    return mark if isinstance(mark, dict) and type(mark.get("starts")) is int and type(mark.get("ends")) is int else None


def state_of(mark, now):
    """"runs", "not_yet" or "ended"."""
    if mark.get("on") is not True or now >= mark["ends"]:
        return "ended"
    return "not_yet" if now < mark["starts"] else "runs"


def made_here(event):
    """Whether this login (authentik's own event) was made in one of the two flows of the outside readers, not in another way."""
    import re
    context = getattr(event, "context", None)
    http = context.get("http_request") if isinstance(context, dict) else None
    path = http.get("path") if isinstance(http, dict) else None
    found = re.search(r"/api/v3/flows/executor/([^/]+)/\\Z", path) if isinstance(path, str) else None
    return getattr(event, "action", None) == "login" and bool(found) and found.group(1) in SETTINGS["flows"]


def young(event, now):
    """Whether that login is not older than a session may last, whatever became of the session since."""
    created = getattr(event, "created", None)
    return created is not None and 0 <= now + 60 - created.timestamp() < SETTINGS["hours"] * 3600 + 60


def place_of(event):
    """Where that login was made: "office" through a gate of ours, else "laptop"."""
    return "office" if str(getattr(event, "client_ip", None) or "") in SETTINGS["gates"] else "laptop"


def now_():
    import time
    return int(time.time())
'''

CLAIM = CORE + '''

def claim(token):
    try:
        from authentik.events.signals import get_login_event
        mark, now = outside(token.user), now_()
        if mark and state_of(mark, now) == "runs":
            event = get_login_event(token.session)
            if made_here(event) and young(event, now):
                return {"unformat_outside": {"case": mark["case"], "ends": mark["ends"], "place": place_of(event)}}
    except Exception:
        pass
    return {}


return claim(token)
'''

OPEN = CORE + '''

def open_(user, http):
    """In the place of the staff groups on the ERP's application: whoever is in one of them as before, or an outside reader whose period runs and who
    signed in in the own flow. An app password has no such login, so it opens nothing."""
    from authentik.core.models import Group
    if any(group.is_member(user) for name in STAFF_GROUPS for group in Group.objects.filter(name=name)):
        return True
    from authentik.events.signals import get_login_event
    mark, now = outside(user), now_()
    if not mark or state_of(mark, now) != "runs":
        return False
    event = get_login_event(getattr(http, "_request", http))
    return made_here(event) and young(event, now)


return open_(request.user, request.http_request)
'''

RULE = CORE + '''

def note(http, person, **what):
    """In authentik's event log; never an address of a link, never a key."""
    try:
        from authentik.events.models import Event
        event = Event.new("custom_outside_reader", app="outside-reader", **what)
        event.from_http(http, user=person) if http is not None else event.save()
    except Exception:
        pass


def text(code):
    return SETTINGS["texts"][code]


def plan_of(request):
    return request.context["flow_plan"].context


def stop(request, code, user=None):
    """The screen of the refusal shows this text."""
    plan_of(request)["deny_message"] = text(code)
    note(request.http_request, user, result="refused", code=code)
    return False


def through_a_gate(http):
    """The thin clients and the Windows clients come through gates of ours."""
    from authentik.root.middleware import ClientIPMiddleware
    return str(ClientIPMiddleware.get_client_ip(http)) in SETTINGS["gates"]


def lead(request):
    """In the ordinary sign-in, after the name: whether this is an outside reader's, who goes on in the own flow."""
    return outside(plan_of(request).get("pending_user")) is not None


def proven(request):
    """On the page that asks for the passkey at once, right after it: whether the key proven there is an outside reader's, who goes on in the own flow."""
    user = plan_of(request).get("pending_user")
    return whose(user) is not None and key_of(request, user) is not None


def answer(request):
    """On that page, in the request that brings a passkey's answer: whether it is the phone's passkey of an outside reader, on a computer of ours. The step for the staff is left out
    then, and the readers' own step behind it checks the answer, against their list. Nothing is proven here: the answer is only looked up."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    http = request.http_request
    if getattr(http, "method", "GET") != "POST" or not plan_of(request).get("goauthentik.io/stages/authenticator_validate/device_challenges"):
        return False
    said = http.data.get("webauthn") if isinstance(getattr(http, "data", None), dict) else None
    if not isinstance(said, dict) or not isinstance(said.get("id"), str) or not through_a_gate(http):
        return False
    row = WebAuthnDevice.objects.filter(credential_id=said["id"], confirmed=True).first()
    person = person_of(row.user) if row is not None else None
    return person is not None and outside(person).get("phone") == str(row.pk) and str(row.aaguid).lower() in SETTINGS["phones"]


def ways_of(mark):
    """Where this person may read: "laptop", "office" or both. One let in before there was a choice reads on the own laptop."""
    return mark.get("ways") or ["laptop"]


KEY_OF = {"laptop": "key", "office": "phone"}     # where the passkey of each place stands in the mark


def link_place(mark):
    """The place the newest link is for. One link at a time: the ERP asks for it when the person stands before that computer."""
    return "office" if (mark or {}).get("link_place") == "office" else "laptop"


def holder_of(row, mark):
    """The account the phone's passkey hangs on, or None."""
    from authentik.core.models import User
    if not mark.get("holder"):
        return None
    found = User.objects.filter(pk=mark["holder"], is_active=False).first()
    return found if found is not None and found.attributes.get("unformat_outside_holder") == row.pk else None


def person_of(holder):
    """The outside reader whose phone's passkey hangs on this account, or None."""
    from authentik.core.models import User
    owner = getattr(holder, "attributes", {}).get("unformat_outside_holder")
    row = User.objects.filter(pk=owner, is_active=True).first() if type(owner) is int else None
    mark = outside(row)
    return row if mark and mark.get("holder") == holder.pk else None


def whose(user):
    """The outside reader of a passkey that hangs on this account: the person, or the one whose phone's passkey the holder has. None for everybody else."""
    return user if outside(user) is not None else person_of(user)


def runs(request, user):
    """The period, for `begin`, and once more after the passkey."""
    mark = outside(user)
    if not mark:
        return stop(request, "outside_ended")
    state = state_of(mark, now_())
    if state != "runs":
        return stop(request, "outside_not_yet" if state == "not_yet" else "outside_ended", user)
    return True


def begin(request):
    """First in the own flow: the period, and the place, by the address the sign-in service itself sees. True: go on."""
    context = plan_of(request)
    user, place = context.get("pending_user"), "office" if through_a_gate(request.http_request) else "laptop"
    context.update(outside_place=place, outside_person=None, outside_first=False, outside_proven=False)
    if user is None:
        return True         # nobody typed a name: the passkey of this place says who it is, and `key` asks everything then
    if proven(request):     # on the page before: it is not asked for twice
        user = whose(user)
        context.update(outside_person=user.pk, outside_proven=True)
        return runs(request, user)
    if not runs(request, user):
        return False
    mark = outside(user)
    if place not in ways_of(mark):
        return stop(request, "outside_only_laptop" if place == "office" else "outside_only_office", user)
    holder = holder_of(user, mark) if place == "office" and mark.get("phone") else None
    # No phone yet: the next step leads to the ERP's page, which checks this computer and the code from the mail, and comes back with a link.
    context.update(outside_place=place, outside_person=user.pk, outside_first=place == "office" and holder is None)
    if holder is not None:
        context["pending_user"] = holder
    return True


def at(request, place, first=False):
    """Whether a step of this place belongs to this sign-in. An error leaves the step out, and `key` refuses then."""
    context = plan_of(request)
    if context.get("outside_proven") is True or context.get("outside_place") != place or first and context.get("outside_first") is not True:
        return False
    if context.get("pending_user") is None:
        # A login may still be held in this browser, and authentik would ask for that person's keys only. This one question is put as if nobody were here.
        from django.contrib.auth.models import AnonymousUser
        request.http_request.user = AnonymousUser()
    return True


def key_of(request, user, kinds=None):
    """The one passkey this sign-in has just checked, when it is the account's and of the allowed kind (None: of any kind), else None."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    args = plan_of(request).get("auth_method_args") or {}
    used = [d for d in [*(args.get("mfa_devices") or []), args.get("device")] if d is not None]
    if not used or any(not isinstance(d, WebAuthnDevice) for d in used) or len({str(d.pk) for d in used}) != 1:
        return None
    row = WebAuthnDevice.objects.filter(pk=used[0].pk, user=user, confirmed=True).first()
    return row if row is not None and (kinds is None or str(row.aaguid).lower() in SETTINGS[kinds]) else None


def came_from(request):
    """Where this sign-in goes back to: an address of this service, or nothing."""
    from authentik.flows.views.executor import SESSION_KEY_GET
    to = (request.http_request.session.get(SESSION_KEY_GET) or {}).get("next")
    return to if isinstance(to, str) and 0 < len(to) < 8000 and to[0] == "/" and to[1:2] != "/" and "\\\\" not in to and to.isprintable() and " " not in to else None


def make_room(request, user):
    """Another person's login still held in this browser ends now, with all that hangs on it, and the new one starts in a session of its own, as on the
    page for everybody (signin-page, ROOM). Else authentik empties the session while it signs in: its length, and that the passkey was just asked for, would be lost."""
    from django.contrib.auth import logout
    from authentik.core.middleware import SESSION_KEY_IMPERSONATE_USER
    from authentik.flows.views.executor import SESSION_KEY_GET, SESSION_KEY_HISTORY, SESSION_KEY_PLAN
    from authentik.providers.oauth2.views.authorize import SESSION_KEY_LAST_LOGIN_UID
    http = request.http_request
    if not getattr(http.user, "is_authenticated", False) or http.user.pk == user.pk and SESSION_KEY_IMPERSONATE_USER not in http.session:
        return
    keep = {name: http.session[name] for name in (SESSION_KEY_GET, SESSION_KEY_HISTORY, SESSION_KEY_LAST_LOGIN_UID) if name in http.session}
    logout(http)
    for name, value in keep.items():
        http.session[name] = value
    http.session[SESSION_KEY_PLAN] = request.context["flow_plan"]


def key(request):
    """After the passkey, before the login: it is the one made for this place. True: go on, as the person's own account."""
    from django.db import transaction
    from authentik.core.models import User
    context = plan_of(request)
    place, used, person = context.get("outside_place"), context.get("pending_user"), context.get("outside_person")
    if person is None:
        found = whose(used)
        if found is None:       # somebody else's key: it opens nothing here, and the text says no more
            return stop(request, "outside_key_phone" if place == "office" else "outside_key")
        person = found.pk
    with transaction.atomic():
        user = User.objects.select_for_update().filter(pk=person, is_active=True).first()
        if not runs(request, user):
            return False
        mark = outside(user)
        if place not in ways_of(mark):
            return stop(request, "outside_only_laptop" if place == "office" else "outside_only_office", user)
        gate = through_a_gate(request.http_request)
        if place == "laptop":
            row = key_of(request, user, "keys")
            good = row is not None and bool(mark.get("key")) and str(row.pk) == mark["key"] and not gate and used == user
        else:
            holder = holder_of(user, mark)
            row = key_of(request, holder, "phones") if holder is not None and used == holder else None
            good = place == "office" and "office" in ways_of(mark) and row is not None and gate and mark.get("phone") == str(row.pk)
        if not good:
            return stop(request, "outside_key_phone" if place == "office" else "outside_key", user)
        context["pending_user"] = user
    if came_from(request):
        context.setdefault("redirect", came_from(request))
    make_room(request, user)
    note(request.http_request, user, result="accepted", where="signin", place=place)
    return True


def invited(request):
    """After the link was opened (authentik has used it up): it is the newest one of this person. True: go on."""
    from django.utils.timezone import now
    from authentik.core.models import User
    context = plan_of(request)
    link = context.get("invitation")
    data = getattr(link, "fixed_data", None)
    if not context.get("invitation_in_effect") or not isinstance(data, dict) or not link.expires or link.expires <= now():
        return stop(request, "outside_link")
    user = User.objects.filter(pk=data.get("user_id"), is_active=True).first()
    mark = outside(user)
    place = link_place(mark)
    if not mark or not mark.get("link") or mark["link"] != link.name or mark.get(KEY_OF[place]) or place not in ways_of(mark):
        return stop(request, "outside_link", user)
    if state_of(mark, now_()) == "ended":
        return stop(request, "outside_ended", user)
    if through_a_gate(request.http_request) != (place == "office"):
        return stop(request, "outside_only_office" if place == "office" else "outside_only_laptop", user)
    holder = holder_of(user, mark) if place == "office" else user
    if holder is None:
        return stop(request, "outside_link", user)
    context.update(outside_place=place, outside_person=user.pk, pending_user=holder)
    return True


def made(request):
    """After the new passkey was made and used once: it is kept as the person's only one. True: go on to the login."""
    from django.db import transaction
    from authentik.core.models import User
    from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
    context = plan_of(request)
    used, link, place = context.get("pending_user"), context.get("invitation"), context.get("outside_place")
    with transaction.atomic():
        row = User.objects.select_for_update().filter(pk=context.get("outside_person"), is_active=True).first()
        mark = outside(row)
        if (not mark or place != link_place(mark) or mark.get(KEY_OF[place]) or not mark.get("link") or mark["link"] != getattr(link, "name", None)
                or place not in ways_of(mark) or state_of(mark, now_()) == "ended"):
            return stop(request, "outside_link", row)
        owner = holder_of(row, mark) if place == "office" else row
        new = key_of(request, owner, "phones" if place == "office" else "keys") if owner is not None and used == owner else None
        if new is None or through_a_gate(request.http_request) != (place == "office"):
            WebAuthnDevice.objects.filter(user=used).delete()
            return stop(request, "outside_key_phone" if place == "office" else "outside_key", row)
        WebAuthnDevice.objects.filter(user=owner).exclude(pk=new.pk).delete()
        row.attributes = {**row.attributes, ATTRIBUTE: {**mark, KEY_OF[place]: str(new.pk), "link": None}, "cloud_verified_email": row.email}
        row.save(update_fields=["attributes"])
        context["pending_user"] = row
        # authentik would show its own start page after the last step. The ERP's sign-in goes on by itself.
        context["redirect"] = "https://" + SETTINGS["site"] + "/api/method/erpnext_drive_integrations.portal.sso.start_signin"
    note(request.http_request, row, result="accepted", where="passkey", place=place)
    if state_of(mark, now_()) == "not_yet":
        return stop(request, "outside_not_yet", row)      # the key is made; the first day has not come
    return True


def close_sessions(user):
    from authentik.core.models import AuthenticatedSession, Token
    from authentik.providers.oauth2.models import AccessToken, DeviceToken, RefreshToken
    ended = 0
    for model in (RefreshToken, DeviceToken):
        model.objects.filter(user=user).delete()
    for one in list(AuthenticatedSession.objects.filter(user=user)):
        one.delete()          # tells the ERP while the short token is still there
        ended += 1
    AccessToken.objects.filter(user=user).delete()
    Token.objects.filter(user=user).delete()
    return ended


def drop_links(user):
    """Every link of this person, also one that is not the newest."""
    from authentik.stages.invitation.models import Invitation
    for link in list(Invitation.objects.filter(flow__slug=SETTINGS["flows"][1])):
        if isinstance(link.fixed_data, dict) and link.fixed_data.get("user_id") == user.pk:
            link.delete()


def drop_holder(row):
    """Every holder of this person, with the phone's passkey."""
    from authentik.core.models import User
    for one in list(User.objects.filter(path="outside-readers/phones")):
        if one.attributes.get("unformat_outside_holder") == row.pk:
            one.delete()


def shut(row, mark, active=False):
    """Under the lock: no key, no link, no session and no token is left."""
    from authentik.stages.authenticator import devices_for_user
    drop_holder(row)
    row.attributes = {**row.attributes, ATTRIBUTE: {**mark, "key": None, "link": None, "holder": None, "phone": None, "on": active}}
    row.is_active = active
    row.save(update_fields=["attributes", "is_active"])
    drop_links(row)
    for device in list(devices_for_user(row, confirmed=None)):
        device.delete()
    return close_sessions(row)


def refuse_application(request, message):
    """On every authorization flow: true refuses (the binding is negated). For an outside reader, and for every session that was made in
    their flows, also when the person is somebody else by now; everybody else is not asked here."""
    from authentik.events.signals import get_login_event
    http, user = request.http_request, request.user
    try:
        event = get_login_event(http)
    except Exception:
        event = None
    here, mark = made_here(event), None
    here = here or "unformat_outside_holder" in (getattr(user, "attributes", None) or {})       # nobody signs in as a holder
    try:
        mark = outside(user)
        ours = bool(mark) or here or user.groups.filter(name=SETTINGS["group"]).exists() and not staff(user)
    except Exception:
        ours = here
    if not ours:
        return False
    code, whole = "outside_again", True
    try:
        now = now_()
        state = state_of(mark, now) if mark else "ended"
        if state != "runs":
            code = "outside_not_yet" if state == "not_yet" else "outside_ended"
        elif made_here(event) and young(event, now) and place_of(event) in ways_of(mark) and through_a_gate(http) == (place_of(event) == "office"):
            params = request.context.get("goauthentik.io/providers/oauth2/params")
            if getattr(params, "client_id", None) in SETTINGS["erp_clients"]:
                return False
            code, whole = "outside_other", False      # the session stays: the ERP goes on
    except Exception:
        pass
    message(text(code))
    try:
        # authentik's authorization page (2026.8.7) leaves out what a flow's policy says: so also as the page's own notice.
        from django.contrib import messages
        messages.error(http, text(code))
    except Exception:
        pass
    note(http, user, result="refused", where="application", code=code)
    if whole:
        try:
            from django.contrib.auth import logout
            if mark:
                close_sessions(user)
            logout(http)
        except Exception:
            pass
    return True


# ---------- the ERP's calls ----------

FIELDS = {"action", "user", "starts", "ends", "case", "again", "ways", "at"}
WAYS = (["laptop"], ["office"], ["laptop", "office"])
LINK_SECONDS = 900      # the ERP asks for a link when the person has opened the mail's own link, or typed its code on a computer of ours
CLOCK = 300          # seconds a call is good for


def heard(http):
    """The call, when the ERP signed it for this site just now, or a code."""
    import base64
    import json
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        said, _, proof = str(http.META.get("HTTP_X_UNFORMAT_OUTSIDE", "")).partition(".")
        said = base64.b64decode(said, validate=True).decode("ascii")
        signed = json.dumps(["unformat-outside-1", SETTINGS["site"], said], separators=(",", ":")).encode()
        Ed25519PublicKey.from_public_bytes(base64.b64decode(SETTINGS["public_key"])).verify(base64.b64decode(proof, validate=True), signed)
        call = json.loads(said)
    except Exception:
        return "proof"
    if not isinstance(call, dict) or set(call) != FIELDS or type(call["at"]) is not int:
        return "fields"
    return call if abs(now_() - call["at"] / 1000) <= CLOCK else "late"


def of_the_caller(request):
    from authentik.core.models import Application
    http, obj = request.http_request, request.obj
    if (http is None or request.context.get("flow_plan") is not None or not isinstance(obj, Application) or obj.slug != SETTINGS["app"]
            or not str(getattr(http, "path", "")).endswith("/core/applications/" + obj.slug + "/check_access/")):
        return False
    caller = getattr(http, "user", None)
    # The header is the lock, as in browser-block: a page or a link can carry somebody's cookie, never this.
    scheme, _, token = str(http.META.get("HTTP_AUTHORIZATION", "")).partition(" ")
    return bool(scheme.lower() == "bearer" and token.strip() and caller is not None and getattr(caller, "is_authenticated", False)
                and caller.is_active and caller.type == "service_account" and not staff(caller)
                and caller.all_groups().filter(name=SETTINGS["caller_group"]).exists())


def find(address):
    """(the outside reader of this address, whether another account stands in the way)"""
    from authentik.core.models import User
    rows = {row.pk: row for row in [*User.objects.filter(username__iexact=address), *User.objects.filter(email__iexact=address)]}
    if not rows:
        return None, False
    row = User.objects.select_for_update().filter(pk=next(iter(rows))).first()
    return (row, False) if len(rows) == 1 and outside(row) else (None, True)


def older(call, mark):
    """A call is good once and only after the one before it: a copied one can undo nothing."""
    return type(mark.get("at")) is int and call["at"] <= mark["at"]


def admit(call, caller):
    from authentik.core.models import Group, User
    from authentik.stages.authenticator import devices_for_user
    starts, ends, now = call["starts"], call["ends"], now_()
    if type(starts) is not int or type(ends) is not int or not starts < ends or ends <= now or ends - max(starts, now) > SETTINGS["days"] * 86400 + 7200:
        return "period", None          # 7200: a day can be longer where the clocks change
    if not isinstance(call["case"], str) or not 0 < len(call["case"]) <= 140:
        return "case", None
    if call["ways"] not in WAYS:
        return "ways", None
    group = Group.objects.select_for_update().get(name=SETTINGS["group"])      # one after the other
    row, taken = find(call["user"])
    if taken:
        return "taken", None
    if row is None:
        row = User.objects.create(username=call["user"], name=call["user"], email=call["user"], type="external", path="outside-readers", is_active=True,
                                  attributes={"goauthentik.io/user/can-change-name": False, "goauthentik.io/user/can-change-username": False,
                                              "goauthentik.io/user/can-change-email": False})
        row.set_unusable_password()
        mark = {"key": None, "link": None, "holder": None, "phone": None}
    else:
        mark = row.attributes[ATTRIBUTE]
        if older(call, mark):
            return "late", row
        follows = mark.get("on") is True and starts <= mark["ends"]       # it ended by its own clock, and this one joins it without a gap
        if state_of(mark, now) == "ended" and not follows:
            shut(row, mark)            # after a gap or a stop no key is left for the next one
            mark = row.attributes[ATTRIBUTE]
    if row.pk and any(way not in call["ways"] for way in ways_of(mark)):       # a place that is gone takes its key and every session with it
        if "office" not in call["ways"]:
            drop_holder(row)
            mark = {**mark, "holder": None, "phone": None}
        if "laptop" not in call["ways"]:
            for device in list(devices_for_user(row, confirmed=None)):
                device.delete()
            mark = {**mark, "key": None}
        drop_links(row)
        mark = {**mark, "link": None}
        close_sessions(row)
    row.attributes = {**row.attributes, ATTRIBUTE: {**mark, "starts": starts, "ends": ends, "case": call["case"], "ways": call["ways"], "on": True, "at": call["at"]}}
    row.name, row.is_active = row.username, True
    row.save()
    row.groups.add(group)
    return None, row


def invite(call, caller):
    from datetime import datetime, timezone
    from uuid import uuid4
    from authentik.core.models import User
    from authentik.flows.models import Flow
    from authentik.stages.invitation.models import Invitation
    row, _ = find(call["user"])
    if row is None:
        return "person", None
    mark = row.attributes[ATTRIBUTE]
    if older(call, mark):
        return "late", row
    if state_of(mark, now_()) == "ended":
        return "ended", row
    if call["ways"] not in (["laptop"], ["office"]) or call["ways"][0] not in ways_of(mark):
        return "ways", row                 # the link is for one place
    if call["again"] is True:              # the ERP says so only after a new yes of an administrator: nothing old is left, in neither place
        shut(row, mark, active=True)
        mark = row.attributes[ATTRIBUTE]
    place = call["ways"][0]
    if mark.get(KEY_OF[place]):
        return "has_key", row
    if place == "office":
        drop_holder(row)
        holder = User.objects.create(username=row.username + " - office", name=row.username, email="", type="external", path="outside-readers/phones", is_active=False,
                                     attributes={"unformat_outside_holder": row.pk})
        holder.set_unusable_password()
        holder.save()
        mark = {**mark, "holder": holder.pk}
    drop_links(row)
    name = "outside-" + uuid4().hex
    Invitation.objects.create(name=name, flow=Flow.objects.get(slug=SETTINGS["flows"][1]), single_use=True, expiring=True,
                              expires=datetime.fromtimestamp(min(now_() + LINK_SECONDS, mark["ends"]), timezone.utc), created_by=caller, fixed_data={"user_id": row.pk})
    mark = {**mark, "link": name, "link_place": place}
    row.attributes = {**row.attributes, ATTRIBUTE: {**mark, "at": call["at"]}}
    row.save(update_fields=["attributes"])
    return None, row


def dismiss(call, caller):
    row, _ = find(call["user"])
    if row is None:
        return "person", None
    mark = row.attributes[ATTRIBUTE]
    if older(call, mark):
        return "late", row
    shut(row, {**mark, "at": call["at"]})
    return None, row


def tidy(call=None, caller=None):
    """What is over, what somebody made for themselves, and who became one of the staff."""
    from authentik.core.models import Group, Token, User
    from authentik.stages.authenticator import devices_for_user
    group = Group.objects.get(name=SETTINGS["group"])
    for one in list(User.objects.filter(groups__name=SETTINGS["group"])):
        row = User.objects.select_for_update().filter(pk=one.pk).first()
        mark = row.attributes.get(ATTRIBUTE)
        if staff(row):
            if isinstance(mark, dict):
                shut(row, mark, active=row.is_active)
            row.attributes = {name: value for name, value in row.attributes.items()
                              if name != ATTRIBUTE and not name.startswith("goauthentik.io/user/can-change-")}
            row.save(update_fields=["attributes"])
            row.groups.remove(group)
            note(None, row, result="accepted", where="tidy", code="staff", account=row.pk)
        elif not outside(row):
            row.groups.remove(group)           # put in by hand: this group is only for accounts the ERP's call made
            note(None, row, result="refused", where="tidy", code="no_period", account=row.pk)
        elif state_of(mark, now_()) == "ended":
            if row.is_active or any(mark.get(name) for name in ("key", "link", "holder")):
                shut(row, mark)
        else:
            Token.objects.filter(user=row).delete()
            for device in list(devices_for_user(row, confirmed=None)) if mark.get("key") else []:
                if str(device.pk) != mark["key"] or type(device).__name__ != "WebAuthnDevice":
                    device.delete()
            holder = holder_of(row, mark)
            for device in list(devices_for_user(holder, confirmed=None)) if holder is not None else []:
                if str(device.pk) != mark.get("phone"):
                    device.delete()
    for one in list(User.objects.filter(path="outside-readers/phones")):
        owner = person_of(one)
        if owner is None or one.is_active:
            one.delete()                   # nobody's any more; or somebody switched it on, and nobody signs in as it
            if owner is not None:
                mark = owner.attributes[ATTRIBUTE]
                owner.attributes = {**owner.attributes, ATTRIBUTE: {**mark, "holder": None, "phone": None}}
                owner.save(update_fields=["attributes"])
                note(None, owner, result="refused", where="tidy", code="holder_on", account=owner.pk)
    return None, None


def is_address(value):
    import re
    return isinstance(value, str) and len(value) <= 150 and bool(re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9.-]+", value))


def command(request, message):
    from django.db import transaction
    http = request.http_request
    if not of_the_caller(request):
        message("OUTSIDE_REFUSED caller")
        return False
    call, row, action = heard(http), None, None
    if isinstance(call, str):
        code = call
    else:
        action = str(call["action"])[:20]
        do = {"admit": admit, "invite": invite, "dismiss": dismiss, "tidy": tidy}.get(action)
        if do is None:
            code = "action"
        elif do is not tidy and not is_address(call["user"]):
            code = "person"
        else:
            with transaction.atomic():
                code, row = do(call, http.user)
    note(http, row, result="refused" if code else "accepted", where="command", code=code, command=action)
    message("OUTSIDE_REFUSED " + code if code else "OUTSIDE_OK")
    return not code
'''

# The policies: the call at the end of each.
CALLS = {
    'lead': 'return lead(request)\n',
    'proven': 'return proven(request)\n',
    'answer': 'return answer(request)\n',
    'begin': 'return begin(request)\n',
    'key': 'return key(request)\n',
    'laptop': 'return at(request, "laptop")\n',
    'phone': 'return at(request, "office")\n',
    'first': 'return at(request, "office", first=True)\n',
    'invited': 'return invited(request)\n',
    'made': 'return made(request)\n',
    'application': 'return refuse_application(request, ak_message)\n',
    'command': 'return command(request, ak_message)\n',
}


def names(profile):
    base = profile['name']
    return {**{kind: f'{base}-{kind}' for kind in CALLS}, 'signin': f'{base}-signin', 'enroll': f'{base}-passkey', 'stage': f'{base}-refused',
            'redirect': f'{base}-lead', 'make': f'{base}-make-passkey', 'use': f'{base}-use-passkey',
            'make_phone': f'{base}-make-phone-passkey', 'use_phone': f'{base}-use-phone-passkey', 'first_page': f'{base}-first-in-the-office', 'login_stage': f'{base}-login',
            'link': f'{base}-link', 'app': f'{base}-commands', 'claim': f'{base}-claim', 'other': f'{base}-other'}


def _settings(p):
    n = names(p)
    return {'group': p['group'], 'staff': sorted({ADMINS, *p['staff_groups'], *p['other_groups']}), 'flows': [n['signin'], n['enroll']], 'hours': p['hours'],
            'gates': sorted(p['gate_addresses']), 'keys': sorted(ALLOWED_AAGUIDS), 'phones': sorted(PHONE_AAGUIDS), 'erp_clients': sorted(p['erp_clients']), 'texts': TEXTS, 'app': n['app'],
            'caller_group': p['caller_group'], 'public_key': p['public_key'], 'site': p['site'], 'days': p['days']}


def _core_settings(p):
    return {key: value for key, value in _settings(p).items() if key in ('group', 'staff', 'flows', 'hours', 'gates')}


def expression(p, kind):
    return f'{HEAD}SETTINGS = {_settings(p)!r}\n{RULE}\n{CALLS[kind]}'


def open_expression(p, groups):
    return f'{HEAD}SETTINGS = {_core_settings(p)!r}\nSTAFF_GROUPS = {sorted(set(groups))!r}\n{OPEN}'


def claim_expression(p):
    return f'{HEAD}SETTINGS = {_core_settings(p)!r}\n{CLAIM}'


def checked(profile):
    """The profile, or ValueError naming every problem."""
    p, problems = {'name': 'outside-reader', 'group': 'Outside Readers', 'other_groups': [], 'gate_addresses': [], 'hours': HOURS, 'days': DAYS,
                   **profile}, []
    if not isinstance(p.get('expect_base_url'), str) or not p['expect_base_url'].startswith('https://'):
        problems.append('expect_base_url: the https address of the sign-in service this profile is for')
    for key in ('caller_group', 'group', 'site', 'signin_flow'):
        if not isinstance(p.get(key), str) or not p[key].strip():
            problems.append(f'{key}: a name')
    for key, least in (('staff_groups', 1), ('other_groups', 0), ('erp_clients', 1), ('applications', 1), ('gate_addresses', 0)):
        if not isinstance(p.get(key), list) or len(p[key]) < least or not all(isinstance(v, str) and v.strip() for v in p[key]):
            problems.append(f'{key}: a list of names')
            p[key] = []
    if p.get('group') in [*p['staff_groups'], *p['other_groups'], p.get('caller_group'), ADMINS]:
        problems.append('group: a group of its own')
    try:
        if len(base64.b64decode(p.get('public_key') or '', validate=True)) != 32:
            raise ValueError
    except (TypeError, ValueError):
        problems.append('public_key: full_rights.public_key() of the ERP')
    for key, most in (('hours', MOST_HOURS), ('days', MOST_DAYS)):
        if type(p[key]) is not int or not 1 <= p[key] <= most:
            problems.append(f'{key}: 1 to {most}')
    if not isinstance(p['name'], str) or not NAME.fullmatch(p['name']):
        problems.append('name: small letters, digits and "-"')
    if problems:
        raise ValueError('; '.join(problems))
    return p


# ---------- the live state ----------

def _authorization_flows():
    from authentik.core.models import Provider
    from authentik.flows.models import Flow
    flows = {f.pk: f for f in Flow.objects.filter(designation='authorization')}
    for provider in Provider.objects.exclude(authorization_flow=None).select_related('authorization_flow'):
        flows[provider.authorization_flow.pk] = provider.authorization_flow
    return sorted(flows.values(), key=lambda f: f.slug)


def _open_name(p, slug):
    return f'{p["name"]}-open-{slug}'


def _other_expression(p):
    """Only the text for the plain rule beside it, which can say nothing. It decides nothing alone: an error lets pass, and the plain rule refuses."""
    return f'{HEAD}if request.user.groups.filter(name={p["group"]!r}).exists():\n    ak_message({TEXTS["outside_other"]!r})\n    return False\nreturn True\n'


def _others(p):
    """[(application, what it needs)] for every application but the ERP's: "keep", "add", "remove" or "ask".

    A staff group on it refuses an outside reader already. Every other one gets the plain rule "not this group", in the mode "all": in "any" that
    rule would let in everybody else. An application without a provider signs nobody in (the tools' own commands)."""
    from authentik.core.models import Application
    from authentik.policies.models import PolicyBinding
    known, found = {ADMINS, *p['staff_groups'], *p['other_groups']}, []
    for app in Application.objects.all().order_by('slug'):
        if app.slug in p['applications'] or not (app.provider_id or app.backchannel_providers.exists()):
            continue
        mine, rest = _keeps_out(p, app), []
        for row in PolicyBinding.objects.filter(target=app, enabled=True):
            if row.pk not in {b.pk for b in mine}:
                rest.append(bool(row.group_id and not row.policy_id and not row.negate and row.group.name in known))
        every = app.policy_engine_mode == 'all'
        if any(rest) if every else rest and all(rest):
            need = 'remove' if mine and not every else 'keep'
        elif not every and len(rest) > 1:
            need = 'ask'
        else:
            plain = [(b.enabled, b.negate, b.failure_result) for b in mine if b.group_id]
            says = [(b.enabled, b.negate, b.failure_result) for b in mine if b.policy_id]
            need = 'keep' if every and plain == [(True, True, False)] and says == [(True, False, True)] else 'add'
        found.append((app, need))
    return found


def _keeps_out(p, app):
    """Our two rows on another application: the plain rule and its text."""
    from authentik.policies.models import PolicyBinding
    return [b for b in PolicyBinding.objects.filter(target=app)
            if (b.policy.name == names(p)['other'] if b.policy_id else bool(b.group_id and b.group.name == p['group'] and b.negate))]


def _policies(p):
    """{name: its text}; None for one whose text needs the staff groups it stands for."""
    n = names(p)
    return {n['other']: _other_expression(p), **{n[kind]: expression(p, kind) for kind in CALLS}, **{_open_name(p, slug): None for slug in p['applications']}}


def _staff_binding(p, app):
    """(our binding on this application, the staff groups' own bindings)"""
    from authentik.policies.models import PolicyBinding
    rows = list(PolicyBinding.objects.filter(target=app))
    return ([b for b in rows if b.policy_id and b.policy.name == _open_name(p, app.slug)],
            [b for b in rows if b.group_id and b.group.name in p['staff_groups'] and b.enabled and not b.negate])


def _unnamed(p, app):
    """The groups with a rule on this application that the profile's `staff_groups` does not name."""
    from authentik.policies.models import PolicyBinding
    return sorted({b.group.name for b in PolicyBinding.objects.filter(target=app) if b.group_id and b.group.name not in p['staff_groups']})


def _let_in(p, expression):
    """Whether this is our own text for some of the profile's staff groups, and for no other."""
    line = next((x for x in expression.splitlines() if x.startswith('STAFF_GROUPS = ')), '')
    try:
        groups = ast.literal_eval(line.partition(' = ')[2])
    except (SyntaxError, ValueError):
        return False
    return bool(groups) and set(groups) <= set(p['staff_groups']) and expression == open_expression(p, groups)


def _stood(said, slug):
    """The staff groups the receipt names for this application; one written before there could be several holds just the one."""
    before = said['staff'][slug]
    return [before] if isinstance(before, dict) else before


def _bound(rows, policy, negate, on_error):
    return policy is not None and [(b.policy_id, b.enabled, b.negate, b.failure_result) for b in rows] == [(policy.pk, True, negate, on_error)]


def _steps(p):
    """The two flows: (order, stage, a policy). At the step that refuses: without its yes nobody passes. At any other: without its yes the step is left out."""
    n = names(p)
    return {n['signin']: [(10, n['stage'], n['begin']), (20, n['use'], n['laptop']), (30, n['first_page'], n['first']),
                          (50, n['use_phone'], n['phone']), (60, n['stage'], n['key']), (100, n['login_stage'], None)],
            n['enroll']: [(10, n['link'], None), (20, n['stage'], n['invited']), (30, n['make'], n['laptop']), (40, n['use'], n['laptop']),
                          (50, n['make_phone'], n['phone']), (60, n['use_phone'], n['phone']), (70, n['stage'], n['made']),
                          (100, n['login_stage'], None)]}


def _stage_wants(p):
    """{name: (model, the fields)}; the kinds of passkey and the flow the redirect leads to are set apart."""
    from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage
    from authentik.stages.authenticator_webauthn.models import AuthenticatorWebAuthnStage
    from authentik.stages.deny.models import DenyStage
    from authentik.stages.invitation.models import InvitationStage
    from authentik.stages.redirect.models import RedirectStage
    from authentik.stages.user_login.models import UserLoginStage
    n = names(p)
    return {
        n['stage']: (DenyStage, {'deny_message': TEXTS['outside_ended']}),
        n['redirect']: (RedirectStage, {'mode': 'flow', 'keep_context': True}),
        n['link']: (InvitationStage, {'continue_flow_without_invitation': True}),       # `invited` refuses then, with our text
        n['make']: (AuthenticatorWebAuthnStage, {'user_verification': 'required', 'resident_key_requirement': 'required',
                                                 'authenticator_attachment': 'platform', 'hints': ['client-device'], 'max_attempts': 5}),
        n['use']: (AuthenticatorValidateStage, {'device_classes': ['webauthn'], 'not_configured_action': 'deny', 'last_auth_threshold': 'seconds=0',
                                                'webauthn_user_verification': 'required', 'webauthn_hints': ['client-device']}),
        n['first_page']: (RedirectStage, {'mode': 'static', 'target_static': f'https://{p["site"]}/outside-office', 'keep_context': False}),
        n['make_phone']: (AuthenticatorWebAuthnStage, {'user_verification': 'required', 'resident_key_requirement': 'required',
                                                       'authenticator_attachment': 'cross-platform', 'hints': ['hybrid'], 'max_attempts': 5}),
        n['use_phone']: (AuthenticatorValidateStage, {'device_classes': ['webauthn'], 'not_configured_action': 'deny', 'last_auth_threshold': 'seconds=0',
                                                      'webauthn_user_verification': 'required', 'webauthn_hints': ['hybrid']}),
        n['login_stage']: (UserLoginStage, {'session_duration': f'hours={p["hours"]}', 'remember_me_offset': 'seconds=0', 'remember_device': 'seconds=0',
                                            'terminate_other_sessions': True}),
    }


def _flow_wants(p):
    n = names(p)
    return {n['signin']: {'name': 'Outside readers: sign-in', 'title': 'Log in to continue', 'designation': 'authentication', 'authentication': 'require_redirect',
                          'denied_action': 'message', 'policy_engine_mode': 'any'},
            n['enroll']: {'name': 'Outside readers: passkey', 'title': TEXTS['outside_passkey_title'], 'designation': 'enrollment',
                          'authentication': 'require_unauthenticated', 'denied_action': 'message', 'policy_engine_mode': 'any'}}


def _types(which):
    from authentik.stages.authenticator_webauthn.models import WebAuthnDeviceType
    return list(WebAuthnDeviceType.objects.filter(aaguid__in=sorted(which)))


def _kinds(stage, name, n):
    """(the stage's list of passkeys, what it must hold), or None for a stage without one."""
    if name in (n['make'], n['make_phone']):
        return stage.device_type_restrictions, ALLOWED_AAGUIDS if name == n['make'] else PHONE_AAGUIDS
    if name in (n['use'], n['use_phone']):
        return stage.webauthn_allowed_device_types, ALLOWED_AAGUIDS if name == n['use'] else PHONE_AAGUIDS
    return None


def _kinds_right(stage, name, n):
    found = _kinds(stage, name, n)
    return found is None or {str(t.aaguid) for t in found[0].all()} == set(found[1])


def _lead_place(p):
    """(the ordinary sign-in flow, the free order right after the step that asks for the name, or None)"""
    from authentik.flows.models import Flow, FlowStageBinding
    from authentik.stages.identification.models import IdentificationStage
    flow = Flow.objects.filter(slug=p['signin_flow']).first()
    if flow is None:
        return None, None
    asks = set(IdentificationStage.objects.all().values_list('pk', flat=True))
    rows = [b for b in FlowStageBinding.objects.filter(target=flow).select_related('stage').order_by('order') if b.stage.name != names(p)['redirect']]
    first = next((b.order for b in rows if b.stage_id in asks), None)
    if first is None:
        return flow, None
    after = min([b.order for b in rows if b.order > first], default=first + 10)
    return flow, first + 1 if first + 1 < after else None


def _look(p):
    """(problems, changes): what is not as the profile wants it. A problem stops apply."""
    from authentik.core.models import Application, Group, User
    from authentik.flows.models import Flow, FlowStageBinding
    from authentik.lib.config import CONFIG
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    n, problems, changes = names(p), [], []
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != p['expect_base_url'].rstrip('/'):
        problems.append('this authentik is not the one the profile names (expect_base_url)')
    if CONFIG.get_int('cache.timeout_policies'):
        problems.append('authentik keeps policy results (AUTHENTIK_CACHE__TIMEOUT_POLICIES is not 0): an ended period would go on')
    for name in (*p['staff_groups'], *p['other_groups'], p['caller_group']):
        if not Group.objects.filter(name=name).exists():
            problems.append(f'no group {name!r}')
    group = Group.objects.filter(name=p['group']).first()
    if group is None:
        changes.append(f'make the group {p["group"]!r}')
    elif group.is_superuser or group.parents.exists():
        problems.append(f'the group {p["group"]!r} has rights or stands below another group')
    for user in User.objects.filter(groups__name=p['group']):
        if user.type != 'external' or not isinstance((user.attributes or {}).get('unformat_outside'), dict):
            problems.append(f'account {user.pk} was not put into the group by the ERP\'s call: take it out (the group gives it nothing)')
    missing = {*ALLOWED_AAGUIDS, *PHONE_AAGUIDS} - {str(t.aaguid) for t in _types({*ALLOWED_AAGUIDS, *PHONE_AAGUIDS})}
    if missing or not ALLOWED_AAGUIDS or not PHONE_AAGUIDS:
        problems.append('authentik does not know these passkeys: ' + (', '.join(sorted(missing)) or 'the list is empty'))
    texts = _policies(p)
    found = {name: ExpressionPolicy.objects.filter(name=name).first() for name in texts}
    for name, policy in found.items():
        if policy is not None and not policy.expression.startswith(HEAD):
            problems.append(f'a policy {name} exists that this tool did not make')
        elif policy is None or texts[name] is not None and policy.expression != texts[name] or policy.execution_logging:
            changes.append(f'{"make" if policy is None else "renew"} the policy {name}')
    for name, (model, wants) in _stage_wants(p).items():
        stage = model.objects.filter(name=name).first()
        if stage is None or any(getattr(stage, key) != value for key, value in wants.items()) \
                or not _kinds_right(stage, name, n) \
                or name == n['redirect'] and getattr(stage.target_flow, 'slug', None) != n['signin']:
            changes.append(f'{"make" if stage is None else "renew"} the stage {name}')
    for slug, wants in _flow_wants(p).items():
        flow = Flow.objects.filter(slug=slug).first()
        if flow is None or any(getattr(flow, key) != value for key, value in wants.items()):
            changes.append(f'{"make" if flow is None else "renew"} the flow {slug}')
        rows = {b.order: b for b in FlowStageBinding.objects.filter(target=flow).select_related('stage')} if flow else {}
        for order, stage, policy in _steps(p)[slug] if flow else []:
            row = rows.get(order)
            if row is None or row.stage.name != stage or row.evaluate_on_plan or not row.re_evaluate_policies or row.policy_engine_mode != 'all' or not (
                    _bound(PolicyBinding.objects.filter(target=row), found[policy], *(2 * [stage == n['stage']])) if policy else not PolicyBinding.objects.filter(target=row).exists()):
                changes.append(f'{slug}: step {order}')
    flow, order = _lead_place(p)
    if flow is None or flow.designation != 'authentication':
        problems.append(f'{p["signin_flow"]!r} is not a sign-in flow')
    elif order is None:
        problems.append(f'{p["signin_flow"]}: no free place right after the step that asks for the name')
    else:
        rows = [b for b in FlowStageBinding.objects.filter(target=flow).select_related('stage') if b.stage.name == n['redirect']]
        if [(b.order, b.evaluate_on_plan, b.re_evaluate_policies, b.policy_engine_mode) for b in rows] != [(order, False, True, 'all')] \
                or not _bound(PolicyBinding.objects.filter(target=rows[0]), found[n['lead']], False, False):
            changes.append(f'{flow.slug}: the step that leads an outside reader into the own flow')
    ours = found[n['application']]
    for flow in _authorization_flows():
        others = [b for b in PolicyBinding.objects.filter(target=flow, enabled=True) if ours is None or b.policy_id != ours.pk]
        if others and flow.policy_engine_mode != 'all':
            problems.append(f'{flow.slug} has other policies in mode {flow.policy_engine_mode!r}: ours must hold on its own (mode all)')
        if flow.policy_engine_mode != 'all' or ours is None or not _bound(PolicyBinding.objects.filter(target=flow, policy=ours), ours, True, True):
            changes.append(f'{flow.slug}: the check on the application\'s sign-in')
    for app, need in _others(p):
        if need == 'ask':
            problems.append(f'{app.slug} has several rules of which one is enough (mode any): give it a staff group, or the mode all')
        elif need != 'keep':
            changes.append(f'{app.slug}: the rule without code that keeps outside readers out')
    providers = {x.client_id: x for x in OAuth2Provider.objects.all()}
    mapping = ScopeMapping.objects.filter(name=n['claim']).first()
    if mapping is None or (mapping.expression, mapping.scope_name) != (claim_expression(p), 'openid'):
        changes.append(f'{"make" if mapping is None else "renew"} the claim {n["claim"]}')
    for client in p['erp_clients']:
        provider = providers.get(client)
        if provider is None:
            problems.append(f'no application has the client id {client!r}')
        elif mapping is None or not provider.property_mappings.filter(name=n['claim']).exists():
            changes.append(f'{provider.name}: the claim')
    for slug in p['applications']:
        app = Application.objects.filter(slug=slug).first()
        if app is None:
            problems.append(f'no application {slug!r}')
            continue
        mine, staff = _staff_binding(p, app)
        unnamed = _unnamed(p, app)
        if unnamed:
            problems.append(f'{slug}: staff_groups does not name {", ".join(map(repr, unnamed))}, which stands on it')
        elif not mine and not staff:
            problems.append(f'{slug}: no group of staff_groups opens it')
        elif mine and staff or len(mine) > 1:
            problems.append(f'{slug}: a staff group stands beside our own rule')
        elif len(staff) > 1 and app.policy_engine_mode != 'any':
            problems.append(f'{slug}: in the mode "all" a person has to be in every staff group on it; our rule would ask for one')
        elif staff or not _bound(mine, found[_open_name(p, slug)], False, False) \
                or not _let_in(p, mine[0].policy.expression):
            changes.append(f'{slug}: also for outside readers')
    app = Application.objects.filter(slug=n['app']).first()
    if app is None or app.provider_id or app.policy_engine_mode != 'all' or not _bound(PolicyBinding.objects.filter(target=app), found[n['command']], False, False):
        changes.append(f'the application {n["app"]} for the ERP\'s calls')
    return problems, changes


def plan(profile):
    problems, changes = _look(checked(profile))
    return {'problems': problems, 'changes': changes}


def check(profile):
    """[] when everything is in place. Run it after every change of a flow, a provider, a passkey stage or authentik's version."""
    return sum(_look(checked(profile)), [])


# ---------- changing it ----------

def _bind(target, policy, negate, on_error, order=0):
    from authentik.policies.models import PolicyBinding
    PolicyBinding.objects.filter(target=target, policy=policy).delete()
    PolicyBinding.objects.create(target=target, policy=policy, order=order, enabled=True, negate=negate, failure_result=on_error, timeout=30)


def apply(profile, receipt_path):
    from django.db import transaction
    from authentik.core.models import Application, Group
    from authentik.flows.models import Flow, FlowStageBinding
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
    p, receipt = checked(profile), Path(receipt_path)
    n = names(p)
    problems, todo = _look(p)
    if problems:
        raise RuntimeError('; '.join(problems))
    if receipt.exists():                      # a rerun keeps the first state before
        said = json.loads(receipt.read_text(encoding='utf-8'))
        if (said['for'], said['name']) != (p['expect_base_url'], p['name']):
            raise RuntimeError('the receipt was written for another sign-in service')
    else:
        said = {'for': p['expect_base_url'], 'name': p['name'], 'group': p['group'], 'staff_groups': p['staff_groups'], 'other_groups': p['other_groups'],
                'modes': {}, 'staff': {}}
    for flow in _authorization_flows():
        said['modes'].setdefault(flow.slug, flow.policy_engine_mode)
    for slug in p['applications']:
        staff = _staff_binding(p, Application.objects.get(slug=slug))[1]
        if staff:
            said['staff'][slug] = [{'group': b.group.name, 'order': b.order} for b in staff]
        elif slug not in said['staff']:
            raise RuntimeError(f'{slug}: the receipt does not say which staff groups stood there')
        elif {row['group'] for row in _stood(said, slug)} - set(p['staff_groups']):
            raise RuntimeError(f'{slug}: a staff group of the receipt is not in staff_groups')
    for app, need in _others(p):
        if need == 'add':
            said.setdefault('apps', {}).setdefault(app.slug, app.policy_engine_mode)
    receipt.touch(mode=0o600)
    receipt.write_text(json.dumps(said, indent=2) + '\n', encoding='utf-8')
    with transaction.atomic():
        group = Group.objects.filter(name=p['group']).first() or Group.objects.create(name=p['group'], is_superuser=False, attributes={})
        texts = _policies(p)
        for slug in p['applications']:
            texts[_open_name(p, slug)] = open_expression(p, [row['group'] for row in _stood(said, slug)])
        policies = {name: ExpressionPolicy.objects.update_or_create(name=name, defaults={'expression': text, 'execution_logging': False})[0]
                    for name, text in texts.items()}
        flows = {slug: Flow.objects.update_or_create(slug=slug, defaults=wants)[0] for slug, wants in _flow_wants(p).items()}
        stages = {}
        for name, (model, wants) in _stage_wants(p).items():
            extra = {'target_flow': flows[n['signin']]} if name == n['redirect'] else {}
            stages[name] = model.objects.update_or_create(name=name, defaults={**wants, **extra})[0]
            listed = _kinds(stages[name], name, n)
            if listed:
                listed[0].set(_types(listed[1]))
        for slug, steps in _steps(p).items():
            for order, stage, policy in steps:
                rows = FlowStageBinding.objects.filter(target=flows[slug], order=order)
                row = next((b for b in rows if b.stage.name == stage), None)
                for wrong in [b for b in rows if row is None or b.pk != row.pk]:
                    wrong.delete()            # its policies go with it
                if row is None:
                    row = FlowStageBinding.objects.create(target=flows[slug], stage=stages[stage], order=order, evaluate_on_plan=False,
                                                          re_evaluate_policies=True, policy_engine_mode='all')
                else:
                    row.evaluate_on_plan, row.re_evaluate_policies, row.policy_engine_mode = False, True, 'all'
                    row.save()
                PolicyBinding.objects.filter(target=row).delete()
                if policy:
                    refuses = stage == n['stage']                 # it refuses unless the policy says yes; any other step is left out then. An error is no yes
                    _bind(row, policies[policy], refuses, refuses)
        flow, order = _lead_place(p)
        for row in list(FlowStageBinding.objects.filter(target=flow, stage=stages[n['redirect']])):
            row.delete()
        row = FlowStageBinding.objects.create(target=flow, stage=stages[n['redirect']], order=order, evaluate_on_plan=False, re_evaluate_policies=True,
                                              policy_engine_mode='all')
        _bind(row, policies[n['lead']], False, False)             # an error leads nobody anywhere
        for flow in _authorization_flows():
            if flow.policy_engine_mode != 'all':
                flow.policy_engine_mode = 'all'
                flow.save(update_fields=['policy_engine_mode'])
            last = PolicyBinding.objects.filter(target=flow).exclude(policy=policies[n['application']]).order_by('-order').first()
            _bind(flow, policies[n['application']], True, True, last.order + 1 if last else 0)
        for app, need in _others(p):
            if need == 'keep':
                continue
            for old in _keeps_out(p, app):
                old.delete()
            if need == 'add':
                if app.policy_engine_mode != 'all':         # first: in the mode "any" the rule would open the application
                    app.policy_engine_mode = 'all'
                    app.save(update_fields=['policy_engine_mode'])
                last = PolicyBinding.objects.filter(target=app).order_by('-order').first()
                order = last.order + 1 if last else 0
                PolicyBinding.objects.create(target=app, group=group, order=order, enabled=True, negate=True, failure_result=False)
                _bind(app, policies[n['other']], False, True, order + 1)
        mapping, _ = ScopeMapping.objects.update_or_create(name=n['claim'], defaults={'scope_name': 'openid', 'expression': claim_expression(p), 'description': ''})
        for client in p['erp_clients']:
            OAuth2Provider.objects.get(client_id=client).property_mappings.add(mapping)
        for slug in p['applications']:
            app = Application.objects.get(slug=slug)
            for old in sum(_staff_binding(p, app), []):
                old.delete()
            _bind(app, policies[_open_name(p, slug)], False, False, min(row['order'] for row in _stood(said, slug)))
        app, _ = Application.objects.update_or_create(slug=n['app'], defaults={'name': 'Outside readers: the ERP\'s calls', 'provider': None, 'meta_launch_url': '',
                                                                             'policy_engine_mode': 'all'})
        PolicyBinding.objects.filter(target=app).delete()
        _bind(app, policies[n['command']], False, False)
        _forget_plans()
        left = sum(_look(p), [])
        if left:
            raise RuntimeError('not in place, nothing was changed: ' + '; '.join(left))
    _forget_plans()
    return todo


def _forget_plans():
    """authentik keeps planned flows: without this the old plan would be used until it runs out."""
    from django.core.cache import cache
    keys = cache.keys('goauthentik.io/flows/planner/*') if hasattr(cache, 'keys') else []
    if keys:
        cache.delete_many(keys)


def everybody_out(said):
    """The way back also without the ERP: nobody of the group can sign in any more. `said`: the receipt or the profile. Answers how many."""
    from django.db import transaction
    from authentik.core.models import User
    p = {'other_groups': [], 'staff_groups': [], 'gate_addresses': [], 'erp_clients': [], 'hours': HOURS, 'days': DAYS, 'caller_group': '',
         'public_key': '', 'site': '', 'name': 'outside-reader', 'group': 'Outside Readers', **said}
    space, count = {}, 0
    exec(compile(f'SETTINGS = {_settings(p)!r}\n{RULE}', 'rule', 'exec'), space)
    with transaction.atomic():
        for user in list(User.objects.filter(groups__name=p['group'])):
            row = User.objects.select_for_update().filter(pk=user.pk).first()
            mark = (row.attributes or {}).get('unformat_outside')
            if isinstance(mark, dict) and row.type == 'external' and not space['staff'](row):
                space['shut'](row, mark)
                count += 1
    return count


def rollback(receipt_path):
    """Every outside reader is out, their accounts stay switched off, and everything else this tool made is gone. Answers "rolled back", and what
    somebody has to look at. A staff group that is gone is left out; with none left it stops, because an application without a rule is open to everybody."""
    from django.db import transaction
    from authentik.core.models import Application, Group
    from authentik.flows.models import Flow
    from authentik.policies.expression.models import ExpressionPolicy
    from authentik.policies.models import PolicyBinding
    from authentik.providers.oauth2.models import ScopeMapping
    said = json.loads(Path(receipt_path).read_text(encoding='utf-8'))
    if os.environ.get('AUTHENTIK_WEB__BASE_URL', '').rstrip('/') != said['for'].rstrip('/'):
        raise RuntimeError('the receipt was written for another sign-in service')
    n, notes = names(said), []
    with transaction.atomic():
        everybody_out(said)
        for slug in said['staff']:
            app = Application.objects.filter(slug=slug).first()
            if app is not None:
                there = [(Group.objects.filter(name=before['group']).first(), before) for before in _stood(said, slug)]
                notes += [f'{slug}: there is no group {before["group"]!r} any more, it was not put back' for group, before in there if group is None]
                there = [(group, before) for group, before in there if group is not None]
                if not there:
                    raise RuntimeError(f'{slug}: none of its staff groups is there any more: make one of them first')
                if len(there) > 1 and app.policy_engine_mode != 'any':
                    notes.append(f'{slug}: in the mode "all" a person has to be in every one of its groups')
                PolicyBinding.objects.filter(target=app, policy__name=_open_name(said, slug)).delete()
                for group, before in there:
                    if not PolicyBinding.objects.filter(target=app, group=group).exists():
                        PolicyBinding.objects.create(target=app, group=group, order=before['order'], enabled=True, negate=False, failure_result=False)
        for app in Application.objects.all():
            for row in _keeps_out(said, app):
                row.delete()
            before = said.get('apps', {}).get(app.slug, app.policy_engine_mode)
            if before != app.policy_engine_mode and len(PolicyBinding.objects.filter(target=app)) < 2:      # with more, "any" would open it wider
                app.policy_engine_mode = before
                app.save(update_fields=['policy_engine_mode'])
        for flow in _authorization_flows():
            others = PolicyBinding.objects.filter(target=flow).exclude(policy__name=n['application'])
            if not others.exists() and said['modes'].get(flow.slug, flow.policy_engine_mode) != flow.policy_engine_mode:
                flow.policy_engine_mode = said['modes'][flow.slug]
                flow.save(update_fields=['policy_engine_mode'])
        for rows in (Application.objects.filter(slug=n['app']), Flow.objects.filter(slug__in=[n['signin'], n['enroll']]), ScopeMapping.objects.filter(name=n['claim']),
                     *(model.objects.filter(name=name) for name, (model, _) in _stage_wants({**said, 'hours': HOURS, 'site': ''}).items()),
                     ExpressionPolicy.objects.filter(name__in=[n['other'], *(n[kind] for kind in CALLS), *(_open_name(said, slug) for slug in said['staff'])])):
            for row in list(rows):
                row.delete()                  # steps and bindings go with them
    _forget_plans()
    return '; '.join(['rolled back', *notes])
