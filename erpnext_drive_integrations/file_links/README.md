# Our own link page (`file-links`, P182), Drive files for the business system (P181), and files in mail and on ERP records (P17, P20)

Links to files in Drive that end, allow a number of downloads, may ask for a one-time code, keep a download
record nobody can change, and prove what was sent. A file sent in chat is kept once, in Drive, and the message
keeps a link that only the people in the room open; a project's Drive space is read in the phone app through the
business system. A file goes out by mail as a link, a document mailed from the ERP carries links, and a file
attached to an ERP record lives in Drive (see "Files in mail and on ERP records" below). **Off unless switched
on.**

## Purpose

Owner (4 December 2026): Drive is the one home of every file; chat, mail, ERP records and outside rooms keep a
link, not a copy. Links therefore have to end, work without a password, and still prove later what they pointed
at. This module is the server side of that:

- **A link record** (File Link): which Drive file (its space, path and Drive id, never its content), who made it,
  for whom (free text, optionally a Contact), through which app, when it ends, how many downloads it allows,
  whether it asks for a one-time code, and its state (`Open`, `Ended`, `Revoked`, `Locked`). The link's secret is
  random (256 bits), sits in the fragment of the address and is kept only as a keyed hash, with a seed that is
  useless without the site's key.
- **Our own link page** (`/file-link#<secret>`, `www/file_link`): shows the file's name and size and the end
  date, says that openings are recorded, asks for the one-time code when the link needs one, and hands the file
  over. The file is read from Drive by the business system with the photo store's Drive account and passed on, so
  Drive's address and token never reach the visitor. No sign-in. Neutral look: the portal's branding files are
  under `/assets/`, which the proxy does not open to visitors.
- **The download record** (File Link Event): one row for every look, every code sent or typed wrong, every
  download and every refused download, with the time, the visitor's network address as the proxy gives it, the
  browser's user agent cut to 200 characters, whether the code was right, and for a download the SHA-256 and size
  of what was handed over. A row is written once and never changed or deleted.
- **Proof of what was sent:** the file's SHA-256 and size when the link was made (with Drive's own version mark
  and checksums beside them). At every download the file is read again and fingerprinted before a single byte is
  handed over. A file changed, renamed, moved or deleted since: the version that was sent is found in Drive's history
  or in the copy made when it was deleted (`sent_files.py`; guide, section 4, "The sent version"); a deleted file
  only with the setting `link_after_delete`. Else, and when that version is nowhere any more, it is refused (`file_changed`,
  `file_gone`). A link made with
  `always_latest` hands over the current version instead, and the record keeps the fingerprint of what was
  really handed over. The default is the exact version.
- **P181's server part:** `drive_files.resolve(space_id, path)` (space, path, Drive id, name, size, Drive's
  checksums and version mark) and `drive_files.stream(space_id, path)` (the bytes in pieces). Chat (below) calls
  them, and so do mail and ERP attachments ("Files in mail and on ERP records" below); Telegram will, to keep
  links instead of copies. `drive_files.store` keeps a new
  file and never writes over one that is there.
- **A file sent in chat lives in Drive** (P181, P73, P106; step 3 of the plan of 4 December 2026). The message
  keeps an **inside link**: a File Link with no secret and no page, sent through "Chat", with the room it was sent
  to. A signed-in person who is in that room now opens it (the chat server is asked through the business system's
  bot); nobody else does, also not with the address. It ends like every link (`link_days`), can be withdrawn by
  its sender or the admin, and every opening writes a row of the download record with the person's name. A file
  uploaded from the phone is kept first in the room's folder: a room of a site with a project in that project's
  Drive space under `Chat (rooms)/<room address>/<year-month>/`, every other room in the company chat space
  "Chat files" under `<space>/<room>/<year-month>/` (or `Other rooms/...`). No site folder can be named
  `Chat (rooms)`, so nobody reaches a chat file by browsing the project's space.
- **A project's Drive space in the phone app** (P74). Owner, 5 December 2026: Drive accepts the app's own sign-in
  token, so a person's own files and the spaces they are a member of are read and written by the app at Drive
  itself. Project spaces belong to the photo store's Drive account and people are not members of them; the
  business system lets a person into the folders of their own sites: which projects and folders (`places`), a
  folder's listing (the photo store's `drive_store.api.files`), one file's details (`details`) and its bytes
  (`fetch`). These calls take the business system's own token, like every other call of the app.

## Contents

- `erpnext_drive_integrations/file_links/**`: `rules.py` (the rules, without Frappe), `service.py` (the site),
  `api.py` (signed-in calls), `public.py` (the page's open calls), `drive_files.py` (P181), `inside_rules.py` and
  `inside.py` (files for signed-in people: chat and a project's space), `guards.py`, `hooks.py`, the record
  types. For mail and ERP records: `mail_rules.py` (the rules, without Frappe), `mail_links.py` (links for a
  mail, the full copy), `erp_files.py` (attachments in Drive), and the record types Drive Attachment and Full Copy Record.
  For the ERP's own mails: `erp_mail.py` (what is checked while a person writes one), `erp_queue.py` (the mail queue, where every
  file becomes a link), `erp_mail_rules.py` (the rules, without Frappe), `erp_senders.py` (payslips, scheduled reports, what stays
  off), and the record types ERP Mail and ERP Mail File. For files in a mail from the webmail and the phone app:
  `mail_files.py` (their calls), `mail_sending.py` (the work and the jobs), `mail_sending_rules.py` (the rules, without
  Frappe), `mail_server.py` (the mail server's question), and the record types Mail File, Mail Sending and Mail Hand Over.
  File cards: `cards.py` (the two calls), `kinds.py` (what a file is, by its bytes; record type File Kind), `pictures.py`
  (places, kept pictures) and `picture_child.py` (makes one picture in a process of its own, with limits and a seccomp filter).
  Files to an outsider through the company's Telegram bot: `telegram_links.py` (the bot's side is `outside_chat/files.py`).
- `erpnext_drive_integrations/www/file_link.*`: the page.
- `tests/test_file_links.py`, `tests/test_chat_files.py`, `tests/test_mail_erp_links.py`, `tests/test_erp_queue.py`, `tools/new_site/erp_mails.py` (a real site)
- Routes: `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-file-link-*`).

