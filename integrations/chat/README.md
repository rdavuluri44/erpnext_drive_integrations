# Chat (Matrix: Synapse and its authentication service) (`chat`)

The internal chat server: Synapse with the Matrix Authentication Service, signing in through the sign-in service; its stack and the script that writes both configurations.

## Purpose

The company's own chat (P73; owner, 27 November 2026): a Matrix server that replaces Raven and is used from inside the phone app. People sign in with the same passkey as everywhere else: Synapse hands sign-in to the Matrix Authentication Service (MAS), and MAS sends people to the sign-in service (authentik).

Fixed choices, set in `configure.py`:

- **Sign-in only through the sign-in service.** No passwords, no registration; people cannot change the name or mail address that comes from the sign-in service, or deactivate their account.
- **Other Matrix servers: a switch for the administrator, off** (owner, 29 November 2026). Off, no other Matrix
  server is contacted or answered. On (`CI_CHAT_CONFIGURE_FEDERATION` = `on` in the profile's `settings`, then
  deploy the stack again), people may chat with people of other Matrix servers. The company's own rooms and spaces
  stay on this server either way: the bot makes them unfederated, which cannot be changed later.
- **No room is ever encrypted** (owner, 29 November 2026), so the company can keep, search and export every
  message. The server enforces it whatever an app asks: the `configure` service writes a small rule module
  (`company_rules.py`, next to Synapse's configuration) that drops encryption from a new room's request and refuses
  switching a room to it; the client discovery file (`/.well-known/matrix/client`) tells apps not to offer it
  (`io.element.e2ee.force_disable`). Matrix cannot switch encryption off in a room that already has it.
- **The business system has a bot, `@erp`, and no admin right.** It signs in with its own token (an application service registration without a call-back address), creates the rooms, invites people and posts. Invitations from this server are accepted automatically (`auto_accept_invites`), so a person is in their site room, or in a one-to-one chat a colleague opened, without a tap. The bot cannot act as a person, and people cannot take its name.
- **The server name is permanent.** It is part of every address (`@name:<server name>`) and Matrix does not allow
  renaming a server. Choose it before the first start. On production it is the company's own domain (owner,
  1 December 2026; P146), while the chat service runs on its own subdomain: the stack's `links` service then serves
  the discovery file on the domain's address (`/.well-known/matrix/client`), which tells chat apps where the chat
  service is. That address usually belongs to another application (the company website), so its route is made only
  where the profile says `"chat_server_name_route": true`.
- **Alerts carry no names and no text** (owner, 1 December 2026; C7). Synapse leaves a message's body out
  (`push.include_content: false`), and our filter in front of the alert gateway drops the sender, their display name
  and the room's name, which Synapse would still send to an app that does not ask for `event_id_only`; only a
  room's and an event's IDs and the counts pass to Google. The app's number counts rooms with unread messages.

## Contents

- `integrations/chat/**` (`configure.py`, `links-nginx.conf`, `alerts_filter.py`, `chat_names.py`, the chat screen's files)
- `deployment/stacks/chat.compose.json`
- `tests/test_chat_stack.py`, `tests/test_chat_names.py`

Services of the stack:

| Service | What it is | Reachable |
|---|---|---|
| `configure` | runs once before the others; writes both configuration files and, the first time, MAS's signing key | no |
| `synapse` | the chat server | `chat-synapse:8008` on the workspace network |
| `mas` | the sign-in service for chat | `chat-mas:8080` on the workspace network |
| `web` | the chat screen for browsers (Element Web): static pages and one configuration file | `chat-web:8080` on the workspace network |
| `alerts` | optional: the alert gateway (Sygnal), which passes chat alerts to Google for the phone app | `alerts-gateway:5000` inside the stack only |
| `call` | optional (calls, P140): the call server (LiveKit), on the host's own network | signalling `7880` on the host, behind the proxy; media UDP `7882` and TCP `7881` on the office network and the tailnet; relay `5349` (plain, behind the proxy's TLS) |
| `call-auth` | optional (calls): Element's token service (lk-jwt-service), which lets people of this server into a call | `chat-call-auth:8080` on the workspace network |
| `links` | a small web server (nginx, read-only, no privileges, no proxy) for four files `configure` writes: the app's link proof, the sign-in return page (its requests are not logged), and the server name's discovery files | `chat-links:8080` on the workspace network |
| `alerts-filter` | optional, with `alerts`: our filter in front of the gateway; passes on only IDs, counts and the phone's push details (CHAT-12) | `alerts-gateway:5000` inside the stack only |
| `database-synapse`, `database-mas` | one PostgreSQL each (Synapse needs the `C` locale) | inside the stack only |

