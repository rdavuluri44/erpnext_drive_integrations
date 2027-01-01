# The Web app on thin clients (P219, P231, P257)

**State:** the Desk's side is built on its branch (11 December 2026) and not yet tried on the test site; the thin
client's side (the sandboxed web window, its helper and switching between the windows) is built separately and is
described in [Thin clients](thin-clients.md) once it lands. This guide covers both and says which side does what.

## 1. What it is for, and who uses it

Office staff on a thin client need a few government sites (income tax, GST, e-way bills) beside the Desk. The thin
client has one kiosk browser and no address bar, so the owner decided (10 December 2026) on a **Web** app on the Desk's
bar, like Mail and Drive: it opens a **separate, sandboxed browser window** with tiles of the allowed sites, ~~no address
bar and no tabs~~ (27 December 2026: a tab in which an address can be typed, section 6). Since P231 (owner, 12 December 2026) the web window opens **below the Desk bar, like any other app**,
with no bar or buttons of its own: the person switches with the Desk bar, and the window keeps its pages while another
app is in front.

| Role | Uses it for |
|:--|:--|
| Office staff | the government sites; files from Drive to upload there; downloads saved into their Drive |
| Admin (System Manager) | who sees the Web button (Desk App Access); the two settings (Desk Web Settings) |
| Administrators | which sites are allowed, and files to and from them (section 6) |

## 2. Setting it up from scratch

1. **The thin client side** is in place: an image with the web window and its helper, and the list of sites in the
   signed settings (see [Thin clients](thin-clients.md)). The thin client opens the Desk with `?thinclient=1`.
2. **The Desk side** comes with this application (`bench migrate` creates the **Desk Web Settings** screen).
3. **Who sees it** (optional): in **Desk App Access**, application **Web**, add the roles that may use it. With no row
   for Web, everyone on a thin client sees it; System Manager always does.
4. **The settings** (optional; the defaults suit most offices): **Desk Web Settings**, see section 5. The same screen also holds the site's **Locale** (default India), described in the
   [office editor guide](office-editor.md), section 4.
5. **Drive**: the person must be able to open Drive in the Desk (Desk App Access, Drive). Without Drive the web window
   still works, but downloads cannot be saved and files cannot be added.
6. **Check** on a thin client: the Web button shows; pressing it shows the web window below the Desk bar and marks
   **Web** as the app in front; another app hides it and **Web** shows it again on the same page; pressing **Web**
   again while it is in front opens its menu with the sites; a file added from Drive can be chosen in a site's upload box; a download
   appears in Drive, Personal, Downloads within seconds with the note "Saved to Drive → Downloads"; signing out with a
   download not saved yet shows the notice. On an ordinary PC the Web button never shows and Chrome never asks about
   the local network.

## 3. The workflow

**Opening the web browser:** the person clicks **Web** on the Desk's bar. The web window shows below the Desk bar,
like any other app, and **Web** is marked as the app in front (it starts on its tiles page if it is not running). The
Desk bar stays visible and works as usual: a click on another app (or Home) hides the web window, its pages kept, and
**Web** shows it again as it was. The web window has no bar or buttons of its own.

**Tabs (P257, thin client side; nothing changes on the Desk):** the top of the web window is a row of tabs that looks
like the Desk bar: the grid icon (the tiles of every allowed site; the word "Sites" dropped on 15 December 2026, it stays as the tooltip) and one tab per open site, with its icon, its name and
an ×. A tile opens the site as a new tab; a click on a tab switches to it, and every open site keeps its page as it was
(no reload); the × closes that site. The Desk's own menu (below) still works: a site there opens as a new tab, or
brings its tab to the front when it is open.

**A + tab and "Ask admin to allow" (owner, 27 December 2026: "yes, build the + tab and ask admin button"; thin client
side):** a + at the end of the tab row opens a tab with a box to type or paste an address ("Type or paste a website
address"); an allowed address opens in that tab. An address that is not allowed, typed there or reached by a link inside
an allowed site, shows the thin client's own page in that tab: "This site is not on our list. Why do you need it?", the
full address, a reason, "Ask admin to allow" and "Cancel". The ask goes to the ERP with the Work session's ticket
(`web_sites_api.ask_from_pc`); the admin decides on **Web sites on thin clients**. This changes the 10 December 2026
rule "no address bar" (the person types in our tab, never in an address bar of Chromium's) and replaces the separate
"Ask for a website" button that was never built. Words that are not an address (for example "gst portal") open
DuckDuckGo's light results page in that tab, while html.duckduckgo.com is on the list (a default entry the administrator
can remove; owner, 27 December 2026: "lets change. lets go with 'a'"); our own names, IP and mail addresses and other
schemes are never sent to it, and the box then says "This is not a website address. Check it and try again." The texts,
the rules and the code are in [Thin clients](thin-clients.md), section 23d.

**Its menu:** pressing **Web** while the web window is in front opens a menu:
- one row per site: the web window shows that site (its tab; a new tab when it is not open, P257);
- **Add a file from Drive…**;
- a line saying whether downloads are waiting to be saved.

**The Desk's own menus and dialogs** (the person's menu, the sign-out notice, "Add a file from Drive", About) would be
under the web window, so the web window is hidden while one is open and shown again when it closes.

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
- **A sign-out the Desk did not start** (the session ended elsewhere, for example by the person's sign-in on another
  computer, P172): the web session ends too, as the Desk page leaves. Downloads were saved as they came; one in its
  first seconds may be lost. Built so in the next ERP release: before, the Desk ended it only when the Desk itself
  had started a sign-out, so a session ended elsewhere left the web window open until the kiosk restarted. A reload of
  the Desk ends nothing.