### Calls for the Desk and the phone app (`erpnext_drive_integrations.file_links.api`, signed in)

| Call | Takes | Answers |
|---|---|---|
| `make` (POST) | `project`, `path` (a file in one of the person's own site folders of the project's Drive space), `for_whom`, optional `recipient_email`, `contact`, `days`, `downloads`, `needs_code`, `always_latest`, `through` (Desk, Phone app, Mail, Chat, Telegram, Other), `request_id` | `{link, state, address, valid_until, valid_text, file_name, size, sha256, downloads_allowed, downloads_used, needs_code, always_latest, ...}`. `address` is what the recipient opens; `valid_text` is the line that goes under it ("This link is valid for 30 days, until 4 January 2027."). Once per request ID; the kept answer never holds the address. |
| `mine` (GET) | `start` | `{links, more}`: my links, newest first, 30 at a time; an open link carries its `address`. |
| `revoke` (POST) | `link`, `request_id` | `{code: done, link, state: revoked}`. The maker or the admin. |
| `record` (GET) | `link`, `start` | `{link, events, more}`: the download record, oldest first, 200 at a time. The maker or the admin. |

A person makes a link only when they hold one of the roles in `maker_roles` **and** may read the file: today
that is the photo store's rule (the folders of their own sites in the project's Drive space,
`drive_store.api.project_folders`), because project spaces are the only part of Drive the business system
reaches.

### Calls for signed-in people: a project's Drive space, and files in chat (same module, signed in)

Called with the business system's own token (the app's token for Drive is not accepted here). For the phone app's
points U4 to U7:

