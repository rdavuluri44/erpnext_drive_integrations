# Upstream posts

> Generated from `docs/upstream-posts.json` by `tools/upstream_posts.py render`; edit the JSON, not this
> page. What we posted on other projects (bug reports, feature requests, comments, workarounds), why, and
> every check and follow-up since. Checked at the start of each session and daily by the upstream watch
> (P35, P62). Private reports are kept in the private operations repository.

Account: `rdavuluri44`.

| Posted | Thread | What | P item | Status | Last check |
|---|---|---|---|---|---|
| 2026-11-17 | [CollaboraOnline/online#16276](https://github.com/CollaboraOnline/online/issues/16276#issuecomment-6947112394) | Calc AutoFilter search: findings, workaround, search box only above 25 entries | P35, P42 | stopped (not watched) | 2026-11-26: stopped watching (owner's go) |
| 2026-11-26 | [goauthentik/authentik#16049](https://github.com/goauthentik/authentik/issues/16049#issuecomment-7186894135) | WebAuthn AAGUID management: our use case (only our app's keys) | P89, P82 | waiting | 2026-12-04: nothing new |
| 2026-11-26 | [goauthentik/authentik#28187](https://github.com/goauthentik/authentik/issues/28187) | Expose WebAuthn authenticatorAttachment and transports to policies | P89, P82 | waiting | 2026-12-04: nothing new |
| 2026-11-26 | [goauthentik/authentik#28188](https://github.com/goauthentik/authentik/issues/28188) | Per-user concurrent session limit, optionally per device kind | P89, P82 | waiting | 2026-12-04: nothing new |
| 2026-11-26 | [goauthentik/authentik#14304](https://github.com/goauthentik/authentik/issues/14304#issuecomment-7186894885) | Session refresh and idle timeout: our use case | P89, P82 | waiting | 2026-12-04: nothing new |
| 2026-11-26 | [coollabsio/coolify#12667](https://github.com/coollabsio/coolify/issues/12667) | Compose service: empty volumes: [] and ports: [] saved as {}, which docker compose rejects | P89 | fixed | 2026-12-04: nothing new |
| 2026-11-26 | [frappe/frappe#48437](https://github.com/frappe/frappe/pull/48437#issuecomment-7186893154) | Legacy ?cmd= calls on any path: hardening note on the open removal | P89 | fixed | 2026-12-04: nothing new |
| 2026-11-26 | [shridarpatil/frappe_whatsapp#257](https://github.com/shridarpatil/frappe_whatsapp/pull/257#issuecomment-7186893657) | Webhook signature check: support for the open fix | P89, P04 | waiting | 2026-12-04: nothing new |
| 2026-11-26 | [owncloud/ocis#3832](https://github.com/owncloud/ocis/issues/3832#issuecomment-7186892628) | App registry registration lost after a Drive restart (our editor re-registration) | P89, P80 | waiting | 2026-12-04: nothing new |
| 2026-11-26 | [ONLYOFFICE/DocumentServer#3954](https://github.com/ONLYOFFICE/DocumentServer/issues/3954) | Sheet view with an empty columnFilter crashes the editor; workbook opens blank | P89, P61 | answered | 2026-12-31: maintainer, 11 and 29 December: bugs 85458 (empty column filter) and 85736 (date filter) are fixed for an upcoming version; the time of day in an hour filter is still lost in a saved view, their bug 86747. Our corrections stay until a release holds the fixes |
| 2026-11-26 | [opencv/opencv_zoo#313](https://github.com/opencv/opencv_zoo/issues/313#issuecomment-7193191907) | SFace 2021dec: which dataset trained the published weights | P95 | waiting | 2026-12-04: nothing new |
| 2026-11-28 | [element-hq/sygnal#326](https://github.com/element-hq/sygnal/issues/326#issuecomment-7232356852) | Sygnal image: the built-in health check calls curl, which the image lacks; a Python check as workaround | P73 | waiting | 2026-12-04: nothing new |
| 2026-12-02 | [goauthentik/authentik#20120](https://github.com/goauthentik/authentik/issues/20120#issuecomment-7343497975) | A large expression policy deadlocks the authorization flow too (measured); our workaround: keep expressions small | P173, P82 | waiting | 2026-12-04: added to the list (found by the daily search once it worked again); thread open, nothing from the maintainers recorded here |
| 2026-12-13 | [frappe/frappe#49366](https://github.com/frappe/frappe/issues/49366) | deferred_insert's fallback when Redis is unreachable iterates a single document's keys and inserts nothing, so an Access Log row is silently lost (reproduced on v16.63.1; earlier fix #43514 closed as stale) | P232 | waiting | 2026-12-13: posted; the reproduction printed 0 rows on a v16.63.1 test site |
| 2026-12-14 | [ONLYOFFICE/onlyoffice.github.io#788](https://github.com/ONLYOFFICE/onlyoffice.github.io/pull/788) | Our "Visible cells" spreadsheet plugin (Alt+; selects visible cells; paste and fill into visible rows only), offered to ONLYOFFICE's plugin marketplace; asks upstream about the undocumented multi-area selection and a plugin shortcut API | P253, P272 | answered | 2026-12-16: made the three code changes (commit 025476a on the PR branch; description and title updated) and replied: https://github.com/ONLYOFFICE/onlyoffice.github.io/pull/788#issuecomment-7747170815 ; CLA and publisher name left for the account owner. Later the same day the owner decided to leave the marketplace offer as it is (no further changes or replies from us); our installed plugin keeps its keyboard part and took the ClearContents() fix (P272) |
| 2026-12-16 | [ONLYOFFICE/DocumentServer#4013](https://github.com/ONLYOFFICE/DocumentServer/issues/4013) | Spreadsheet AutoFilter window with the keyboard: Tab reaches the menu, arrows and Enter work there, C clears the column's filter (our plugin does this until upstream has it) | P272 | waiting | 2026-12-31: maintainer, 16 December: feature request 86193 created |
| 2026-12-16 | [ONLYOFFICE/web-apps#3241](https://github.com/ONLYOFFICE/web-apps/pull/3241) | Draft pull request to web-apps AutoFilterDialog.js implementing the keyboard request (not built from source; the same logic tested as our plugin); the CLA is for the account owner to sign | P272 | waiting | 2026-12-16: opened as a draft from the fork; CLA assistant check pending |
| 2026-12-24 | [ONLYOFFICE/DocumentServer#4041](https://github.com/ONLYOFFICE/DocumentServer/issues/4041) | Spreadsheet AutoFilter merges values that differ only by spaces at the start or end (it trims and ignores capitals), while the pivot table keeps them apart; we asked that both agree (our plugin lists such cells to clean until upstream fixes it) | P275 | answered | 2027-01-01: maintainer, 25 December: Excel does the same, expected behaviour, so no change is to come; our Spaces tool stays |
| 2026-12-24 | [ONLYOFFICE/DocumentServer#4042](https://github.com/ONLYOFFICE/DocumentServer/issues/4042) | Spreadsheet: a column width change refused by sheet protection or by a co-editor's sheet lock gives no message (a protected range does); we asked for a message in both cases | P275 | answered | 2027-01-01: maintainer, 25 December: co-editing case reproduced, their bug 86586; on a protected sheet the border can't be dragged, so that case could not be reproduced |
| 2026-12-29 | [ONLYOFFICE/DocumentServer#4051](https://github.com/ONLYOFFICE/DocumentServer/issues/4051) | Filtering in a sheet view crashes the editor when the stored view has no entry for the table (for example after renaming the table); two neighbouring crashes; our correction of sdk-all.js named | P61 | waiting | 2026-12-31: no reply yet; we added a comment (issuecomment-8235728278): after a rename the filter window is stuck and the saved view loses its filter; all rename effects are gone in their test build 10.1.0.7, still in 10.0.5.68 |
| 2026-12-31 | [element-hq/element-web#36447](https://github.com/element-hq/element-web/issues/36447) | Element 1.12.38: the ring of a call missed before the first click starts with the next call, and goes on after that call is over (our module ends it) | P140 | waiting | 2026-12-31: posted; no existing report of this cause found (searched incoming call, ringing, ringtone, ring sound, call toast, decline call, AudioContext); near it: #29349, #20832, #30189. When a release mends it, the module's part that ends such a ring goes (CHAT-8) |
| 2026-12-31 | [element-hq/element-web#36440](https://github.com/element-hq/element-web/issues/36440#issuecomment-8262262407) | Element 1.12.38: the window of an incoming call lies behind a running call, so Decline cannot be clicked; added to another reporter's issue (our module lifts that window) | P140 | waiting | 2026-12-31: commented; the repair is the open pull request #36441. At the first Element release that holds #36441, aboveTheCall in our module goes (CHAT-8) |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4057](https://github.com/ONLYOFFICE/DocumentServer/issues/4057) | A rule of conditional formatting keeps the old cell in its formula when cells move, also in the saved file (OFFICE-28, not repaired by us yet) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0 |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4061](https://github.com/ONLYOFFICE/DocumentServer/issues/4061) | Copying a formula past its fixed row or column puts the $ on the wrong end of an area (OFFICE-34, comes with patch 45; not repaired by us yet) | P61 | waiting | 2026-12-31: posted; the same on 10.0.0.1, 10.0.5.68 and 10.1.0.7; Excel 2021 gives the right formulas |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4063](https://github.com/ONLYOFFICE/DocumentServer/issues/4063) | A formula typed while another user deletes a row keeps its old references for that user, and sometimes in the saved file (no correction of ours) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0 build 169 |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4068](https://github.com/ONLYOFFICE/DocumentServer/issues/4068) | Deleting the visible rows of a filtered range removes comments and drop-down lists from the hidden rows that stay, and moves a chart below too far up | P61 | waiting | 2026-12-31: posted; seen on 10.0.0 build 169 only |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4064](https://github.com/ONLYOFFICE/DocumentServer/issues/4064) | A table heading or total label typed while another user's new row or column comes in before the table leaves wrong column names or a missing label in the saved file (our correction OFFICE-36) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0 only, 10.0.5.68 and 10.1.0.7 not tried |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4054](https://github.com/ONLYOFFICE/DocumentServer/issues/4054) | A row inserted in a filtered sheet view stays hidden for the other user in the same view when the row above it is hidden (our correction OFFICE-22) | P61 | waiting | 2026-12-31: posted; no existing report found (searched insert row filter, insert row sheet view, sheet view co-editing, row hidden co-editing) |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4056](https://github.com/ONLYOFFICE/DocumentServer/issues/4056) | After deleting rows under a filter, another user's next edit appears in the wrong row, on 10.1.0.7 also in the saved file (our correction OFFICE-26) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0, 10.0.5.68 and 10.1.0.7 |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4065](https://github.com/ONLYOFFICE/DocumentServer/issues/4065) | A conditional formatting rule keeps a range whose rows were all deleted, so the rows that move up are coloured; our undo puts the range back exactly, the fault itself is left as it is until the patch for coloured rules | P61 | waiting | 2026-12-31: posted; no existing report found (searched "conditional formatting" in titles, and with delete, rows, range, shift); Excel 2021 tried with the same steps: right |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4066](https://github.com/ONLYOFFICE/DocumentServer/issues/4066) | Deleting a cell with "Shift cells left" moves its part of a conditional formatting rule to the column on the left; our undo puts the rule back exactly, the fault itself is left as it is until the patch for coloured rules | P61 | waiting | 2026-12-31: posted; no existing report found (searched "conditional formatting" in titles, and with delete, rows, range, shift); Excel 2021 tried with the same steps: right |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#3822](https://github.com/ONLYOFFICE/DocumentServer/issues/3822#issuecomment-8257868382) | A second file stays grey when only some of the editor's scripts come from the browser's cache: files that build on a part without naming it. How often on 10.0.0, and which files still lack names with their pull request 3228 (our repair OFFICE-37) | P61 | waiting | 2026-12-31: added to it (https://github.com/ONLYOFFICE/DocumentServer/issues/3822#issuecomment-8260166397): two more files, Main.js of the text and the presentation editor; and that our 12 rounds ran without the editor's service worker, with it 2 of 120 openings failed |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4067](https://github.com/ONLYOFFICE/DocumentServer/issues/4067) | A formula with a structured reference shows 0 after a column or rows are inserted before the table, also in the saved file (our correction OFFICE-23) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0 only, 10.0.5.68 and 10.1.0.7 not tried; #4012 is near, but another fault |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4053](https://github.com/ONLYOFFICE/DocumentServer/issues/4053) | Sorting a table whose file spells out headerRowCount="1" moves the header row into the data; a record is lost on reopening (our correction OFFICE-20); gone in their test build 10.1.0.7, still in 10.0.5.68 | P61 | waiting | 2026-12-31: posted; no existing report found (searched headerRowCount, table sort header, openpyxl table, sort heading) |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4069](https://github.com/ONLYOFFICE/DocumentServer/issues/4069) | A table's header cell and its column name go apart, and Excel does not open the saved file (our correction OFFICE-39) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0 build 169, newer test builds not tried; Excel 2021 refused each of the saved files in which they differ |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4055](https://github.com/ONLYOFFICE/DocumentServer/issues/4055) | Deleting or inserting a table row in a filtered table leaves the wrong rows visible; Reapply hides more (our correction OFFICE-22) | P61 | waiting | 2026-12-31: posted; no existing report found (searched delete table row filter, reapply filter hidden rows, filtered table delete row) |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4058](https://github.com/ONLYOFFICE/DocumentServer/issues/4058) | Two sheet views of one sheet can get the same name, by a rename or by two people at once, and Excel does not open the saved file (our correction OFFICE-27) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0. A duplicated view with a name of 127 characters is in it by the code only |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4059](https://github.com/ONLYOFFICE/DocumentServer/issues/4059) | An undo of inserted rows that crosses another user's Shift cells down leaves that user's screen without a record; the saved file is right (our correction OFFICE-24, the locks in patch 40) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0, 10.0.5.68 and 10.1.0.7, without a table |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4044](https://github.com/ONLYOFFICE/DocumentServer/issues/4044#issuecomment-8235728868) | Undo after sorting a formatted table does nothing while a second user has the file open: added to another reporter's issue on undo in fast co-editing (no correction of ours) | P61 | waiting | 2026-12-31: commented; the issue had no reply from the maintainers yet |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4062](https://github.com/ONLYOFFICE/DocumentServer/issues/4062) | A data validation with a relative reference becomes #REF! for all its cells when the row its first cell looks at is deleted (our correction OFFICE-30) | P61 | waiting | 2026-12-31: posted; seen on 10.0.5.68 and 10.1.0.7, on 10.0.0.1 wrong in another way; Excel 2021 shows #REF! for the first cell only |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#4060](https://github.com/ONLYOFFICE/DocumentServer/issues/4060) | OK with everything ticked on a column without a filter leaves an empty columnFilter in a sheet view, and Excel does not open the saved file (our correction OFFICE-27) | P61 | waiting | 2026-12-31: posted; seen on 10.0.0, other versions not tried |
| 2026-12-31 | [ONLYOFFICE/DocumentServer#3815](https://github.com/ONLYOFFICE/DocumentServer/issues/3815) | By another reporter, not our post, watched only: a text document never loads after "Cannot read properties of undefined (reading 'extend')" in TextareaField.js, one of the files we repair (OFFICE-37) | P61 | waiting | 2026-12-31: open since 27 September 2026; watched from today |
| 2026-12-31 | [ONLYOFFICE/web-apps#3228](https://github.com/ONLYOFFICE/web-apps/pull/3228) | By another author, not our post, watched only: names the missing parts in five of ONLYOFFICE's files. When a release has it, our copies of those files go (OFFICE-37) | P61 | waiting | 2026-12-31: open since 6 October 2026, not merged; tried on a scratch copy in Node: 30 of 300 random orders still fail, 0 with two more files named |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4078](https://github.com/ONLYOFFICE/DocumentServer/issues/4078) | Undoing a delete across a filter leaves cells of an array formula blank on the page (not corrected by us) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169; the saved files had the right values in our tests |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4072](https://github.com/ONLYOFFICE/DocumentServer/issues/4072) | An array formula with rows that a filter hides is cut when the visible rows are deleted, cleared, merged or filled, and two people then see different numbers (our correction OFFICE-42) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169 with one and two people; Excel 2021 refuses it |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4074](https://github.com/ONLYOFFICE/DocumentServer/issues/4074) | Cells cut onto a part of a coloured rule are taken out of it; a rule cut to another sheet keeps its old formula there, and stays on the old sheet too (our correction OFFICE-28; the rule that stays on the old sheet isn't corrected) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169 with one and two people; compared with Excel LTSC 2021 |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4071](https://github.com/ONLYOFFICE/DocumentServer/issues/4071) | Cells are cut to another sheet, and formulas, names and charts that look at them keep the old sheet's name and show 0 (our correction OFFICE-40) | P61 | waiting | 2027-01-01: posted |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4076](https://github.com/ONLYOFFICE/DocumentServer/issues/4076) | A line break in a table heading is lost when the workbook is opened (new in 10.0, in their converter); after a save Excel shows #REF! in formulas that name the column (not corrected by us) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169 and in Excel LTSC 2021; the same with our build; #1683 of 2023 is an earlier fault in the same place |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4075](https://github.com/ONLYOFFICE/DocumentServer/issues/4075) | A drop-down list whose source is a table column (=Data[Town]) is taken and saved as typed, and Excel can't open the workbook (not corrected by us) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169; Excel LTSC 2021 refuses the file that the editor saved |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4073](https://github.com/ONLYOFFICE/DocumentServer/issues/4073) | Who opens a spreadsheet while somebody else edits a cell, a coloured rule, a protected range or the list of views stays locked out of it, although it is free (our correction OFFICE-44) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169 only |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4070](https://github.com/ONLYOFFICE/DocumentServer/issues/4070) | A list whose headings are dates or formatted numbers is made a table, and the headings become bare numbers: Jan-26 becomes 46023 (no correction of ours yet) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169 only; Excel 2021 keeps the headings as they are written |
| 2027-01-01 | [ONLYOFFICE/DocumentServer#4077](https://github.com/ONLYOFFICE/DocumentServer/issues/4077) | A table's own total formula stays #REF! after an undo, and comes back into the cell when the total row is switched off and on (not corrected by us) | P61 | waiting | 2027-01-01: posted; seen on 10.0.0 build 169 with one person alone; not opened in Excel; no existing report found |

## Log

### CollaboraOnline/online#16276: Calc AutoFilter search: findings, workaround, search box only above 25 entries

Not watched any more: we no longer use Collabora (replaced by ONLYOFFICE Docs, P42); thank-you posted on 26 November 2026

- 2026-11-26: maintainer replied on 24 November: confirmed our analysis (the search only filters in the browser; the engine's search is off), the 25-entry threshold is intended, passed to the Calc popup developers, no date.
- 2026-11-26: stopped watching (owner's go) Follow-up: thanked the maintainer and said we moved to another office suite: https://github.com/CollaboraOnline/online/issues/16276#issuecomment-7195109042

### goauthentik/authentik#16049: WebAuthn AAGUID management: our use case (only our app's keys)

- 2026-11-26: nothing new
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### goauthentik/authentik#28187: Expose WebAuthn authenticatorAttachment and transports to policies

- 2026-11-26: nothing new
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### goauthentik/authentik#28188: Per-user concurrent session limit, optionally per device kind

- 2026-11-26: nothing new
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### goauthentik/authentik#14304: Session refresh and idle timeout: our use case

- 2026-11-26: nothing new
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### coollabsio/coolify#12667: Compose service: empty volumes: [] and ports: [] saved as {}, which docker compose rejects

Register: COOLIFY-1.
Next: When a Coolify release carries commit 8dbaecc and we run it: remove our workaround, update its register entry, and say so on the issue (working agreements).

- 2026-11-26: closed as completed by the maintainer with commit 8dbaecc (12:15 UTC); a contributor had offered a fix from a fork at 09:38.
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### frappe/frappe#48437: Legacy ?cmd= calls on any path: hardening note on the open removal

- 2026-11-26: nothing new
- 2026-11-28: the pull request was merged on 27 November 2026 (the removal is for version 17, not for the version we run); our guard FRAPPE-3 stays until we upgrade
- 2026-12-04: nothing new

### shridarpatil/frappe_whatsapp#257: Webhook signature check: support for the open fix

- 2026-11-26: nothing new
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### owncloud/ocis#3832: App registry registration lost after a Drive restart (our editor re-registration)

Register: editor registration (P80).

- 2026-11-26: nothing new
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### ONLYOFFICE/DocumentServer#3954: Sheet view with an empty columnFilter crashes the editor; workbook opens blank

- 2026-11-26: nothing new
- 2026-11-28: 1 new reply, thread open: the maintainers reproduced it and opened their bug 85458; no fix yet, our workaround stays
- 2026-12-03: checked: still open, no new reply since 27 November; we added a comment: a new sheet view on a date-filtered sheet fails the save (issuecomment-7375839337), asked whether it should be its own issue
- 2026-12-03: we posted the cause and our two corrections (issuecomment-7381587666)
- 2026-12-04: the maintainers reproduced the date-filter save fault and opened their bug 85736 (4 December, 14:18 UTC); no release holds a fix yet, our correction (OFFICE-8) stays until one does
- 2026-12-31: maintainer, 11 and 29 December: bugs 85458 (empty column filter) and 85736 (date filter) are fixed for an upcoming version; the time of day in an hour filter is still lost in a saved view, their bug 86747. Our corrections stay until a release holds the fixes

### opencv/opencv_zoo#313: SFace 2021dec: which dataset trained the published weights

Next: SFace was replaced by AuraFace on 29 November 2026 (docs/decisions.md), so the answer no longer decides P95; still watched because OpenCV Zoo's YuNet stays in use.

- 2026-11-26: nothing new (posted the same day)
- 2026-11-28: nothing new
- 2026-12-04: nothing new

### element-hq/sygnal#326: Sygnal image: the built-in health check calls curl, which the image lacks; a Python check as workaround

Register: CHAT-6.
Next: When the image ships a check that works, remove our override (CHAT-6).

- 2026-11-28: nothing new (posted the same day)
- 2026-12-04: nothing new

### goauthentik/authentik#20120: A large expression policy deadlocks the authorization flow too (measured); our workaround: keep expressions small

Register: AUTHENTIK-31.

- 2026-12-04: added to the list (found by the daily search once it worked again); thread open, nothing from the maintainers recorded here

### frappe/frappe#49366: deferred_insert's fallback when Redis is unreachable iterates a single document's keys and inserts nothing, so an Access Log row is silently lost (reproduced on v16.63.1; earlier fix #43514 closed as stale)

- 2026-12-13: posted; the reproduction printed 0 rows on a v16.63.1 test site

### ONLYOFFICE/onlyoffice.github.io#788: Our "Visible cells" spreadsheet plugin (Alt+; selects visible cells; paste and fill into visible rows only), offered to ONLYOFFICE's plugin marketplace; asks upstream about the undocumented multi-area selection and a plugin shortcut API

Next: none from us: on 2026-12-16 the owner chose to leave #788 as it is ("let it go. i dont see the point. take it or leave it its upto them"): no contributor agreement, no publisher name, no further replies; watched only to record whether ONLYOFFICE merges or closes it

- 2026-12-14: opened (owner: "when you succeed, share it on onlyoffice git"); AI assistance disclosed
- 2026-12-15: maintainer review: asks for the CLA, removal of the keyboard part and of "Select visible cells" (internal API), ClearContents() instead of Clear(), and the publisher name
- 2026-12-16: made the three code changes (commit 025476a on the PR branch; description and title updated) and replied: https://github.com/ONLYOFFICE/onlyoffice.github.io/pull/788#issuecomment-7747170815 ; CLA and publisher name left for the account owner. Later the same day the owner decided to leave the marketplace offer as it is (no further changes or replies from us); our installed plugin keeps its keyboard part and took the ClearContents() fix (P272)

### ONLYOFFICE/DocumentServer#4013: Spreadsheet AutoFilter window with the keyboard: Tab reaches the menu, arrows and Enter work there, C clears the column's filter (our plugin does this until upstream has it)

Register: OFFICE-9.
Next: when ONLYOFFICE ships it, drop scripts/filterkeys.js from the Visible cells plugin

- 2026-12-16: posted; no existing request found (searched autofilter, filter keyboard, accessibility)
- 2026-12-31: maintainer, 16 December: feature request 86193 created

### ONLYOFFICE/web-apps#3241: Draft pull request to web-apps AutoFilterDialog.js implementing the keyboard request (not built from source; the same logic tested as our plugin); the CLA is for the account owner to sign

Register: OFFICE-9.

- 2026-12-16: opened as a draft from the fork; CLA assistant check pending

### ONLYOFFICE/DocumentServer#4041: Spreadsheet AutoFilter merges values that differ only by spaces at the start or end (it trims and ignores capitals), while the pivot table keeps them apart; we asked that both agree (our plugin lists such cells to clean until upstream fixes it)

- 2026-12-24: posted; no existing report found
- 2027-01-01: maintainer, 25 December: Excel does the same, expected behaviour, so no change is to come; our Spaces tool stays

### ONLYOFFICE/DocumentServer#4042: Spreadsheet: a column width change refused by sheet protection or by a co-editor's sheet lock gives no message (a protected range does); we asked for a message in both cases

- 2026-12-24: posted; no existing report found
- 2027-01-01: maintainer, 25 December: co-editing case reproduced, their bug 86586; on a protected sheet the border can't be dragged, so that case could not be reproduced

### ONLYOFFICE/DocumentServer#4051: Filtering in a sheet view crashes the editor when the stored view has no entry for the table (for example after renaming the table); two neighbouring crashes; our correction of sdk-all.js named

Register: OFFICE-15, OFFICE-21.
Next: when a release holds the fix, drop the parts of OFFICE-15 and OFFICE-21 in source/20-filters-kept.patch

- 2026-12-29: posted; no existing report found (searched nsvFilter, renamed table, createFilter, namedSheetView); #3954 is similar
- 2026-12-31: no reply yet; we added a comment (issuecomment-8235728278): after a rename the filter window is stuck and the saved view loses its filter; all rename effects are gone in their test build 10.1.0.7, still in 10.0.5.68

### element-hq/element-web#36447: Element 1.12.38: the ring of a call missed before the first click starts with the next call, and goes on after that call is over (our module ends it)

Register: CHAT-8.

- 2026-12-31: posted; no existing report of this cause found (searched incoming call, ringing, ringtone, ring sound, call toast, decline call, AudioContext); near it: #29349, #20832, #30189. When a release mends it, the module's part that ends such a ring goes (CHAT-8)

### element-hq/element-web#36440: Element 1.12.38: the window of an incoming call lies behind a running call, so Decline cannot be clicked; added to another reporter's issue (our module lifts that window)

Register: CHAT-8.

- 2026-12-31: commented; the repair is the open pull request #36441. At the first Element release that holds #36441, aboveTheCall in our module goes (CHAT-8)

### ONLYOFFICE/DocumentServer#4057: A rule of conditional formatting keeps the old cell in its formula when cells move, also in the saved file (OFFICE-28, not repaired by us yet)

Register: OFFICE-28.

- 2026-12-31: posted; seen on 10.0.0

### ONLYOFFICE/DocumentServer#4061: Copying a formula past its fixed row or column puts the $ on the wrong end of an area (OFFICE-34, comes with patch 45; not repaired by us yet)

- 2026-12-31: posted; the same on 10.0.0.1, 10.0.5.68 and 10.1.0.7; Excel 2021 gives the right formulas

### ONLYOFFICE/DocumentServer#4063: A formula typed while another user deletes a row keeps its old references for that user, and sometimes in the saved file (no correction of ours)

- 2026-12-31: posted; seen on 10.0.0 build 169

### ONLYOFFICE/DocumentServer#4068: Deleting the visible rows of a filtered range removes comments and drop-down lists from the hidden rows that stay, and moves a chart below too far up

Register: OFFICE-38.

- 2026-12-31: posted; seen on 10.0.0 build 169 only

### ONLYOFFICE/DocumentServer#4064: A table heading or total label typed while another user's new row or column comes in before the table leaves wrong column names or a missing label in the saved file (our correction OFFICE-36)

Register: OFFICE-36.

- 2026-12-31: posted; seen on 10.0.0 only, 10.0.5.68 and 10.1.0.7 not tried

### ONLYOFFICE/DocumentServer#4054: A row inserted in a filtered sheet view stays hidden for the other user in the same view when the row above it is hidden (our correction OFFICE-22)

Register: OFFICE-22.

- 2026-12-31: posted; no existing report found (searched insert row filter, insert row sheet view, sheet view co-editing, row hidden co-editing)

### ONLYOFFICE/DocumentServer#4056: After deleting rows under a filter, another user's next edit appears in the wrong row, on 10.1.0.7 also in the saved file (our correction OFFICE-26)

Register: OFFICE-26.

- 2026-12-31: posted; seen on 10.0.0, 10.0.5.68 and 10.1.0.7

### ONLYOFFICE/DocumentServer#4065: A conditional formatting rule keeps a range whose rows were all deleted, so the rows that move up are coloured; our undo puts the range back exactly, the fault itself is left as it is until the patch for coloured rules

Register: OFFICE-24.

- 2026-12-31: posted; no existing report found (searched "conditional formatting" in titles, and with delete, rows, range, shift); Excel 2021 tried with the same steps: right

### ONLYOFFICE/DocumentServer#4066: Deleting a cell with "Shift cells left" moves its part of a conditional formatting rule to the column on the left; our undo puts the rule back exactly, the fault itself is left as it is until the patch for coloured rules

Register: OFFICE-24.

- 2026-12-31: posted; no existing report found (searched "conditional formatting" in titles, and with delete, rows, range, shift); Excel 2021 tried with the same steps: right

### ONLYOFFICE/DocumentServer#3822: A second file stays grey when only some of the editor's scripts come from the browser's cache: files that build on a part without naming it. How often on 10.0.0, and which files still lack names with their pull request 3228 (our repair OFFICE-37)

Register: OFFICE-37.

- 2026-12-31: commented; the issue is open
- 2026-12-31: added to it (https://github.com/ONLYOFFICE/DocumentServer/issues/3822#issuecomment-8260166397): two more files, Main.js of the text and the presentation editor; and that our 12 rounds ran without the editor's service worker, with it 2 of 120 openings failed

### ONLYOFFICE/DocumentServer#4067: A formula with a structured reference shows 0 after a column or rows are inserted before the table, also in the saved file (our correction OFFICE-23)

Register: OFFICE-23.

- 2026-12-31: posted; seen on 10.0.0 only, 10.0.5.68 and 10.1.0.7 not tried; #4012 is near, but another fault

### ONLYOFFICE/DocumentServer#4053: Sorting a table whose file spells out headerRowCount="1" moves the header row into the data; a record is lost on reopening (our correction OFFICE-20); gone in their test build 10.1.0.7, still in 10.0.5.68

Register: OFFICE-20.
Next: when a release holds the fix, drop source/30-headings-stay.patch (OFFICE-20)

- 2026-12-31: posted; no existing report found (searched headerRowCount, table sort header, openpyxl table, sort heading)

### ONLYOFFICE/DocumentServer#4069: A table's header cell and its column name go apart, and Excel does not open the saved file (our correction OFFICE-39)

Register: OFFICE-39.

- 2026-12-31: posted; seen on 10.0.0 build 169, newer test builds not tried; Excel 2021 refused each of the saved files in which they differ

### ONLYOFFICE/DocumentServer#4055: Deleting or inserting a table row in a filtered table leaves the wrong rows visible; Reapply hides more (our correction OFFICE-22)

Register: OFFICE-22.

- 2026-12-31: posted; no existing report found (searched delete table row filter, reapply filter hidden rows, filtered table delete row)

### ONLYOFFICE/DocumentServer#4058: Two sheet views of one sheet can get the same name, by a rename or by two people at once, and Excel does not open the saved file (our correction OFFICE-27)

Register: OFFICE-27.

- 2026-12-31: posted; seen on 10.0.0. A duplicated view with a name of 127 characters is in it by the code only

### ONLYOFFICE/DocumentServer#4059: An undo of inserted rows that crosses another user's Shift cells down leaves that user's screen without a record; the saved file is right (our correction OFFICE-24, the locks in patch 40)

Register: OFFICE-24.

- 2026-12-31: posted; seen on 10.0.0, 10.0.5.68 and 10.1.0.7, without a table

### ONLYOFFICE/DocumentServer#4044: Undo after sorting a formatted table does nothing while a second user has the file open: added to another reporter's issue on undo in fast co-editing (no correction of ours)

- 2026-12-31: commented; the issue had no reply from the maintainers yet

### ONLYOFFICE/DocumentServer#4062: A data validation with a relative reference becomes #REF! for all its cells when the row its first cell looks at is deleted (our correction OFFICE-30)

Register: OFFICE-30.

- 2026-12-31: posted; seen on 10.0.5.68 and 10.1.0.7, on 10.0.0.1 wrong in another way; Excel 2021 shows #REF! for the first cell only

### ONLYOFFICE/DocumentServer#4060: OK with everything ticked on a column without a filter leaves an empty columnFilter in a sheet view, and Excel does not open the saved file (our correction OFFICE-27)

Register: OFFICE-27.

- 2026-12-31: posted; seen on 10.0.0, other versions not tried

### ONLYOFFICE/DocumentServer#3815: By another reporter, not our post, watched only: a text document never loads after "Cannot read properties of undefined (reading 'extend')" in TextareaField.js, one of the files we repair (OFFICE-37)

Register: OFFICE-37.

- 2026-12-31: open since 27 September 2026; watched from today

### ONLYOFFICE/web-apps#3228: By another author, not our post, watched only: names the missing parts in five of ONLYOFFICE's files. When a release has it, our copies of those files go (OFFICE-37)

Register: OFFICE-37.

- 2026-12-31: open since 6 October 2026, not merged; tried on a scratch copy in Node: 30 of 300 random orders still fail, 0 with two more files named

### ONLYOFFICE/DocumentServer#4078: Undoing a delete across a filter leaves cells of an array formula blank on the page (not corrected by us)

Register: OFFICE-24.

- 2027-01-01: posted; seen on 10.0.0 build 169; the saved files had the right values in our tests

### ONLYOFFICE/DocumentServer#4072: An array formula with rows that a filter hides is cut when the visible rows are deleted, cleared, merged or filled, and two people then see different numbers (our correction OFFICE-42)

Register: OFFICE-42.

- 2027-01-01: posted; seen on 10.0.0 build 169 with one and two people; Excel 2021 refuses it

### ONLYOFFICE/DocumentServer#4074: Cells cut onto a part of a coloured rule are taken out of it; a rule cut to another sheet keeps its old formula there, and stays on the old sheet too (our correction OFFICE-28; the rule that stays on the old sheet isn't corrected)

Register: OFFICE-28.

- 2027-01-01: posted; seen on 10.0.0 build 169 with one and two people; compared with Excel LTSC 2021

### ONLYOFFICE/DocumentServer#4071: Cells are cut to another sheet, and formulas, names and charts that look at them keep the old sheet's name and show 0 (our correction OFFICE-40)

Register: OFFICE-40.

- 2027-01-01: posted

### ONLYOFFICE/DocumentServer#4076: A line break in a table heading is lost when the workbook is opened (new in 10.0, in their converter); after a save Excel shows #REF! in formulas that name the column (not corrected by us)

- 2027-01-01: posted; seen on 10.0.0 build 169 and in Excel LTSC 2021; the same with our build; #1683 of 2023 is an earlier fault in the same place

### ONLYOFFICE/DocumentServer#4075: A drop-down list whose source is a table column (=Data[Town]) is taken and saved as typed, and Excel can't open the workbook (not corrected by us)

Register: OFFICE-28.

- 2027-01-01: posted; seen on 10.0.0 build 169; Excel LTSC 2021 refuses the file that the editor saved

### ONLYOFFICE/DocumentServer#4073: Who opens a spreadsheet while somebody else edits a cell, a coloured rule, a protected range or the list of views stays locked out of it, although it is free (our correction OFFICE-44)

Register: OFFICE-44.

- 2027-01-01: posted; seen on 10.0.0 build 169 only

### ONLYOFFICE/DocumentServer#4070: A list whose headings are dates or formatted numbers is made a table, and the headings become bare numbers: Jan-26 becomes 46023 (no correction of ours yet)

Register: OFFICE-39.

- 2027-01-01: posted; seen on 10.0.0 build 169 only; Excel 2021 keeps the headings as they are written

### ONLYOFFICE/DocumentServer#4077: A table's own total formula stays #REF! after an undo, and comes back into the cell when the total row is switched off and on (not corrected by us)

Register: OFFICE-24.

- 2027-01-01: posted; seen on 10.0.0 build 169 with one person alone; not opened in Excel; no existing report found
