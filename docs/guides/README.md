# Workflow guides

One guide per workflow: how the work flows, the rules behind it, and where the code enforces them. With these, a
person can set up and run each part without guessing. The rule behind them is "Every decision written down" in
AGENTS.md (owner, 1 December 2026).

Each guide is written for roles, not names. Client identity, host names, addresses and people stay in the private
companion. A pull request that changes a workflow's behaviour updates its guide in the same pull request.

Where things are in the code, and what hangs on what, is on the [pages about the system](../architecture/INDEX.md). Where
a page there and a guide disagree, the guide holds.

## How every guide is laid out

1. **What it is for, and who uses it:** the roles involved.
2. **Setting it up from scratch:** a numbered checklist in order, with each setting and the value to choose, and
   what to check at the end.
3. **The workflow:** who does what, in which order, in daily use, and what happens on each exception.
4. **The rules (logic):** one line per rule, with who decided it, when and why (and the decision-log entry). A
   replaced rule stays, struck through, with what replaced it and when.
5. **In the code:** the module and files, the calls (with their refusal codes), the doctypes, and every setting
   with its default, its range and who may change it.
6. **SOPs and related guides:** the manual steps (`docs/sop/`) and the work items (P numbers).

## Guides

**People and access**

| Guide | Covers |
|:--|:--|
| [Sign-in](sign-in.md) | Single sign-on with passkeys, on the web and in the phone app |
| [Inviting and onboarding](invite-and-onboard.md) | Invitations, first sign-in, onboarding and recovery |
| [Roles and access](roles-and-access.md) | Groups in the sign-in service, roles in the business system |
| [The owner and the administrators](owner-and-administrators.md) | Who may name administrators, the emergency pause, passing ownership on, and getting it back (P398: built, not released) |
| [Full rights in the sign-in service](full-rights.md) | Asking, the owner's yes on the key phone, 30 minutes, the clean-up and the report; the emergency on the server; moving over |
| [Content privacy](content-privacy.md) | No administrator opens somebody's mail, files, chat or documents by a change in the sign-in service (built, not released) |
| [App passwords](app-passwords.md) | Not for people: they end within minutes, and the administrators hear of each (P360: built, not released) |
| [Device and presence](device-and-presence.md) | Approvals on the key phone only, the right to work tied to the day's check-in, incidents, and the admin's work on the phone and the computer |
| [Leavers](leavers.md) | Closing every way in when someone leaves |
| [The backup door](backup-door.md) | Getting in when single sign-on is down |
| [The private network](private-network.md) | Headscale, the control server for phones, thin clients and admin tools (trial, not on production) |
| [The Admin board](admin-board.md) | The administrator's first page, a gear in the Desk menu: alerts, what reports, device totals, tool links (read only) |
| [The Desk](desk-portal.md) | The way in, the top bar, and signing out |