| Call | Takes | Answers |
|---|---|---|
| `places` (GET) | nothing | `{projects: [{project, label, has_files, folders}]}`: the projects whose Drive space I may open, each with the folders of my own sites. `has_files` is false until the project's space exists. |
| `drive_store.api.files` (GET; the photo store's call, unchanged) | `project`, `path` | the folders and files of one folder: `[{name, path, folder, size, modified, type}]`; with an empty `path`, my site folders. |
| `details` (GET) | `project`, `path` | `{project, path, name, size, modified, type, version, image, sensitive, too_large, part_bytes, too_large_for_parts}`. `version` changes when the file does (the app's cache key); `too_large` says `fetch` will refuse the whole file (`max_file_mb`), `too_large_for_parts` that it refuses its parts too (`part_file_mb`); `part_bytes` is the length of one part (`part_mb`). |
| `fetch` (GET) | `project`, `path`; for one part also `start` (a byte offset) and `version` (from `details`) | the file, as a download (`application/octet-stream`, attachment, `Content-Length`, `X-File-SHA256`, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`). With `start`: bytes `start` to the end of the part (`part_bytes` long, shorter at the file's end), with the same headers but `X-Part-SHA256` (the part's) instead of `X-File-SHA256`, and `X-Part-Start`, `X-File-Size`, `X-File-Version`, `X-File-Checksum` (Drive's own checksums of the whole file, `SHA1:... MD5:... ADLER32:...`). The next part starts at `start` + `Content-Length`. See "A large file in parts" below. |
| `chat_link` (POST) | `room` (the room's Matrix ID, `!...:server`), `project`, `path`, optional `always_latest`, `request_id` | `{link, state: open, inside: true, room, room_name, file_name, size, sha256, type, image, valid_until, valid_text, always_latest, address, message}`. Nothing is copied. Once per request ID. |
| `chat_upload` (POST, multipart) | `room`, `name` (the file's name), the file in the part `file`, optional `always_latest`, `people` (a JSON list of chat names, for a chat the bot is not in), `request_id` | as `chat_link`. The file is kept in the room's folder in Drive first. Once per request ID; the same ID with another file is refused (`request_id_mismatch`). |
| `chat_file` (GET) | `link`, optional `preview=1` | the file, as `fetch` answers it; with `preview=1` a 256-pixel picture made by Drive (pictures only, shown inline; none of a sensitive file while `card_picture_sensitive` is 0). |

- **A large file in parts** (P244, #225 need 11, 13 December 2026). A file larger than `max_file_mb` (or any file, over a
  weak signal) reaches the phone in parts: the app reads `details`, then calls `fetch` with `start` = 0, 1 part,
  2 parts ... and `version`, checks each part's `X-Part-SHA256`, keeps the parts in its encrypted cache and, after
  a lost signal, goes on from the first byte it does not hold. Every part checks the person's folders again (a
  person taken off a site stops getting parts at once), and Drive is asked for exactly that range of that version
  (`Range` and `If-Match`): a file changed in between is refused (`file_changed`) and the app starts again; an
  answer from Drive that is not exactly the range is never passed on. Only one part passes through this server at
  a time (memory up to 8 MB, then a temporary file deleted when the answer is sent). Parts count against
  `parts_per_person_hour`; opening a file in parts (a part at `start` 0, or the first part of a file version this
  hour) also counts against `fetches_per_person_hour`, as a whole fetch does, while a resumed download does not. The
  first opening of a file version by a person in an hour, whole or in parts, is written in Frappe's Access Log
  (Project, the project, method `file_links.fetch`, the file's ending, the path in `page`); a log that cannot be
  written fails the call, and the opening is marked only once the row is written, so the next try writes it. A PDF preview of office files is not built here
  (OWNER-AGENT: later).
- **The chat message.** The app posts `message` as the content of an ordinary `m.room.message`:
  `{msgtype: "m.text", body: "<name> (<size>)\n<address>\n<valid_text>", "com.unformat.file_link": {link, name,
  size, type, valid_until}}`. The app draws a file from the `com.unformat.file_link` part and opens it with
  `chat_file`; any other client shows the text, and the address opens the file for a signed-in person who is in
  the room. Nothing is uploaded to the chat server. For a picture the app shows `chat_file?link=...&preview=1`.
- **`address`** is `https://<ERP host>/api/method/erpnext_drive_integrations.file_links.api.chat_file?link=<link>`.
  It holds no secret.
- **A refusal of `chat_file` that is kept on record** (`link_ended`, `link_revoked`, `file_changed`, `file_gone`,
  `file_too_large`, `drive_unavailable`) is an ordinary answer `{ok: false, code, message}` (JSON, not a file), so
  its row of the download record is saved. Every other refusal is an error with `code` beside the sentence, as
  everywhere.
- **Who may:** `chat_link` and `chat_upload` need no maker role: the person is in the room (`join`) and, for
  `chat_link`, may read the file. `make` (a link for someone outside, on our page) still needs a maker role.
- **U6, opening a link:** an inside link opens with `chat_file`; a link to our page (`/file-link#<secret>`) opens
  with the page's open calls below, which the app may call itself. Both answer `valid_until`.
- **U7, mail:** `mail_links` (below) answers the links and the ready lines a mail carries.

### The page's open calls (`erpnext_drive_integrations.file_links.public`, POST, no sign-in)

| Call | Takes | Answers |
|---|---|---|
| `look` | `token` | `{ok: true, name, size, valid_until, needs_code, sent_to, downloads_left, always_latest, notice}` |
| `send_code` | `token` | `{ok: true, sent_to, minutes}`; mails a 6-digit code to the recipient's address on the link |
| `download` | `token`, `code` | the file, always as a download (`application/octet-stream`, attachment) |

A refusal of an open call is an ordinary answer `{ok: false, code, message}`, so the record's row and the count
of wrong codes are saved with it.

### The first browser (owner, 29 December 2026)

A link to an ordinary file that was made for one mail address asks the first browser that downloads it for nothing, now
and later. Any other browser needs a one-time code. Only opening the page changes nothing, because mail scanners do that.

- The page makes a random secret for this browser, keeps it in the browser's storage and sends it as `browser` in the
  body of `look`, `send_code` and `download`. The record keeps a keyed hash bound to the link (`browser_digest`). A first
  download without a secret counts too: afterwards everybody needs a code.
- The code goes to the recipient, or to `address`: a colleague's at exactly the same mail domain, not at a public mail
  provider. The record says where it went (`code_to`).
- A sensitive file, or one whose maker asked for the code, always asks, and only at the recipient's address.
- Links made before this, and links without a mail address, stay as they were (`first_browser` 0 on the link). The setting
  `first_browser` is the way back: off, a link made from then on opens in every browser as before.
- **The place is taken when our server begins to hand the file over**, not when the download has finished: the server cannot know that. So
  after a broken download in a private window, or when the browser forgot its storage, the same person needs the code.
- After `code_tries` wrong codes only the code's way is closed, for good, also for the right code and for new ones. The first browser
  goes on; a stranger who guesses cannot take the file from the recipient. A file that always asks has no first browser: there the link locks.
- One of our own people who is signed in and may open the file (`who_opens.py`; else `no_access`, never the recipient's turn) gets an ordinary one through `own_people.open_sent` (the page asks `own_people.signed_in`
  first). It is on the record with their name, and takes neither the recipient's turn nor one of their downloads.

### A link for a person in Telegram (owner, 29 December 2026)

A link with `outside_contact` is for one outsider of the company's bot, who has no mail address. It is made from a file sent
in an outside room (`telegram_links.make`) and is an ordinary link of this page, with the same end, downloads, record and
withdrawal. What differs:

- **Its address is made at each press** of the button in the outsider's chat, and only there. It opens for `telegram_link_minutes`;
  the address before it stops. It is on no list and in no log, not even its maker's.
- **The first browser that downloads in that time keeps it** until the link's last day. Everything else gets `open_again`: "Go back to
  Telegram and press the button again." So a forwarded address opens nothing once those minutes are over or the file was
  downloaded. **Limit:** whoever gets the address within the minutes and before the person downloads can open an ordinary file.
- **The code for a sensitive file** goes to the person's own Telegram chat, never to another address.
- The bot's module is asked through the hook `file_link_outsiders`; with the bot switched off such a link opens nothing.
- Withdrawn by its maker, here or by deleting the message in the room; the bot's message then says so.

### Refusal codes

- Signed-in calls: `not_available` (the switch is off), `not_signed_in`, `not_allowed` (no maker role),
  `rate_limited`, `no_access` (a file the person may not read), `path_invalid`, `file_not_found`,
  `file_too_large`, `drive_unavailable`, `for_whom_needed`, `email_invalid`, `email_needed` (a link with a code
  needs the recipient's address), `contact_not_found`, `days_out_of_range`, `downloads_out_of_range`, `not_found`
  (not this person's link), `not_open` (already revoked or ended), and the request log's (`request_id_needed`,
  `request_id_invalid`, `request_id_mismatch`).
- A project's space and files in chat, besides those above: `room_invalid` (not a room ID), `room_unknown` (the
  business system's bot is not in the room, for example a chat between two people), `not_a_member` (not in the
  room now: never joined, only invited, left or removed), `no_chat_name` (the account has no chat name),
  `chat_unavailable` (the chat server cannot be asked, or chat is not set up on the site), `file_needed` (no part
  `file`), `file_empty`, `name_invalid`, `type_refused` (an ending of `chat_refused_types`), `infected` (the scanner found a virus),
  `not_scanned` (the scanner did not read it), `not_an_image` (a
  preview of something that is no picture), `no_picture` (a preview of a sensitive file while `card_picture_sensitive` is 0), `not_found` (no such file sent in chat), `part_invalid` (`fetch` with a
  `start` that is no whole number inside the file, or without a `version`), `file_changed` (`fetch` in parts: the
  file changed since `version`), `log_unavailable` (`fetch`: the Access Log could not be written; nothing is handed
  over, the app tries again), and as ordinary answers of
  `chat_file`: `link_ended`, `link_revoked`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`.
- Open calls: `not_available`, `rate_limited`, `link_not_found` (the same for every wrong secret), `link_ended`,
  `link_revoked`, `link_locked`, `download_limit`, `code_needed`, `code_expired`, `wrong_code` (with
  `tries_left`), `code_not_needed`, `address_not_allowed` (the code goes to the recipient, or to a colleague at the same mail
  domain), `mail_failed`, `open_again` (a link from Telegram: press the button there again), `file_changed`, `file_gone`, `file_too_large`,
  `drive_unavailable`.

## Files in mail and on ERP records (P17, P20; built 5 December 2026, server side)

Owner (4 December 2026): every document goes by mail as a link, whatever its size; a full copy only where the law
requires it; mails the ERP sends follow the same rule; files attached to ERP records are kept in Drive and linked
from the record.

### A file in a mail being written (`api.mail_links`, POST, signed in)

Takes `project` and `path` (a file in one of the person's own site folders of the project's Drive space) or
`attachment` (a Drive-kept file of an ERP record the person may read); `to`, `cc`, `bcc` (lists or
comma-separated text); optional `days`, `downloads`, `needs_code`; `request_id`. Answers
`{links: [{link, address, valid_text, valid_until, file_name, size, needs_code, for}], text, html}`: `text` and
`html` are the lines to put into the mail (the file, its address, and the validity line "This link is valid for 30
days, until 4 January 2027."). The person holds a maker role and may read the file.

- An ordinary file gets **one link for the mail's recipients** (they all read the same mail). With exactly one recipient
  the first browser's rule applies; a link shared by several stays without a code.
- A sensitive file, or one whose sender asks for the code, gets **one link for each recipient**, because the
  one-time code goes to that recipient's own address. A hidden (Bcc) recipient gets none (`sensitive_bcc`).
- Each link keeps what it was sent through (`Mail`), its recipients, and the ERP record when there is one.

### The ERP's own mails (`erp_queue.py`, register FRAPPE-39)

Every mail of the ERP with a file, whoever or whatever writes it, goes through Frappe's mail queue, and there its files become links. It
works only while `cloud_features.erp_mail_links` is `true` as well; otherwise the queue is Frappe's own. What the people see and the rules:
[section 8 of the guide](../../docs/guides/files-and-links.md).

- **In:** the files are taken out of the mail (ERP Mail File), and each recipient gets a mail of their own (ERP Mail). Small pictures the
  text shows stay (`mail_picture_max_kb`). To and Cc stay as written.
- **Out:** each file is stored in Drive with its record (`Sent document`), a PDF is made now, each recipient has a link to each file, and only
  then does the mail leave. The links are added in memory; the queue holds none.
- **Fails:** Drive, the PDF maker or the mail server: the mail stays and tries again after 1, 2, 4 ... at most 60 minutes. After
  `erp_mail_waiting_alert_minutes` the administrators have an alert, for a payslip the HR Heads a notice. What no second try can mend ends as
  "Error" with a plain sentence, and its sender is told, with the record it was about; so does a mail that failed for `erp_mail_give_up_days`. For a
  payslip the HR Heads are told too; of a mail the ERP itself wrote, the administrators.
- **A person's mail** (`erp_mail.make`): they need the ERP's permission to mail the record and to read every file they name; no maker role.

### A full copy for a legal reason (`legal_copy`, `legal_reason`, `legal_note` on the ERP's mail call; `api.mail_full_copy` for a mail client)

Allowed only when every recipient is outside the company (`company_mail_domains`), the reason is on the admin's
list (`legal_reasons`) and there is a note of 5 to 500 characters. Both lists start empty, so no full copy is
possible until the admin fills them with the lawyer. The **Full Copy Record** keeps who, to whom, with which
record, the reason, the note and every file's size and SHA-256; nothing changes or deletes it. From the ERP the
document's PDF and every file named in the mail are then in the mail, in base64, with the record's name in one line `X-Cloud-Full-Copy`; the
mail server lets exactly these through, and only from the mail account the ERP sends with. A mail client attaches the file itself after the call
recorded it.

### Files attached to ERP records (`erp_files`, signed in)

| Call | Takes | Answers |
|---|---|---|
| `upload_file` (Frappe's own address, register FRAPPE-38) | Frappe's upload form | for an existing record of a type in `erp_record_types` the file goes to `attach`; anything else is Frappe's upload, unchanged |
| `attach` (POST; called by Frappe's upload with the file) | `doctype`, `docname` | `{name, file_name, file_url, is_private, attachment, size, sha256}`: what the Desk expects of a file row |
| `attachments` (GET) | `doctype`, `docname` | `{attachments: [{attachment, file_name, kind, size, sha256, file, file_url, attached_by, attached_at}]}` |
| `read` (GET) | `attachment` | the file, read from Drive and always answered as a download |

- **The pointer** (Drive Attachment): the record, the file's name, its Drive space, path and Drive id, its size
  and SHA-256, who attached it and when. The Desk's own file row is kept and carries the address of `read`, so the
  record's attachment list shows the file; nothing is written to the ERP's disk.
- **Where in Drive:** one company space, "ERP records", made on first use and reached only by the store's
  account, in the folder `<record type>/<record>/`. A file is read only through the ERP record's permission.
- **Reading back** checks that the person may read the record, reads the file from Drive, compares its SHA-256
  and size with the pointer and refuses a changed file (`file_changed`).
- A file row deleted in the Desk marks the pointer removed; the file stays in Drive.
- Not covered: a field's own file (Attach and Attach Image fields), a file attached before the record is first
  saved, files chosen from the library or by address, and existing attachments (not migrated).

### Ways a full copy can still leave (not closed by this work)

- **Mail written in the webmail or the phone app's mail client.** Until their screens use the calls of
  [section 7 of the guide](../../docs/guides/files-and-links.md), they attach the file itself. The mail server's filter refuses
  attached files once it is switched on ([files in mails](../../docs/guides/files-in-mail.md)).
- **The ERP's own mails:** closed for every mail that goes through Frappe's queue, whoever writes it. A server program that talks to a mail
  server by itself would pass by; ours that do (`onboarding/respond.py`, the one-time codes) carry no file.
- **By hand.** A person who may read a file can download it and attach it to any mail.
- **Other links.** Drive's own public links are off (register DRIVE-11); one made before still opens. Frappe's public files are
  not switched off. Both: `docs/guides/files-and-links.md`, section 3.

### Files in a mail (webmail and phone app; built 29 December 2026, on no server yet)

One link for each outside recipient, one for all our own people, put into the mail by the mail server's filter; the sender sees names and sizes
only. The contract, with every call, state and refusal code, is
[section 7 of the guide](../../docs/guides/files-and-links.md). Tests: `tests/test_mail_sending.py`, with the real filter.

### Refusal codes of these calls

`not_available`, `not_signed_in`, `not_allowed`, `no_access`, `not_found`, `rate_limited`, `email_invalid`,
`recipients_needed`, `too_many_recipients`, `too_many_files`, `sensitive_bcc`, `legal_copy_not_set_up`,
`legal_reason_needed`, `legal_note_needed`, `legal_copy_inside`, `record_type_not_listed`, `record_not_found`,
`file_needed`, `file_too_large`, `file_not_found`, `file_changed`, `drive_unavailable`, `mailbox_unknown`, `payslip_other`, `backup_mail_off`,
and those of `make`. On a mail that waits in the queue (ERP Mail, "Why"): the same, and `file_gone`, `not_a_file`, `still_attached`,
`full_copy_differs`, `payslip_address`, `payslip_two_addresses`, `recipient_changed`, `waited_too_long`, `waited`.

## A sender's file link becomes an upload to us (P397; built 26 December 2026, on no server yet)

A mail with a link to a file-sharing service: its sender is asked to upload the file on our own page instead, with up to two
reminders; the sender may also say that the file will not come. Nothing is fetched from such a service. Switch: `cloud_features.file_requests`, off unless `true`. Files: `request_rules.py`,
`file_requests.py`, `intake.py`, `incoming.py`, `kept_files.py`, `old_files.py`, `request_mail.py`, `request_public.py`.
Set-up, rules, calls, refusal codes and limits: [file requests](../../docs/guides/file-requests.md).

**Files in mails (P17)**, `mail_arrivals.py`, `mail_queued.py`, `mail_calls.py`: the ERP's side of the mail server's
filter. Off without the site config `cloud_mail_files`. Settings, codes and limits:
[files in mails](../../docs/guides/files-in-mail.md).

## Requirements

Modules: `erp-addon-shell`, `custom-hr` (request IDs, the owner check), `drive-store` (the Drive account, its
token renewal and its access rule), `phone-app-server` (the rate-limit counters and refusal helper), `drive`,
`chat-rooms` (the bot and the rooms' addresses; files in chat answer `chat_unavailable` without it).

ownCloud Infinite Scale reachable from the ERP server, with the photo store's account set up (`drive_store`). A
mail account on the site that can send the one-time code.

## Reuse

Copy this folder with `drive_store`, `phone_app` and `custom_hr`; add `file_links` to the feature list in
`hooks.py` and `File Links` to `modules.txt`; add the four routes to the proxy; run `bench migrate`; switch the
feature on.

## Configuration

Site config (key names only; values are private):

- `cloud_features.file_links`: `true` switches the feature on. Anything else, or nothing, leaves it off: the
  calls answer `not_available`, the route and the hourly job are not registered. While it is off, files already
  kept in Drive for ERP records are not read back either (they stay in Drive, with their pointers).
- `cloud_features.erp_mail_links`: `true` (together with `file_links`) makes documents mailed from the ERP carry
  links. Off otherwise. Switch it on before listing record types in `erp_record_types`: without it, Frappe cannot
  attach a Drive-kept file to a mail.
- `drive_store` (`url`, `account`, `account_id`, `token`): the photo store's Drive account, used to read the
  files. Nothing new is added to it.
- No key of its own: the keyed hashes use the site's encryption key (`encryption_key`).

Settings (Desk, **File Link Settings**, admin; limits checked on save; every change kept in the versions):

| Setting | Default | Range | What it is |
|---|---|---|---|
| `link_days` | 30 | 1 to 365 | days a new link is valid |
| `link_days_max` | 90 | 1 to 365 | the longest life a person may give one link |
| `downloads` | 5 | 1 to 100 | downloads a new link allows |
| `downloads_max` | 20 | 1 to 1000 | the most downloads a person may give one link |
| `code_minutes` | 10 | 5 to 60 | minutes a one-time code is valid (owner only) |
| `code_tries` | 5 | 3 to 10 | wrong codes in a row before the link locks (owner only) |
| `codes_per_link_hour` | 5 | 1 to 20 | one-time codes one link mails in an hour |
| `looks_per_address_hour` | 60 | 10 to 600 | openings of the page (and code requests) from one network address in an hour |
| `looks_per_link_hour` | 60 | 10 to 600 | openings of one link in an hour |
| `downloads_per_address_hour` | 20 | 5 to 200 | download tries from one network address in an hour |
| `downloads_per_link_hour` | 20 | 5 to 200 | download tries on one link in an hour |
| `links_per_person_day` | 50 | 1 to 1000 | links one person makes in a day |
| `max_file_mb` | 100 | 1 to 2000 | the largest file a link hands over, in MB (also `fetch` and `chat_file`) |
| `fetches_per_person_hour` | 120 | 10 to 2000 | files one signed-in person opens through the business system in an hour (`fetch` whole or the opening of a file in parts, `chat_file`) |
| `previews_per_person_hour` | 600 | 10 to 10000 | small pictures of chat files one person is shown in an hour (`chat_file` with `preview`; counted apart from `fetches_per_person_hour`) |
| `chat_link_days` | 30 | 0 to 3650 | days a file sent in chat opens there; 0: no end, also for files sent before, while it is 0. The file stays in Drive |
| `chat_files_per_person_day` | 200 | 1 to 5000 | files one person sends into chat in a day (`chat_link`, `chat_upload`) |
| `chat_upload_mb` | 25 | 1 to 500 | the largest file uploaded into chat through the business system, in MB. Above 25 the site's own `max_file_size` and the proxy's request size must allow it too |
| `part_file_mb` | 1000 | 1 to 10000 | the largest file the phone app fetches in parts, in MB (`fetch` with `start`) |
| `part_mb` | 4 | 1 to 32 | the length of one part, in MB |
| `previews_per_person_hour` | 600 | 10 to 10000 | small pictures one person is shown in an hour, of chat files and on cards together (counted apart from `fetches_per_person_hour`) |
| `card_picture_sensitive` | 0 | 0 to 1 | 1: a sensitive file has a small picture on its card; 0: an icon only |
| `card_picture_source_mb` | 25 | 1 to 100 | the largest file a small picture is made of |
| `card_picture_days` | 30 | 1 to 365 | days a small picture is kept that nobody looked at |
| `cards_per_person_hour` | 600 | 60 to 6000 | how often one person may ask `cards` in an hour |
| `card_ids_per_person_hour` | 6000 | 500 to 60000 | files one person may ask cards for in an hour |
| `parts_per_person_hour` | 600 | 10 to 10000 | parts one signed-in person fetches in an hour (counted apart from `fetches_per_person_hour`) |
| `mail_recipients_max` | 20 | 1 to 100 | recipients one mail may send file links to |
| `mail_files_max` | 10 | 1 to 50 | files one mail may carry as links |
| `mail_files_for_everybody` | 1 | 0 to 1 | a tick box: on, every one of our own people may send files in a mail; off, only the maker roles |
| `telegram_files_for_everybody` | 1 | 0 to 1 | a tick box: on, everybody on an outside room's list may send files to its outsiders; off, only the maker roles |
| `telegram_link_minutes` | 10 | 5 to 60 | minutes an address from the bot's button opens (owner only) |
| `telegram_opens_per_hour` | 10 | 1 to 60 | presses on one file's button in an hour |
| `first_browser` | 1 | 0 to 1 | 1: only the first browser opens a link without a code; 0: every browser, as before 29 December 2026. For links made from then on |
| `mail_send_later_days` | 30 | 1 to 90 | days ahead a mail with files may be sent later |
| `mail_hold_seconds` | 30 | 10 to 120 | seconds the mail server holds each hand-over of a mail with files, so that one refusal still stops the others |
| `mail_file_send_hours` | 72 | 1 to 168 | hours a mail with files may take from `prepare` until everybody has it |
| `mail_unfinished_minutes` | 5 | 1 to 60 | minutes after the hold until a person hears that a mail reached only some |
| `mail_file_unsent_days` | 90 | 7 to 365 | days a file that was attached and never sent is kept |
| `mail_files_per_person_day` | 200 | 1 to 5000 | files one person puts into mails in a day |
| `mails_with_files_per_person_day` | 200 | 1 to 5000 | mails with files one person sends in a day |
| `mail_take_files` | 0 | 0 to 1 | a tick box: files of arriving mails are kept here and the mail has links; see [files in mails](../../docs/guides/files-in-mail.md) |
| `mail_put_links` | 0 | 0 to 1 | a tick box: the mail server puts the links of sent files into the mails; as above |
| `mail_refuse_files` | 0 | 0 to 1 | a tick box: a mail to outsiders with attached files is refused; as above |
| `mail_refuse_files_inside` | 0 | 0 to 1 | a tick box: a mail to colleagues with attached files is refused; as above |
| `mail_may_attach` | empty | at most 50 mail logins | services that may still attach files for colleagues; see [files in mails](../../docs/guides/files-in-mail.md) |
| `mail_refuse_programs` | 1 | 0 to 1 | a tick box: an arriving mail with a program or script attached, also in a zip, is refused; it needs the mail server's filter, not `mail_take_files` |
| `inside_mail_on` | 0 | 0 to 1 | a tick box: mail between colleagues follows `inside_mail`; see [mail between colleagues](../../docs/guides/mail-between-colleagues.md) |
| `inside_mail` | Restrict | Allow; Allow with a warning; Restrict; Restrict, except some people | what happens to a new mail that goes only to colleagues |
| `inside_mail_designations` | empty | at most 100 designations | who may still write, for the last choice |
| `mail_files_gb_hour` | 20 | 1 to 500 | the most the mail server may hand over in one hour, in GB |
| `mail_check_inside_links` | 0 | 0 to 1 | a tick box: a link that opens only for our own people is refused in a mail to outsiders; as above |
| `mail_picture_max_kb` | 300 | 20 to 2000 | the largest picture inside a text that may stay in the mail; as above |
| `link_after_delete` | 0 | 0 to 1 | a tick box: on, a link goes on when its file is deleted in Drive; off, it stops. The sent version is kept either way |
| `sent_folder_hour` | 2 | 0 to 23 | the hour of the day when sent files are copied out of deleted folders |
| `erp_mail_links_per_person_day` | 500 | 1 to 10000 | links one person sends with ERP mails in a day (counted apart from `links_per_person_day`) |
| `erp_attachment_max_mb` | 25 | 1 to 2000 | the largest file attached to an ERP record, in MB (it passes through the server's memory) |
| `erp_attachments_per_person_day` | 200 | 1 to 5000 | files one person attaches to ERP records in a day |
| `erp_report_in_text` | 1 | 0 to 1 | the table of a scheduled report stands in its mail (1) or only in its file (0); the file is a link in any case |
| `erp_mail_waiting_alert_minutes` | 60 | 10 to 1440 | minutes a mail of the ERP waits for its files before it is told |
| `erp_mail_give_up_days` | 7 | 1 to 30 | days it waits before it is given up and its sender told |
| `erp_mail_refused_days` | 30 | 1 to 365 | days the files beside a refused mail stay in the database |
| `file_request_auto_per_day` | 3 | 0 to 20 | automatic file requests to one sender in a day; 0: only by click (P397) |
| `file_request_max_mb` | 100 | 1 to 500 | the largest file a sender may upload, in MB; never above the scanner's own limit |
| `file_request_days` | 7 | 1 to 30 | days a file request stays open |
| `file_request_reminders` | 2 | 0 to 2 | reminders of a file request; 0: none |
| `file_request_reminder_hours` | 24 | 12 to 168 | hours before each reminder |
| `file_request_waiting_max_mb` | 5000 | 500 to 100000 | space for files that wait for the virus scanner, together, in MB |

| Setting | Default | Limits | What it is |
|---|---|---|---|
| `maker_roles` | System Manager, HR Manager, Accounts Manager | 1 to 20 existing roles, one a line | who may make links |
| `sensitive_words` | aadhaar, aadhar, pan card, passport, voter, driving licence, driving license, salary, payslip, pay slip, form 16, bank, cheque, statement | at most 100 lines of 60 characters | a file whose name or folder carries one always asks for the one-time code |
| `notice` | "We record the date, time, network (IP) address and browser of every opening and every download of this link." | one line of at most 500 characters, no `<` or `>` | the line above the Download button |
| `chat_refused_types` | apk, bat, cmd, com, dll, exe, hta, jar, js, lnk, msi, ps1, scr, sh, vbs | at most 100 lines of 12 characters | file endings chat does not take (programs and scripts), without the dot |
| `erp_record_types` | empty | at most 200 existing record types, one a line | the ERP record types whose attachments are kept in Drive |
| `company_mail_domains` | empty | at most 20 domains, one a line | our own mail domains; a recipient at any other is outside the company |
| `public_mail_domains` | gmail.com, outlook.com, yahoo.com and others (`rules.PUBLIC_MAIL`) | at most 300 lines of 100 characters | mail providers anybody can have an address at: the code goes to the recipient only, never to a colleague |
| `legal_reasons` | empty | at most 30 lines of 140 characters | the legal reasons for a full copy by mail (the lawyer confirms them) |

Fixed in code: the secret's length (256 bits), the code's length (6 digits), the user agent's cut (200
characters), the memory a file may use on its way through (8 MB; above that a temporary file, deleted when the
answer is sent), the chat folder's name (`Chat (rooms)`), the company chat space's name ("Chat files"), the
preview's size (256 pixels), a kept file name's length (120 characters), and that a chat link lives `link_days`.
The company chat space's Drive id is written into File Link Settings at its first use (a hidden field).

On a test copy (`cloud_test_copy`) all mail is muted. The one-time code's mail alone goes out there, through the
test account of the onboarding forms (`cloud_test_form_smtp`), marked "[TEST]", and only to the addresses listed in
the site setting `cloud_test_mail_to` (a list; empty by default, so nothing goes out). Another address answers
`mail_failed`.

## The site's time zone

A link and its code end in real time (owner, 27 December 2026; `times.py`): `ends_utc` and `code_ends_utc` decide, and another
time zone in System Settings moves neither. `valid_until`, `valid_text` and `expires_at` give the same moment in the site's
time, in the form they always had.

- **Update:** the patch `link_times` gives every link its UTC end; none ends sooner or later, and one that is over stays
  over. Between the deploy and `bench migrate` links and codes work as before the update. Do not change the zone in that time.
- **Rollback:** the older version reads `expires_at` and `code_expires_at`, which are still written, so links and codes go
  on working. A link it makes gets its UTC end from the hourly job after the next update.

## What is kept, and what is not

- Kept: the link, its proof, the download record. Nothing deletes them (no clean-up job yet: how long network
  addresses are kept is for the lawyer, P182).
- Kept for the mail archive's keeping time: a copy of a sent file that was deleted in Drive (the space "Mail files"), and the
  records **Sent File** and **Sent File Rescue**.
- Never kept by this module otherwise: the file's content, the link's secret, the one-time code. The code necessarily
  travels in the mail to the recipient; Frappe's own mail queue keeps a sent mail until its usual clean-up. A code
  is useless without the link, ends after `code_minutes` and works once.
- Never answered, shown or logged: Drive's address, the store account's token, a space's id; to a visitor of
  the link page also not the file's path. The bot's token goes to the chat server only.
- A file sent in chat stays in Drive when its message is deleted and when its link ends or is withdrawn; nothing
  here deletes a file.
- Mail and ERP records: kept are the pointers, the Full Copy Records and the files in Drive (a removed
  attachment's file stays). A link's address is in the mail that carries it, so Frappe keeps it with the mail's
  text. A full copy sent from the ERP is, by its nature, a copy in the mail queue and the mail archive. A file
  written to Drive whose request then fails leaves an unused file in the ERP records space.

## Tests

- `tests/test_file_links.py` (fake Frappe; Drive stood in for at `drive_files._propfind` and `_open`, or at
  `requests`): the rules and every setting's range; a wrong, ended, revoked, locked and used-up link; the download
  count; the one-time code (sent to the address on the link, once, in its time, tries and lock); a file changed
  after the link was made, and "always the latest"; the secret and the code kept nowhere in clear; Drive's
  address, token and the file's place in no answer, page or log; a link for a file the person may not read; the
  maker roles; the record written once and never changed; the rate limits; the feature switch; the proxy routes;
  the settings record and its owner-only numbers.
- `tests/test_chat_files.py` (the same small Frappe; Drive stood in for at `drive_files._propfind`, `_open`,
  `_put`, `_folders` and the photo store's `create_space` and `read_file`, or at `requests`; the chat server at
  the bot's `send`): where a room's files are kept, and that no site folder can be the chat folder; a file outside
  a person's own folders neither described, fetched nor sent; a room the person is not in (never joined, only
  invited, left, a room the bot is not in, no chat name); a file sent in chat opened by the room and by nobody
  else, not by browsing and not through the link page; an ended, a withdrawn and a changed link; the record of
  the room and of who opened; the upload's size limit, type list, empty and missing file; never writing over a
  file; the fetch and send limits; Drive's address, its token, a space's id and the bot's token in no answer, kept
  answer or log; the feature switch; the records' new fields. A large file in parts (`InParts`): the parts add up to
  the file and resume from any part; each part checks the person's folders, its start and the version; a file
  changed between parts, above `part_file_mb`, or Drive down; the parts limit apart from whole files; one Access
  Log row per person and file version an hour; and at the wire, Drive asked by `Range` and `If-Match` and only an
  exact 206 range passed on.
- **Not tested here for chat and the project's space, to prove on the test site:** a real upload from the phone
  (multipart through the proxy and Frappe, up to `chat_upload_mb`); Drive's `PUT` with `If-None-Match: *` and the
  folder `Chat (rooms)` (a bracket in a path) at the pinned version; the company chat space being made; the bot's
  two reads against the real chat server, in a site room, a department room, a head-office room and a chat
  between two people; the message as Element Web and the phone app show it, and the address opened from the
  Desk's chat screen; Drive's preview of a chat photo; Drive's `Range` and `If-Match` on a real large file at the
  pinned version (206 with `Content-Range`, 412 for a changed file), and a resumed download on a phone over a weak
  signal; the Access Log rows appearing after Frappe's flush; that the document worker leaves both places alone; the real
  request log (the same ID with another file); two people opening the same large file at once.
- `tests/test_mail_erp_links.py` (the same fake Frappe and Drive; Frappe's mail and upload calls and its PDF
  maker stood in for): one link for a mail or one for each recipient; a sensitive file always with its code and
  never to a hidden recipient; a link or a read-back for a file or record the person may not read; a Drive-kept
  attachment never left on an ERP mail; the document's PDF as a link or attached, by the setting; the full copy
  and its record; an attached file in Drive with its pointer, and its read-back (changed, gone, Drive down); the
  upload call left to Frappe unless the record type is listed; the limits; both switches; Drive's address, token
  and the file's place in no answer, mail or log; the settings' ranges.
- **Not tested for mail and ERP records, to prove on the test site:** a mail sent from the Desk's own dialog
  (the arguments Frappe really sends, the links in the received mail); the PDF made in the request (time, the
  sender's print permission, letterheads); an upload from the Desk's attachment dialog, in pieces, and what the
  sidebar and the timeline then show (Frappe's own file row with an address under `/api/method/`, whether it
  keeps it private, the comment's link); opening an attachment from the sidebar; deleting it; a real Drive space
  made by the store's account and a file of 25 MB; a mail queued while Drive is down.
- **Not tested here, to prove on the test site:** the real Drive at the pinned version (the PROPFIND properties
  `oc:fileid` and `oc:checksums`, a streamed GET with the app token); that Frappe passes a streamed answer
  through and closes the temporary file; the page in real browsers and on a phone, with a large file; the mail
  with the code; the visitor's address through the proxies; the routes on the production proxy; a link while the
  store's token is being renewed.

## Licenses

- ownCloud Infinite Scale — Apache-2.0 — https://github.com/owncloud/ocis
- Frappe Framework — MIT — https://github.com/frappe/frappe
- Synapse — AGPL-3.0 — https://github.com/element-hq/synapse (asked through its client interface only)

This module's code was written with AI assistance (Claude Code); the maintainers review and test it before use.
