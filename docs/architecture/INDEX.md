# How the system fits together

For a developer, or an agent, who has to change one part and needs to know what hangs on it. Start here, then open
the one page of the part you are changing.

**Where a page here and a [guide](../guides/README.md) disagree, the guide holds.** The guides say how the work flows and
which rules apply, the [SOPs](../sop/README.md) say what a person does by hand, and the
[decision log](../decisions.md) says who decided what and why. The pages here only say where things are and what breaks.
Correct the page in the pull request that makes it wrong.

## Overview

```mermaid
flowchart LR
  subgraph Phone
    app["Phone app<br/>mobile-native: core (rules), app (Android)"]
    safe["Sealed storage and keys"]
    app --- safe
  end
  desk["Browser: the Desk"]
  sso["Sign-in service<br/>(authentik)"]
  erp["Business system<br/>ERPNext and our app<br/>erpnext_drive_integrations"]
  chat["Chat<br/>(Synapse and its sign-in, MAS)"]
  mail["Mail<br/>(Stalwart, webmail)"]
  drive["Drive<br/>(ownCloud Infinite Scale)"]
  push["Google push service"]
  app -- "sign-in with the passkey" --> sso
  app -- "every business call, as the person" --> erp
  app -- "rooms and messages" --> chat
  app -- "mailboxes" --> mail
  desk --> sso
  desk --> erp
  erp -- "who the person is, their devices" --> sso
  chat --> sso
  mail --> sso
  drive --> sso
  erp -- "rooms follow the sites" --> chat
  erp -- "photos, files behind links" --> drive
  erp -- "alert: a sort and a mark" --> push --> app
  mail -- "new mail, without content" --> erp
```

## Five rules that hold everywhere

1. **The server decides.** The app hides what a person may not use, but every call checks the person again
   ([roles and access](../guides/roles-and-access.md)).
2. **The business system is the only source.** The phone keeps sealed copies for reading and unsent work, nothing else
   ([phone app](../guides/phone-app.md)).
3. **Every save carries a request ID and happens once** (P103, P157): [work kept offline](offline-work.md). The exception: the
   five calls in `NOT_RESENT` (`SignedDecision.kt`), which the app never sends again.
4. **Decisions are made on the key phone** (P172, P217): [approvals and alerts](approvals-and-alerts.md). A change or
   decision that names no document counts only within its first minutes; the app then asks what became of it and never sends it again.
5. **Files live in Drive; chat, mail and records keep links** (P181): [files and links](../guides/files-and-links.md).

## The pages

| Page | Covers |
|:--|:--|
| [Sign-in and keys](sign-in-and-keys.md) | The passkey in the phone, the sign-in, the fingerprint lock, one phone per person, the wipe |
| [Attendance and face](attendance-and-face.md) | Own check-in, team marking by face, approvals of attendance |
| [Approvals and alerts](approvals-and-alerts.md) | What waits for a person, how the phone rings, the signed decision |
| [Work kept offline](offline-work.md) | The outbox, sending while locked, copies for reading |
| [Sites, zones and maps](sites-zones-maps.md) | Fences, walked and drawn zones, the site map, entry and exit times |
| [A new module or feature](NEW-MODULE-CHECKLIST.md) | The steps, and the files that must change together |
| [Which document holds](DOCUMENTS.md) | Every set of documents of this repository, and whether it is current, superseded or a dated record |

## Every module

A module is one entry of `modules.json`. These have a short page:

