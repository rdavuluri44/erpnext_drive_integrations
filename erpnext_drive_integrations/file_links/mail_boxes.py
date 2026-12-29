"""Which mailboxes a received file came to, and which a person has now (P17; owner, 29 December 2026: a received file opens
for who has the mailbox it arrived in, for every mailbox, and for whom it was sent on to).

* **A mailbox is its id and the moment it was made, never its address.** The mail server counts ids upwards and gives none
  twice; the moment also tells a mailbox from one with the same id on a server that was set up anew. So an address that is
  given to somebody new opens nothing old, and a mailbox with a new name keeps its files.
* **Who has a mailbox now** is asked at every opening: the login from the sign-in service (`custom_hr/mail_reach.py`), the
  account it signs in to, the shared mailboxes that account is a member of, and one that was opened for them for a time
  (`custom_hr/mailbox_access.py`).
* **An address becomes mailboxes** right after the mail: the account with this address or second address, everybody on a
  mailing list, or the mailbox that takes a domain's unknown addresses. A mailbox made after the mail is never one of them.
* **What is not known is not guessed** (`Unknown`): nobody is let in by an address alone; the page says to try again. So also for an
  account the mail server names without the moment it was made, and only for its person and the members of such a shared mailbox: it opens
  nothing, and nobody else waits for it. The administrators hear of it.
* **A quote lets nobody in by the back door.** When one of ours mails the link without being able to open the file, their mailboxes and those
  they mailed it to are kept in `out`. A reply with the link only in its quoted part shares the file with none of them, only with whom its
  writer adds; a link its writer put in shares it with all.

The list comes from the mail server through the account-listing login of the mail alerts (`cloud_mail_alerts`); it needs
the rights to read accounts, mailing lists and domains. Written with AI assistance (Claude).
"""
import base64
import gzip
import json
import time
import urllib.request
from datetime import datetime, timezone

import frappe

from erpnext_drive_integrations.file_links import mail_calls

CACHE = 'mail-files-boxes'
KEEP_SECONDS = 120
FAILED, FAILED_SECONDS = 'failed', 60
CLOCKS = 60             # two servers' clocks may differ by so much
LATE = 86400            # an address nobody has: so long it may still become known, for example a list that could not be read
WAITS_MAX = 1000
NONE = {'ids': (), 'wait': (), 'out': ()}
OLD = json.dumps({'ids': [], 'wait': [['', 0, None]]})      # from before the rule: `who_opens.settle_old` has not run yet
ASK = (('x:Account/get', {'properties': ['id', '@type', 'name', 'emailAddress', 'memberGroupIds', 'domainId', 'aliases', 'createdAt']}),
       ('x:MailingList/get', {'properties': ['id', 'name', 'domainId', 'aliases', 'recipients']}),
       ('x:Domain/get', {'properties': ['id', 'name', 'aliases', 'catchAllAddress']}))


class Unknown(Exception):
    """Nobody can say now which mailboxes these are."""


# ---------- the mail server's list, without Frappe ----------

def _low(value):
    return str(value or '').strip().lower()


def _names(value):
    return [_low(k) for k, v in value.items() if v] if isinstance(value, dict) else [_low(v) for v in value or ()]


def _rows(value):
    return list(value.values()) if isinstance(value, dict) else list(value or ())


def _born(row):
    try:
        moment = datetime.fromisoformat(str(row.get('createdAt')).replace('Z', '+00:00'))
    except ValueError:
        return None
    return int((moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).timestamp())


