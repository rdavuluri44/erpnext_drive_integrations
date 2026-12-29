# Browser block: everybody signs in only with ERP Desktop, a thin client or the phone app

Off by default; one switch, the owner's, in the ERP, for everybody. How it is used is in the guide
[sign-in](../../../docs/guides/sign-in.md); this page is for the person who runs the sign-in service. Made with AI assistance; tried with
stand-ins only (`tests/test_browser_block_signin.py`), **not yet with a real authentik**: do [the list below](#before-the-switch-is-turned-on) first.

## What it does

While the switch is on (kept on the group `browser-block-everybody` here, written only by the ERP) a sign-in counts only, for everybody and for a new account at once,

| Way | How this sign-in service knows it |
|:--|:--|
| a thin client | the request comes from the thin clients' gate (`tag:signin-gate`) |
| ERP Desktop on a PC | the request comes from the Windows clients' own gate (`tag:signin-gate-desktop`); never the same gate |
| the phone app on a phone or a tablet | the key itself signed which device it is on (the app-keys rule, P173). Outside a gate it opens only the app's own sign-ins: the ERP (`erp_clients`; the ERP lets such a session finish the app's sign-in and nothing else), chat, and mail back to the app's address (`app_returns`) |
| any browser, for a while | a pass of at most 24 hours, noted on the person |
| a member of the Apple group on an iPhone or iPad, or on a Mac, while the owner's switch for it is on | their Apple Passwords key (the app-keys rule, P173, class `apple`), the group as it is now (`apple_group`), and **what the browser says it runs on: no proof**. Each login is in the event log (`browser_block`, result `apple`) |
| an account in `exempt`, never an administrator's | the profile |
| an outside reader, only while their period runs (P409; setting `outside_readers`, off by default) | the account's type, group and period, and no staff group: [outside-reader](../outside-reader/README.md) |

It is looked at twice: at the end of every sign-in, and each time an application asks for a sign-in with a session that is already there. A session
made behind a gate works only behind that gate.

**What the phone app opens in the phone's browser** (read in `mobile-native`, 27 December 2026): the chat sign-in; the mail sign-in, back to `/mail-signed-in`; a link in a mail, after the person agreed; in test
builds only, the ERP sign-in. Its ordinary ERP sign-in and the making of its key run inside the app, with cookies of their own. No web view, no editor, no payment. So the browser is left with a session, and Drive,
the web mail and the documents are refused to it with the phone's text; the session stays, because the app's sign-ins hang on it. **Not told apart:** chat in the app and the chat screen for browsers (Element) are one
application here, because chat's own service (MAS) signs in both.

**An administrator who acts as somebody** ("impersonate") gets no application but the ERP's sign-in, whether the switch is on or not, also after `off()`: "Sign in as yourself." It is kept on the administrator
(`unformat_acted_as`), and the ERP tells the owner within the hour. The ERP refuses it itself, with the name.

**What ends, when the switch is turned on and when a pass ends** (within minutes: a call ends what it can in 8 seconds, the ERP calls again every minute; an application opens for nobody meanwhile): every session here that no gate and no key of the phone app made.
- **ERP:** ends it itself. **Drive and mail:** their refresh tokens are deleted, so an open page stops when its last access token runs out (5 minutes by default).
- **Chat** keeps a session of its own. It is told to end **all** chat sign-ins of the person, the phone app's too: which one is the phone's cannot be told
  once its session here is over. The person signs in to chat on the phone once more. If chat does not answer, the ERP asks again every minute (`chat_open` in its report).
- **The phone app's mail** uses the same client as the web mail. Its sign-in ends too, once each time, because a mail token does not say which
  of the two asked for it. At any other time no token of the phone app's own sign-ins is touched.
- **Other applications without a logout address** (the documents, for example, where they are open without the Desk) may keep a browser signed in until their own session ends. `check` names each one; look
  at it and write how it ends into `ends_otherwise`.

