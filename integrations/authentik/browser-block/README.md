# Browser block: people who sign in only with ERP Desktop, a thin client or the phone app

Off by default, and nobody is concerned until an administrator puts a person on the list in the ERP. How it is used is in the guide
[sign-in](../../../docs/guides/sign-in.md); this page is for the person who runs the sign-in service. Made with AI assistance; tried with
stand-ins only (`tests/test_browser_block_signin.py`), **not yet with a real authentik**: do [the list below](#before-the-switch-is-turned-on) first.

## What it does

For a person on the list (a mark on the person here, written only by the ERP) a sign-in counts only

| Way | How this sign-in service knows it |
|:--|:--|
| a thin client | the request comes from the thin clients' gate (`tag:signin-gate`) |
| ERP Desktop on a PC | the request comes from the Windows clients' own gate (`tag:signin-gate-desktop`); never the same gate |
| the phone app on a phone or a tablet | the key itself signed which device it is on (the app-keys rule, P173). The app's OAuth client is not visible here, because the app signs in through the ERP; the ERP checks the client |
| any browser, for a while | a pass of at most 24 hours |

It is looked at twice: at the end of every sign-in, and each time an application asks for a sign-in with a session that is already there. A session
made behind a gate works only behind that gate. So Drive, mail, chat and the ERP are all covered, and Drive's desktop and phone programs stop for
people on the list: they sign in through an ordinary browser. The QR sign-in works in ERP Desktop and on a thin client, not in another browser.

**An error stops nobody who is not on the list.** One marked person may be refused by an error; the last administrator is never marked.

## Setting it up

1. The app-keys rule (P173) is in place with `counter_route` `parity`. Without it no phone counts as the app, and `plan` says so.
2. The Windows clients' gate runs: `integrations/headscale/signin-gate-desktop.compose.yml`, with its own address.
3. The private profile, for example:

```json
{"expect_base_url": "https://signin.example.com",
 "thin_gate_addresses": ["10.0.1.250"],
 "desktop_gate_addresses": ["10.0.1.251"],
 "caller_group": "Phone sign-up issuers"}
```

4. In `ak shell`: load `browser_block_signin.py`, then `plan(profile)`, `apply(profile, '<receipt>')`, `check(profile)` (must be `[]`).
5. `login-claim/`: put the same address into `desktop_gate_addresses` of its profile and apply it, so the ERP sees the gate too.
6. The ERP needs nothing more: it calls with the account of the phone sign-up (`cloud_signup_authentik`).

Run `check` again after every change of a flow, an application or authentik's version (register: AUTHENTIK-23).

## The way back

In `ak shell`: `off()` stops the check for everybody at once, whatever the ERP says; `on_again()`; `let_in('<user>', hours=4)`; `unmark('<user>')`;
`rollback('<receipt>')` takes everything out. On the ERP's server: `browser_block.off` (see the guide), which also takes the marks away here within a minute.

## Before the switch is turned on

On the test site, in this order; every line must be seen, not assumed:

1. `test_native.py` in `ak shell`: all checks pass.
2. `plan`, `apply`, `check` = `[]`. Then a person who is **not** on the list signs in everywhere as before: ERP, Drive, mail, chat, a phone, a thin
   client, the phone app (its sign-in still goes back by itself, without a page).
3. The address: with a listed test person, sign in through ERP Desktop, and look at the login event here: its client address is the desktop gate's.
   The same on a thin client: the thin clients' gate. Another container on the host must not get either address.
4. The listed person on an ordinary PC browser, a phone's browser (also with "desktop site"), by QR and by Drive's desktop and phone programs: refused,
   with the agreed text at the sign-in. At Drive, mail and chat with an old session: refused, and the session is over.
5. The phone app of the listed person: signs in, stays signed in, and its mail, files and chat work. On a tablet too.
6. `auth_method_args.unformat_device` in the login event is `phone` for the app and `qr` for a computer that was signed in with it.
7. Sessions that were open when the person was put on the list end within a minute in Drive, mail and chat. Note what does not end.
8. A pass of a few minutes: lets in at once, ends by itself, ends the browser's sessions, and the next try shows "Your pass has ended...".
9. The last administrator cannot be put on the list, and taking the switch back frees everybody within a minute. Then `off()` here with the ERP stopped.
10. The sign-in service stopped while the ERP marks somebody: the ERP says so in its report and does it later.
11. After an update of authentik or a new application: `check` again.
