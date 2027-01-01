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
11. Files that were sent: our account must be an editor in every project's Drive space (section 4, "The sent version"). Which
    ones lack it: `bench --site <site> execute erpnext_drive_integrations.file_links.sent_files.rights`, on the test site first,
    before the feature is switched on. It is looked at every night too, with an alert to the administrators. And
    Drive must keep its older versions: never run `ocis revisions purge`.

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
4. An ordinary file made for one mail address: the first browser that downloads it needs no code, now or later. Any
   other browser needs one, sent to the recipient or to a colleague's own address at the same company. One of our own
   people who is signed in needs none and does not take the recipient's turn. The turn is taken when our server begins to
   hand the file over: after a broken download in a private window the same person needs the code.
   For a sensitive file (or when the maker asked), the recipient presses "Send me the code", gets a 6-digit code
   by mail at the address on the link, and types it.
5. The recipient presses Download. The business system checks the link and the code, reads the file from Drive
   with the store's account, checks its fingerprint against the proof, and hands it over.
6. The maker (or the admin) reads the download record (`record`) and may withdraw the link (`revoke`).

**Exceptions (built):**
- The link's time has passed, it was withdrawn, or its downloads are used up: the page says so and hands nothing
  over. The maker makes a new link.
- A wrong code is counted; after `code_tries` wrong codes in a row no code opens the link any more, and the maker makes a
  new one. The first browser, which needs none, goes on; a file that always asks for a code is locked for everybody.
- The file was changed, renamed or moved in Drive after the link was made: the version that was sent is handed
  over (section 4, "The sent version"). Deleted: the link stops, unless `link_after_delete` is on. A link that says "always the latest" gives the newest one. When the sent version is
  nowhere any more, the download is refused (`file_changed`, `file_gone`).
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
   small preview made by Drive (`preview=1`). A sensitive one has none while `card_picture_sensitive` is 0: the refusal is
   `no_picture`, final, and the app shows its icon. Opening the file is not touched by it.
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
Two files at once are scanned in one server process, those of chats and of mails being written together; others wait 20 seconds. So a scanner
that hangs (45 seconds each) does not hold every request.

**The same file in a chat and in a mail** is kept once in Drive, with a link for each. They have nothing to do with each other: withdrawing or
ending one leaves the other, and `chat_link_days` counts for chat only. When the file is changed in Drive afterwards, a mail's link still gives
the version that was sent; the chat says that the file was changed.

**Exceptions (built):**
- Rooms of every version work: also those of version 12, whose name on the server is a hash without the server's name (31 December 2026).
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

**Built: every mail of the ERP with a file** (P17, P20, P182): section 8.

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
- **By hand.** A person who may read a file can download it and attach it to any mail.
- **Other links.** Drive's own public links are off (below), but one made before still opens. Frappe's public files are not
  switched off: see "Files anybody can open in the ERP" below.

**Sharing a file just stored (owner, 31 December 2026; not yet on the test site).** Drive checks every file for viruses first, which takes a few seconds.
Drive's page sends a sharing with a colleague or a group when the file is ready:

| Situation | What the page shows | What to do |
|:--|:--|:--|
| The file is ready | as always | nothing |
| Still being checked | "Checking the file… Keep this page open.", then it is shared by itself | wait |
| Longer than 30 seconds | "Not shared yet. Try again in a minute." | try again |
| The virus check rejects the file | Drive's own message | nothing |

Leave the page open until the notice is gone: if it is closed before, the file is not shared, and nobody is told.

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
| Full documents by mail only where legally required; not negotiable | owner | built for all mails of the ERP and as a call for mail clients; see "Ways a full copy can still leave" |
| Every size goes as a link in mail; small signature images stay | owner; images: agent proposal | built as a call (`mail_links`) and for the ERP's own mails (section 8); the mail clients' screens are planned. Images inside a mail's text are not touched |
| Mails the ERP sends follow the same rule | owner, 4 and 29 December | built for every mail of the ERP (`cloud_features.erp_mail_links`), section 8 |
| ~~In a mail, an ordinary file gets one link for the mail's recipients; a file with a code gets one link for each recipient, and none for a hidden recipient~~ | agent default, 5 December | replaced 29 December: one link for each outside recipient, hidden ones too (section 7). `mail_links` still works the old way; the ERP's mails do not |
| ~~The PDF of a mailed ERP document goes as a link too; the admin may leave it attached (`erp_mail_print_as_link`), and it was left attached (owner, 23 December)~~ | replaced 29 December: a link always, no choice | |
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
| An ordinary file: no code for the first browser that downloads it, a code for every other. Only a download counts, not opening the page | owner, 29 December 2026 ("lighter plan instead of a code for every file") | built, for a link made for one mail address; older links keep their rule |
| That code may go to a colleague of the recipient at the same mail domain, never at a public mail provider (`public_mail_domains`) | owner, 29 December 2026, as part of the lighter plan; exactly the same domain: agent default | built |
| A sensitive file's code goes to the recipient's own address only, also when a colleague asks | agent proposal, 29 December (OWNER-AGENT) | built |
| One of our own people who is signed in and may open the file opens it behind an outside recipient's link without a code and without using it up. May open it: who sent it, who has a mailbox the same mail went to, who was sent it on by mail by somebody who could open it | owner, 29 December 2026; it replaces "every signed-in colleague" of the same day | built. Everybody else who is signed in gets `no_access`, never the recipient's turn; without a clear answer whether somebody is signed in, the page asks again and opens nothing. A colleague who is not signed in in that browser counts as an outsider |
| The browser is remembered by a secret in its own storage, not a cookie: a cookie would bring a signed-in colleague's session along | agent default, 29 December | built |
| Code valid 10 minutes, 5 tries, then the link locks for good | agent proposal, owner "go"; the lock for good: agent default, 5 December | built |
| One link per recipient | agent proposal, owner "go" | built |
| A link allows 5 downloads by default | agent default, 5 December | built |
| The proof is the SHA-256 and size when the link was made, checked before every download; a changed file is refused; "always the latest" is the maker's choice per link, off by default | agent default, 5 December | built |
| The download record is written once and never changed or deleted | owner (the send record nobody can edit) | built |
| The file passes through the business system; Drive's address and token never reach the visitor; Drive's own public links and their passwords are not used | agent default, 5 December | built |
| Drive's own public links are off, for everybody and every program; sharing with colleagues stays. Replaces "all Drive users may make them" (P127, 30 November) | owner, 29 December 2026 ("build all five") | built, `OCIS_ENABLE_PUBLIC_SHARING`; links made before still open, see the proposal above |
| The secret is in the address's fragment and kept only as a keyed hash | agent default, 5 December | built |
| Who may make links is a list of roles (default: admin, HR Head, Accounts Manager), and only for a file the person may read | agent default, 5 December | built |
| Locked sent version kept 7 years | agent proposal, owner "go", 4 December 2026 | built 29 December 2026 without a second copy, see "The sent version" |
| A person without mail gets a file through the company's Telegram bot, as such a link: only for the checked person, it ends and can be withdrawn. The address is made at each press of the button and works some minutes; the first browser keeps it | owner, 29 December 2026; the minutes and presses are agent defaults | built, see [Outside communication](outside-communication.md) |