class Directory:
    """`accounts`, `lists` and `domains` as the mail server gives them; None: it did not let us read them."""

    def __init__(self, accounts, lists, domains):
        self.complete = lists is not None and domains is not None
        self.unborn, self.unborn_ids = set(), set()     # accounts without the moment they were made
        self.born, self.logins, self.by_id, self.members = {}, {}, {}, {}
        self.addresses, self.lists, self.others, self.shared = {}, {}, {}, set()
        named = {}
        for row in domains or ():
            named[row.get('id')] = [n for n in [_low(row.get('name')), *_names(row.get('aliases'))] if n]
            for name in named[row.get('id')]:
                self.others[name] = _low(row.get('catchAllAddress'))
        for row in accounts:
            domain = _low(row.get('emailAddress')).partition('@')[2]
            if domain and not named.get(row.get('domainId')):
                named[row.get('domainId')] = [domain]
        for row in accounts:
            born = _born(row)
            if born is None or not row.get('id'):
                self.unborn |= {_low(row.get('name')), *self._addresses(row, named)} - {''}
                self.unborn_ids.add(row.get('id'))
                continue
            key = f"{row['id']}@{born}"
            self.born[key], self.by_id[row['id']] = born, key
            self.members[key] = [g for g, there in (row.get('memberGroupIds') or {}).items() if there]
            mine = self._addresses(row, named)
            for address in mine:
                self.addresses.setdefault(address, set()).add(key)
            for login in {_low(row.get('name')), *mine} - {''}:
                self.logins.setdefault(login, set()).add(key)
                if row.get('@type') == 'Group':
                    self.shared.add(login)
        for row in lists or ():
            for address in self._addresses(row, named):
                self.lists[address] = _names(row.get('recipients'))

    @staticmethod
    def _addresses(row, named):
        found = {_low(row.get(k)) for k in ('emailAddress', 'name') if '@' in str(row.get(k) or '')}
        parts = [(_low(row.get('emailAddress') or row.get('name')).partition('@')[0], row.get('domainId'))]
        parts += [(_low(a.get('name')), a.get('domainId')) for a in _rows(row.get('aliases')) if a.get('enable') is not False]
        return found | {f'{name}@{domain}' for name, number in parts if name for domain in named.get(number) or ()}

    def is_shared(self, login):
        """Whether this is a shared mailbox, and not the account of a person or a program."""
        return _low(login) in self.shared

    def boxes(self, address, at, seen=(), missed=None):
        """The mailboxes a mail to this address reached at that moment. `missed` gets the addresses whose account is not known well enough."""
        address = _low(address)
        name, _, domain = address.partition('@')
        plain = f"{name.partition('+')[0]}@{domain}"
        if plain in seen or len(seen) > 5:
            return set()
        for one in dict.fromkeys((address, plain)):
            if one in self.unborn:
                if missed is not None:
                    missed.append(one)
                return set()
            if one in self.addresses:
                return {key for key in self.addresses[one] if self.born[key] <= at + CLOCKS}
            if one in self.lists:
                return set().union(*(self.boxes(each, at, (*seen, plain), missed) for each in self.lists[one]))
        catch = self.others.get(domain)
        return self.boxes(catch, at, (*seen, plain), missed) if catch else set()

    def accounts(self, address, seen=()):
        """The accounts behind an address of ours now, through mailing lists too; an empty set when any of it is no account of ours."""
        address = _low(address)
        name, _, domain = address.partition('@')
        plain = f"{name.partition('+')[0]}@{domain}"
        for one in dict.fromkeys((address, plain)):
            if one in self.addresses:
                return set(self.addresses[one])
            if one in self.lists and one not in seen and len(seen) <= 5:
                parts = [self.accounts(each, (*seen, one)) for each in self.lists[one] if each not in seen and each != one]
                return set().union(*parts) if all(parts) else set()
        if not self.complete:
            raise Unknown
        return set()

    def names(self, box):
        """The login and the addresses of an account."""
        return {name for name, boxes in self.logins.items() if box in boxes}

    def of_login(self, login):
        """The mailboxes a mail login has now: its own and the shared ones it is a member of."""
        own = self.logins.get(_low(login)) or set()
        return own | {self.by_id[g] for key in own for g in self.members[key] if g in self.by_id} if len(own) == 1 else set()

    def unsure(self, login):
        """Whether this login may have a mailbox that is not known well enough."""
        login = _low(login)
        return login in self.unborn or any(g in self.unborn_ids for key in self.logins.get(login) or () for g in self.members[key])


# ---------- what is kept with a file ----------

def fresh(addresses, at):
    """The text kept with a mail or a file: `ids`, its mailboxes; `wait`: [address, when, by whom, whether the link stood only in a
    quote], not looked up yet; `out`: the mailboxes a quote does not let in. `by` is the mail account that sent it on, None when
    nobody needs to be asked, '' when it is settled that they could not open it."""
    return json.dumps({'ids': [], 'wait': [[a, int(at), None] for a in addresses][:WAITS_MAX]})


def read(text):
    try:
        found = json.loads(text or '{}')
        return {'ids': list(found.get('ids') or []), 'wait': [[*w, False][:4] for w in found.get('wait') or [] if len(w) in (3, 4)],
                'out': list(found.get('out') or [])}
    except (ValueError, TypeError, AttributeError):
        return {'ids': [], 'wait': [], 'out': []}


def settled(kept, first, directory, may, now):
    """`kept` with what can be looked up now. `first`: the same of the mail itself, for a file. `may(account)`: the mailboxes
    of the account that sent it on: only who could open the file shares it."""
    ids, wait, out, doubt = set(kept['ids']), [], set(kept['out']), set()
    for address, at, by, quoted in kept['wait']:
        if not address:                 # `OLD`
            wait.append([address, at, by, quoted])
            continue
        theirs, missed = set(), []
        found = directory.boxes(address, at, missed=missed)
        if by is not None:
            try:
                theirs = may(by)
                if not theirs & {*ids, *first['ids']}:
                    if directory.unsure(by) or ((first['wait'] or wait) and now - at <= LATE):
                        raise Unknown
                    out |= theirs | found
                    wait += [[one, at, '', quoted] for one in missed]       # not let in by a quote either, once it is known who it is
                    continue
            except Unknown:
                wait.append([address, at, by, quoted])
                doubt |= found | (theirs or directory.of_login(by))     # a quote after it waits for these
                continue
        wait += [[one, at, None, quoted] for one in missed]     # only this one: a list is taken as it was
        if not found and not missed and not (directory.complete and now - at > LATE):
            wait.append([address, at, None, quoted])
        if quoted:
            found -= out - ids
            if found & doubt - ids:
                wait.append([address, at, None, True])
                found -= doubt - ids
        ids |= found
    return {'ids': sorted(ids), 'wait': wait, 'out': sorted(out)}


