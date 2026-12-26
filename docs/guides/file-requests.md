# File requests: a file link in mail becomes an upload to us (P397)

**State:** built on 26 December 2026, on no server yet. Off until `cloud_features.file_requests` is true. What was not
tried is under "Not tested yet".

## 1. What it is for, and who uses it

People outside send links to file-sharing services instead of files. We never open or fetch such a link. The sender is
asked by mail to upload the file on our own page; the file is checked for viruses and kept with the company's records.

| Role | What they do |
|:--|:--|
| Our people | read "We asked the sender to upload the file to us." beside the mail; for a sender they never wrote to, click the link and choose **Ask**; open the file from the mail that says it is ready |
| The sender outside | opens the address in our mail, types the code we mail to them, chooses the file. No account, no app; a phone will do |
| Admin | the set-up on the servers, the three settings, the error log |

## 2. Setting it up from scratch

Nothing here has been run on a server yet: do it on the test site first.

1. **Before you start:** mail retention is in place (`integrations/mail/retention.py status` lists no problem), the
   scanner stack runs and was among the profile's `projects` when the ERP was rendered, so that the ERP's `backend`,
   `queue-short` and `queue-long` reach it at `clamav:3310` ([virus scanning](virus-scanning.md); without it every
   upload waits a day and is dropped), and `company_mail_domains` in File Link Settings lists all our mail
   domains. **With an empty `company_mail_domains` nobody is noticed as ours and nothing happens.**
2. **On the mail host**, add this to the private profile of `retention.py`:

   ```json
   "file_requests": {
     "mailbox": "file-requests@example.com",
     "credential_file": "/absolute/private/path/file-requests-mailbox.json",
     "slip_key_file": "/absolute/private/path/file-requests-slip.key",
     "reader_networks": ["198.51.100.7/32"]
   }
   ```

   `reader_networks` are the addresses the mail server sees the ERP come from. Then, from a checkout of the revision
   being released:

   ```sh
   python3 integrations/mail/file_mail.py apply --profile <private profile>
   python3 integrations/mail/file_mail.py status --profile <private profile>
   ```

   `apply` makes the mailbox (no sign-in for people, no sending), its one app password (this mailbox only, from
   `reader_networks` only), the slip secret, a system Sieve script `p397-file-mail`, and one line in the archive's
   script that includes it. It **restarts the mail server** when a script changed. Mail retention stays as it is. The
   mailbox holds at most 2 GB; full, the mail server holds further copies back, and no outside sender is told.
   **One mailbox for each site:** the profile's `tier` goes into the credential file, and the ERP refuses the file of
   the other site. A test copy of the ERP therefore never reads or empties production's mailbox.
3. **History, once,** so that people we already write to count as known:

   ```sh
   python3 integrations/mail/file_mail.py history --profile <private profile> --output <private file>
   ```

   Copy the file to the ERP host and run
   `bench --site <site> execute erpnext_drive_integrations.file_links.file_requests.import_written --kwargs "{'path': '<private file>'}"`.
   Delete the file on both hosts: it says who writes to whom. The ERP keeps only keyed hashes of the pairs.
4. **On the ERP**, copy the credential file and the slip key so that only the Frappe user can read them, and set in the
   private site config:

   ```json
   "cloud_file_requests": {"jmap_url": "http://mail.internal.example:8080",
                           "mailbox_file": "/absolute/private/path/file-requests-mailbox.json",
                           "slip_key_file": "/absolute/private/path/file-requests-slip.key",
                           "keep_days": 2557},
   "cloud_features": {"file_requests": true}
   ```

   `keep_days` must be the `retention_days` of the mail archive, so a file goes when its mail goes.
5. **Proxy:** the routers `cloud-native-file-request-*` in `deployment/config/proxy/cloud-native-clients.yaml` let the
   page and its four calls through without a sign-in, and nothing else.
6. **Backup:** the files lie in the site's private folder `private/file_requests` (not in `private/files`). The nightly
   backup takes the ERP's whole sites volume (`paths` in `integrations/backup/backup-production.example.json`), so they
   are in it; check that the host's own profile names that volume. `bench backup` does not take them, and neither does
   the copy for the test site, where the records then stand without their files.
