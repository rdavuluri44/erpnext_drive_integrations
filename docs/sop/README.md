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
| A6 | Admin impersonation (reason, logging) | admin | service account set-up | in use, not described | [impersonation](admin-impersonation.md) | yes |
| A7 | Joiner access app by app (ERP roles, site membership, mailbox, Drive and DMS first sign-in) | admin | joiner | partly | [joiner access](joiner-access.md) | yes |
| A8 | Sign-in and logout acceptance after a sign-in or ERP deploy | owner | every such deploy | in use | [sign-in check](sign-in-check-after-deploy.md) | yes |
| A9 | Onboarding in UNformat ERP: identity check, then admin approval (P82) | project manager, admin | "Request access" | designed | [onboarding](onboarding-identity-and-biometrics.md) | no |
| A10 | Only the person's own fingerprints and face on the phone; confirmation in the app (proposal) (P82) | project manager, employee | onboarding | designed | [onboarding](onboarding-identity-and-biometrics.md) | no |
| A11 | Re-onboarding after a 5-miss erase, or a new, lost or replacement phone (P82) | employee, project manager, admin | lockout, phone change | designed | [onboarding](onboarding-identity-and-biometrics.md) | no |
| A12 | Device and session review (phones and computers); unused-key grace days per group (P82) | admin | periodic, leavers | designed | [device review (draft)](device-and-session-review.md) | no |
| A13 | Dual approval for super-administrator access (P28) | two approvers | before privileged sessions | designed | [dual approval (decided, P28)](super-admin-dual-approval.md) | yes |
| A15 | Handling alerts about sign-ins from unusual places or networks; marking office and site networks as usual (P82) | admin | on each alert | designed | [admin alerts](admin-alerts-and-daily-checks.md) | yes |
| A14 | Leaver offboarding across every app; the Frappe HR exit procedure triggers key removal and purges the app data (owner, 26 Nov) | HR, admin | person leaves | designed | [leavers](leaver-offboarding.md) (draft) | yes |
| A17 | Office computers: issue and remove company certificates, keep the allow-list (P82) | admin | new, replaced or departing computer; monthly | designed | [office computer certificates](office-computer-certificates.md) | yes |

### B. Mobile app and devices

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| B1 | Build, sign and distribute the app (and signing-key custody) | maintainer, owner go | each release | designed; key custody a gap | — | yes |
| B2 | Photo-store Drive account and its token renewal | operator | set-up, renewal failure | in use | [photo store account](photo-store-drive-account.md) | yes |
| B3 | Drive spaces and their members; the Admin role in Drive; per-person storage quota (not decided) and camera viewers ([cameras](cameras.md)) | owner decides; admin | new space, joiner, request, quarterly | in use (spaces); quota not decided | [Drive spaces](drive-spaces-and-access.md) | yes |
| B4 | Lost or stolen phone (remote wipe, key removal, sessions ended) | employee, admin | loss or theft | **gap** | — | no |
| B5 | Camera access on the Desk (admins only for now) and the ERP's account on the recorder, its password and token (P87) | owner decides; admin, operator | access change, set-up, rotation | designed | [cameras](cameras.md) | yes |
| B6 | The phone alert key (Firebase): placed per site, restricted to the app, rotated | owner, operator | set-up, exposure, yearly | in use | [phone alert key](phone-alert-key.md) | yes |

### C. Attendance and HR

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| C1 | Set up a Field Site (fence, accuracy, members, engineer, approval box, check-in block) | admin, HR | new or changed site | in use | — | yes |
| C2 | Worker assignments and shift allocation | HR, supervisor | worker joins or moves | in use, not described | — | yes |
| C3 | Team capture and engineer verification | supervisor, engineer | every shift | in use | — | no |
| C4 | Attendance approval (single and bulk, offline-marked entries) | project manager | daily | in use | [attendance approval](attendance-approval.md) | no |
| C5 | Self check-in and check-out (selfie today; biometric when P82 is built) | employee | every shift | in use; change designed | — | no |
| C6 | Corrections, returns, void and cancel (P24) | supervisor, project manager, HR | errors | **gap**: rules not agreed | — | no |
| C7 | Face enrolment of field workers with one good phone (P95) | HR, project manager, or the worker's supervisor or engineer | onboarding, model change | designed | [face enrolment](field-face-enrolment-and-consent.md) | yes |
| C8 | Face consent, withdrawal, and attendance without a face (P95); [agreement draft](face-attendance-agreement.md) | HR, project manager, supervisor or engineer, worker | onboarding, any time | designed | [face enrolment](field-face-enrolment-and-consent.md) | yes |
| C9 | Uncertain matches and the offline queue (P95) | supervisor, project manager | after capture or sync | designed | — | no |
| C10 | Legal opinion on face attendance (P95) | owner | see P95 | designed | — | yes |
| C11 | Team tasks: the level of each designation, a person's projects and departments at onboarding, giving and following tasks, leavers' open tasks (P121) | HR manager, managers, everyone | new designation, onboarding, move, daily work, person leaves | partly | [team tasks](team-tasks.md) (draft) | no |

### D. Mail

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| D1 | Sender accounts and their source-address restriction | operator | network change, recreate | in use | [sender accounts](mail-sender-accounts.md) | yes |
| D2 | Mailbox membership and send-as (shared, and the personal ones moved from the old provider) | owner decides; admin | joiner, role change, leaver, quarterly | in use | [mailboxes](mailboxes-and-membership.md) | yes |
| D3 | Mail server after a restart (settings reload) | operator | reboot, upgrade | in use | [mail server restart](mail-server-restart.md) | yes |
| D4 | Mail archive access and its access-log review | owner approves; archive reader | business or legal request; quarterly review | in use | [mail archive](mail-archive-access.md) | yes |
| D5 | Keeping company mail, drafts clean-up, the seven-year purge (staff notice not decided) | owner, operator | set-up; before enabling the purge | in use (keeping); purge after review | [mail retention](mail-retention-and-purge.md) | yes |
| D6 | Mail domain cutover, MX and reverse-DNS changes | owner, operator | cutover | designed (paused) | [domain cutover](mail-domain-cutover.md) | yes |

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

### H. Security and secrets

| # | Procedure | Who | When | Status | SOP | Private |
|---|---|---|---|---|---|---|
| H1 | Secret exposure and rotation (one step per secret) | agent reports, operator rotates | exposure, schedule | in use | [secret exposure](secret-exposure-and-rotation.md) | yes |
| H2 | Certificate renewal and its reminder | operator | before expiry | **gap**: no reminder | [certificates](certificate-expiry.md) | yes |
| H3 | DNS changes at the registrar | owner | cutover | ad hoc | [DNS changes](dns-changes.md) | yes |
| H4 | Retire a host (keys, tailnet device, old sign-in providers) | operator, owner | retirement | used once | [retire a host](retire-a-host.md) | yes |
| H5 | VPN devices and branch routers | admin, owner | P29, P48 | designed | — | yes |
| H6 | Clean up throwaway servers and temporary login files after tests | operator | after a test | in use | [cleaning up after a test](cleanup-after-tests.md) | yes |
| H7 | Calls in chat: switch to the tailnet when quality matters; tailnet access for a device (P140) | employee, admin | a call that matters; joiner, new device, leaver | designed | [calls in chat](chat-calls.md) | yes |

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
| K2 | Communicating with outsiders through the company bot; the front desk; room members | outside-room members, front desk, admin | every outside message | designed | [outside communication](outside-communication.md) | yes |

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
