# Outside readers: a passkey of their own laptop, for a time, for the ERP only (P414)

For auditors and others from outside whom the ERP lets read for some days. How it is used is in the guide
[sign-in](../../../docs/guides/sign-in.md#outside-readers); this page is for the person who runs the sign-in service. Made with AI assistance.
Tried with stand-ins (`tests/test_outside_reader_signin.py`, `tests/test_outside_signin.py`); `test_native.py` asked a real authentik
2026.8.7 on GitHub's machine, with passkeys made in software: 76 checks, all passed (29 December 2026). **Not tried with a real Windows Hello, a real Mac or a real phone, nor on any site of ours.**

## What it makes

| Object | What it does |
|:--|:--|
| group `Outside Readers` | who they are, together with the account's type `external` and its period (`unformat_outside`); the group alone gives nothing |
| flow `outside-reader-passkey` | the link of the invitation: made when the ERP has seen the laptop's browser, lives a quarter of an hour, used up when it is opened; the passkey of the one place it is for (the laptop's own, or on our computers the phone's) is made and used once, and the ERP's sign-in goes on by itself |
| flow `outside-reader-signin` | every later sign-in, without a name ("Who types a name" below). It cannot be opened by its address: the page that asks for the passkey at once leads there (`../signin-page`, setting `outside_readers`), and so does a step right after the name in the ordinary flow |
| rule `outside-reader-proven` | for that page: whether the passkey just proven there is an outside reader's |
| rule `outside-reader-answer` | for that page too: whether the answer that just came is the phone's passkey of an outside reader, on a computer of ours. Then our own step `outside-reader-use-phone-passkey`, which also stands there, checks it against our list, and the staff's step does not |
| in the same flow, on our own computers only (P415) | the passkey in the person's phone; before there is one, on to the ERP's page `/outside-office`; see below |
| a plain group rule on every other application without a staff group, and a policy beside it that says why | refuses an outside reader also when our own check breaks |
| a policy on every authorization flow | an outside reader opens the ERP and nothing else, in the period, with a sign-in not older than `hours` |
| a policy in the place of the staff groups on the ERP's applications | the staff as before; an outside reader only with a sign-in of the own flow |
| claim `unformat_outside` | tells the ERP the case, the end and the place of the sign-in (`laptop` or `office`) |
| application `outside-reader-commands` | hears the ERP's signed calls: `admit`, `invite`, `dismiss`, `tidy` |

The ordinary flow, its key check and its list of passkeys are not changed. So Windows Hello, on the list `outside_readers` of
`../passkey-providers.json` only, opens nothing for anybody else, neither when a key is made nor at a sign-in.

## Who types a name

| Where | What the person does |
|:--|:--|
| the first time on the own laptop | opens the link from the mail; no name |
| later on the own laptop | the laptop's own passkey, asked for at once; no name. In a browser that has lost its cookies: "Use email instead", once |
| the first time on our computers | the mail address, which leads to the page for the code from the mail: there is no passkey yet that could say who it is |
| later on our computers | scans the QR of the sign-in page, like the staff; no name |

**Nothing is easier to get into by this.** A mail address was never a proof. What lets in is asked after the passkey, in one place (`key`), and is the same with and without a name: the one passkey made for
this person and this place, its kind, the gate, the period. The two lists stay apart, also on the page for everybody: the staff's step takes the staff's kinds only. A guest's Android phone has a Google passkey, which the staff may
not use; its answer, and no other, goes to our own step there (`outside-reader-answer`). Who it is not meant for meets the staff's step, which refuses a Google passkey by itself. On an error there the guest is refused and types the name.

## On our own computers (P415)

The ERP says for each person where they may read (`ways`): `laptop`, `office` or both. The place is the address the sign-in service itself sees: through one
of `gate_addresses` it is `office`, else `laptop`. That is the gate, not yet the proof of the single computer; the ERP asks for that one.

- **In the office** only a passkey in the person's phone counts (list `outside_readers_phones`), reached over QR and Bluetooth. Before there is one, the sign-in goes on to
  `https://<site>/outside-office`. The ERP proves the single computer there, checks the code from its own mail, and asks for a link for `office`, which works through a gate only. The code
  never comes to this service: it sees only the address of a gate, so it could not tell which of our computers a wrong one came from.
- **Elsewhere** only the laptop's own passkey counts. A session opens the ERP only at the place where it was made.
- **The holder.** The phone's passkey hangs on a second account, `<address> - office`: switched off, no mail address, in no group, in the folder `outside-readers/phones`. Nobody signs in as it;
  the login is always the person's one account. It is needed because a phone replaces a passkey by a new one of the same account, so with one Apple account the laptop's would be gone.
  Never switch it on: every application refuses it then, and `tidy` deletes it within the hour. `invite` makes it; `dismiss`, a new link, taking the place away, the end of the period, `tidy` and the way back delete it.

## What the mark of a passkey proves

**Nothing certain.** A passkey says of itself what it is (its AAGUID). authentik asks the browser for a certificate of the maker, but also takes a
key that sends none, and does not check the certificate against the maker's. So a program written for it can call itself Windows Hello. What holds
without the mark: the key was made with the one link that went to this person's own mail address, only that key counts, it opens only the ERP, read-only,
until the last day, and an administrator can end it at once.

The marks of Windows Hello and of the Mac are from the community's published list, `aaguid.json` in
github.com/passkeydeveloper/passkey-authenticator-aaguids, commit `d6ec190a6127abfeeb51862755f4aefbc117c616` (16 December 2026), read on 28 December 2026.

## Setting it up

1. The private profile, for example:

```json
{"expect_base_url": "https://signin.example.com",
 "site": "erp.example.com",
 "public_key": "<full_rights.public_key() of the ERP>",
 "caller_group": "Phone sign-up issuers",
 "staff_groups": ["Workspace Users"],
 "other_groups": ["Apple Passwords Exception", "Mail Archive Readers"],
 "erp_clients": ["erpnext", "the-client-id-of-the-erp-gateway"],
 "applications": ["erpnext", "erp-gateway"],
 "signin_flow": "default-authentication-flow",
 "gate_addresses": ["10.0.1.250", "10.0.1.251"],
 "hours": 8,
 "days": 90}
```

   | Setting | Default | Range | Who |
   |:--|:--|:--|:--|
   | `hours` | 8 | 1 to 8; the same as the ERP's `outside_session_hours` | operator |
   | `days` | 90 | 1 to 90; the longest period; the ERP's own limit is asked first | operator |
   | `name`, `group` | `outside-reader`, `Outside Readers` | small letters, digits, "-"; a group of its own. The ERP calls `outside-reader-commands`: keep the name | operator |
   | `site`, `public_key` | none | the ERP's site name and public key | operator |
   | `caller_group` | none | the group of the ERP's own service account | operator |
   | `staff_groups`, `other_groups` | none | every group whose members are never outside readers; one or more of the first open each of `applications`, and no group outside the first may stand there: `plan` names it and `apply` stops. With more than one the application is in the mode "any" | operator |
   | `erp_clients`, `applications` | none | the ERP's client and the one of the gateway in front of it; their applications | operator |
   | `signin_flow` | none | the ordinary sign-in | operator |
   | `gate_addresses` | none | the gates of the thin clients and the Windows clients: not for outside readers | operator |

2. In `ak shell`: load `outside_reader.py`, then `plan(profile)`, `apply(profile, '<receipt>')`, `check(profile)` (must be `[]`).
3. The app-keys rule (P173): apply it again. It knows both flows by name (`outside-reader-signin`, `outside-reader-passkey`), looks for our own check in them, and leaves our passkey steps as they are. Nothing to list.
   With another `name` in this profile it does not know them and refuses Windows Hello: keep the name.
4. `browser-block/`: `"outside_readers": {"group": "Outside Readers", "staff": ["Workspace Users", "Apple Passwords Exception", "Mail Archive Readers"]}` into its profile, the same groups as here; then
   apply it again. Also apply `thinclient-only/` again where it is used: both put their check before every login step, also the two new ones.
5. `invite-recovery/install_native.py` sets the list of passkeys of **every** step that makes one: after each run of it, `check(profile)` here says "renew the stage", and `apply` puts it right. Until then no
   link works; nobody gets more than before.
6. The list of a real try, on the test site: `test_native.py`'s run is green for this version; a made-up person with Windows Hello and one with a Mac make a key and read; the same person on a phone, at Drive, mail, chat and the
   documents is refused; a member of the staff with Windows Hello is refused; the end is seen with a period of a few minutes.

## Afterwards

- **Every day:** whoever installs it sets up `check(profile)` on a schedule, at least daily, with a message to an administrator when it is not `[]`. An
  application added later is named by it until the next `apply`. Nothing here sets the schedule up; it counts as done when it has run once and said so.
- **After every change** of a flow or an application, and after each run of another tool that changes them: `check(profile)`, and `apply` when it names something.
- **After every upgrade of authentik** (register: AUTHENTIK-26), before the upgrade counts as done: `check(profile)` is `[]`, and one member of the staff signs
  in to the ERP afresh. Our policy stands in the place of the staff groups there and refuses when it breaks, so a fault would stop everybody's sign-in to the ERP.
  The way out is `rollback('<receipt>')`, which puts the staff groups back; keep the receipt at hand during the upgrade.

## The ERP's calls and their codes

`GET /api/v3/core/applications/outside-reader-commands/check_access/` with the ERP's token in `Authorization: Bearer` and the header `X-Unformat-Outside`: `base64(call).base64(signature)`, Ed25519 over
`["unformat-outside-1", site, call]`. Good for 5 minutes and once. No mail address stands in an address. The code is in the event log (`custom_outside_reader`); an address, a key or a link never is.

| Code | Why |
|:--|:--|
| `caller`, `proof`, `fields`, `late`, `action` | not the ERP's account; not its signature for this site; not a whole call; too old or already used; no such call |
| `person`, `taken` | not a mail address or no such outside reader; the address has an ordinary account, which is never made into one |
| `period`, `case` | not a period, over, or longer than `days`; no case |
| (`admit`) | the key stays when the new period joins the old one without a gap and nothing stopped it (`dismiss`, `tidy`); otherwise it is gone and a new link is needed |
| `ended`, `has_key` | the period is over; there is a key, and the ERP did not say `again` (a new yes of an administrator) |
| `ways` | not one of the three choices of places; an invitation that is not for exactly one of the places given |
| `staff`, `no_period`, `holder_on` | `tidy`: one of the staff now, taken out; in the group by hand, taken out; a holder that somebody switched on, deleted |

## What a person reads

The words stand in `TEXTS`. They are in use as proposed; the owner reviews them later (29 December 2026).

| Code | When |
|:--|:--|
| `outside_link` | the link was used, is too old, or a newer one was sent |
| `outside_not_yet` | before the first day (the passkey can be made before) |
| `outside_ended` | the period is over or was stopped |
| `outside_key`, `outside_key_phone` | another passkey than the one made for this place: on the laptop, on our computers |
| `outside_other` | another application than the ERP |
| `outside_again` | the sign-in is older than `hours` |
| `outside_only_office` | the person may read on our computers only, and comes with something else |
| `outside_only_laptop` | the person may read on the own laptop only, and comes through one of our gates |
| `outside_passkey_title` | the title over the making of the passkey |

At an application with the plain rule (below) the page of the refusal shows `outside_other`. At one that a staff group closes, authentik shows only its own "Request has been denied.". What a flow's policy says it leaves out
(2026.8.7), so there the text is also given to the page as a notice (it arrives in the page; how it looks was not seen).

## When our own check breaks

Not its answer, but the program itself: authentik then lets the sign-in go on at the authorization flow, for everybody; otherwise a fault here would close every application for the whole company. So a second rule stands on the applications,
which is no code of ours: a group rule that authentik answers itself.

| Application | What refuses an outside reader without our code |
|:--|:--|
| the ERP's (`applications`) | its own policy refuses when it breaks |
| one with a group of `staff_groups` or `other_groups` | that group; nothing is changed there |
| every other one with a provider | the plain rule "not `Outside Readers`", which `apply` puts there, in the mode "all" (in "any" it would let in everybody else) |
| one with several rules of which one is enough, not all of them such groups | nothing yet: `plan` names it and `apply` stops, until it has a staff group or the mode "all" |

It holds also where no authorization flow runs, for example for a token. **An application added later** gets it at the next `apply`; until then `check` names it, and the check on the flow still refuses there while it works.
**Who becomes one of the staff** is kept out of the applications with the plain rule until `tidy` has taken the group away (within the hour), or an administrator does it.
**In the mode "all"** every rule must say yes: who later adds two groups to such an application, of which one should be enough, uses one group for both.

## The way back

`everybody_out(profile)`: nobody of the group can sign in any more, without the ERP. `rollback('<receipt>')` does this and takes everything out; the staff groups stand on the ERP's applications again. An application that got more rules since keeps the mode "all", so that it does not open wider.
It answers `rolled back`, and behind it what somebody has to look at: a staff group that is gone by now is not put back. When none of an application's staff groups is there any more it stops and changes nothing: make one of them, then again. The outside readers are still in then: `everybody_out(profile)` by itself puts them out at once.
Afterwards take `outside_readers` out of the browser block's profile.
**Keep the version of the tool with its receipt:** an older version cannot read a receipt that lists several groups.

**Another staff group on the ERP's applications later, or one less:** `rollback('<receipt>')`, change the groups on the applications and `staff_groups` in the profile, then `apply` with a new receipt. Every outside reader is out from the first step on and needs a new invitation.
