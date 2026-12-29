# Files and links

One home for files and the links that replace copies (owner, 4 December 2026; P181, P182, P17, P20).

**Built (5 December 2026, server side, not yet on the test site, off unless switched on):** our own link page
(P182), the Drive file functions under it (P181), a file sent in chat kept in Drive with a link only the room
opens (P181, P73, P106), and a project's Drive space for the phone app (P74); a file in a mail as a link,
documents mailed from the ERP carrying links, files attached to ERP records kept in Drive, and the full copy by
mail for a legal reason (P17, P20). Built 29 December 2026: the computer chat sends its files to Drive, and the chat
server can refuse other uploads (off). **Planned, not built:** Telegram, the screens in the Desk and the phone app, the locked sent version,
incoming mail attachments through Paperless, moving existing ERP attachments to Drive. Each
part below says which it is.

## 1. What it is for, and who uses it

| Role | Uses it for |
|:--|:--|
| Everyone who sends a file (in chat, mail, ERP or Telegram) | sending a link instead of a copy (built: a link to a file in a project's Drive space, for people with a maker role) |
| The recipient (outside or inside the company) | opening the link page, passing the one-time code for a sensitive file, downloading |
| Everyone with a chat name (built, server side) | sending a file into a chat room they are in: one already in a project's Drive space, or one from the phone; opening the files sent in their rooms |
| Everyone on a site (built, server side) | reading the folders of their own sites in the project's Drive space, in the phone app |
| The maker, and the admin | seeing who opened and downloaded, and withdrawing a link |
| A person who mails a document from the ERP | the mail carries links to the document's PDF and its Drive-kept attachments (built) |
| A person who attaches a file to an ERP record of a listed type | the file is kept in Drive; the record shows it as before (built) |
| Admin | the settings: how long links last, downloads, the code, limits, who may make links, sensitive words, the notice, the chat upload's size and refused file types; the record types kept in Drive, our own mail domains and the legal reasons for a full copy |
| Owner | the one-time code's minutes and tries (security numbers) |

## 2. Setting it up from scratch

1. **Drive and the store's account** are set up as in [Drive and work photos](drive-and-work-photos.md) (site
   config `drive_store`). The link page reads files with that account; nothing new is added to it.
2. **Mail:** the site can send mail (the one-time code goes by mail).
3. **Proxy:** the four routes `cloud-native-file-link-*` of `deployment/config/proxy/cloud-native-clients.yaml`
   are on the proxy: `GET /file-link` and `POST` `look`, `send_code` and `download` of
   `erpnext_drive_integrations.file_links.public` pass without a sign-in; nothing else does.
4. **Migrate**, then open **File Link Settings** in the Desk (admin): set the link life (default 30 days), the
   downloads (default 5), who may make links (`maker_roles`), the sensitive words and the notice. The lawyer
   confirms the notice's wording. The owner sets the code's minutes and tries (defaults 10 and 5).
5. **Switch it on:** site config `cloud_features.file_links` = `true` (private profile), render and redeploy
   the ERP stack. Until then every call answers `not_available`.
6. **Check on the test site before production:** a file in a project's Drive space; make a link; open it in a
   private browser window; download; then an ended, a revoked and a used-up link, a sensitive file with its code,
   and a file changed after the link was made. See the SOP [sending a file by link](../sop/file-links.md).
7. **For files in chat:** the chat stack and the bot are set up as in [Chat](chat.md) (site config `chat_rooms`,
   and `chat_spaces` for the head-office rooms); every person has a chat name. Nothing else is set: the folder
   `Chat (rooms)` of a project's space and the Drive space "Chat files" are made at their first use by the
   store's account. Keep both out of the document worker, as the photo spaces. An upload above 25 MB needs the
   site's `max_file_size` and the proxy's request size raised together with `chat_upload_mb`.
8. **Check files in chat on the test site:** send a photo from the phone into a site room and into a head-office
   room; find one original in Drive and none in the chat store; open it as another member; be refused as a person
   outside the room; withdraw the link and be refused.
9. **Drive for the app** (owner, 5 December 2026): Drive accepts the app's own sign-in token for a person's own
   files and the spaces they are a member of; that is set in the Drive stack and the sign-in service, not here
   (planned, P74). The business system's calls take its own token.
10. **Mail and ERP records (P17, P20):** follow the SOP
    [ERP attachments in Drive and links in ERP mail](../sop/erp-attachments-and-mail-links.md): switch on
    `cloud_features.erp_mail_links`, then list the record types in `erp_record_types`. For full copies, fill
    `company_mail_domains` and, with the lawyer, `legal_reasons`
    ([legal copy by email](../sop/legal-copy-by-email.md)); while either is empty no full copy is possible.
