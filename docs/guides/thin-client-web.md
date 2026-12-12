# The Web app on thin clients (P219)

**State:** the Desk's side is built on its branch (11 December 2026) and not yet tried on the test site; the thin
client's side (the sandboxed web window, its helper and switching between the windows) is built separately and is
described in [Thin clients](thin-clients.md) once it lands. This guide covers both and says which side does what.

## 1. What it is for, and who uses it

Office staff on a thin client need a few government sites (income tax, GST, e-way bills) beside the Desk. The thin
client has one kiosk browser and no address bar, so the owner decided (10 December 2026) on a **Web** app on the Desk's
bar, like Mail and Drive: it opens a **separate, sandboxed browser window** with tiles of the allowed sites, no address
bar and no tabs. The web window stays open beside the Desk; the person switches between the two like apps.

| Role | Uses it for |
|:--|:--|
| Office staff | the government sites; files from Drive to upload there; downloads saved into their Drive |
| Admin (System Manager) | who sees the Web button (Desk App Access); the two settings (Desk Web Settings) |
| Operator | the list of sites, in the thin clients' signed settings (thin client side) |
| Owner | which sites are allowed |

## 2. Setting it up from scratch

1. **The thin client side** is in place: an image with the web window and its helper, and the list of sites in the
   signed settings (see [Thin clients](thin-clients.md)). The thin client opens the Desk with `?thinclient=1`.
2. **The Desk side** comes with this application (`bench migrate` creates the **Desk Web Settings** screen).
3. **Who sees it** (optional): in **Desk App Access**, application **Web**, add the roles that may use it. With no row
   for Web, everyone on a thin client sees it; System Manager always does.
4. **The settings** (optional; the defaults suit most offices): **Desk Web Settings**, see section 5.
5. **Drive**: the person must be able to open Drive in the Desk (Desk App Access, Drive). Without Drive the web window
   still works, but downloads cannot be saved and files cannot be added.
6. **Check** on a thin client: the Web button shows; the menu lists the sites; "Open the web browser" brings the window
   up and its Desk button brings the Desk back; a file added from Drive can be chosen in a site's upload box; a download
   appears in Drive, Personal, Downloads within seconds with the note "Saved to Drive → Downloads"; signing out with a
   download not saved yet shows the notice. On an ordinary PC the Web button never shows and Chrome never asks about
   the local network.

## 3. The workflow

**Opening the web browser:** the person clicks **Web** on the Desk's bar. A menu shows:
- **Open the web browser**: the web window comes to the front (it starts if it is not running), with its tiles;
- one row per site: the window comes to the front on that site;
- **Add a file from Drive…**;
- a line saying whether downloads are waiting to be saved.

The web window's own **Desk** button brings the Desk back (thin client side).

**Uploading a file from Drive to a site:** Web, **Add a file from Drive…**. The dialog lists the person's spaces
(Personal first, then project spaces), then folders and files. Clicking a file copies it to the web browser (at most
`handover_max_mb`); the note says "Added". In the site's upload box the person chooses it (the thin client side shows
where). The person adds as many files as needed, then closes the dialog.

**Downloads:** a file downloaded on a site is saved at once into the person's Drive, **Personal, folder Downloads**
(made when missing; a name already there gets " (2)", never overwritten). The Desk says "Saved to Drive → Downloads:
<name>". The Desk looks every `downloads_check_seconds` while the web window is open, and again each time the Desk
comes to the front, because the browser may slow a page that is behind another window.

**A save that fails** (Drive still signing in, the network down) leaves the file unsaved on the thin client; the Desk
tries again later, waiting longer each time (up to 5 minutes), and after the third failure says so in red.

