# Virus scanning of files in Drive, mail, chat and documents

Every file that comes in through Drive, mail, chat or the documents app is checked by one shared virus scanner
before anyone can open it. This guide says what happens to an infected file in each app, who is told, and how the
scanner is set up and watched (P273, owner, 15 and 16 December 2026).

## 1. What it is for, and who uses it

- **Everyone** who uploads or receives files: nothing to do; an infected file is refused or removed.
- **Administrator:** receives the scanner's alerts, answers people whose file was refused, and handles a reported
  infected file ([SOP](../sop/infected-file-report.md)).
- **Operator:** deploys the scanner stack, its monitor and the settings below.

## 2. Setting it up from scratch

1. Deploy the **scanner stack** first (`deployment/stacks/scanner.compose.json`; `scanner` in the profile's
   `projects` if the profile lists them). It creates the scanner network (`<workspace network>-scanner`, or the
   profile's `scanner_network`) with the subnet `CI_SCANNER_CLAMAV_SUBNET`, and downloads the signatures on its
   first start (about 300 MB, a few minutes; the health check allows ten).
2. Then deploy **Drive, mail, chat, documents and the ERP**: each joins the scanner network, which must exist by then.
   **Without the scanner stack:** Drive, mail, chat and documents do not start, because their stacks always name that
   network. The ERP does: when the profile lists `projects` without `scanner` and names no `scanner_network`, it is
   rendered without the network (the renderer says so), and only the files outside senders upload cannot be taken
   ([file requests](file-requests.md)). Keep `scanner` in `projects` when you render the ERP of a site that has the
   scanner, also when nothing else is rendered with it.
3. Run the **mail set-up** (`integrations/mail/stalwart_bootstrap.py`): it adds the mail filter and restarts the mail
   server. Its profile may hold `virus_scan` (below); without it the defaults apply.
4. Install the **monitor** on the host: `integrations/monitoring/scanner_probe.py` to `/opt/cloud-monitoring/`, and
   `cloud-scanner-monitor.service` and `.timer` to `/etc/systemd/system/`, then `systemctl enable --now
   cloud-scanner-monitor.timer`.
5. **Check:** the scanner is healthy; upload the EICAR test file (the industry's harmless test string, never real
   malware) in Drive, chat and documents and mail it to a mailbox: each is refused as below; a clean file passes.

## 3. The workflow: what happens to an infected file

| App | When it is checked | Infected | Scanner down or not answering | Who is told |
|:--|:--|:--|:--|:--|
| **Drive** (every space: personal, project, shared) | after the upload, before the file can be used | **deleted** by Drive | the upload waits as "processing" and is checked again with back-off; usable once the scanner answers | the uploader, by Drive's own notification (oCIS's text) |
| **Mail** (everything arriving over SMTP) | at the end of the message, before it is accepted | **refused** (5xx): the sender's server returns it to the sender with our refusal text | **deferred** (4xx, `tempfail`, the default): the sender's server tries again later; with `accept`, taken unscanned | the sender, by the bounce; nobody here receives it |
| **Chat** (every upload, in every room) | before the file is stored | **refused**: the person's app shows the upload as failed | **refused** too (fail closed); the person tries again later | the person who uploaded, by their app's failed upload |
| **Files sent in chat**, kept in Drive (P181) | before they are kept | **refused**, nothing stored (`infected`) | **refused** (`not_scanned`); send again later | the sender: for a virus in Element's own "failed to upload" window, for a file that was not checked with the sentence of the ERP. The ERP's Error Log gets a row with the sender's account and the scanner's name for the virus, not the file's name or the chat; nobody is alerted |
| **Documents** (upload, consume folder) | before the document is read | **not imported**: the task fails (exit 1) | **not imported** (exit 2); upload again later | the uploader, in the documents app's task list: Paperless's own text "Error while executing pre-consume script: Command '['/opt/cloud-extension/virus_scan.py']' returned non-zero exit status 1." (2 when not scanned); our plain line ("Virus found: <name>. The document was not imported." or "Virus check could not be done …") is in Paperless's log |