7. **Check at the end:** the list under "Not tested yet", one by one.

**After a list of file-sharing hosts changed** (`erpnext_drive_integrations/thinclient_sessions/web_never.json`,
groups `transfer` and `storage`, or `erpnext_drive_integrations/file_links/link_hosts.json`): run `file_mail.py apply` again.

**Switching off:** `cloud_features.file_requests` off **and** `file_mail.py rollback` on the mail host (the archive's
script runs alone again). The switch alone does not stop the copies: until the rollback the ERP empties the mailbox
unread every minute. Leave `cloud_file_requests` in the site config until the rollback is done. Files and records stay.

## 3. The workflow

1. **A mail arrives.** The mail server's script finds a link to a file-sharing service in it, puts a copy into the ERP's
   mailbox and a *slip* beside it: who sent it, to whom, and what the server's own checks said. The mail itself is
   delivered as always. The ERP empties the mailbox every minute.
2. **A known sender is asked at once.** Everybody else is asked when one of our recipients clicks the link and chooses
   **Ask**. One request for each mail, whoever clicks.
3. **The mail to the sender** goes to the sender only, in the thread of their mail, and names one of our people and the
   day the address stops working. Other recipients of their mail get nothing.
4. **The page.** Opening the address mails a six-digit code to the sender's address. The right code opens the upload
   for two hours. The file comes in pieces of 4 MB, so a bad connection costs one piece.
5. **The check.** The trail first notes the upload: name, SHA-256, size, network address and browser, whatever becomes of
   the file. Then name, kind and content are checked and the virus scanner reads it. If the scanner does not answer,
   the file waits, nobody can open it, and it is scanned again every minute for a day.
6. **All of our recipients of the first mail are told**, each in a mail of their own in the same thread: "The file you
   were sent is ready" with an address, or that it had a virus and was not kept.
7. **Opening it.** Any signed-in colleague with the address may download the file. Each opening is recorded. The address
   is in the mail only; administrators see the names of the files in the records and open none with them.
8. **Answering our mail with the file attached** works too: at most ten files of that mail go through the same checks,
   and all recipients of the first mail are told. Only the answer to our very request counts, from its sender, while
   the request waits; files in any other mail of the thread are left alone.
9. **The end.** File and records go when they are as old as the mail archive keeps mail. The record of a mail nobody was
   asked for goes after 30 days; its link then opens as any outside link does. Before that, old files may
   move to the archive on the storage server; the page then offers **Ask for it**. The archive answers only a person who
   has come with the address before, and gives them an address of their own that opens the file for nobody else.

## 4. The rules

Decided by the owner on 26 December 2026 unless noted.

| Rule | Why |
|:--|:--|
| Nothing is ever fetched from a file-sharing service; no part of our system opens the link | the file could be anything, and a fetch tells the service who we are |
| Only the sender is asked, once for each mail | no mail to people who did not send us anything |
| Known = one of our recipients of this mail has written to this address before, and the address passed the mail server's checks | a stranger must not make our server send mail |
| An address that could be forged counts as unknown | else a forger makes us write to somebody else |
| A link counts when its host, or one above it, is in `web_never.json` (`transfer`, `storage`). At the hosts of `link_hosts.json` (SharePoint and OneDrive for Business, Zoho WorkDrive, Egnyte, ShareFile) only the form of a share link counts | an administrator may approve these sites for real work; an ordinary page there is no file |
| A link that stands only in a quote, an older mail below, an attached mail or a signature asks nobody by itself; a person can still ask | the sender did not send that file now |
| Nothing by itself for spam, newsletters, lists and automatic mails | no loops, no confirmation that an address is read |
| At most three automatic requests a day for one sender (`file_request_auto_per_day`), then by click | a limit on what one sender can cause |
| The same link a second time (a quoted mail) asks nobody again; an answer to our request asks nobody (builder, for "once" and "no loops") | two automatic systems must not go on answering each other |
| The sender gets no receipt by mail; the page says that the file was sent | owner |
| A virus is not named to the sender; the page says "We do not accept this kind of file." (builder) | our mail tells our people; a stranger learns nothing about the scanner |
| Nothing is put into Drive; the mail carries an address, never the file | a person decides where a file belongs |
| Programs, scripts, office files with macros (the older .doc, .xls and .ppt too), disk images and archives that cannot be looked into are refused | they carry what a scanner cannot see |
| So is a zip or office file that unpacks to more than the scanner reads: one file above 100 MB, or more than 300 MB, 5,000 files or three levels together (builder) | the scanner says "OK" for what it skipped |
| Only somebody who got the mail may ask, or see its state. For a mail to a shared address or a group, whose readers the ERP does not know, the mail's own Message-ID is the proof (builder) | nobody else has a say in it |
| A code that cannot be mailed at once is never mailed later (builder) | it would be over when it comes |

