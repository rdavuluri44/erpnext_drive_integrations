# Sign-in: single sign-on with passkeys

**Planned change (owner, 4 December 2026):** a kill switch in the phone app (P183) and mobile numbers checked by reverse SMS (P184); see [approvals on the phone](phone-approvals.md) and [checking a mobile number](number-verification.md).

> **Planned change (owner, 3 December 2026, P178, not built):** the sign-up code over WhatsApp is replaced; the new check of the mobile number is open. See [Outside communication](outside-communication.md).

**State:** live for the Desk and every web application; the phone app's sign-in is live on the native-client
route. The phone-held keys (P82): the sign-in service's rule and the app's enrolment flow (`integrations/authentik/app-keys`) run on the
test site's sign-in service since 2 December 2026, and are part of this build since 1 January 2027 (that version: not applied anywhere
yet). Production is a decision of its own. Last checked against the code: 1 January 2027.

## 1. What it is for, and who uses it

Everyone signs in once, through the sign-in service (authentik), with a passkey, and that one sign-in opens the
Desk and every application behind it (the business system, Drive, the DMS, mail, chat). Nobody has a password.

- **Staff and approved collaborators** sign in.
- **The admin** (sign-in administrator) manages accounts, groups and invitations.
- **The operator** (whoever deploys) keeps the sign-in service's configuration in step with the repository.
- **The owner** decides the approved passkey providers and the exception groups.

## 2. Setting it up from scratch

1. **Deploy the identity stack** from the repository (`deployment/stacks/identity.compose.json`). Keep upstream's
   bootstrap password set until step 2 has run. After a loss, rebuild it with production's own secret key and
   database password (see [disaster recovery](../disaster-recovery.md)), or every application treats every user as new.
2. **Choose the first administrator** with `integrations/authentik/first-admin/first-admin.sh <server container>`:
   their mail address and name, no password, and a one-time 24-hour link that registers their passkey. It switches
   off the built-in `akadmin`. Then remove the bootstrap password from the environment.
3. **Apply the blueprint** (`integrations/authentik/configuration.json`) with `tools/authentik_blueprint.py`. This
   creates:
   - the **approved-user group** (portable name `Workspace Users`; map it to the deployment's name with
     `public_replacements`);
   - the passkey sign-in flow and its gate;
   - the providers and applications of the business system, Drive, the DMS and mail;
   - the scope mapping that sends the **approval claim**;
   - with Windows clients, the scope mapping that sends `unformat_login` (its own tool with `plan`, `apply`, `check` and `rollback`:
     [README](../../integrations/authentik/login-claim/README.md); not run on any sign-in service yet).
4. **Check the approved passkey providers** in `integrations/authentik/passkey-providers.json`. If you change it, run
   `tools/sync_passkey_providers.py`, which rewrites every copy the sign-in service needs.
5. **Apply the app-keys rule** (`integrations/authentik/app-keys/configure_app_keys.sh <server container> <profile>
   apply <backup dir>`, after its `check`): every passkey step gets its gate, the passkey steps admit only "Unknown
   devices" and Apple Passwords, and the app's enrollment flow `erp-mobile-enrollment` is made. Never apply the
   provider list without it.
6. **Install the invitation companion** (`integrations/authentik/invite-recovery/`, `install_native.py` in `ak shell`,
   after an inventory and backup of the native flows). Both **Invite users** and **Invitations** must show under
   Flows and Stages afterwards.
7. **Set the business system's site config** (section 5): turn on `cloud_sso_enforced`, set `cloud_oidc_issuer` to
   the ERP provider's issuer, and keep `cloud_approved_claim` unset, or matching the claim the mapping sends.
8. **Render the runtime** with the private profile: `landing_url` (the company website), the brand, the template
   prefix and the logo.
