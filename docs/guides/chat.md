# Chat

**Planned change (owner, 4 December 2026):** files, photos and videos shared in chat are stored only in Drive, with a link in chat (P181); see [files and links](files-and-links.md).

> **Planned change (owner, 3 December 2026, P178, not built):** departments that deal with outsiders get a second, outside room. See [Outside communication](outside-communication.md).

## 1. What it is for, and who uses it

The company's own chat is a **Matrix** server: Synapse, with the Matrix Authentication Service (MAS) signing in
through the sign-in service. People use it in the phone app and in the Desk's chat screen (Element Web with our
module). The ERP's bot `@erp` keeps the spaces and rooms in step with the sites and departments.

| Role | Sees |
|:--|:--|
| Everyone with a login and a chat name | their own place: the field sites they are an enabled member of, or the head-office space; whoever is on the office's own field site keeps the head-office space beside a project's; their department's room; every room marked "everyone" |
| Top management | until the owner switches `areas_by_top_person` on: every room of every space; from then on only their own place and what its top person lets them into |
| Somebody let in by a top person | the rooms of that department or project, or that one group ([how](team-tasks-and-inbox.md)) |
| A space's members | nothing by that alone: only the bot's invitation opens a room, except one marked "everyone". A closed room is not listed in the space |
| HR Head | decides who is in the groups: rooms of no project and no single department, and closed rooms; is in none of them without the owner's yes |
| Department head | their departments' rooms in every space |
| Project manager | every room of their projects' spaces |
| Supervisor, engineer, team member | their own place only |
| A designation without a login | nothing |
| Admin | the chat stack, the bot, the space list, the federation switch |

## 2. Setting it up from scratch

1. **Choose the server name before the first start:** `chat.<domain>`. It is part of every address and can never be
   changed.
2. In the sign-in service, create an OAuth2/OpenID provider for MAS: a confidential client, redirect
   `https://<chat-auth host>/upstream/callback/<UPSTREAM_ID>`, scopes `openid profile email chat`. The `chat` scope
   returns the person's `chat_name` (the mapping in `deployment/scope-mappings.example.json`): a signed-in person
   without one is refused; the anonymous evaluation the sign-in service makes for its discovery address gives no
   claim, so it logs no error (owner, 18 December 2026).
3. Add `chat` to the profile's `projects` and name the hosts `chat` and `chat-auth` (and `chat-web` for the Desk's
   screen; never the server's own name). Supply the provider's client secret. Render with
   `tools/prepare_runtime.py` and register the stack.
4. The proxy sends the chat host's `/_matrix`, `/_synapse/client` and `/_synapse/mas` to Synapse, and the login,
   logout and refresh paths and the whole `chat-auth` host to MAS. `/_synapse/admin` is not routed, and client
   registration is refused. On the test site the route builder makes these routes; on production they are the
   route file `deployment/production/chat.traefik.yaml` (rendered with the production domain), and a test keeps the
   two the same. The profile puts Synapse, MAS and the chat screen on the proxy's network under the aliases
   `chat-synapse`, `chat-mas` and `chat-web` (`extra_networks`).
5. **Chat names:** every person needs a chat name (`firstname.initial`, a number on a clash), made once at
   onboarding and held by the sign-in service. In the ERP, the User field **Chat name** carries the same value and
   can't be changed once set.