11. Planned, when built: the keeping period of sent versions (default 7 years).

## 3. The workflow

**Built: a link to a file in Drive.**
1. A person with a maker role names a file in one of their own site folders of a project's Drive space, says who
   it is for, and optionally the recipient's mail address, the days, the downloads and "always the latest"
   (`make`). The business system reads the file once for its SHA-256 and size and writes the link. The answer
   carries the address (`https://<ERP host>/file-link#<secret>`) and the line "This link is valid for 30 days,
   until <date>."
2. The person sends the address to the recipient themself (mail, chat). One link is for one recipient.
3. The recipient opens the address. The page shows the file's name and size, until when the link is valid, and
   the notice that openings and downloads are recorded.
4. For a sensitive file (or when the maker asked), the recipient presses "Send me the code", gets a 6-digit code
   by mail at the address on the link, and types it.
5. The recipient presses Download. The business system checks the link and the code, reads the file from Drive
   with the store's account, checks its fingerprint against the proof, and hands it over.
6. The maker (or the admin) reads the download record (`record`) and may withdraw the link (`revoke`).

**Exceptions (built):**
- The link's time has passed, it was withdrawn, or its downloads are used up: the page says so and hands nothing
  over. The maker makes a new link.
- A wrong code is counted; after `code_tries` wrong codes in a row the link locks for good. The maker makes a new
  link.
- The file was changed in Drive after the link was made: refused (`file_changed`), unless the link says "always
  the latest". The maker makes a new link for the new version.
- The file was moved or deleted in Drive, or Drive cannot be reached: the page says so; nothing is counted.
- A request sent twice (a lost answer) makes one link: the same request ID answers the same link.

**Built (server side): a file sent in chat.**
1. In a chat room, a person attaches a file. The phone app either names a file that is already in a project's
   Drive space (`chat_link`: the person may read it; nothing is copied) or uploads the file (`chat_upload`).
2. The business system asks the chat server, through its bot, whether the person is in that room now. An uploaded
   file is kept in the room's folder in Drive: a room of a site with a project in that project's space under
   `Chat (rooms)/<room address>/<year-month>/`; every other room in the Drive space "Chat files" under
   `<space>/<room>/<year-month>/`.
3. The business system writes an inside link (a File Link sent through "Chat", with the room) and answers the
   message. The app posts it in the room: the file's name and size, the address and the line "This link is valid
   for 30 days, until <date>." The chat server gets no file.
4. A person in the room opens the file (`chat_file`): the business system checks the sign-in, the room, the link
   and the file's fingerprint, and hands it over. Staff sign in as usual; there is no code. A picture shows a
   small preview made by Drive.
5. The sender (or the admin) sees who opened it (`record`) and may withdraw the link (`revoke`).

**Built: the same in Chat on a computer** (Desk, thin client, Windows client). A person attaches, drops, pastes or records as before, with the
same progress bar and Cancel. The Desk's page sends the file; the chat shows a picture, a file's name and size, or a voice message to play,
and opens it from Drive. No address is shown on the computer. The message carries one for apps that do not draw files yet: the phone app shows
its text, address included. Where the feature is off, or somebody of another server is in the chat, a file goes to the chat server as before.

