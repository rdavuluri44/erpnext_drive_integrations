# Which document holds

For every set of documents of this repository: is it to be followed today, or is it kept for the record? Nothing is deleted
because of this page, and it decides nothing: each state is what the document says about itself, compared with the code on
`main` of 25 December 2026. Correct the line in the pull request that changes it.

- **CURRENT:** to be followed. Also a plan that says itself that it is not built yet.
- **SUPERSEDED:** something else took its place, and the document or the decision log says what.
- **ARCHIVE:** a dated record of what was done or found. True for its day, not an instruction.
- **UNCLEAR:** what the document says about itself and what stands on `main` do not agree. Its owner corrects it.

When two documents disagree: `AGENTS.md`, then the newest entry of the [decision log](../decisions.md), then the
[guide](../guides/README.md), then a page of this folder.

## Sets

| Documents | State | Why |
|:--|:--|:--|
| `AGENTS.md`, `CLAUDE.md`, `CONTRIBUTING.md`, `LICENSES.md`, `README.md` (at the top) | CURRENT | the rules for everybody who changes something |
| [Decision log](../decisions.md) | CURRENT | newest first; an older entry holds until a newer one replaces it, and stays |
| [Guides](../guides/README.md) (`docs/guides`) | CURRENT | but for the ones found so far under "Unclear" below; their README has a line for each |
| [SOPs](../sop/README.md) (`docs/sop`) | CURRENT | most say their state at the top: in use, partly, designed, or draft; the list in their README has a line for each |
| [Pages about the system](INDEX.md) (`docs/architecture`) | CURRENT | where things are; the guide holds when they disagree |
| The README beside each module's code, `custom_hr/API.md` | CURRENT | each module's README is named in `modules.json`, and a test asks for its sections |
| [Work list](../p-list.md) with its pages, [closed items](../p-closed.md) | CURRENT | generated from the maintainers' list; do not edit. The Raven page holds items of a product that has left the system (27 November 2026) |
| [Open-source projects](../open-source.md), [posts on other projects](../upstream-posts.md) | CURRENT | generated from the `.json` file beside each |
| [Our changes to upstream apps](../upstream-customizations.md) | CURRENT | the register to walk at every upgrade |

## Single documents in `docs`

| Document | State | Why |
|:--|:--|:--|
| [Deployment](../deployment.md), [test rebuild runbook](../test-rebuild-runbook.md) | CURRENT | the guides for building and for the test site send the reader there for the commands |
| [Moving a service onto the repository build](../production-moves.md) | CURRENT | also holds the install steps of the host checks |
| [Disaster recovery](../disaster-recovery.md) | CURRENT | the owner's guideline, named in `AGENTS.md` |
| [Invitations](../invitation-configuration.md), [mail senders](../mail-smtp.md) | CURRENT | named by the guides for onboarding and mail |
| [The test site as a module](../modules/test-refresh.md) | CURRENT | the module's README |
| [Face trial](../face-trial.md) | ARCHIVE | the trial of 29 November 2026; the match line still rests on it |
| [Idle navigation](../idle-navigation.md) | ARCHIVE | the investigation of 15 November 2026 |
| [Consolidation receipt](../migration-record.md) | ARCHIVE | what was done on 15 November 2026 |
| [Source review](../source-review.md) | ARCHIVE | the review of the earlier repository at one revision, November 2026 |
| [Reconstruction verification](../rebuild-verification.md), [test acceptance](../test-acceptance.md) | ARCHIVE | acceptance records of November 2026 |
| [Retained deployment](../retained.md) | UNCLEAR | calls itself "the current handover" and is dated 15 November 2026; it still lists Raven, which has left the system since. The README sends a new reader there |
| [Carried-forward roadmap](../roadmap.md) | UNCLEAR | reconciled on 15 November 2026 and not since; it still plans with Raven. The README calls the work list the full one |

## The phone apps