6. **ERP side** (site config, private): `chat_rooms` with `url` (Synapse inside the private network),
   `server_name` and `token` (the stack's bot token). Optionally `chat_spaces`, the company's list of spaces and
   rooms. Run `bench migrate`.
   **A new project: link the project to the site first**, on the Field Site, and only then enter people. A site without a project counts as the office's
   own, unless a project's space names it, so its people would land in the head-office space.
7. **Desk menu:** set `cloud_chat_web_url` to the chat screen's address (`https://<host>/`; the slash at the end
   may be left out, the Desk adds it), so a "Chat" entry opens it.
   **Phone app's return address (P147):** `CI_CHAT_CONFIGURE_APP_REDIRECT` is `https://<ERP host>/chat-signed-in` (the
   default once the renderer puts in the ERP host). The chat sign-in service lists it for the app's client and compares
   it exactly; the app build uses the same address. The app walks the sign-in itself and reads this return inside the
   app (P392), so chat needs no `/.well-known/assetlinks.json`.
   Before a release, check the private profile: an explicit `CI_CHAT_CONFIGURE_APP_REDIRECT` must be removed or be
   exactly that address, because any other value (an old private scheme) stops the chat deploy.
8. **Phone alerts (optional):** place Google's service-account key as `fcm-key.json` in the stack's root-only key
   folder and start with `COMPOSE_PROFILES=alerts`.
9. **Backups:** both PostgreSQL databases and the volumes `synapse-data` and `mas-config`.
10. **Check at the end:**
    - a person with a chat name signs in from the Desk's screen with no consent page;
    - within the hour they are in their space and rooms;
    - an attempt to encrypt a room is refused;
    - another Matrix app cannot sign in;
    - on a test phone the app signs in to chat without opening a browser (P392);
      `https://<ERP host>/chat-signed-in?code=x` in a browser shows "Open the app" and drops `code` from the address bar.

## 3. The workflow

1. **First sign-in** makes the person's chat account; there are no passwords and no registration.
2. **Rooms follow the business:** after every saved change of a Field Site or of a chat name, and once an hour for
   everything, the bot:
   - makes the spaces and rooms;
   - invites the right people, and invitations from this server are accepted automatically;
   - removes those whose place ended.

   One person's rooms follow at once when they are let in or taken out, locked, switched off or leave. The lock never waits for the chat
   server: what it did not do is tried again every five minutes.
3. People talk in their department's room. **Each conversation is a thread.** A thread is archived 72 hours after
   its last message and comes back on a new reply (the phone app does this).
4. **Incidents** are posted in the department's room concerned; there is no incidents room or button.
5. **A manager can make a task from a message** (see [team-tasks-and-inbox.md](team-tasks-and-inbox.md)).
6. **Notices are not in chat:** they are in the Inbox.
   **An office person joins a project:** HR or the admin enters them on the project's field site. They get the site's room and their own department's
   room in that project's space, and keep their rooms in the head-office space when they are also a member of the office's own field site.
   **Tabs under Chat in the Desk:** everybody begins with a tab for each project (and the office). Somebody with exactly one project is asked once
   whether they want rooms as tabs. The choice, the picked rooms and their order are the same on every computer. The
   Desk's side and the messages: [the Desk](desk-portal.md).
7. **A file sent in chat is kept in Drive** (owner, 4 December 2026, P181; server side built 5 December 2026,
   the computer's chat screen 29 December 2026; not yet on the test site): the message keeps a link, and only the people in the room open the file. See
   [Files and links](files-and-links.md).

**Exceptions:**
- **No chat name:** the person can't sign in to chat and is left out of rooms, counted, never guessed.
- **Never signed in to chat yet:** added by the hourly run after their first sign-in.
- **An office person on no field site at all, then entered on a project,** leaves the head-office rooms: nothing in the records says that they
  belong to the office. **Known limit** until HR's placing of people exists (P407). Until then: enter office people on the office's own field site first.
- **A disabled site** keeps its rooms with nobody in them; **a disabled person** leaves their rooms.
- **A space or room taken out of the list** is not deleted. **A wrong list** is refused as a whole and logged
  ("Chat spaces not updated").
- **A room taken off the server's list, or one the bot may not change:** no run visits it, so it keeps its people, its join rule and its place in the
  space. The administrators' alert inbox names them ("Chat room not updated") until it is settled. A group stands there only as "a group", and a room
  nobody wrote down as "a room in" its space.
- **The chat server is down:** saves in the ERP never stop. The failure is logged ("Chat room not updated") and
  retried at the next run.

## 4. The rules

- **Matrix is the internal chat, built into the phone app; Raven leaves ERPNext** (owner, 27 November 2026;
  decision "Raven leaves ERPNext", P108, P73). Why: an open standard, independent of the ERP's uptime, with a
  maintained Android library. Tuwunel and continuwuity are on record as lighter servers.
- **The server name is `chat.<domain>`, permanent** (owner, 27 November 2026; decision "The chat stack", P73).
- **Sign-in only through the sign-in service.** People cannot change the name or mail address from it.
- **Only our two clients may sign in:** the Desk's chat screen and the phone app (owner, 29 November 2026, P18;
  register CHAT-9).