**Why this way of noticing a mail** (builder, technical). The mail server is Stalwart 1.3.2. Only at the SMTP DATA stage
does it know, together, the signed-in account, all recipients of the envelope (blind copies too), the DMARC and DKIM
results and the spam decision; and our archive already relies on a script at that stage. A webhook is retried for five
minutes only and does not carry the text; an MTA hook gets no authentication result and a failure loses the mail for us;
reading every person's mailbox over JMAP would need a key to all mail. A mailbox is a queue that waits while the ERP is
down.

**How new text is told from old** (`request_rules.links_in`; builder, technical). In a page: `blockquote` and the marks
Gmail, Outlook, Thunderbird, Yahoo, Zoho and Proton put on quotes and signatures. In a text: lines that begin with `>`.
In both: everything below a line `--`, "On ... wrote:", "Original Message", "Forwarded message", "From:", "Sent from my
...", a long rule, or closing words on a line of their own ("Best regards,", "Thanks"). A link on a picture without words
counts as old too. A link must be new in both forms of a mail, text and page. When in doubt it is old: then nobody is
asked by itself. A link that a sender writes below their own "Regards" is therefore asked for by a click only.

**Why the sender check can be trusted.** Nothing in the mail is believed. The results come from the slip, which the
server's script writes from its own variables, with a secret that only the script and the ERP know. An
`Authentication-Results` line somebody adds to a mail is not read. A mail to the mailbox's own address is refused, and a
copy without a slip is dropped.

**Where the address of a kept file can be read** (builder, technical). The record keeps the SHA-256 of its id
(`link_digest`), no more. The codes, tickets and upload links of a request are kept as hashes with the site's key; the
other hidden fields hold hashes or mail ids, which open nothing. The address itself stands in:

| Where | Who can read it | How long |
|:--|:--|:--|
| the "ready" mail in our recipients' mailboxes, and wherever they forward it | they; opening still needs a colleague's sign-in | as long as they keep it |
| the mail archive | who may read the archive ([mail archive](../sop/mail-archive-access.md)) | as long as mail |
| Frappe's **Email Queue**, while the mail waits to be sent | System Managers | normally minutes. A mail that could not be sent at all keeps its text, because it is the only copy of the address, until Frappe clears the list (30 days by default) |
| the mail account's "sent" folder, if the ERP's outgoing account is set to file its mails there | who reads that mailbox | leave **Append Emails to Sent Folder** off |
| an ERP Communication, only if a recipient's own mailbox is set up as an incoming Email Account of the ERP | System Managers and who may read it | do not set one up so |
| the access logs of the ERP's web server and the proxy, where they log whole addresses | who runs the servers or reads the logs in the monitoring | as long as logs |
| the Error Log, if signing in itself fails with a server error on the way to the file | System Managers | 30 days by default |
| database backups made before the update that brought `link_digest` | who can restore backups | as long as backups |

It is not in the trail, in notices, in the archive's records or in versions of a record. An administrator who does open a
file with an address found so leaves a row "Opened" with their name. Who runs the server itself can read the files.

## 5. In the code

