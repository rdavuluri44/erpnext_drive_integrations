# "Report error": a stopped person tells the administrators

One guide for the button "Report error" on the Desk, the Windows client, the thin client and, later, the phone app (P107). Written with AI assistance (Claude).

**State, 1 January 2027: in the making.** Built: the grey rule (section 5) and the calls `offer`, `open` and `attach` (sections 0, 1, 3 and 4). `offer` answers `on: false` until it is decided where the cases
are kept and how their number looks, so no client shows a button yet. Not built: the cases, the administrators' page, the SMS (section 2), re-opening (section 7). The Windows client's part and the Desk's button are written.

## Workflow

1. A person is stopped: a page does not open, or the sign-in does not work. The page says so, with the button "Report error".
2. The person presses. The client makes a picture, adds its cleaned log and sends a case. The thin client takes the picture and covers what is private; the Windows client takes none of the page and draws a grey one with the error's sentence and the fixed buttons. The person reads "Sent. Case T-1042.", or "Will be sent." without a connection (in a browser "Not sent yet. Keep this page open.").
3. The administrators get an alert, read the case with the picture and the log, and solve it.
4. The person reads "Case T-1042 solved." and can open the same case again.

**What a person reads**

| Where and when | Text |
|:--|:--|
| The button, and under it when a picture and a log go along | "Report error"; "Sends a picture with private parts covered, and a log." |
| Under it, when neither goes (the Desk in a browser, an older client) | "Sends this message and the page's name." |
| The ERP has it / a client keeps it until then / it will never be taken, or five wait already | "Sent. Case T-1042." / "Will be sent." / "Not sent. Tell your administrator." |
| Not yet, and no client keeps it (a browser, Field Attendance) | "Not sent yet. Keep this page open." |
| The fixed place for messages, as long as one waits, also after the Desk has loaded again | "1 report not sent yet." |
| The same place, when the button is no longer in sight | "Report sent. Case T-1042." / "Report not sent. Tell your administrator." |
| At a sign-out while one waits, and at the bar's Reload when only this page has it | "1 report not sent yet." and "It goes when you sign in here again." (Windows client) or "If you sign out now, it will be lost." (only this page has it) |
| An application, a tab of ERPNext, or a file's tab that did not open | "Mail didn't open." with "Try again" and "Report error" |
| A server error in ERPNext or in Field Attendance | "Didn't work." with "Report error" |

**Where the button stands**

1. The button stands on a page inside the Desk that did not open: an application, a tab of ERPNext, a file's tab, a page for administrators. The Desk knows it from the page's own answer (ERPNext) or from the Windows client or the thin client (every other page).
2. In a browser nobody tells the Desk. Mail, Chat, Drive and Documents say when they are there; one that has finished loading and says nothing for 20 seconds counts as not open. That is no proof, so the sentence is a bar with a row of its own: the page gets shorter by it, nothing is covered, and × closes it for this page. It goes as soon as the page speaks, and is away while another page is in front.
3. A slow line is not a fault: the 20 seconds begin only when the page has finished loading, and the sentence comes only if the ERP answers within 2 seconds at that moment. Otherwise the page gets 20 seconds more.
4. The button stands in the box of a server error (500) inside ERPNext. It is the only button there. While `offer` says no, Frappe's box stays as it is, with its copy button.
5. The button stands on Field Attendance after a server error, in the Desk and on a page of its own. The page sends by itself, without a picture or a log.
6. The button stands only where somebody is signed in and the ERP answers. The sign-in, start and lock pages have none while reports without a sign-in aren't possible.
7. The button never stands beside a rule's refusal ("Under 18"), nor beside something that reports itself: a numbered problem, a file that was not saved, a report on its way.
8. A page that works is never covered. The Windows client says which frame failed, and the name counts when exactly one frame has it. Otherwise, and for a client that knows only the site's address, the word is believed only when a single frame of that address has never opened; a broken page of Admin says nothing about ERPNext.
9. Field Attendance says at once that it didn't work. The button takes the message's place when the ERP answers within 3 seconds that it takes reports.
10. What failed is reported once: a second failure of the same page is the same one until the page is opened again.