- **No idle sign-out:** the Desk has none of its own; downloads are saved as they come, so nothing waits for one.
- **The helper does not answer:** the Web button stays hidden; the Desk asks again every 30 seconds.
- **The web window closes by itself** (its last window closed, Ctrl+W): the app it covered is in front again; its
  downloads are still saved, and the next **Web** starts a new window.
- **The Desk page reloads** while the web window shows: the Desk takes **Web** as the app in front again.
- **A note from the Desk** ("Saved to Drive → Downloads") appears in the Desk's corner, which the web window covers
  while it is in front; the sign-out notice lists anything not saved, as before.
- **An ordinary PC:** the Desk never calls the thin client's helper and never shows the button.

## 4. The rules (logic)

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| A Web app on the Desk's bar on thin clients: a separate, sandboxed window with tiles of allowed government sites, ~~no address bar, no tabs~~ (replaced 27 December 2026, section 6); it stays open beside the Desk. | Owner, 10 December 2026 (P219). | "The Web app on thin clients, the Desk's side (P219)" |
| Downloads are saved straight away into the person's Drive, Personal, Downloads. | Owner, 10 December 2026: "go, save straight away". | same |
| At sign-out, a notice for downloads not saved yet: Save (preselected), Delete (asked twice), Stay. | Owner, 10 December 2026: "at the logoff, let the user get a notice saying his files in memory need to be stored". | same |
| Only a browser the thin client marked calls its helper; elsewhere nothing is called. | P219 agreement with the thin client side: on an ordinary PC, Chrome would ask the person about the local network. | same |
| Drive is reached through the Drive page with the person's own sign-in, never a server account. | P219, as P190: the server holds no person's Drive sign-in; the photo store's own account cannot and must not reach personal spaces. | same |
| Who sees the Web button is an admin choice (Desk App Access), not code. | Owner, 5 December 2026 (P189) for every application. | "Only the applications a person may use (P189)" |
| The web window opens below the Desk bar like any other app, with no Close or back button; another app hides it (its pages kept), **Web** shows it again. Replaces the 11 December design (the web window on its own screen with a bar holding "← Desk" and "Close", and the menu item "Open the web browser"). | Owner, 12 December 2026 (P231): "the browser should be opened as any other app below the desk bar without needing close or back buttons". | "Thin client: the Web window opens below the Desk bar (P231)" |
| **Web** pressed while the web window is in front opens its menu (the sites, "Add a file from Drive"). | Design (P231): the menu needs a place, and the button already shows the window. | same |
| Open sites are tabs in the web window (a row like the Desk bar, an × on each); switching keeps every site loaded. A site from the Desk's menu opens as a tab, or comes to the front when open. Replaces switching sites with the menu alone, which reloaded the one window. Built on the thin client only: the Desk's calls and menu are unchanged. | Owner, 15 December 2026 (P257): "can you keep the tabbed view so a user can switch tabs? pl add this in your next delta". | "Thin client: the Web app's tabs (P257)" |
| The web window is hidden while a Desk menu or dialog is open. | Design (P231): it would cover them. | same |
| A + at the end of the tab row opens a tab for an address; a refused address (typed, or a link inside an allowed site) shows the thin client's page with "Ask admin to allow", which sends the full address, the page it came from and the reason to the admin. Changes "no address bar" (10 December 2026); replaces the never-built "Ask for a website" button. | Owner, 27 December 2026: "can we allow user to add another tab like a regular browser and type the url. he gets blocked msg and build a 'ask admin to allow' button so that the address and any other info will be shared to admin", then "yes, build the + tab and ask admin button". | "Thin clients: a + tab for an address, and Ask admin to allow" |
| A session that ends without the Desk's own sign-out ends the web window as the Desk page leaves (`public/session.js` marks that leave with `__cloudSessionEnded`); a reload of the Desk ends nothing. | P172 (owner, 24 December 2026, one computer session per person): what this guide already said, built; before, only a sign-out the Desk started ended it. | "One computer session per person (P172)" |
| The sites and the addresses each needs are kept by the admin on the ERP page **Websites** (System Manager; "Web sites on thin clients" until 26 December 2026), not in a file by hand; a save reaches the thin clients within a minute (signed on the settings server, then the LS_broadcast nudge). | Owner, 23 December 2026 (P374): "make the allow-list in admin configuration. so they can hand managed. and make the change quicker. like almost immediately"; 24 December 2026: "1-9, go as recommended". | "Thin clients: the web sites list in the admin panel, signed within seconds, sent at once (P374)" |
| A site's other addresses are shown indented beneath it. An address a listed site's own page asked for and the policy refused is counted by the Web window's own extension and shown beneath that site, marked "Blocked", with Add and Ignore; the alert inbox gets one line per new address. Only the address, the site, how many times and when: never a page the person typed or followed off the site, never a person's name. The person sees nothing new. | Owner, 24 December 2026: "sites need to be added because of dependance will be shown beneath the main site with an indent"; "if the site is blocked on user for want of dependent site, its captured and shown on admin panel so admin can add it", then "go". | same |
| Camera and microphone: a "Camera and microphone" tick per site. A ticked site and its addresses get them with no question from us; every other site is refused with no question, as before. | Owner, 23 December 2026: "yes" to the Zoom camera and microphone proposal; texts agreed 24 December 2026. | same |
| The app is called **Browser** wherever a person reads its name on the thin client: the messages its helper gives the Desk to show (for example "the Browser did not start"), the name of its extension; no heading above the tiles. Code names, file names, settings keys and log lines keep "web". The Desk's own texts (its bar, its menus) are the Desk's and change there. | Owner, 28 December 2026: "lets call this browser app, not web app"; "remove 'Web' above the tiles"; then "build all of it". | entry to come |
| The name over the Browser as picture B: fewer lines (tile `ceil(width) + 260` by `max(360, ceil(width x 0.342) + 170)`), faint (strength 1) as the starting value, the name as the ERP sends it (the mail address in brackets stays, owner, 28 December 2026); the same as the Desk and the Windows client's outside window. Replaces the tile of 27 December 2026 ((width + 60) by 210, middle). | Owner, 28 December 2026: "good" to picture B, then "build all of it, with picture B". | entry to come |
| Each tab of the Browser's row has Back, Forward and Reload on its left (arrows, and a circle with an arrow), greyed out when there is nowhere to go; while a page loads, the Reload picture turns and a click stops the page, its name
staying "Reload". Drawn exactly as the Windows client's. Their names, for the tooltip and for a screen reader, are exactly "Back", "Forward", "Reload". On narrow tabs only the tab in front shows them; the x stays on the right. Reload is the browser's normal reload: a page that answered a form is never sent again without the browser's own question. The same as the Windows client's tabs. | Owner, 28 December 2026: "in each tab, left: back, forward, reload (half circle), built like the x"; then "build all of it". | entry to come |