**Field attendance and the phone app** (on #218's line until it merges)

| Guide | Covers |
|:--|:--|
| [Field attendance](field-attendance.md) | Own check-in, team marking, faces, teams, approvals and exceptions |
| [Site boundaries](site-boundary.md) | The site's area for check-ins: walking its edge, zones, corner points, drawing on the map, and who approves it (P177, P215, P298, P302) |
| [The day closing of papers](day-closing.md) | Every morning the unfinished papers of yesterday, settled by noon; how long a late paper is taken (P417: built, not released) |
| [The phone app](phone-app.md) | Sign-in, the start answer, settings, alerts, the outbox and downloads |
| [Reports from phones](test-phone-reports.md) | The app's log and screen picture for the agents, without a cable (P331) |

**Workspace apps**

| Guide | Covers |
|:--|:--|
| [Drive and work photos](drive-and-work-photos.md) | Drive, and site photos stored from the business system |
| [Office editor](office-editor.md) | Editing documents, spreadsheets and presentations |
| [Visible cells (Alt+;)](visible-cells.md) | Selecting, pasting and filling only the visible rows of a filtered spreadsheet |
| [Documents](documents-dms.md) | The document system and the document worker |
| [Mail](mail.md) | The mail server, webmail and mail from the business system |
| [Files in mails](files-in-mail.md) | The mail server takes files out of arriving mails, puts links in and can refuse attached files (P17) |
| [Mail between colleagues](mail-between-colleagues.md) | A new mail only to our own people: allowed, with a warning, or refused in favour of Chat (P17: built, off, nothing released) |
| [File requests](file-requests.md) | A file link in mail: the sender is asked to upload the file to us instead (P397) |
| [Chat](chat.md) | Chat, its rooms and its alerts |
| [Outside communication](outside-communication.md) | The Telegram bot for outsiders (P178: first part built, not deployed) |
| [Team tasks and the Inbox](team-tasks-and-inbox.md) | Tasks, their levels, and the Inbox |
| [Notifications and phone alerts](notifications-and-phone-alerts.md) | What rings, reminders, notice mail and push |
| [The admin's alert inbox](admin-alerts.md) | Alerts from every check, and who gets them |
| [Fault reports from our PCs](fault-logs.md) | Thin clients and Windows clients report a freeze or crash by themselves; the administrators see it grouped (P198) |
| [Report error](report-error.md) | A person who is stopped tells the administrators with one button, with a covered picture and a cleaned log (P107, in the making) |
| [The four dates of a purchase](purchase-dates.md) | Goods entered at the gate and accepted after the check; the due date counted from the arrival (P418: built, not released) |
| [Cameras](cameras.md) | Recording and watching through the business system |
| [Insights and the front page](insights-and-website.md) | Reports and the company front page |
| [Thin clients](thin-clients.md) | Diskless office PCs that start from the network into one full-screen browser |
| [Sharing files with LocalSend on thin clients](thin-client-localsend.md) | Thin clients send and take files with ordinary LocalSend apps on the office and private network (P326) |
| [The Web app on thin clients](thin-client-web.md) | Government sites in a separate window beside the Desk; files from Drive; downloads saved to Drive (P219) |
| [Signing in on a computer with two characters from the phone app](phone-code-signin.md) | Fingerprint on the phone, two characters typed at the computer, thin clients and Windows clients (P422: the server side is built, nothing released) |
| [The "thin client only" group](thin-client-only.md) | Members sign in only on our thin clients, through the sign-in gate (P193) |
| [Work and Personal on thin clients](thin-client-personal.md) | A sealed personal browser next to Work; the role, site switch, restricted hours and short sessions; the session log of both (P236) |
| [The Windows client](desktop-client.md) | Our own Windows app with its own private-network node (P198: built in three rounds, nothing released) |
| [Updates approved on a phone](updates-approved-on-a-phone.md) | An administrator approves each update of the Windows client with the fingerprint; which phones count (P198: built, not released) |
| [Files and links](files-and-links.md) | Drive as the one home, and links that expire: our own link page, files in chat and a project's Drive space in the app are built (server side), the rest is planned (P181, P182, P73, P74) |
| [Identical files in Drive](drive-identical-files.md) | A monthly count of the space identical files take, with an alert at 10 GB; and what the mail server keeps once (P397: built, nothing released) |
| [The record of administrators](admin-record.md) | What administrators do is written down where they cannot change it; the owner's weekly report (P398: built, nothing released) |
| [The archive for old files](file-archive.md) | Files older than three years go to slow storage and leave their entry; all kinds off by default (P397: built, nothing released) |
| [Reading for people from outside](outside-access.md) | An auditor or inspector reads chosen projects for a time; and whose name an account shows (P414, P198: the server is built, no words agreed, nothing released) |

**Files, approvals and contacts (planned, 4 December 2026)**

| Guide | Covers |
|:--|:--|
| [Files and links](files-and-links.md) | Drive as the one home, and links that expire (P181, P182) |
| [Leave, expense claims and shift requests](approval-routes.md) | Who approves, what the approver may change, the alert, switching the three routes on and off (P118) |
| [Approvals on the phone](phone-approvals.md) | Push from the computer and the kill switch (P183) |
| [Site entry and exit times](fence-times.md) | The key phone notes only entering and leaving the person's own site during the shift, as evidence for a missed check-in the approver decides; [its texts](fence-times-texts.md) (P288) |
| [HR acting for someone](hr-writes.md) | HR's leave, leave days, days and contact changes for other people; the second approver; [its texts](hr-writes-texts.md) (#383, P282) |
| [HR's requests for other people](hr-requests.md) | HR's day off for holiday work, attendance requests and shifts for other people; [its texts](hr-requests-texts.md) (#391, P283) |
| [Checking a mobile number](number-verification.md) | Reverse SMS and vendor QR (P184) |
| [Vendor page and view by contact](vendor-and-contact-view.md) | Next release (P185, P186) |
| [Letters](correspondence.md) | Paper correspondence through the system (P21) |

**Operations**

| Guide | Covers |
|:--|:--|
| [Building and deploying](operations-build-and-deploy.md) | Pins, images, rendering and the stacks |
| [Releasing a change](operations-release-and-promotion.md) | Branch, test, merge, main, production, and the drift check |
| [The test site](operations-test-site.md) | The permanent test site and its one-way refresh |
| [Backups and recovery](operations-backups-and-recovery.md) | Backups, restore drills and the quarterly check |
| [Monitoring and alerts](operations-monitoring-and-alerts.md) | Checks, metrics, logs and alert mail |
| [Virus scanning](virus-scanning.md) | The shared scanner: what happens to an infected file in Drive, mail, chat and documents (P273) |
| [The upstream watch and our copies](operations-upstream-watch-and-copies.md) | Findings, our own copies, licence changes |
| [Our changes upstream and our posts](operations-upstream-changes-and-posts.md) | The register, upstream posts, the open-source list |
| [Branding and client identity](operations-branding-and-client-identity.md) | Our branding, replacing it, keeping client identity out |
| [Work items and records](operations-work-list-and-records.md) | P items, the public work list, decisions, SOPs, guides |