## Logic

| Rule | Decided |
|:--|:--|
| The button stands only where a person is stopped and can't go on; faults in sending report themselves | owner, 30 December 2026 |
| A letter and a number that the person sees; the same case can be opened again | owner, 29 December 2026 |
| The administrators get the person, the device, the page, the picture, the log and an error code. The person never sees the code | owner, 29 December 2026 |
| The middle way, the same on all clients: a sentence stays readable, only a name or an amount in it is grey; the content of a private page or of one that can't be identified is grey, its buttons and the error sentence stay; the log keeps every line, without what is quoted from the server; passwords and keys never go | owner, 30 December 2026 |
| On the phone one mask covers every page: only the app's own words show | owner, 30 December 2026 |
| Somebody who is not signed in reports with an SMS from their own phone. It proves a number, not a person, and changes nothing by itself | owner, 29 December 2026 |
| Administrators don't see people's data, so a page that shows a person's name, attendance or doings is private, also their own pages | owner, 27 December 2026 |
| Every page of ours is named as open or private in one file. Without a name it counts as private, so a forgotten page shows nothing | design, 1 January 2027 |
| The Windows client takes no picture of a page: for now every picture is grey, with the error's sentence and the fixed buttons drawn on it, also for a page that is named as open. The Desk shows people's data on nearly every page | design, 1 January 2027 |
| A sixth waiting report is refused, and the person reads it; one that waits already is never dropped for it, whoever it belongs to | design, 1 January 2027 |
| The person hears the end of every report: what was sent or refused while no Desk was open is told after the next one has loaded, only to the person it belongs to | design, 1 January 2027 |
| In a browser nothing of a report is stored, because the next person at the PC could find it | design, 1 January 2027 |
| On a grey page buttons and sentence are drawn again as text from a fixed list, never cut out of the picture | design, 1 January 2027 |

## Code

- `erpnext_drive_integrations/error_reports/grey.json`, `grey.py`, `grey.js`: the grey rule. The thin client carries the first two unchanged.
- `api.py` (the calls), `rules.py` (what a report may hold), `service.py` (who, how many, once or twice), `files.py` (the encrypted picture and log), `cases.py` (the store of the cases: the one
  file that the open decision changes). Proxy: `deployment/config/proxy/cloud-native-clients.yaml`, three routes for the thin client.
- `integrations/desktop-client/CONTRACT.md`, section 24: the Desk and the Windows client.
- `integrations/desktop-client/app/src/report.js`: the Windows client's part (the grey picture, keeping, sending, telling again); its tests are `app/tests/unit/report.test.js` and `report_error` in `app/tests/e2e/check.py`.
- `erpnext_drive_integrations/www/place_holder.html`, block P107: the Desk's button, what it tells a client, and the sending without one. `deskStopped` in it decides which page did not open; `deskReport.leaving` gives the sign-out its sentence. Its test is `tests/test_desk_report.py`. Every page in such a tab is private, so the Desk always says `all: true`.
- `erpnext_drive_integrations/public/custom_hr/field.js`, `faultReport`: the button on Field Attendance; the same test file.
- Tests: `tests/test_error_reports.py` (the calls with a store in memory). `tests/test_grey_rule.py` with `tests/grey_examples.js`. They run every example in both languages, take each rule out once, and fail when a page of ours is not named.

**A new page** is named in `grey.json` in the same change: under `open` when it shows no person's data (also not on a page for administrators), no pay, bank details, amounts, mail, chat, task notes, codes, keys or documents, else under `private` with the reason.
**A new button** whose word should stay readable on a grey page goes under `labels`.

# What a client and the server say to each other

## 0. When there is a button