| Part | Where |
|:--|:--|
| Rules, texts, slip | `erpnext_drive_integrations/file_links/request_rules.py`, `link_hosts.json` |
| Steps, jobs, the calls for the webmail | `file_requests.py` |
| Reading the mailbox | `intake.py` |
| File checks and the scanner | `incoming.py` |
| Kept files, openings, deleting | `kept_files.py`; for the archive: `old_files.py`; rows from before `link_digest`: `patches/link_digests.py` |
| Mails | `request_mail.py` |
| Calls without a sign-in | `request_public.py`: `open_link`, `confirm`, `part`, `finish` |
| Pages | `www/file_request.html`, `www/received_file.html` |
| Mail server | `integrations/mail/file_mail.py`, `retention.py` (`journal_script`) |
| Webmail | `integrations/mail/overlay/components/cloud-file-request.tsx`, `overlay/lib/cloud-file-request.ts`, `source-patches.json` |
| Records | File Request, File Request Event (the trail; never changed), Kept Mail File, Mail Written To |
| Tests | `tests/test_file_requests.py`, `tests/test_file_request_page.py` (the upload page in Chrome, at the size of a phone), `tests/test_file_mail.py`, `tests/test_webmail_file_request.py` |
| Upstream register | MAIL-10, WEBMAIL-5 |

### The webmail and the Desk

The webmail cannot call the ERP itself. Inside the Desk it asks the page around it:

- Webmail to Desk: `{source: 'cloud-session', type: 'file-request', id, call: 'state', message_id}` or
  `{source: 'cloud-session', type: 'file-request', id, call: 'ask', message_id, link, confirmed}`.
- The Desk takes it only from the webmail's origin and frame, calls
  `erpnext_drive_integrations.file_links.file_requests.state` or `.ask` (POST) as the signed-in person with the same
  names, and answers that frame, at the webmail's origin: `{source: 'cloud-desk', type: 'file-request', id, state}`.
  When the call fails: `state: null`.

`state` answers `not_a_file_link`, `not_asked`, `asked`, `received` or `ended`. `ask` answers `asked`, `asked_before`,
`confirm` (ask the person, then call again with `confirmed: true`) or `not_a_file_link`. Neither answers anything about the
sender or the other recipients. Without an answer the webmail behaves as before this feature: nothing is shown and the
link opens as any outside link does. The sites a computer may open are the business of the thin and Windows clients.

### Settings

| Setting | Default | Range | Who may change it |
|:--|:--|:--|:--|
| `file_request_auto_per_day` (File Link Settings): automatic requests to one sender in a day; 0 = only by click | 3 | 0 to 20 | admin |
| `file_request_max_mb`: the largest file | 100 | 1 to 500 | admin; above the scanner's own limit it has no effect: 100, or `CLOUD_SCANNER_MAX_MB` in the ERP's environment, which must equal `CI_SCANNER_CLAMAV_MAX_SCAN_MB` |
| `file_request_days`: how long the address works | 7 | 1 to 30 | admin |
| `code_minutes`, `code_tries`, `codes_per_link_hour`, `looks_per_*_hour`, `downloads_per_*_hour` | as for file links | [files and links](files-and-links.md) | as there |
| `cloud_features.file_requests` (site config) | off | on, off | admin, on the server |
| `cloud_file_requests` (site config): `jmap_url`, `mailbox_file`, `slip_key_file` | none | | admin, on the server |
| `keep_days` in `cloud_file_requests` | 2557 (seven years) | from 365; a smaller number counts as 2557 | admin, on the server; equal to the mail archive's |

Fixed in the code: the upload may take 120 minutes after the code; one person asks at most 50 senders a day; no second
code within 60 seconds; a copy waits 15 minutes for its slip; ten files from one answer; a mail nobody was asked for is
forgotten after 30 days; the mailbox holds 2 GB; an alert after 30 minutes without emptying it.

### Refusal codes

