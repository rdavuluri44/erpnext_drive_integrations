"""Make a chat name for every person of the sign-in service who has none yet (P146, C5; owner, 1 December 2026).

A person signs in to chat only with a chat name: the chat server makes their address `@<chat name>:<server name>`
from the `chat_name` attribute the sign-in service holds (scope `chat`). Until the sign-up service makes it at
onboarding (P82), this script makes the missing ones before a release, so nobody types them by hand.

The rule (owner, 27 November 2026): `firstname.initial`, lower case, with a number on a clash (`asha.d`,
`asha.d2`). A name, once made, is never changed and never given to someone else, because a chat address cannot be
renamed and the chat server keeps the old account: a deactivated person's name stays taken, and so does every name
any account of the sign-in service holds (service accounts and the first administrator included). People who leave
are deactivated, never deleted, so their names stay taken (docs/sop/chat-names.md). A name that a deleted account
once had cannot be seen here; the business system's step checks the chat server for an existing account before it
writes. A person whose name gives no first name and initial (one word, or no Latin letters) is counted and left for
an administrator, never guessed.

Run inside the sign-in service (authentik 2026.8), from its own shell, with the script on standard input:

    docker exec -i -e CHAT_NAMES_RUN=1 <server container> ak shell < chat_names.py             # look only
    docker exec -i -e CHAT_NAMES_RUN=1 -e CHAT_NAMES_APPLY=1 \\
        -e CHAT_NAMES_OUT=/tmp/chat-names.json <server container> ak shell < chat_names.py         # make them

It prints counts only, never a name. Run again, it changes nothing: people who have a name keep it. With
`CHAT_NAMES_OUT` it also writes, readable by its owner only, every active person's mail address and chat name as
the sign-in service now holds them, for the business system's User records
(`erpnext_drive_integrations.chat_rooms.names.apply_chat_names`). A mail address held by more than one account is
left out of that file (counted as `duplicate_mail`), so a name never reaches the wrong person. The file must not
exist yet (it is never overwritten or followed through a link). It is personal data: move it on the server only,
and delete it after use (docs/sop/chat-names.md).
"""
import json
import os
import re
import unicodedata

# The same rule as the business system's (erpnext_drive_integrations/chat_rooms/rules.py, CHAT_NAME).
CHAT_NAME = re.compile(r'[a-z][a-z0-9]*\.[a-z][a-z0-9]{0,2}')
ATTRIBUTE = 'chat_name'
FIRST_NAME_LIMIT = 20
LARGEST_NUMBER = 99
# The sign-in service's own first administrator is not a person of the company.
LEFT_OUT = {'akadmin'}


def words(full_name):
    """The Latin letters of a name, as lower-case words, with accents taken off (an accented e counts as e)."""
    plain = unicodedata.normalize('NFKD', str(full_name or ''))
    plain = ''.join(ch for ch in plain if not unicodedata.combining(ch)).lower()
    return re.findall(r'[a-z]+', plain)


def base_name(full_name):
    """`firstname.initial`, or None. The first name is the first word of two letters or more (so "K. Ravi" gives
    ravi.k); the initial is the first letter of the last other word."""
    parts = words(full_name)
    first = next((i for i, word in enumerate(parts) if len(word) >= 2), None)
    if first is None:
        return None
    others = parts[:first] + parts[first + 1:]
    if not others:
        return None
    return parts[first][:FIRST_NAME_LIMIT] + '.' + others[-1][0]


def valid(name):
    return bool(name) and bool(CHAT_NAME.fullmatch(str(name)))


def propose(people):
    """people: [{'key': any, 'name': full name, 'chat_name': existing or None, 'active': bool}] in the order they
    joined (earlier people get the plain name). Returns (new names by key, counts). Existing names, valid or not,
    are kept and stay taken; only active people without one get a new name."""
    taken = {str(p['chat_name']).lower() for p in people if p.get('chat_name')}
    made, counts = {}, {'people': 0, 'had_name': 0, 'invalid': 0, 'made': 0, 'needs_name': 0, 'no_free_number': 0}
    for person in people:
        if not person.get('active'):
            continue
        counts['people'] += 1
        existing = person.get('chat_name')
        if existing:
            counts['had_name' if valid(existing) else 'invalid'] += 1
            continue
        base = base_name(person.get('name'))
        if not base:
            counts['needs_name'] += 1
            continue
        candidates = [base] + [base + str(n) for n in range(2, LARGEST_NUMBER + 1)]
        name = next((c for c in candidates if c not in taken and valid(c)), None)
        if not name:
            counts['no_free_number'] += 1
            continue
        taken.add(name)
        made[person['key']] = name
        counts['made'] += 1
    return made, counts


def held_by_mail(accounts):
    """accounts: [{'mail', 'chat_name', 'active', 'person'}]. Returns ({mail: chat name} for active people with a
    valid name, the number of mail addresses left out because more than one account holds them)."""
    holders = {}
    for account in accounts:
        mail = str(account.get('mail') or '').strip().lower()
        if mail:
            holders[mail] = holders.get(mail, 0) + 1
    duplicates = {mail for mail, number in holders.items() if number > 1}
    held = {}
    for account in accounts:
        mail = str(account.get('mail') or '').strip().lower()
        if mail and mail not in duplicates and account.get('active') and account.get('person') \
                and valid(account.get('chat_name')):
            held[mail] = account['chat_name']
    return held, len(duplicates)


def write_private(path, data):
    """A new file, readable by its owner only; never an existing file, never through a link."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    descriptor = os.open(path, flags, 0o600)
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(descriptor, 0o600)
        handle = os.fdopen(descriptor, 'w', encoding='utf-8')
    except BaseException:
        os.close(descriptor)
        raise
    with handle:
        json.dump(data, handle, indent=1, sort_keys=True)


def run(apply=False, out=None):
    """Inside the sign-in service only: reads its people, makes the missing names when `apply`, and returns counts."""
    from django.db import transaction
    from authentik.core.models import User, UserTypes

    everyone = list(User.objects.all().order_by('pk'))
    # Every account's name is taken, whatever its kind; only active company people get a new one.
    people = [{'key': u.pk, 'name': u.name,
               'active': u.is_active and u.type == UserTypes.INTERNAL and u.username not in LEFT_OUT,
               'chat_name': (u.attributes or {}).get(ATTRIBUTE)} for u in everyone]
    made, counts = propose(people)
    if apply and made:
        with transaction.atomic():
            for user in User.objects.select_for_update().filter(pk__in=list(made)):
                attributes = dict(user.attributes or {})
                if attributes.get(ATTRIBUTE):  # someone set it meanwhile: keep theirs
                    continue
                attributes[ATTRIBUTE] = made[user.pk]
                user.attributes = attributes
                user.save(update_fields=['attributes'])
    counts['applied'] = bool(apply)
    accounts = [{'mail': u.email, 'chat_name': (u.attributes or {}).get(ATTRIBUTE), 'active': u.is_active,
                 'person': u.type == UserTypes.INTERNAL and u.username not in LEFT_OUT}
                for u in User.objects.all()]
    held, counts['duplicate_mail'] = held_by_mail(accounts)
    if out:
        write_private(out, held)
        counts['written'] = len(held)
    return counts


if os.environ.get('CHAT_NAMES_RUN') == '1':
    print(json.dumps(run(apply=os.environ.get('CHAT_NAMES_APPLY') == '1', out=os.environ.get('CHAT_NAMES_OUT')),
                     sort_keys=True))