### The sent version (owner, 4 and 29 December 2026)

**Rule:** what was sent stays available as long as the mail archive keeps mail (7 years by default). **No second copy is made** while
Drive still has it.

1. The link points at the file in its project's space. Drive keeps the file's id and its older versions through changes, new
   names and moves, so the link finds the version whose size and SHA-256 are those of the file that was sent.
2. **Somebody deletes the file.** Drive hands out nothing from its bin. Every minute a job looks whether a sent file lies there.
   If so, it puts the file back under a name of its own, copies the sent version to the space "Mail files", gives the file its
   old name and deletes it again. The bin then shows it as before.
3. **A deleted folder** goes back and away as a whole, at night (`sent_folder_hour`). By day, computers that sync would load a
   large folder and remove it again: the sync program looks every 30 seconds. A single file goes at once; in the trial the
   whole step took 1.5 to 3.7 seconds.
4. **It can break off anywhere.** Each step is written down first. The next run goes on, and never deletes what a person put
   back, changed or made in the meantime.
5. **Who deleted it:** Drive then names our own account. The record **Sent File Rescue** keeps the person's name.

**A link whose file is deleted in Drive** stops, as it always did (`file_gone`), while `link_after_delete` is off. The copy is kept for the
record all the same. With the setting on, the link goes on, like an attachment that is already with the customer; to stop it, the
sender withdraws it (`revoke`). Open: the owner decides which it shall be.

**What ends a sent version:** the bin is emptied before the job came (a manager of the space can; up to a minute for a file, until
the night for a folder); the space is switched off or deleted; `ocis revisions purge` is run on the server. The administrators get an
alert when a space is missing, when a sent version is lost and when a file could not be put away for half an hour.

**The proof of what was sent, and how long it lasts.** The mail archive keeps the mail with the link, not the file. The file itself is this sent
version, or the copy in "Mail files". Both periods are 2,557 days (seven years) by default, but they are two settings: `retention_days` in the mail host's
profile and `keep_days` in the ERP's site config `cloud_file_requests`. **Change both together:** a longer archive alone keeps mails whose files
are gone. The ERP counts from the last sending of the file and ends it by itself. The archive counts from the day of the mail and is emptied only when
its purge is run or its daily timer is on; until then a mail can outlive its file.

**What it costs:** one call a minute for all spaces (0.12 seconds for 103 spaces in the trial). The bin of a space is read only after
something changed there, and only if it holds files that were sent (0.2 to 0.4 seconds).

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
| The sent version: Drive's history, and copies of deleted files | `erpnext_drive_integrations/file_links/sent_files.py`, `drive_history.py` |
| Records | **File Link**, **File Link Event** (the download record), **File Link Settings**, **Drive Attachment** (the pointer), **Full Copy Record**, **Sent File**, **Sent File Rescue** |
| Routes | `deployment/config/proxy/cloud-native-clients.yaml` (`cloud-native-file-link-*`) |
| Tests | `tests/test_file_links.py`, `tests/test_sent_files.py`, `tests/test_chat_files.py`, `tests/test_files_chat_and_mail.py`, `tests/test_mail_erp_links.py` |
| Drive's own public links off | `deployment/stacks/drive.compose.json`, checked by `check_drive_links` in `tools/prepare_runtime.py`; trial `integrations/drive/links_trial.py` |
| Upstream register | DRIVE-7b, DRIVE-7c, DRIVE-11, CHAT-13, FRAPPE-14, FRAPPE-37, FRAPPE-38, FRAPPE-39 in `docs/upstream-customizations.md` |
| Module README | `erpnext_drive_integrations/file_links/README.md` |

**Calls.** Signed in (`erpnext_drive_integrations.file_links.api`): `make` (POST, with a request ID), `mine`
(GET), `revoke` (POST, with a request ID), `record` (GET). For the link page (`file_links.own_people`): `signed_in` (GET) and
`open_sent` (POST). Open, POST only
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
`address_not_allowed`, `mail_failed`, `open_again`, `file_changed`, `file_gone`, `file_too_large`, `drive_unavailable`. A project's space and files in
chat, besides the signed-in ones: `room_invalid`, `room_unknown`, `not_a_member`, `no_chat_name`,
`chat_unavailable`, `file_needed`, `file_empty`, `name_invalid`, `type_refused`, `infected`, `not_scanned`,
`not_an_image`, `no_picture`, `not_found`,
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
| `inside_mail_on`, `inside_mail`, `inside_mail_designations` | off, Restrict, empty | see [mail between colleagues](mail-between-colleagues.md) | admin |
| `card_picture_sensitive`, `card_picture_source_mb`, `card_picture_days`, `cards_per_person_hour`, `card_ids_per_person_hour` | see "File cards" in section 7 | | admin |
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
| `first_browser` | on | on / off | admin; off is the way back, for links made from then on |
| `mail_files_for_everybody` | on, until the owner decides | on / off | admin |
| `telegram_files_for_everybody` | on | on / off | admin; off leaves it to the maker roles |
| `telegram_link_minutes` | 10 | 5 to 60 | owner |
| `telegram_opens_per_hour` | 10 | 1 to 60 | admin |
| `mail_hold_seconds` | 30 | 10 to 120 | admin |
| `mail_send_later_days` | 30 | 1 to 90 | admin |
| `mail_file_send_hours` | 72 | 1 to 168 | admin |
| `mail_files_gb_hour` | 20 | 1 to 500 | admin; see [files in mails](files-in-mail.md) |
| `mail_may_attach` | empty | at most 50 mail logins | admin; as above |
| `mail_unfinished_minutes` | 5 | 1 to 60 | admin |
| `mail_file_unsent_days` | 90 | 7 to 365 | admin |
| `mail_files_per_person_day` | 200 | 1 to 5000 | admin |
| `mails_with_files_per_person_day` | 200 | 1 to 5000 | admin |
| `mail_take_files`, `mail_put_links`, `mail_refuse_files`, `mail_refuse_files_inside`, `mail_check_inside_links` | off | on / off | admin; see [files in mails](files-in-mail.md) |
| `mail_refuse_programs` | on, once the mail server's filter is set up | on / off | admin; as above |
| `mail_picture_max_kb` | 300 | 20 to 2000 | admin; as above |
| `link_after_delete` | off, until the owner decides | on / off | admin |
| `sent_folder_hour` | 2 | 0 to 23 | admin |
| `erp_mail_links_per_person_day` | 500 | 1 to 10000 | admin |
| `erp_attachment_max_mb` | 25 | 1 to 2000 | admin |
| `erp_attachments_per_person_day` | 200 | 1 to 5000 | admin |
| `erp_report_in_text` | 0 | 0 to 1 | admin; section 8 |
| `erp_mail_waiting_alert_minutes` | 60 | 10 to 1440 | admin; section 8 |
| `erp_mail_give_up_days` | 7 | 1 to 30 | admin; section 8 |
| `erp_mail_refused_days` | 30 | 1 to 365 | admin; section 8 |
| `file_request_auto_per_day` | 3 | 0 to 20 | admin; see [file requests](file-requests.md) (P397) |
| `file_request_max_mb` | 100 | 1 to 500 | admin; as above |
| `file_request_days` | 7 | 1 to 30 | admin; as above |
| `file_request_reminders` | 2 | 0 to 2 | admin; as above |
| `file_request_reminder_hours` | 24 | 12 to 168 | admin; as above |
| `file_request_waiting_max_mb` | 5000 | 500 to 100000 | admin; as above |
| `erp_record_types` | empty | at most 200 existing record types | admin |
| `company_mail_domains` | empty | at most 20 domains | admin |
| `public_mail_domains` | gmail.com, outlook.com, yahoo.com and others | at most 300 lines | admin |
| `legal_reasons` | empty | at most 30 lines | admin, with the lawyer |
| `cloud_features.file_links` (site config) | off | on / off | admin, on the server |
| `cloud_features.erp_mail_links` (site config) | off | on / off | admin, on the server |

