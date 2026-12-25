# The Admin board

**State:** built on branch `p196/admin-devices` (P196), not yet merged or deployed. Read only.

## 1. What it is for, and who uses it

The Admin board is the first page an administrator opens: a gear in the Desk's application menu. It gathers what
the administrator would otherwise look for in several places, and links to the page that owns each change.

Since P369 step 1 (owner, 22 and 23 December 2026) Admin has tabs: **Admin** (this board), **Alerts**, **Devices** and
**Thin clients** (sections Thin clients, Sessions, LocalSend transfers), each shown only to those its page lets in;
Admin opens on the first one the person may open, and the icon shows when they may open at least one. Badges: the
icon and the Alerts tab show the open alerts this person has not seen yet, the Thin clients tab the thin clients
waiting; 0 or unknown: none; over 99: "99+". The screens and the rules are in
[the Desk's guide](desk-portal.md), "The Desk's tab row for every application".

- **An administrator** (the alert inbox's admin role): opens it, reads the state, follows a link to act.
- **The operator:** wires each new check into the alert inbox so it appears on the board. Nobody edits the board.
- **Everyone else:** never sees the gear, and the page refuses them.

## 2. Setting it up from scratch

1. The admin alert inbox is on (`cloud_features.admin_alerts` not false) and its role is set (`cloud_alerts.role`,
   default System Manager).
2. Optional: the tool links the board shows are `cloud_alerts.links` (label, address, note).
3. Optional: the device totals need the private network's settings (see `private-network.md`).
4. Sign in as an administrator, open the Desk menu and choose Admin.

## 3. The workflow

Open Admin. Read the three tiles (critical, warning, info). If anything is open, read the newest ones and follow
"Where to act". The table "What reports here" shows each source and whether it is all passing; a source that is
missing has not reported to the inbox. For devices, follow "Devices". For the full inbox, follow "Alerts".

## 4. The rules (logic)

- **Read only** (owner, 7 December 2026, "all" of the Devices actions kept on the Devices page): the board changes
  nothing. Changes keep the strong sign-in of the page that makes them.
- **Only what already reports** (owner, 7 December 2026): a row exists only for a source that reports to the alert
  inbox. A check that is not wired is not on the board; it is added by wiring it, not by editing the board.
- **Administrators only:** the gear and the page need the alert inbox's admin role, checked on every call.
- **A control server that does not answer does not stop the board:** the device block says so and the rest shows.

## 4a. The admin console (`/admin-console`)

The Admin board links to it. It is read only as well, and made for a desk: search with `/`, arrows, Enter and Esc.

| View | What it shows | Who gets it |
|:--|:--|:--|
| Home | what waits for you (counts and times, never a name), and all admin jobs in eight groups with where each is done | the people of the Admin board |
| Settings | every setting, what a new value would touch, now and after; a security setting has a lock | an admin on a computer sign-in, as `/admin-computer` |
| People | names, roles, access on or off | the same |
| History | who changed what, when and why, and which records keep no history | the same |
| Support | the alerts, and what is not ready yet | the people of the Admin board |

- **Nothing is saved here.** "Change it with your key phone" and "Change back" open `/admin-computer` with the form filled in;
  the reason is typed there, and only the key phone saves ([admin work on a computer](../sop/admin-on-a-computer.md)).
- **"Could not be read"** means exactly that; it is never shown as nothing waiting. "Read it again" asks once more. A list that is
  not set up here, or not for this person, is not shown.
- **A job "on your key phone"** has no link, because the computer cannot do it.
- When the alert inbox is switched off, the page is closed for everybody and says so.

## 5. In the code

- `erpnext_drive_integrations/admin_board/rules.py`: counts, sources, newest open, device totals, shortcuts.
- `erpnext_drive_integrations/admin_board/api.py`: `allowed`, `collect`, and the call `board`; `refusal`.
- The console: `admin_board/console.py` (what waits, the job list), `jobs.py` (the eight groups), `console_settings.py`,
  `console_history.py`, `setting_facts.py` (topic and "when it counts" of each setting), `public/admin_console/` (the views).
- `erpnext_drive_integrations/admin_board/desk.py`: the menu entry and its tabs (`tabs`, `sections`, P369);
  `api.badges` (GET): the numbers on the icon and the tabs. `www/admin_board.py` and `www/admin-board.html`: the page (Frappe finds a page's Python file under the same name with underscores).
- Settings: none of its own (see the module README).

## 6. SOPs and related guides

- `admin-alerts.md`: the inbox and the tool links. `private-network.md`: the devices and the Devices page.
- `operations-monitoring-and-alerts.md`: how checks report to the inbox.