- Only where a person is stopped and can't go on: a page does not open, no sign-in. Not on a page that works, not beside something that is still being sent.
- A client asks first what the site can do: `GET offer` (no sign-in) answers `{"ok": true, "on": true, "sms": false}`.
  - `on` false, or no answer of this form (an older server): no button.
  - Nobody is signed in and `sms` is false: no button and no QR code, because nothing could be sent.
  - A client without a connection uses the last answer it had; without one, no button.

All calls stand under `/api/method/erpnext_drive_integrations.error_reports.api.<name>`; Frappe wraps an answer in `message`. Bodies are JSON.

## 1. Opening a case: `POST open`

Body: `{"report": "<JSON text>", ...one proof}`.

| Proof | Who uses it |
|:--|:--|
| the person's session, with its CSRF token | the Desk, the Windows client |
| `"ticket"`: the ticket of the thin client's session, as in fault reports | the thin client |
| `"token"`: from section 2, after the SMS has arrived | nobody is signed in |

Exactly one proof. The server takes the person from it, never from the report.

`report` is a JSON text of at most 8 KB with these fields and no others:

| Field | Form | Must |
|:--|:--|:--|
| `v` | 1 | yes |
| `id` | 32 characters 0-9 a-f, random, made once when the person presses | yes |
| `client` | `thin`, `windows`, `desk` | yes |
| `name` | the PC's name; with a ticket it must be the ticket's thin client | `thin`, `windows` |
| `version` | the client's version, 1 to 40 of `A-Za-z0-9._-`, first a letter or digit | yes |
| `kind` | `page_not_open`, `sign_in_failed`, `start_failed`, `other` | yes |
| `page` | the page's code: 2 to 60 of `a-z0-9_.-`; `unknown` when not known. Never an address, a record's name or a title | yes |
| `code` | the error code: 3 to 40 of `A-Z0-9_`, first a letter. One the server does not know is kept, not refused | no |
| `message` | the sentence the person read, at most 300 characters, **after the grey rule** (section 5) | no |
| `ago_s` | seconds since the press, 0 to 604800, counted again at every try | yes |
| `fault` | the `id` of the automatic fault report of the same moment | no |

Answer: `{"ok": true, "case": "T-1042", "state": "open", "joined": false}`

- `case`: an opaque text, at most 32 characters. Its first letter is the place: `T` thin client, `W` Windows client, `D` Desk in a browser. `M` (mobile app) and `F` (files and mail) exist too. Show it as it is.
- `state`: `open` or `solved`.
- `joined` true: the same person already has an open case for the same `page` and `code`, not older than 24 hours. The report was added to it. With a `token` nothing is joined.

Refusals, always `{"ok": false, "code": "..."}`:

| Code | HTTP | Meaning | The client |
|:--|:--|:--|:--|
| `bad_request` | 400 | a field is missing, unknown or has a wrong form; not exactly one proof | gives up, writes the code in its log |
| `too_big` | 413 | over a limit | gives up (a picture: sends the rest without it) |
| `not_known` | 403 | the proof does not hold or ran out | keeps it until the same person is signed in again ("Whose report it is", section 3); with a `token`: gives up |
| `id_taken` | 409 | this `id` came from somebody else | gives up |
| `off` | 404 | switched off | keeps it, asks `offer` again later |
| `too_many` | 429 | a limit of section 4; `wait_s` says how long | keeps it, waits that long |
| `not_available` | 503 | the server can't just now | tries again |

No answer, or any other: tries again after 1, 5, 15, then every 60 minutes. Never "Sent" before `ok` true.

## 2. Nobody is signed in: the SMS

Used only while `offer` says `sms` true. At first it is **false on every site**, because no phone receives these SMS yet. A client may build this part, but must behave as in section 0 meanwhile.