Open: Paperless's second copy, the "This is a document" tick, and the folder and permission rules for mail, ERP and Telegram (P181).

Open: when the chat server starts to refuse direct uploads (P181).

Open: the phone app shows the text of a file's message, with its address, until it draws files itself (P73).

Open: an upload through the business system is one request and cannot be resumed; whether the phone uploads to Drive itself and the business system then links the file is not decided (P74).

Open: Drive accepting the app's own sign-in token, and a person's own files with their quota, are set in the Drive stack and are not built (P74, P86).

Open: how long a file in chat opens there (`chat_link_days`); the file stays in Drive (P181).

The pinned oCIS cannot lock one version of a file. So the sent version is found again by its SHA-256 in Drive's history, or copied when the file is deleted (section 4, "The sent version").

Open: the legal reasons for a full copy wait for the lawyer; until the admin lists them no full copy is possible (P17).

Open (P17): the ERP's own mails to several recipients still carry one link for all of them, without the first browser's
rule. The webmail and the phone app get one link for each recipient (section 7).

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

## 7. Files in a mail: the calls for the webmail, the phone app and the mail server (owner, 29 December 2026)

**State:** the calls of the business system and of the mail server's filter are built and pass their tests; on no site yet. The webmail
uses them (below); the phone app does not yet. Names and answers below are the contract; a change is made here first.

**The rule.** Every attached file goes out as a link, whatever its size (owner, 4 December 2026), from every client.
Each outside recipient has a link of their own; our own people share one that opens after sign-in. The sender attaches
as before and sees the file's name and size only, also in Sent. Small pictures inside the text and in a signature stay
in the mail.