- **The phone app walks its chat sign-in itself** (owner, 24 December 2026, on #225; P392): no browser opens, and the
  app reads the return inside its own sign-in and never opens it. Before, the browser handed the return to the app
  through a verified link; the app has no such link for chat or mail any more.
- **The return address stays an https address on the ERP's host** (owner, 6 December 2026, C2 on #225; P147; register
  CHAT-9): `https://<ERP host>/chat-signed-in`, registered for the app's client at the chat sign-in service, as mail's
  (`/mail-signed-in`, P148) is at the sign-in service. Why: any app on a phone can claim a private scheme and catch the
  sign-in. It replaced the private scheme (`in.unformat.erp:/chat`), which the configuration now refuses: the app had
  not shipped chat, so no phone in use depends on it. Opened in a browser, the address shows a static "Open the app"
  page, needs no sign-in and is not written to the ERP's access log.
- **No consent page for our two clients** (29 November 2026; register CHAT-10).
- **No room is ever encrypted**, enforced by the server, so the company can keep, search and export every message
  (owner, 29 November 2026; decision "Chat: spaces and department rooms, no encryption", register CHAT-2).
- **Staff are told that company chat is not private:** one line when chat first opens (owner, 29 November 2026;
  decision "The phone app has five places").
- **Other Matrix servers: an admin switch, off** (owner, 29 November 2026; `CI_CHAT_CONFIGURE_FEDERATION`).
  Company rooms stay on our server either way.