1. `POST sms_begin` with `{"ask": "<JSON text>", "key": ..., "signature": ...}`.
   - `ask`: `{"v": 1, "for": "report-error-sms", "id": "<the report's id>", "client": "thin", "name": "<PC name>"}`. Nothing about the fault is in it.
   - `key` and `signature`: the PC's own key signs `ask` exactly as it signs the text of a fault report today. So only an approved PC can begin; any other gets `not_known`.
   - Answer: `{"ok": true, "token": "...", "number": "+...", "text": "REPORT ABCD2345", "qr": "SMSTO:+...:REPORT ABCD2345", "ends_s": 900}`. The same `id` again within that time gives the same answer.
2. The client draws `qr` **as it came**. It is no web address: the phone's camera opens the phone's own SMS page with number and text filled in, and the person presses send. The phone needs no app and no access to our site. Beside it stand `number` and `text`, for a phone that can't read the code.
3. `POST sms_state` with `{"token"}` every 5 seconds: `{"ok": true, "state": "waiting" | "arrived" | "ended"}`. After 5 minutes of `waiting` the page offers "Send again" and shows the same code. `ended`: begin again.
4. Only after `arrived`: `open` and `attach` with the `token`. It serves this one `id`, for 24 hours from `arrived`.

- Before the SMS has arrived nothing about the fault leaves the PC.
- The SMS proves a telephone number, not a person. The case is marked "Not signed in", and it unlocks, resets or changes nothing.
- A number nobody here has gets the same answers as a known one.

## 3. The picture and the log: `POST attach`

After `open` said `ok`. One call for each part: `{"id", "part": "picture" | "log", "sha256", "data": "<base64>", ...the same kind of proof}`; with a `ticket` also `client` and `name` as in the report. Answer `{"ok": true}`; refusals as above.

| | Picture | Log |
|:--|:--|:--|
| Form | PNG, JPEG or WebP; one picture | UTF-8 text, lines `YYYY-MM-DD HH:MM:SS text`, the newest last |
| At most | 2 MB before base64, 8192 pixels a side | 256 KB before base64; the older lines are cut |
| Before it leaves | covered (section 5) | cleaned (section 5), and cleaned again by the server |

- The cover is painted **before the picture is written to a disk or sent**. An uncovered picture is never kept. If it can't be covered, no picture goes; the case is opened all the same.
- Accepted until 24 hours after `open`. A part that fails does not undo the case.
- **On the server:** encrypted in a private folder, never in the public files. Administrators read both on their page; nobody else, and no other call gives them out.
- **Kept:** picture and log 14 days, the case 1 year (both are settings). **On the client:** unsent reports 7 days, 5 at most of one person (a sixth is refused), readable only by the client's own service; a sent one is deleted at once. What can't survive a restart of a thin client is lost with it, and that is not reported as sent.
- **Whose report it is.** A kept report belongs to the person who pressed and is sent only in a session of the same person, never in another's.
  - Beside it stands `HMAC-SHA256(key, sign-in name in lower case)`, never the name and never a plain hash, because a plain hash of a name can be guessed.
  - `key`: 32 random bytes that the client makes itself on that PC, in a file of its own that only the client's own service reads. It never leaves the PC and is in no report and no log.
  - Who is signed in is asked **once, at the press**, and stays with the report. Asked later, it could be the next person. If somebody else is in by the time the picture is taken, nothing is kept.
  - Every case is opened first, then the pictures and logs go: a report that is stuck holds up no newer one.
  - After `not_known`, and at each sign-in, the client compares and sends only what belongs to the person signed in. If the key is lost, the kept reports are deleted: nobody can tell whose they are.
- Before a sign-out with something unsent the person reads "1 report not sent yet."

## 4. The same report twice, and limits

**Twice is once.** The `id` is made at the press and is the same at every try.
- `open` again with the same `id` and the same sender answers with the same `case`, whatever else changed, and counts against no limit. The server takes one person's reports one after another (a lock on the person), so two tries at the same moment make one case too.
- `attach` again with the same `sha256`: `ok`, nothing is stored twice. Another `sha256` for a part that is there: `bad_request`.
- A second press by the person while the first is being sent sends nothing new.