**File cards in Chat on a computer** (owner, 29 December 2026: "if you can make the link look like a thumbnail of the file"; Chat's side is built,
it is joined together with the business system's calls `cards` and `picture`). A file in a chat shows its small picture or an icon for its kind, with
its name and size.
- When a chat is opened, Chat asks for the files shown, up to 50 in one call, and again at every opening. The name and size are the business
  system's, no longer the sender's word.
- A picture is asked for only when the business system says there is one, one after the other, and only while the card is on the screen. The same
  file in two places is asked for once. A busy server is asked again up to 8 times, after the
  other files waiting; then the icon stays.
- A file the person may not open shows the reason under it and no picture. When it could not be found out, no refusal is shown; Chat asks again after
  15 seconds and after one minute.
- A file without a picture (a sensitive one, for example) shows the icon to its sender too.
- Pictures are in the page's memory only, at most 200. They are dropped at sign-out, and a file's own when the person may no longer open it.
- Without an answer the card shows the name and size from the message, with the plain icon; opening works as before. A voice message has no card.

**Built: a chat the business system is not in,** such as a chat between two people. The app names the people of the chat (`people`), and
only they and the sender open the file, by their accounts, wherever its message goes. The business system cannot check the names against the
chat: who shares decides with whom, as with a mail. The file is kept in "Chat files" under `Between people/<year-month>/`. Somebody without an
active account is left out; alone in a chat, or when nobody is left, only the sender opens it.
**Not as agreed on 4 December 2026** ("only the people in the room open its files"): here somebody who joins later does not open older files,
and somebody who leaves still does, because the business system cannot ask who is in the chat.
What the file is and who may open it is content of a private chat: the lists of links and their records show an administrator only that somebody
sent a file in a private chat, and when; not its name, size or fingerprint. The sender sees them and who opened it. The Error Log holds neither
the file's name or place nor the chat or its people, for any file sent in chat.

**The business system leaves a room it was in:** the files sent there open for nobody (`room_unknown`) until it is back. A file sent meanwhile
goes to the people in the room by name, as above, and stays bound to them.

**The end of a file in chat:** `chat_link_days`, 30 days as every link (4 December 2026). 0 = no end, also for the files sent before, those that
had already ended included; withdrawn ones stay withdrawn. When a number is set again, a file sent before 0 ends on its first date, and one
sent while it was 0 has no end. The line "valid for 30 days" in a message already sent does not change; the computer does not show it.

**When something is down:** a file is sent or it is not. Without a word for two minutes the sending ends and Element says that it failed; a
voice message stays to be sent again. A repeat may leave the first copy in Drive, unused.

**Built: the scan.** An uploaded file is checked for viruses before it is kept: infected (`infected`) or not checked (`not_scanned`) is refused.
Two files at once are scanned in one server process, others wait 20 seconds; so a scanner that hangs (45 seconds each) does not hold every request.

**Exceptions (built):**
- A person who is not in the room (never joined, only invited, left, removed) neither sends into it nor opens its
  files, also not with the address. Someone who leaves a room loses its files from that moment.
- A chat the bot is not in, and the app names nobody: files cannot be sent there (`room_unknown`).
- The link ended or was withdrawn, or the file was changed, moved or deleted in Drive: refused, and the refusal
  is on the download record.
- A deleted chat message leaves the file in Drive; so does an ended link.
- A file larger than `chat_upload_mb`, an empty file, or one of a refused type (`chat_refused_types`) is not
  taken.
- The chat server or Drive cannot be reached: the person is told to try again; nothing is half kept (a file
  written to Drive whose link could not be written stays in the room's folder, unused).

**Built (server side): a project's Drive space in the phone app.** The app asks which projects and site folders
the person may open (`places`), lists a folder (the photo store's `files`), reads one file's details (`details`)
and fetches it (`fetch`). Only the folders of the person's own sites open. A person's own files and the spaces
they are a member of are read by the app at Drive itself, with its own token.

**Built (server side): a large file in parts (P244, #225 need 11, 13 December 2026).** A file too large to fetch whole
(`max_file_mb`), or any file over a weak signal, comes to the phone in parts:
1. The app reads `details`: the file's `size`, `version` and the length of one part (`part_bytes`).
2. It calls `fetch` with `start` = 0 and `version`, then with `start` at the end of what it holds, until the file is
   complete, and checks each part against its `X-Part-SHA256` and the whole against Drive's own checksum
   (`X-File-Checksum`).
3. After a lost signal it goes on from the first byte it does not hold; nothing is fetched twice.
4. Each part checks the person's site folders again, and Drive hands over exactly that range of that version. A
   file changed in between is refused (`file_changed`): the app starts again. A file above `part_file_mb` is
   refused (`file_too_large`). Parts are counted per person and hour (`parts_per_person_hour`); opening a file in parts also counts as
   one file opened (`fetches_per_person_hour`), a resumed download does not. A very large file can take more than
   an hour: with `part_mb` 1, a 1000 MB file needs 1000 parts, above the default 600 an hour; the app waits and
   goes on in the next hour.
5. The first opening of a file version by a person in an hour, whole or in parts, is written in the Access Log.
A PDF preview of office files is not built (OWNER-AGENT: later).

**Built: a file in a mail being written (P17).**
1. In a mail client, the person picks a Drive file they may read and names the mail's recipients (`mail_links`).
2. An ordinary file gets one link for the mail's recipients. A sensitive file, or one the sender asks a code for,
   gets one link for each recipient: the code goes to that recipient's own address.
3. The answer carries each address and the validity line, and both as ready lines for the mail. The link keeps
   that it went by mail, and to whom.

**Built: a document mailed from the ERP (P17, P20).**
1. In the Desk, a person opens a record's mail dialog, ticks attachments and "attach document print", and sends.
2. Every ticked attachment that is kept in Drive is taken off the mail and goes as a link under the text. With
   `erp_mail_print_as_link` on (default), the document's PDF is made, kept in Drive with the record as a "Sent
   document", and goes as a link too.
3. A file still on the ERP's disk stays attached as before.
4. The recipient opens the link page as above; a salary, bank or ID document asks for the one-time code.

**Built: a file attached to an ERP record (P20).**
1. A person attaches a file to a saved record of a type on the admin's list, in the Desk's attachment dialog.
2. The file is written to Drive (the company space "ERP records", folder `<record type>/<record>/`) and the
   record keeps a pointer: the place in Drive, the name, the size and the SHA-256. Nothing is kept on the ERP's
   disk. The record's attachment list shows the file as before.
3. Opening it checks that the person may read the record, reads the file from Drive, compares it with the
   pointer and hands it over as a download.
4. Deleting it in the Desk takes it off the record; the file stays in Drive.

**Built: a full copy by mail (P17).** Only to recipients outside the company, with a reason from the admin's
list and a note; it is recorded (Full Copy Record). See the SOP.

**Exceptions (built, mail and ERP records):**
- A sensitive file and a hidden (Bcc) recipient: refused (`sensitive_bcc`); send that person their own mail.
- More recipients or files than one mail allows: refused; send it in parts.
- A person names a file of a record they may not read, or mails a record they may not mail: refused, nothing is
  sent.
- The file in Drive is no longer the one that was attached: not handed over (`file_changed`); tell the admin.
- Drive cannot be reached: the attachment, or the mail, is refused with "try again"; nothing half-done is kept
  on the record.
- A record type that is not listed, a field's own file, a file attached before the record is first saved: Frappe
  keeps it on the ERP's disk as before.

**Ways a full copy can still leave (not closed yet):**
- **Mail written in the webmail or the phone app's mail client.** The webmail's Files picker still attaches the
  file itself (up to 25 MB), and nothing on the mail server refuses an attachment. The call `mail_links` is there
  for both clients to use; using it is their screens' work.
- **Other mails the ERP sends.** Only the Desk's mail dialog is covered. Notifications that attach a print,
  scheduled reports by mail, payslip mails and any other code that sends mail with a file do not pass through it.
  Frappe's setting "attach a view link" adds its own public link to a print.
- **Files that are still on the ERP's disk** stay attached to a mail: record types not on the list, attachments
  from before, a field's own file, a file attached before the record was first saved.
- **By hand.** A person who may read a file can download it and attach it to any mail.
- **Other links.** Drive's own public links are off (below), but one made before still opens. Frappe's public files are not
  switched off: see "Files anybody can open in the ERP" below.

**Drive's own public links are off (built 29 December 2026; not yet on the test site).** Such a link opened for whoever had it,
without our page, its code and its record.
- **Nobody can make one,** the administrator included, in the browser, with Drive's programs or with a call of one's own. In the
  sharing panel the part "Public links" is gone, and so is "Shared via link" on the Shares page.
- **What stays:** sharing with colleagues inside Drive, "Copy permanent link" (it opens only for somebody who may see the file),
  the office editor's way to the files, and our own link page, which reads the file with the store's account.
- **To send a file outside,** use our own link (the workflow at the top).
- **Links made before still open,** and their maker no longer sees them listed in the browser. How many there are:
  `python3 integrations/drive/count_links.py <Drive's data folder>` on the server prints numbers only. **Proposal, not built,
  the owner decides:** count first; when there are any, close them at Drive's front door, for everybody and without deleting
  anything: `/s/`, `/dav/public-files/`, `/remote.php/dav/public-files/`, and every address with a `public-token` in it or in the
  request's headers. Taking that rule away opens them again. The other way is to leave them until their makers delete them.
- **Back on:** the setting `CI_DRIVE_OCIS_OCIS_ENABLE_PUBLIC_SHARING` = `"true"`, render, restart Drive and then the editor
  bridge ([SOP](../sop/editor-bridge-after-drive-restart.md)). Nothing is lost meanwhile.

**Files anybody can open in the ERP (Frappe, no change made; listed 29 December 2026 from the versions we pin).** A file whose
"Private" is not ticked lies under `/files/` and opens without a sign-in for whoever has its address. The upload window ticks
"Private" by itself, except for files added to these records: Item, User, Communication, Email Account, Letter Head, Web Page.
Anybody may also take the tick away. Our own code makes no public file. Frappe has a switch for the tick, "Only allow System
Managers to upload public files" (System Settings); it is not set by us.

**Planned, not built:**
1. A file received in mail, ERP or Telegram is saved to Drive; documents are processed by Paperless (a picture
   only when ticked "This is a document").
2. Sending a file on to someone outside creates a link per recipient on our page, with the validity line under
   it (built for a file in a project's space, `make`, and for the recipients of a mail, `mail_links`; planned
   from chat to someone outside).
3. The chat server's refusal of a file uploaded to it directly is built and off (`CI_CHAT_CONFIGURE_DIRECT_FILES`, `on`). Switched to `off`
   it stops files from any app that still uploads there: today only an app that is not ours, and a chat with people of another server. The
   phone app, the bot and the Telegram bridge send no files through the chat server. Pictures of people and rooms stay.
4. The send record and the locked sent version stay for the keeping period after the link ends.

Planned exceptions: without signal a file waits encrypted on the phone for at most one day (the phone app).

## 4. The rules (logic)

| Rule | Decided | State |
|:--|:--|:--|
| Drive is the one home; links, not copies | owner, 4 December | the Drive file functions are built; the rest is planned |
| Full documents by mail only where legally required; not negotiable | owner | built for the ERP's mail dialog and as a call for mail clients; see "Ways a full copy can still leave" |
| Every size goes as a link in mail; small signature images stay | owner; images: agent proposal | built as a call (`mail_links`) and for the ERP's mail dialog; the mail clients' screens are planned. Images inside a mail's text are not touched |
| Mails the ERP sends follow the same rule | owner | built for the Desk's mail dialog (`cloud_features.erp_mail_links`); other mails of the ERP are open |
| In a mail, an ordinary file gets one link for the mail's recipients; a file with a code gets one link for each recipient, and none for a hidden recipient | agent default, 5 December (the plan said one link per recipient; recipients of one mail read the same text) | built |
| The PDF of a mailed ERP document goes as a link too, kept in Drive as what was sent; the admin may leave it attached (`erp_mail_print_as_link`) | agent default, 5 December | built |
| A document mailed from the ERP needs the ERP's permission to mail the record, not a maker role; its links count apart (`erp_mail_links_per_person_day`) | agent default, 5 December | built |
| A full copy: outside recipients only, a reason from the admin's list, a note; recorded | agent proposal, owner "go" (4 December) | built; the reasons wait for the lawyer, so the list starts empty |
| Who is outside: an address whose domain is none of `company_mail_domains` | agent default, 5 December | built |
| Files attached to ERP records live in Drive; the record keeps a pointer | owner (P20) | built for the record types in `erp_record_types` (the list starts empty); existing attachments are not moved |
| ERP files sit in one company space that only the store's account reaches, in `<record type>/<record>/`; they are read only through the ERP record's permission | agent default, 5 December | built |
| A file changed in Drive after it was attached is not handed over | agent default, 5 December | built |
| Chat files only in Drive; other upload routes refused | owner; refusal: agent proposal, owner "go" | built on the business system's side (`chat_link`, `chat_upload`); the chat server's refusal of other uploads is built, off |
| Only the people in the room open its files; deleting a message does not delete the file | agent proposal, owner "go" | built: an inside link, checked against the room at every opening |
| A room's files are kept in its project's Drive space; rooms without a project use a company chat folder arranged by space and room | agent proposal, owner "go"; the folder names: agent default, 5 December | built (`inside_rules.chat_home`) |
| A file sent in chat needs no maker role: a place in the room, and for a file from Drive the right to read it | agent default, 5 December | built |
| A link in chat ends like every link (`link_days`), counts no downloads and asks for no code; the sender or the admin withdraws it | owner (every link expires, inside too; staff sign in); the rest: agent default, 5 December | built |
| The exact version is opened; a changed file is refused unless the sender said "always the latest" | agent default, 5 December | built |
| Drive accepts the app's own sign-in token; the business system only opens project spaces, by the photo store's rule | owner, 5 December | the business system's calls are built; Drive's side is planned |
| Programs and scripts are not taken into chat | agent default, 5 December | built (`chat_refused_types`) |
| A large file of a project's space reaches the phone in parts (`fetch` with `start` and `version`); each part checks the person's folders and the version again; 4 MB parts, files up to 1000 MB, 600 parts a person an hour by default (settings) | MD's need 11 on #225 (everything works in the phone app); numbers: agent default, 13 December (OWNER-AGENT: the numbers, and whether the cap stays above `max_file_mb`) | built (server side) |
| Opening a project-space file through the business system is written in the Access Log, once per person, file version and hour | agent default, 13 December (OWNER-AGENT: once an hour, or every part) | built |
| A PDF preview of office files for the phone | MD's plan (R28) | OWNER-AGENT: later; not built |
| ~~Chat server keeps chat photos~~ (29 November) | replaced 4 December | |
| ~~Mail links only over 200 KB~~ (24 November) | replaced 4 December | |
| Videos at most 60 seconds, 720p | P106 | planned in the phone app; the server checks only the size (`chat_upload_mb`) |
| Every link expires, inside too; default 30 days, at most 365 by setting | owner; numbers: agent proposal | built |
| A link and its code end in real time: another time zone in System Settings moves neither | owner, 27 December 2026 | built: `ends_utc` and `code_ends_utc` (`file_links/times.py`). People read `expires_at` and the answers in the site's time; after a change of the zone the list in the Desk follows within the hour |
| The validity line ("valid for N days, until <date>") | owner; the date: agent | built in the answer (`valid_text`), in the chat message (`message`) and in the lines for a mail (`mail_links`) |
| IP address, time and browser recorded, and said on the page above the Download button | owner | built; the wording and the keeping time wait for the lawyer (P182) |
| No password for ordinary files, a one-time code for sensitive ones | owner | built; the code goes by mail only (Telegram is planned) |
| A sensitive file is one whose name or folder carries a word of the admin's list; its code cannot be switched off | agent default, 5 December | built |
| Code valid 10 minutes, 5 tries, then the link locks for good | agent proposal, owner "go"; the lock for good: agent default, 5 December | built |
| One link per recipient | agent proposal, owner "go" | built |
| A link allows 5 downloads by default | agent default, 5 December | built |
| The proof is the SHA-256 and size when the link was made, checked before every download; a changed file is refused; "always the latest" is the maker's choice per link, off by default | agent default, 5 December | built |
| The download record is written once and never changed or deleted | owner (the send record nobody can edit) | built |
| The file passes through the business system; Drive's address and token never reach the visitor; Drive's own public links and their passwords are not used | agent default, 5 December | built |
| Drive's own public links are off, for everybody and every program; sharing with colleagues stays. Replaces "all Drive users may make them" (P127, 30 November) | owner, 29 December 2026 ("build all five") | built, `OCIS_ENABLE_PUBLIC_SHARING`; links made before still open, see the proposal above |
| The secret is in the address's fragment and kept only as a keyed hash | agent default, 5 December | built |
| Who may make links is a list of roles (default: admin, HR Head, Accounts Manager), and only for a file the person may read | agent default, 5 December | built |
| Locked sent version kept 7 years | agent proposal, owner "go" | planned: see the open point below |

## 5. In the code

| Part | Where |
|:--|:--|
| The rules, without Frappe | `erpnext_drive_integrations/file_links/rules.py` |
| The service | `erpnext_drive_integrations/file_links/service.py` |
| Signed-in calls (Desk, phone app) | `erpnext_drive_integrations/file_links/api.py` |
| The page's open calls | `erpnext_drive_integrations/file_links/public.py` |
| The page | `erpnext_drive_integrations/www/file_link.html`, route `/file-link` |
| A file in Drive: `resolve`, `stream`, `fingerprint`, `store` (P181) | `erpnext_drive_integrations/file_links/drive_files.py` |
| Files for signed-in people: a project's space, files in chat | `erpnext_drive_integrations/file_links/inside.py`, `inside_rules.py` (the room's folder: `chat_home`, `chat_path`; the message: `message`) |
| The room check | the bot's `membership` and `alias`, `erpnext_drive_integrations/chat_rooms/matrix.py` |
| Mail and ERP records: the rules, without Frappe | `erpnext_drive_integrations/file_links/mail_rules.py` |
| Links for a mail; the full copy | `erpnext_drive_integrations/file_links/mail_links.py` |
| A document mailed from the ERP | `erpnext_drive_integrations/file_links/erp_mail.py` |
| ERP attachments in Drive | `erpnext_drive_integrations/file_links/erp_files.py` |
| Records | **File Link**, **File Link Event** (the download record), **File Link Settings**, **Drive Attachment** (the pointer), **Full Copy Record** |
| Routes | `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-file-link-*`) |
| Tests | `tests/test_file_links.py`, `tests/test_chat_files.py`, `tests/test_mail_erp_links.py` |
| Drive's own public links off | `deployment/stacks/drive.compose.json`, checked by `check_drive_links` in `tools/prepare_runtime.py`; trial `integrations/drive/links_trial.py` |
| Upstream register | DRIVE-7b, DRIVE-7c, DRIVE-11, CHAT-13, FRAPPE-14, FRAPPE-37, FRAPPE-38, FRAPPE-39 in `docs/upstream-customizations.md` |
| Module README | `erpnext_drive_integrations/file_links/README.md` |

**Calls.** Signed in (`erpnext_drive_integrations.file_links.api`): `make` (POST, with a request ID), `mine`
(GET), `revoke` (POST, with a request ID), `record` (GET). Open, POST only
(`erpnext_drive_integrations.file_links.public`): `look`, `send_code`, `download`. Signed in, for a project's
space and files in chat (the same `api`): `places` (GET), `details` (GET), `fetch` (GET; with `start` and `version`
one part of the file), `chat_link` (POST, with
a request ID), `chat_upload` (POST, multipart, with a request ID), `chat_file` (GET); a folder is listed by the
photo store's `drive_store.api.files`. Mail (signed in, `api`): `mail_links` and `mail_full_copy` (POST, with a
request ID). ERP records (signed in, `erpnext_drive_integrations.file_links.erp_files`): `attach` (POST, through
Frappe's upload call), `attachments` (GET), `read` (GET). In front of Frappe's own calls: `erp_files.upload_file`
and `erp_mail.make`, which takes Frappe's arguments and `legal_copy`, `legal_reason`, `legal_note`. What each
takes and answers, and the content of the chat message, is in the module README.

**Refusal codes.** Signed-in calls: `not_available`, `not_signed_in`, `not_allowed`, `rate_limited`, `no_access`,
`path_invalid`, `file_not_found`, `file_too_large`, `drive_unavailable`, `for_whom_needed`, `email_invalid`,
`email_needed`, `contact_not_found`, `days_out_of_range`, `downloads_out_of_range`, `not_found`, `not_open`. Open
calls (answered as `{ok: false, code, message}`): `not_available`, `rate_limited`, `link_not_found`, `link_ended`,
`link_revoked`, `link_locked`, `download_limit`, `code_needed`, `code_expired`, `wrong_code`, `code_not_needed`,
`mail_failed`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`. A project's space and files in
chat, besides the signed-in ones: `room_invalid`, `room_unknown`, `not_a_member`, `no_chat_name`,
`chat_unavailable`, `file_needed`, `file_empty`, `name_invalid`, `type_refused`, `infected`, `not_scanned`,
`not_an_image`, `not_found`,
`part_invalid` and `file_changed` (`fetch` in parts), `log_unavailable` (`fetch`: the Access Log could not be
written; the app tries again); and
`chat_file` answers `link_ended`, `link_revoked`, `file_changed`, `file_gone`, `file_too_large` and
`drive_unavailable` as `{ok: false, code, message}`, so the refusal stays on the download record. Mail and ERP
records, besides those of the signed-in calls: `recipients_needed`, `too_many_recipients`, `too_many_files`,
`sensitive_bcc`, `legal_copy_not_set_up`, `legal_reason_needed`, `legal_note_needed`, `legal_copy_inside`,
`record_type_not_listed`, `record_not_found`, `file_needed`.

**Stack setting:** `CI_DRIVE_OCIS_OCIS_ENABLE_PUBLIC_SHARING`, default `"false"`, `"true"` or `"false"`; the owner decides, the
admin sets it in the private profile. Drive reads it at its start.

**Settings** (File Link Settings; the admin, except where it says owner):

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `link_days` | 30 | 1 to 365 | admin |
| `link_days_max` | 90 | 1 to 365 | admin |
| `downloads` | 5 | 1 to 100 | admin |
| `downloads_max` | 20 | 1 to 1000 | admin |
| `code_minutes` | 10 | 5 to 60 | owner |
| `code_tries` | 5 | 3 to 10 | owner |
| `codes_per_link_hour` | 5 | 1 to 20 | admin |
| `looks_per_address_hour` | 60 | 10 to 600 | admin |
| `looks_per_link_hour` | 60 | 10 to 600 | admin |
| `downloads_per_address_hour` | 20 | 5 to 200 | admin |
| `downloads_per_link_hour` | 20 | 5 to 200 | admin |
| `links_per_person_day` | 50 | 1 to 1000 | admin |
| `max_file_mb` | 100 | 1 to 2000 | admin |
| `fetches_per_person_hour` | 120 | 10 to 2000 | admin |
| `previews_per_person_hour` | 600 | 10 to 10000 | admin |
| `chat_link_days` | 30 | 0 (no end) to 3650 | admin |
| `chat_files_per_person_day` | 200 | 1 to 5000 | admin |
| `chat_upload_mb` | 25 | 1 to 500 | admin |
| `part_file_mb` | 1000 | 1 to 10000 | admin |
| `part_mb` | 4 | 1 to 32 | admin |
| `parts_per_person_hour` | 600 | 10 to 10000 | admin |
| `maker_roles` | System Manager, HR Manager, Accounts Manager | 1 to 20 existing roles | admin |
| `sensitive_words` | ID, salary and bank words (see the README) | at most 100 lines | admin |
| `notice` | the recording notice | one line, at most 500 characters | admin, with the lawyer |
| `chat_refused_types` | programs and scripts (see the README) | at most 100 lines | admin |
| `mail_recipients_max` | 20 | 1 to 100 | admin |
| `mail_files_max` | 10 | 1 to 50 | admin |
| `erp_mail_links_per_person_day` | 500 | 1 to 10000 | admin |
| `erp_attachment_max_mb` | 25 | 1 to 2000 | admin |
| `erp_attachments_per_person_day` | 200 | 1 to 5000 | admin |
| `erp_mail_print_as_link` | on; set to off on sites updated before P371, as it ran (owner, 23 December 2026; release patch `decided_settings_values`) | on / off | admin |
| `file_request_auto_per_day` | 3 | 0 to 20 | admin; see [file requests](file-requests.md) (P397) |
| `file_request_max_mb` | 100 | 1 to 500 | admin; as above |
| `file_request_days` | 7 | 1 to 30 | admin; as above |
| `file_request_reminders` | 2 | 0 to 2 | admin; as above |
| `file_request_reminder_hours` | 24 | 12 to 168 | admin; as above |
| `file_request_waiting_max_mb` | 5000 | 500 to 100000 | admin; as above |
| `erp_record_types` | empty | at most 200 existing record types | admin |
| `company_mail_domains` | empty | at most 20 domains | admin |
| `legal_reasons` | empty | at most 30 lines | admin, with the lawyer |
| `cloud_features.file_links` (site config) | off | on / off | admin, on the server |
| `cloud_features.erp_mail_links` (site config) | off | on / off | admin, on the server |

Open: Paperless's second copy, the "This is a document" tick, and the folder and permission rules for mail, ERP and Telegram (P181).

Open: when the chat server starts to refuse direct uploads (P181).

Open: the phone app shows the text of a file's message, with its address, until it draws files itself (P73).

Open: an upload through the business system is one request and cannot be resumed; whether the phone uploads to Drive itself and the business system then links the file is not decided (P74).

Open: Drive accepting the app's own sign-in token, and a person's own files with their quota, are set in the Drive stack and are not built (P74, P86).

Open: how long a file in chat opens there (`chat_link_days`); the file stays in Drive (P181).

Open: the pinned oCIS offers no call we know of that locks one version of a file for a keeping period, so the sent version is not locked yet; until it is, a changed file is refused and the proof is the fingerprint (P182).

Open: the legal reasons for a full copy wait for the lawyer; until the admin lists them no full copy is possible (P17).

Open (P17): whether a link in a mail to several recipients should be one each also for ordinary files (it would
show every recipient's link to all of them, or need one mail per recipient).

Open: incoming mail attachments through Paperless, and Paperless reading ERP attachments (P17, P20).

Open: how long network addresses are kept, and the notice's wording, wait for the lawyer; nothing is deleted yet (P182).

Open: the visitor's real address through our proxies is taken as the ERP reports it and must be checked on the test site (P182).

## 6. SOPs and related guides

SOPs [sending a file by link](../sop/file-links.md), [legal copy by email](../sop/legal-copy-by-email.md),
[ERP attachments in Drive and links in ERP mail](../sop/erp-attachments-and-mail-links.md). Guides [chat](chat.md), [mail](mail.md), [Drive](drive-and-work-photos.md),
[documents](documents-dms.md).

AI-assisted by Claude Code.

## Release 1 in the phone app (owner, 6 December 2026)

- `file_links` is switched on in the production batch after the test checks; the admin adds `drive` to the modules of
  the site roles (Phone App Settings, "Modules by role").
- A person's own Drive files are not in Release 1: the app shows project files through the ERP only.
- The app opens a file "inside the app only" when `details.sensitive` is true. It is a word match on the file's name
  and folder against `sensitive_words`, so it is the minimum, not a guarantee.