**Signing out:** before anything else, the Desk asks the thin client for downloads not saved yet (a failed save, or a
download of the last few seconds) and makes one more try to save them (at most 15 seconds, "Saving your downloads to
Drive…"). If any are still not saved, it shows them: "Your downloads are not saved yet", with
- **Save to my Drive → Downloads** (preselected): saves them now; if some still fail, the notice comes back with them;
- **Delete them**: asks once more ("Yes, delete them" or "Back");
- **Stay signed in** (also Escape): nothing happens.

Then the usual sign-out follows (unsaved work in the applications, see [The Desk](desk-portal.md)). As the sign-out goes
ahead, the Desk tells the thin client to end the web session (the window closes, the handed-over files are emptied).

**Exceptions:**
- **A sign-out the Desk did not start** (the session ended elsewhere): the web session ends too, as the Desk page
  leaves. Downloads were saved as they came; one in its first seconds may be lost.
- **No idle sign-out:** the Desk has none of its own; downloads are saved as they come, so nothing waits for one.
- **The helper does not answer:** the Web button stays hidden; the Desk asks again every 30 seconds.
- **An ordinary PC:** the Desk never calls the thin client's helper and never shows the button.

## 4. The rules (logic)

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| A Web app on the Desk's bar on thin clients: a separate, sandboxed window with tiles of allowed government sites, no address bar, no tabs; it stays open beside the Desk. | Owner, 10 December 2026 (P219). | "The Web app on thin clients, the Desk's side (P219)" |
| Downloads are saved straight away into the person's Drive, Personal, Downloads. | Owner, 10 December 2026: "go, save straight away". | same |
| At sign-out, a notice for downloads not saved yet: Save (preselected), Delete (asked twice), Stay. | Owner, 10 December 2026: "at the logoff, let the user get a notice saying his files in memory need to be stored". | same |
| Only a browser the thin client marked calls its helper; elsewhere nothing is called. | P219 agreement with the thin client side: on an ordinary PC, Chrome would ask the person about the local network. | same |
| Drive is reached through the Drive page with the person's own sign-in, never a server account. | P219, as P190: the server holds no person's Drive sign-in; the photo store's own account cannot and must not reach personal spaces. | same |
| Who sees the Web button is an admin choice (Desk App Access), not code. | Owner, 5 December 2026 (P189) for every application. | "Only the applications a person may use (P189)" |

## 5. In the code

**The Desk's side:**
- `erpnext_drive_integrations/www/place_holder.html`: the mark (`thinClient`), the Web button and its menu, "Add a
  file from Drive", the sign-out notice and the downloads check (block "P219"); the sign-out's `signoutChecks` and
  `signoutEnds`;
- `erpnext_drive_integrations/www/place_holder.py`: the button only for people Desk App Access allows (`web`), the
  settings into the page, and the mark kept through the sign-in;
- `erpnext_drive_integrations/portal/web_app.py`: the settings, their defaults, ranges and checks;
- doctype **Desk Web Settings** (`cloud_integrations/doctype/desk_web_settings`), System Manager, changes logged;
- **Desk App Access Rule**: the application **Web**;
- `integrations/drive/workspace.js`: the Drive page answers `web-files` (spaces and folders) and `web-file` (a file's
  bytes) with the person's own sign-in, reading only; downloads use P190's `save-download`.

**The mark:** the thin client opens the Desk with `?thinclient=1`. The Desk keeps `localStorage['thinclient'] = '1'`
(as agreed) and a cookie `cloud_thinclient=1`, because every sign-out clears the site's storage (`Clear-Site-Data`) and
the mark must survive to the next sign-in. `?thinclient=0` removes both.

**The thin client's helper** (`http://127.0.0.1:8768`, JSON; it answers only the Desk's own address). Every call
carries the start's token as `X-Thinclient-Web-Token` when the thin client gave the page one
(`window.thinclientWebToken`), and no cookies.

| Call | Used for |
|:--|:--|
| `GET /web/status` | the button (available), the window (open), the sites, the downloads not saved yet |
| `POST /web/show` `{"site": id}` (optional) | open or bring the web window to the front |
| `POST /web/handover?name=` (bytes, at most 100 MB) | a file from Drive into the web browser |
| `GET /web/downloads`, `GET /web/downloads/<id>` | the downloads, and one download's bytes |
| `POST /web/downloads/<id>/saved` | after Drive stored it |
| `POST /web/delete-unsaved` | after "Yes, delete them" |
| `POST /web/end` | as the sign-out goes ahead |

The Desk shows a helper error's `message` to the person.

**Messages between the Desk and the Drive page** (only between the Desk's address and its own Drive frame):

| From the Desk | Answer | Refusals (`reason`) |
|:--|:--|:--|
| `web-files` `{id}`: the person's spaces | `{id, ok, items: [{name, folder, size, space, path}]}` | `signed-out`, `no-space`, `error` |
| `web-files` `{id, space, path}`: a folder | same | `signed-out`, `bad-request` (a space or path that is not valid, or leaves the space), `not-found`, `list-<status>`, `error` |
| `web-file` `{id, space, path, max}` | `{id, ok, name, size, buffer}` | `signed-out`, `bad-request`, `not-found`, `too-large`, `read-<status>`, `error` |
| `save-download` (P190) | `download-saved` `{id, ok, name}` | `signed-out`, `bad-request`, `no-space`, `no-folder`, `upload-<status>`, `names-taken`, `error` |

The Desk adds its own: `no-drive` (Drive is not open to this person) and `no-answer` (Drive did not answer in time).

**Settings** (Desk Web Settings; admin, System Manager; checked when saved, out-of-range values fall back to the
default; Frappe's version history records who changed what):

| Setting | Default | Allowed | What it does |
|:--|:--|:--|:--|
| `downloads_check_seconds` | 4 | 2 to 60 | how often the Desk looks for new downloads while the web window is open |
| `handover_max_mb` | 100 | 1 to 100 | the largest Drive file a person may add to the web browser (the thin client takes at most 100 MB) |

Refusals when saving: `web_setting_out_of_range`, `web_setting_not_a_number`.

**Tests:** `tests/test_desk_web_app.py` (the settings and their screen, the mark, the helper's calls, downloads,
"Add a file from Drive", the sign-out notice, the scripts parse); `tests/test_desk_app_access.py` (Web in the list).

## 6. SOPs and related guides

- **SOPs:** no manual step: the admin's choices are the settings above, and the person's steps are in the workflow.
- **Guides:** [Thin clients](thin-clients.md), [The Desk](desk-portal.md), [Drive and work photos](drive-and-work-photos.md).
- **Work items:** P219; P190 (downloads from the Desk itself), P189 (Desk App Access).
- **Register entries:** DRIVE-7a, DRIVE-7d.
