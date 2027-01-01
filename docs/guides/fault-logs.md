# Fault reports from thin clients and Windows clients

When something goes wrong on one of our PCs, the PC tells the ERP by itself. The ERP groups the same fault, and the administrators find one
entry for each in their alerts (P198). The person at the PC sees nothing new. No outside service and no AI service has a part in it.
Written with AI assistance (Claude).

**State:** built on 28 December 2026, not on any site. The words on the administrators' screens are not agreed with the owner yet.

## 1. Workflow

1. **A fault.** The screen, the Desk or a program hangs or ends by itself, a PC or a sign-in does not start, an update does not work, or the network drops
   again and again (5 times in 30 minutes).
2. **The PC reports it at once**, from its own program and not through the page, so a page that hangs changes nothing. Without a network the report stays on
   the PC and goes later.
3. **The ERP groups it** by kind, part and version, for thin clients and Windows clients apart.
4. **The administrators** see one numbered problem in the Inbox and on `/admin-alerts`: "Problem THIN-5: Screen froze on 3 thin clients", with the first and
   the last time, the version, and what happened just before when it is the same each time. **Take it** and **Solved** work as for
   [every numbered problem](admin-alerts.md#4-numbered-problems). **Show log** opens the reports.
5. **A mail at once** goes out only for a serious one. All others are in the daily summary.
6. **The logs are deleted** after 30 days (setting). The problem stays. The report's number, kind, PC and time stay 400 days, so the same report sent once more is not a
   new fault.

## 2. Logic

| Rule | Who and when |
|:--|:--|
| Logs go by themselves when something unusual happens, are analysed, and go to the administrators for review | owner, 28 December 2026: "build a feature for tc and wc to send logs automatically when something unusual happens. also build a mechanism they're analyzed and sent for admin review" |
| A PC sends **codes**, never a line of its own log: "a second document was opened", with the seconds before the fault. A code the ERP does not know is kept as "something else" | design, 28 December 2026: what is not in the form cannot leak |
| The only text is up to 40 **technical lines** from the kernel's drivers, the window system and the browser engine's own process and graphics files. Only whole sentences from a fixed list (`tech.py`) go: free in them are numbers and the names of drivers, plugs, disks and our own programs. Everything else is left out, on the PC and again in the ERP. The log page marks them "Written by the PC" | design, 28 December 2026, after the review of the same day |
| Never sent: passwords, passkeys, tokens, keys, what was typed, names of files, titles, websites, addresses, page contents, faces, places, or who was signed in | the same, and the standing list of what a phone never sends |
| Left out as sources, because they can hold titles or addresses: a page's console, the engine's network and history files, the kernel's audit and firewall lines, product and serial lines of USB things, the network manager, sound and print services, Windows' application log | design, 28 December 2026 |
| From Personal on a thin client: only that it hung. The ERP takes no other kind from there, and no time since the start. From any other report it drops everything up to the end of a Personal session, and the two codes that say there was one | the brief for this work, 28 December 2026; the ERP's own check: review of the same day |
| Only a PC we know may send: with the key of its approval while that lasts, or a thin client with a session's ticket. A ticket counts only when the session was opened with the thin client's own proof, or when a thin client of that name is approved; it brings no technical lines, and the person's reports are counted together whatever thin client they name. The key works before anybody signs in. A PC that was never approved sends nothing | design, 28 December 2026; the ticket: review of the same day |
| Serious faults have an allowance of their own, go first and are dropped last. A website that hangs has a small one | review of 28 December 2026 |
| When a limit is reached, the administrators get one problem that says so | review of 28 December 2026 |
| Nobody can delete a report on a screen | review of 28 December 2026 |
| Every refused sender gets the same answer, and no answer holds anything of a report | design, 28 December 2026 |
| Serious: a frozen screen, a program that ended, no start or no sign-in on 3 PCs within an hour; a failed update on 3 PCs within a day; or one PC whose screen freezes 3 times in a day | design, 28 December 2026; both numbers are settings |
| After "Solved" the same fault gets a new number that names the earlier one | as for every numbered problem |

## 3. What a report holds

`POST /api/method/erpnext_drive_integrations.fault_logs.api.report`, JSON, at most 80 KB, without a sign-in:

| Field | What |
|:--|:--|
| `report` | the report as one JSON text, at most 32 KB, see below |
| `signature` | 128 hex digits: the approval's key over three lines joined by a line feed: `pc-fault-v1`, the ERP's origin (`https://...`), the SHA-256 of `report` in hex |
| `key` | thin client only: its public key, 64 hex digits |
| `ticket` | thin client only, instead of `key` and `signature`: its session's ticket |

Inside `report`; a field that is not listed refuses it:

| Field | Form |
|:--|:--|
| `v` | 1 |
| `id` | 32 hex digits, new for each report; the same one again is answered `ok` and kept once |
| `client` | `thin` or `windows` |
| `name` | thin: its name. Windows: any word; the ERP takes the name it knows |
| `machine_key` | Windows only: 32 hex digits |
| `version` | up to 40 of `A-Z a-z 0-9 . _ -` |
| `at`, `now` | when it happened and when it is sent, `2026-12-28T15:07:00Z`, by the PC's clock. Only the difference counts, so a wrong clock does no harm |
| `kind` | `screen_frozen`, `page_hung`, `page_crashed`, `program_crashed`, `graphics_crashed`, `helper_crashed`, `out_of_memory`, `start_failed`, `sign_in_failed`, `update_failed`, `network_drops`, `box_waits` |
| `part` | `screen`, `desk`, `editor`, `drive`, `mail`, `chat`, `documents`, `browser`, `rights`, `sign_in`, `start`, `update`, `network`, `node`, `graphics`, `program`, `unknown` |
| `mode` | `work`, `personal`, `none` |
| `again` | how often the same came once more without a report of its own, 0 to 9999 |
| `up_s` | seconds since the program started; `mode` `personal`: 0 |
| `mem` | optional: `total_mb`, `free_mb`, `app_mb` |
| `log` | optional, up to 200 of `{s, e, n}`: seconds before the fault (0 to 600), the code (`fault_logs/events.json`), and a number where one belongs to it. `personal_started` and `personal_ended` say what the ERP must drop; the PC leaves that out itself |
| `tech` | optional, up to 40 of `{s, f, t}`: seconds before, the source (`kernel`, `window`, `graphics`, `browser`), the line, up to 200 characters, as `tech.clean` gives it. Not with a `ticket` |

| Answer | What the PC does |
|:--|:--|
| 200 `{ok: true}` | deletes its copy |
| 400 `bad_request`, `too_big`, `too_old` (more than 7 days) | deletes it |
| 403 `not_known` | keeps it; tries again after an hour and when it is approved or signed in |
| 404 `off` | deletes it |
| 429 `too_many` | keeps this one for an hour and goes on with the next |
| 503 `not_available`, any other answer, no network | keeps it; tries after 1, 5 and 15 minutes, then each hour |

**Limits**, for each class by itself (`ALLOWED` in `rules.py`), of one PC. Reports with a ticket never use these: they have the same limits of their own, for each person, for the
tickets of each PC and for all tickets together:

| Class | Reports an hour | A day | New problems a day | From all PCs of one kind of client |
|:--|:--|:--|:--|:--|
| Serious: `screen_frozen`, `program_crashed`, `start_failed`, `sign_in_failed`, `update_failed` | 6 | 30 | 5 | 20 |
| A website's page: any other kind with part `browser` | 2 | 6 | 2 | 5 |
| Everything else | 6 | 30 | 5 | 20 |

What comes on top waits on the PC, while an open problem goes on counting; a refused new problem uses up nothing. The administrators then get one problem, "Too many reports from thin clients". A mail goes out once for each
problem. The PC keeps to the same hours and days, sends the same kind and part once in 10 minutes, keeps 20 for 7 days, sends the serious ones first and drops them last. A fault
of the reporting itself is never reported. 120 calls a minute for each address.

**A thin client that refused to start** (31 December 2026) reports it at its next good start: kind `start_failed`, part `start`, and one code in `log`:
`refused_start_line` (the start asked for a system from elsewhere) or `refused_check` (neither version on the stick passed its check). One such report a
start. No other word of the note on the stick is sent.

**A thin client whose screen program does not end** when the lock ends the session (after the lock's time, a sign-out elsewhere, or a lock window that fails), even when stopped by force, starts the PC again after `lock.stuck_restart_seconds` (300; 60 to 3600)
and reports it after that start: kind `screen_frozen`, part `screen`, with `kiosk_not_ended` at second 0 of `log`. It is always a report of its own. Without a data
part on the stick it is lost. The same with `kiosk_not_started`, when the screen program does not start again after a session ended. (Owner, 1 January 2027.)


## 4. Code

- `erpnext_drive_integrations/fault_logs/`: `rules.py` (the form, what happened before), `tech.py` (technical lines; the thin client carries the same file),
  `events.json` (the codes and their words), `service.py` (who sent it, the store, the problem's text, the deletion), `api.py` (the one call), **`words.py` (every
  word an administrator reads)**, the record **PC Fault Report** (System Manager reads).
- `admin_alerts/problems.py`, `raise_fault`: the number, the count and the one mail.
- `www/pc_faults.*`: the page behind "Show log", `/pc-faults?problem=THIN-5`, for administrators.
- Windows client: `integrations/desktop-client/app/src/faults.js`; its node signs (`renewal.go`, `fault`): only the text of section 3, only for its own site, only
  when its own app asks. The main process asks each page in front every 5 seconds whether it answers; 15 seconds without an answer is a hang
  (`Hangs`). It also sees when the process of a frame, such as the editor's, has ended. Drive, Mail and Documents are named "The Desk" there: their frames have no mark of their own.
  While an editor is open, a hang of another app in the same process is named as the editor: they cannot be told apart. The engine's own notice does not come for these pages, because its developer interface is attached to them (`files.js`). A new line in the client's log needs a row in `CODES` to be told apart; until then it is "something else".
- Thin client: `integrations/thinclient/rootfs/usr/local/sbin/thinclient-faults` (root) with `lib/thinclient/tcfaults.py`, and this
  `tech.py` carried unchanged as `tctech.py`. It reads the journal of each start (the kernel, systemd and the browsers' own lines), asks
  sway and the Desk's beat, and keeps the reports on the stick's data partition; the consent extension asks the page in front every 5
  seconds whether it answers. Signed with the start's session key, or with the Work session's ticket. Its kinds and parts, and what it
  does not cover: [thin clients](thin-clients.md), "Fault reports to the ERP, the thin client's part".
  - A refused start (section 3): `thinclient-stick good` reads the note the start-up image left on the stick and gives only its code word (an exact
    match) and its time to `thinclient-faults` (root only, on its socket), which queues the report, writes and syncs the queue, and only then lets
    the note be deleted ([thin clients](thin-clients.md), "A refused start").
  - A kiosk that did not end (section 3): `thinclient-lock` says `stuck` (root only) on the same socket just before it restarts the PC, and the report
    is written and synced first ([thin clients](thin-clients.md), section 25, "Never unlocked by a failure"). A kiosk that ended but was refused a new
    start, twice (and once more at the last look): `stuck` with `why` `not_started`, the same report with `kiosk_not_started`.

| Setting (Phone App Settings) | Default | Range |
|:--|:--|:--|
| `fault_keep_days` | 30 | 7 to 90 days |
| `fault_serious_pcs` | 3 | 2 to 50 PCs |
| `fault_serious_times` | 3 | 2 to 50 times on one PC in a day |

The switch is `cloud_features.fault_logs` in the site configuration (on unless it is `false`). The deletion runs also while it is off.

## 5. Setup

1. **Migrate** the ERP: the record PC Fault Report exists, and Phone App Settings shows the three values.
2. **The site configuration** has `host_name` with `https`: the signature names it.
3. **The public proxy** passes the one call without a sign-in (`cloud-native-pc-fault` in `deployment/config/proxy/cloud-native-clients.yaml`). Without it
   everything else works, and the PCs keep their reports.
4. **Try it** on the test site with one PC of each kind: end the Desk's page process in the task manager; "Problem WINDOWS-1" stands in the alerts within a minute, and "Show log" shows
   codes only. Pull the network cable, do it again, plug it in: the second report comes. Send the call without a signature: `not_known`.

## 6. Ways around it, and what is not covered

- **A stolen PC or a program on a PC** with that PC's key can send made-up reports, within the limits and under that PC's own name: codes, numbers, and technical sentences from the
  list with made-up numbers in them. A signed-in person with a ticket can do the same, without the sentences, in the name of an approved thin client.
- **A page behind an open box** (a message, print, a file picker) cannot answer. That is no hang. `box_waits` is sent when a box has been open for 5 minutes and somebody then
  clicks in the window behind it, as with a box that is out of sight. Keys go to the box itself and are not counted.
- **An editor or another app in the page that crashes** while it is hidden, while the window is minimised, or within its first 5 seconds is not reported.
- **A page that is not in front** is not asked whether it answers. A page that hangs is not reported when the person leaves it within 15 to 20 seconds; it is once it stays in front
  for that long.
- **Two boxes right after each other** count as one, so the five minutes run on from the first.
- **A technical line that is not on the list** does not come. A new driver or browser version may word a sentence anew; then it is missing until it is added to `tech.py`, on both sides.
- **While 20 new serious problems a day** have been opened by several PCs together, a new one waits. "Too many reports" tells it.
- **A Windows client's clock that is set** while the program runs moves the waiting reports along, so none is dropped as a week old and each keeps its distance in time. Set while the program does not run, that is not seen.
- **What a Windows client reads back from its file** is made again of the known kinds, parts, codes and numbers; anything else is left out. A fault that repeats is written once a minute. An update that fails is told once for each version.
- **A note on a thin client's stick** can be written by anybody who has the stick. At most it makes one report "did not start" a start, with
  one of the two fixed codes, under that PC's name; no word of the note is sent.
- **A PC that was never approved** cannot tell that it does not start. It asks for its approval, and that is seen.
- **A Windows client whose own program hangs for good** tells it at its next start, as "closed by itself". One that a person ends in the task manager looks the same.
- **A Windows client that never starts** cannot send: its key is in the node, which the program starts.
- **A thin client's Personal pages** are not asked whether they answer: Personal's browser carries no extension of ours. A frozen screen
  is sent from it. The thin client's Browser (the Web window) asks its website in front, part `browser`, as the Windows client does.
- **What a page did inside itself** (a second document opened) is known only where the client sees it. The Windows client does not see it yet.