# ---------- asking ----------

def _ask():
    from erpnext_drive_integrations.notifications import mail as alerts
    config = alerts._config()
    if not config.get('account_reader_file') or not config.get('jmap_url'):
        raise Unknown
    reader = json.loads(alerts._read_file(config['account_reader_file']))
    credential = base64.b64encode(f"{reader['login']}:{reader['secret']}".encode()).decode()
    body = json.dumps({'using': ['urn:ietf:params:jmap:core'],
                       'methodCalls': [[call, question, str(n)] for n, (call, question) in enumerate(ASK)]}).encode()
    request = urllib.request.Request(config['jmap_url'].rstrip('/') + '/jmap', data=body, headers={
        'Authorization': 'Basic ' + credential, 'Content-Type': 'application/json'})
    del credential, reader
    with urllib.request.urlopen(request, timeout=10) as response:
        data = response.read()
    if data[:2] == b'\x1f\x8b':
        data = gzip.decompress(data)
    found = {number: result.get('list') or [] for name, result, number in json.loads(data)['methodResponses'] if name != 'error'}
    if not found.get('0'):
        raise Unknown
    return [found['0'], found.get('1'), found.get('2')]


def directory(ask=True):
    """The mail server's list, at most two minutes old. `ask=False`: only when it is at hand."""
    kept = frappe.cache.get_value(CACHE)
    if kept is None and ask:
        try:
            kept = _ask()
        except Exception as error:  # noqa: BLE001 - whatever it is, nobody is let in by a guess
            mail_calls.log('the mail server did not say who has which mailbox', error)
            kept = FAILED
        frappe.cache.set_value(CACHE, kept, expires_in_sec=FAILED_SECONDS if kept == FAILED else KEEP_SECONDS)
    if kept is None or kept == FAILED:
        raise Unknown
    return Directory(*kept)


def without_a_birth():
    """On the server only (`bench execute`), before `mail_take_files` or `mail_put_links` goes on: the logins of the accounts the mail server
    names without the moment they were made. None may be left."""
    return sorted(directory().unborn)


def _lent(found, own):
    """The personal mailboxes of others that were opened for this account and are open now. A shared one is a membership."""
    if not own or not frappe.conf.get('cloud_mailbox_access'):
        return set()
    from erpnext_drive_integrations.custom_hr import mailbox_access as access, ownership
    try:
        state = access.read()
        if state is ownership.UNREADABLE:
            raise Unknown
        now = time.time()
        mine = [one for one in state['open'].values() if one['kind'] in ('left', 'emergency')
                and found.by_id.get(one['login_id']) in own and not (one['until'] and now >= one['until'])]
        if not mine:
            return set()
        approved, people = access._now()
        both, admins = access.heads(approved, people)[1], access._administrators(approved, people)
        return {found.by_id[one['mailbox_id']] for one in mine if one['mailbox_id'] in found.by_id
                and not access._over(one, state, admins, approved, people) and access._still(one, state, both, approved, people)}
    except Exception as error:  # noqa: BLE001 - not known, so nobody is let in by it
        raise Unknown from error


def of_account(found, login):
    """The mailboxes a mail account may read now."""
    own = found.of_login(login)
    return own | _lent(found, own)


def login_of(user):
    """The mail login of an ERP user: '' when they have none."""
    from erpnext_drive_integrations.custom_hr import mail_reach
    login = mail_reach.signin_login(user)
    if login is None:
        if frappe.cache.get_value(mail_reach.CACHE_ATTRIBUTE + _low(user)) == mail_reach.FAILED:
            raise Unknown       # the sign-in service is away: an older source could name a mailbox they no longer have
        login = mail_reach.logins_by_address([user], frappe.conf.get('cloud_mail_logins')).get(user)
    return login or ''


class Person:
    """The mailboxes a person has now, looked up once and only when they are needed."""

    def __init__(self, user):
        self.user, self.own, self.lent, self.login = user, None, None, ''

    def has(self, mail, file):
        """Whether they have one of the mailboxes in the two kept texts: the mail's, and the file's own (it was sent on to them)."""
        if self.own is None:
            self.login = login_of(self.user)
            self.own = directory().of_login(self.login) if self.login else set()
        if not self.own:
            if self.login and directory().unsure(self.login):
                raise Unknown
            return False
        found, now = directory(), int(time.time())
        first = settled(read(mail), NONE, found, lambda by: set(), now)
        then = settled(read(file), first, found, lambda by: of_account(found, by), now)
        theirs = {*first['ids'], *then['ids']}
        if self.own & theirs:
            return True
        if self.lent is None:
            self.lent = _lent(found, self.own)
        if self.lent & theirs:
            return True
        waits = [*first['wait'], *then['wait']]
        # It may have come through a list or an account we could not read, or it is from before the rule, or it is not settled yet whether who
        # sent it to them could open it.
        if (waits and not found.complete) or found.unsure(self.login) or any(
                not address or (by and self.own & found.boxes(address, at)) for address, at, by, _ in waits):
            raise Unknown
        return False
