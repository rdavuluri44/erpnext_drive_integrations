# Outside readers: a passkey of their own laptop, for a time, for the ERP only (P409)

For auditors and others from outside whom the ERP lets read for some days. How it is used is in the guide
[sign-in](../../../docs/guides/sign-in.md#outside-readers); this page is for the person who runs the sign-in service. Made with AI assistance.
Tried with stand-ins (`tests/test_outside_reader_signin.py`, `tests/test_outside_signin.py`); `test_native.py` asked a real authentik
2026.8.7 on GitHub's machine, with a passkey made in software: 41 checks, all passed (28 December 2026). **Not tried with a real Windows Hello or a real Mac, nor on any site of ours.**

## What it makes

| Object | What it does |
|:--|:--|
| group `Outside Readers` | who they are, together with the account's type `external` and its period (`unformat_outside`); the group alone gives nothing |
| flow `outside-reader-passkey` | the link of the invitation: used up when it is opened; the laptop's own passkey is made and used once |
| flow `outside-reader-signin` | every later sign-in. It cannot be opened by its address: a step right after the name in the ordinary flow leads an outside reader there |
| a plain group rule on every other application without a staff group, and a policy beside it that says why | refuses an outside reader also when our own check breaks |
| a policy on every authorization flow | an outside reader opens the ERP and nothing else, in the period, with a sign-in not older than `hours` |
| a policy in the place of the staff group on the ERP's applications | the staff as before; an outside reader only with a sign-in of the own flow |
| claim `unformat_outside` | tells the ERP the case and the end |
| application `outside-reader-commands` | hears the ERP's signed calls: `admit`, `invite`, `dismiss`, `tidy` |

The ordinary flow, its key check and its list of passkeys are not changed. So Windows Hello, on the list `outside_readers` of
`../passkey-providers.json` only, opens nothing for anybody else, neither when a key is made nor at a sign-in.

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
 "days": 90,
 "link_days": 7}
```

   | Setting | Default | Range | Who |
   |:--|:--|:--|:--|
   | `hours` | 8 | 1 to 8; the same as the ERP's `outside_session_hours` | operator |
   | `days` | 90 | 1 to 90; the longest period; the ERP's own limit is asked first | operator |
   | `link_days` | 7 | 1 to 7; never longer than the period | operator |
   | `name`, `group` | `outside-reader`, `Outside Readers` | small letters, digits, "-"; a group of its own. The ERP calls `outside-reader-commands`: keep the name | operator |
   | `site`, `public_key` | none | the ERP's site name and public key | operator |
   | `caller_group` | none | the group of the ERP's own service account | operator |
   | `staff_groups`, `other_groups` | none | every group whose members are never outside readers; exactly one of the first opens each of `applications` | operator |
   | `erp_clients`, `applications` | none | the ERP's client and the one of the gateway in front of it; their applications | operator |
   | `signin_flow` | none | the ordinary sign-in | operator |
   | `gate_addresses` | none | the gates of the thin clients and the Windows clients: not for outside readers | operator |

2. In `ak shell`: load `outside_reader.py`, then `plan(profile)`, `apply(profile, '<receipt>')`, `check(profile)` (must be `[]`).
3. The app-keys rule (P173): both flows into its `exempt_flows`, each with this reason: "outside readers; `outside-reader/` checks the key itself". Then apply it again. Without it, it refuses them
   ("fails closed"); it does not know Windows Hello.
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
  in to the ERP afresh. Our policy stands in the place of the staff group there and refuses when it breaks, so a fault would stop everybody's sign-in to the ERP.
  The way out is `rollback('<receipt>')`, which puts the staff group back; keep the receipt at hand during the upgrade.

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
| `staff`, `no_period` | `tidy`: one of the staff now, taken out; in the group by hand, taken out |

## What a person reads

**Not agreed yet:** until the owner has agreed the texts, the screen shows these codes, and the tool must not be used for real people. They stand in `TEXTS`.

| Code | When |
|:--|:--|
| `outside_link` | the link was used, is too old, or a newer one was sent |
| `outside_not_yet` | before the first day (the passkey can be made before) |
| `outside_ended` | the period is over or was stopped |
| `outside_key` | another passkey than the one made with the link, or through a thin client or our Windows client |
| `outside_other` | another application than the ERP |
| `outside_again` | the sign-in is older than `hours` |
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

`everybody_out(profile)`: nobody of the group can sign in any more, without the ERP. `rollback('<receipt>')` does this and takes everything out; the staff group stands on the ERP's applications again. An application that got more rules since keeps the mode "all", so that it does not open wider.
Afterwards take the two flows out of `exempt_flows` and `outside_readers` out of the browser block's profile.