## Requirements

Modules: `authentik-identity`.

Two host names (`chat` and `chat-auth` in the profile's `hosts`), and an OAuth2/OpenID provider in the sign-in service for MAS: confidential client, redirect address `https://<chat-auth host>/upstream/callback/<UPSTREAM_ID>`, scopes `openid profile email chat`. The `chat` scope is a scope mapping that returns the person's `chat_name` attribute (`deployment/scope-mappings.example.json`).

**The chat screen for browsers (optional name).** Give the profile a third host, `chat-web`, and the proxy serves Element Web there. It must be a name of its own, never the chat server's: files people upload are served from the server's name and must not share an origin with the screen. Its configuration (`element-config.json`) names only our chat server: no other server can be picked, no guests, no identity server, no integration manager, calls only through our own call server (below), no link previews, no location sharing, nothing sent to its makers. It signs in through the sign-in service for chat as one of the two clients the authentication service knows (CHAT-9) and goes there at once. It may not be shown inside another page. For the Desk menu, set the site setting `cloud_chat_web_url` to `https://<chat-web host>/`: a "Chat" entry then opens it in its own tab. Signing out of the Desk does not sign out of the chat screen; it has its own sign-out.

## Reuse

Add `chat` to the profile's `projects`, name the two hosts, supply the provider's client secret, render with `tools/prepare_runtime.py` and register the stack like any other (`tools/coolify_native.py`). The proxy sends the chat host's `/_matrix`, `/_synapse/client` and `/_synapse/mas` to Synapse, the three delegated paths `/_matrix/client/*/login`, `logout` and `refresh` to MAS, and the whole `chat-auth` host to MAS (`tools/prepare_ingress.py` does this for a test site). Synapse's admin interface (`/_synapse/admin`) is not routed.

## Configuration

Settings are in `deployment/stacks/inputs.json` as `CI_CHAT_CONFIGURE_*`:

- **Names:** `CHAT_SERVER_NAME`, `CHAT_PUBLIC_URL`, `CHAT_AUTH_URL` (defaults follow the `chat` and `chat-auth` hosts).
- **Sign-in service:** `UPSTREAM_ISSUER`, `UPSTREAM_CLIENT_ID`, `UPSTREAM_CLIENT_SECRET` (required, never generated), `UPSTREAM_ID` (a fixed ULID; it is part of the redirect address), `UPSTREAM_NAME`.
- **`LOCALPART_TEMPLATE`:** how a person's chat name is made from what the sign-in service says about them. It must give a valid Matrix name (lower-case letters, digits and `._=-/+`) that never changes for that person. The default is the `chat_name` claim (owner, 27 November 2026: `firstname.initial`, with a number on a clash, made once at onboarding), because sign-in user names are mail addresses, which Matrix does not accept. A person without a chat name cannot sign in to chat.
- **`CHAT_WEB_URL`:** the chat screen's own address (default: the `chat-web` host), the one place the Desk's
  chat screen may receive a sign-in.
- **`APP_REDIRECT`:** where our phone app's chat sign-in returns: the app's own address (default
  `in.unformat.erp:/chat`), the verified https link `<chat address>phone/chat` (P147), or both, separated by a
  comma. The https link is the one to use (owner, 1 December 2026): any app on a phone can claim a private address
  and catch a sign-in, but Android hands the https link only to our app, signed with one of `APP_LINK_KEYS`. Drop
  the private address from the setting once the app uses the link. Any other https address is refused.
- **`APP_LINK_KEYS`** (test and debug keys) and **`APP_LINK_RELEASE_KEYS`** (the release key, once exchanged;
  P137): `none` (default), or SHA-256 digests of the app's signing certificates, separated by commas. With keys, the
  chat address publishes `/.well-known/assetlinks.json` naming the app (`ALERTS_APP_ID`, the one app) and those
  keys. The https return link needs them. **Once a release key is named, a private scheme in `APP_REDIRECT` is
  refused**, because our clients' consent page continues by itself (CHAT-10) and another app could claim the scheme.
  A production profile must name the https link only, no test key, and the release key (`tools/prepare_runtime.py`).
- **`CHAT_PUBLIC_URL`** must be a bare `https://<host>/`, and the same as the profile's `chat` host.
- **PKCE:** the proxy refuses a chat sign-in request that is not a GET with PKCE S256 and a 43-to-128-character
  challenge (CHAT-13); MAS itself also accepts none, `plain`, or any challenge. Production's chat route file is
  written by the same code: `python3 tools/prepare_ingress.py --profile <production profile> --output <file>
  --chat-only`, and no route file with the chat sign-in host is written without the rule.
- **`TIER`** comes from the profile (the renderer sets it); the configure service repeats the production checks.
- **A taken chat name** is never linked to another person (`on_conflict: fail`): such a sign-in fails.
- **Synapse calls nothing outside the stack's own network** while other servers are off. Only these two clients may sign people in (owner, 29 November 2026, P18): the Desk's
  chat screen (`01JDESKCHATWEB000000000000`) and the phone app (`01JAPPCHAT0000000000000000`). Other chat apps
  cannot register themselves (the proxy refuses the registration address) and the old-style login is not served.
- **`FEDERATION`:** `off` (default) or `on`; see "Other Matrix servers" above. With `on`, Synapse also answers
  the federation interface and serves `/.well-known/matrix/server`, both through port 443 and the same proxy route.
- **Secrets made by the renderer:** the two database passwords, the secret Synapse and MAS share, Synapse's macaroon and form secrets, and the secret MAS's encryption key is derived from. Do not change the last one after the first start.

The `configure` service rewrites both files at every deployment and keeps the signing key. Private ports: `CI_CHAT_SYNAPSE_HOST_PORT` (8040) and `CI_CHAT_MAS_HOST_PORT` (8050), on 127.0.0.1 only.

**For the business system** (the module that makes rooms from sites and teams; not in this module): the bot's token is `CI_CHAT_CONFIGURE_BRIDGE_AS_TOKEN` in the runtime's private inputs. It reaches Synapse inside the workspace network at `http://chat-synapse:8008` and uses only the client interface: create a room (alias `#site-…`, `#team-…` or `#notices-…`; give everyone else no right to invite, rename or change rules), invite, post, remove. A read-only room is one where writing needs a higher level than members have. Rooms use the server's default room version, in which the creator has full rights and must not be listed in the power levels.

After the `configure` service has rewritten the files, restart `synapse` and `mas` so they read them. When a client or provider is removed from the authentication service's configuration, run its `config sync --prune` once.

**Phone alerts (optional).** Put Google's service-account key for the app's Firebase project into the stack's key folder as `fcm-key.json` (`<runtime>/mounts/chat_configure_1/`, readable by root only), deploy, and start the stack with the `alerts` profile (`COMPOSE_PROFILES=alerts`). The `configure` service then writes the gateway's configuration for the app `CI_CHAT_CONFIGURE_ALERTS_APP_ID` and copies the key next to it; without a key it writes nothing and removes what was there. The app registers `http://alerts-gateway:5000/_matrix/push/v1/notify` as its push address with the format `event_id_only`, so an alert carries no name and no text. Synapse may call only this stack's own network (`CI_CHAT_CONFIGURE_NETWORK_SUBNET`, default `172.30.250.0/24`; change it where that range is taken). The stack gives the gateway its own health check, because the one built into the image calls a program the image does not contain. The gateway has no port on the host and no public route. It is the only service on the stack's `outbound` network, its way to Google; it is not on the workspace network, so a site that blocks outbound connections from that network (a test site) keeps doing so.

**Calls (P140; owner, 1 December 2026; register CHAT-11).** Voice and video calls with screen sharing, in
one-to-one chats and in rooms, through Element Call (inside Element Web) and our own call server. Off unless
the administrator turns it on:

1. Give the profile two more hosts, `chat-call` (the call server and its token service) and `chat-turn` (the
   call relay for people elsewhere, TURN over TLS on port 443).
2. In the profile's `settings`: `CI_CHAT_CONFIGURE_CALLS` = `on`; `CI_CHAT_CONFIGURE_CALL_INTERFACES` = the host's
   network interfaces people may reach the call server on, comma-separated (default `eth0,tailscale0`; the test
   VM's is `ens3,tailscale0`); `CI_CHAT_CONFIGURE_CALL_SIGNAL_ADDRESS` = the host's address on Docker's default
   bridge (`docker0`), where the proxy reaches the call server's signalling as `host.docker.internal` (default
   `172.17.0.1`; the test VM's is `10.0.0.1`). The signalling port `7880` listens only there, so it can't be
   reached from the office network or the tailnet without the proxy. The call server's key and secret are made
   by the renderer.
3. Render, deploy and start the stack with the `calls` profile (`COMPOSE_PROFILES=calls`, with `alerts` where
   alerts are on), then restart `synapse` so it reads its file.

How people reach it: on the office network or the tailnet, media goes straight to the call server (UDP `7882`,
or TCP `7881`), the best quality. From anywhere else, through the relay name on port 443 (TCP), which works
behind any firewall but adds delay and is choppier on a weak line. The call server must be reachable on those
two ports from the office network and the tailnet; nothing else of it is published except through the proxy. A
test site behind the relay host gets the relay name there (`tools/prepare_test_relay.py`): the relay host ends its
TLS and passes the stream over the tailnet to port `5349`. People switch to the tailnet when quality matters
(SOP [calls in chat](../../docs/sop/chat-calls.md)).

What changes with calls on: Synapse names the call server to apps, keeps a "has left" message waiting for an
app that vanishes, serves its OpenID check and `/.well-known/matrix/server` (the token service finds it there;
other servers stay refused). Where the server name is the company's own domain, the `links` service serves that file
on the server name's address too. Element's widgets are on (Element shows call buttons in rooms of more than two
people only then); there is still no integration manager. Only people of this server may start a call. The
company's rooms let members take part in calls; the bot adds that to older rooms at its next sync.

**For the phone app** (P146, P147; the developer's C1 to C12 on #212). The exact addresses go privately.

- Chat address (`CHAT_PUBLIC_URL`), its sign-in service (`CHAT_AUTH_URL`), and the app's client
  `01JAPPCHAT0000000000000000` (public, no secret): the same on the test site and production. Send PKCE with
  `code_challenge_method=S256` on every sign-in: the proxy refuses anything else.
- On production the sign-in returns only through the https link (no private scheme); on test the scheme works until
  the release key is named.
- Sign-in returns to `https://<chat address>/phone/chat`. The app's link filter: scheme `https`, the chat address's
  host, path `/phone/chat`, `autoVerify="true"`. Android checks `https://<chat address>/.well-known/assetlinks.json`.
  The page at that path, shown only where the app is not installed, asks the person to open the app.
- Alerts: register a pusher with `kind: http`, `app_id` = the app's ID, `pushkey` = the phone's Firebase token,
  `data: {"url": "http://alerts-gateway:5000/_matrix/push/v1/notify", "format": "event_id_only"}`. The gateway's
  address is the stack's own (Synapse calls it, never the phone). An alert carries `room_id`, `event_id` and
  `counts.unread` (rooms with unread messages); when the person reads elsewhere, an alert with the count alone follows,
  so the app can clear its badge.
- Rooms: site and team rooms come from the business system; spaces and department rooms from the admin's
  `chat_spaces` list (`erpnext_drive_integrations/chat_rooms/README.md`). Hide rooms whose address starts with
  `#notices-`: they are left over from before 29 November 2026 and are closed on the test site.
- A person without a chat name cannot sign in to chat ("No chat name assigned to this identity" from the sign-in
  service). The admin makes them before a release (`chat_names.py`, below).

**Monitoring:** add `https://<chat address>/.well-known/assetlinks.json` (status 200) to the outside HTTPS probe's
targets (`integrations/monitoring`), so a missing link proof is noticed before sign-ins fail.

**Chat names before a release** (P146, C5; owner, 1 December 2026). `chat_names.py` runs inside the sign-in service
(`ak shell`) and makes `firstname.initial` (a number on a clash) for every active person who has none, never
changing or reusing one; it prints counts only, and only writes with `CHAT_NAMES_APPLY=1`. Its list goes onto the
business system's User records with `erpnext_drive_integrations.chat_rooms.names.apply_chat_names`. The steps,
checks and what is recorded are in the SOP [Chat names for everyone before a release](../../docs/sop/chat-names.md).

Backups: both databases (`pg_dumpall` in each database container) and the volumes `synapse-data` (media and Synapse's signing key) and `mas-config` (MAS's signing key).

**Our module inside the chat screen** (owner, 29 November 2026; register CHAT-8): `web-module/` is mounted into
the Element Web image as `/modules/cloud-desk`, which the image loads as a module. It replaces Element's two left
panes by one: each space is a heading with a drop-down of its rooms, one-to-one chats are under "People"; there is
no "+", no settings screen and no prompt; the sign-in and sign-out page is plain (white in light mode) instead of Element's photo (P129). Element's own search stays (owner, 30 November 2026): a "Search" button
at the top of the pane opens Element's search window, as Ctrl+K does, and a room's message search is shown. Inside
the Desk it answers the Desk's messages: `ready` (on load, and with `signedIn: true` after sign-in), `look` (mode
and font size, as Element's own settings), `unsaved?` and `signout`. It
answers only the Desk's address (`https://erp.example.com`, filled in at render). A new Element image is pinned
only after the module was checked against it (`web-module-base.json`).

**No consent page for our own clients** (register CHAT-10): MAS 1.30 asks for consent at every sign-in and cannot
skip it, so `mas-templates/` (MAS's own page templates from the pinned image) is mounted as MAS's templates, with
one change: the consent page continues by itself for the Desk's chat screen and our phone app. A person's first
sign-in also makes their chat account without asking (`skip_confirmation`). A new MAS image is pinned only after
the templates were taken again from it (`mas-templates-base.json`).

## Tests

- `tests/test_chat_stack.py`
- `tests/test_chat_web_module.py`
- `tests/test_chat_mas_templates.py`

Run all suites offline with `python tools/run_unit_tests.py` in the matching ERP Python environment.

## Licenses

- Synapse — AGPL-3.0 — https://github.com/element-hq/synapse
- Element Web — AGPL-3.0 — https://github.com/element-hq/element-web (with Element Call inside, AGPL-3.0)
- LiveKit server — Apache-2.0 — https://github.com/livekit/livekit
- lk-jwt-service — AGPL-3.0 — https://github.com/element-hq/lk-jwt-service
- Matrix Authentication Service — AGPL-3.0 — https://github.com/element-hq/matrix-authentication-service
  (its page templates are copied into `mas-templates/` with their headers; one page changed, see CHAT-10)

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