**Limits** (settings; these are the defaults):

| | Signed in | Nobody signed in |
|:--|:--|:--|
| A person | 6 an hour, 20 a day | |
| A PC | the person's limit counts | `sms_begin`: 6 an hour, 20 a day |
| A telephone number | | 3 a day |
| The whole site | | 200 a day, and a store of its own of 128 MB |
| Calls from one address | 120 a minute | 60 a minute |

Reports without a sign-in can't use up what signed-in people have: counts and store are apart. A reached limit answers `too_many` and keeps nothing.

## 5. The grey rule, one for all clients

One file, `erpnext_drive_integrations/error_reports/grey.json`, holds the rule as data: what counts as a password or key, an amount, a mail address, a telephone number, a quotation; which log lines lose their text; which pages are open; and **examples with the result expected**. Beside it stand two small readers, `grey.py` and `grey.js`, without Frappe and without anything to install. The thin client carries `grey.json` and `grey.py` unchanged; the Windows client and the Desk use `grey.js`; the server uses `grey.py`. Each client's tests run all examples of the file, so the readers can't drift apart.

| | Rule |
|:--|:--|
| A sentence | stays readable; a name or an amount in it becomes `▇▇▇`. Whoever makes the sentence names its private words. An **empty list** means nothing is private in it; **no list** makes the whole sentence grey |
| Passwords, keys, tokens, sign-in codes | removed everywhere, always |
| A log line | stays, with its time and place. In a fault's text what stands in quotation marks goes. A fault from reading data (JSON, a number, a date) loses its whole text |
| A page | `grey.json` names every page of ours as open or private. Private, or without an entry (a new one, ERPNext's own forms): all grey, then the buttons and the error sentence are drawn again as text (section 6) |
| A page that is named there | the full picture, without the places the Desk gives as boxes (a name or an amount in the error sentence) |

`grey.py`: `sentence(text, private, names)` (`private`: a list, or None for no list; `names`: what the caller knows, in the sentence or not), `log(text, names)`, `private_page(code)`, `label(text)`.

**Names in the log.** Three steps, because a program can't tell a name from any other word:
1. Our own programs write no name there: codes and numbers only.
2. The client gives `names`: the person signed in and, where the Desk can tell them, the names on the page. Each goes, also alone as a first or last name of three letters or more.
3. What stands in quotation marks goes, whatever it is.

**What can still stay:** a name that another program (the browser engine, a driver, Windows) wrote without quotation marks and that the client did not know.

## 6. Between the Desk and the thin client

The Desk runs in the thin client's browser and knows which page is in front; the thin client takes the picture, covers it, keeps it and sends it. Messages go as in section 17 of the Desk client contract (the Desk's own window, its own address and top frame only).

**Who can do it:** a thin client that has `report` in the `can` list of its `tc-info`. Without that word the Desk sends the case itself, without a picture or a log.

**Who covers the sentence.** `message` is covered three times, so that a mistake in one place isn't enough:
1. The Desk runs `sentence(text, private)` with the private words it knows, **before** it hands `message` over.
2. The client runs `sentence(message, [], names)` with the names it knows: at least the person signed in (sign-in name and full name), and the message's `names`. Only this result is drawn, kept and sent.
3. The server runs it again with the person's own names.

Running it again changes nothing that is covered already; a test shows it for every example.

