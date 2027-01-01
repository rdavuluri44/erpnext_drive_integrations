# Standard operating procedures (SOPs)

Every step the system relies on a **person** to do or check, because no code enforces it, has a written SOP here
(P96; working agreements, 26 November 2026). SOPs are written alongside the build, not after it.

- **One SOP per procedure**, written for **roles**, never for named people: purpose, who, when, what is checked, what
  is recorded and where, and what to do when it goes wrong. Use the [template](#template) below.
- **Public here, private companion:** client names, site names, host names, live object names, accounts and contacts
  go in the private operations repository's companion, not here. A public SOP says "see the private companion" at
  the step that needs them.
- **Kept current:** a change that adds or alters a manual step updates its SOP in the same pull request; a design
  decision that creates one names the SOP to be written. An SOP describes what is **live**; a step that is decided
  but not built is marked *draft, applies when built*.
- **Design decisions describe use** (owner, 26 November 2026): when a decision says how people will use the
  system (who does what, on which device, what they see, what happens when it goes wrong), it is written into the
  SOPs in the same change, without waiting to be asked: the picture by role in
  [How we use the system](how-we-use-the-system.md), and the steps in the procedure concerned.

**Start here:** [How we use the system](how-we-use-the-system.md) (sign-in, UNformat ERP and attendance, by role).

## Inventory (study of 26 November 2026)

Built from the decision log, the P list, the module READMEs, the runbooks and the private records. **Status:**
*in use* (people do it today), *partly* (some of it, or on test only), *designed* (decided, not built), *gap*
(referred to but never described). **SOP:** a link once written; otherwise still to write. **Private:** needs a
private companion.

### A. Sign-in and identity

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| A1 | Invite a new user (approved group, 1–5 attempts, approved passkey provider) | admin | new person | in use | [invite a user](invite-a-user.md) | yes |
| A2 | Lost-passkey recovery: the project manager checks the phone in person and confirms, then the admin invites | project manager, admin | lost device or passkey | in use | [invite a user](invite-a-user.md) (recovery part) | yes |
| A3 | Administrator bootstrap and the owner's emergency sign-in link | owner, operator | fresh instance, lockout | in use | [first administrator](first-administrator-and-emergency-sign-in.md) | yes |
| A4 | Group membership, including the Apple exception group | admin; owner decides the exception group | joiner, role change, review | in use | [sign-in groups](sign-in-groups.md) | yes |
| A5 | Change the approved passkey providers | operator via PR, owner go | policy change | in use | [passkey providers](passkey-providers-change.md) | yes |
| A6 | Acting as somebody else is off; a service account's passkey from the server | owner decides; operator | service account set-up | draft | [impersonation](admin-impersonation.md) | yes |
| A7 | Joiner access app by app (ERP roles, site membership, mailbox, Drive and DMS first sign-in) | admin | joiner | partly | [joiner access](joiner-access.md) | yes |
| A8 | Sign-in and logout acceptance after a sign-in or ERP deploy | owner | every such deploy | in use | [sign-in check](sign-in-check-after-deploy.md) | yes |
| A9 | Onboarding in UNformat ERP: identity check, then admin approval (P82) | project manager, admin | "Request access" | partly (server built, on test) | [onboarding](onboarding-identity-and-biometrics.md) | no |
| A10 | Only the person's own fingerprints and face on the phone; confirmation in the app (P82) | project manager, employee | onboarding | partly (server built, on test) | [onboarding](onboarding-identity-and-biometrics.md) | no |
| A11 | Re-onboarding after a 5-miss erase, or a new, lost or replacement phone (P82) | employee, project manager, admin | lockout, phone change | partly (server built, on test) | [onboarding](onboarding-identity-and-biometrics.md) | no |
| A12 | Device and session review (phones and computers); unused-key grace days per group (P82) | admin | periodic, leavers | designed | [device review (draft)](device-and-session-review.md) | no |
| A13 | Dual approval for super-administrator access (P28) | two approvers | before privileged sessions | designed | [dual approval (decided, P28)](super-admin-dual-approval.md) | yes |
| A15 | Handling alerts about sign-ins from unusual places or networks; marking office and site networks as usual (P82) | admin | on each alert | designed | [admin alerts](admin-alerts-and-daily-checks.md) | yes |
| A16 | The first admin's phone key: a one-time approval on the server in the owner's name, because approvals need a key phone and at the start nobody has one (owner, 5 Dec) | owner, operator, first admin | once per system | partly (built, not yet on test) | [first admin's phone key](first-admin-phone-key.md) | yes |
| A18 | Verifying a mobile number in person when the SMS check did not work: the project manager calls the number on record and sees that phone ring (P184; owner, 4 Dec) | project manager, admin | the app says "Your manager will call you" | partly (built, not yet on test) | [number check in person](number-check-in-person.md) | no |
| A19 | The number check's receiver phones: the admin designates a few receiving numbers, each the SIM in a person's own Android phone; adding one with its test message, the alerts, changing, removing, a lost phone (P184; owner, 5 Dec) | admin, each receiver | adding or changing a receiver; on an alert | partly (server built, not yet on test; the app's receiver module not built) | [receiver phones](number-check-receiver-phone.md) | yes |
| A20 | A vendor verifies a mobile number from a web page or a public QR code, by sending one SMS from that phone; what staff do when it cannot work (P184; owner, 4 Dec) | purchase team, admin | inviting a vendor; a vendor says it does not work | partly (server and page built, not yet on test; the vendor form's step not built) | [vendor number check](vendor-number-check.md) | no |
| A21 | Block a person now from the admin's phone: their face phones removed, their phone key suspended, all their sign-ins ended; lifting the block (P183) | admin, on their own key phone | a phone lost or stolen, an account taken over, access that must end at once | partly (server calls built; applies when the app's screen is released) | [block a person now](block-a-person-now.md) | no |
| A22 | Naming the owner, the owner's confirmation, master password and recovery email; installing heads, HR Head and administrators, and confirming that list; passing ownership on (P398) | owner, first administrator | set-up, a change of person | draft, applies when released | [owner: set-up and passing on](owner-setup-and-passing-on.md) | yes |
| A23 | Pausing another administrator in an emergency; the owner lifts it or removes the person (P398) | admin, owner | an administrator's phone or account in doubt | draft, applies when released | [emergency pause](administrator-emergency-pause.md) | yes |
| A24 | Getting ownership back after a lost phone: master password, recovery email, vote; stopping a request (P398; to be revisited) | owner, admins | the owner's phone is lost | draft, applies when released | [getting ownership back](ownership-recovery.md) | yes |
| A25 | The last resort: naming the owner on the server (P398) | operator | every other way failed | draft, applies when released | [last resort on the server](ownership-last-resort-on-the-server.md) | yes |
| A26 | A copy of all company files or the database made by hand on the server: a written reason and two administrators (P398) | administrator, second administrator, operator | rare: moving to another system | in use | [copy of company files](copy-of-company-files.md) | no |
| A27 | Personal data: one record for an administrator, a window for setting up or migration, the look before the release (P398) | owner, administrator, HR Head | a record to repair; a new company or a migration | draft, applies when released | [personal data](personal-data.md) | no |
| A28 | An app password was made in the sign-in service: read the alert, delete it, ask the person (P360) | admin | on the alert | draft, applies when released | [app password alert](app-password-alert.md) | no |
| A29 | Somebody used another person's sign-in code: sign out, find out who was at that computer, HR (P422) | everybody, then admin and HR Head | when the phone names a wrong computer, or on the alert | draft, applies when released | [code misuse](phone-code-misuse.md) | no |
| A14 | Leaver offboarding across every app; the Frappe HR exit procedure triggers key removal and purges the app data (owner, 26 Nov) | HR, admin | person leaves | designed | [leavers](leaver-offboarding.md) (draft) | yes |
| A16 | Chat names for everyone before a release (`firstname.initial`, made by a script from the sign-in service); the old Notices rooms closed on test (P146) | admin | before a release that brings chat to more people | designed | [chat names](chat-names.md) (draft) | yes |
| A17 | Office computers: issue and remove company certificates, keep the allow-list (P82) | admin | new, replaced or departing computer; monthly | designed | [office computer certificates](office-computer-certificates.md) | yes |
| A18 | The phone's key: enrolment through the app's invitation, replacement, removal, and reading a refusal (P82) | admin, project manager, employee | new person or phone, loss, leaver, refusal | partly (test) | [the phone's key](phone-key.md) | yes |

### B. Mobile app and devices

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| B1 | Build, sign and distribute the app (and signing-key custody) | maintainer, owner go | each release | designed; key custody a gap | — | yes |
| B2 | Photo-store Drive account and its token renewal | operator | set-up, renewal failure | in use | [photo store account](photo-store-drive-account.md) | yes |
| B3 | Drive spaces and their members; the Admin role in Drive; per-person storage quota (not decided) and camera viewers ([cameras](cameras.md)) | owner decides; admin | new space, joiner, request, quarterly | in use (spaces); quota not decided | [Drive spaces](drive-spaces-and-access.md) | yes |
| B4 | Field attendance phones: registering one (hardware attestation), a lost or stolen phone (removal, wipe), a phone that has not synced, the role ending, "update needed" (P135, P155, P159) | employee, HR Head, admin | new phone, loss or theft | in use on test | [field phones](field-phones.md) | no |
| B5 | Camera access on the Desk (admins only for now) and the ERP's account on the recorder, its password and token (P87) | owner decides; admin, operator | access change, set-up, rotation | designed | [cameras](cameras.md) | yes |
| B6 | The phone alert key (Firebase): placed per site, restricted to the app, rotated | owner, operator | set-up, exposure, yearly | in use | [phone alert key](phone-alert-key.md) | yes |
| B7 | Publish an app release on the download page: the signed file, its version and SHA-256, the page checked from a phone that is not signed in; going back to an earlier release (P143) | admin, owner (SHA-256) | each release | designed | [app release](app-release.md) | yes |
| B8 | Change the phone app's settings (modules by role, lock times, formats, chat and mail, automatic check-out, location age), checked by the numbered settings version (P141) | admin, owner (security settings) | when the organisation changes how it works | designed | [phone app settings](phone-app-settings.md) | no |
| B9 | Register the native app with a site: its OAuth client ID, app ID and signing-key fingerprint into the private profile (P134) | owner (fingerprint), operator | first sign-in on a site, new signing key | designed | [native app link](native-app-link.md) | yes |
| B10 | Diskless thin clients: build, try and roll out an image; roll back; a PC that will not start (P166) | operator, owner go | security fix, profile change, monthly | designed | [thin-client image](thin-client-image.md) (draft) | yes |
| B11 | The "thin client only" group: adding and removing a person (P193) | admin, owner decides | owner names a person; thin client on their desk | designed | [thin-client-only group](thin-client-only-group.md) | yes |
| B12 | Turning an old PC into a thin client: back up, erase one internal disk (quick or full) and install the thin client from the stick's menu; the TPM 1.2 note; what to do on failure (P233) | operator; admin approves | an old PC given to the thin client | built, not released | [old PC into a thin client](thin-client-erase-and-install.md) | no |
| B13 | Enrolling a company's thin clients: the enrolment code and sheet, a Universal Client's first start (P235) | admin, IT or the person at the PC | once per company; every new PC | designed | [thin-client enrolment](thin-client-enrolment.md) (draft) | yes |
| B14 | Personal on thin clients: a site off or on, restricted hours and short sessions, taking the role from a person, a misuse report (P236) | admin, owner decides | weak connection; owner decides; a misuse report | designed | [Personal on thin clients](thin-client-personal.md) | yes |
| B15 | Approving a waiting thin client or Windows client (P198: section A2; removing one is in [the private network's devices](private-network-devices.md)): the person at the PC phones the admin and reads the code; the admin finds it on the page "Thin clients waiting", types its last six characters and approves; refusing an entry nobody expected and checking for a lost stick; the typed-code command as the fallback; installing the approval service and rotating its secret and key (P234) | person at the PC, admin, operator | a new or moved PC, 30 days passed | designed | [approving a thin client](thin-client-approval.md) | yes |
| B16 | Sign a phone app release with the owner's key: making the key once, building the release from `main`, signing on the owner's computer, the yearly backup check (P228) | owner | once; each release; yearly | designed | [app signing](app-signing.md) | yes |
| B17 | Removing Windows or Linux from a thin-client PC: the last user's written agreement, the files saved, "Remove Windows (keep the thin client)" (P296; "Remove Windows from this PC" before) with ERASE typed twice, the check afterwards (P266) | operator; last user or manager agrees | a PC next to Windows to become a thin client only | built, not released | [remove the other system](thin-client-remove-other-system.md) | no |
| B18 | Looking inside a thin client: the admin's SSH key in the signed settings, the PC started from a stick and approved, `ssh root@<address> tc-diag` over the private network, reading the PC, its disk controllers and the Windows installer's notes; every session logged (P287) | admin; operator keeps the keys | a PC that will not install or start, sends no report, or behaves oddly | built, not released | [look inside](thin-client-look-inside.md) | no |
| B19 | Checking a PC before installing the thin client: start from a stick, "Check this PC" (P296; "Check PC compatibility to install Thin Client alongside your OS" before), read the result and its reasons, fix what they say (AHCI, BitLocker, room, network) or install next to Windows in the same session (P293) | IT at the PC; admin reads the full result | before installing on a PC, or when an install failed | built, not released | [check a PC](thin-client-check-pc.md) | no |
| B20 | Looking up a LocalSend transfer: who sent whom which file, its fingerprint and result, from the read-only record (P329) | admin, owner decides | a request about a file, a complaint, a virus found | draft, applies when built | [LocalSend transfer lookup](localsend-transfer-lookup.md) | yes |
| B21 | Reports from phones: telling a person once what the app sends, reading reports with the reader account, checking the read log, ending the screen part (P331) | owner, owner's admin, agents | a new person; a problem; the end of the screen part | draft, applies when built | [reports from phones](test-phone-reports.md) | yes |
| B23 | Installing the Windows client on a PC, without administrator rights; repairing and removing it (P198) | person at the PC, admin | a person gets it; a new PC | draft, applies when built | [installing the Windows client](windows-client-install.md) | yes |
| B24 | Seeing a person's window to help them: they ask, somebody above them or an administrator takes it, the person allows each time (P198, P347) | the person; the helper; HR keeps who reports to whom | a person asks for help | draft, applies when built | [seeing a window to help](windows-client-support-viewing.md) | yes |
| B25 | Approving a website: read the address and the reason, look at the site, answer the three questions, set the ticks, approve or refuse; read what others approved against a guideline; go through the list (P374, P397) | admin | each request, every three months | designed | [website approval](website-approval.md) | no |
| B26 | The browser is off for everybody: a pass, the way back, the Apple devices (P198) | admin, operator; owner reads it weekly | before the switch; no PC for a day; all clients fail; an Apple app is out | draft, applies when released | [browser block and pass](browser-block-and-pass.md) | yes |
| B22 | Admin work on a computer: starting a settings change there, confirming it on the key phone, what the owner does after a "Not me", reading the device mark once on the test site (P364) | admin, owner | a change at a desk; an alert | draft, applies when built | [admin on a computer](admin-on-a-computer.md) | no |
| B23 | The private network's devices: approving a stick that waits, taking a lost or retired device off, a one-time key for a new one, build machines, the page's API key (P196, P279) | admin | a stick waits for approval; a device lost, retired or new; the API key expires | built, trial | [the private network's devices](private-network-devices.md) | yes |

### C. Attendance and HR

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| C1 | Set up a project for field attendance from scratch: the Field Site (one per project, its fence), shifts, members and their roles with departments, the site settings, the approval screen, the hand-marking and exception settings, then teams and faces (P159) | admin, HR Head, HR Exec, project manager | new or changed project | designed | [project setup](field-project-setup.md) | yes |
| C2 | Teams by department: the HR Exec asks for a worker's first team and team changes, the approver the screen names decides; marking another team's worker of the department, flagged for the project manager (P159) | HR Exec, HR Head, project manager, supervisor | worker joins or moves | designed | [teams](field-teams.md) | yes |
| C13 | Who does what in field attendance, by role: admin, HR Head, HR Exec, project manager, engineer, supervisor, worker (P159) | everyone | taking a role | designed | [roles](field-roles.md) | yes |
| C3 | Mark the team's attendance by face: capture sessions, marking by hand after the failed checks, another team's worker of the department, the sync limit (P155, P159) | supervisor, engineer, HR Exec | every shift | in use on test | [team capture](team-capture.md) | no |
| C4 | Attendance approval (single and bulk, offline-marked entries) | project manager | daily | in use | [attendance approval](attendance-approval.md) | no |
| C5 | Self check-in and check-out: the server's shift, the selfie and face check per site, no location, made-up locations, a project manager away from the site (P122, P155) | employee, project manager, HR Head | every shift | in use on test; biometric when P82 is built | [own check-in](own-check-in.md) | no |
| C6 | Corrections, returns, void and cancel (P24) | supervisor, project manager, HR | errors | **gap**: rules not agreed | — | no |
| C7 | Face enrolment of field workers with one good phone (P95); since P159 the HR Exec of the project (or the HR Head or the admin) registers, the project manager alone confirms | HR Exec, HR Head, project manager | onboarding, model change | designed | [face enrolment](field-face-enrolment-and-consent.md) (being rewritten, #212) | yes |
| C8 | Face consent and attendance without a registered face (P95); no withdrawal by the worker, and since P159 no removal by hand: the face goes when the employee is set to Left; [agreement draft](face-attendance-agreement.md) | HR Exec, HR Head, project manager, worker | onboarding, leaving | designed | [face enrolment](field-face-enrolment-and-consent.md) (being rewritten, #212) | yes |
| C9 | Uncertain matches and the offline queue: the project manager approves only the server's suggestion or rejects (P95, P135) | supervisor, project manager | after capture or sync | in use on test | [attendance approval](attendance-approval.md) step 7, [team capture](team-capture.md) step 7 | no |
| C10 | Legal opinion on face attendance (P95) | owner | see P95 | designed | — | yes |
| C11 | Team tasks: the level of each designation, a person's projects and departments at onboarding, giving and following tasks, leavers' open tasks (P121) | HR manager, managers, everyone | new designation, onboarding, move, daily work, person leaves | partly | [team tasks](team-tasks.md) (draft) | no |
| C12 | Review an attendance exception (a rejection, or a supervisor review after many marks by hand): find the cause (supervisor, process, technical, other), record the action taken, link the attendance HR recorded when the worker did work, close it (P156; since P159 a rejection's by the project manager, a supervisor review's by whom the approval screen names) | project manager, HR Head, HR Exec | each rejection; reminder after the set days | designed | [attendance exception review](attendance-exception-review.md) | no |
| C14 | The daily attendance closing: HR enters the day of every worker without attendance, with the reason; late marks; what is still open goes to the HR Head (P416) | HR Exec, HR Head, project manager (looks) | every working day | built, not yet on test | [daily attendance closing](daily-attendance-closing.md) | no |
| C15 | Nobody under 18: the identity document at registration, and the list of people already on record (P421) | HR Exec, HR Head | new person; the list weekly, then monthly | built, not yet on test | [nobody under 18](nobody-under-18.md) | no |
| C19 | The unfinished papers: every department settles the papers of the day before by noon; who sees them is chosen by an administrator (P417) | the people chosen, administrator | every working day | built, not yet on test | [unfinished papers](unfinished-papers.md) | no |
| C16 | The phone's live-check model files built by us: rebuild, compare answers, replace only by pull request (P135) | operator, owner | source or tool change, a failed check | in use | [model files built by us](face-model-files-built-by-us.md) | no |
| C17 | Set up ERPNext workflow approvals: tick "Sends for approval" and "Withdraws the request" on the right transitions, submit and cancel only through the workflow, nobody approves their own request; the ready routes for leave, expense claims and shift requests: make, check, switch on, switch off (P118) | admin, operator | every new or changed workflow; after the first P118 migrate | designed | [workflow approvals](workflow-approvals.md) | no |
| C18 | A missed check-in claimed with the site entry and exit times: the person sends a reason, the approver on record decides with that day's times; off until the owner's switch and agreement version 6 (P288) | employee, approver, HR, owner | a day without a check-in | built | [missed check-in claim](missed-check-in-claim.md) | no |

### D. Mail

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| D1 | Sender accounts and their source-address restriction | operator | network change, recreate | in use | [sender accounts](mail-sender-accounts.md) | yes |
| D2 | Mailbox membership and send-as (shared, and the personal ones moved from the old provider) | HR Head decides (an HR Head's own: owner); admin | joiner, role change, leaver, quarterly | in use | [mailboxes](mailboxes-and-membership.md) | yes |
| D3 | Mail server after a restart (settings reload) | operator | reboot, upgrade | in use | [mail server restart](mail-server-restart.md) | yes |
| D4 | Mail archive access and its access-log review | owner approves; archive reader | business or legal request; quarterly review | in use | [mail archive](mail-archive-access.md) | yes |
| D5 | Keeping company mail, drafts clean-up, the seven-year purge (staff notice not decided) | owner, operator | set-up; before enabling the purge | in use (keeping); purge after review | [mail retention](mail-retention-and-purge.md) | yes |
| D6 | Mail domain cutover, MX and reverse-DNS changes | owner, operator | cutover | designed (paused) | [domain cutover](mail-domain-cutover.md) | yes |
| D7 | Mail in the phone app: the production return link, the alert key and its change, the alert check (P148, P149) | operator, owner go | release batch, key change, restore | designed | [mail in the phone app](mail-in-the-phone-app.md) (draft) | yes |
| D8 | The emergency account of the documents app | owner; operator | release; a task that needs full rights | draft | [documents emergency account](documents-emergency-account.md) | yes |

### E. Documents, Drive and editor

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| E1 | A file will not open (do not delete; rescue, restore a version) | user, admin | incident | in use | [file will not open](file-will-not-open.md) | no |
| E2 | Editor bridge after a Drive restart | operator | restart, release, repair alert | in use (automatic, checked by hand) | [editor after a Drive restart](editor-bridge-after-drive-restart.md) | yes |
| E3 | Document-worker enrolment per owner | operator | new owner, leaver, test refresh | in use | [document worker](document-worker-enrolment.md) | yes |
| E4 | Vendor KYC and amendment review | ERP staff, approver | vendor onboarding | in use, no checklist | — | no |
| E5 | Preparing a spreadsheet before upload: clear the filters (until the editor is fixed) | everyone | before an upload | in use | [spreadsheet upload](spreadsheet-upload.md) | no |

### F. Backups and recovery

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| F1 | Quarterly recovery-essentials check | owner | every 3 months | in use | [quarterly check](quarterly-recovery-check.md) | yes |
| F2 | Offline USB copy (steps, frequency, encryption, storage place) | owner | periodic | **gap** | [offline copy](offline-usb-copy.md) | yes |
| F3 | Backup-store protection and snapshot rollback | owner | storage change, ransomware | partly | [store rollback](backup-store-rollback.md) | yes |
| F4 | Full restore or rehearsal on a clean server | operator | disaster, rehearsal | in use | [full restore](full-restore.md) | yes |
| F5 | Watching backup, restore-drill and monitoring results: the admin receives the alerts, plus a Desk widget for the sign-in admin (P72, P53) | admin | daily | partly | [admin alerts](admin-alerts-and-daily-checks.md) | yes |
| F6 | Restore one file, record or mailbox | operator | user request | **gap** | [restore one item](restore-one-item.md) | yes |
| F7 | The private network's control server lost or damaged: restore its volume, or enrol every device again (P201) | operator, owner decides | probe or drill failure, host lost | designed | [control server recovery](private-network-server-recovery.md) | yes |

### G. Releases and deployments

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| G1 | Production promotion (plan, rollback point, logs, checks, drift, release record) | operator, owner go | each release | in use | [production release](production-release.md) | yes |
| G2 | Advisory and adoption checks; upstream-watch digest | agent, owner | promotion, upgrade, new dependency | in use | [advisories and adoption](security-advisories-and-adoption.md) | no |
| G3 | Upgrade checklist: walk the register | operator | version change | in use | [upgrade checklist](upgrade-checklist.md) | yes |
| G4 | Re-check manual live settings | operator | upgrade, recreate, reboot | in use | [live settings](live-settings-recheck.md) | yes |
| G5 | Move a hand-made service onto the repository build | operator, owner | migration | in use | [moving a service](move-hand-made-service.md) | yes |
| G6 | Planned reboot and after-restart checks | operator | kernel update, restart | in use | [planned reboot](planned-reboot.md) | yes |
| G7 | Install host timers by hand | operator | new host, rebuild | in use | [host checks](host-checks-install.md) | yes |
| G8 | Test-site deployment | operator, developer group | each test deploy | partly | [test deployment](test-site-deployment.md) | yes |
| G9 | Test data refresh | owner, System Manager | on demand | in use | [test data refresh](test-data-refresh.md) | yes |
| G10 | Production approval on GitHub and a break-glass deploy or rollback | owner | P71 | designed; break-glass a gap | [approval and break glass (draft)](production-approval-and-break-glass.md) | yes |
| G11 | An upstream changes its licence: hold at the last suitable version and part ways (P124) | operator, owner | watch finding | partly | [licence change](upstream-licence-change.md) | no |
| G13 | Decide every upstream-watch finding within the week; record it in `docs/upstream-findings.json` (P130) | operator, owner | each digest, an overdue alert | in use | [decide every finding](upstream-findings-decisions.md) | no |
| G12 | Rebuild from our own copies of the upstream components; quarterly drill (P124) | operator | upstream gone, every quarter | partly | [restore from copies](upstream-copies-restore.md) | yes |
| G17 | The phones that approve updates: the first one, adding and removing a phone, a lost phone (P198) | owner, admin | once; a new administrator; a lost phone | draft, applies when built | [update approval phones](update-approval-phones.md) | yes |
| G15 | Making, approving on a phone and publishing a version of the Windows client; approving it again before its 60 days end (P198; ~~with a signing key and its spare~~) | operator, admin, owner go | once; each release; every 45 days | draft, applies when built | [Windows client release](windows-client-release.md) | yes |
| G16 | A critical browser fix is late for the Windows client: the owner decides whether to pause (P198) | operator, owner decides | Chrome fixes a critical flaw and Electron has no release with it | draft, applies when built | [late browser fix](windows-client-late-browser-fix.md) | yes |
| G14 | The launch load test on the test site, with the test-only stand-in for the phone hardware check (P144) | operator | before the first app release; after a face-sync or server change | designed | [load test](load-test.md) (draft) | yes |

### H. Security and secrets

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| H1 | Secret exposure and rotation (one step per secret) | agent reports, operator rotates | exposure, schedule | in use | [secret exposure](secret-exposure-and-rotation.md) | yes |
| H2 | Certificate renewal and its reminder | operator | before expiry | **gap**: no reminder | [certificates](certificate-expiry.md) | yes |
| H3 | DNS changes at the registrar | owner | cutover | ad hoc | [DNS changes](dns-changes.md) | yes |
| H4 | Retire a host (keys, tailnet device, old sign-in providers) | operator, owner | retirement | used once | [retire a host](retire-a-host.md) | yes |
| H5 | VPN devices and branch routers | admin, owner | P29, P48 | designed | — | yes |
| H6 | Clean up throwaway servers and temporary login files after tests | operator | after a test | in use | [cleaning up after a test](cleanup-after-tests.md) | yes |
| H7 | Calls in chat: only over the private network; proving that the call server is closed; calls with people on other Matrix servers (P140) | employee, admin, operator | any call; each deployment; a change of the setting | designed | [calls in chat](chat-calls.md) | yes |
| H8 | Phone app key: enrolment with the fingerprint witness step, and re-keying by live face match plus the project manager (P172) | person, project manager, HR, admin | new person, new phone, added fingerprint, lost key | designed | [enrolment and re-keying](app-key-enrolment-and-rekey.md) | yes |
| H9 | Second devices: QR sign-in, tablets for top executives, approvals on the phone only, the network rule (P172) | person, admin | working at a desk or on a tablet | designed | [second devices](second-devices.md) | no |
| H10 | Work from home, asked and approved with the leave application (P172) | person, approver, HR | leave with work | designed | [work from home](work-from-home.md) | no |
| H11 | Promoters exempt from check-in: the admin's list (P172) | admin, owner | promoter set up or removed; quarterly | designed | [promoters exemption](promoters-check-in-exemption.md) | no |
| H12 | Recording a site's boundary by walking its edge; inviting someone to do it (P177) | admin, site engineer, project manager | new site, changed site, wrong boundary | designed | [site boundary](site-boundary.md) | yes |
| H13 | A reported or found infected file; files that came in while the scanner was down (P273) | employee, admin, operator | a report, a refused file, the scanner alert resolved | designed | [infected file](infected-file-report.md) | no |
| H17 | Mails with files are waiting: repair the filter or let mails pass whole (P17) | admin, operator | the alert "Mails with files are waiting" or "New mails are waiting" | designed | [mails are waiting](mail-files-waiting.md) | yes |
| H18 | A mail is missing in the archive: find why the copy did not come (P17) | admin, operator | the alert "A mail is missing in the archive." or that its daily check did not run | designed | [missing in the archive](mail-missing-in-the-archive.md) | yes |
| H14 | HR acting for someone: leave, leave days, days and contact details on the key phone, with a reason (#383, P282) | HR | a person asks HR | decided | [HR acting for someone](hr-acting-for-someone.md) | no |
| H15 | Second approver for leave allocations above the owner's limit (#383, P282) | owner, HR Managers | a waiting allocation | decided | [second approver](hr-allocation-second-approver.md) | no |
| H16 | HR's requests for other people: a day off for holiday work, on-duty or work-from-home days, a shift, decided by the person's approver on record (another HR person when none, and for a shift); the first day after release: the HR Head links staff records again (#391, P283) | HR, HR Head, admin | a person asks HR; the release; a new joiner | decided; the texts added after 16 December wait for the owner | [HR's requests for other people](hr-requests-for-someone.md) | no |

### I. Records and publication

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| I1 | Event receipts for manual changes, incidents, deploys and rollbacks | operator, agent | each event | in use | [event receipts](event-receipts.md) | yes |
| I2 | Handover, release log, decision log, PR test record and overlap review | agent, owner | session close, each PR | in use | [session records](session-records.md) | yes |
| I3 | Publish the public P list (leak scan, report read) | agent, owner | each P list change | in use | [publish the P list](publish-p-list.md) | yes |
| I4 | Upstream posts | agent, owner | needs and workarounds | in use | [upstream posts](upstream-posts.md) | no |
| I5 | Review a pull request before the owner merges: work item, tested commit, overlap, another author's work accepted by name | owner's agent, maintainer, owner | each pull request | in use | [pull request review](pull-request-review.md) | yes |
| I6 | Open, close and publish work items (P public, PP private, numbers never reused) | whoever works, owner | each new or finished item | in use | [work items](work-items.md) | yes |

### J. Clients and branding

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| J1 | Client-identity guard (diff search, fingerprints, leak response) | agent, owner | each push, new client, leak | in use | [identity guard](client-identity-guard.md) | yes |
| J2 | Replace the branding per deployment | operator | new deployment or client | partly | [replace the branding](replace-branding.md) | yes |
| J3 | Demo site per prospect | admin | new prospect | designed | — | yes |
| J4 | Test outbound allow list and test recipients' consent | admin | test flows | designed | — | yes |
| J5 | Licence and contract review before the first client | owner | before the first client | in use | [licence-and-contract-review](licence-and-contract-review.md) | yes |
| J6 | The company front page: profile texts and look, the production route | owner, operator | set-up, change of look or domain | in use | [front page](website-front-page.md) | yes |

### K. Chat

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| K1 | The company's list of chat spaces and rooms; what the bot keeps by itself | owner decides; admin | new office or site, quarterly | in use | [chat spaces and rooms](chat-spaces-and-rooms.md) | yes |
| K2 | Communicating with outsiders through the company bot; the front desk; room members | outside-room members, front desk, admin, operator | every outside message; a change of rooms, members or the secret | first part built, not deployed | [outside communication](outside-communication.md) | yes |

### L. Files, links, numbers and letters (owner, 4 December 2026)

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| L1 | Sending a full copy by email with a legal reason (P17) | sender, admin | legal need | partly (server rule and record built, not yet on test; no screens yet; the reasons wait for the lawyer) | [legal copy](legal-copy-by-email.md) | yes |
| L4 | Sending a file by link on our own page; a link sent to the wrong person; a recipient who cannot open it (P182; owner, 4 Dec); a link to a file-sharing service sent to us (P397) | sender, admin, owner | every file sent; on a wrong send or a complaint | partly (server built, not yet on test; no screens yet) | [file links](file-links.md) | yes |
| L5 | ERP attachments in Drive and links in ERP mail: switching on, listing record types, a file that does not open (P17, P20; owner, 4 Dec) | admin | at switch-on; a new record type; a reported file or mail | partly (server built, not yet on test) | [ERP attachments and mail links](erp-attachments-and-mail-links.md) | yes |
| L6 | The archive for old files: the two stores and the key, switching a kind on, a file that does not come back, a lost store (P397) | admin, operator | set-up; an alert; every quarterly recovery check | draft, applies when released | [archive for old files](file-archive.md) | yes |
| L7 | The record of administrators: the notice, the weekly report, a missing day (P398) | owner, operator | at the start; a new administrator; every Monday; an alarm | draft, applies when released | [record of administrators](admin-record.md) | yes |
| L8 | Letting an auditor or inspector read: whose address it is, what they need, a lost laptop, stopping early (P414) | department, its head, admin | every audit or inspection | draft, applies when built | [outside access](outside-access.md) | yes |

### M. Office phone system (P167)

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| M1 | Install the phone system on its own VM, sign-in, the backup-door password, adding and removing people (P167) | operator, owner, admin | install, joiner, leaver | partly (trial) | [office phone system](office-phone-system.md) | yes |

### Gaps to settle (no procedure yet, or only a draft)

Lost or stolen phone (B4); attendance corrections and
cancel rules (C6); app signing-key custody (B1); secret rotation (H1); test clean-up (H6); vendor KYC checklist (E4).

Written on 1 December 2026, with the owner's decisions of the same day: the offline USB copy (F2), restoring a single file, record or mailbox (F6), the break-glass deploy (G10), certificate warnings (H2), impersonation (A6) and dual approval (A13, to be built under P28). The workflow guides (`docs/guides/`) link each SOP from their part 6.

Written on 1 December 2026 for P162 (every decision in its SOP), workspace apps: Drive spaces (B3), the photo store account (B2), the phone alert key (B6), the mail sender accounts (D1), mailboxes (D2), the mail server after a restart (D3), the mail archive (D4), mail retention and the purge (D5), the domain cutover (D6), a file that will not open (E1), the editor after a Drive restart (E2), the document worker (E3), the front page (J6) and the chat list (K1). Still to decide by the owner: a per-person Drive quota (B3), the staff notice before the mail purge (D5) and how often the archive reader's sign-ins are reviewed (D4; quarterly until decided).

## L. Files, links, numbers and letters (owner, 4 December 2026)

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| L1 | Sending a full copy by email with a legal reason (P17) | sender, admin | legal need | designed | [legal copy](legal-copy-by-email.md) | yes |
| L2 | Lost phone: ending every session (P183) | employee, admin | lost phone | designed | [lost phone](lost-phone-end-all-sessions.md) | yes |
| L3 | Number check fallback and the SMS receiver (P184) | project manager, admin | failed check, daily | designed | [number check](number-check-and-sms-receiver.md) | yes |
| L4 | Sending a physical original (P21) | drafter, approver, front desk | original demanded | designed | [paper exceptions](correspondence-paper-exceptions.md) | yes |

## Template

```markdown
# <Procedure name>

**Status:** in use | draft, applies when built (P..) · **Owner of this SOP:** <role> · **Last reviewed:** <date>

## Purpose
Why this is done by a person, and what goes wrong if it is skipped.

## Who
Roles only (owner, admin, project manager, HR, supervisor, employee, operator).

## When
The trigger, and how often.

## Steps
1. ...

## Checks
What must be true before finishing.

## Record
What is written down, where, and how long it is kept.

## When it goes wrong
Who to tell, and what to do.

## Private companion
Which details are in the private operations repository (if any).
```