| Module | Page |
|:--|:--|
| `mobile-native` | the phone app: the five pages above |
| `custom-hr` | the five pages above, and [HR and admin work](modules/hr-and-admin-work.md) |
| `portal-sso` | [the Desk, sessions and the app's tokens](modules/portal-sso.md) |
| `authentik-identity` | [the sign-in service's configuration](modules/authentik-identity.md) |
| `phone-app-server` | [server parts only the phone app uses](modules/phone-app-server.md) |
| `notifications`, `mobile-push` | [the notification service](modules/notifications.md), [alerts to the phone](modules/mobile-push.md) |
| `team-tasks` | [team tasks and the Inbox](modules/team-tasks.md) |
| `chat`, `chat-rooms`, `outside-chat` | [chat](modules/chat.md), [rooms that follow the sites](modules/chat-rooms.md), [outside communication](modules/outside-chat.md) |
| `mail` | [mail](modules/mail.md) |
| `drive`, `drive-store`, `file-links` | [Drive and work photos](modules/drive-and-work-photos.md), [links instead of copies](modules/file-links.md) |
| `onboarding` | [vendors and answers from outside](modules/onboarding.md) |
| `admin-alerts` | [the admin's alert inbox](modules/admin-alerts.md) |

These run on the servers or in the office and have only their guide:

| Module | Guide |
|:--|:--|
| `erp-addon-shell` | joins our server modules into one app (`erpnext_drive_integrations/hooks.py`) and, after every install and migrate, fills the empty boxes of the settings pages that have a default (`settings_fill.py`; [phone app settings](../sop/phone-app-settings.md)); [building and deploying](../guides/operations-build-and-deploy.md) |
| `deployment`, `branding` | [building and deploying](../guides/operations-build-and-deploy.md), [branding and client identity](../guides/operations-branding-and-client-identity.md) |
| `test-refresh` | [the test site](../guides/operations-test-site.md) |
| `backup` | [backups and recovery](../guides/operations-backups-and-recovery.md) |
| `monitoring` | [monitoring and alerts](../guides/operations-monitoring-and-alerts.md); the watch over the phone alerts belongs to [`mobile-push`](modules/mobile-push.md) |
| `admin-board` | [the Admin board](../guides/admin-board.md) and the admin console `/admin-console`, which only reads: what waits, all admin jobs, settings, people and their history (`admin_board/console.py`, `admin_board/console_settings.py`, `admin_board/console_history.py`) |
| `authentik-app-keys` | [signing in](../guides/sign-in.md) and its [README](../../integrations/authentik/app-keys/README.md): the rules for the phones' keys at the sign-in service |
| `scanner` | [virus scanning](../guides/virus-scanning.md) |
| `dms`, `document-worker` | [documents](../guides/documents-dms.md) |
| `onlyoffice-editor` | [office editor](../guides/office-editor.md) |
| `insights-adapter`, `website` | [Insights and the front page](../guides/insights-and-website.md) |
| `frigate`, `cameras` | [cameras](../guides/cameras.md) |
| `headscale`, `private-network-devices` | [the private network](../guides/private-network.md) |
| `thinclient`, `thinclient-sessions` | [thin clients](../guides/thin-clients.md) |
| `desktop-client` | [the Windows client](../guides/desktop-client.md) |
| `error-reports` | ["Report error": a stopped person tells the administrators](../guides/report-error.md) |
| `fault-logs` | [fault reports from our PCs](../guides/fault-logs.md) |
| `form-copy` | [the Desk](../guides/desk-portal.md) |
| `day-closing` | [the day closing of papers](../guides/day-closing.md) |
| `support-help`, `support-relay` | [help inside the Desk](../guides/support-help.md) |
| `desktop-updates` | [its README](../../erpnext_drive_integrations/desktop_updates/README.md) |
| `admin-record` | [the record of administrators](../guides/admin-record.md) |
| `file-archive` | [the archive for old files](../guides/file-archive.md) |
| `purchase-dates` | [the four dates of a purchase](../guides/purchase-dates.md) |
| `outside-access` | [reading for people from outside](../guides/outside-access.md) |
| `pbx` | [office phone system (SOP)](../sop/office-phone-system.md) |
| `mobile-app` | the app before the native one; [phone app](../guides/phone-app.md) |

## Where the code is

| Folder | What |
|:--|:--|
| `mobile-native/core` | The app's rules in plain Kotlin, without Android; tested on any computer |
| `mobile-native/app` | Screens, the phone's hardware, storage and the server's client (`Server*.kt`) |
| `erpnext_drive_integrations/<module>` | Our server code, one folder per module; rules without Frappe are in files named `*rules.py` |
| `integrations/<service>` | What we configure or patch in the other services |
| `deployment` | Images, stacks, proxy routes ([building and deploying](../guides/operations-build-and-deploy.md)) |
| `modules.json` | Every file's module, and which module may use which. `tests/test_module_manifest.py` holds it, with the list of the borders that are crossed all the same, each with its reason |

The app's calls and what each takes and answers are in `erpnext_drive_integrations/custom_hr/API.md`. For "which call
reaches which function and record", make the map of the code on your own computer (`tools/build_code_atlas.py`, which writes to
`.build/code-atlas/`; [guide, section 5](../guides/operations-build-and-deploy.md)). Make it again after every merge into `main`.
