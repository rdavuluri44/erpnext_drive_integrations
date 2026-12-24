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
| 2026-11-26 | [ONLYOFFICE/DocumentServer#3954](https://github.com/ONLYOFFICE/DocumentServer/issues/3954) | Sheet view with an empty columnFilter crashes the editor; workbook opens blank | P89, P61 | answered | 2026-12-04: the maintainers reproduced the date-filter save fault and opened their bug 85736 (4 December, 14:18 UTC); no release holds a fix yet, our correction (OFFICE-8) stays until one does |
| 2026-11-26 | [opencv/opencv_zoo#313](https://github.com/opencv/opencv_zoo/issues/313#issuecomment-7193191907) | SFace 2021dec: which dataset trained the published weights | P95 | waiting | 2026-12-04: nothing new |
| 2026-11-28 | [element-hq/sygnal#326](https://github.com/element-hq/sygnal/issues/326#issuecomment-7232356852) | Sygnal image: the built-in health check calls curl, which the image lacks; a Python check as workaround | P73 | waiting | 2026-12-04: nothing new |
| 2026-12-02 | [goauthentik/authentik#20120](https://github.com/goauthentik/authentik/issues/20120#issuecomment-7343497975) | A large expression policy deadlocks the authorization flow too (measured); our workaround: keep expressions small | P173 | waiting | 2026-12-04: added to the list (found by the daily search once it worked again); thread open, nothing from the maintainers recorded here |
| 2026-12-13 | [frappe/frappe#49366](https://github.com/frappe/frappe/issues/49366) | deferred_insert's fallback when Redis is unreachable iterates a single document's keys and inserts nothing, so an Access Log row is silently lost (reproduced on v16.63.1; earlier fix #43514 closed as stale) | P232 | waiting | 2026-12-13: posted; the reproduction printed 0 rows on a v16.63.1 test site |
| 2026-12-14 | [ONLYOFFICE/onlyoffice.github.io#788](https://github.com/ONLYOFFICE/onlyoffice.github.io/pull/788) | Our "Visible cells" spreadsheet plugin (Alt+; selects visible cells; paste and fill into visible rows only), offered to ONLYOFFICE's plugin marketplace; asks upstream about the undocumented multi-area selection and a plugin shortcut API | P253, P272 | answered | 2026-12-16: made the three code changes (commit 025476a on the PR branch; description and title updated) and replied: https://github.com/ONLYOFFICE/onlyoffice.github.io/pull/788#issuecomment-7747170815 ; CLA and publisher name left for the account owner. Later the same day the owner decided to leave the marketplace offer as it is (no further changes or replies from us); our installed plugin keeps its keyboard part and took the ClearContents() fix (P272) |
| 2026-12-16 | [ONLYOFFICE/DocumentServer#4013](https://github.com/ONLYOFFICE/DocumentServer/issues/4013) | Spreadsheet AutoFilter window with the keyboard: Tab reaches the menu, arrows and Enter work there, C clears the column's filter (our plugin does this until upstream has it) | P272 | waiting | 2026-12-16: posted; no existing request found (searched autofilter, filter keyboard, accessibility) |
| 2026-12-16 | [ONLYOFFICE/web-apps#3241](https://github.com/ONLYOFFICE/web-apps/pull/3241) | Draft pull request to web-apps AutoFilterDialog.js implementing the keyboard request (not built from source; the same logic tested as our plugin); the CLA is for the account owner to sign | P272 | waiting | 2026-12-16: opened as a draft from the fork; CLA assistant check pending |
| 2026-12-24 | [ONLYOFFICE/DocumentServer#4041](https://github.com/ONLYOFFICE/DocumentServer/issues/4041) | Spreadsheet AutoFilter merges values that differ only by spaces at the start or end (it trims and ignores capitals), while the pivot table keeps them apart; we asked that both agree (our plugin lists such cells to clean until upstream fixes it) | P275 | waiting | 2026-12-24: posted; no existing report found |
| 2026-12-24 | [ONLYOFFICE/DocumentServer#4042](https://github.com/ONLYOFFICE/DocumentServer/issues/4042) | Spreadsheet: a column width change refused by sheet protection or by a co-editor's sheet lock gives no message (a protected range does); we asked for a message in both cases | P275 | waiting | 2026-12-24: posted; no existing report found |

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

### ONLYOFFICE/web-apps#3241: Draft pull request to web-apps AutoFilterDialog.js implementing the keyboard request (not built from source; the same logic tested as our plugin); the CLA is for the account owner to sign

Register: OFFICE-9.

- 2026-12-16: opened as a draft from the fork; CLA assistant check pending

### ONLYOFFICE/DocumentServer#4041: Spreadsheet AutoFilter merges values that differ only by spaces at the start or end (it trims and ignores capitals), while the pivot table keeps them apart; we asked that both agree (our plugin lists such cells to clean until upstream fixes it)

- 2026-12-24: posted; no existing report found

### ONLYOFFICE/DocumentServer#4042: Spreadsheet: a column width change refused by sheet protection or by a co-editor's sheet lock gives no message (a protected range does); we asked for a message in both cases

- 2026-12-24: posted; no existing report found