- **The ERP acts through a bot that invites and holds no admin token** (27 November 2026; decision "Chat: the
  business system acts through a bot", register CHAT-4).
- **Spaces per office or site, rooms per department, conversations as threads** (owner, 29 November 2026; decision
  "Chat: spaces and department rooms"). Rooms follow the sites, and the ERP stores nothing about them.
  The earlier rooms are still made in the code next to the spaces (decision "Chat rooms follow the sites", 27
  November 2026): **a site room** `#site-<site>` (every enabled member) and **a team room**
  `#team-<site>-<supervisor's chat name>` (the supervisor, their engineer and the site's approvers).
  **Decided on 1 December 2026 (owner, P159):** each site keeps its site room and one room per team (a
  supervisor's, or an engineer's who leads a team), and gets **one room per department**; all follow the approved
  teams. ~~The team room's rule will need a decision~~ (open until 1 December 2026).
- **No personal Notices room; notices are in the Inbox** (owner, 29 November 2026; decision "No personal Notices
  room in chat", P73, P108, P121). ~~A read-only Notices room per person~~ (27 November 2026). Rooms made earlier
  were left as they are.
- **Tabs under Chat** (owner, 28 December 2026, P369): a tab for each project from the start; only somebody with exactly one project is asked whether
  they want rooms as tabs; the choice is kept for the person on the server, never in the browser. Head-office people have a tab for each project they
  are let into, and the office. The office is not counted as a project, nor is a space somebody is in only for a room marked "everyone".
  One chat page runs, whatever the number of tabs: a tab names what it shows.
- **An office person entered on a project keeps the office** (owner, 28 December 2026). The office's own field site is one of no project and in no
  other space. ~~Whoever was on any field site was out of the head-office space~~ (29 November 2026). Without the project there is still no access to it.
- **A site's own room is listed in the space of its project** (owner, 28 December 2026), so it stands with the project's other rooms. Being listed lets
  nobody in. When the site moves to another space, the old one no longer lists its room. The team rooms and the site's department rooms stay under "Other rooms".
- **Cameras stay separate from chat** (owner, 29 November 2026, P87).
- **Chat files only in Drive; only the people in the room open them** (owner, 4 December 2026; decision "A file
  sent in chat is kept in Drive", P181; register CHAT-13, DRIVE-7c). ~~Photos sent in chat are kept by the chat
  server~~ (29 November 2026). Not built yet: the chat server refusing a direct upload from another client.
- **A chat screen for browsers: Element Web, under its own name, from the Desk menu** (owner, 28 November 2026;
  CHAT-7). The layout is one left pane with a drop-down per space (owner, 29 November 2026; CHAT-8). The sign-in
  page is plain (owner, 30 November 2026, P129). After a sign-out, chat signs in again by itself (owner,
  1 December 2026, P139).
- **Chat alerts: the gateway runs inside the chat stack, optional and private; alerts carry only an event ID**
  (owner, 27 and 28 November 2026; CHAT-8).
- **Calls: an admin switch, off; on our own call server** (owner, 1 December 2026, P140; register CHAT-11;
  `CI_CHAT_CONFIGURE_CALLS`). Voice and video with screen sharing, in one-to-one chats and rooms, through Element
  Call. ~~Over the tailnet or the office network when quality matters, through the relay on port 443 from anywhere~~
  (1 December 2026; replaced below).
- **An incoming call is seen on the Chat page** (owner, 31 December 2026, P140; register CHAT-8). Element's own window says "Incoming voice call" or
  "Incoming video call" with the caller's name, or "Group call started" with the room's name; the buttons are Join and Decline. "Join with video" is off until the person
  switches it on; after Join in this window the microphone is on and the camera off. While the person is in another call Join is grey. The window is at most 360 pixels wide; a longer name ends in "…". Join opens the call in its room, also when another room is open. No technical address and no other pop-up is shown. ~~All of Element's pop-ups hidden~~
  (29 November 2026: a computer rang with nothing to press). Code: `integrations/chat/web-module/index.js`.
- **A call is seen in every application of the Desk** (owner, 31 December 2026, P140), in the browser, on a thin client and in the Windows client: "Ravi is calling." with Join and
  Decline, or "Call started in Accounts." with Join and ×. Between two people the box names the person who calls. Join opens Chat in the call's room, with the microphone on and the camera off; the other work stays as it is. It goes when the call is
  answered, here or on another device, or is over. What Chat does not ring for, the Desk does not show. While Chat is in front only Element's window is shown. After the page is loaded again the message comes back
  if the call still rings; once the person has joined another call, it does not come back any more. Chat is laid out unseen while it is hidden: in a frame without a size Element took the browser for too old and did not start, so before 31 December 2026 neither the
  number of unread messages nor a call came before Chat was opened once after each load of the Desk. Limits: Chat must have signed in once since the sign-in; a browser plays the ring only after one click in the page; a locked Windows PC shows nothing until it is unlocked.
  Guides: [the Desk](desk-portal.md), [the Windows client](desktop-client.md).
- **Calls only over the private network** (owner, 25 December 2026, P140; register CHAT-11; SOP
  [calls in chat](../sop/chat-calls.md)). No relay and no public port: the call server's media port is on the server's private
  network address only, and its health check fails when it listens anywhere else. A device without the private network gets
  no sound and no picture. Thin clients and Windows clients reach that one port on `tag:erp`. ~~The call relay reaches the
  call server's own named address and nothing else~~ (the same day; the relay is gone).
- **Calls with people on other Matrix servers: No or Yes, default No** (owner, 25 December 2026, P140). Under it: "Yes opens the
  call server to the internet." The admin chooses in the business system; that records the choice, and the operator deploys it
  on the chat server, because the business system cannot change that server. Company rooms stay closed to outside people
  either way.
- **A call contacts no outside server** (P140, 25 December 2026; register CHAT-11). Apps get no public STUN server, and the call
  server asks none itself.
- **A call only for the room's members** (owner's "go", 22 December 2026, P140; register CHAT-11; decision "Calls
  only for the room's members"). The token service gives a person a ticket into a call only when they are joined to
  the call's room, on every way it is asked; otherwise it answers 403 `M_FORBIDDEN`, without saying whether the room
  exists. Why: before, any person of our chat server who knew a room's ID could join a call in a room they were not
  in. ~~Only people of this server may start a call; anyone of this server may join a call that exists~~ (1 December
  2026, lk-jwt-service 0.10.0 without an application service).

- **Chat has no administrator** and no route to Synapse's admin interface; `tests/test_content_privacy_setup.py` fails when one appears. A changed chat name is told to
  the owner ([content privacy](content-privacy.md)).

- **Ctrl+Shift+U** opens the file window of the paperclip (P198, 29 December 2026): only in an open room where the person may write. Our module does it;
  the chat screen names the key but does nothing.

## 5. In the code

| Part | Where |
|:--|:--|
| The stack and its one-time `configure` service | `deployment/stacks/chat.compose.json`, `integrations/chat/configure.py` |
| Desk chat screen config and module | `integrations/chat/element-config.json`, `integrations/chat/web-module/` |
| MAS page templates (consent) | `integrations/chat/mas-templates/` |
| Rooms and spaces | `erpnext_drive_integrations/chat_rooms/` (`rules.py`, `matrix.py`, `sync.py`, hourly `sync_all`) |
| Tests | `tests/test_chat_stack.py`, `test_chat_web_module.py`, `test_chat_mas_templates.py`, `test_chat_rooms.py` |
| Calls: the call server, its token service and its registration with Synapse | `call`, `call-auth` in `deployment/stacks/chat.compose.json`; `call_server`, `call_start`, `call_check`, `call_auth`, `write_calls` in `integrations/chat/configure.py`; the operator's check `integrations/chat/check_calls.py`; `integrations/chat/call-test/`; `tests/test_chat_stack.py` (`Calls`) |
| The tabs in the chat page | `web-module/index.js`: the Desk's `tabs?` and `tab`, the page's answer `tabs`; `PEOPLE_IN_PROJECTS` says whether "People" and "Other rooms" stand in a project's tab |
| What a person chose for the tabs | `chat_rooms/desk_tabs.py`: `get`, `save_chat`; refused: `CHAT_TABS_FIELD` (a field it does not know), `CHAT_TABS_VIEW` (not `projects` or `rooms`), `CHAT_TABS_ROOMS` (not a list of different room addresses), `CHAT_TABS_MANY` (more than 50), `CHAT_TABS_ANSWERED` (not yes or no) |
| The tabs in the real Element, before a new version is pinned | `integrations/chat/tabs-test/trial.py` |
| Files sent in chat (the room check, the room's folder) | `erpnext_drive_integrations/file_links/inside.py`, `inside_rules.py`; the bot's `membership` and `alias` in `chat_rooms/matrix.py`; `tests/test_chat_files.py` |
| Upstream register | CHAT-1 to CHAT-17 |

**Settings:**

| Setting | Default | Who |
|:--|:--|:--|
| `CI_CHAT_CONFIGURE_FEDERATION` | `off` | admin (deployment setting) |
| `CI_CHAT_CONFIGURE_DIRECT_FILES` | `on`; `off` refuses files uploaded to the chat server itself, pictures of people and rooms excepted (P181) | operator (deployment setting) |
| `deployment/production/chat-desk-only.traefik.yaml` (production's proxy) | not installed: off. Installed: a visit to Chat's own address opens the Desk (P112). On a site from the test builder the profile key `apps_only_inside_desk`, on | operator |
| `LOCALPART_TEMPLATE` | the `chat_name` claim | deployment |
| `APP_REDIRECT` | `https://<ERP host>/chat-signed-in`; only that path on an https host is accepted | deployment |
| `cloud_native_app.fingerprints` (ERP site config) | none: `assetlinks.json` answers 404 and the app's invitation link opens in a browser; the chat sign-in does not use it (P392) | deployment, private ([native-app-link.md](../sop/native-app-link.md)) |
| `CI_CHAT_CONFIGURE_NETWORK_SUBNET` | `172.30.250.0/24` | deployment, where that range is taken |
| `CI_CHAT_CONFIGURE_CALLS` | `off` (`on` or `off`) | admin (deployment setting) |
| `chat_calls_outside` ("Calls with people on other Matrix servers") | `no` (`yes` or `no`) | admin, on the settings page; takes effect when the operator has deployed it |
| `CI_CHAT_CONFIGURE_CALL_PUBLIC_ADDRESS` | empty: calls only over the private network. For Yes above: the server's own single public IPv4 address; needs `FEDERATION` and `CALLS` on | operator (deployment setting, private profile) |
| `CI_CHAT_CONFIGURE_CALL_AS_TOKEN`, `CI_CHAT_CONFIGURE_CALL_HS_TOKEN` | made by the renderer (at least 32 characters, different from each other and from the bot's); only used with calls on | deployment secret, never typed |
| `chat_rooms` (`url`, `server_name`, `token`) | none: the module does nothing without them | admin, site config |
| `chat_spaces` | none; a room may be `closed` (default no; counts once `areas_by_top_person` is on): only whom the HR Head lets in | admin, site config (private list) |
| Picked rooms as tabs | 50 for each person | fixed in code |
| "Exactly one project" is worked out again | after 15 minutes; after 2 when the chat server did not answer | fixed in code |
| Trying again for one person | every 5 minutes, for 24 hours | fixed in code |
| `cloud_chat_web_url` | none: no Desk entry; `https://` and a host name, with or without the `/` at the end (anything else: no entry) | admin, site config |
| `cloud_features.chat_rooms` | on | admin |
| Thread archive | 72 hours after the last message | the phone app |

## 6. SOPs and related guides

- SOPs: [chat-spaces-and-rooms.md](../sop/chat-spaces-and-rooms.md) (the list of spaces and rooms; what the bot
  keeps), [phone-alert-key.md](../sop/phone-alert-key.md) (the alert gateway's key),
  [native-app-link.md](../sop/native-app-link.md) (the app's key fingerprints for its links),
  [chat-calls.md](../sop/chat-calls.md) (calls: only over the private network), the chat names SOP
  (`chat-names.md`, with P146), [invite-a-user.md](../sop/invite-a-user.md) (chat name at onboarding),
  [leaver-offboarding.md](../sop/leaver-offboarding.md) (deactivate the sign-in account, never delete it).
- Guides: [team-tasks-and-inbox.md](team-tasks-and-inbox.md), [notifications-and-phone-alerts.md](notifications-and-phone-alerts.md).
- Work items: P18, P73, P108, P129, P139, P140, P146, P147.

## The chat library in the phone app (owner, 6 December 2026)

Each conversation is a thread in the department rooms; a one-to-one chat keeps a plain timeline (owner, 6 December
2026, CF-4). The app's ERP and mail connections trust the same roots as chat (CH3-ERP).

`matrix-rust-sdk` through its Kotlin bindings, at 0.19.0 or later (the developer moves up once a release is 14 days
old); about 50 MB, 64-bit ARM phones first; the phone's normal trust store for the chat server, no certificate
pinning (a risk the owner accepted in writing, see the decision log of 6 December 2026); the library's device keys
are uploaded although no room is encrypted (accepted).