**Who:** every one of our own people who may send mail (a desk account, or an active employee's). The maker roles of section 1 are for links
somebody makes by hand; here they would stop people from writing mails. The setting `mail_files_for_everybody` leaves it to the maker roles
(`not_allowed`, and `mail_files` in the start answer is null); a mail that was begun goes on.

**Two calls at the same moment:** a call that lost against another one is run again by the server. Where that is refused too, the answer is
`in_progress` (409): nothing was changed, and the app sends the same call again.
The same answer comes when a record was there already that nobody expected. That is a fault of ours, so it also writes one row in the Error Log
(the call and the place in the code, no name of a file or a person).

**Colleagues get a link too**, also when a mail goes to outsiders as well (owner, 29 December 2026: "link is preferred to colleague also. we can
save one duplicate file"). Whether mails among colleagues should carry the file itself was considered the same day and dropped.

**Where a file from a computer is kept:** once, in the Drive space "Mail files", which only the store's account is in; as long as mail is kept
once it was sent. A file that lies in Drive already is not copied: the link finds the version of the moment it was attached (section 4, "The sent
version"). A file that came in by mail and is sent on outside is copied from the mail server's store into "Mail files", once.

**The way of one mail**

1. While the person writes, the app stores each file (`start`, `part`, `finish`) or names one that is in Drive
   (`from_drive`). The draft holds no attachment, only the file's id. Without signal the app keeps the chosen file
   itself and calls `start` when it can; a mail is not sent before all its files are `ready`.
2. At the real sending, not when Send is pressed without signal, the app makes the Message-ID and calls `prepare`
   with the files and all recipients; for a mail that is sent later also `hold_for`, the seconds until then. The business system makes
   every link now and answers a reference, two ready blocks (text and HTML) and the list of hand-overs.
3. The app stores the mail once, in Drafts, with the header `X-Cloud-Files: <reference>`, the text block at the end of
   the text part and the HTML block at the end of the HTML part, each unchanged.
4. The app hands this one mail to the mail server once for each entry of `hand_overs`: JMAP `EmailSubmission/set`, one
   `create` in one request, the next request after the answer; the envelope's `rcptTo` as listed, `mailFrom` with
   `HOLDFOR` = `hold_seconds`. (The mail server writes its record of the submissions at the end of a request, so with
   one each at most one is ever uncertain.) To and Cc in the mail name everybody, as always, and the Message-ID is the
   same, so threads and "Reply all" work.
5. At each hand-over the mail server's filter asks the business system for that recipient's lines (`lines`), puts them
   in the place of the block and removes the header. This is before the mail is signed (DKIM).
6. All accepted: the app moves the mail to Sent and calls `outcome` with `sent`. One refused while the first is still
   held: the app cancels the others (`undoStatus: canceled`), leaves the mail in Drafts, tells the person and calls
   `outcome` with `not_sent`, which withdraws the links. Sending again starts at step 2 with a new Message-ID.

**When the app dies in between.** The same for the webmail and the phone app. A mail that is being sent is a draft with
`X-Cloud-Files`; at the next start the app finds it, in every mailbox the person may send from. **It leaves one alone that is younger than 15
minutes:** the webmail or another phone of the same person may be sending it at this moment, and both would hand over the same one. Then it
asks two places: `sending` (whom the filter has already asked
for) and the mail server (`EmailSubmission/query` with the mail's `emailIds`).

- **Nobody has been handed the mail:** go on with step 4, or let the person edit it: `outcome` `not_sent`, then a new
  start.
- **Some have, and all of those are still held** (`can_withdraw` is true): go on, or cancel all and start again.
- **Some have, and the hold of the first is over: only forward.** The mail may have arrived, so nothing is taken back.
  The app hands over the missing ones: same mail, same Message-ID, same reference; the filter's answer is the same. `HOLDFOR` is then
  `hold_left` of `sending` (at least 1), so nobody has a mail before the time it was meant for.
- **The connection broke while the mail server worked:** the mail may have left without a submission record, and cannot be
  cancelled then. `sending` finds out by itself (below); until it has, the app waits.
- **One of the missing is refused for good:** the others have the mail, so it goes to Sent and `outcome` is `partly`
  with `missing`. The app tells the person who did not get it.

A client's word never withdraws the link of somebody who may have the mail: the business system notes for each
recipient when `lines` was answered, and refuses `not_sent` with `already_sent` once that is longer ago than the hold and a
minute. An app that did see every submission `canceled` takes `already_sent` as done: those links lie with nobody and
end on their date.

**Taking a mail back** (undo, or a mail that is sent later). The app cancels every submission of the mail, the oldest first. No answer: it
reads `undoStatus` (`EmailSubmission/get`): `canceled` is taken back, `final` has left, `pending` is cancelled again, and without an answer it
goes on asking; it never says "not sent" on a guess. Then `outcome` `not_sent`, which is taken also after an earlier `sent` or `partly` while
the mail is held. A new time is a new sending; the app starts it only after `outcome` answered `done`.

**Did it leave?** `sending` answers one `state` for each hand-over. The app ends in one of them by itself: it never asks the
person and never sends again on a guess.

| `state` | Means | The app |
|:--|:--|:--|
| `open` | the filter never asked | hands it over; after a hand-over without an answer it waits 180 seconds first (the virus scanner may take most of that). Still `open`: that mail did not leave, hand it over again |
| `waiting` | asked, no proof yet | asks again every 2 seconds; usually the proof is there within 5 |
| `sent` | the mail server has it in its queue and delivers it by itself, after the hold | nothing more |
| `not_sent` | it did not leave; its link is withdrawn | never the same mail again. Nobody has it: `outcome` `not_sent`. Others have it: `partly` |

- **Proof** is the mail server's own report that it queued a mail of this sender to exactly these recipients after our answer
  (`mail_queued.queued`, signed), or the slip its script writes for every mail that passed. The filter's question alone proves
  nothing. (Tried: the report came in under a second, 4.2 seconds when the connection was cut while the filter worked.)
- `not_sent` is said when we refused the hand-over, or when neither proof came within 150 seconds after our answer and the slips
  were read since. The link is withdrawn first: were both proofs lost, a second mail would leave only a dead link in the first.
- Two mails of one sender to the same recipient at nearly the same time are matched in order.

**An unfinished sending** (some have the mail, others not, and the app is closed): `mail_unfinished_minutes` after `mail_hold_seconds` (default 5,
1 to 60; also when the mail itself leaves only next week) the person gets one alert on their devices, without names or subject, and a line in the Desk's inbox. Not when everybody
has it or everything was cancelled.

**The record** names every recipient of the mail, with the time the filter asked for their link and what became of it. The mail
archive keeps only one of the hand-overs, so this record is the proof of who got which link.

**Known limit: the archive's copy carries a working link** (that of the hand-over it kept). Before the recipient's first download, whoever reads
the archive can download first without a code; the recipient then needs one, and both openings are in the record. Signed in as one of our
people it does not use up the turn (section 4). The archive has one read-only reader account, each look is approved and its sign-ins are
logged (`docs/sop/mail-archive-access.md`); the mail server's administrators can technically reach it too. A quoted answer carries the same
link to everybody with that mailbox. The link is not taken out of the archive's copy: it would no longer be the mail that was sent, and the
quoted answers would still have it.

**Which of our own people may open a file a colleague sent** (owner, 29 December 2026: "build both"; it replaces "everybody in the company who is
signed in and has the link"): the sender, who has now a mailbox it was sent to, and those it was sent on to by mail by somebody who could open it.
The link alone, for example pasted in a chat, opens nothing (`no_access`). The right begins when the mail server asks for the links, so a mail
that never left gives nobody one. One function answers for every file that travels by mail, `who_opens.may_open`; the rules are in
[files in mails](files-in-mail.md). While the mail server cannot say who has which mailbox, only the sender opens it, and the others get
`mailbox_unknown`: "We can't check your mailbox right now. Try again in a few minutes." An outside recipient's link asks
the same of a colleague who is signed in (section 4). Files in Chat keep their own rule.

**A link of ours inside the text** (`/received-file?id=...`, a file that came in by mail and opens only for our own people).
When somebody outside is among the recipients:
- in a forward and in the person's own text the app shows each such file as an ordinary file card before Send, so the
  person sees what goes outside and can take it away. The ones that stay it names in `inside_links`; `prepare` checks that
  the person may open the file and makes a link for each outside recipient; the filter puts it in the place of the
  inside one;
- in the quoted part of a reply it stays as it is and is not shown: the outsider usually sent us that file, and a "Reply
  all" must not hand out files of older mails unseen;
- on every mail it has looked through, the app sets the header `X-Cloud-Inside-Links: checked`. The filter removes it, and
  refuses (554) an inside link to an outsider without it. It is a reminder for apps, not a security line: an outsider with
  an inside link meets our sign-in page. The check has its own switch, off until both apps send the header.

**How long a reference lives:** `mail_file_send_hours` from `prepare` (default 72, 1 to 168); for a mail that is sent later, from the time it
leaves. Its links' days begin then too. The time without signal or as
an old draft comes before `prepare` and does not count. On `reference_ended`: nobody has the mail, so `prepare` anew with
a new Message-ID; or somebody has, so `partly` as above. Links that were never asked for are withdrawn when the
reference ends.

**Many recipients.** Each outside recipient is one hand-over. `prepare` refuses more than `mail_recipients_max` recipients
(default 20, 1 to 100) with `too_many_recipients`, before anything goes out. Tried with the pinned mail server:
100 held hand-overs one after another were all taken. It keeps at most 500 submission records for each account by
default (read, not tried), so the app deletes the records of mails that are done.

**From a group's mailbox.** `prepare` gets the address the mail is sent from. The files belong to the signed-in person who
called; the mail server names the mailbox's account at the hand-over, not the person (tried with 1.3.2). So the reference is bound to that address, and only an account that the mail server lets send
from it can use it. Only the person who started a sending can go on with it: for anybody else `sending` answers `not_found`, the same
as for a wrong reference.

The mail server cannot stop another member from deleting the draft that is being sent; rights there are for a whole mailbox.
So that it does no harm:
- the apps show a draft with `X-Cloud-Files` to others as read only (`sending` answers them `not_found`);
- a stored mail never changes under its id (JMAP): a changed draft is another mail, and an app that lets a person edit one drops the
  header and the block. The app hands over only the id it stored itself;
- the draft was deleted and nobody has the mail: not sent. Some have it: the app stores its own copy again, with the same
  Message-ID, and goes on; without a copy it ends with `partly`.

**A refusal as the app sees it:** `notCreated` with the type `forbiddenToSend` in both cases; only the description tells
them apart: `Server rejected DATA: 451 ...` (for now) or `554 ...` (for good), each with a fixed code (`later`,
`inside-link`, `attached-files` and others). The app shows its own agreed words for each, never the server's. A cancel that comes too late answers
`cannotUnsend`.

**While the business system does not answer** the filter refuses the hand-over for now (451). The mail server takes a
mail into its queue only after the filter, so nothing waits there: the app learns it at once and the mail stays in
Drafts. Mails without files are not affected.

**A draft and the stored sent mail keep the list of files** in the header `X-Cloud-Draft-Files`, so the webmail and the phone app show the same
draft: one word for each file, words divided by a space, each word base64url (without `=`) of the UTF-8 JSON list
`[id, name, type, size]`. `id` is `cloud-file:<file>` for a stored file and `cloud-inside:<43 characters>` for one that came by mail. An app
trusts it only on a mail without a `Received` line (its own drafts and sent mails), and shows each word it cannot read as nothing. The filter
takes the header out of every mail that leaves.

**The webmail**
- It cannot reach the business system, so it asks the Desk that frames it (`public/mail_files/desk.js`): only these calls, only from Mail's
  own frame, only to Mail's address. **Without the Desk nobody can ask, so no file leaves**, neither as a link
  nor whole; mails without files do. That is why nothing of Mail opens in a window of its own here (`lib/popout/support.ts`). Files are attached
  as before only while `mail_put_links` is off. (Corrected on 29 December 2026: "outside the Desk it attaches files as before" went against
  4 December 2026.)
- A file chosen on the computer is stored piece by piece while the person writes. One chosen in Drive ("Files") is only named when it lies in a
  project's space; from a person's own space the file itself is sent. An older Files page or an older webmail works as before.
- Files that are real attachments of an older mail (forwarded, "edit as new", an old draft) are stored at Send, checked for viruses, and leave as links. A picture in the text above `mail_picture_max_kb` is made smaller.
- Undo and "Send later": all hand-overs of the mail are cancelled, oldest first. A new time for a mail that waits is a new sending with links of its own.
- A draft that is on its way opens only when the business system says that nobody has it: "Read only." when somebody may, "This mail cannot be opened
  now. Try again in a few minutes." when it does not answer.
- A mail that was on its way when the webmail closed, also one from a group's mailbox, is finished 20 seconds after the next start, or later in the same window (every 10 minutes), when it is
  older than 15 minutes: another computer of the same person may be sending it at this moment.
- **Order of an update:** the business system first, then the webmail. A webmail whose Desk does not know these calls yet attaches nothing; mails without
  files go out.
- **The way back** is to switch `mail_put_links` off, never the older webmail: drafts name their files in a header that it does not know, and it would
  send them without their files, silently. A draft with such files is refused while the switch is off; the person attaches the file again.

### For the apps (signed in)

`/api/method/erpnext_drive_integrations.file_links.mail_files.<call>`; the app's own sign-in, as for every call. POST
unless it says GET. `request_id` as elsewhere: a repeat with the same id gives the same answer.

| Call | Takes | Answers |
|:--|:--|:--|
| `limits` (GET) | nothing | `{on: false}` while this person cannot send files in a mail, else `{on: true}` with the limits below; for the webmail, which has no start answer |
| `start` | `name`, `size` (bytes), `request_id` | `{file, part_bytes, received: 0}` |
| `part` | `file`, `start` (first byte), the piece as multipart part `part`, at most `part_bytes` | `{file, received}`: bytes held; after a lost signal ask `state` and go on from there |
| `state` (GET) | `file` | `{file, name, size, received, ready}` |
| `finish` | `file`, `sha256` of the whole | `{file, name, size, ready: true, needs_code}`; `needs_code` is true for a sensitive file |
| `from_drive` | `project` (or `space_id`, Drive's id of the project's space) and `path`, or `attachment` (a file of an ERP record); `request_id` | as `finish`; `no_access` for a person's own space: send the file itself then |
| `remove` | `file` | `{code: done}`, also when it is repeated |
| `prepare` | `files` (list of ids), `from` (the address it is sent from), `to`, `cc`, `bcc`, `message_id` (without `<` `>`), optional `inside_links` (list of addresses), optional `hold_for` (seconds until a mail that is sent later leaves, at most `mail_send_later_days`), `request_id` | `{reference, header, text, html, hand_overs: [{recipients: [..]}], hold_seconds}`; `hold_seconds` is `HOLDFOR` as it is, also for a mail that is sent later. **With the same `request_id`, also after a crash: exactly the same answer again**, same reference and list, no new links |
| `sending` | `reference` | `{state: open or ended, hand_overs: [{recipients, state}], can_withdraw, hold_left (seconds until it leaves), until}` |
| `outcome` | `reference`, `result`: `sent`, `not_sent` or `partly`; with `partly` also `missing` (list of addresses) | `{code: done}` |
| `open` (GET) | `file` | the file as a download, for its sender (the card in Sent), or `{ok: false, code, message}` |
| `received` | `id`: the 43 characters of an address `/received-file?id=...` | the bytes of a file that a colleague sent or that came in by mail, as a download, or `{ok: false, code, message}`; for the webmail and the phone app (the address itself is a page for a browser). The opening is recorded |

- **A secret stands in no address.** `reference` and `id` are secrets, so `sending` and `received` are POST. `state` and `open` carry the name of
  a record that only its owner may use.
- **`no_access` and `mailbox_unknown`** from `received`: not one of the people above; or not known now, ask again later. `prepare` answers both for
  `inside_links` too, with the addresses in `files`: nobody passes a file on that they may not open.
- **A file or a refusal:** `open` and `received` answer a file as 200, `application/octet-stream`, `Content-Disposition: attachment`, with
  `X-File-SHA256`; the app compares it and so knows that the file came whole. A refusal is JSON with 403 (`no_access`), 503 (`drive_unavailable`, `mailbox_unknown`) or 404 (all others).
- **`in_progress`** (409) from any call with a file: another call for the same file is still running, for instance while a large one is checked for
  viruses. The same call again after a few seconds.
- **Parts may be smaller than `part_bytes`.** The hourly count for one file follows the bytes (five times the file and 80 MB). The calls have a
  limit of their own, which fits parts of 256 KB: `rate_limited`.

**The alert about an unfinished sending** is final as `mail_unfinished`. It is work for the person who sent the mail: `reason: mail_unfinished`,
`about: mail`, and like all work it carries no text, name, address or subject. A tap opens Mail, Drafts. It is resolved when the sending ends
(`outcome`, or the reference is over). Beside it lies one line in the Desk's inbox: "A mail did not reach everybody. Open Mail to finish it."

`hand_overs` holds one entry for each outside recipient and at most one for all our own people. The app hands over
exactly these; the filter refuses any other combination.

**How long a stored file waits for its mail:** `mail_file_unsent_days` (default 90, 7 to 365) from the last `start`, `part`, `finish`,
`from_drive` or `prepare` that named it; then it is removed. Longer than an old draft is likely to wait. It costs only the space of files that were
attached and never sent: ten a day of 5 MB are 4.5 GB after 90 days. `prepare` names every file that is gone in one answer
(`file_not_found` with `files: [..]`), so the app asks the person for exactly those. The same for `inside_links`: `file_not_found`, `no_access` and `in_archive` each name
every address they are about in `files`.

**The limits before a file is chosen** come with the app's start answer (`mail_files`; `null` while files in mails are switched off): `file_mb` (largest file), `files` (most files),
`recipients` (most recipients), `refused_types` (file endings), `picture_kb` (the largest picture that may stay in the text; a client makes a
larger one smaller), so the app can say no without signal.

Refusals carry a `code` as everywhere: `not_available`, `not_signed_in`, `not_allowed`, `rate_limited`, `name_invalid`,
`type_refused`, `file_empty`, `file_too_large`, `part_invalid` (with `received`), `file_changed` (the SHA-256 differs),
`virus`, `not_ready`, `file_not_found`, `no_access`, `mailbox_unknown`, `path_invalid`, `drive_unavailable`, `recipients_needed`,
`too_many_recipients`, `too_many_files`, `email_invalid`, `message_id_invalid`, `send_later_invalid` (too far ahead), `in_progress`, `not_found`, `already_sent`,
`reference_ended`, `in_archive` (with `files`: a file that came by mail and now lies only in the archive), `request_id_needed`.

**The error log** keeps of a failing call its name, the kind of error and the place in the code: never a value, an address, a file's name or a
secret (`file_links/quiet.py`; every call of the module has it, tried on a new site with the stored rows).

An app never gets, shows or stores a link's address. A mail that is signed or encrypted by the app (S/MIME, OpenPGP)
cannot be changed by the server, so it cannot carry files.

**A new mail to colleagues** ([Mail between colleagues](mail-between-colleagues.md)). `POST ...file_links.mail_files.check_inside` with `to`, `cc`,
`bcc` (addresses, as in `prepare`; a `from` changes nothing), before a **new** mail is sent; never for an answer or a forward:

    {"verdict": "allowed" | "warn" | "refused", "message": "<the sentence to show, or empty>", "chat_name": "<the one colleague in Chat>" | null}

- `allowed` also for a mail with an outside address, one to a program's address, one only to oneself, and while the rule is off. `warn`: show the sentence with "Take me to Chat" and "Ignore"; Ignore sends.
  `refused`: show the sentence with "Take me to Chat". `chat_name` is the name without `@` and server; null for several people and for a shared mailbox.
- It may be asked at each change of the recipients, up to 60 times a minute for one person. `rate_limited`, any other refusal, or no answer in 3
  seconds: send. The mail server decides.
- **An answer has `In-Reply-To` or `References`. A forward has the header `X-Cloud-Forwarded: yes`**, always this word and nothing of the forwarded mail. The mail server takes the header off. Without it a forward to colleagues counts as a new mail.
- **The mail server's own refusal** is the answer to the sending (`EmailSubmission/set`): `notCreated` with type `forbiddenToSend`, and the description
  holds the word `internal-mail`. Look for this word first; the sentence is `check_inside`'s `message`. The mail stays in Drafts.

### For the mail server's filter

`POST /api/method/erpnext_drive_integrations.file_links.mail_server.lines` on the business system's private address. The
public proxy has no route to it. JSON, signed like the mail alerts: header `X-Signature`, base64 of the HMAC-SHA256 of the
body with a key of its own (site config `cloud_mail_files.signature_key_file`, at least 32 characters; a
`previous_signature_key_file` while it is changed), and only from `cloud_mail_files.networks`.

    {"v": 1, "at": <Unix seconds>, "sender": "<the mailbox account the mail server signed in>",
     "from": "<the envelope's sender>", "recipients": ["<the envelope's recipients>"],
     "reference": "<X-Cloud-Files>", "message_id": "<without < and >>"}

- `sender` is the account the mail server signed in, as the server tells its filter; never anything from the mail. A mail without a
  signed-in sender is never asked about.
- On an **arriving** mail the filter leaves `X-Cloud-Files` as it is, because the archive's copy must stay byte for byte. So an app
  trusts this header only on drafts it made, never on a received mail. From outgoing mails it is always removed.
- `recipients` is the envelope of this hand-over: one outside address, or addresses of our own people only.
- `at` may differ by at most 300 seconds.

Answers, always HTTP 200 for a signed question:

    {"ok": true, "replace": {"text": {"find": "..", "put": ".."}, "html": {"find": "..", "put": ".."}},
     "swap": [{"find": "<an inside address>", "put": "<this recipient's address>"}]}
    {"ok": false, "code": "..", "retry": true|false}

The filter decodes each text part, finds `find` exactly once (the last one, if a person typed the same) and puts `put`
in its place, then removes `X-Cloud-Files`. `swap` is
for outside recipients only and may be empty: every occurrence is replaced, in the text part as it stands, in the HTML
part HTML-escaped; one that is not there is no fault. A mail with `inside_links` and no files has empty `find` values:
nothing is looked for then. A part without its block, or no block at all: refuse the mail for good. `ok:
false` with `retry` true, no answer in 10 seconds, or an HTTP error: 451. `retry` false: 554. Nothing of the answer is
logged: it holds the links.

| `code` | Means | `retry` |
|:--|:--|:--|
| `not_available` | switched off | false |
| `reference_unknown` | no such reference, or made for another sending address or another mail (Message-ID) | false |
| `recipients_differ` | not a hand-over `prepare` answered | false |
| `reference_ended` | withdrawn, or older than `mail_file_send_hours` | false |
| `busy` | the business system cannot answer now | true |

**The binding.** A reference is 256 random bits, kept as a keyed hash, and belongs to one sending address, one
Message-ID and one list of recipients. For a person's own address `sender` must be that person's mail login too. It cannot place another person's file: `prepare` takes only files the same person
stored or may read. **The same question gives the same answer**: the links were made by `prepare`, `lines` only reads.

**Refusing attached files** is the filter's own work and needs no call, with one exception: a full copy for a legal reason
(`X-Cloud-Full-Copy: <record>`). Then the question also carries `"full_copy": "<record>"` and `"attachments": [{"name",
"size", "sha256"}]`, and the answer is `{"ok": true}` only if the record is this sender's, names these recipients and
these files, and is not older than `mail_file_send_hours`; else `full_copy_refused`, `retry` false.

A person's mail login, when it is not their address: private site config `cloud_mail_logins` (`{user: login}`).

### File cards: how a link looks to our own people

**State:** the calls and the cards in Mail and Chat are built and tested without a site; the phone app's cards are not joined yet (owner, 29 December 2026: "a link is better for colleagues too. if you can make the link look like a thumbnail of
the file"; "we can save one duplicate file"). This section is the contract for Mail, Chat and the phone app.

A signed-in colleague sees the file itself: a card with a small picture, the name, the size and the kind. One tap opens it. There is one stored
file, never a copy for each reader. **The mail holds no picture and no name for the card**: a picture in the mail would open for anybody and leave
the company with a forward. Any other mail program shows the plain line with the link, and so does ours when the call gives no answer.

`/api/method/erpnext_drive_integrations.file_links.cards.<call>`, signed in, POST, no `request_id` (nothing is written).

**`cards`** takes `files`, a list of up to 50 ids:

| Id | Which file | Where a client finds it |
|:--|:--|:--|
| `mail:<id>` | a file in a mail, sent by one of us or taken out of an arriving mail | the address `/received-file?id=<id>` in the mail's text, on our own business system only |
| `chat:<link>` | a file sent in a chat | the `link` in the chat message |
| `sent:<file>` | a file the person put into a mail | the ids in the person's own drafts and sent mails |

It answers `{cards: [..]}`, one for each id, in the order asked. One bad id never spoils the others.

    {"id": "mail:..", "may_open": true, "file": "<number>", "name": "Plan.pdf", "size": 482113, "type": "application/pdf",
     "kind": "pdf", "show": "app", "picture": true, "again": false}
    {"id": "chat:..", "may_open": false, "code": "link_revoked", "message": "..", "again": false}

| Field | Meaning |
|:--|:--|
| `file` | the file's stable number, a keyed hash: the same content has the same number in Mail and Chat, so a client asks for one picture only. A chat file sent as "always the latest" has a number of its own, which changes with each version and is never equal to a sent copy's. It is no secret and opens nothing |
| `size` | in bytes |
| `type`, `kind` | what the file **is**, read from its bytes when it was checked for viruses, not from its name. When the two do not agree, the bytes count. Only for a file from before these cards do they come from the name, and `show` is then `computer`. `kind` is for the icon: `picture`, `pdf`, `document`, `sheet`, `slides`, `drawing`, `archive`, `sound`, `video`, `other` |
| `show` | how a phone can show the file: `app` (the app itself: JPEG, PNG, WebP, GIF, PDF, plain text), `preview` (a PDF made by the server; **nothing answers this today**), `computer` (only there: Excel, Word, slides, drawings and the rest). The server decides, so an app needs no list of its own. An unknown word counts as `computer` |
| `picture` | whether `picture` may be asked for. `false`: show the icon |
| `may_open` | whether this person may open the file now, by the check of an opening. With `false` there is **no name, size, kind or picture**, only `code` and the agreed `message` |
| `again` | always there. `true`: not known now, ask again later and show no lasting refusal |

**Every `code` a card can have.** An unknown one counts as `no_access`; a new one is told to the phone side before it is used.

| `code` | Means | `again` |
|:--|:--|:--|
| `no_access` | not for this person: another mailbox, somebody else's draft. For `chat:` also when there is no such file: both look the same, so nobody learns from the answer which files a room has | false |
| `link_not_found` | there is no such file (never for `chat:`), or the id is none | false |
| `link_ended`, `link_revoked` | its time is over, or it was withdrawn | false |
| `file_gone` | deleted, nothing left to open | false |
| `in_archive` | only in the archive | false |
| `file_unsafe` | refused by the check: a virus, a program, or a program under another name | false |
| `not_checked` | the check for viruses is still to come | true |
| `mailbox_unknown`, `chat_unavailable`, `drive_unavailable` | the mail server, the chat server or Drive could not be asked. For `chat:` an id we do not know has the same answer then, so it tells nobody that a file exists | true |

**The bytes of a file.** A browser opens `/received-file?id=`. The webmail and the phone app call, with the app's own sign-in:

| Card | Call |
|:--|:--|
| `mail:<id>` | `mail_files.received`, POST, `id` ("For the apps", above) |
| `chat:<link>` | `file_links.api.chat_file` |
| `sent:<file>` | `mail_files.open` |

All three answer the file with `X-File-SHA256`, so a client knows that it came whole.

**`picture`** takes `id` and answers a JPEG of at most 256 by 256 pixels, after the same check: status 200, `Content-Type: image/jpeg`,
`Cache-Control: no-store`. A refusal is `application/json` and **never 200**: `{ok: false, code, message, again}` with 404 (`no_picture`, and whatever ended),
403 (`no_access`), 429 (`rate_limited`) or 503 (every `again: true`).

| `code` | Means | `again` |
|:--|:--|:--|
| `no_picture` | this file has none, or none could be made: show the icon | false |
| `busy` | the server is making others; ask again after `wait` seconds | true |
| `rate_limited` | more than `previews_per_person_hour`; ask again after `wait` seconds | true |
| the codes of `cards` | the right has ended since | as there |

**Rules**

| Rule | Who |
|:--|:--|
| Colleagues get a link that looks like the file, also when the mail goes to outsiders as well | owner, 29 December 2026 |
| The picture follows the right of the file: asked every time, for the card and for the picture | owner's order, 29 December 2026 |
| **A sensitive file has the icon, no picture** (a payslip's first page shows everything to whoever stands behind the reader). What is sensitive is decided by `sensitive_words`, the one list the links use | proposal, waits for the owner; one setting, `card_picture_sensitive` |
| Pictures of images and of the first page of a PDF. Excel, Word, slides, drawings and the rest have an icon | with the build |
| Looking at a card or a picture is no opening and leaves no line in the record | with the build |
| **`may_open` says what our record knows.** A chat file that was changed or deleted in Drive since shows its card, and the opening may still refuse it: asking Drive for 50 files would take too long. A chat's picture asks Drive for its one file and is refused then | with the build, agreed with the chat side |

**A picture is made without risk to the server**

- From the version that was sent, compared by its SHA-256; for "always the latest", from the version of now.
- In a process of its own for each picture, which gets the bytes and nothing else: no network, no files, no secrets, limits on time and
  memory. A damaged or hostile file costs its own picture only.
- **Two at once on the whole site and one for each person; nobody waits in line.** Whoever comes third gets `busy` at once, so a mail with 50 large
  PDFs keeps no one else's work waiting. Reading the file out of Drive counts as part of it. A client asks for one picture after the other, only for cards on the screen.
- A file above `card_picture_source_mb` has no picture (known before it is read).
- A made picture is kept on the server under a keyed hash, without a name, outside the site's files and its backup, until nobody has looked for
  `card_picture_days`. It goes within a day after the last record of that content that can be opened. One that has none is remembered as long, so it is tried once; where the maker was stopped for its time or memory, for one day only. **For a chat between people nothing is kept**: the picture is made fresh
  each time, because a kept one would outlive a withdrawn link.

**In the webmail** (`integrations/mail/overlay/components/cloud-file-cards.tsx`, inside the Desk only)

- The cards stand above the text of the mail, for each link of ours in it. In an answer the files of the quoted mail get none: they stand in that mail.
- A tap opens the address that stands in the mail, so the same check and the same record hold. No second copy is made.
- A file the reader may not open has the icon, the name as the mail's own text gives it, and the words of the refusal. A mail marked as phishing has no cards.
- While something cannot be known (`again`), it asks again each minute, five times. In a window of its own, or without an answer, the plain links do the same.
- The sender's own sent mail lists its files as attachments, without a small picture of a PDF.

**What a client must do**

- Keep a picture in memory only, never in the browser's storage or the phone's gallery, and drop it at sign-out and when the account changes. The
  answers carry `Cache-Control: no-store`.
- One picture for one content: a picture that a client still holds may stand on another card with the same `file`, also in a chat between
  people, but only when that card itself says `may_open: true`.
- Without a signal: the plain line with the link, no card from before.
- Ask `cards` again when the mail or the chat is opened again; never show a card from an earlier answer as still open.
- Take ids only from addresses on our own business system.
- Show name and message as plain text, never as HTML.

**Settings** (File Link Settings; administrators)

| Setting | Default | Range | What it does |
|:--|:--|:--|:--|
| `card_picture_sensitive` | 0 | 0, 1 | 1: sensitive files have a picture too |
| `card_picture_source_mb` | 25 | 1 to 100 | the largest file a picture is made of |
| `card_picture_days` | 30 | 1 to 365 | how long a picture is kept that nobody looked at |
| `cards_per_person_hour` | 600 | 60 to 6000 | how often one person may ask `cards` in an hour; a call with 50 ids counts once |
| `card_ids_per_person_hour` | 6000 | 500 to 60000 | how many ids one person may ask for in an hour |
| `previews_per_person_hour` | 600 | 10 to 10000 | (as today) small pictures one person is shown in an hour, chat and cards together |

**Refusals** of the whole call: `not_available`, `not_signed_in`, `no_access` (not one of our own people), `rate_limited` with `wait`, `files_invalid`
(no list, or more than 50). Neither the ids nor the names reach the Error Log.

**Not covered:** a file that lies in a mail as a real attachment (an older mail, or one from another mail program) stays an attachment; delivered
mails are not changed afterwards.

## 8. The ERP's own mails

Owner, 4 December 2026: "Emails the ERP sends follow the same rule"; 29 December: all of them, instead of attached files. Built 29 December 2026,
on no server yet.

**What happens**

| Who gets the mail | What they do | Who can open it |
|:--|:--|:--|
| A colleague with an account | open the link, signed in | that person; who sends it; for a shared mailbox, who has it ([files in mails](files-in-mail.md)) |
| An employee without an account | open the link, type the code sent to the same address | who gets the code |
| Anybody else | open the link page; the first browser needs no code, a sensitive file always does | as every link to an outsider (section 7) |
| The employee of a payslip | as above | only they: not the sender, not HR, not the department |
| The recipients of a full copy for a legal reason | open the attached file | they have it |

1. It holds for a mail written in the Desk, a payslip, a scheduled report, a notification, a reminder and any other mail of the ERP, for the
   document's PDF, a file in Drive and a file on the ERP's disk.
2. Each recipient gets a mail of their own with their own links. To and Cc name everybody as before, so "Reply all" works.
3. The sender finds the links under their own links and can withdraw them. No address is shown there.
4. When Drive is down or a PDF cannot be made, the mail waits and tries again. It never leaves without its file, and never with it attached.
   After `erp_mail_give_up_days` it is given up. Its sender is told, with the record it was about; for a payslip the HR Heads too; of a mail the ERP
   itself wrote, the administrators.
5. A mail attached to a mail is one file and becomes one link.
6. A mail with links is not put into the ERP's own Sent folder (Frappe's "Append Emails to Sent Folder"): whoever reads that mailbox would have
   the recipients' links.

**The rules**

| Rule | Decided |
|:--|:--|
| Every file goes as a link, whichever part of the ERP writes the mail; one place, the mail queue | owner, 29 December; the place: agreed with the coordinator |
| One link for each recipient | as section 7; replaces one shared link for an ordinary file (agent default, 5 December) |
| A payslip goes to its employee's own addresses only, opens for them only, and its mail says no amount | owner, 29 December |
| An employee without an account gets a code | the rule for sensitive files, owner, 4 December |
| Such a payslip is not sent while its mailbox is also another employee's, another account's or a shared one; the HR Heads are told. All addresses of a mailbox count, `name+x@` is `name@`, and several addresses in one field are read one by one | review, 29 December |
| A payslip is not sent to an address from a field that has more than one | review, 29 December |
| A mail whose recipient was changed in the queue does not leave | review, 29 December |
| Frappe's Error Log gets no link and no file when the mail server refuses a mail | review, 29 December |
| The link of a colleague may go to their address outside: the ERP tells the mail server's filter so (`X-Cloud-Inside-Links`) | review, 29 December |
| The mail waits when the file cannot be stored | owner, 29 December |
| The mail of a scheduled report says "{report} is ready." and holds the link; its table is a setting, off by default | owner, 31 December (before: in the mail as Frappe does it, until the owner answered) |
| Frappe's "Attach view link" and "Store sent PDF" are off and stay off; no backup links by mail; "Download your data" asks for the sign-in | 29 December: each opened a file without signing in, or kept a second copy |

**In the code:** `erpnext_drive_integrations/file_links/erp_queue.py`, `erp_mail_rules.py`, `erp_mail.py`, `erp_senders.py`; who opens it
`who_opens.py`; the mail server's question `mail_server.py`. Records: ERP Mail (who, which mail, why it waits) and ERP Mail File (its bytes only
until they are in Drive); both go a day after the last of the mails has left. Refusal codes: `payslip_other`, `backup_mail_off`; on a mail that
cannot leave `file_needed`, `file_too_large`, `file_gone`, `not_a_file`, `payslip_other`, `still_attached`, `full_copy_differs`, `payslip_address`,
`payslip_two_addresses`, `recipient_changed`, `waited_too_long`, `waited`.

**Limits**
- Whether an address of ours is shared is asked of the mail server's list; without it such a payslip waits. A family's shared address outside is not found.
- The bytes beside a waiting mail are shown to nobody in the Desk; the files beside a refused one go after `erp_mail_refused_days`.
- The queue keeps the text a person wrote and the files' names. An amount typed into a text by hand is not found.
- A payslip that a program attaches as bare bytes, with no word of its record, is not known as one. Frappe HR's own way names it.
- Switched off again, mails that already wait stay in the queue until it is on; the administrators are told after
  `erp_mail_waiting_alert_minutes`. The days until a mail is given up count from its first failure, not while the switch is off.
- The ERP sends to an address with an apostrophe or another unusual sign (`d'souza@`). A person who types one into the Desk's mail dialog or the
  webmail is still refused (`email_invalid`).
- A mail waiting in the queue holds a file that comes from no record (a scheduled report) in the database until Drive has it.