**The same part ends sessions for anybody, also while the switch is off,** when the ERP asks (`action=end`), also after `off()`: a phone's sign-out names the computers' sessions, and each ends with its
refresh tokens and with the chat sign-in made through it; "end all sessions" (`sessions=all`) ends everything of the person; the kill switch on the
phone (`sessions=others`) everything but what was signed in with the phone's key on the phone (the login event says so, also for a token whose session is over). So this tool is applied also where the switch stays off.

- **Chat is found through the session that opened it.** The first time a session opens chat, its name is kept (cache, 90 days), so chat is told also when that session was over before. Sessions are remembered
  also where `chat` is not set up. For the first 90 days (and again after the cache was emptied) `sessions=others` answers "not whole": a chat sign-in from before may still be open.
- **No login event** (deleted, or never written): `sessions=others` keeps that sign-in and answers "not whole"; `sessions=all` ends it. `logins_missing()` counts them, read only.
- **The unlocks of a thin client** (`sessions=unlocks`): sessions made through the thin clients' gate that opened no application and are older than 2 minutes. They end with the Desk's.
  One from before anything was remembered stays: it may be a Desk.

So a new sign-in at Drive, mail, chat and the ERP is covered, and Drive's desktop and phone programs stop: they sign in through an ordinary browser. The QR sign-in works in ERP Desktop and on a thin client, not in another browser.

**An error stops nobody while the switch is off or cannot be read.** Once it was read as on, an error refuses. Service accounts work with tokens and run no
flow, so they go on; a recovery link made on this server (`ak create_recovery_key`) runs none either and opens this service's own administration, whatever the switch
says. A new passkey by an invitation, or by `first-admin.sh`, is made; only the sign-in at the end of that page is refused in an ordinary browser.

## Setting it up

1. The app-keys rule (P173) is in place with `counter_route` `parity`. Without it no phone counts as the app, and `plan` says so.
2. The Windows clients' gate runs: `integrations/headscale/signin-gate-desktop.compose.yml`, with its own address.
3. The private profile, for example:

```json
{"expect_base_url": "https://signin.example.com",
 "thin_gate_addresses": ["10.0.1.250"],
 "desktop_gate_addresses": ["10.0.1.251"],
 "caller_group": "Phone sign-up issuers",
 "erp_clients": ["erpnext", "the-client-id-of-the-erp-gateway"],
 "app_returns": {"office-mail": ["https://erp.example.com/mail-signed-in"]},
 "chat": {"client_id": "chat", "issuer": "https://signin.example.com/application/o/chat/",
          "logout_uri": "https://chat-auth.example.com/upstream/backchannel-logout/01KBCHATSS0PR0V1DERAAAAAAA"},
 "ends_otherwise": {"documents": "its own session of a day; accepted"},
 "no_sign_in": {},
 "apple_group": "Apple Passwords Exception",
 "exempt": {"archive-reader": "reads the mail archive; reaches mail only"}}
```

   `erp_clients`: the ERP's own client and the one of the gateway in front of it (its proxy provider's client ID): the phone app's sign-in passes both. `app_returns`: the return address of the app's mail. A wrong
   one is a problem in `plan`; a missing gateway is not seen there, so line 5 below is tried with a real phone before the switch.
   `no_sign_in`: `{client id: why}` for an application that may give a token without a sign-in and does no harm by it. Any account can make itself an app password in this service (its documentation: "all user account
   types"), and an application with the grant for programs or the password grant gives a token for it; no flow is known to run then, so our check would not. `plan` and `check` name each such application, one that
   names no grant types too: leave it only `authorization_code` and `refresh_token`.
   `chat`: the client, the issuer and the ID as in chat's own configuration (`UPSTREAM_CLIENT_ID`, `UPSTREAM_ISSUER`, `UPSTREAM_ID`); chat must run with
   `on_backchannel_logout: logout_all` (`integrations/chat/configure.py`). A site without chat says `"chat": false`; leaving it out is a problem in `plan`, and so is `false` where an
   application returns to a chat sign-in service. `exempt`: accounts of no person that need a browser, each with the reason; an administrator
   or the ERP's own account is refused there. `outside_readers` (optional): `{"group": ..., "staff": [every staff group]}`, the same groups as in `outside-reader/`. `apple_group`: the group of the app-keys rule; empty: nobody has the Apple exception.
4. In `ak shell`: load `browser_block_signin.py`, then `plan(profile)`, `apply(profile, '<receipt>')`, `check(profile)` (must be `[]`).
5. `login-claim/`: put the same address into `desktop_gate_addresses` of its profile and apply it, so the ERP sees the gate too.
6. The ERP needs nothing more: it calls with the account of the phone sign-up (`cloud_signup_authentik`). That account must be of the type *service account* and in
   `caller_group`; it is heard only with its token in `Authorization: Bearer`. An administrator, or any browser's session, is not: the call is a GET, and a link could carry it.
   `plan`, `check` and `apply` say so and stop when the group holds no such active account: every call of the ERP would be refused.

7. **Optional, only when the owner wants it:** `end_old_chats(profile)` ends every person's chat sign-ins once, the phones' too, so everybody signs in to chat again. Then "end all other sessions" can say
   "done" at once instead of after 90 days. It answers whose chat did not answer: run it again until the list is empty. Nothing runs it by itself.

`plan` and `check` also ask chat's sign-in service whether it answers from here (`chat`; it ends nothing): on a server where that name leads elsewhere, chat would never be told.

**The order, where chat is in use:**

1. Chat's own setting first: `on_backchannel_logout: logout_all`, live. Neither `plan` nor `check` can see it: chat answers the same without it. On chat's server:
   `select on_backchannel_logout from upstream_oauth_providers;` in the database of its sign-in service says `logout_all`. Then end every session of a made-up person once, and see that their
   chat sign-in from before is refused.
2. This tool's new version (`plan`, `apply`, `check` = `[]`) before the ERP is updated: the ERP says chat is done only when this tool said so.

Run `check` again after every change of a flow, an application or authentik's version (register: AUTHENTIK-23).

## The way back

In `ak shell`: `off()` stops the check for everybody at once, whatever the ERP says; `on_again()`; `let_in('<user>', hours=4)`; `unmark('<user>')` ends a pass;
`rollback('<receipt>')` takes everything out. On the ERP's server: `browser_block.off` (see the guide), which also takes the switch back here. The ERP tells the owner of a `let_in` here within the hour, and of `off()` within about two.

## Before the switch is turned on

On the test site, in this order; every line must be seen, not assumed:

1. `test_native.py` in `ak shell`: all checks pass.
2. `plan`, `apply`, `check` = `[]`. Then, with the switch off, a person signs in everywhere as before: ERP, Drive, mail, chat, a phone, a thin
   client, the phone app (its sign-in still goes back by itself, without a page).
3. `browser_only(profile)`: the names and kinds of device are right for three people you know (an iPhone among them). Then the switch on. The address: sign in through ERP Desktop, and look at the login event here: its client address is the desktop gate's.
   The same on a thin client: the thin clients' gate. Another container on the host must not get either address.
4. A person on an ordinary PC browser, a phone's browser (also with "desktop site"), by QR and by Drive's desktop and phone programs: refused,
   with the agreed text at the sign-in. At Drive, mail and chat with an old session: refused, and the session is over.
   Our own clients outside their gate read "This thin client could not be confirmed..." and "This PC could not be confirmed..." (cookie `unformat_client`).
5. The phone app: signs in, stays signed in, and its mail, files and chat work. On a tablet too. Then in that phone's browser, after the chat and the mail sign-in: the ERP, Drive, the web mail and the documents are
   refused with "Use our phone app to sign in...", and the app goes on.
   `https://<chat screen>/index.html` in that browser opens the Desk's address, which refuses.
   Before the switch, with it off: the owner's switch is refused while a gate address in the profile is wrong: the gate they came through (`signin_service_refuses`) and the other one
   (`gate_windows_not_seen`, `gate_thin_not_seen`); after a sign-in through each gate it goes on.
6. `auth_method_args.unformat_device` in the login event is `phone` for the app and `qr` for a computer that was signed in with it.
7. What was open when the switch was turned on ends, for everybody (the ERP's report says `told` when it is whole): chat within a minute, also a chat sign-in whose session here is long over; Drive and mail within the life of their
   access token. The same at the end of a pass. Then the phone app: chat, and mail as described above, ask for a sign-in once and stay signed in after it.
   Chat's log says "Backchannel logout received, found N". Note what does not end.
8. A pass of a few minutes: lets in at once, ends by itself, ends the browser's sessions, and the next try shows "Your pass has ended...".
9. An administrator, a new account made after the switch, and a person from outside are refused in a browser too. The switch off frees everybody within a minute. Then `off()` here
   with the ERP stopped; start the ERP again: the owner hears of it within about two hours. `let_in` here: within the hour.
   `ak create_recovery_key 10 <administrator>` on this server opens this service's administration while the switch is on.
   The Apple group: a member on an iPhone, an iPad (its Safari says "Mac") and a Mac gets in, in the ERP, Drive, mail and chat; the same member with the iPhone's key on a Windows PC, and somebody not in the
   group on an iPhone, are refused. Each switch off: the open sessions of that kind end within a minute, everybody else's chat goes on. The event log holds one line for each such login.
10. The sign-in service stopped while the owner turns the switch on: the ERP says so in its report and does it later.
11. The switch off: a person has Drive, mail, chat and the documents open on a PC and on a thin client, chat and mail in the phone app, and chat on a tablet. They sign out on the phone:
    on both computers chat ends within seconds, Drive and mail within the life of their access token, the documents with the Desk; **the tablet's chat stays**. Look here that the refresh
    tokens of those two sessions are gone and the tablet's are not. Sign in on the phone again: chat there works.
12. The same with chat's sign-in service stopped, and started again after five minutes: the rest ends at once, chat within a minute of its return.
13. An administrator blocks a test person: everything ends, the phone and the tablet too. A renewal of the app, a phone without network and an empty battery end nothing.
14. After an update of authentik or a new application: `check` again.
    An app password: a made-up person makes one in this service's own settings and asks `/application/o/token/` for a token with it, for Drive, mail, chat and the ERP's gateway: no token. Only what is seen here
    counts: the documentation does not say whether an application's list of grant types or its policies are asked.
15. `logins_missing()`: `sessions_without` and `tokens_without` are 0. Look again after the events' retention time (`event_retention` of the brand) has passed once for a session that is still open: that
    is when an event could go missing. If a number is not 0, note the kind of sign-in before "end all other sessions" is relied on.
16. A person signs in on a second PC: the new Desk opens at once; on the first one Drive, mail and chat end, chat within seconds; on the new one nothing ends. The same with a second device after its idle time.
    The same administrator, still acting, opens Drive, mail and chat, on a PC and in ERP Desktop: "Sign in as yourself."; the owner has the notice within the hour.
17. A thin client is locked and unlocked three times: the Desk, Drive, mail and chat go on, and no alert `signin_person_differs` appears. After the Desk's sign-out no session of that person from the thin gate is left.
18. An administrator uses "impersonate" and opens the ERP: they read "You cannot open the Desk as ...", the owner has the mail and the notice in the Desk, and
    the person's own Desk, Drive, mail and chat go on. The same with their own Desk open in that browser, and on a phone in our app. If the Desk opens instead, `login-claim` was not applied anew (its README,
    step 5). With `signin_person_check` on (first `watch`, until `same_person.check` says `clean`), a test person's session ends once, they sign in again, and no loop follows.