**Room to scan.** What is being scanned is written to the scanner's volume first (`scan-tmp`, emptied at every start), not
to `/tmp`, which is 64 MB of memory: a larger file could not be scanned there (found in review, 27 December 2026). The
container refuses to start with less free disk than four times `CI_SCANNER_CLAMAV_MAX_SCAN_MB`. Not tried on a server yet.

**After a long scanner outage, or a Drive restart while uploads waited,** some Drive uploads can stay "processing"
for good (their retries ran out or were lost; seen on the test site, 16 December 2026). The operator lists them with
`ocis storage-users uploads sessions --processing` (inside the oCIS container) and restarts their scan with
`ocis storage-users uploads sessions --processing --restart` ([SOP](../sop/infected-file-report.md), step 3).

**Measured on the test site (16 December 2026):** the scanner uses about 1.05 GB of memory with its signatures loaded
(peak 1.17 GB, during the first download and during a reload), well under its 2 GiB limit; a reload took 19 s, and a
scan sent during it was answered after it (about 28 s). Starting with signatures already downloaded took 18 to 28 s.

The administrator is not told of each refused file (the apps' own logs record it); the administrator is told when
the **scanner** is down or its signatures are old (alert key `virus-scanner`, critical, through the alert inbox and
mail).

## 4. Which files nobody can send, attach or keep

Besides viruses there is one table for everything else (owner, 1 January 2027, P17). It has one row for each kind of file and one column each
for Mail, Chat, Drive and Documents, and it stands in the ERP on the page **File Rule** (System Manager; every change is kept in its versions).

| Kind | As it ships | The person reads |
|:--|:--|:--|
| Programs: what runs code when it is opened ([the list](files-in-mail.md)), also in a zip and by its name in a RAR or 7z | Refused | "Programs are not allowed." A stranger who mails one: "Programs can't be sent to us by email." |
| Names that end in `.com`, `.pl` or `.run`, uploaded in chat or into a mail | Refused as programs, whatever is in the file | "Programs are not allowed." |
| Office files with macros | Allowed | "Files with macros are not allowed." where the table refuses them |
| Locked zip, 7z and RAR files | Refused | "Locked files are not allowed. Unlock it and attach it again." |
| Locked Office files: Word, Excel, PowerPoint, LibreOffice | Refused | the same |
| Other locked files: PGP, age, OpenSSL, AxCrypt | Refused | the same |
| Locked PDFs | Allowed | the same where the table refuses them |

**A file with a virus is refused everywhere, and no box allows one.** Neither does any administrator open a single file: a locked file is
unlocked and sent again.

**Where the table is asked** (built on 1 January 2027, not on the test site yet)

- **Mail:** every arriving mail; every mail our people send, also to outsiders; a file put into a mail in the webmail or the phone app, from the computer or from Drive; a mail written in the ERP.
- **Chat:** every file sent in chat that is kept in Drive, also one picked from Drive; every upload to the chat server itself, and the file's name in the message.
- **Drive:** every file attached to an ERP record that is kept in Drive; files picked or dropped on Drive's own page, before the upload starts.
  Drive's page asks for the table through the Desk, with the person's own sign-in, and uses the one that ships when nobody answers.
- **Documents:** every upload, at once and with the sentence on the page, and every document before its import, also from the import folder and the document worker.

**Rules**

- A locked file in an open zip counts, up to three zips deep. So does a locked PDF where the table refuses those.
- A file counts as locked only when it says so itself.
- An Excel file that was locked with Excel's own built-in password opens without a question. It is still a locked file and is refused.
- A PDF that opens without a password but forbids printing or copying counts as a locked PDF.
- Documents keeps a PDF that needs a password to open, but its words are found only after "Remove password" there. Until
  then it is found by its title.
- An encrypted mail (PGP, S/MIME) is no locked file; it passes as before. An encrypted file attached to an ordinary mail is one.
- Forwarding an old mail that has a locked file is sending it: refused.
- **Files that are in Drive, chat, documents or a mailbox already stay as they are,** and open as before. They cannot be sent again by mail or chat.
- An upload by a [file request](file-requests.md) keeps its own stricter list: macros, other archives, web pages and disk images too.
- A file one of us puts into a mail counts as a program also when it is a text that begins like one ("#!" or "MZ"). Of a file uploaded in chat or into a mail
  every ending of a program is refused by the name alone.
- "More endings" on the page: endings that count as programs too, by the name of the file itself. The endings that were added to the
  earlier list for chat (`chat_refused_types`) were carried over by the update. `mail_refuse_programs`, the earlier switch, was not.

The operator keeps the limits of the check in the private records.

**For apps:** the refusal codes are `type_refused` (a program), `file_locked` and `file_macros`, each with the sentence to show. The start answer's
`mail_files.refused_types` has the endings an app may refuse before it uploads anything.

**In the code:** `file_links/rule_table.py` reads and saves the table, for every caller and for any other page that shows it later; the boxes are
`<kind>_<place>`, for example `locked_pdf_mail`, each `Allowed` or `Refused`, and `more_programs` (at most 100 lines of 12 letters). `file_links/file_rule.py` finds the kinds in a file;
it stands word for word in `integrations/mail/filter/` too. The chat server and the documents app have that folder at `/cloud-file-rule` and run its `file_check.py` for each file, as a program of its
own with limits of its own. It asks the ERP for the table (`rule_table.for_servers`, which answers only a caller on the private network), keeps the last one in `CLOUD_FILE_RULE_STATE`, and uses the one that ships before that.
A file it could not check is refused, as with the scanner. The document worker asks once about a file with a virus or a refused one, and again when the file changes; a refused one also when the table has changed. The mail server's filter gets the table every half minute, keeps the last one it knew, and uses the one that ships until it has heard of any.
Drive's page has the same rule in `integrations/drive/workspace.js`; `file_links.api.file_rule` tells it the table. Tests: `tests/test_file_rule.py`, `tests/test_drive_file_rule.py`, `tests/test_file_check.py`, `tests/test_programs.py`, `tests/test_mail_files_filter.py`, `tests/test_mail_files_erp.py`.

## 5. The rules (logic)

- One shared scanner for every app, so there is one set of signatures to keep fresh and one thing to watch (owner,
  16 December 2026, P273; decision log "Virus scanning: one shared ClamAV").
- An infected file never reaches a person: Drive deletes it, mail and chat refuse it, documents do not import it
  (owner, 15 December 2026: "files landing from email and chat channels … files uploaded by users to private spaces
  also need a check").
- **Fail closed, except mail by choice:** a file that could not be scanned is held (Drive) or refused (chat,
  documents). Mail is deferred by default, so senders retry; `accept` is the administrator's choice when a long
  scanner outage would cost more than unscanned mail (owner-facing choice, default `tempfail`).
- The scanner reads hostile files and its file parsers have had memory-safety fixes in every 2026 release, so it runs
  on its own internal network, as a non-root user with a read-only root and no capabilities, with no published port,
  and its updates are taken quickly (decision log).
- Of the ERP, only the web process (the upload's own scan) and the two workers (the every-minute job runs in queue
  `default`, which both take) are on that network; the front end, websocket, scheduler and databases are not. The scanner
  can therefore reach the ERP's web process at its port 8000 without the proxy; that process believes sign-in headers
  from the front end's address only (`deployment/erp/backend_start.py`).
- One copy of the signatures in memory (`ConcurrentDatabaseReload no`): during the daily reload scans wait about half
  a minute instead of the scanner needing twice the memory.

## 6. In the code

| Where | What |
|:--|:--|
| `deployment/stacks/scanner.compose.json`, `integrations/scanner/start.sh` | the scanner (ClamAV 1.5.5): updater, daemon (TCP 3310 on the scanner network) and mail filter (7357) |
| `deployment/stacks/drive.compose.json` | oCIS's antivirus service and the `virusscan` processing step |
| `integrations/mail/stalwart_bootstrap.py` (`virus_scan_filter`) | the mail filter in Stalwart |
| `integrations/chat/configure.py` (`COMPANY_RULES`, `check_media_file_for_spam`) | chat uploads; the module answers `M_FORBIDDEN`, Synapse turns it into HTTP 400 `{"errcode": "M_UNKNOWN", "error": "Bad content"}` (seen on the test site) |
| `integrations/dms/virus_scan.py` | documents' pre-consume script; exit 1 infected, 2 not checked, 3 refused by the table |
| `integrations/monitoring/scanner_probe.py`, `cloud-scanner-monitor.*` | the monitor; alert key `virus-scanner` |
| `tools/prepare_runtime.py` (`check_scanner_settings`, `SCANNER_MEMBERS`) | the settings' ranges; only the four apps, and the ERP's `backend`, `queue-short` and `queue-long` (P397), may join the scanner network, and nothing else may be called `clamav` |

**Settings** (deployment profile, `settings`; defaults in `deployment/stacks/inputs.json`; the operator changes them,
the ranges are checked when the stacks are rendered):

| Setting | Default | Range | What |
|:--|:--|:--|:--|
| `CI_SCANNER_CLAMAV_MAX_SCAN_MB` | `100` | 1 to 1000 | the largest file or message the scanner reads, in MB; a larger one is not scanned and is refused as "not scanned" by chat and documents, and only its first part is scanned by Drive |
| `CI_SCANNER_CLAMAV_ALERT_OVER_LIMIT` | `no` | `yes`, `no` | what the scanner says of a file it could not read whole: unpacked above `MAX_SCAN_MB` for one file, above four times that together, too many files or levels, or too long. `no`: "OK" for the part it skipped. `yes`: a virus named `Heuristics.Limits.Exceeded...`; then **Drive deletes a large ordinary archive, and mail, chat and documents refuse it** as infected. File requests refuse such zips themselves either way |
| `CI_SCANNER_CLAMAV_UPDATE_CHECKS` | `12` | 1 to 50 | how many times a day the scanner looks for new signatures |
| `CI_SCANNER_CLAMAV_MAIL_WHEN_DOWN` | `tempfail` | `tempfail`, `accept` | the mail filter's answer when the scanner cannot be asked; set the mail profile's `virus_scan.when_down` to the same value |
| `CI_SCANNER_CLAMAV_SUBNET` | `172.30.252.0/24` | a private network, /16 to /28 | the scanner network |
| `CI_SCANNER_CLAMAV_ADDRESS` | `172.30.252.10` | a host address inside the subnet | the scanner's fixed address (the mail server needs one) |
| `CI_DRIVE_OCIS_ANTIVIRUS_MAX_SCAN_SIZE` | `100MB` | 1 MiB up to the scanner's limit | how much of a Drive file is scanned |
| `CI_DRIVE_OCIS_STORAGE_USERS_DATA_GATEWAY_URL` | `http://localhost:9200/data` | `http://` or `https://localhost:<port>/data`, matching `PROXY_TLS` and `PROXY_HTTP_ADDR` | where Drive's antivirus service fetches an upload to scan it; wrong, every upload waits for ever |
| `CI_DRIVE_OCIS_POSTPROCESSING_STEPS` | `virusscan` | must include `virusscan`; may add `policies`, `delay` | Drive's processing steps |
| `CI_CHAT_CONFIGURE_VIRUS_SCAN` | `on` | `on`, `off` | `off` only for a deployment without the scanner stack |
| mail profile `virus_scan` | `{"host": "172.30.252.10", "port": 7357, "when_down": "tempfail"}` | host an IPv4 address; `when_down` as above; `{"enabled": false}` removes the filter | the mail filter in Stalwart |
| monitor `--max-age-hours` (in `cloud-scanner-monitor.service`) | `48` | 6 to 240 | signatures older than this raise the alert |

## 7. SOPs and related guides

- [A reported or found infected file](../sop/infected-file-report.md).
- [Monitoring and alerts](operations-monitoring-and-alerts.md), [Mail](mail.md), [Chat](chat.md),
  [Documents](documents-dms.md), [Drive and work photos](drive-and-work-photos.md).
- Work item P273. Register entries DRIVE-10, MAIL-9, CHAT-14, DMS-6, CLAMAV-1.