## 5. In the code

**The Desk's side:**
- `erpnext_drive_integrations/www/place_holder.html`: the mark (`thinClient`), the Web button and its menu, "Add a
  file from Drive", the sign-out notice and the downloads check (block "P219"); the sign-out's `signoutChecks` and
  `signoutEnds`; P231: `appShown` (every app or Home that comes in front hides the web window), `barTop` (the bar's
  height in screen pixels), `covered` (a Desk menu or dialog is open), `place` and `openWeb`;
- `erpnext_drive_integrations/www/place_holder.py`: the button only for people Desk App Access allows (`web`), the
  settings into the page, and the mark kept through the sign-in;
- `erpnext_drive_integrations/portal/web_app.py`: the settings, their defaults, ranges and checks;
- doctype **Desk Web Settings** (`cloud_integrations/doctype/desk_web_settings`), System Manager, changes logged;
- **Desk App Access Rule**: the application **Web**;
- `integrations/drive/workspace.js`: the Drive page answers `web-files` (spaces and folders) and `web-file` (a file's
  bytes) with the person's own sign-in, reading only; downloads use P190's `save-download`.

**The sites list, the camera tick and the blocked addresses (P374):** the ERP page `/thin-client-web-sites`
(`www/thin-client-web-sites.html`, `public/thin_client_sessions/web_sites.js`; calls in
`thinclient_sessions/web_sites_api.py`, rules in `thinclient_sessions/web_sites.py`); on the thin client,
`web.media_sites` (`tcsettings.web_media_urls`: Chromium's `AudioCaptureAllowedUrls` and `VideoCaptureAllowedUrls`
with `AudioCaptureAllowed` and `VideoCaptureAllowed` false; `web_media_dropin`: the unit's sound and camera devices and
the audio group, only while a site has the tick), and the Web extension's `noteBlocked` (requests refused with
`net::ERR_BLOCKED_BY_ADMINISTRATOR` that the site's own page made, never `main_frame`), handed every 30 s to
`thinclient-web-bt-host` (`blocked.json` in the Web browser's runtime folder) and sent by `thinclient-web-ctl`
(`tcblocked.py`) with the Work session's ticket. The whole flow is in the guide [Thin clients](thin-clients.md),
"Web sites from the admin panel and LS_broadcast".

**The mark:** the thin client opens the Desk with `?thinclient=1`. The Desk keeps `localStorage['thinclient'] = '1'`
(as agreed) and a cookie `cloud_thinclient=1`, because every sign-out clears the site's storage (`Clear-Site-Data`) and
the mark must survive to the next sign-in. `?thinclient=0` removes both, also when nobody is signed in: it goes through the sign-in to the Desk (`sso.desk_page`).

**The thin client's helper** (`http://127.0.0.1:8768`, JSON; it answers only the Desk's own address). Every call
carries the start's token as `X-Thinclient-Web-Token` when the thin client gave the page one
(`window.thinclientWebToken`), and no cookies.