| From | Message | Meaning |
|:--|:--|:--|
| Desk | `{source: 'desk', type: 'report', id, kind, page, code, message, all, boxes, message_box, labels, names}` | the person pressed. `all` true: everything grey. `boxes`: at most 32 `[x, y, w, h]`, painted solid grey. `message_box` and `labels`: below |
| Thin client | `{source: 'thinclient', type: 'report-taken', id}` | the picture is taken. Until then, 2 seconds at most, the Desk paints nothing new, so that the boxes fit |
| Thin client | `{source: 'thinclient', type: 'report-state', id, state, case}` | `sent` with `case`, `waiting` (kept, goes by itself), or `failed` |
| Thin client | `{source: 'thinclient', type: 'frame-failed', origin, code, frame}` | a page directly inside the Desk's page did not open. `origin`: the address's origin, never its path. `code`: `SERVER_ERROR` (answered 500 or above) or `NO_ANSWER`. `frame`: the name the Desk gave that frame (`place-holder-...`), or empty. Not for a load that was stopped or that the thin client itself refused. A page that answers 500 or above with an empty body may not be told. Without this message the Desk does as in a browser |

- **Everything is grey unless the Desk says otherwise.** It sends `all: false` only for a page named in `pages.open`; for every other one, and when it can't tell, `all: true`.
- **The thin client checks the same itself:** it paints everything when `all` is not exactly `false`, when `grey.private_page(page)` is true, when there are more than 32 boxes (the number of "Get help"), or when one is not of this form.
- **Words drawn again.** First everything that is to be grey is painted. Only then, and only as text that the client draws itself, never as a piece of the picture:
  - `labels`: at most 32 of `{"text", "box": [x, y, w, h]}`, the buttons that show. `text` has 1 to 40 characters and must stand **exactly** so in `grey.json` under `labels`. One that does not is left out: its place stays grey, and the rest of the report goes on.
  - `message_box`: one `[x, y, w, h]` or `null`, the place of the error sentence. Drawn there is `message`, the same text that goes to the server (after the grey rule, at most 300 characters, broken into lines), and nothing else. `▇` is drawn as a solid block.
  - A text that does not fit its box is made smaller, then cut; never drawn outside it. A box of a wrong form or outside the picture: that text is left out. More than 32 labels: none is drawn.
  - Both may come with `all: false` too; the client uses them only when it covers everything.
- `names`: at most 200 texts of up to 80 characters, for cleaning the log and for nothing else; never kept, never sent.
- **Units** are those of section 17: pixels of the whole screen, that is the Desk window's position plus CSS pixels, times `devicePixelRatio`, rounded outwards.
- **The Windows client** has the same under its own names: `report` in `desktopClient.can`, `desktopClient.report({...})` in place of the message and of `report-taken`, and the events `report` for the state and `frame` for a page that did not open. Its `frame` event also says which of the Desk's frames it was. Its picture is always grey, of the size of its window's page area, whatever `page`, `all` and `boxes` say.

A page of the thin client's own (start, sign-in, no connection) needs no Desk: the thin client fills the report itself. Where such a page shows a person's name, that place is grey.

Texts for these states: "Sent. Case T-1042.", "Will be sent.", "Not sent yet. Keep this page open.", "No SMS yet." with "Send again".

## 7. Re-opening

`GET my_cases` (session): the newest 50 of the person's own: `case`, `state`, `page`, `opened_at`, `changed_at`, `may_reopen`. `POST reopen` (session) with `{"case", "id"}`: the same case is open again, with its history; the same `id` twice is once. Somebody else's case and one that does not exist both answer `case_unknown` (404). The Desk shows both; the thin client has nothing to do for it.

## Setup checklist

1. Install the three routes `cloud-native-error-report-offer`, `-open` and `-attach` of the proxy file by hand, as for the fault reports.
2. `offer` answers without a sign-in: `{"ok": true, "on": false, "sms": false}` for now.
3. Switch the feature off with `error_reports: false` under `cloud_features`; the daily deletion goes on.

| Setting (Phone App Settings) | Default | Range |
|:--|:--|:--|
| `error_reports_per_hour` | 6 | 1 to 60 |
| `error_reports_per_day` | 20 | 1 to 200 |
| `error_report_parts_days` | 14 | 1 to 30 |
| `error_report_store_mb` | 1024 | 128 to 10240 |