| Code | When |
|:--|:--|
| `not_available` | switched off on this site |
| `rate_limited` | too many in this hour or day |
| `link_not_found` | no request has this address |
| `link_ended` | the time is over |
| `link_locked` | too many wrong codes |
| `link_used` | the file has arrived already |
| `mail_failed` | the code could not be mailed |
| `code_needed` | no code was typed, or none was sent yet |
| `code_expired` | the code's time is over |
| `wrong_code` | the code is not right |
| `ticket_ended` | the upload was not opened with a code, or took too long |
| `wrong_part` | the piece does not follow what has arrived |
| `file_too_large` | above the size limit |
| `too_many_files` | an answer brought more than ten files; the others are not taken (in the trail) |
| `file_incomplete` | less or more arrived than the page says it sent |
| `refused_kind` | a program, or a file that can carry one unseen; also the answer for a virus |
| `locked_archive` | an archive that cannot be looked into, or that the scanner would not read whole (in the trail; the sender gets `refused_kind`) |
| `infected` | the scanner found a virus (in the trail; the sender gets `refused_kind`) |
| `not_company` | the account is not one of a colleague |
| `file_not_found` | no kept file has this address |
| `in_archive` | the file is in the archive; it can be asked for |
| `file_changed` | the kept file is not the one that was scanned |

### Why a sender was not asked by itself (`reason` on File Request)

| Reason | Meaning |
|:--|:--|
| `not_checked` | the address did not pass the mail server's checks, or the server said nothing |
| `spam` | marked as spam, or not checked for it |
| `unknown_sender` | none of our recipients has written to this address |
| `day_limit` | the sender got the day's automatic requests already |
| `automatic_off` | the setting is 0 |
| `old_text` | the link stands only in a quote, an older mail or a signature |
| `link_seen` | the same link came from this sender before |
| `automatic_mail` | a list, a machine or an automatic answer sent it; nothing is shown beside the mail either |
| `own_address` | it says it comes from one of our own addresses; nothing is shown either |
| `answer_to_us` | it answers a request of ours |

## 6. Known limits

- Mails that arrived before the switch-on are ordinary mails; their links open as before.
- A colleague who forwards a mail with such a link causes no request: the sender did not write to that person.
- A company's own file server (such as Nextcloud under its own name) is in no list; its links are ordinary links.
- The share links of ShareFile are listed from experience, without a page of the maker that describes them.
- The mail server cannot tell a share link from a page at the hosts of `link_hosts.json`, so mails that only name such
  a host reach the ERP's mailbox too; the job deletes them there within the minute.
- A mail with no Message-ID, or with two senders, causes nothing.
- A very large mail text (text size times number of listed hosts above 192 MB) is not searched by the mail server.
- An address that ended is not renewed for the same mail; the page asks the sender to write to the person.
- When all our recipients were blind copies, the first of them is named to the sender.
- A file that could not be scanned for a day is dropped; only the error log and the trail say so.
- A mail no program can take apart (thousands of parts in parts) is dropped from the ERP's mailbox with a line in the
  error log. It was delivered as always and is in the archive.
- What a file other than a zip or office file unpacks to (a PDF) is not measured; the scanner's setting
  `CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT` decides ([virus scanning](virus-scanning.md)). An attachment inside a mail file
  (.msg, .eml) is looked at by the scanner only.
- Anyone who has both the address in our mail and the sender's mailbox can upload. That is the sender.
- In the webmail outside the Desk, in the phone app and in other mail programs nothing is shown yet.

## 7. Not tested yet

Unit tests use stand-ins for Frappe, the mail server and the scanner. To try on the test site:

- the Sieve script on the pinned Stalwart: a mail from outside, one with a blind copy, one with a forged address, one
  marked as spam, one we send; each has its archive copy and its slip;
- the mailbox full: the mail server holds the copies back and the sender hears nothing;
- a file of exactly 100 MB, and a zip that unpacks to 299 MB, through the real scanner within 45 seconds;
- an older .doc, .xls and .ppt with and without macros, made by Office itself (the tests build small ones; the reader was
  tried on real OLE files, not on real Office files);
- the app password: it reads and empties this mailbox and can do nothing else;
- a known and an unknown sender, the page on a real phone, a file above 25 MB, the scanner's test file, the scanner stopped;
- the request mail and the "ready" mail stand in the same thread, in the webmail and at the sender's side;
- the line and the question in the webmail inside the Desk;
- `retention.py status` and `file_mail.py status` after a restart of the mail server.

The test site takes no mail from outside, so the first two need a temporary listener there.

SOP: [file links](../sop/file-links.md). Related: [mail](mail.md), [files and links](files-and-links.md),
[virus scanning](virus-scanning.md).

AI-assisted by Claude Code.