| Call | Used for |
|:--|:--|
| `GET /web/status` | the button (available), the window (open; `shown`: on the screen), the sites, the downloads not saved yet |
| `POST /web/show` `{"site": id, "top": px}` (both optional) | open or show the web window below the Desk bar (with `site`: that site's tab, opened when it is not open; P257); `top`: the bar's height in screen pixels (CSS pixels times `devicePixelRatio`, rounded up), a whole number from 24 to 400 (refused otherwise: `bad-request`) |
| `POST /web/top` `{"top": px}` | the bar's height in screen pixels (24 to 400, a whole number), told by the Desk page also while the web window is hidden, so a box or a strip of the thin client sits right below the bar. Once after the sign-in, then at each change, at most once a second. It shows, hides and starts nothing. An image that does not know the call answers with an error; the page then stops telling and says nothing (P198, P219) |
| `POST /web/top` `{"top": px}`, nothing else | the Desk bar's height in screen pixels as in `/web/show`, without a show (29 December 2026): once the row is drawn after the sign-in and whenever it changes (zoom, window size, a second line), at most once a second; a whole number, clamped to 24-400; `{"ok": true}`; never shows, hides or starts the web window; a later `/web/show` wins with its own number; back to the start height at the session's end. An older thin client answers 404 |
| `POST /web/hide` | hide the web window, its pages kept (P231) |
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

The same screen holds the site's locale and "Name on the screen" ([The Desk](desk-portal.md)).

Refusals when saving: `web_setting_out_of_range`, `web_setting_not_a_number`.

**Tests:** `tests/test_desk_web_app.py` (the settings and their screen, the mark, the helper's calls, downloads,
"Add a file from Drive", the sign-out notice, the scripts parse; P231 `WebBelowTheDeskBar`: the calls in order, run
with node); `tests/test_desk_app_access.py` (Web in the list);
`tests/test_web_sites_requests.py`, `tests/test_web_sites_address.py` and `tests/test_thinclient_web_sites.py` (section 6).

## 6. Which websites, and files to and from them (P374, P397; the ERP's side)

**State:** built 26 December 2026, unit-tested, and the page tried in a headless browser; not yet on the test site. The clients' side
(refusing, uploads, downloads) is built separately. The interface is `integrations/desktop-client/CONTRACT.md`, section 16.

### Workflow

One list for the thin client and the Windows client, on the page **Websites** (a tab of Admin from 28 December 2026; `/thin-client-web-sites`; until 26 December 2026 "Web sites on
thin clients").

1. **A person** types or pastes an address into a new tab (the `+` of the outside window), or follows a link to a site that is not on the list. The tab
   shows the client's own page: "This site is not on our list. Why do you need it?", the full address, a box for the reason and "Ask admin to allow". An
   address on the never list cannot be asked for. ~~The address may also be typed into the command box (Alt+Space).~~ (Replaced 27 December 2026: it is for
   commands only.) On a thin client without the new page, and for an address blocked inside a page, the Desk asks as before; that request holds the host only.
   **Known limit, thin client:** a link clicked in the business system, the documents app or an ONLYOFFICE plug-in opens a window that the thin client
   closes; its message to the Desk carries no address (`consent-extension/background.js`), so the person reads "This site is not allowed."
   and is not asked, also for a site on the list. Mail, Chat, Drive and the editor tell the Desk the host themselves ([The Desk](desk-portal.md)). A link clicked inside the Web window carries its host. In the Windows client both do.
2. **The administrators** get a line in the alert inbox and see the request at the top of the page: who, why, "Full address: ..." and "From the page: ...", the page whose link led
   there (both as text, never a link), from which client and when. They answer three questions (Is it for our
   work? Can people sign in with a personal account? Can files be sent out through it?), set the ticks and press "Allow", or "Deny" with a
   reason the person sees. How to judge: SOP [Approving a website](../sop/website-approval.md).
3. **An approval that breaks a guideline** needs a written reason and goes to the alert inbox, unread for the other administrators.
4. **The person** gets the answer in the Desk. Everybody who asked for the same address gets the same answer; so does everybody who waits for a
   site an administrator adds on the page.
5. **An administrator may add a site without a request.** The same three questions come first.
6. **Files:** the tick "Upload files" lets files go up to a site, "Download files" lets them come down (into Drive). Both are off for a new site.
   Every file is a line in the log.

### Logic

| Rule | Who decided, when, why |
|:--|:--|
| One list for both clients; an outside website gets a file only where an administrator allowed it. | Owner, 26 December 2026. |
| **Known limit until thin clients prove themselves:** while `thinclient_ticket_proof` is `off` or `watch`, a signed-in person can ask for a session under the name of a colleague's thin client. That closes the colleague's session there and costs them the Web window until their next sign-in; it opens nothing of theirs. With `on` it cannot happen ([procedure](../sop/thin-client-tpm.md), section E). | Review, 27 December 2026. |
| **DuckDuckGo is on the list from the start** (`html.duckduckgo.com`), upload and download off, for everybody who may open outside websites. The first hourly job after the update puts it in, once; removed by an administrator it stays removed, also when it was added or removed by hand before that job came, and added again it needs the three answers like any site. It has no answers of its own, and the log names `Administrator`, the system's own account: nobody approved it on the page. A full list gets it when there is room; a list that has its address already is left as it is. **What people search for is never logged:** neither the clients nor the Desk send it, the server cuts every address below `duckduckgo.com` to its host, and what a thin client refused on that site is not reported. Keep DuckDuckGo as a site of its own, with no other address in it: these reports are left out for the whole site. A result opens only when its site is on the list. | Owner, 27 December 2026: "lets go with 'a'". Replaces "nothing goes to a search engine". Where: `web_sites.SEARCH`, `without_search`, `web_sites_api._search_once`. |
| Sites listed before the ticks came keep both on; new sites start with both off. | Owner, 26 December 2026: "yes, keep them as they are". |
| The three questions, the two guidelines, the reason and the other administrators seeing it. | Owner, 26 December 2026 (texts agreed the same day). |
| Private mail, file transfer, personal storage and social media can never be approved, also below a listed site. | Owner, 26 December 2026. |
| The upload tick counts as "files can be sent out", whatever was answered, and a later upload tick is judged again with the answers given before. | Design: else a site is approved without the tick and gets it afterwards without a question. |
| A site whose own address is changed is a new site. | Design: same reason. |
| Two sites cannot have the same address, and a site that was removed keeps its answers: added again, the stricter of the old and the new answers count. The log keeps them for `log_days`. | Design: else a second or a new entry with other answers gets the upload tick. |
| A public suffix (`co.in`, `gov.in`, `github.io`) is refused as a site and beneath one. One listed from before stays, and the administrators are told every day until it is removed. | Design: below it anybody can have a website, and all of them would open. |
| A list in force that breaks a rule here is not taken over, not in part either: nothing is stored or sent and the page refuses to save. | Design: else one bad entry would empty the list on every thin client. |
| A list saved from an older page is refused. | Design: it would silently undo a decision made since. |
| An address beneath a site with "Upload files" gets the files too, so the page says so first (Add / Cancel): before an address is added, and for each address already there when "Upload files" is ticked later. After one Cancel the tick stays off and the list stays as it is. The server takes neither without it. The log's line `address_added` then says `upload`. Without the tick nothing is asked. | Owner, 27 December 2026. |
| Approving a website is done on the page only, without the key phone: an exception to the rule that approvals are confirmed there. Administrators only; the never list, the three questions and the log stand in its place. | Owner, 27 December 2026: "on the page only". `tests/test_presence_gates.py` (`ON_THE_PAGE`) names it, so any other new decision still needs the phone. |
| An administrator may decide their own request; the log says so. | Owner, 26 December 2026 (a site may have one administrator). |
| A person types the address and asks from the blocked page; the administrator gets the full address. | Owner, 27 December 2026: "yes, build the + tab and ask admin button". Replaces "no address bar" (10 December 2026) and the command box. The alternative was a separate "Ask for a website" button. |
| The list is decided by the host alone; the server takes it out of the address itself, and a different one sent beside it is refused. | Design: else a harmless host is asked for with another site's address beneath it. |
| The full address stands in the request only, for the page **Websites**. The log, the alerts, the errors, the version history and the administrators' record hold the host. The part after `?` is deleted with the answer, the rest 30 days later; a request nobody answers loses all of it after 30 days and still waits, with its host; the page it came from is kept without that part from the start. An address inside the reason is cut to its host in the log and the alert at once, and in the request with the answer. | Design (contract, 27 December 2026): an address can hold a name, a number or a key to somebody's account. |
| The buttons on a request are "Allow" and "Deny" (before: "Approve", "Refuse"). The stored states stay `Approved` and `Refused`. | Owner, 27 December 2026: "allow or deny". |
| What a person only tried to open is not kept; a request, a decision and a file are. | P236 (13 December 2026): never the sites visited. |
| The two file lists are always sent to the thin clients, also empty. | A thin client reads a missing list as "every site has it", so that an image that comes before this ERP changes nothing. |

### The never list

`erpnext_drive_integrations/thinclient_sessions/web_never.json`, in four groups: `mail` (private mail), `transfer` (file transfer), `storage`
(personal storage) and `social` (social media). The server and both clients read this one file. An entry covers the host and everything below it.

- **To add a service:** put its registrable domain (`example.com`) into its group, in order of the alphabet; when the same domain also serves
  something work needs, only the exact host (`mail.google.com`, not `google.com`). Lower case, no address, no port. Then run
  `tests/test_web_sites_requests.py` and release: the list is code, not a setting, so no administrator can shorten it.
- **On it on purpose, though some work uses them:** `docs.google.com` (it also serves Google Forms), `box.com`, `linkedin.com`,
  `whatsapp.com`, Zoho Mail. Taking one off is the owner's decision.
- **Not on it, on purpose:** `sharepoint.com` and Zoho WorkDrive (companies' own storage; many partners use them), `outlook.office.com`
  (company mail), `mail.gov.in`, YouTube (many work sites show its videos), `outlook.com` (its other addresses check links in partners' mail; private
  mail itself opens at `outlook.live.com`, which is on it), and the big clouds' raw storage such as `s3.amazonaws.com` (many
  sites are served from there). An administrator judges these with the three questions.
- **A site that is listed already and comes on the never list later** stays on the page and is left out of everything the clients get. Remove it there.

### The public suffixes

`erpnext_drive_integrations/thinclient_sessions/public_suffix_list.txt` is an unchanged copy of the [Public Suffix List](https://publicsuffix.org/)
(MPL-2.0; version, commit and checksum in `docs/open-source.json`). It is read from the copy, never from the network, and a copy with another
checksum is refused. The host of a wildcard rule (`kawasaki.jp`) counts as a suffix too.

**To renew it** (twice a year, or when a suffix is missed): fetch `https://publicsuffix.org/list/public_suffix_list.dat` in place of the file, put its
version and SHA-256 into `web_sites.py` (`SUFFIX_SHA256`) and `docs/open-source.json`, run `python tools/open_source.py render` and
`tests/test_web_sites_requests.py`.

### Code

`thinclient_sessions/web_sites.py` (the rules), `web_sites_api.py` (the calls), `www/thin-client-web-sites.html` with
`public/thin_client_sessions/web_sites.js` (the page), the record types **Thin Client Web Sites** (the list), **Thin Client Web Request** and
**Thin Client Web Log**. These refuse every save that does not come from `web_sites_api.py`: a form, an import and the API can change only the three
settings of the list. The step `thinclient_sessions/patches/web_ticks.py` gives the sites listed before both ticks, once.

| Setting (on **Thin Client Web Sites**, System Manager) | Default | Range | What it does |
|:--|:--|:--|:--|
| `all_thin_clients_new` | off | on, off | off: 20 sites and 100 addresses together; on: 100 and 400. An older image refuses the longer list whole, so only once every thin client has the new image |
| `asks_per_day` | 20 | 1 to 200 | requests for a site, per person in 24 hours |
| `log_days` | 365 | 180 to 3650 (the least the law allows for logs, 27 December 2026; before: 30) | the log and decided requests are deleted after this |

Fixed in code: 20 addresses per site; a reason of 1 to 300 characters; 600 files recorded per person and hour (`RECORDS_PER_HOUR`; more are answered with status 429).

| Code | When |
|:--|:--|
| `not_address` | not a public host name (an IP address in any form, a port, a user name, letters outside a to z; punycode is taken), or an address the thin client does not take: one with `?`, `#`, `'` or `$`. `ask` and `ask_from_pc` also answer it for a public suffix and for one of our own addresses: everything below the domain this site is registered under, and the hosts of our applications in the build and the site config |
| `own_site` | one of our own hosts, also one only the settings profile knows (`allowed_hosts`): the publisher then refuses the list, and the new address under our own domain is meant. When several new ones could be meant, `not_address` names them |
| `whole_ending` | a public suffix, as a site or beneath one |
| `never` | the address, or one beneath the site, is on the never list |
| `failed` | `ask`, `ask_from_pc`, `mark_for_pc`, `blocked`: something broke on the server, nothing was kept (status 500): the whole request is rolled back, only the error's kind is written. The person reads "Could not send. Nothing was sent. Please try again." (agreed for both clients, 27 December 2026). The Desk says it also without a connection, and when an answer got lost and the ERP, asked for the state only, knows of no request; It asks twice, 3 seconds apart, because the lost request may still be on its way. When that is not known either, nothing is said: the question stands there again with the reason in it, in the Desk's box as in the Windows client's page. The error log names the kind of error only: Frappe would otherwise keep the address and the ticket with it |
| `tc_bad_ticket`, `tc_old_ticket`, `tc_session_ended`, `ws_not_work`, `ws_unavailable` | the thin client's calls (`ask_from_pc`, `mark_for_pc`, `blocked`): no ticket of ours or its account is switched off; too old; the session has ended, is somebody else's or is not known here; not a Work session (status 403); no rate limiter (503). A session not heard from for 30 minutes counts as ended until its thin client is heard again, at most five minutes after the network is back; when that opens it: `thinclient_sessions/README.md`, "goes on" |
| `no_reason` | no reason, or a longer one than 300 characters |
| `too_many` | more requests than `asks_per_day`; the person reads "You have asked for many sites today. Try again tomorrow, or talk to your administrator." |
| `needs_answers` | the three questions are not answered |
| `needs_why` | it breaks a guideline (`broken`: `not_work`, `personal_send_out`) and no reason is written |
| `needs_confirm` | addresses (`hosts`) beneath a site would get "Upload files" (they are new, or the tick is) and the administrator has not said yes to each (`confirmed`) |
| `changed` | the list was saved from an older page |
| `not_saved` | a limit, a name that is not allowed, the same address twice, the list in force is not known, or the settings publisher did not take the list; nothing is kept. When the publisher gave no clear answer it may have taken the list: the hourly job then sends the stored one again |
| `not_found`, `decided`, `bad_request` | no such request, or no such site (`record`); decided already; a value that makes no sense |
| `not_allowed` | a file against the site's tick (it is written into the log all the same) |
| `list_in_force_refused` (alert inbox) | The clients go on with the publisher's list; the page shows none and cannot save. Why: the first reading of the publisher's list found an entry our rules refuse; the line says which address, or its code when no address can be named. Put it right in the settings profile or at the publisher; the next opening of the page reads it again |
| `list_refused` (alert inbox) | the publisher refuses the stored list, because its rules or the settings profile changed: the clients go on with the list before it, and nothing changed since reaches them. The line names the entry to remove; its code shows when it is not known which entry it is. It closes when the publisher takes a list |
| `public_suffix` (alert inbox) | a public suffix listed from before; the list works and the clients open everything below it; remove it, and add the exact sites instead |
| `web_list_only_on_its_page`, `web_setting_out_of_range`, `web_list_too_long` | a save of the record type itself |

What the log's lines say (`action`): `asked`, `approved`, `refused`, `seen`, `site_added`, `site_changed`, `site_removed`, `answers` (what was answered for a removed site: the words that were yes), `address_added`,
`address_removed`, `ignored`, `media_on`, `media_off`, `upload_on`, `upload_off`, `download_on`, `download_off`, `against_guideline`, `up`,
`down`, `up_not_allowed`, `down_not_allowed`.

**Order of an update:** the settings publisher first, then the ERP. An older publisher refuses the two new lists, and the page then answers "Not
saved"; the list is never sent without them. An hourly job sends the list again until the publisher has it.

**What this does not stop:** a big host with many people's sites beneath it that is no public suffix itself (`amazonaws.com`); another address of the same organisation (`www.` or a second domain) is a new site with new answers; an address added beneath a site is checked against the never list and logged, but asks no questions (only the confirmation above); the ERP writes down
the files a client reports, and cannot see one a client does not report; a person who can run code on the server can change everything.

**The calls for asking:** `ask` (the person at the Desk: `url`, `from_url`, `client` = `windows` or `thin`, `reason`; or `host` alone) and `ask_from_pc` (the thin client's web
helper, a guest with the Work session's `ticket`; the person is the ticket's, 600 calls a minute per address). An address is `https` or `http`, at most 2,000 characters, without a name, a
password or a port of its own; else `not_address`. `mark_for_pc` gives the thin client the name and the time to draw over the outside window ([The Desk](desk-portal.md)).
In the Windows client the page in the tab never calls the ERP: the Desk does it for the page (`{type: "ask"}`, `desktopClient.web.answered`).

### Setup checklist

1. Update the settings publisher, then the ERP (`bench migrate` gives the sites listed before their two ticks).
2. Open **Websites**: every site from before shows both file ticks. Take away the ones no work needs, and save.
3. When every thin client has the new image, switch on `all_thin_clients_new`.
4. Tell the administrators about the SOP [Approving a website](../sop/website-approval.md).

## 7. SOPs and related guides

- **SOPs:** [Approving a website](../sop/website-approval.md). The rest needs no manual step: the admin's choices are the settings above, and the
  person's steps are in the workflow.
- **Guides:** [Thin clients](thin-clients.md), [The Desk](desk-portal.md), [Drive and work photos](drive-and-work-photos.md).
- **Work items:** P219, P231, P257, P374, P397; P190 (downloads from the Desk itself), P189 (Desk App Access).
- **Register entries:** DRIVE-7a, DRIVE-7d.

## 7. The name and the time over the Web window (thin client, 27 December 2026)

**State:** built 27 December 2026 on the thin client's branch, not in an image yet; tried with unit tests only (the
look on a real thin client is not checked). It needs the ERP's call `web_sites_api.mark_for_pc`
(`integrations/desktop-client/CONTRACT.md` section 16, "Name and time over the outside window"); without it nothing is
drawn.

**Why:** the owner, 27 December 2026: "yes, add the name on the screen", recorded as "name and time faintly over the
whole Desk on both clients"; the same evening the owner named the Web window part of it. The Desk draws the line over
its own page ([The Desk](desk-portal.md), "The name and the time over the Desk"); the Web window lies above the Desk,
so the thin client draws the same line over it.

**What a person sees:** over the whole Web window (the tab row, every site's page, and our own pages in it such as the
tiles) the line "Ravi Kumar · 27 Dec 2026 · 14:30" repeated at a slant, faintly, dark letters with a light edge, as on
the Desk. **Picture B** (owner, 28 December 2026: "good", then "build all of it, with picture B"; replaces the tile of
27 December 2026): fewer lines (a tile of `ceil(width) + 260` by `max(360, ceil(width x 0.342) + 170)` pixels, the
width being the line's at 16 px), faint (strength 1) unless a value was set, and the name as the ERP sends it: the mail address (or sign-in name) in
brackets that the ERP adds for an account without an Employee record stays (owner, 28 December 2026:
"email is real. why not keep that way?"; the first build of picture B left it out). The same numbers as the Desk and the Windows
client's outside window. **A narrow window** (28 December 2026, the Desk's and the Windows client's rule): one whole name is always to be read;
on a usual window nothing changes. Where a whole name (its slanted box: half width 0.47 x L + 4.8, half height
0.171 x L + 13.2, L the line's width at 16 px) already stands in the Web window's area, nothing moves; else the
picture is shifted so that a name stands in the middle; does the box not fit the area, the line stands in two (the
name above "date · time", the same line split, no new words), with the same rule again; does that not fit either,
everything is made smaller (k = 0.98 x the smaller of width / box width and height / box height, at least 0.3). The
picture is drawn anew whenever the area changes. A site's second window (a payment page) gets no name of its own: the
layer covers the whole area, whichever window is in front. The time goes on every minute. It takes no click, scroll or key (everything goes to the page under it), it
is not part of any page (a site cannot read, select or print it), and it is never on paper. Nothing else changes; there
is no text or button of its own.

| Situation | What is drawn |
| --- | --- |
| The Web window in front, someone signed in to Work, the ERP gives a name | the line over the Web window, at the ERP's strength |
| Another app, Home, a Desk menu or dialog in front (the Web window hidden) | nothing over the Web window; the Desk draws its own line |
| The screen locked | nothing (the lock screen stays as it is) |
| The ERP says off (`name: null`), refuses (a 403 such as an account switched off, `tc_bad_ticket`) or does not have the call (404) | nothing |
| The ERP cannot say while the person is still signed in on the PC: 403 `tc_session_ended` (the ERP counts the session as ended, for example after 30 minutes without hearing from it during a network cut), 500 `failed`, 429, another 5xx, no network | the last line of the same Work session, its time still going on |
| Sign-out | nothing, at once; the name is forgotten |

**The setting:** none on the thin client. The ERP's owner-only setting in **Desk Web Settings**, "Name on the screen"
(`name_on_screen`, on by default; `name_on_screen_strength`, 1 faint, 2 middle, 3 strong; picture B: 1 is the
starting value, a value a person set stays) decides it for the Desk and the Web window alike; a strength the ERP does
not send, or sends out of range, is drawn as 1 (`STRENGTH_DEFAULT`); see [The Desk](desk-portal.md). A change reaches an open Web window within about a minute.

**How (the code):**
- `integrations/thinclient/rootfs/usr/local/lib/thinclient/tcmark.py`: the question to the ERP (`fetch`: POST
  `/api/method/erpnext_drive_integrations.thinclient_sessions.web_sites_api.mark_for_pc` with `{"ticket": ...}`, the
  Work session's ticket, as `tcblocked.py` sends its own; the answer `{ok, name, strength, now}`; the refusals after
  which the last line stays, `KEEP_ERRORS`: `tc_session_ended`, `failed`, `ws_unavailable`, read from the 403 or 5xx
  answer's body or a plain answer), when it is asked
  (`Mark`: at each Work session start, then about every 60 seconds while the Web browser runs; forgotten at the
  sign-out), the line (`line`: the Desk's format, the PC's time zone), and the drawing (`Font`, `rasterize`, `tile`:
  picture B's tile, `tile_size`: the text's width + 260 by the larger of 360 and the width x 0.342 + 170 pixels (each
  part rounded up, times the screen's scale), the line twice at -20 degrees, 16 px bold, opacity 0.07, 0.13 or 0.22, a 1.25-pixel light edge; DejaVu Sans Bold from the image, read with the standard library only).
- A narrow window: `tcmark.name_fit`, `name_size`, `halves` and the two-line `tile` are the Desk's `nameFit`,
  `nameSize`, `nameHalves` and `nameTile` (`www/place_holder.html`, NAME-ON-SCREEN), ported with the same numbers;
  `tcmark.picture` gives the tile and its offset for the area, and `fill_screen` lays the tile from that offset (the
  Desk's background-position). `tests/test_thinclient_web_browser.py` runs the Desk's own functions with node, when
  the tree has them, and compares them with these.
- `integrations/thinclient/rootfs/usr/local/sbin/thinclient-web-mark`: the layer of our own. A small Wayland client,
  started by `thinclient-web-ctl` as the kiosk user on sway's main socket: one wlr-layer-shell surface on the overlay
  layer (above every window), anchored to every side below the Desk bar (the Web window's area, `tcwindow`'s `area()`),
  with an **empty input region** and no keyboard. It reads one JSON line per change on its standard input
  (`{name, strength, now, top, show}`) and draws the picture again at each new minute of the server's time.
- `thinclient-web-ctl`: `spawn_mark`, `mark_sync` (the drawing program while there is a line and a Web browser; shown
  only while the Web window is on the screen and the screen is not locked), `mark_round`, and two threads (the Work
  session every 5 seconds; the screen every half second). The Desk's sign-out (`end`) and every kiosk start forget the
  name.
- **The time** counts on from the server's `now` with the monotonic clock; the PC's own clock is never read for it.
- **Never logged:** the log says "name on the screen: on, strength 1" or "off", never the name; the name is in the
  memory of `thinclient-web-ctl` and `thinclient-web-mark` only.

**Keep or remove (the ERP side, 27 December 2026):** while the person is still signed in on the PC, the last name is
kept and its time counts on; the line goes only at the sign-out or when the answer is `name: null` (and, as before, for
other refusals and a missing call).

**Why a layer of our own, not inside the pages:** a line put into an outside website's page could be read, moved or
removed by that website. The overlay is a separate surface of a separate program: the Web browser connects only to its
own Wayland socket with a security context (`tcwayland.py`), which hides screen capture and layer-shell from it, so no
website can see the line, and sway draws it above the Web window and its full-screen pages.

**What it does not cover:**
- the Desk's own pages (the Desk draws its own line) and the Windows client (its own build);
- a second screen: the surface goes to the screen sway chooses (the one in use); a thin client with two screens is not
  checked;
- characters the image's fonts lack (DejaVu Sans and Liberation: Latin, Greek, Cyrillic) show as boxes; names in
  Indian scripts are not drawn as written;
- the Desk's own display scale is not followed exactly: the line follows the screen's scale (sway's), rounded up;
- a photo still shows only who was signed in, not who held the phone.

**Tests:** `tests/test_thinclient_web_mark.py` (the ERP's answers, the rounds, the line, the font reader with a tiny
font made in the test, the fill and the tile, the layer's Wayland requests faked at the wire: overlay layer, empty input
region, no keyboard, under the Desk bar; when `thinclient-web-ctl` shows, hides and ends it; the name never in a log).
Not checked: the look and the click-through on a real thin client, a real sway, a second screen.
