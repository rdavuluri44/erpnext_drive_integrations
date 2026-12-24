# Drive and work photos

**Planned change (owner, 4 December 2026):** Drive is in the phone app's first release under More, and holds every file shared in chat, mail and ERP (P74, P181); see [files and links](files-and-links.md).

## 1. What it is for, and who uses it

**Drive** is the company's file store: ownCloud Infinite Scale (oCIS) with ownCloud Web, opened inside the Desk.
Office files open in the office editor (see [office-editor.md](office-editor.md)). **Work photos** taken in the phone
app (progress, hindrance, incident) are kept in each project's Drive space, reached only through the ERP.

| Role | Uses it for |
|:--|:--|
| Everyone with a login | their own files and the shared spaces they are a member of, inside the Desk |
| Site people (supervisors, engineers, project managers) | taking site photos in the phone app and seeing the photos of their own sites |
| Admin | spaces, members, the store's Drive account, the editor bridge, upgrades |

## 2. Setting it up from scratch

1. **Drive stack.** Render and deploy `deployment/stacks/drive.compose.json` with the files listed in
   `integrations/drive/README.md` (web config, app registry, CSP, external apps, `workspace.js`,
   `mail-picker.js`). Initialise oCIS with its own `ocis init`; its generated secrets stay outside Git.
2. **Sign-in.** In the sign-in service, create the Drive web provider with the public client ID `office-web`,
   global issuer mode and the two exact callbacks from `deployment/drive-clients.example.json`. Desktop and iOS get
   their own native client IDs; every display name stays **Drive** (`tools/prepare_native_drive_clients.py`).
3. **Editor.** Deploy the office editor and the oCIS collaboration service with the same JWT (see
   [office-editor.md](office-editor.md)).
4. **Theme and previews.** Keep the `cloud` web theme (`integrations/drive/theme/`). Keep
   `CI_DRIVE_OCIS_THUMBNAILS_RESOLUTIONS` with `256x256` added to upstream's list; without it the photo previews
   come back at 1080 px.
5. **The photo store's Drive account.** Create one dedicated Drive account that may create project spaces. Make
   its first app token with `ocis auth-app create --user-name=<account> --expiration=720h`.
