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
made behind a gate works only behind that gate.

**What ends, when somebody is listed and when a pass ends** (within about a minute): every session here that no gate and no key of the phone app made.
- **ERP:** ends it itself. **Drive and mail:** their refresh tokens are deleted, so an open page stops when its last access token runs out (5 minutes by default).
- **Chat** keeps a session of its own. It is told to end **all** chat sign-ins of the person, the phone app's too: which one is the phone's cannot be told
  once its session here is over. The person signs in to chat on the phone once more. If chat does not answer, the ERP asks again every minute (`chat_open` in its report).
- **The phone app's mail** uses the same client as the web mail. Its sign-in ends too, once each time, unless the device claim of the app-keys rule (P173) is
  among that client's scope mappings (then the app's tokens are recognised and stay). At any other time no token of the phone app is touched.
- **Other applications without a logout address** (the documents, for example, where they are open without the Desk) may keep a browser signed in until their own session ends. `check` names each one; look
  at it and write how it ends into `ends_otherwise`.

**The same part ends sessions for anybody, listed or not,** when the ERP asks (`action=end`), also after `off()`: a phone's sign-out names the computers' sessions, and each ends with its
refresh tokens and with the chat sign-in made through it; "end all sessions" ends everything of the person. So this tool is applied also where nobody is to be blocked.

So a new sign-in at Drive, mail, chat and the ERP is covered, and Drive's desktop and phone programs stop for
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
 "caller_group": "Phone sign-up issuers",
 "chat": {"client_id": "chat", "issuer": "https://signin.example.com/application/o/chat/",
          "logout_uri": "https://chat-auth.example.com/upstream/backchannel-logout/01KBCHATSS0PR0V1DERAAAAAAA"},
 "ends_otherwise": {"documents": "its own session of a day; accepted"},
 "uncounted_administrators": ["akadmin"]}
```

   `chat`: the client, the issuer and the ID as in chat's own configuration (`UPSTREAM_CLIENT_ID`, `UPSTREAM_ISSUER`, `UPSTREAM_ID`); chat must run with
   `on_backchannel_logout: logout_all` (`integrations/chat/configure.py`). `uncounted_administrators`: administrator accounts nobody uses; they do not count as
   the one who is left (default: the built-in `akadmin`).
4. In `ak shell`: load `browser_block_signin.py`, then `plan(profile)`, `apply(profile, '<receipt>')`, `check(profile)` (must be `[]`).
5. `login-claim/`: put the same address into `desktop_gate_addresses` of its profile and apply it, so the ERP sees the gate too.
6. The ERP needs nothing more: it calls with the account of the phone sign-up (`cloud_signup_authentik`). That account must be of the type *service account* and in
   `caller_group`; it is heard only with its token in `Authorization: Bearer`. An administrator, or any browser's session, is not: the call is a GET, and a link could carry it.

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
   Our own clients outside their gate read "This thin client could not be confirmed..." and "This PC could not be confirmed..." (cookie `unformat_client`).
5. The phone app of the listed person: signs in, stays signed in, and its mail, files and chat work. On a tablet too.
6. `auth_method_args.unformat_device` in the login event is `phone` for the app and `qr` for a computer that was signed in with it.
7. What was open when the person was put on the list ends: chat within a minute, also a chat sign-in whose session here is long over; Drive and mail within the life of their
   access token. The same at the end of a pass. Then the phone app: chat, and mail as described above, ask for a sign-in once and stay signed in after it.
   Chat's log says "Backchannel logout received, found N". Note what does not end.
8. A pass of a few minutes: lets in at once, ends by itself, ends the browser's sessions, and the next try shows "Your pass has ended...".
9. The last administrator cannot be put on the list, and taking the switch back frees everybody within a minute. Then `off()` here with the ERP stopped.
10. The sign-in service stopped while the ERP marks somebody: the ERP says so in its report and does it later.
11. Nobody listed: a person has Drive, mail, chat and the documents open on a PC and on a thin client, chat and mail in the phone app, and chat on a tablet. They sign out on the phone:
    on both computers chat ends within seconds, Drive and mail within the life of their access token, the documents with the Desk; **the tablet's chat stays**. Look here that the refresh
    tokens of those two sessions are gone and the tablet's are not. Sign in on the phone again: chat there works.
12. The same with chat's sign-in service stopped, and started again after five minutes: the rest ends at once, chat within a minute of its return.
13. An administrator blocks a test person: everything ends, the phone and the tablet too. A renewal of the app, a phone without network and an empty battery end nothing.
14. After an update of authentik or a new application: `check` again.