9. **For the phone sign-up (P82):** in the sign-in service, a service account in "App Key Invitation Issuers" with
   an API token that may add and view invitations and view flows, users and WebAuthn devices (its CONTRACT.md 5.5); the enrolment flow `erp-mobile-enrollment`
   (the sign-in service's half). Put the token, the address and ERP Mobile's AAGUID in the business system's site
   config `cloud_signup_authentik` through the private profile (section 5). Open the proxy route of the two open
   calls (`deployment/config/proxy/cloud-native-clients.yaml`).
10. **Set the sign-in screen's words and the tab's title** (P206) with
   `integrations/authentik/signin-text/signin_text.py` in `ak shell`, from the private profile: the deployment's
   `brand_name` and the slugs of the flows a person sees. `plan`, then `apply` (keep the receipt), then `check` must be
   empty. The screen then shows the logo and one line, "Log in to continue", and the tab "Log in to continue -
   <brand_name>" (the tool's README).
11. **Install the gateway's routes** (P252): the ERP host's proxy file carries `erp-public-auth-callback` and the
   `public-signin-restart` middleware (`deployment/config/proxy/identity-apps.yaml`; on a test site
   `tools/prepare_ingress.py` renders them), so a sign-in that waited too long starts again instead of an empty 400.
   Keep the ERP gateway's access token validity as the blueprint sets it (`minutes=5`); the test site uses the same.
   Check: open `https://<erp host>/outpost.goauthentik.io/callback?X-authentik-auth-callback=true&state=x&code=x` in a
   private window; "Signing you in" shows and the sign-in page follows.
12. **Let the sign-in page ask for the passkey at once** (P198) with `integrations/authentik/signin-page/signin_page.py`: its
   [README](../../integrations/authentik/signin-page/README.md) has the order (the phones' keys, the claim, this page, the claim again with both flows), the switch and the way back.
13. **Check it in a browser:** sign in once with a passkey in a fresh session, sign out, and see that you land on
   the company website. Do this after **every** business-system or sign-in deployment, because the unit tests
   cannot see the live mapping (SOP A8).

## 3. The workflow

**Signing in on a computer (today):**
1. The person opens the company website, then "Employee Zone" (or any application address, which leads to the Desk).
2. The business system sends them to the sign-in service, which asks for the passkey once.
3. The sign-in service checks four things: the account is active, it is in the approved-user group, the passkey
   comes from an approved provider, and the passkey was really used (not only present).
4. The business system accepts the sign-in only when:
   - the ID token carries the approval claim as a literal `true`;
   - the mail address is set and matches the person's identity;
   - the account exists and is enabled;
   - the passkey sign-in is less than 10 minutes old.
   It also keeps, when the sign-in service says so, that this sign-in used a passkey (claim `unformat_login`, P198). Nothing is
   refused without it; only a Windows client's approval is then not renewed ([private network](private-network.md)). A sign-in from
   before the claim was installed renews nothing: the person signs in once more. Beside it the business system keeps the time of the
   passkey sign-in as the ID token gives it (`auth_time`, registry column `login_at`): a renewal needs one at most 30 days old.
5. The browser is bound to that person: a browser that signed out, or belongs to someone else, must start a new
   single sign-on session.
6. The Desk opens. Every application inside it uses the same sign-in session.

**Signing in on the phone app (today):**
- The app walks the sign-in itself with the phone's own sign-in key and one fingerprint; no browser opens. It gets a
  code with PKCE S256, which it exchanges for a token. In debug builds only, "Sign in in the browser" does the same in
  the phone's own browser.
- Where the build has Chat and Mail, the app then signs in to them too, in the same session with the sign-in service
  (P392; see [the phone app](phone-app.md)).
- The token is bound to the sign-in session it came from. When that session ends, or the account is disabled, the
  token stops working.
- The app's start address is the business system's own OAuth authorize. A signed-out phone is sent there to `/login`,
  and for exactly that address (the phone app's own client) `/login` goes straight on to the sign-in service, which
  comes back to the same address, so the sign-in returns to the app without a tap on the sign-in page (P284). Every
  other `/login` still waits for the person to choose sign-in.
- At every sign-in through the sign-in service, the business system keeps the person's sign-in username on their
  linked sign-in account; the app reads it in its start answer as `signin_user` (P284) and shows it on "Sign in on a
  computer", as the name to type there (P383). It does not compare it with its phone key's user name. The business system finds a person at the sign-in service by their mail address, and only where no account has that
  name, by this kept one, if its subject and mail address are theirs too (`signin_service.account`, 28 December 2026). Somebody who signed in
  there before and is not found now counts as "not known", never as "has no account".

**Signing out:**
- Sign out from the Desk's person button, which ends every application's session and the sign-in service's session
  (see [the Desk](desk-portal.md)).
- Every sign-out ends on the company website.
- A back-channel sign-out from the sign-in service also ends the business system's session.

**Signing out on the phone ends the computers too** (owner, 25 December 2026, P198; built, not released): when the phone's sign-in ends, wanted or not, also when the
server ended it, the person's thin-client, Windows-client and browser sessions end at once.
- **It counts:** the phone app's own sign-out; its sign-in ended by the server (a token used twice, too old, revoked or deleted by an administrator, the account switched off, the
  browser sign-in it came from ended); a new phone that took the old one's place.
- **It does not count:** an empty battery, no network, a closed app, a tablet or second device, a renewal of the app's tokens, and the end of a sign-in
  that a newer one of the same phone app has already replaced (one made in a computer's browser replaces nothing).
- **Drive, mail and chat on those computers** (26 December 2026; tested with stand-ins, not on a server yet): ending a session at the sign-in service is not enough, because Drive and
  mail hold a refresh token of 30 days and chat a session of its own. So the business system asks the sign-in service (`browser-block-commands`, action `end`) to end each of these
  sessions with its refresh tokens, and to tell chat by that session's own name. Drive and mail stop when their last access token runs out (5 minutes by default). Chat on the
  phone and on a tablet, and the app's mail, are not touched.
- **The documents** follow as soon as the Desk of that computer shows its sign-in page. Opened in a browser without the Desk, they stay until their own session ends.
- **What fails is asked again:** at once, after 2 and 8 seconds, then every minute for an hour and every hour for a day (`phone_signout.retry`); then the error log says so. A sign-in made
  in the meantime is not ended by it.
- **Needs** the check of `integrations/authentik/browser-block` set up at the sign-in service (it may stay off). Without it only the sessions end, and the error log says
  so once an hour.
- **Not covered:** a session that ended at the sign-in service before (it ran out, or somebody deleted it there) may have left a refresh token nobody can assign to a computer; and a computer
  signed in before the sign-in service named its sessions is found by its browser's system (every session that is not on a phone or tablet system ends).
- **"End all sessions"** (an administrator [blocks a person](../sop/block-a-person-now.md) or pauses an administrator) ends everything of the person in the same way: every session and token, all their chat
  sign-ins, the phone's and a tablet's too. So do a new phone that is undone, an incident (somebody away today acted), a suspension and an account switched off on the phone.
- **"End all other sessions"** on the phone ends every session that was not signed in with the phone's key on the phone itself, with what each opened. The phone stays signed in, its mail,
  chat and Drive too. A sign-in made more than a minute after the tap is left alone when the call is repeated. What is left at that moment is said on the phone (`other_apps`) and asked
  again every minute.
- **A newer sign-in, idle time, the 4 hours and the network rule** end what that computer had opened in the same way (27 December 2026; tested with stand-ins). The new session starts at once: a
  job ends the older one's Drive, mail and chat, asks again when it fails, and leaves alone every session a signed-in browser uses. Chat is also told of sign-ins whose session was over before:
  the sign-in service remembers for 90 days which sessions opened chat.
- **A sign-in without its login event** at the sign-in service cannot be told apart from the phone's: "end all other sessions" keeps it and says it is not done; blocking a person ends it.
- **A thin client's lock** signs in at the sign-in service only. An unlock is no new computer sign-in here and ends nothing. The sessions it leaves there end with the Desk's own sign-out, and
  when the Desk's session is ended for another reason. The thin client's own session log knows no reason "a newer sign-in" yet: it writes "unknown".
- **Somebody let back in** (a suspension or pause lifted, an account switched on): an "end everything" that is not finished goes on, so nothing of before stays open. It spares every sign-in made
  since, by its time.
- **For 90 days after the set-up** "end all other sessions" says it is not done (`other_apps`), because a chat sign-in from before the sign-in service remembered them may still be open; it is asked again
  for a day and then written in the error log.
  When it was "end all sessions" that did not finish within the day, the admin gets a critical alert too (without a name; 29 December 2026). The operator can shorten this (`end_old_chats`, optional, `integrations/authentik/browser-block/README.md`).
- The phone's own question at the sign-out, a tablet's, and a phone without signal are the phone app's side and not agreed yet.

**The browser can be closed for everybody** (owner, 27 December 2026, P198; built and **off**; not tried with a real sign-in service yet): "browser is off the moment [our
Windows client] is published. admin cant even put somebody on any browser ever again", then "lets allow that 24hr pass". With the owner's switch on, everybody signs in to the business
system, Drive, mail and chat only on a thin client, in ERP Desktop on a PC, or with our phone app. It holds for a computer's browser and a phone's or tablet's alike, whatever the
browser says of itself, and for a new account at once. There is no list, and no administrator can take anybody out of it.

| Situation | What the person sees |
|:--|:--|
| a browser on a PC | "Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it." |
| a browser on a phone | "Use our phone app to sign in. Ask your administrator if you do not have it." |
| their pass ended in the last 24 hours | "Your pass has ended. Use ERP Desktop on your PC to sign in." |
| while ERP Desktop is being checked | "Signing you in…" |
| ERP Desktop, but the PC did not prove itself, or it is outside its gate | "This PC could not be confirmed. Close ERP Desktop and open it again. If it still fails, tell your administrator." and [Try again] |
| a thin client without its gate, in every application | "This thin client could not be confirmed. Switch it off and on again. If it still fails, tell your administrator." and [Try again] |
| the owner switches it on without ever having signed in through ERP Desktop or a thin client | "... has not used ERP Desktop yet. They would be locked out. Nothing was changed." |
| the sign-in service would refuse the owner's own session by its list of gates, or does not answer | "They would be locked out. Nothing was changed." (code `signin_service_refuses`) |
| nobody came through the Windows clients' gate, or the thin clients' gate where thin clients are used, in the last 7 days, by the addresses the sign-in service knows | the same text; the code names the gate: `gate_windows_not_seen`, `gate_thin_not_seen` |

1. The operator sets up the second gate and the check at the sign-in service (`integrations/authentik/browser-block/README.md`) and sees every line of its test list.
2. **The report before the switch.** The administrator or the owner reads `browser_block.report` (30 days, the business system) and the operator `browser_only` at the sign-in service (all
   applications): who signed in only with a browser and on what kind of device, who has only an Apple device and whether they are in the Apple group, and who is in the group without one.
   The kind of device is kept from this release on, so the report is whole 30 days after it. Whoever stands there needs a PC with ERP Desktop, a thin client or our phone app first.
3. The owner switches `browser_signin_block` on, once the Windows client is in production. What is open in ordinary browsers ends: the business system at the next click, chat within
   minutes, Drive and mail within the life of their access token. Chat on every phone, and perhaps mail, ask for a sign-in once.
4. Somebody without their PC: a **pass** for that one person of at most 24 hours, with a reason of its own (also when a running pass is made longer), given by an administrator in "PC Browser
   Block" ([SOP](../sop/browser-block-and-pass.md)). It ends by itself, and with it the sign-ins made in an ordinary browser; deleting the row ends it at once. ~~The owner is told at once~~ *(27 December 2026:)* it is one line in the owner's weekly report. Only
   a pass for an administrator, the HR Head or the owner is told at once: such an account opens everything, and with a stolen one a week is too long. While the site is being set up (until the first owner has confirmed) nobody is told of a pass; each stands in the list. If then nobody could be told, the administrator and the alert inbox read "Ravi's pass works, but the owner could not be told. Please tell them." The owner sees in `browser_block.passes` how often
   each administrator gave one, to whom and why; administrators cannot see or change that list.
5. **Members of the Apple group keep the browser** until our own apps for Apple devices are out: on an iPhone or iPad (`browser_apple_phone`) and on a Mac (`browser_apple_mac`), with their
   Apple Passwords key. Each switch, off, ends it at once, open sessions too. Who leaves the group opens nothing new from that moment; what is open ends within the hour. On any other device a member is refused as everybody. The owner sees each such
   sign-in in `browser_block.apple_sign_ins`; at Drive, mail and chat it stands in the sign-in service's event log. Approvals made this way stay marked `apple-signin`.
6. All our clients fail: the operator, on the server, `browser_block.off` (all, here and at the sign-in service), `on_again`, or `let_in` for one person
   (`bench --site <site> execute erpnext_drive_integrations.portal.browser_block.let_in --kwargs "{'user': '...', 'hours': 4}"`). With the business system down: `off()` or `let_in()` in the
   sign-in service itself. The owner is told of each: here at once; what was done at the sign-in service within about an hour (`off()` there: within about two), as soon as the business system runs.

**What protects against everybody being locked out** (it replaces the rule that one administrator must still be able to use a browser): the owner can switch it on only after having signed in
through a computer of ours, through its gate, and only while the sign-in service answers that it would let in the very session the owner uses at that moment and saw a sign-in through each gate in use in the last 7 days (a wrong gate address there would shut out everybody behind it); a switch or a check that cannot be read stops nobody; the phone app does not depend on the gates; the ways back on both servers need no sign-in;
and a recovery link made on the sign-in service's server opens that service's own administration.

**What goes on without a client of ours** (nobody sits at a Desk there, or there is no sign-in):

| What | Why it goes on |
|:--|:--|
| service accounts and API tokens: the business system's calls to the sign-in service, the photo store's and the document worker's Drive accounts, deployment and monitoring | they show a token; no sign-in is made, so nothing is asked |
| the `noreply` mailbox and other mail senders | their password works only from the listed servers |
| the sign-in service's own administration | by a recovery link made on its server; or in ERP Desktop, on a thin client, or with a pass |
| the mail archive's reader | the operator names it in `exempt` of the sign-in service's profile; it reaches mail only; an administrator can never be exempt |
| links for outsiders, sign-up, the company website, `/login` itself | pages without a sign-in |
| setting up a phone, and a new passkey by an invitation | the key is made; at the end of the invitation in a browser the person reads the text above, and signs in on a client of ours |
| tests on the test site | the switch is off there, or a pass, or an account in `exempt` |

**The ways around, and what became of them:**

| Way | Now |
|:--|:--|
| a phone's or tablet's browser, "desktop site", a browser that calls itself our app | refused: only the app's own key counts at the sign-in service |
| **the phone's browser with the app's own key** (the app signs in to chat and mail through it, so the browser has a session) | that session finishes the app's own sign-ins and nothing else: the Desk, Drive, the web mail and the documents are refused with the phone's text. So is the chat screen for browsers: chat's own service signs in both under one name, so the front door sends every page of that screen to the Desk, which refuses. **Open:** a browser too old to say it opens a page (`Sec-Fetch-Dest`, before about 2023) |
| **an app password at the sign-in service:** an application whose settings allow it gives a token for user name and app password, with no sign-in that our check could see | app passwords are not for people: one of a person ends within minutes or is refused, and the administrators are told; only our own service accounts, by name, keep theirs ([app passwords](app-passwords.md)). `check` at the sign-in service names every such application; take those grant types away before the switch. To be tried on the test site |
| **an administrator acting as somebody** ("impersonate") at Drive, mail or chat, from any client | refused whether the switch is on or not ("Sign in as yourself."); the owner is told within the hour. The Desk refuses it itself, and tells the owner at once |
| Drive's own desktop and phone programs | refused: they sign in through a browser, and their old sign-ins end at the switch |
| mail programs with an app password | refused by the mail server already: people cannot make one |
| the QR code or an iPhone's passkey for a PC's browser | refused outside a gate |
| a session from before | ends at the switch; also refused at the next application |
| **a Mac or iPhone that is none:** a member of the Apple group makes a PC's browser say it is a Mac and signs in with their iPhone's key | **open** until the switch is off: no server can see the true kind of device. Only members can, and each sign-in is written down |
| **an iPad that says "Mac"** | counts as a Mac (Safari's default), so `browser_apple_mac` decides for it |
| **a Drive app token:** whoever is signed in could have the file store make one, for use in any program | the front door refuses `/auth-app` and every sign-in with name and password (Basic) at Drive's public address; only a public link's own password passes. Our own programs use Drive's inner address. **Tokens people already made** end when their maker said, without an upper limit, and are worth nothing outside from that day; the operator deletes them at the switch ([SOP](../sop/browser-block-and-pass.md)). Our own live 30 days |
| **an API key in the business system,** which an administrator could make for a person | refused when it is made and when it is used, also an old one: only a program's account that the owner named in `api_key_accounts` may have one, never a person's. Its key is made or renewed only by the owner or on the server's command line, because whoever makes it holds it. Every new key and every refused try is told to the owner and stands in the record of administrators (`custom_hr/api_keys.py`, codes `api_key_person`, `api_key_not_named`, `api_key_owner_only`, `api_key_made`) |
| **the phone app's own token** taken out of a phone | **open**: it opens the interface for programs, not the Desk |
| **a pass again and again** | possible; each one stands in the owner's weekly report with its reason, and the owner sees the numbers |
| **a pass to oneself** | refused for everybody, the owner too (`pass_to_self`): another administrator or the owner gives it. With one administrator only the owner can, or the operator on the server (`let_in`) |
| **an administrator of the sign-in service** can change the check or the Apple group itself | open by its nature: as few people as possible, and its event log is read |
| a cookie copied out of ERP Desktop and used behind the same gate; an administrator's own device, which reaches every node of the private network | open |
| an application without a logout address (the documents opened without the Desk) | may stay signed in until its own session ends; `check` at the sign-in service names them |

**What the person notices on the phone, once at the switch and once at the end of a pass:** chat asks for a sign-in again, and mail too unless the sign-in service recognises the app's
mail sign-in (see its README). Attendance and the rest of the app go on.
**One computer session per person (P172; owner, 24 December 2026, built in the next ERP release):** "we dont want to
keep people signedin in more than one sessions, not counting mobile client".
- A sign-in on a computer (a thin client or a PC browser, by passkey or by the phone's QR code; later the Windows
  client) ends the person's older computer sessions on the business system. The computer signed in now is not touched
  and shows a normal sign-in, with no extra text.
- The computer that was signed out shows the sign-in page with the one line **"You signed in on another computer, so
  you were signed out here."** until the next sign-in there. A PC browser goes there instead of the company website,
  only in this case; any other sign-out still ends on the website.
- A page sends several calls at once, and each of them finds the sign-in ended. Where the database refuses one of them because
  another was faster, the server does it again, three times at most (`sso.end_session_here`), so every one of them leads to the
  sign-in page.
- Another tab of the same browser, or signing in again on the same computer, ends nothing.
- The ended computer's next sign-in needs the passkey again: one made before the end (the sign-in service still had
  that computer's login, one click away) is sent back to the sign-in service, which asks for the passkey once. This
  also holds for a computer that was off or closed when it was ended.
- Not counted, and never ended by it: the phone app (its own sign-in, and the phone browser its sign-in came from, also one
  signed in by QR or showing the "desktop site"), a tablet with its own key and an Apple sign-in. An app sign-in made in a
  computer's browser keeps no computer signed in. What proves the phone is the app's own key (the device the sign-in service
  names). Without that key the server goes by who fetched the app's token (`by_phone`), then by what the browser called itself:
  **both are names a program gives itself, so a faked one still passes** (`sso.phones_own`). The rule for second devices (one tablet or QR laptop at a time) stays
  as before.
- On a thin client the Web window and the Work session end with it, and a locked screen ends and shows the same
  sign-in page and line (see [thin clients](thin-clients.md), section 25, "Signed in on another computer").

**Signing up a phone (P82; built on test, the business system's half):** the phone becomes the key, and getting
it takes two people besides the person.
1. **The person asks in the app** ("Request access"): their name as on their identity document, work mail address,
   mobile number and a face photo, after confirming with their fingerprint that only their own fingerprints and face
   are on the phone. The app sends it with its install ID (a random value the app made at its first start) to
   `phone_app.mobile_signup.request`, one of two calls open without a sign-in. The business system looks the person
   up among active employees and enabled users, by mail or mobile, and answers **the same whether or not it found
   anyone**, after the same minimum time: a sign-up ID and a 6-digit check code, which the app shows. Only for a person
   found is a **Phone Sign-up Request** made; it reaches their project manager's Inbox, and the person is told by mail
   at their own address on record.
2. **The project manager checks the identity in person:** an original identity document, the name and the photo,
   the phone's list of fingerprints and faces (only the person's own), and the **check code on the person's phone**,
   which they type in (`confirm_identity`). This proves the phone in front of them is the one that asked. The photo
   is deleted then, and the account to invite is fixed. Until then it is kept outside the business system's files
   (P229): only the project manager who checks sees it, in the app on the key phone (`photo`), and each view is in
   the Access Log; no admin can download it. A person with no project manager is checked by the HR Head.
   Never the person themselves, under any of their accounts.
3. **An admin approves** (`approve`), never the person and never the one who checked the identity (under any of
   their accounts). The sign-in service is checked and the person's keys noted; the person is told by mail.
4. **The app gets the link once:** its first `status` after the approval makes the **single-use, expiring
   invitation** for the flow `erp-mobile-enrollment`, with the fixed data `{username, email, erp_signup_request}`
   (the user name is the full mail address), and hands its link in the same answer, only to its own install ID, as a
   verified App Link on the business system's host (`/erp-mobile-invite`, the token in the link's fragment). The
   business system keeps only the invitation's name, never a usable link. The app runs the enrolment flow with its
   own HTTP client (no browser, on every Android version) and creates the key in the phone's secure hardware; the
   sign-in service keeps only its public half. The whole sign-up is in the app's welcome screens.
   **How the app makes and sends the key (P301, #408):**
   - **One fingerprint question at a time.** A fingerprint answer is used only when it carries the question's own
     key; an answer meant for an earlier question signs nothing, and the person sees "The fingerprint answered an
     earlier question, so nothing was used. Try again." Each question opens one main-loop pass after the last one
     closed. A second tap on Make my key within 1.5 seconds is ignored; a later tap drops the unanswered question
     (its key is deleted) and starts again.
   - **The self-check.** Before anything is kept or sent, the app checks the new key's attestation itself, with the
     same signature and leaf-key checks the sign-in service runs. A signature in loose DER whose r and s verify is
     re-encoded (nothing changes in what it proves). A key that fails is deleted at once.
   - **One remake.** After a failed self-check the app makes one new key (a new name, one more fingerprint question:
     "Make your key again", second line "The first key did not come out right. Touch the sensor once more to make a
     new one."). If that key fails too, the app stops, keeps and sends nothing, and says "This phone made a sign-in
     key that did not pass its own check, twice, so nothing was sent. Tap Make my key to try again. If it happens
     again, ask your admin."
   - **60 seconds per enrolment step.** Each step of the enrolment flow waits up to 60 seconds for the connection,
     each read and the whole answer (other sign-in calls wait 20 seconds), because the invitation is spent at the
     sign-in service's first answer: an answer cut off early used it up and the retry was told "Invalid invite".
     Each step writes one log line in fixed words (host kind, step, status, next move), never an address, a value,
     a code or a cookie. When no answer came, one line more names the kind of error (its class name only; P395).
   - **A lost answer (P395).** When no answer comes after the key was sent, the app reads the session's step again by
     itself, after 2, 5 and 10 seconds. It sends nothing twice by itself and makes no new key by itself. If that does not
     help, the person taps Make my key: the app asks the service first and makes a new key only when the service asks for one.
   - **A second start (P395).** Opening an invitation again, or a second approval, does not delete a key nobody confirmed yet:
     the service may hold it. It goes when the service asks for a new key or says it does not hold this one. The person's
     own "Request access", "I had the app before", "Ask again" (after a refused or expired request) and "Start again" (a
     request still open: the server is asked first) delete it too. After
     "Invalid invite" the page names the key's account and offers "Sign in with fingerprint" with it; nothing starts
     before the tap. It is not offered after a refused or expired request, or while the phone holds another person's data.
   - **Cookies.** The app's own client keeps the session's cookies for the business system and the sign-in service
     only. Every cookie is kept as a plain one and sent back as `name=value`: the forward-auth gate's cookie
     (`Max-Age` without `Expires`) was otherwise sent back quoted, and the gate refused it. A cookie goes only to its
     exact host, or to a host below its domain on a dot boundary; a host whose name only ends with another host's
     name gets none. On a POST the `authentik_csrf` cookie, chosen the same way, is sent as `X-authentik-CSRF`.
5. **The business system sees the enrolment** by reading the person's keys in the sign-in service: a key of ERP
   Mobile (its AAGUID) that was not there at the approval. The request then shows **Enrolled**.
6. **A re-key** (P172; owner, 2 December 2026; it replaces "1 to 5 again"): a person who had a key and lost it (a
   fingerprint was added, which destroys the key; a new phone; a lost key) gets a new one online only, decided by the
   business system:
   1. the app asks (`rekey_request`, open, the same answer for everyone; a request only for a person with a
      registered face whose earlier sign-up enrolled: a first key always takes the full sign-up);
   2. the business system gives a **random cue**, turn the head left or right, with a nonce (`rekey_cue`), and the app
      sends a straight photo and one following the cue (`rekey_face`). The business system checks on its own reading
      that both are live, that the head turned as asked, and that the straight photo matches the face **registered at
      enrolment** (never the self-update templates) at a stricter line than the crowd search. After a passed
      check, the same photos sent again (a lost answer) get the first answer, and other photos under the same request
      ID are refused (`request_id_mismatch`) and use up neither a cue nor a try. A refused check keeps no answer: the
      next check starts with a new cue;
   3. the **project manager confirms** in the app (`confirm_rekey`); when the project manager is not available (none,
      or no decision within `rekey_fallback_hours`, 24), the person's line manager or the HR Head, who are told then;
      never the person, under any account; the record says who and as what. The confirmer sees the straight photo,
      deleted at the decision;
   4. the app's next `status` gets the invitation as in 4, with the mark `rekey: true` in its fixed data.
   No admin approval. Several re-keys of one person within 90 days tell HR. The full sign-up stays open as the
   stricter way, for example when the face is not recognised (the project manager and HR register the face again in
   person). The ERP Mobile keys the person had at the approval (or the confirmation) are the old keys: the enrolment
   flow removes them when the new key enrols, and the business system removes any left (an admin alert when it
   cannot).
7. **A new phone accepted at once** (P217, S10; owner, 11 December 2026, Q26): the person signs in on the new phone
   with their passkey (for example by QR from the old phone or a computer) and starts at once (`rekey_start`, at most
   `rekey_signin_minutes` after the sign-in). The cue and the two photos are as in 6, matched by the business system
   (never the phone). With a match at `rekey_auto_match_percent` and a sign-in that counts under
   `rekey_auto_passkey`, the new phone is accepted without waiting: the person is told by mail, and every recorded
   confirmer (project managers, line manager, HR Heads; not the admin) gets it in their Inbox, with no name in the
   push, until the Undo or the window's end (P230). A confirmer without the app gets one mail instead, with the link
   to the sign-up check page and no personal data (the owner, 12 December 2026); nobody is reminded of a move. Otherwise it waits for the project manager as in 6 (`face_mismatch_review`). For `rekey_undo_hours`
   (72) those told can **Undo** it with a reason: every new key goes (also one enrolled a moment before), the person's
   sessions end in the ERP and at the sign-in service, and their send-only token; HR is told (and decides on any
   suspension). A key whose enrolment was already under way still gets removed: the ERP keeps looking until the
   invitation's end and `rekey_undo_watch_hours` (24), and tells the admin if it finds one. Meanwhile a next new
   phone of the person enrols only with the key the app proves is its own (the app does this by itself); other new
   keys are removed. For
   `rekey_auto_cooldown_days` (30) after an Undo, the person's next new phone waits for the project
   manager. The `amr` mark `hybrid` is what the browser reported to the sign-in service, not something the passkey
   signs: it says how the sign-in was made, not that the old phone was there. The straight photo is kept privately for that window, then deleted.
   The old key is removed when the new one enrols.

The steps for people are in the SOP [onboarding to UNformat ERP](../sop/onboarding-identity-and-biometrics.md); the
calls in `custom_hr/API.md`, "Phone sign-up".

**Enrolling a phone's key (P82; what the sign-in service does):**
1. The person asks for access in the app; the project manager checks them in person; the admin approves
   ([onboarding](../sop/onboarding-identity-and-biometrics.md)).
2. The ERP's sign-up service creates a one-time invitation (at most 24 hours) for the person's existing account and
   hands it to the app.
3. The app opens the enrollment flow `erp-mobile-enrollment`, makes the key in the phone's secure hardware (strong
   fingerprint or face at every use), and sends its Android key attestation twice: to the key step, and again to the
   attestation step that follows, because the sign-in service keeps only part of it.
4. The sign-in service checks the attestation in full: Google's roots and revocation list, our package and signing
   key, secure hardware, a locked phone with a verified system, a biometric at every use, never backed up, made for
   this flow's challenge. It records the key on the person, signed, and removes their previous phone key.
5. The app signs in with the new key, by itself on every Android version (the only way on Android 9 to 13), or a
   computer signs in through the phone. Every sign-in checks that the key is the recorded one, that its certificate
   still meets today's settings and that Google has not revoked its chain since. App passwords
   have [a rule of their own](app-passwords.md) and are not deleted by this one. Exact steps for the app
   and the ERP's sign-up: `integrations/authentik/app-keys/CONTRACT.md`.

**Decided, not built (P82):** see the "decided" rules below. A computer signs in by scanning a QR code with the phone;
the phone app and the Desk allow one phone and one computer session per person; sessions end after 30 minutes without
activity.

**The QR route is a per-build setting (P322):** the phone app's "Sign in on a computer" is on only in a build made with
the Gradle property `erpQrRoute=on`, and such a build must talk to the test site (`erpServer` on `erpTestServer`'s
host), or it does not build. The default is off, and a production release refuses `on` (RC5) until the QR sign-in
works end to end on the test site and the owner decides. Steps for people: SOP
[second devices](../sop/second-devices.md).

**Exceptions:**
- **The sign-in page was left open for a while** (P252): the sign-in gateway's cookie lives 5 minutes (the gateway's
  access token validity); a passkey used later came back to an empty "HTTP ERROR 400". Now that answer shows the page
  "Signing you in", which starts the sign-in again by itself at the page the person asked for (on the same site only,
  otherwise the Desk). The sign-in service remembers the passkey just used, so the person lands in the Desk without a
  second prompt. If it fails twice within a minute, the page stops and shows **Sign in again**. The thin client also
  sends such a tab back to the Desk by itself (see [thin clients](thin-clients.md)).
- **The passkey prompt appears twice:** it should not. The business system accepts a sign-in from the last
  10 minutes.
- **"APP_KEY_...REFUSED" in the app:** the sign-in service refused the key, the invitation or the sign-in; the
  admin reads the reason in its events (`app_keys`) and follows [the phone's key](../sop/phone-key.md), step 8.
- **"This identity is not approved":** the account is not in the approved-user group, or the mapping sends another
  claim name. Check the account first, then the mapping (section 5).
- **"Start a new SSO session":** the browser was signed out or belongs to another person. Sign in again from the
  website.
- **A page goes stale after the computer slept:** the page offers to reload after you copy any unsaved text (the
  idle recovery in `public/session.js`).
- **A phone sign-up never reaches the project manager:** the person is on no site's member list, or the mail address
  and the number belong to two different people, or neither is on record. The app cannot say which (on purpose).
  HR checks the employee record and the site's member list; the person asks again.
- **A phone sign-up's link was lost:** the same install fetches it once more within 10 minutes (the owner's P1,
  2 December 2026; the setting `link_refetch_minutes`; the same invitation read back by name, both fetches logged);
  after that, the admin approves the same request again, which replaces the invitation.

**Only the app's own key proves a phone** (owner, 27 December 2026, P198; built, **off**): with `phone_key_only` on, a sign-in of the phone app without its key counts as a computer: a newer
computer ends it, it ends an older one, and the browser block holds for it. Before switching it on the owner looks at `browser_block.phones_without_key` (read only, numbers without names: the app's
sign-ins of 30 days, how many had no key, of how many people, how many are signed in now).

**Is the session still the person the sign-in service let in?** (owner, 27 December 2026, P198; built, `on`; `portal/same_person.py`)

| Route to the business system | Who says the name | Compared |
|:--|:--|:--|
| every ordinary page and call, also from ERP Desktop and a thin client (their gates pass the connection on unopened, to the same proxy) | the proxy, from the sign-in service (forward auth); what a browser sent under these names is overwritten | yes |
| the pages before and after a sign-in (`/login`, `/signed-in`, `/signed-out`, `/assets/` ...) | nobody; the proxy empties the names (`public-no-name`; in production it did not before) | no |
| the phone app, sign-up, links for outsiders, alerts and other programs | their own token or code; the proxy empties the names | no: that token is the proof. With a browser's cookie beside it the proxy asks about the token alone and refuses an unknown one; any other `Authorization` header goes the first way and is compared |
| a container on the server's inner network | could send any name; our own programs only | as sent |

- **Compared is the account's own mark** (`X-authentik-uid` with the session's `sub`: one for each account number), never the e-mail address, which two accounts may share. A session that has no mark is
  compared by the sign-in name; one with neither is not compared. A missing name is no difference.
- **An administrator acting as somebody else** at the sign-in service is always refused, whatever this setting says (owner, 27 December 2026): before a session, a token of the phone app or anything
  else is stored, so nobody's own sign-in ends. The administrator reads "You cannot open the Desk as Ravi. Sign in as yourself." The owner reads by mail and in the Desk's fixed place "MD tried to open the
  Desk as Ravi on 27 December at 14:30. It was refused.", also when Ravi is the owner; the alert inbox has the same line. The same again within 10 minutes is told once. The claim `unformat_acting`
  tells it; without it nobody is refused, so `same_person.check` counts the sign-ins that came without. **Not covered:** Drive, mail and chat opened as that person directly at the sign-in service.
- **`on`** (default, in production from day one): that session ends, also at the sign-in gateway, and the person signs in again. **`watch`**: only for the test site until a clean run there: one line in the
  administrators' alert inbox, at most once a day for each person and code, with a code (`other_account`, `old_session`) and no page (`on` writes it too). Only the owner sets it below `on`; the owner by mail and in the
  Desk, and the administrators in the alert inbox, are told (`signin_person_check_lowered`), and the alert stands until it is on again. At most 5 people an hour and 10 in 24 hours are signed out this way, each counted once (at the ten the check only reports, and the owner is told at once: `signin_person_check_day_limit`); then the administrators read `limit_reached` and the rest is only reported. `old_session` (signed in before this release) is never ended.
  `not_comparable` (other mark, same sign-in name) means the two providers name accounts differently: one line for everybody, nobody is ended; correct `sub_mode` first.

### The passkey at once (P198)

1. The person chooses "sign in". The page starts the passkey by itself and the browser shows its QR code. Scan, confirm, done.
2. Closed or too late: "Not signed in." and "Show QR", as often as needed, also after a long break.
3. "Use email instead" leads to the page with the name, then the passkey, as before.
4. The phone app keeps its own way and notices nothing. An outside reader's browser asks for the laptop's own passkey at once, once they signed in there.

| Rule | Who decided, why |
| --- | --- |
| No name before the passkey; "Use email instead" stays | Owner, 28 December 2026: "we've to type email address and its annoying" |
| No "Powered by authentik" and no language choice; the language follows the browser | Owner, 28 December 2026 |
| The same guards as with a name | Agent design; `check` of the tool compares both flows |
| A rule on the old login step holds in the new flow as it is, once a person has read it (`login_rules`), and its "no" comes before anybody's login ends | Coordinator, 29 December 2026: the rule decides who may sign in and with which kind of key; the old flow is not changed |
| Opening the page ends nobody's login. Nobody signed in at the business system: anybody's key is taken, and only another person's proven key ends a login still held in the browser | Agent design, with the coordinator, 28 December 2026: a shared PC, and no link from elsewhere may sign anybody out. Asked again on purpose, only the same person counts |

In code: `integrations/authentik/signin-page/`; `portal/sso.py`: `signin_way`, `with_way`, the cookies `cloud_signin_by_name` (90 days, names nobody) and `cloud_signin_again` (one minute).

<a id="outside-readers"></a>

### Outside readers (P414)

An auditor or a client's inspector reads in the business system for some days, with the passkey of their own laptop. This part is the sign-in; who asks, confirms and
approves, and what they may read, is the business system's own part. Its guide: [outside access](outside-access.md). **State:** built; tried with stand-ins and on a real authentik with a passkey made in software, not with a real laptop; not released, texts not agreed.

**Workflow**
1. After the administrator's yes the business system tells the sign-in service the person's mail address, the first and the last day (`admit`) and asks for a link (`invite`). The account is new, of the type
   *external*, named by its mail address only; nobody, also not the person, can give it a name. An address that already has an ordinary account is refused (`taken`).
2. The person opens the link from the mail on their own laptop and makes a passkey there: Windows Hello, or Apple Passwords or Chrome on a Mac. No password. The link works once, for at most 7 days, and an older one dies with a newer one.
   A mail program that only fetches the page does not use it up; opening it in a browser does.
3. From the first to the last day they sign in with that passkey, in a browser, without typing their mail address: the business system marks the browser at the first sign-in, and the sign-in page then asks for the laptop's own passkey at once.
   On our own computers they scan the QR of the sign-in page like everybody. "Use email instead" stays. After 8 hours they sign in again; nothing renews a session by itself.
4. The end comes by itself: the sign-in service refuses by its own clock, also while the business system is down. When the period is stopped or over, the account is off and its passkey, links, sessions and tokens are gone.
   **On our own computers** (P415), when the request says so, the passkey lies in the person's phone: the sign-in page leads on to the business system's `/outside-office`, which proves the computer and checks the
   code from the mail, and only then is a link made for that place. The two passkeys never count at each other's place ([outside access](outside-access.md)).
5. **A lost laptop:** a new link only after a new yes of an administrator (`invite` with `new_key`). The old passkey and its sessions are gone before the new link exists.
6. **An outside reader becomes an employee:** as soon as the account is in a staff group it is no outside reader any more: the old session opens nothing, and within the hour the passkey, the period and the group are taken away.
   In the business system an administrator releases them first (`outside_access.api.release`); until then their sign-in there is refused. They are then invited like everybody else ([SOP](../sop/invite-a-user.md)).

**Logic**

| Rule | Who decided, when, why |
|:--|:--|
| A browser and a passkey of the person's own laptop, for outside readers only, only in their period. It changes "the browser is off for everybody" and "Windows Hello is not accepted" for them alone. | Owner, 28 December 2026: they cannot be asked to install our app and to make a key on their phone |
| Nobody from outside types the mail address, except the first time on a computer of ours (there is no passkey yet) and in a laptop's browser that lost its cookies. Replaces "the page with the name" for them. | Owner, 1 January 2027: "they dont have to enter their email by hand" |
| The passkey says whose it is; whether it counts is asked after it, as before: the one made for this person and this place, in the period. The two lists of kinds stay apart. | Design, 1 January 2027 |
| On our own computers a guest scans the same QR as the staff, also with an Android phone, whose passkey lies in Google Password Manager. The staff's list does not grow by it: in the request that brings the key's answer, a rule looks whose key it is, and only the one phone passkey of an outside reader, through one of our gates, is checked against the readers' list. A staff member's Google passkey is refused by the sign-in service itself, and ends no login that is still held. | Owner, 1 January 2027: "guests always use it this way"; the way is design |
| Windows Hello stays refused for everybody else, when a key is made and at each sign-in. | Owner, 25 November 2026 (P79), unchanged |
| Google Password Manager and Bitwarden are not on the outside readers' list for their own laptop: they carry a key to other devices, phones too. (For the phone on our computers Google Password Manager is, since P415.) | Design, 28 December 2026: "nothing on a phone" |
| The ERP only: no Drive, mail, chat, documents, no app password, no phone app. | Owner, 28 December 2026 |
| On a thin client or in our Windows client only when the request says so, with a passkey in the person's phone, on a computer that proved itself. Replaces "no thin client or Windows client" and "nothing on a phone". | Owner, 29 December 2026 (P415) |
| Every other application refuses them a second time by a plain group rule, which holds when our own check breaks. | Design, 28 December 2026: a broken check lets the sign-in go on for everybody, so that a fault does not close the company |
| At most 8 hours, at most 90 days. | Owner, 28 December 2026 |
| An access that joins the last one without a gap keeps the passkey; after a gap or a stop it is gone and a new link goes out. | Design, 28 December 2026: nobody loses their passkey at midnight between two approved accesses |
| A new link after a key was made: only after a new yes of an administrator. | Owner, 28 December 2026 |
| Only the business system lets anybody in, with its signature; whoever holds only its token cannot. No call makes an ordinary account into an outside reader. | Design, 28 December 2026 |

**Certain, or only what the device says?** Which kind of passkey it is, is only what the device says of itself: a program written for it can call itself Windows Hello. authentik asks for a certificate of the maker, takes a key without one too, and does
not check it against the maker's. Certain is: the key was made with the one link sent to that mail address, only this key counts, and it opens only reading, only until the last day.

**Known limit:** who types an outside reader's mail address on the sign-in page is led to an address of its own, so a stranger can see that this address is an outside reader's. Without a name nothing is said before a passkey was proven.

**Code:** `integrations/authentik/outside-reader/` (settings with default and range, the calls, every code, the way back: its README); `portal/outside_signin.py` (`admit`, `invite`, `dismiss`, `state`, `tidy`; the check
of the sign-in: `outside_not_known`, `outside_ended`, `outside_not_yet`, `outside_device`); `portal/browser_block.py` and `integrations/authentik/browser-block/` (setting `outside_readers`: both layers ask the period);
`outside_access/readers.py` (the record). Tests: `tests/test_outside_reader_signin.py`, `tests/test_outside_signin.py`, `integrations/authentik/outside-reader/test_native.py`.

**Setup checklist:** (1) the texts stand in `TEXTS`; (2) `outside_reader.py`: plan, apply, check; (3) `outside_readers` into the browser block's profile, apply it again; `outside_readers` into the profile of the sign-in page (`signin-page/`), apply it again; (4) the app-keys rule applied again: it knows both flows by name;
(5) `check` of all three is empty; (6) the real try of the tool's README on the test site.

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| The ended computer's next sign-in must be newer than its end (the ID token's `auth_time` after `browsers.ended_at`); an older one is sent back with `prompt=login` once, and refused ("Fresh passkey authentication is required. Start sign-in again.") if it comes back old again. | Owner's agent, 24 December 2026, on the coordinator's go: closes the one-click return to the sign-in service's older login on the ended computer. Chosen over ending that login at the sign-in service: its sessions list cannot tell which session is that computer's (no session id), and its end-session works only in that computer's browser and returns to our page only with a new sign-in service setting (a post-logout address on the provider) and the ID token kept. `prompt=login` rather than `max_age`: authentik 2026.8 re-asks for `prompt=login` only until a new login (never twice), while a `max_age` short enough to catch a recent end would ask twice (P56). | "One computer session per person (P172)" |
| One computer session per person: a newer computer sign-in (no device claim, or `qr`) ends the person's older computer browsers on the site; never the browser signing in now, nor one holding a `phone`, `tablet` or `apple` session, nor the phone app's own sign-in, nor a browser a signed-in phone app hangs on: ending that one would sign the phone out. *Narrowed on 27 December 2026 (security review):* only while the app's token lives (not revoked, not signed out, not too old; or its code is less than 10 minutes old), and never a browser whose sign-in is recorded as a computer's. ~~Any browser an app code or token ever came from~~ let a person's old browser outlive every sign-out. Left open: a computer's browser that was signed in at the app's own address counts as the app's while that token lives; signing the app out ends it. The ended computer shows the sign-in page with "You signed in on another computer, so you were signed out here." until its next sign-in. | Owner, 24 December 2026 (P172): "we dont want to keep people signedin in more than one sessions, not counting mobile client"; the screens table agreed the same day ("yes", then "go, record it and build the erp"). Replaces: computers were not limited (only the tablet and QR second devices were, one at a time). | "One computer session per person (P172)" |
| Sign-in goes only through the sign-in service, with a passkey; a password sign-in on the business system is refused. | The owner, from the first move to single sign-on; enforced by `cloud_sso_enforced`. | "Sign-in settings the ERP depends on are one setting each" |
| The business system admits only an identity whose approval claim is a literal `true` (active, and in the approved-user group). | Owner and agent, 20 November 2026 (P49): production's mapping sent an older name and new sign-ins failed for days, so the name is one setting and a test compares the two sides. | "Sign-in settings the ERP depends on are one setting each, and tested against authentik (P49)" |
| Only keys made by our phone app (Android key attestation to Google's roots, our package and signing key, secure hardware, a strong biometric at every use, never backed up), and Apple Passwords for the Apple exception group. Google Password Manager, Samsung Pass, Bitwarden, Chrome on Mac, security keys and codes are refused, and so is a sign-in without a passkey. The administrators' recovery link stays outside the rule as the backup door. | Owner, 2 December 2026 (P82): "no short cuts, let's take the full app to the trials"; a security key or a synced passkey can be handed on, a personal phone's key cannot. On the test sign-in service since 2 December 2026; production with P82's production step. SOP: [the phone's key](../sop/phone-key.md) (A18). | "Only our app's keys sign in: the app-keys rule on the sign-in service (P82)" |
| ~~Only approved passkey providers: Apple Passwords, Bitwarden (also with Vaultwarden), Google Password Manager, Chrome on Mac.~~ Replaced on 2 December 2026 by the rule above (production keeps it until P82's production step). | Owner, 25 November 2026 (P79). | "Approved passkey providers are one setting (P79)" |
| One passkey prompt per sign-in: the business system accepts an authentication from the last 10 minutes. | Owner, 20 November 2026 (P56): with "0 seconds" a one-second-old sign-in counted as too old and the person was asked twice. | "Logout ends on the website; one passkey prompt per sign-in (P56)" |
| The sign-in screen shows the logo and one line, "Log in to continue", never an app's name; the passkey screens say "Set up your passkey" and "Replace your passkeys"; the browser tab carries the deployment's `brand_name`. authentik's own line "Log in to continue to <app>." is hidden by a marked block in the brand's style sheet (register AUTHENTIK-19). | Owner, 10 December 2026 (P206): "keep a single line as 'Log in to continue'"; "tomorrow we're not sure what will be hosted in the apps, lets keep it generic". Replaces "Sign in to <our name>" and "Log in to continue to <app>". | "One line on the sign-in screen, and the deployment's name on the boot menu and the tab (P206)" |
| A sign-in that comes back to the sign-in gateway after its cookie expired starts again by itself (at most twice a minute per tab, then a "Sign in again" button), at the page asked for when it is on the same site, otherwise the Desk; never the bare "HTTP ERROR 400". The gateway's 5-minute access token validity stays as it is. | Owner, 14 December 2026 (P252), after people saw "HTTP ERROR 400" when the passkey prompt had waited; the test site had a 1-hour validity, so test never showed it, and now uses production's 5 minutes. Register AUTHENTIK-21. | "A sign-in that waited too long starts again instead of an empty 400 (P252)" |
| **Everybody** signs in only through the thin clients' gate, the Windows clients' own gate, with the phone app's own key, or with a pass of at most 24 hours; checked at the common sign-in service and again in the business system. | Owner, 27 December 2026 (P198). It replaces the list of single persons of 26 December, "off the list" with its reason, and the rule that one administrator must still be able to use a browser. | "The browser is off for everybody (P198)" |
| Members of the Apple group keep the browser on Apple devices until our apps for them are out; one owner's switch for iPhone and iPad, one for the Mac. | Owner, 27 December 2026 (P198): "we'll allow until that"; for everybody else "my decision is same for mobile browser and desktop browser". | "The browser is off for everybody (P198)" |
| A newer session ends the previous one fully, with its Drive, mail, chat and documents, whatever ended it. | Owner, 27 December 2026 (P198). It replaces "Not covered yet" of the day before. | "A new session ends the previous one fully (P198)" |
| Only the phone app's own key proves a phone, behind a switch, off by default. | Owner, 27 December 2026 (P198): the app's name can be given by any program. | "Only the app's own key proves a phone (P198)" |
| The business system compares its session with the person the sign-in service let in, and ends a wrong one: on by default, in production from day one; watch only on the test site until a clean run; nobody is locked out by a missing name. | Owner, 27 December 2026 (P198): "ofcourse yes". It replaces "watch first" of the same morning. | "A second check of who is signed in (P198)" |
| An administrator acting as somebody else never opens the Desk; the owner is told each time. | Owner, 27 December 2026 (P198): "yes, always refuse and tell me". An exception to the setting above. | "Nobody opens the Desk as somebody else (P198)" |
| What a call may do without a session, or on a kept path, is decided by **the method the path runs** (`portal/sso.py`, `method_of`), never by how the path ends; a kept path carries no second call. | Design, security review, 25 December 2026 (P198); tests in `tests/test_browser_block.py`. | "Browser sign-ins on PCs can be blocked" |
| A sign-out opened from another website's page (`Sec-Fetch-Site: cross-site`) ends nothing and leads to the start page. Our own apps, the sign-in service (also at a domain of its own, known by `Referer`), a typed address, a browser that does not say, and a sign-out already begun go on as before. | Security review, 27 December 2026 (P198): the sign-out is a GET, so a link could sign somebody out. A link in our own web mail counts as our own site. Tests in `tests/test_one_computer_session.py`. | "The browser block at the common sign-in service" |
| Every sign-out ends on the company website. | Owner, 20 November 2026 (P56); on the test site too from 1 December 2026 (P133). | "Logout ends on the website…", "Sign-out ends on the landing page on the test site too (P133)" |
| Mail and chat are used only in the Desk and our phone app; the servers refuse other apps. | Owner, 29 November 2026 (P18, P73): "both access is controlled by passkeys". | "Mail only in our own clients: the server refuses other mail apps (P18)" |
| Mail and chat sign in again by themselves inside the Desk after a sign-out. | Owner, 1 December 2026 (P139). | "After a sign-out, Mail and chat sign in again by themselves inside the Desk (P139)" |
| A phone app's token works only while the browser sign-in it came from is alive; PKCE S256 is required; only listed apps get this route. | Agent design, accepted with the native app (P50); the switch was renamed when Raven left (P108, 27 November 2026). | "Removing Raven: the phone sign-in keeps working under a neutral name…" |
| A phone app's renewal token is used once. A lost answer is retried by the phone by itself and gets a fresh pair while the lost pair was never used and within its access token's lifetime; any other reuse ends that sign-in (`refresh_reused`); never for an ended sign-in; an app client left out of the configuration is only refused (`client_revoked`). | Owner, question 18 on #225 (RT-1, P216, 10 and 11 December 2026), with the MD's rule "automatic, no human retry": a lost answer in a tunnel must not force a sign-in through the browser, and a copied token must not renew unseen (Frappe 16 never revokes the old pair). | "A lost renewal answer is retried by itself; any other reuse of a renewal token ends that sign-in; the admin's request trace (P216)" |
| A signed-out `/login` goes straight on to the sign-in service only when it was reached from the business system's own OAuth authorize for the phone app's client (`cloud_native_app`, while `cloud_native_mobile_enabled` is on): exactly that path, relative or on the site's own https host, one `client_id` equal to the app's, `response_type=code`, and the address passed on unchanged (its `state`, `code_challenge` and `redirect_uri` untouched). Everything else, `logged_out=1` included, still shows the sign-in page. | Owner's go, 16 December 2026 (P284), agreed with the developer on #225 (question Q1 / 4.2a): the first phone key signed in on the test Samsung but the sign-in never came back to the app, because `/login` waited for a tap. The rule that a signed-out browser never resumes a session on its own stays: the phone app's sign-in is the person's own choice in the app. | "The phone app's sign-in comes back to the app; its sign-in username in bootstrap (P284)" |
| A sign-out wipe on the phone that was stopped or failed is run again until every step is done: noted before the first step (after the steps when the storage refused it before), finished at the next start before anything can use the account, each step caught. One limit: a phone so full that it refuses the note before and after the steps runs the wipe again only until the app is closed (unless the sign-out's own mark is on the phone: the next start then runs the wipe); what could not be deleted then stays (the safe sealed, its key deleted; the plain name and user ID readable to the app only) until another person signs in. A key the phone's chip does not delete, still lists or does not answer about counts as not done. While a wipe is unfinished the phone shows "Sign-out is not finished. Close and open the app to finish it." (only when the note could not be written because the storage is full: "This phone's storage is full. Free some space, then come back to this app to finish signing out."), lets nobody sign in, sends no sign-up request, spends no invitation and sends nothing in the background. This lasts for good if the wipe fails at every start; the way out is the erase button of the next row. | Owner and MD, 21 December 2026 (P323, #225), with the owner's two conditions; the guards beyond the conditions decided in review. | "An interrupted sign-out wipe is finished at the next start (P323)" |
| When the sign-out wipe has failed at three starts of the app, the phone shows one page with one button, "Erase this app's data", that erases everything the app keeps on that phone (Android's own "clear data": files, databases, keys, jobs, notifications); the next person sets the app up as on a new phone. It asks once more ("Erase" or "Not now"). Until then the phone stays blocked, shows nothing of the earlier person, and the wipe is still tried at every start; once it finishes, the page and the count are gone. A start counts when the wipe began in it and did not finish, also when the phone ended the app meanwhile: opening the screen again or turning the phone does not count; a start by an alert or a background job does. If the wipe hangs, the app shows nothing at the first three starts (close it and open it again, or restart the phone, which can also make the key chip answer again), and at the fourth the page comes after about five seconds. Until the sign-out is finished no alert, reminder, site entry or number check is taken for the earlier person. If Android itself ends the app at every start before the page comes: remove the app and install it again. If the phone cannot keep the count, the page comes 24 hours after the last time it could write the wipe's note, or, when the app was closed before the wipe began, 24 hours after the sign-out was noted. If it cannot write the note at all (a full storage), the wipe is tried again each time the app comes back to the front, until Android ends the app. While another app's window lies over the page, a screen filter app's too, its button and its question do not react: switch that app off first. If Android refuses the erase: "This phone could not erase the app's data. Remove the app and install it again.", and the phone stays blocked. The erase tells the server nothing. The server hears of a sign-out only after the wipe, so with a wipe that hangs it was never told, even with a network: the old sign-in ends there by its own time limits, and the phone stays registered there for the earlier person's alerts until that person registers another phone, somebody signs in on this phone at the same delivery address, Google reports the address gone, or it was not seen for 90 days. | Owner ("go") and MD ("ok"), 22 December 2026 (P323, #225 item 5). | "A phone whose sign-out wipe keeps failing can be erased (P323)" |
| The business system keeps each person's sign-in username (`preferred_username`, plain text up to 150 characters, of the same sign-in subject) on their linked sign-in account at every verified sign-in, and bootstrap returns it as `signin_user` (null until the next sign-in). | The same (P284, #225 item 8): asked for so that the app could compare it with its phone key's user name. The app does not do that; it shows the name on "Sign in on a computer" (P383). | the same |
| Frappe's old `?cmd=` call is refused on every address. | Security audit, 11 November 2026: it reached guest methods without passing the sign-in service. | — (code note in `portal/guard.py`) |
| The sign-in service runs a patched version (2026.8.7): a failing policy closes the door instead of being skipped. | Agent, accepted by the owner, 26 November 2026 (P83): a critical flaw let someone skip the passkey gate. | "Upgrade authentik to 2026.8.7 for its security fixes (P83)" |
| Sign-ins from unusual places alert the admin (not blocked at first); locations kept 90 days, seen only by the admin. | Owner, 26 November 2026 (P82). **Decided, not built.** | "Sign-ins from unusual places alert the admin (P82)" |
| The phone holds the key: made in the phone's secure hardware, unlocked only by strong biometrics, never copied; computers sign in by QR from the phone. | Owner, 25 and 26 November 2026 (P82). **The sign-in service's check is built and on test (2 December 2026); the app's key and the QR sign-in are being built.** | "Onboarding through the project manager and the admin…", "Computer sign-in by QR runs through our own app…", "Only our app's keys sign in…" |
| ~~One phone and one computer session per person; the newest of a kind ends the older. A tablet only on request, approved by the admin.~~ Replaced on 2 December 2026 by the second-device rule below (P172). | Owner, 25 and 30 November 2026 (P82). | "Apple users: Apple Passwords until the Apple app…" |
| ~~Sessions end when the browser closes, on sign-out, or after 30 minutes without activity.~~ Replaced for second devices on 2 December 2026 by the idle and 4-hour rule below (P172). | Owner, 25 November 2026 (P82). | P82 in the work list |
| Every sign-in carries its device: `phone` (the phone key in the app), `tablet` (an admin-approved tablet key on its tablet), `qr` (a computer signed in through the phone), `apple` (the Apple group); the ERP reads it as the claim `unformat_device`. The app tells its own sign-in from a QR sign-in in the signed counter (odd, even), so a computer cannot pass for the phone. | Owner, 2 December 2026 (P172): verify, approve and pay only on the phone. **Sign-in side built (P173), on the test sign-in service since 2 December 2026; the ERP side is P173's ERP half; the app's counter rule is for the app's developer.** SOP: [second devices](../sop/second-devices.md). | "Device and presence security… (P172)", "The sign-in service's device rules (P173)" |
| One second device at a time (a QR computer or a tablet): a new one ends the old one when it opens its first application; the phone's sign-in is never pushed out. Unlocking a computer's screen opens none and ends nothing (1 January 2027). A tablet key only for an executive, issued by an administrator (or the tablet issuers' group), never for a QR sign-in. | Owner, 2 December 2026 (P172). **Sign-in side built (P173).** SOP: [second devices](../sop/second-devices.md). | "The sign-in service's device rules (P173)" |
| A second device is signed out after 15 to 60 minutes without use (default 30, the ERP's owner-only setting) and after 4 hours in any case: the ERP enforces both on its sessions; the sign-in service ends a second device's sign-in 4 hours after it was made. | Owner, 2 December 2026 (P172); authentik has no idle timeout, so idle is the ERP's. **Sign-in side built (P173).** | "The sign-in service's device rules (P173)" |
| Only the ERP's service account may call the sign-in service's phone-key commands; an administrator's key is never suspended by a call. | Design, 1 January 2027 (P173), as for the browser block. | "The rules for the phones' keys come into the build (P82, P173)" |
| A person absent or on leave who acts that day: the ERP suspends their keys (sign-in refused with `APP_KEY_SUSPENDED`, sessions and tokens ended, no invitations), and lifts the suspension on the decision of the project manager and HR. | Owner, 2 December 2026 (P172). **Sign-in side built (P173).** | "The sign-in service's device rules (P173)" |
| A re-key (after the face match and the project manager's confirmation, decided by the ERP) is an invitation with the re-key mark; the new key replaces the old phone key, always online. | Owner, 2 December 2026 (P172). **Sign-in side built (P173).** SOP: [enrolment and re-keying](../sop/app-key-enrolment-and-rekey.md). | "The sign-in service's device rules (P173)" |
| A phone key not used for 7 days is removed by the sign-in server; the admin can set other periods per group. | Owner, 26 November 2026 (P82). **Decided, not built.** | "ERP Mobile keys not used for 7 days…", "Unused-key grace days are set per group…" |
| Apple users keep Apple Passwords, in an exception group, until the Apple app exists. | Owner, 30 November 2026 (P82, P50). In use by group membership. | "Apple users: Apple Passwords until the Apple app, then one key per device (P82, P50)" |
| Computer sign-in by QR runs through our own app on every Android version, keeping the Bluetooth nearness check; it is retired when no active phone below Android 14 is left. Before any real sign-in, its encryption code is reviewed by a second AI agent (Codex), with the owner accepting the report. **The review is scheduled before the QR sign-in is built** (owner, 1 December 2026, "as recommended"): it is the first step of building it (P82). | Owner, 26 November 2026 (P82): staff on older phones must sign in on a computer too; temporary, about a year. **Decided, not built.** SOP: [device and session review](../sop/device-and-session-review.md) step 7. | "Computer sign-in by QR runs through our own app on every phone…" |
| Office computers are bound by company certificates from our own certificate authority, checked against the admin's allow-list; phones need none. | Owner, 26 November 2026 (P82): only free tools; the paid stage was refused. **Decided, not built.** SOP: [office computer certificates](../sop/office-computer-certificates.md) (A17). | "Office computers are bound by company certificates…" |
| Sign-up in the phone app: full name, the full mail address as the user name, a 6-digit code by our own mail and one over WhatsApp (10 minutes, 5 tries, a new code after 60 seconds). | Owner, 27 November 2026 (P82, P04). The name and the user name are **built** (2 December 2026); the two codes are **decided, not built** (WhatsApp waits for P04). SOP: [onboarding](../sop/onboarding-identity-and-biometrics.md) step 1. | "Native app Phase 1 and sign-up…" |
| A phone's key is issued only after the person's project manager confirms the identity in person (original document, the phone's own fingerprints and faces, the check code on that phone) and then an admin approves; nobody decides their own request and the two are different people; the face photo is deleted at the identity check; a new or replacement phone goes the same way and the old key is removed when the new one enrols. | Owner, 26 November 2026 (P82), built on the owner's go of 2 December 2026 ("no short cuts, let's take the full app to the trials"). **Built on test** (the business system's half). SOP: [onboarding](../sop/onboarding-identity-and-biometrics.md). | "Phone sign-up: the project manager confirms the identity, an admin approves, the app gets a single-use invitation (P82)" |
| The first admin's phone key is approved once on the server, in the owner's name: only while nobody has a phone key, only for an account with the admin role, with the check code on that phone; never a web or app call; recorded and alerted. **Extended 6 December 2026 to the founding roles** (first HR Head, a second admin, the first project manager of a site), each only while its own condition holds (**7 December 2026:** for the HR Head's step an admin does not count as the HR Head, and cannot take it); order: first admin, HR Head, second admin and project managers, then everyone else through their project managers. Refusal codes `bootstrap_closed`, `not_an_admin`, `not_hr_head`, `not_a_project_manager`. | Owner, 5 December 2026: approvals need a key phone (P172) and at the start nobody has one. Chosen over a standing exception for sign-up approvals from a computer, and over the owner's Apple sign-in standing in. | "The first admin's phone key: a one-time approval on the server" |
| At enrolment the app checks its own key before anything is kept or sent, makes one new key if the check fails, and stops after a second failure; one fingerprint question at a time; each enrolment step waits up to 60 seconds; cookies go to the exact host or below a domain on a dot boundary only. | Agent design for the android-key refusal, accepted by the owner by name on 16 December 2026 (P301, #408); the cookie rule from the owner's review of 19 December 2026. The four screen texts wait for the owner's agreement (table on #408). | "Phone key: the app checks its own key before sending (#408) — P301" |
| Opening an invitation again does not delete a phone key nobody confirmed yet. It is deleted when the sign-in service asks for a new one or says it does not hold it, and by the person's own "Request access", "I had the app before", "Ask again" or "Start again". After a lost answer the app only reads again by itself, never sends the key twice. After "Invalid invite" it offers the sign-in with that key, by the person's tap and fingerprint only. | Owner and MD, 25 December 2026 (P395, #225): a second start had deleted a key the service had accepted, and the person could not go on without an admin. Replaces the owner's earlier rule that a new start deletes the unfinished key. | "The sign-up survives a second tap and a late answer — P395" |
| A re-key (a fingerprint added, a new phone, a lost key) is made online only and decided by the business system: a random cue (a head turn) it issues and checks on its own reading, a live face matched against the registered face only at a line stricter than the crowd search, then the project manager's confirmation in the app (line manager or HR Head when not available; never the person). It **replaces** the 26 November plan "a new or replacement phone goes through both approvals again". A blink is not issued: the server's detector cannot check one. | Owner, 2 December 2026 (P172, answering the developer's K6); built on test (P82's half in the business system, the owner's go of 2 December 2026). The sign-in service's own re-key call is not in its CONTRACT.md yet: the invitation uses the enrolment flow with the mark `rekey: true`. SOPs: [onboarding](../sop/onboarding-identity-and-biometrics.md), and the re-key SOP of P172 (`docs/sop/app-key-enrolment-and-rekey.md`, in the records pull request). | "Re-key by the registered face and the project manager; work from home with the leave application (P172, P174)" |
| The sign-up answers alike whether or not a person has an account (the same answer and time; a refusal before the identity check reads as waiting); the invitation is made when the app asks for it and its link reaches only the install that asked, once; the business system never holds a usable link. | Agent design with the build, 2 December 2026 (P82), tightened after its independent review: an open call must not tell who works here, and a link must not reach another phone or another person. | the same |
| After a rebuild or upgrade of the sign-in service, both **Invite users** and **Invitations** must be present. | 24 November 2026 (P49): without them nobody can be invited. SOP: [sign-in check after a deploy](../sop/sign-in-check-after-deploy.md) step 7. | "Invitation controls are part of the Authentik build" |
| Top-level admin rights for one short session (about an hour; in the sign-in service 30 minutes and approved by the owner, 27 December 2026: [full rights](full-rights.md)), approved by a second person the owner names, never self-approved; signing in as another user follows the same rule; it covers the server, deployment-tool and database administrators too. Until built, the owner is told every time. | Owner, 1 December 2026 (P28). **Decided, to be built.** | "The owner's answers to the open points of the SOPs" |
| ~~The business system's sign-in sends `prompt=login` with `max_age=0`.~~ Replaced on 20 November 2026 by the 10-minute window. | — | "Logout ends on the website…" |

## 5. In the code

**Where:**
- `integrations/authentik/signin-text/signin_text.py`: the sign-in screens' titles, the tab's title (`brand_name`) and
  the block that hides the application line; settings: `brand_name` (a letter or digit, then letters, digits, space,
  `. _ ( ) + -`, up to 32), `texts` (per kind, 1 to 80 characters; defaults "Log in to continue", "Set up your
  passkey", "Replace your passkeys"), `hide_application_line` (default on); set by the operator in the private profile;
- `erpnext_drive_integrations/portal/sso.py`: the sign-in callback, browser binding, global sign-out and landing page;
  one computer session per person (P172): `computer_signin` and `end_older_computers` (called from
  `on_session_creation`; the registry's `browsers.ended` says `newer-sign-in`, `browsers.ended_at` when),
  `require_signin_after_end` (in `callback`: the fresh passkey after the end), `ended_by_newer_signin`,
  `note_signed_out_elsewhere` and `signin_page` (in `before_request`, and for `/signed-out`), `show_elsewhere_line`
  (in `after_request`, on `/login`); `www/place_holder.py` sends a signed-out Desk with the mark, or with
  `signed_out=other-computer` from a thin client's restarted kiosk, to the same sign-in page;
- `portal/mobile.py`: the phone app route;
- `portal/sso.py` `native_app_authorize_target`, `native_client_id`, `remember_signin_username` and
  `portal/signin_name.py` `signin_user`: the phone app's sign-in coming back to the app and its sign-in username (P284);
- `phone_app/mobile_signup.py`, `signup.py`, `signup_rules.py`, `signup_authentik.py`: the phone sign-up (P82), with
  the records **Phone Sign-up Request** and **Phone Sign-up Settings**;
- the app (`mobile-native/app`): `AppKey.makeChecked` and `core` `AttestationCheck` in `WebAuthn.kt` (self-check, one remake),
  `PhoneLock.answer` and `PhoneLock.ask` (one question at a time), `SignupDesk` (the 1.5-second tap), `KeyFlow` with
  `CallLimits.ENROL` (60 seconds a step, the fixed-word step lines), `HttpTransport.hop`, `keepCookies`,
  `sessionCookies` and `cookieHeader` (cookies); tests `AndroidKeyAttestationTest`, `AppKeyTest`, `PhoneLockTest`,
  `SignUpTest`, `GateWalkTest`, `HttpTransportTest`;
- `portal/guard.py`: the `cmd=` refusal;
- `public/signin-restart.html` and `signin-restart.js` (P252): the page shown instead of the gateway's empty 400 on
  its return address, through the proxy routes `erp-public-auth-callback` and `public-signin-restart` in
  `deployment/config/proxy/identity-apps.yaml` (production) and `outpost-return` in `tools/prepare_ingress.py` (test);
- `portal/combined.py`: user creation on a combined site;
- `integrations/authentik/`: the blueprint, providers list, first administrator and invitations;
- `integrations/authentik/app-keys/`: the phone-key rule (the gates, the phone's and the tablet's enrollment flows)
  and its contract with the app and the ERP (`CONTRACT.md`). P173 adds: the device class at every sign-in gate, the
  suspension gate (after the sign-in gate and first in every authorization flow), the session gate after the sign-in
  step (4 hours, one second device), the device claim on the ERP's provider, and the command policy the ERP calls
  (`suspend`, `lift_suspension`, `end_second_device_sessions`, `end_other_sessions`, `allow_tablet`, `status`; CONTRACT.md section 8);
- `deployment/stacks/identity.compose.json`.

**Settings (site config of the business system):**

| Setting | Default | Allowed | Who changes it |
|:--|:--|:--|:--|
| `cloud_sso_enforced` | off | on or off; on in every real deployment | operator, through the profile |
| `cloud_oidc_issuer` | none (sign-in refused without it) | must start with the sign-in service's origin + `/application/o/` | operator |
| `cloud_approved_claim` | `cloud_approved` | letters, digits and `_`, starting with a letter | operator; must match the mapping (tested) |
| `cloud_sso_auto_provision` | off | on or off | operator |
| `cloud_combined_site` | off | on or off | operator |
| `cloud_cookie_host_only` | off | on for a test or separately hosted Desk | operator |
| `cloud_test_identity_origin` | none | one `https://host` origin, test copies only | operator, test site |
| `cloud_native_mobile_enabled` | off (the old name `cloud_raven_mobile_enabled` is still read) | on or off | operator |
| `cloud_native_mobile_clients` | empty | the phone apps' OAuth client IDs | operator |
| `cloud_signup_authentik` (profile `site_settings`; on test from `signup_authentik`) | none (approving a phone sign-up is refused) | `url` https, `token` (from a root-only file), `erp_mobile_aaguid`, optional `flow` | operator |
| `landing_url` (profile) | `https://www.<domain>/` | any https address | operator |
| `identity_brand`, `identity_template_prefix` (profile) | `Cloud`, `cloud-` | names the sign-in service's templates use | operator |

**The phone's sign-out and the browser block** (P198):

| Setting or claim | Default | Allowed | Who |
|:--|:--|:--|:--|
| `browser_signin_block` (Phone App Settings) | no | yes or no | owner |
| `phone_key_only` (Phone App Settings) | no | yes or no | owner |
| `signin_person_check` (Phone App Settings) | on; the test site sets watch until its first clean run | off, watch, on | owner; below `on` is told to the owner and the administrators |
| `api_key_accounts` (Phone App Settings) | empty: no account may have an API key | enabled accounts of programs; never a person's, an administrator's or the owner's | owner |
| `browser_apple_phone`, `browser_apple_mac` (Phone App Settings) | yes, yes; only used while the block is on | yes or no | owner |
| passes ("PC Browser Block") | none | one person each; at most 24 hours, counted in real time, so another time zone in the System Settings makes none longer; a reason each | administrators; a line in the owner's weekly report, at once only for an administrator's, the HR Head's or the owner's account |
| `browser_block.passes`, `browser_block.apple_sign_ins` | 90 days | 1 to 730 days back; older ones are deleted | owner reads; nobody changes |
| `thin_gate_addresses`, `desktop_gate_addresses` (the sign-in service's profile, `browser-block`) | none; both needed | the addresses of the two gates, never the same | operator |
| `outside_readers` (the same profile) | none: nobody | the outside readers' group and every staff group, as in `outside-reader/` | operator |
| `outside_readers` (the profile of `signin-page/`) | `""`: none | the `name` of `outside-reader/`'s profile; with it people from outside sign in without typing their mail address | operator |
| `chat`, `ends_otherwise`, `exempt`, `apple_group` (the same profile) | none | where chat is told; applications without a logout address and how they end; accounts of no person that need a browser, each with why, never an administrator; the Apple group's name | operator |
| `unformat_client` (cookie) | absent | `thin` (set by the business system on a thin client), `desktop` (set by ERP Desktop): chooses a text, decides nothing | the clients |
| `desktop_gate_addresses` (the profile of `login-claim`) | none: the owner can then not switch it on from ERP Desktop | the address of the Windows clients' gate | operator |
| `gate_addresses` (the sign-in service's profile, `login-claim`) | none: thin clients are then not known as such | the addresses of the thin clients' sign-in gate | operator |
| `unformat_session` (claim) | always there once `login-claim` is applied | the sign-in service's name for this session, not its key; the business system ends exactly this one | operator |
| `unformat_passkey` (claim) | absent | which passkey this sign-in used, as a hash; for what Guest keeps on a thin client ([guide](thin-client-personal.md)) | operator |
| `unformat_gate` (claim) | absent | `true`: this sign-in came through the thin clients' gate | operator |
| `unformat_acting` (claim) | always there once `login-claim` is applied | `true`: the session is an administrator's who acts as this person; the sign-in is refused | operator |
| `unformat_acting_by` (claim) | absent | with `true`: that administrator's name and user name | operator |
| `unformat_desktop_gate` (claim) | absent | `true`: it came through the Windows clients' own gate | operator |

**Code:** `portal/phone_signout.py` (also stands in front of Frappe's `revoke_token`), `portal/browser_block.py`, the way of each sign-in in the registry's `sessions.way`
(a session from before this release has none: it ends at its next request once the block is on, unless proven). Codes: `browser_signin_blocked`, `wc_not_proven`,
`bad_challenge`, `not_needed`; at the switch `no_windows_client`; at a pass `pass_too_long`, `pass_needs_reason`, `owner_not_told`; to the owner `browser_block_off` ("Normal browsers are open again for everybody. This was done on the server. Did you know about this?", 27 December 2026), `browser_block_not_everywhere` (the sign-in service has not done what the switch says for an hour); `owner_only`; in `report`: `told`, `not_told`, `not_whole` (still ending what was open, or chat does not answer, or `off()` there), `unavailable`. At the sign-in service:
`integrations/authentik/browser-block/`; `browser_block.sync` tells it the switch and the passes, at once and every minute, `compare` checks it every hour. Tests: `tests/test_phone_signout.py`,
`tests/test_browser_block.py`, `tests/test_browser_block_signin.py`, `tests/test_one_computer_session.py`, `tests/test_same_person.py` (also every proxy route), with stand-ins; **not tried with the real sign-in service.**

**Setup checklist:** (1) apply `login-claim` with `gate_addresses`; (2) on the test site set `signin_person_check` to `watch` (again after each refresh from production, which brings `on`), let people work there for some
days, and run `bench --site <site> execute erpnext_drive_integrations.portal.same_person.check`: **`clean` must be true, or the business system is not released**; then set it to `on` there too, release, and run
`check` on production the same day; (3) sign out on a phone and see a thin client and a PC end; (4) leave the block off
until the Windows client is in production, `logins_missing()` at the sign-in service shows no session or token without its login event, the list in `integrations/authentik/browser-block/README.md` was seen on the test site, `report` and `browser_only` show nobody who still needs a browser, and the owner has signed in once through ERP Desktop or a thin client.

**Phone sign-up settings** (Phone Sign-up Settings, the admin; ranges checked on save, changes in the versions):

| Setting | Default | Allowed |
|:--|:--|:--|
| `request_expiry_hours` | 72 | 1 to 336 |
| `invitation_valid_hours` (owner only) | 24 | 1 to 24 |
| `requests_per_address_hour` | 20 | 5 to 200 |
| `requests_per_install_day` | 5 | 1 to 20 |
| `requests_per_person_day` | 3 | 1 to 10 |
| `status_per_install_hour` | 360 | 60 to 3600 |
| `check_code_tries` (owner only) | 5 | 3 to 10 |
| `rekey_match_percent` (owner only) | 55 | 50 to 95, never below the crowd line + 5 |
| `rekey_turn_percent` (owner only) | 15 | 8 to 40 |
| `rekey_cue_seconds` | 120 | 30 to 600 |
| `rekey_face_tries_day` (owner only) | 5 | 3 to 10 |
| `rekeys_before_hr_alert` | 2 | 1 to 10 |
| `rekey_window_days` | 90 | 7 to 365 |
| `rekey_fallback_hours` (owner only) | 24 | 1 to 72 |
| `link_refetch_minutes` (owner only) | 10 | 1 to 30 |
| `rekey_auto` (owner only) | 1 (on); set to 0 (off) on sites updated before P371, as it ran (owner, 23 December 2026; release patch `decided_settings_values`) | 0 to 1 |
| `rekey_auto_match_percent` (owner only) | `rekey_match_percent` + 5 (60) | 50 to 100, never below `rekey_match_percent` |
| `rekey_undo_hours` (owner only) | 72 | 1 to 168 |
| `rekey_signin_minutes` (owner only) | 10 | 1 to 30 |
| `rekey_auto_passkey` (owner only; O5, the owner: both) | 2 (a synced passkey or a QR sign-in through the old phone, `amr` `hybrid`; an `amr` that shows no passkey, such as `pwd`, `otp` or none: the project manager) | 1 to 2 (1: only the QR sign-in) |
| `rekey_auto_cooldown_days` (owner only) | 30 | 1 to 365 (after an Undo, the person's next new phone waits for the project manager) |
| `photo_views_per_hour` (P232) | 30 | 5 to 300 (views of the sign-up photo stream per person in an hour) |
| `photo_detail_views_per_hour` (P232) | 60 | 30 to 600 (photos in a request's details per person in an hour, counted apart from the stream) |
| `photo_orphan_hours` (P232) | 1 | 1 to 24 (a stored photo no request names is deleted once this old) |

**Phone sign-up refusal codes** (with the call's sentence; the full list per call is in `custom_hr/API.md`):
`not_available`, `install_id_invalid`, `request_id_needed`, `request_id_invalid`, `request_id_mismatch`,
`rate_limited`, `email_invalid`, `mobile_invalid`, `name_invalid`, `confirmation_needed`, `photo_invalid`,
`not_found`, `not_signed_in`, `version_needed`, `decided`, `changed`, `own_request`, `not_allowed`, `expired`,
`person_inactive`, `id_document_needed`, `phone_list_needed`, `check_code_wrong`, `second_approver_needed`,
`no_erp_user`, `account_changed`, `no_signin_account`, `signin_admin_account`, `signin_service_not_configured`, `signin_service_error`, `reason_needed`;
and the re-key's (P172): `rekey_reason_needed`, `rekey_tries_exceeded`, `cue_expired`, `cue_invalid`, `engine_off`,
`rekey_not_available`, `no_clear_face`, `not_live`, `cue_not_followed`, `face_not_matched`, `busy`.

**App-keys settings** (the deployment's private app-keys profile; every setting, default and range in
`integrations/authentik/app-keys/README.md`): the app's AAGUID and package, the allowed signing digests (debug key on
test, release key on production), the Apple group, the revocation check (on, fail closed), the security floor
(TEE), boot states (verified only), biometric at every use (on), the invitation's longest life (24 hours), the
issuers' group, and the flows outside the rule with their reason; P173: the tablet's enrollment flow
(`erp-tablet-enrollment`), the tablet issuers' group (`Tablet Key Invitation Issuers`, empty by default), and the
providers that get the device claim (`device_claim_providers`). Changed by the operator through the profile, with
the owner's word for any security number; `counter_route` (`off` until the app's developer confirms the counter rule:
until then no sign-in counts as the phone). Fixed in code (owner, P172): a second device's sign-in lasts at most 4
hours; odd counter = the app's own sign-in, even = a computer.

**Fixed in code:**
- the fresh-sign-in window, 600 s (`FRESH_WINDOW`);
- the restart page (P252): at most 2 automatic restarts a minute per browser tab (`MAX_TRIES`, `WINDOW_MS` in
  `signin-restart.js`), a safety limit against a loop, not an operational choice; the fallback address `/app`;
- P172: what counts as a computer (`COMPUTER_DEVICES`: no device claim, or `qr`) and what never does
  (`NOT_COMPUTERS`: `phone`, `tablet`, `apple`); the line's text (`ELSEWHERE_TEXT`); its mark, the cookie
  `cloud_signed_out_elsewhere` (no secret in it; cleared at the next sign-in, and kept at most 30 days unused,
  `ELSEWHERE_MAX_AGE`). Business logic, not a setting: the owner's rule has no switch.
- a phone code expires after 600 s;
- a back-channel sign-out event must be less than 300 s old.

**Identity stack tuning:**
- `CI_IDENTITY_SERVER_AUTHENTIK_WEB__MAX_REQUESTS`: 1000;
- policy caching off (`AUTHENTIK_CACHE__TIMEOUT_POLICIES=0`, origin unknown; changing it is a separate, measured
  decision);
- PostgreSQL `jit = off`;
- 3 GB for the server.

**Refusals the person or the app can see:**
- `sso.py`:
  - "Only Authentik sign-in is permitted";
  - "Your sign-in attempt is invalid or expired";
  - "Fresh passkey authentication is required. Start sign-in again.";
  - "This identity is not approved";
  - "This account is disabled on this app";
  - "This account is not enabled on this app";
  - "Sign in through Authentik with your personal passkey";
  - "Start a new SSO session";
  - configuration errors: "Invalid approval claim setting", "SSO issuer configuration is missing", "Invalid test SSO
    origin".
- `mobile.py`:
  - "Authorize the mobile app through a fresh Authentik passkey session";
  - "Mobile sign-in requires PKCE S256";
  - "Mobile authorization has expired or was signed out; start again";
  - "Native mobile access is not enabled";
  - "A native mobile token is required";
  - "Invalid native token";
  - "Invalid native mobile token";
  - "Native mobile token expired";
  - "The originating SSO session has ended".
- `guard.py`: "Not found" for any `cmd=` call.
- the app-keys gates (sign-in service): "APP_KEY_SIGNIN_REFUSED", "APP_KEY_REFUSED", "APP_KEY_INVITATION_REFUSED",
  "APP_KEY_PROVIDER_REFUSED", "APP_KEY_SUSPENDED", "APP_KEY_SESSION_REFUSED", each with a plain sentence; the reason
  code is only in the service's events. The ERP's calls answer "APP_KEYS_OK" or "APP_KEYS_REFUSED <code>".

**Tests:**
- `tests/test_signin_settings.py` (the claim on both sides; branding; tuning);
- `tests/test_logout_and_signin.py`;
- `tests/test_one_computer_session.py` (P172: which sign-ins end which computers, the phone app never ended, the
  ended computer's sign-in page and its line, the Desk's and the thin client's halves);
- `tests/test_passkey_providers.py`;
- `tests/portal/test_mobile.py`;
- `tests/test_first_admin.py`;
- `tests/test_phone_signup.py` (the phone sign-up's rules and refusals);
- `tests/test_signin_restart.py` (P252: the routes on production and test, the page's target and loop guard).

- `tests/test_app_keys.py`, and on the sign-in service `configure_app_keys.sh ... native-test` and `smoke.sh`.

## 6. SOPs and related guides

- **SOPs:**
  - [invite a user](../sop/invite-a-user.md) (A1, A2);
  - [onboarding to UNformat ERP](../sop/onboarding-identity-and-biometrics.md) (A9 to A11; the phone sign-up, built
    on test);
  - [how we use the system](../sop/how-we-use-the-system.md);
  - [admin alerts](../sop/admin-alerts-and-daily-checks.md) (A15).
  - [the first admin's phone key](../sop/first-admin-phone-key.md) (the one-time bootstrap);
  - [first administrator and emergency sign-in](../sop/first-administrator-and-emergency-sign-in.md) (A3),
    [changing the providers](../sop/passkey-providers-change.md) (A5), [the sign-in check after a
    deploy](../sop/sign-in-check-after-deploy.md) (A8), [device and session review](../sop/device-and-session-review.md)
    (A12, draft), [dual approval](../sop/super-admin-dual-approval.md) (A13, draft), [office computer
    certificates](../sop/office-computer-certificates.md) (A17, draft), [the phone's key](../sop/phone-key.md) (A18).
- **Guides:** [invite and onboard](invite-and-onboard.md), [roles and access](roles-and-access.md),
  [leavers](leavers.md), [the backup door](backup-door.md), [the Desk](desk-portal.md).
- **Work items:** P08, P25, P49, P56, P77, P78, P79, P82, P83, P133, P139.