6. **ERP site config** (private), `drive_store`: `url` (Drive's internal address), `account`, `account_id`,
   `token`. Then `bench migrate`.
7. **Keep project photo spaces out of the document worker:** site people get no write rights in them, and the
   store's account is not enrolled in the worker (see [documents-dms.md](documents-dms.md)).
8. **Check at the end:** open Drive inside the Desk; open a spreadsheet in the editor; upload a photo from the phone
   app and see it, with its tags, in the project's space under the site and date folder; see its 256 px preview.

## 3. The workflow

**Files.** People work in Drive inside the Desk. Drive's own search is at the top of its left pane. Office files
open in the editor; a click in the editor closes Drive's open file menu.

**Recent files** (P268): under the left pane's entries, **Recent** lists the ten files that changed last, newest
first, each with its name (no time beside it). A click opens the file: on a thin client in a new
file tab of the Desk, on a PC in a new browser tab. With none yet it says "No recent files yet."; if Drive cannot be
asked, "Recent files could not be loaded." (reopen Drive).

**Sending a file with LocalSend** (P326, thin clients only): on a thin client whose LocalSend service is on, Drive's
right-click menu (and a file's own ⋮ menu) on a file of an allowed type (`localsend.allowed_types`: documents and
images by default) has **Send to…**, in any folder the person can open. It opens the Desk's search box; see
[The Desk](desk-portal.md), "Sending and taking files with LocalSend".
A file someone sends and the person accepts is saved in their Personal folder **Downloads** (as the Web app's downloads),
after Drive's virus scan. On a PC the menu item never appears.

**A site photo:**
1. A site person takes a photo in the phone app and picks the site and the kind (Progress, Hindrance, Incident,
   Other).
2. The phone sends it to the ERP (`upload_photo`) with a `client_id`. The ERP checks that the person is a member of
   that site, re-encodes the photo and strips its EXIF data.
3. The ERP's store account writes it into the project's Drive space, in a folder per site and date, tagged with
   project, site, kind, time, place, who took it, "From gallery" and "Captured offline".
4. People see the photos of their own sites in the app (`photos`, `photo`, `files`, `file`), without a Drive
   account.

**Exceptions:**
- The phone resends after a lost answer: the same `client_id` returns the same record, so nothing is stored twice.
- The project has no Drive space yet: `files` answers empty until the space exists.
- **A work photo is never deleted:** not by people, not by the store.
- The store's token is renewed by itself when it ends within five days. The renewal never runs for a different
  account.

## 4. The rules

- **Drive stays on oCIS and moves to 9.0** (owner, 30 November 2026; decision "Drive: stays on ownCloud Infinite
  Scale and moves to 9.0"). Why: Stalwart's file storage has no versions, no public links and no sync client;
  OpenCloud has no migration that keeps our data. OpenCloud stays on record as the alternative.
- **Production runs oCIS 9.0.0-rc.3 now; the final 9.0.0 goes to test first, then production** (owner,
  1 December 2026: "rc9 is running on test now. we move this to production. when 9 arrives, we install first on
  test and then prod"). ~~rc.3 on the test site only~~ (30 November plan, replaced the same day). Way back: 8.2 to
  9.0 only goes forward, so the release takes a Drive backup first.
- **Work photos go to each project's Drive space, reached only through the ERP** (owner, 24 November 2026; decision
  "Work photos in each project's Drive space, reached only through ERPNext", P74). Why: one sign-in for staff,
  permissions from the ERP only, no new service to run.
- **Access to photos follows site membership,** the same rule as attendance (owner, 24 November 2026, P74).
- **Nobody deletes a work photo** (owner, 24 November 2026, P74).
- **Receipts, bills and scans go to the DMS, not here** (owner, 24 November 2026, P74).
- **Immich and PhotoPrism were compared and not adopted** (P74): no user groups, or single sign-on only in a paid
  edition.
- **Drive inside the Desk** (owner, 29 and 30 November 2026; decisions "Drive, the DMS and the editor after the
  owner's look" and "Search in every business application", P111, P115, P138): our copy of the left pane folds
  below 640 px; narrow screens show spaces as compact rows; Drive's own search is shown over its pane, never moved
  into it.
- **Spaces open in table view** (P267; owner, 15 December 2026: "need the spaces to start in table view in default.
  this setting sticks in normal PC but thinclient defaults to tile"). A thin client starts every session with a clean
  browser, where Drive falls back to tiles. Inside the Desk, the spaces page (`/files/spaces/projects`) is switched to
  the table whenever the person has not chosen a view since signing in. A person who presses the tiles button keeps
  tiles until sign-out; the choice is kept in the browser tab together with the sign-in's sign-out mark
  (`cloud_logout_epoch`), so the next sign-in starts with the table again. A narrow screen always shows the table and
  gives the person's choice back when it is wide again. No setting: the owner decided the default. Code:
  `integrations/drive/workspace.js` ("Spaces open in Drive's table view", `viewChosen`); test
  `tests/test_desk_top_bar.py` (`test_drive_spaces_open_in_table_view_until_the_person_chooses_tiles`).
- **Recent files in the left pane** (P268; owner, 20 December 2026: "we agreed on keeping recent files on left pane
  of the drive. i cant find it anywhere", then "need this, add now"). The agreed texts: heading "Recent", "No recent
  files yet.", "Recent files could not be loaded.". Names only (owner, 22 December 2026: "the time is showing against
  recent file list. i didn't ask for this."); ~~the time beside each name (the hour today, else the day)~~ (P268,
  20 December 2026, removed 22 December 2026). The list is the ten files the person can reach in Drive that
  changed last, by whoever, from Drive's own search (`mtime`, widened from 7 days to last year until ten are found),
  folders left out. Drive keeps no record of opens and its search has no "changed by", so "opened" is not counted
  (as in P275's list in the editor's Open dialog, 16 December 2026). Shown wherever Drive draws its left pane, inside
  the Desk and on its own, also on Preferences; not in Drive's file pickers, not at phone width, hidden while the pane
  is folded. Asked again on a new page or when the person comes back, at most once a minute; a later failure keeps
  the list already shown. A click opens Drive's link `/f/<file id>` through `window.open`, which P277 hands to the
  Desk (file tab on a thin client, browser tab on a PC). No setting: ten, and once a minute, are fixed in the code.
  Code: `integrations/drive/workspace.js` (block "P268"); test `tests/test_drive_recent.py`; register DRIVE-1.
- **The sign-in page is plain white, without the upstream logo** (theme `cloud`).
- **The owner's Drive account holds Drive's Admin role, not Space Admin; only the owner says who joins a new
  space** (owner, 28 November 2026: "I'll not sign into administration role for usual work anyway"; decision
  "Drive's Admin role and who joins a new space"). SOP [drive-spaces-and-access.md](../sop/drive-spaces-and-access.md).
- **A leaver's personal files are kept 90 days, then deleted** (owner, 1 December 2026; P160). ~~Personal files
  stay; nothing is deleted~~ (26 November 2026).
- **After every Drive restart, the editor bridge is restarted and checked** (decision "The office editor stays
  registered with Drive after every Drive restart", P80). Why: restarting Drive alone empties the editor list
  without any error, and editing was down for about 6.5 hours on 25 November 2026.

## 5. In the code

| Part | Where |
|:--|:--|
| Drive adapters, config templates, theme | `integrations/drive/` |
| Drive stack | `deployment/stacks/drive.compose.json` |
| Native client registrations | `deployment/drive-clients.example.json`, `tools/prepare_native_drive_clients.py` |
| Photo store | `erpnext_drive_integrations/drive_store/` (`api.py`), doctypes **Drive Project Space**, **Drive Photo** |
| Recent files in the left pane (P268) | `integrations/drive/workspace.js`, block "P268" |
| "Send to…" and saving files received (P326) | `integrations/drive/workspace.js`, block "P308" (`look`, `paint`, `bytes`, `lsTypeOk`); `saveDownload` (Downloads) and `scanned` |
| Tests | `tests/test_drive_store.py`, `tests/test_rebuild_templates.py`, `tests/test_drive_recent.py`, `tests/test_desk_localsend.py` |
| Upstream register | DRIVE-1 to DRIVE-10 in `docs/upstream-customizations.md` (P326: DRIVE-1 "LocalSend" and DRIVE-7f) |

**Calls** (`erpnext_drive_integrations.drive_store.api`):

| Call | Takes | Notes |
|:--|:--|:--|
| `upload_photo` (POST) | `client_id`, `site`, `kind`, `photo` (data URL under 3 MB), optional place and offline fields, `from_gallery`, `remarks` | the same `client_id` returns the same record; refused when the person is not a member of the site |
| `photos` (GET) | `site`, `project`, `kind`, `day`, `start` | newest first, 30 at a time |
| `photo` (GET) | `size=preview` or `full` | preview is 256 px from Drive's thumbnails |
| `files` (GET) | `project`, `path` | only the folders of the person's own sites |
| `file` (GET) | `project`, `path`, `size` | images only; other files open on the web |

**Settings:**

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `drive_store` (site config: `url`, `account`, `account_id`, `token`) | none (the module does nothing without it) | — | admin, on the server |
| `cloud_features.drive_store` | on | on / off | admin, on the server |
| App token lifetime at enrolment | 720 h | — | admin, at enrolment |
| Token renewal | when it ends within 5 days | fixed in code | — |
| Photo size limit | 3 MB | fixed in code | — |
| Recent files in the left pane (P268) | 10, asked again at most once a minute | fixed in code | — |
| "Send to…" (P326): file types and size | the thin client's `localsend.allowed_types` (documents, images) and `localsend.max_mb` (10) | see [LocalSend on thin clients](thin-client-localsend.md) | operator, in the thin clients' signed settings |
| Virus-scan wait for a file received (P326) | asked every 2 s for 30 s | fixed in code | — |
| `CI_DRIVE_OCIS_THUMBNAILS_RESOLUTIONS` | upstream list plus `256x256` | — | the stack settings |

## 6. SOPs and related guides

- SOPs: [drive-spaces-and-access.md](../sop/drive-spaces-and-access.md) (spaces, members, Drive's Admin role),
  [photo-store-drive-account.md](../sop/photo-store-drive-account.md) (the store's account and token),
  [editor-bridge-after-drive-restart.md](../sop/editor-bridge-after-drive-restart.md),
  [upgrade-checklist.md](../sop/upgrade-checklist.md), [invite-a-user.md](../sop/invite-a-user.md) (Drive access at
  joining), [leaver-offboarding.md](../sop/leaver-offboarding.md) (personal files kept 90 days, then deleted).
- Guides: [office-editor.md](office-editor.md), [documents-dms.md](documents-dms.md), [mail.md](mail.md) (the
  Files picker).
- Work items: P74, P80, P111, P115, P126, P127, P138.