| Document | State | Why |
|:--|:--|:--|
| `mobile-native/README.md`, `mobile-native/THIRD-PARTY-NOTICES.md` | CURRENT | the native app |
| `mobile-native/docs/texts-p393.md` | ARCHIVE | the screen texts of one pull request, agreed as written by its own status line |
| `mobile/README.md`, `mobile/AGENTS.md` | CURRENT | the earlier app (Expo); by the native app's README it stays in use until the native one does everything it does |
| `mobile/BUILD-GUIDE.md` | CURRENT, SUPERSEDED in part | says itself that "No Chat, Mail or Drive in the app" was replaced on 4 December 2026 |
| `mobile/trials/passkey-android` | ARCHIVE | a trial of November 2026, never shipped; its results still say "in progress" |

## Unclear: what the document says and the code do not agree

These are the ones found so far, not a full comparison of every line. What runs on production cannot be read from this
repository; these lines compare only with `main`.

| Document | It says | On `main` |
|:--|:--|:--|
| [The Admin board](../guides/admin-board.md) | built on a branch, not merged | `admin_board/api.py` is there |
| [Device and presence](../guides/device-and-presence.md) | built on a branch, not deployed | `custom_hr/presence.py` is there, and later rules in the same guide build on it |
| [Reports from phones](../guides/test-phone-reports.md) | the server part is not merged | `phone_app/test_reports.py` is there |
| [Checking a mobile number](../guides/number-verification.md) | planned, not built | `phone_app/number_check.py` and `phone_app/vendor_check.py` are there |
| [Sign-in](../guides/sign-in.md) | the key in the phone and the computer sign-in by QR are decided, not built | `AppKey.kt` and `Hybrid.kt` are there; the QR sign-in is off unless a test build switches it on |
| [The phone app](../guides/phone-app.md) | the computer sign-in by QR is not built | the same |
| [Leave, expense claims and shift requests](../guides/approval-routes.md) | built, switched on for each site | `custom_hr/approval_routes.py`, `custom_hr/approval_route_rules.py` |
| [Approvals on the phone](../guides/phone-approvals.md) | planned, not built | `custom_hr/phone_requests.py` and `custom_hr/kill_switch.py` are there |
| [Roles and access](../guides/roles-and-access.md) | the roles of P155 and P159 are not on `main` yet | they are in `custom_hr/access.py` and `custom_hr/teams.py` |
| [Inviting and onboarding](../guides/invite-and-onboard.md) | onboarding in the phone app is decided, not built | `phone_app/signup.py` is there |
| [The private network](../guides/private-network.md) | no phone app carries a part of it yet | the app has `PrivateLink.kt` |
| Thin clients: [LocalSend](../guides/thin-client-localsend.md), [only group](../guides/thin-client-only.md), [Personal](../guides/thin-client-personal.md), [Web app](../guides/thin-client-web.md) | built on a branch | their code is there |
| [The guides' list](../guides/README.md), "Field attendance and the phone app" | on another pull request's line until it merges | it is merged |
| SOP [approvals under a workflow](../sop/workflow-approvals.md) | designed, applies when P118 is released | `notifications/approvals.py` and the marks in `notifications/setup.py` are there |
| SOPs [project setup](../sop/field-project-setup.md), [roles](../sop/field-roles.md), [teams](../sop/field-teams.md), [face enrolment](../sop/field-face-enrolment-and-consent.md), [load test](../sop/load-test.md) | on another pull request's line | the calls they use are there |

Planned and really not on `main`, so CURRENT as plans: [letters](../guides/correspondence.md),
[vendor page and view by contact](../guides/vendor-and-contact-view.md). Waiting for the owner's agreement by their own words:
[the texts of the entry and exit times](../guides/fence-times-texts.md), and parts of
[HR's request texts](../guides/hr-requests-texts.md) and [HR's texts](../guides/hr-writes-texts.md).
