# ERP: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 2 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# ERP: P items

ERPNext and Frappe with HRMS, India Compliance, onboarding, field operations, banking and payroll apps, the correspondence register, the AI assistant, WhatsApp and eKYC.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P03 — Employee eKYC India

**App:** erp · **Also touches:** none · **State:** blocked

**Status:** official source staged; app not installed in production. No Digio account is ready.

Confirm compatibility with the running Frappe/ERP versions, install and configure eKYC India, establish the provider account/credentials and any required commercial approval, then verify the employee identity workflow and access controls. Do not describe staged source as an installed or usable integration.

### P05 — Live GSTIN lookup and form prefill

**App:** erp · **Also touches:** none · **State:** blocked

**Status:** lookup/prefill code exists and calls India Compliance; end-to-end acceptance is incomplete.

- GST API use is enabled, but the configured API secret is absent in the final audit.
- Configure the India Compliance account/API secret and required credits/usage approval.
- Verify successful and invalid GSTIN cases, legal/trade name and address mapping, PAN extraction, error/fallback behavior and lookup limits on an actual vendor form.
- Existing GSTIN format/check-digit validation is not a completed live-lookup acceptance test.

### P06 — PAN verification and automatic constitution deduction

**App:** erp · **Also touches:** none · **State:** open

**Status:** partly implemented, partly outstanding.

Existing checks cover PAN syntax, GSTIN/PAN consistency, and whether the PAN type character matches the selected constitution. Still due:

- Deduce/prefill constitution from the PAN type character, with handling for ambiguous categories and controlled correction.
- Choose/configure an authorized live PAN verification mechanism and test valid/invalid cases.
- Keep local format/type checks visibly distinct from verified identity/status.

### P21 — Client/project correspondence register and DMS integration

**App:** erp · **Also touches:** dms · **State:** open

**Amended (owner, 4 December 2026; next release, step 6):** "all paper communication into the system".
1. Outgoing: every letter or document leaving the company is drafted in the system, goes through submit, verify,
   approve (verify and approve on the phone, P172, P183), is signed with the **company digital signature
   certificate** and sent by the system. Physical documents are no longer sent.
2. Incoming: replies and other paper are scanned, processed by Paperless and pinned to the letter, party and
   transaction.
3. In and out are tracked party by party (bankers, vendors, clients and everyone else).
4. Formal letters that protect our rights are attached in full; routine ones go as a link (owner).
5. A physical original is sent only where law or the recipient requires it, as a recorded exception (owner).
6. Letters are a third channel in the vendor history (P185) and the view by contact (P186).
7. Drafts print marked "Not valid"; only the system issues number, signature and check code (agent proposal, owner
   "go").
**Open:** certificate type for signing by the system and where its key is kept, to be confirmed with the provider
and the lawyer (P21).

**Status:** Paperless product selection/deployment is complete; the ERP correspondence register and its integration remain planned. No correspondence DocType was found in the read-only schema audit.

Agree client/project, incoming/outgoing direction, reference/date/subject, responsible employee, response deadline/status, reply chains, transaction/DMS links and physical-original location fields, numbering, workflow and roles. Coordinate with P20, preserve privacy and test an incoming letter/outgoing reply and outstanding-response pilot. Existing vendor response forms and OCR search are not a completed correspondence register. See [register scope](../roadmap.md#7-clientproject-correspondence-register).

### P22 — Permission-controlled ERP AI assistant and business automation (Activepieces)

**App:** erp · **Also touches:** raven, mail, drive, dms, general · **State:** open

**Status:** planned read-only-first evaluation/development; no model, provider data sharing, public tool endpoint or write authority is selected/enabled.

Agree pilot project reports, approvals and attendance summaries; evaluate installed native Frappe tool interfaces; enforce caller-bound native roles/document/field access and a server-side tool allowlist. Require source links, audit/revocation and untrusted-content protections. No shared Administrator, unrestricted database/SQL/shell or arbitrary RPC access. Decide provider/data/cost policy before sending business data. Drafts and consequential writes are later separately controlled phases; DMS/Drive retrieval depends on validated connectors. See [assistant scope](../roadmap.md#8-permission-controlled-erp-ai-assistant).

**Scope added (owner, 22 November 2026): business automation and notifications.**
- **Tool: Activepieces** (owner's preference over n8n): MIT-licensed core (a paid enterprise folder aside), visual
  workflows with AI steps; n8n was set aside because its Sustainable Use License is not open source and restricts
  offering it to other organisations (future tenants). Single sign-on is paid in both, so the Activepieces admin screen
  sits behind the authentik gateway instead.
- **Changed by the owner, 27 November 2026:** Raven is removed (P108); messages inside the company go through our
  own notification service (in the app, mail, WhatsApp, SMS) instead of Raven, and later Matrix chat (P73). The
  vendor part below stays.
- **Channels (owner decision, 22 November; superseded inside the company):** Raven inside the company, WhatsApp for outside vendors. Activepieces can post to
  Raven through Raven's incoming webhook / REST API (generic HTTP step) and to WhatsApp through the WhatsApp Business
  Cloud API; WhatsApp needs the Meta business number (P04's blocker), approved templates for messages vendors did not
  start, and has per-conversation charges. One sender per event, so vendors never get duplicates (Activepieces or the
  ERP's own WhatsApp connector from P04, chosen per event).
- **Step 1, no new tool:** ERP-native notifications for events inside the ERP: Raven document notifications (for
  example a Purchase Order submitted, posted to a channel with the document linked) and ERPNext Notifications (for
  example a Payment Entry to a vendor: mail now, WhatsApp once P04 is live). Through the test site first.
- **Step 2, pilot Activepieces on the test site** for work that crosses systems or runs on a schedule: supplier
  invoices from mail read by AI, filed in the DMS and drafted in the ERP; weekly overdue-payment summaries; GSTIN checks
  when a vendor is created; Drive folder processing; routing monitoring alerts (P72) to Raven or the phone; human
  approval steps.
- **Rules:** workflows exported to git and promoted test to production like every other change; credentials in the
  secrets manager (P71) and never in workflow exports; AI steps only under the provider and data policy decided in this
  item (business data must not go to an AI provider before that); test-site messages follow the demo safeguards
  (allow list and test marker); every workflow names an owner and has a way to switch it off.

### P24 — Field attendance pilot and correction acceptance

**App:** erp · **Also touches:** none · **State:** open

**Status:** retained field source is packaged; real-worker acceptance remains.
Exercise device/location/geofence behavior, submitted and returned corrections,
void/cancel rules, supervisor roles and payroll/report effects using test workers.
HR's cancel of a wrong approved day is agreed (owner, 22 December 2026, #225) and built on the server
(`attendance_day_cancel`, with HR's list of approved days by date and the worker's read of the one cancelled day,
owner, 23 December 2026) and in the app (**Approved days** under People in HR, and the worker's notice); the Desk button
follows. An older app keeps working, but only the new one shows the state Cancelled and opens the worker's day, so every phone
has it before the pilot. It is part of the acceptance: one day on
the phone, one from the Desk, then a trial salary slip.

### P26 — Banking and payroll provider sandbox acceptance

**App:** erp · **Also touches:** none · **State:** blocked

**Status:** upstream integration apps are pinned and installed; provider sandbox
end-to-end acceptance is pending. Configure approved sandbox accounts privately,
test permissions, callbacks/signatures, reconciliation, retries/idempotency and
payroll effects. Do not initiate live transfers, payroll payments or provider
account changes as part of rebuild acceptance.

### P28 — Dual approval for ERP super-administrator access

**App:** erp · **Also touches:** general · **State:** open

**Status:** planned assessment/design; owner deferred the choice of approval
model until implementation. No authentication or privilege changes authorized
by this planning entry.

Investigate passkey-based independent approval by two named people before ERP
super-administrator access or sensitive modifications. Decide whether approval
is required once for a short-lived privileged session, whether both people must
remain signed in, or whether selected actions require individual approval.
Two open sessions or two authenticators on one identity do not establish
independent two-person approval.

At implementation, agree eligible requesters/approvers, self-approval prevention,
request binding, reason/audit records, session duration, expiry/revocation,
recovery/emergency access and concurrent-request handling. Assess direct
Administrator login, API tokens, impersonation and existing sessions, plus the
separate authority of Coolify/SSH/database administrators. Do not claim an
ERP-only gate controls infrastructure administrators. Preserve ordinary named
user access and validate bypass/denial/recovery cases on the permanent test
site before any production promotion. Final scope and design require the
owner's decision at that time.

### P31 — Keyboard-first navigation to nested ERP/Frappe menus

**App:** erp · **Also touches:** portal · **State:** open

**Status:** planned usability work. Owner reports mouse navigation through two
menu levels is slow; provide direct keyboard access to nested destinations.

Audit installed Frappe v16 Awesomebar/Global Search shortcuts and the retained
portal/Desk adapters first. Prefer native permission-filtered navigation search
rather than duplicating a global command engine. Current upstream documentation
distinguishes Ctrl/Cmd+K (Awesomebar menus/actions) from Ctrl/Cmd+G (Global Search);
verify actual installed behavior before choosing bindings.

Provide discoverable shortcut hints, keyboard access to module dropdown and
second-level items (arrows, Enter, Escape and correct focus return), and direct
searchable destinations with their module/path labels. Assess optional user
favorites/recent destinations and configurable direct shortcuts for frequent
screens during design. Exact key assignments remain to be agreed after checking
browser, OS, native Frappe and editor conflicts.

Respect effective user permissions; navigation shortcuts never grant additional
access. Preserve text-entry shortcuts, form edits and unsaved work, and ensure
portal iframe focus/app switching does not swallow keys or invoke commands in
an inactive app. Validate ERP, other native Desk apps, Windows/macOS browsers,
logout/session expiry and keyboard accessibility on permanent test before
production promotion. This improves navigation effort; backend/network latency
and P01's idle freeze remain separate issues.
References: https://docs.frappe.io/framework/keyboard-shortcuts and
https://frappe.io/blog/product-updates/product-updates-for-may-2026

#### P31 extension — Transaction-code navigation

Evaluate an SAP-like transaction-code entry window as an alternative/complement
to keyboard shortcuts and native Awesomebar search. A user types a memorable
code and optional validated record/field argument to navigate directly to an
allowed list, new form, existing document, report, section or field.
Illustrative syntax only (not selected bindings): PO = Purchase Order list;
PO.NEW = unsaved Purchase Order form; PO <record> = existing permitted order;
PO <record> supplier = reveal its section and focus the permitted Supplier field.

Use a versioned, modular allowlisted registry of codes/aliases and native Frappe
routing/new-document APIs. No arbitrary JavaScript, SQL, Python or RPC execution
from the command window. Provide autocomplete, descriptive destination/path
labels, discoverable code hints and clear unknown/ambiguous-code errors. Decide
shared versus personal aliases and registry editing rights during design.

Enforce native create/read/report permissions and document/field restrictions;
never reveal inaccessible record titles or hidden fields through suggestions.
Field targeting needs a loaded form and a selected document or new-form context;
handle collapsed tabs/sections, read-only fields and child tables explicitly.
Navigation must not save, submit, approve, cancel or delete automatically.
Preserve unsaved-change prompts and portal iframe focus. Compare usability with
native Awesomebar before choosing the minimum custom implementation. Keep exact
codes, activation keys and command grammar undecided until the test pilot.
References: https://docs.frappe.io/framework/user/en/api/js-utils and
https://docs.frappe.io/framework/user/en/api/dialog

### P32 — Native-module integration and reversible add-on navigation

**App:** erp · **Also touches:** none · **State:** open

**Status:** planned architecture/navigation policy and Onboarding refactor.
Prefer Frappe add-ons that extend native forms/modules without a standalone
portal/apps-screen icon, wherever functionally appropriate. Installed package
registration/dependencies remain distinct from user-facing launcher visibility.
Do not assume every marketplace app can safely adopt this without review.

First application: retain Onboarding inside erpnext_drive_integrations but
remove its standalone launcher from the portal, apps screen and equivalent
navigation. Integrate its relevant links/forms/actions into CRM and HR as
requested. Inventory all existing onboarding/vendor/KYC/response/schedule pages
and agree the destination of each; flag procurement-specific or cross-functional
items for placement decisions rather than silently dropping them. Preserve
existing URLs or compatible redirects, records, permissions, APIs and guest
response links. Coordinate permission-filtered menu/Tcode discovery with P31.

Source audit found explicit Onboarding add_to_apps_screen hooks plus custom
access/boot handling, so removing one visible icon alone is insufficient.
Use supported native workspaces/sidebar/form hooks and addon-owned idempotent
migrations rather than editing upstream ERP/HR files. Future installations,
upgrades and migrations must preserve the selected integrated presentation.

Provide an ownership/change ledger for added menu rows, field/property changes,
fixtures and other configuration. On feature removal, detach only owned entries,
restore prior values only if they still match the addon's applied value, and
report later user/third-party edits for review instead of overwriting them.
Preserve shared links, unrelated customizations and business records. Test
install/repeat-migrate/upgrade/disable/re-enable/remove cycles and rollback.

Non-destructive removal requires a supported feature-disable/detach operation
and documented data retention/export/dependency handling. Native bench
uninstall can delete app-owned DocTypes and records: do not represent it as
safe data-preserving removal or run it as the default cleanup path. Full package
uninstall needs a separately tested preservation/migration plan; disabling
Onboarding must not uninstall the consolidated app's other features. Returning
the navigation/configuration to its previous state must not undo legitimate
business transactions or later independent changes. Validate on permanent test
before promoting the same revision to production.
Reference: https://docs.frappe.io/framework/user/en/python-api/hooks

### P93 — "Request response" button missing on Job Offer

**App:** erp · **Also touches:** general · **State:** in progress

**Why (found 26 November 2026, P89):** `onboarding/hooks.py` loads the "Request response" script on Job Offer from
`client/request_response.js`, which does not exist; Purchase Order uses the real path
`onboarding/client/request_response.js`. Frappe skips a missing file without an error, so the Job Offer button
probably never loads. The script itself already handles Job Offer.

**What (owner go 26 November 2026):** point Job Offer at the real file; add a unit test that fails when any
`doctype_js`, `doctype_list_js` or include hook names a file that does not exist; update the register (HRMS-4).

**Release:** ERP app change: branch, rebuild, test site, owner's browser check (open a Job Offer, the button is
there and opens the request), merge, production. Waits for a free test-site slot (the owner decides when).

**Acceptance:** the button shows on Job Offer on test and production; the new test fails on a wrong path.

**Related:** P89 (register entry HRMS-4).

**Number (26 November 2026):** opened as P90 in this session, but another session had already
recorded P90 (Traefik) on `main`; renumbered P93. Public PR #89, its branch `p90/job-offer-button` and its first
commit still carry the old number.

**Progress (26 November 2026):** public PR #89 (`p90/job-offer-button`), CI passed; the new test fails on the old path.
Waiting for a test-site slot (test ERP runs #77, used by the P74 phone test; owner decides).

**Progress (27 November 2026): second fix merged, not deployed.** The owner's browser check on test found the
button still missing: the script asked `rule_status` (GET only) with `frappe.xcall`, which sends POST, so Frappe
answered "Not permitted" on Job Offer and Purchase Order. Public PR #123 asks with GET and adds
`tests/test_js_call_methods.py`; tested on test at `b5f9c5d`, the owner saw the button on a Job Offer; merged at
`086552f` (owner's go). **Merged, not deployed:** goes to production with the prepared ERP release (image rebuilt
from main first).

### P95 — Face recognition for field team attendance

**App:** erp · **Also touches:** mobile, signin, test-site · **State:** in progress

**Why (owner, 26 November 2026):** field workers often have no phone or app account of their own. The supervisor
should mark the team's attendance just by photographing each person: no selecting the employee first; the app
recognises the face, clears that person's attendance and the supervisor moves on to the next one. Self check-in by
people with the app uses the fingerprint instead (P82), so this item covers only team attendance.

**What (owner decisions, 26 November 2026):**
- **No team faces on the supervisor's phone.** Face data lives on our server only. **Superseded on 30 November 2026 (P135):** the face numbers are also kept, encrypted, on attested field attendance phones, because most sites have no signal.
- **Bulk onboarding:** HR (or the project manager) enrols each field worker with one good phone, checked against the
  worker's ID: several angles (front, left, right, up, down) on video. True 3D needs a depth sensor, which only
  iPhones have; on Android it is several 2D views. The server keeps encrypted face templates (numbers), not the
  photos (agent recommendation; a model change then needs re-enrolment).
- **Liveness on the phone, matching on the server:** on the supervisor's phone, offline and free, MediaPipe Face
  Landmarker follows the head turn and a blink (its 3D is estimated from the picture, not measured) and a photo and
  screen check (Silent-Face) catches paper and screens on the spot; the phone holds no one's face data. The server
  matches each capture with SFace against the workers rostered on that site and shift only (more accurate than the
  whole company) and re-checks the uploaded frames in case a tampered app fakes the liveness result.
- **Uncertain matches:** with connection, the supervisor picks from the 2–3 closest names on the spot, marked for
  the project manager. **Offline:** the app saves each capture encrypted with GPS and the phone's time and shows
  "queued"; the server recognises it when the phone is back online; uncertain or unmatched captures go to the
  project manager, who clears the offline queue. The existing approval of all attendance by the site's approvers
  (decision of 22 November) stays.
- **Consent:** an agreement is shown and accepted at onboarding: a separate tick box, in a language the worker can
  read, with withdrawal possible. Workers who refuse or withdraw keep an attendance path without a face (the
  supervisor marks them and the project manager approves). Face data is deleted when a worker leaves.
- **Legal:** development goes ahead; a lawyer's opinion under India's DPDP Act (consent, or the employment
  "legitimate use" of section 7; notice; retention; protection) is obtained **before launch**. Build so the face
  store can be moved or switched off if the opinion asks for it. Until launch, test only with synthetic data or
  staff who have signed consent.

**Before adoption (working agreements):** check licence, maintenance and security history of MediaPipe
(reported Apache-2.0), SFace (OpenCV Zoo, reported Apache-2.0) and Silent-Face-Anti-Spoofing (reported Apache-2.0,
not updated for a few years). The best-known free face models (InsightFace) are for non-commercial use only and are
not used. Record the results in the decision log.

**First step:** the licence and maintenance checks above, then a trial on test with synthetic faces: enrolment,
liveness on two phone models, server matching against a small roster, online pick and offline queue.

**Related:** P24 (field attendance pilot), P50 (the app, offline captures), P82 (onboarding, biometric sign-in,
self check-in without a selfie), P96 (SOPs: bulk onboarding, consent, leavers, offline queue).

**Owner, 26 November 2026 (evening):** build now; do not wait for the lawyer's opinion. **Late evening:** the legal
opinion is needed **before the app is connected to production** (that is the gate, not the development).

**SFace (owner, 26 November 2026, late evening):** build on SFace now and ask OpenCV about its training data. Asked
by adding to the existing upstream issue (opencv/opencv_zoo#313, comment https://github.com/opencv/opencv_zoo/issues/313#issuecomment-7193191907; four open issues ask the same, a
maintainer has only answered that the Apache-2.0 licence should be enough). The residual risk is decided before
production, with the legal opinion.

**Adoption check (26 November 2026, agent research, primary sources):**

| Tool | Verdict | Code / weights licence | Version | Note |
|---|---|---|---|---|
| MediaPipe Face Landmarker (Android Tasks) | adopt | Apache-2.0 / Apache-2.0 | tasks-vision 1.2.3 (11 Nov 2026) | blink and head pose for liveness; no advisories |
| Expo wrapper for it | reject | MIT | 1.4.0 | one-person project for an old camera library; write our own Kotlin plugin |
| OpenCV Zoo SFace (fp32) | adopt with caution | Apache-2.0 / Apache-2.0 | model 2021dec | **training data unverified** (paper used research-only datasets); owner decision |
| OpenCV Zoo YuNet face detector | adopt | MIT / MIT | 2023mar | |
| Silent-Face anti-spoofing | adopt with caution | Apache-2.0 | last commit 2020 | unmaintained; one signal only, the head turn and blink are primary |
| UniFace (packages those weights) | adopt with caution | MIT; weights from Silent-Face | 4.3.0 | maintained packaging |
| opencv-python-headless | adopt | Apache-2.0 (+ FFmpeg LGPL-2.1) | 5.1.0, wheel build 95 (17 Nov 2026) | no open advisories |
| onnxruntime | adopt if needed | MIT | 1.32.0 | not needed on the server (OpenCV runs the models); source repo not reachable on the check date |
| InsightFace models | reject | MIT code / **non-commercial** weights | | |

**Progress (26 November 2026):** public PR #94 (`p95/face-attendance-server`): matching rules, encrypted templates
(readable by no role, no history, permanent deletion), consent records, enrol / identify / withdraw, leaver hooks, the
model slot (off); 21 new tests, CI passed. Not yet: the face model (waits for the SFace decision), capture screen and
PM queue, phone liveness (needs a phone), a test-site migrate (needs a slot).

**Face engine (owner's go, 26 November 2026, late evening):** public PR on branch `p95/sface-engine`.
- YuNet and SFace fp32 from OpenCV Zoo at commit `48b10fa`, fetched into the ERP add-on image with a SHA-256 check
  per file (`deployment/face-models.json`, `tools/fetch_face_models.py`, register BUILD-11), run by the OpenCV
  already in the image (version 5.0.0, wheel build 93; OSV: no advisories, also numpy 2.5.4).
- The engine is off until a site names it in site config. The daily watch follows the model pin. The open-source
  list moves OpenCV and OpenCV Zoo to "adopted".
- Engine test here, on OpenCV's sample photos with the image's exact OpenCV version:
  - the same face mirrored, smaller or darker scored 0.93 to 0.97;
  - a different person scored 0.18 (threshold 0.363);
  - a blank photo and a photo with two faces were refused;
  - identification picked the right worker.
- Found: OpenCV 5 ignores `setInputSize` after the detector is made, so the engine makes one per photo size.
  Detection confidence is 0.8, because 0.9 refused a smaller copy of a clear face.
- Not done:
  - an ERP image build with the models (next release build);
  - a trial on the test site with synthetic or consenting faces (needs a test-site slot, owner);
  - tuning on real field photos.

**Capture without choosing the worker, and the project manager's queue (owner's go, 26 November 2026, night):**
public PR #101 (`p95/pm-queue`).
- `face_capture`: a team photograph without a chosen worker is validated once on arrival (place, time, photograph).
  A confident match is recorded and submitted at once in the supervisor's name; everything else waits as "Needs
  review" (uncertain, nobody recognised, no clear face, recognition off, or a rule that needs a person such as a
  machine allocation).
- The project manager's "Face queue" tab on the field team page: pick the worker or reject with a reason. Only
  another approver of the site decides; the chosen worker must be on the capturing supervisor's team.
- Photographs are private; the queue's copy is deleted once recorded; a rejected capture keeps its photograph for 30
  days (confirmed by the owner, 26 November 2026).
- It works with recognition off: every such capture then waits for the project manager.
- Tests: 12 new offline tests; 57 with the HR and face suites pass; CI passed.
- **Live run on the test site (26 November 2026, owner's go, option A; receipt `test-erp-main-4412593-20261126`):**
  `main` `4412593` (with #77, #100, #101, #105) deployed to the test ERP and migrated (the three new DocTypes exist).
  - Image: 67 suites / 531 tests; face engine on sample photographs 8/8.
  - Live: field attendance 79/79 and #77's checks 12/12.
  - Face queue 22/22 and the real face engine end to end 9/9 (enrolled worker recognised at 0.96 and recorded at
    once; a stranger and a blank photograph wait for the project manager). Both ran with the fix of PR #109
    loaded for the check.
  - Found: a queued photograph kept one File record after the capture was recorded (Frappe keeps two per photo
    field), and the live checks used shift times HRMS refuses. Both fixed in public PR #109, merged at `73b6da4`
    and deployed to the test ERP the same night (receipt `test-erp-main-73b6da4-20261126`): face queue 22/22 and
    the real face engine 9/9 against the deployed code.
  - Also found earlier in this slot: the build context lacked the model files (fixed in #105, merged).
- Not built: the mobile app's capture screen and the liveness check on the phone.

**Off switch (owner's go, 27 November 2026; public PR #121, `9c0d183`):**
- Found by the other session: releasing main for P93 and #77 would also ship a working face-photo intake
  (`face_capture` stored photographs for manual review even without face settings) before the legal opinion.
- Every face function that takes in or uses a face refuses unless the site config has `custom_hr_face` ->
  `enabled: true`. Withdrawal, deletion for leavers and the photo clean-up always work. Production has no
  `custom_hr_face`, so it is off; the test site has `{"enabled": true}` with no engine, as it behaved before.
- On the test ERP since 26 November 20:17 UTC (receipt `p95-test-erp-face-switch-9c0d183`): 69 suites in the image,
  face queue live 29/29 (7 new switched-off checks: nothing stored, withdrawal works), field attendance 79/79.
- **Next:** owner merges #121; one ERP release from main (P93, #77, P95 present but off) at a quiet moment, after the
  owner's P93 browser check on the test ERP. **Switching P95 on in production waits for the legal opinion and the
  owner's decision.**

**Owner decisions, 27 November 2026 (Part D of the native app's request on public PR #114):**
- **Who may enrol:** also the supervisor and the engineer, besides HR and the project manager. Built as: the worker's
  responsible supervisor, or the engineer assigned to that supervisor at that site; another team's supervisor or
  engineer is refused; withdrawal follows the same rule.
- **Consent text:** English by default; the worker may choose to read a translation in the language of their choice;
  the language read is recorded (agreement draft 2). **If a translation and the English differ, the English version
  governs** (owner, 27 November 2026; in #131 at `777a5fd`, documentation only). **Ticking "I agree" also confirms
  that the person enrolling the worker explained the terms in a language they understand** (owner, 27 November; the
  owner chose "whoever enrols" over "HR only", so the Part D decision stands; `0cf7865`, documentation only). For
  the lawyer: whether this acknowledgement, with the record of who enrolled and the language, is enough when the
  worker cannot read the text.
- **Public PR #131** (`p95/enrol-by-team`, tested at `5ae5cd0`, head `0cf7865` adds only the English-governs and
  explained-in-your-language text in `docs/`, CI passed, ready for the owner). On the test ERP since
  09:27 UTC (receipt `p95-test-erp-enrol-by-team-5ae5cd0`): 71 suites in the image; face queue live 36/36 (7 new);
  field attendance 79/79. Not covered: a phone (the enrolment and agreement screens are not built).
- **Merged, not deployed:** #131 merged at `de1feaf` (10:28 UTC, 27 November; head `0cf7865`, tested image
  `5ae5cd0`, later commits `docs/` only). Joins the next ERP release from main (P95 stays off in production).

**Status:** in progress.

**#185 (the colleague's AuraFace engine, 30 November 2026): accepted by the owner, with a recorded exception.**
- **Owner:** "my colleague added some PRs. clear them so he doesn't wait for me ... any conflict, discuss with me";
  after the review and the licence test, "go" to: record the exception, merge #185, the agent's four fixes, the
  blink-or-turn check as P125, a draft quote request to InsightFace.
- **Review (independent reviewer, read only):** careful code (access, names, photos not stored, off unless a site
  switches it on); blocking was the licence evidence and three "Choosing a tool" musts.
- **Licence test (test server, 30 November 2026):** InsightFace's own `glintr100.onnx` (official antelopev2 pack,
  GitHub release v0.7) and AuraFace's, compared layer by layer in network order: same architecture, unrelated learned
  filters (103 filters of 4096 values or more: cosine median 0.000, maximum 0.016; a fine-tune keeps far more).
  AuraFace is not derived from InsightFace's non-commercial model. Files deleted afterwards.
- **Exception accepted by the owner** (Choosing a tool, "Actively maintained"): AuraFace v1 unchanged since August
  2024; the MiniFASNet ONNX files kept by one person; Silent-Face inactive since October 2023. No maintained free
  alternative was found (SFace has an open weights-licence question and recognised worse in the trial; LibreFaceRec
  is AuraFace's weights; InsightFace's models need a paid licence, price on request). Conditions: **review before
  face attendance is switched on for real on production, or by 28 February 2027, whichever is first**; the pins stay
  fixed by checksum and watched; P125 adds a liveness step that does not rely on MiniFASNet.
- **On the test site before the merge:** test ERP `1b29967` (combination with #185 applied): 92 suites; face queue
  live checks 37/37 and custom_hr 94/94 (rolled back); the engine loads with the pinned models and refuses a blank
  photo; `hr_may_capture` and `test_crowd` off.
- **Agent's follow-ups (owner: "Me"):** a failed live reading at enrolment must not count as live; the test-only
  switches refused in code on production; the engine's error log kept (`defer_insert`); `/face-trial` only where face
  attendance is on. Smaller, later: a rate limit on identification and enrolment, an HR override for genuine
  look-alikes, the live thresholds' floor.
- **Quote request to InsightFace:** drafted for the owner to send (`docs/drafts/insightface-quote-request.md`).

### P125 — A live-person step in the app before a face is sent (blink or turn on request)

**App:** mobile · **Also touches:** erp · **State:** open

**Why (owner, 30 November 2026, "go"):** the server's check for a printed photo or a screen (MiniFASNet) is not
maintained upstream (P95's recorded exception). A random small action the person does in front of the camera cannot be
done by a photograph or a recording made earlier, and does not rely on that model.

**What:**
- **App (the colleague):** at a face check-in and at enrolment, the app asks for one or two random actions (blink;
  turn the head left or right) and confirms them live with Google MediaPipe's face landmarks (Apache-2.0, maintained,
  on the phone; nothing extra leaves the phone), then takes the photograph within the same few seconds. It sends the
  photograph with the challenge it asked and that it was passed.
- **Server (the agent):** a site setting makes the step required; a face check-in or enrolment from a site that
  requires it is refused without a passed step; the record keeps that the step was passed (not the video). The
  server's own check stays as a second line.
- **Records:** decision log, register (MediaPipe on the phone), the open-source list, SOP for a person who cannot do
  the action (an injury): the supervisor records attendance by hand, as today.

**How it is tested:** on the test site with a made-up account: a printed photo and a phone screen fail the step; a
real person passes; a check-in without the step is refused where required and accepted where not.

**Depends on:** P95 (#185), P50 (the native app's camera screens).

**Owner, 30 November 2026: yes to the developer's eight server requests for the app's attendance and face screens**
(posted on public #193; the owner answered them 1 to 8 in this order, all yes or ok):
1. a rejection is final: `review` and `review_many` get a final Reject beside Return, with a reason; the person who
   recorded the entry is told the day does not count; "send back to correct" becomes a site setting, off;
2. own check-in: whether it needs approval stays a site setting; a rejection there is final too (replaces
   `self_correct` for rejected entries; Returned stays correctable);
3. no separate engineer check: Pending Verification becomes a site setting, off;
4. `bootstrap`'s `sites[]` carry `shift_now`, as `check_in_sites[]` do;
5. `save_capture` carries how the worker was chosen (matched, picked from the offered, chosen by hand) and the score,
   shown to the project manager;
6. a second registration of an existing person is confirmed by the project manager or the HR manager before use;
   that day's attendance goes to the project manager, marked;
7. `bootstrap` says per site whether face attendance is on;
8. the consent agreement's current version and text per language from the server.
Built in public draft #197 (`p122/app-screens`, a3e5474, on #193); the app's screens are the developer's.
- **Owner, 30 November 2026, "all 4 are ok for me"** to the helper's choices: (1) a second registration is confirmed
  by the site's project manager or the HR Manager role, never by the person who registered it or the worker; (2)
  enrolling again after a face model change is not a second registration; (3) every entry made while the new
  registration waits is marked and goes to the project manager; (4) how a wrong rejection is put right stays open
  in the SOP for now (no reopen path built).

**Owner, 30 November 2026 (to acts-d1, recorded here at its request):** "30": up to 30 workers under one supervisor
and up to 30 people enrolled in one go. acts-d1's suggestion on public #193 from that: face capture and
identification limited to 120 an hour per person (not 60), enrolment to 40 an hour (not 20), and the app backing off
on a 429 answer. To be applied with the next change to #193 (not started; the owner's "done" first).

### P103 — Request ID on every app action, and "what happened to my request"

**App:** erp · **Also touches:** mobile · **State:** open

**Why (owner, 27 November 2026: "go" on Part B of the native app's request on public PR #114):** the native app's
data-flow tracker (P50, Phase 0) can follow a save only as far as the gateway. Nothing on the server returns or stores a
request or correlation ID (checked 27 November: no such header; `request_id` exists only as the attendance retry key on
Field Attendance Entry). A failed save cannot be pinned to one point without someone reading server logs.

**What:**
1. The app sends one request ID with every save; the server returns it in the answer and writes it on the record
   created (reuse the existing unique client ID fields: `request_id`/`capture_id` on Field Attendance Entry,
   `client_id` on Drive Photo, `capture_id` on Field Face Capture).
2. The same ID on the calls that have none today and are repeat-safe only by the record's state: `self_check_out`,
   `submit`, `review_many`, `verify`, `apply_workflow` (B4 of the request).
3. A read-only function "what happened to my request ID": for the signed-in person's own IDs only, it answers the
   record, its state and which notices were made; never other people's values.

**Acceptance (test site):** every app save carries an ID that is returned and found on the record; the lookup answers
for one's own IDs and refuses others'; repeating a call with the same ID returns the first result.

**Progress (28 November 2026):** built for the attendance calls in public draft PR #161 and on the test site since
28 November (combined test branch, receipt `p108-p104-p103-test-erp-e1afcdf`): request IDs on `submit`,
`self_check_out`, `verify`, `review`, `review_many`; `request_status`; and, added by the owner on 28 November, the
check of the revision the person saw on verify, approve and return. Not merged, not on production.
**Still open here:** nothing for attendance. The request ID and the version check for other ERPNext approvals
(`apply_workflow`) moved to P118, because they need a call of our own in front of ERPNext's.

**Merged, not deployed (29 November 2026, owner's "go"):** public #161 at `118500e` (16:01 UTC; tested head `dc89b44`, both checks passed). Waits for the evening batch: the test ERP already runs this content (`test/desk-top-bar`, last checked build `471d527`); production gets it in one release after the owner's look.

**Related:** P50 (native app), P104 (version handshake), P105 (five-phone test round), P118.

### P104 — Version handshake between the server and the mobile apps

**App:** erp · **Also touches:** mobile · **State:** open

**Why (owner, 27 November 2026: "go" on Part B of the request on public PR #114):** an app that is older than the
server's functions should say "update needed" instead of showing strange errors.

**What:** `custom_hr.api.bootstrap` already returns `version` (`0.2.0`); add a short fingerprint of the fields and
functions the mobile apps depend on (generated from the code, checked by a test so it cannot drift), and the oldest app
version the server accepts. The apps compare at sign-in and on resume.

**Acceptance:** a test fails when a mobile-facing function or field changes without the fingerprint changing; an app
below the minimum shows "update needed" on the test site.

**Progress (28 November 2026):** built in public draft PR #156 (`contract` and `minimum_app_version` in
`bootstrap`, a test that fails when a mobile-facing function or field changes without the fingerprint) and on the
test site since 28 November (same receipt as P103). Not merged, not on production. Whichever of #151, #156 and #161
merges later renews the fingerprint and adds the two new modules the apps call.

**Merged, not deployed (29 November 2026, owner's "go"):** public #156 at `923c044` (16:03 UTC; tested head `9913f61`, both checks passed). Waits for the evening batch: the test ERP already runs this content (`test/desk-top-bar`, last checked build `471d527`); production gets it in one release after the owner's look.

**Related:** P50, P103, P105.

### P118 — Waiting approvals with their details, in one call; request ID and version check for ERPNext approvals

**App:** erp · **Also touches:** mobile · **State:** open

**Owner, 28 November 2026: "p items, go"** on the agent's proposal of three work items for the server side of the
native app's Inbox (the app developer's list on public PR #114, points 4.2, 4.4, 4.7 to 4.9, 4.12, 7.5 and 8.4).
Opened on the owner's word the same day. **Nothing is designed or built; the owner reads this item before any
building.**

**Why:** the app's Inbox shows each waiting item with who sent it, since when, the amount and the deadline, and sends
the version back with the decision. Today the server gives numbers ("what waits for me") and, since public #151, the
bare items (`items[]`: mark, reason, sort, document, site, since when). The details exist only for attendance, in
two calls of their own. For other ERPNext approvals (purchase, payment, leave and the rest) the app would have to
read each document itself, and a decision there carries no request ID and no check of the version the person saw.

**What (proposal, to be confirmed by the owner):**
1. **One call, "the items waiting for me, with what the screen shows":** per item the mark, the sort of thing, the
   title, who sent it (the user, with name and role; the user is the one identifier, owner's decision of 28 November
   under P110), since when, the amount as a decimal text with its currency where the document has one, the deadline
   if any, and the version (`revision` for attendance, `modified` for other documents). Only for the signed-in
   person, and only items they may read.
2. **A call of our own in front of ERPNext's workflow action** for other approvals: it takes the action, the version
   the person saw and a request ID; refuses a decision on a document that changed since; is carried out once per
   request ID (the request log of P103); and answers in codes the app can tell apart: done; someone else decided
   first (who, when, what); changed since opened; not allowed; refused with the sentence.
3. **Who else may decide an item** (a site's approvers; the holders of a workflow's role), given only to a person who
   may decide it themselves.
4. The numbers of "what waits for me" and this list come from the same records, so they cannot disagree.

**Questions to settle at planning:**
- Where the call lives: in the notification service (it already holds the waiting records) or in a module of its
  own for approvals.
- Which document types get a title and an amount, and from which fields; what is shown for a type nobody listed.
- Whether the amount may be shown to every person who may decide the item (it is the person's own approval, so
  probably yes; to confirm).
- Whether standing in front of ERPNext's workflow action changes or relies on upstream behaviour in a new way; if it
  does, an entry in the register of our changes in the same pull request.
- Whether the web Desk keeps using ERPNext's own action unchanged (the proposal: yes).

**Depends on:** the notification service on main (P108, public #151); the request log (P103, public #161).

**How it is tested (outline):** offline tests of each answer code and of "only my items"; on the test site with two
approvers of one purchase: both see it, one decides, the other gets "someone else decided first"; a document
changed after opening is refused; a repeat with the same request ID decides once.

**Related:** P50, P103, P108, P110, P119, P120.

### P119 — The trail of an item: who did what, when, with reasons

**App:** erp · **Also touches:** mobile · **State:** open

**Owner, 28 November 2026: "p items, go"** (see P118). **Nothing is designed or built; the owner reads this item
before any building.**

**Why:** every item in the app shows its trail (the app developer's list on public PR #114, points 4.3, 4.10 and
4.11), and "approve only after the evidence was seen" needs it. Today an attendance entry holds who captured,
verified and reviewed it and when, but only the last remark. For other ERPNext approvals the document's own history
exists, but ERPNext stores no reason with a workflow action, and nothing gives the app one list.

**What (proposal, to be confirmed by the owner):**
1. **One call, "the trail of this item":** the steps in order: who (the user, with name and role), what (sent,
   verified, approved, returned or rejected, corrected and sent again), when, and the reason where one was given.
   For a person who may read the item only.
2. **Every reason kept, not only the last:** attendance keeps each return's remark in its trail. A reason on a
   rejection of another ERPNext approval is stored with the decision (through the call of P118) and shown to the
   sender.
3. **The sender is told when their request was decided** (approved or rejected), as a notice. Whether that notice
   rings or goes to the Notices room is the owner's choice (today: a returned attendance entry rings, an approved
   one sends nothing).
4. Later, with P110: the trail also says who delegated to whom and why, and who approved for whom.

**Questions to settle at planning:**
- Whether the trail is built from what ERPNext already records (versions, workflow actions, comments) or written by
  our own calls as they happen. The second is exact but only covers decisions made through our calls.
- How long a trail is kept (the proposal: as long as the document).
- Whether a decision made on the web Desk, outside our call, appears in the trail (it should, at least as "who,
  what, when" without a reason).

**Depends on:** P118 (the call that takes a reason for other approvals).

**How it is tested (outline):** offline tests of the order and of "only for people who may read the item"; on the
test site: an attendance entry returned twice shows both reasons; a purchase rejected in the app shows its reason to
the sender; a decision made on the web shows without one.

**Related:** P50, P108, P110, P118, P120.

### P120 — "Decided by me" and "sent by me"

**App:** erp · **Also touches:** mobile · **State:** open

**Owner, 28 November 2026: "p items, go"** (see P118). **Nothing is designed or built; the owner reads this item
before any building.**

**Why:** the app's Inbox has two more lists (the app developer's list on public PR #114, points 4.5 and 4.6): what
the person decided, and what they sent with who has it now. Neither exists on the server. The notification
service's records are removed 90 days after a decision, so they cannot be the history.

**What (proposal, to be confirmed by the owner):**
1. **"Decided by me":** what the signed-in person decided: the sort of thing, the item, the decision, when, and its
   state now. The latest 50 first, and a filter by dates, sort, site and decision. No day limit.
2. **"Sent by me":** what the person sent for a decision: the item, its state, who has it now and since when.
3. Both only for the signed-in person's own decisions and items. Nobody reads someone else's lists through these
   calls.

**Questions to settle at planning:**
- The source: the trail of P119 (then these two lists are two views of it), or ERPNext's own records per document
  type. The proposal: the trail, so the three agree.
- Whether decisions made before the trail exists are shown (attendance has `reviewed_by` and `verified_by` and could
  be filled in; other documents only as far as ERPNext's history reaches).
- Whether "who has it now" names people or roles when several people may decide.

**Depends on:** P119; P118 for the item's title and sort.

**How it is tested (outline):** offline tests of the filters and of "only my own"; on the test site: decide three
items as one person and send two as another, then read both lists as each and as a third person (who sees nothing).

**Related:** P50, P118, P119.

### P121 — Team tasks: pick up, assign and track work to completion, with one board for every level

**App:** erp · **Also touches:** portal, mobile, dms, general · **State:** in progress

**Owner, 28 November 2026:** "lets go with 'inside ERPNext' with a dashboard tracking tool for quick glance", "include
the full scope in the P item", "lets start working on this now". Opened the same day. **Step 1 of 6 is built and on the test site (29 November 2026,
see Progress). On 29 November the owner made it part of one Inbox that is the home: read "Changed by the owner" first.** The design below is the agent's proposal on the owner's requirements; the points under "For the owner
at planning" are the owner's to settle.

**Why (owner):**
- The system already knows about recurring jobs, tax filings, preventive maintenance of machinery and documents that
  need renewing, and it sends alerts. What is missing is that each of these gets a person, and that someone can follow
  it until it is done.
- A manager must also be able to give the team tasks that come from outside the ERP.
- The crux: see a department's pending tasks spread over the people of the team.
- It must be visible where people already look: on the Desk beside the notifications, and in the phone app we are
  building. A separate application would not be seen.

**Chosen (owner, 28 November 2026): built inside ERPNext, as a module of our own add-on.** Vikunja and Frappe's
Gameplan were considered and set aside for now; the check of all candidates is in the public decision log
(28 November 2026). The reason in short: our Frappe version (16.60.2) already has the parts that hand out and repeat
work (Assignment Rules, Auto Repeat, maintenance schedules, to-dos per person), the sign-in is the one we have, and
no new server, sync or security exposure is added. What we build is what is missing: the task record with its trail,
the pick-up of work from other records and tools, reminders and escalation, and the board.

#### What is built

**1. The task record** (working name "Team Task"; a record of our own, not ERPNext's project Task, see the first
question below)
- What: title, description, the kind (maintenance, filing, renewal, recurring job, request, alert), priority, due
  date.
- Where it belongs: the **project** (or none, for head-office work) and the **department**. These are the two
  dimensions of the board.
- Who: one responsible person, who assigned it, and optionally people who help.
- Where it came from: by hand, or the record or tool that caused it (with a link back), so a thing is picked up once
  and never twice.
- States: open, in progress, waiting (with the reason), done, cancelled (with the reason). "Overdue" is worked out
  from the due date, not stored.
- Done means shown: per kind, completing asks for a note, a file or photo (kept in the project's Drive through the
  ERP, as work photos are, P74), or the source record reaching its own finished state (a maintenance log marked
  completed closes its task by itself).
- Checked by a second person where the kind asks for it: the person who assigned it, or the department head, confirms.
- The trail: who did what, when and why (assigned, reassigned, due date moved, waiting, done, confirmed, reopened).
  A due date is moved only by a manager, with a reason. The trail uses the same form as P119.

**2. Where tasks come from**
- **From ERPNext records, by pick-up rules** that the admin sets (no code per case): a record type, a condition, a
  date field and "how many days before". First rules:
  - machinery and asset preventive maintenance (ERPNext's maintenance schedule and its logs);
  - documents that run out: vehicle insurance and fitness, asset insurance, employee documents, contracts and
    licences;
  - recurring jobs (ERPNext's Auto Repeat).
- **A compliance calendar** (a small form of our own): each filing or payment with how often it falls, its due day
  and how many days before the task appears (GST, TDS, PF, ESI, professional tax and the like). It makes the task
  for each period.
- **From the other tools, through one call:** monitoring and backup alerts (the admin alert inbox, P72), documents
  in the DMS with an expiry date, and later others. Each source has its own key and sends each thing once.
- **By hand:** a manager (or anyone, for their own list) adds a task, also for work that has nothing to do with the
  ERP. From the Desk bar ("+ Task") and from the phone.
- **Who gets it:** the rule or the calendar entry names a person, or uses Frappe's Assignment Rules (in turn, to the
  person with the fewest open tasks, by a field such as department or site). With no rule, the task lands
  **unassigned** with the department head, and the board shows it until someone has it.

**3. Reminders and escalation** (through the notification service, P108; no sender of its own)
- A new task tells its person, as "needs a decision" does today; it counts in "what waits for me".
- Before the due date and on it: a reminder to the person, within the service's hours (07:00 to 21:00).
- Overdue: after a set number of days the department head is told; after more, the next level. An escalated task is
  marked on every board above it.
- A daily summary for each manager: new, due this week, overdue, unassigned. By mail, or in the app.
- When the person is on leave, the task follows the deputy (with P110, delegation).

**4. The board on the Desk: one screen, the same parts, cut to the person**

The board has three dimensions (owner, 28 November 2026): **projects**, the **departments** that touch each project,
and the **level** of the person looking. The server decides what each person may see; the screen only shows it.

| Level | Sees | Opens on |
|---|---|---|
| Team member | their own tasks, in every project; the tasks they gave to others | My tasks |
| Site supervisor or engineer | the above, and the tasks of their site's team | My tasks |
| Project manager | every department's tasks in their own project(s) | their project: departments, then people |
| Department head (functional manager) | their own department in all projects | their department: people, then projects |
| CEO, CFO (top management) | all projects and all departments | the grid of projects by departments |

A person who holds two levels (a project manager who also heads a department) sees both together.

The screen, from top to bottom:
1. **Filters:** project, department, person, period. A filter is shown only when the person's level has more than
   one choice in it.
2. **Four numbers:** open, due this week, overdue, and "needs me" (unassigned, waiting for my confirmation,
   escalated to me). With them, the share done on time in the last 30 days.
3. **The grid:** projects down, departments across; each cell shows open tasks and, in red, the overdue ones. The CEO
   sees the whole grid; a project manager sees their project's row; a department head sees their own department,
   with the projects down and their people across. A click on a cell filters everything below.
4. **By person (the crux):** one bar per person: open, due soon, overdue; the unassigned tasks first. Sorted by
   overdue. A click shows that person's tasks.
5. **The list:** the tasks behind the choice, overdue first: title, where it came from, project, department, person,
   due date, state. From the list: assign, reassign, open, mark done.
6. **Coming up:** the next 30 days of renewals and filings on a calendar strip.

"My tasks" (everyone's first tab): today, this week, later, done; and "given by me".

**5. Where it sits on the Desk**
- **A Tasks counter beside the notification bell** in the Desk's top bar (P111): my open tasks, overdue in red. A
  click shows my next few tasks and "Open the board"; "+ Task" adds one.
- **The board is a screen of its own.** It is not one of the nine dashboards (P53, 28 November 2026): those nine are
  one per area of the business (Acts and Taxes; Fin, AP, AR; HR, PR; Assets; Proc, Inv; Production; Prod, Sales;
  Budget, Proj; IT Admin), and tasks run across all of them.
- **Each of the nine gets a Tasks tile** when they are built: that area's slice of the same figures, with a link
  into the board already filtered. One source, so the tile and the board cannot disagree.
- The proposal is that the board's "department" is the same nine areas, so a department finds its files (Drive),
  its figures (dashboard) and its tasks under one name.

**6. The Tasks screen in the phone app** (native Android app, P50; the Expo app is being replaced and gets nothing)
- My tasks: the same four groups, usable when the phone is offline for a while (within the app's offline window).
- A task: details, the trail, the link to its source; start, wait (with a reason), done with a note or a photo taken
  on the spot.
- For managers: add and assign a task; reassign; confirm a finished one; the team at a glance (by person; by
  project and department according to the level, as on the Desk).
- Alerts and reminders come through the notification service; a task is one more sort in the app's Inbox (P118 to
  P120) and in "what waits for me".
- Every save carries a request ID (P103) and the version the person saw; the new calls are in the version
  fingerprint (P104).
- The calls are one set for the Desk and the phone, so both show the same numbers.

**7. Records and procedures that come with it**
- Module README, decision-log entries for each design choice, entries in the register of our changes for every
  Frappe behaviour the module relies on (Assignment Rules, Auto Repeat, to-dos, maintenance logs), with "re-check"
  at an upgrade.
- SOPs (`docs/sop/`): giving and taking over tasks; keeping the compliance calendar right (who, how often, against
  which source); who holds which level and how that is changed; what a department head does with unassigned and
  escalated tasks; leavers (their open tasks are reassigned before the account is closed).
- No new server: monitoring, backups, the test site and the sign-in are the ERP's own.

#### Build order (each step tested on the test site; released in batches)

1. **The core:** the task record, its states and trail, who may see and do what at each level, assign and reassign,
   the calls ("my tasks", "the board's numbers", "the list", "act on a task"). Offline tests for every rule.
2. **The Desk:** the counter in the bar and the board (My tasks, then the grid, by person and the list).
3. **Pick-up:** the rules, the compliance calendar, the call for other tools, automatic assignment.
4. **Reminders, escalation and the daily summary**, through the notification service.
5. **The phone screens.**
6. **Tiles on the nine dashboards**, when P53 builds them.

#### For the owner at planning

1. **A record of our own, or ERPNext's project Task?** The proposal is our own. ERPNext's Task is the project's
   schedule: tasks added to a project change its percentage complete and its costing, and it is open only to the
   Projects roles. Whether project Tasks that are assigned to a person should also show on the board is a second
   question (the proposal: later, as one more pick-up rule).
2. **How a person's level is decided.** ERPNext has no "project manager" or "department head" field we can trust.
   The proposal: one small table kept by the admin (person, level, which projects or departments), filled the first
   time from what exists (a site's approvers, the reporting line).
3. **The departments:** are they the nine areas of the dashboards? And how is head-office work shown that belongs
   to no project (the proposal: a row "Head office").
4. **Which kinds need proof, and which need a second person's check.** The proposal: filings and renewals need a
   file; maintenance closes with its log; a second check only where the person who assigned asks for it.
5. **The compliance calendar:** does the company enter its own list, or do we ship a starter list of the usual
   Indian filings as an example to correct? Due dates change by notification, so a shipped list is never the
   authority; the SOP names who keeps it right.
6. **Escalation days** (the proposal: department head 2 days after the due date, the next level after 7).
7. **May team members see each other's tasks?** The proposal: no; own tasks and the ones they gave.
8. **The name** people see: "Tasks".

**Answered by the owner (29 November 2026, on questions 1 and 2):**
1. **Our own record.**
2. **The level is another side of the designation, filled in when the employee is onboarded.** There may be many
   designations, but each fits one of the pre-defined levels of the escalation matrix, or the last one, people who
   have no login. So: six levels (top management, department head, project manager, site supervisor or engineer,
   team member, no login); each designation is mapped to one; the person's projects or departments are given at
   onboarding.

**The other questions: agent's defaults, owner asleep** (owner, 28 November, night: "dont wait for my decisions").
Each is what is built or will be built unless the owner says otherwise:
- **3, departments:** the board uses ERPNext's departments as they are; head-office work is the row with no project.
  Whether the departments are renamed to the nine areas is left open (agent's default, owner asleep).
- **4, proof and second check:** set per task by the person who gives it; no rule per kind yet (agent's default,
  owner asleep).
- **5, compliance calendar:** the company enters its own list; no starter list is shipped (agent's default, owner
  asleep; step 3).
- **6, escalation days:** 2 days to the department head, 7 to the next level (agent's default, owner asleep;
  step 4).
- **7, team members do not see each other's tasks** (agent's default, owner asleep; built so).
- **8, the name is "Tasks"** (agent's default, owner asleep).
- **New, from building step 1 (agent's defaults, owner asleep):**
  - a supervisor or engineer sees the tasks of the people who **report to them** on the employee record, not a
    whole site;
  - a user without an employee record counts as a team member; only `Administrator` is top management without a
    designation;
  - rows of projects or departments count only for the three management levels;
  - a department head heads exactly the departments listed; departments under them in the tree are not followed;
  - a manager may also start or finish a task for its person; the second check must then be someone else;
  - the due date is not moved by the task's own person, top management aside;
  - where the level is kept: a list of our own (`Team Task Level`, designation to level) and one per person
    (`Team Task Scope`), so nothing is added to ERPNext's Designation or Employee forms. The owner's words "filled
    when the employee is onboarded" are met by the procedure (SOP), not yet by a field on the onboarding screen.

**Progress (29 November 2026): step 1 built, offline-tested, not on the test site.**
- Public draft PR #169 (`p121/tasks-core`, `a5cb56b`): the module `team_tasks` (the record and its trail, the six
  levels, who sees and does what, the calls `mine`, `board`, `task`, `people`, `add`, `act`), its README, the
  decision-log entry of 29 November, register entry ERPNEXT-4, `docs/sop/team-tasks.md` (draft).
- 35 offline tests, one per level among them.
- **Not on the test site:** the test ERP holds another session's build (`90fc6f1`, the Desk top bar and the owner's
  night list) that waits for the owner's look. Step 1 joins the test site after that, or in the same batch.
- **Still to do in step 1:** the test site with the made-up accounts of P105; a field for the level and the scope
  on the onboarding screen, if the owner wants it there and not only in the procedure.

**Changed by the owner (29 November 2026, morning): one Inbox is the home; no separate Tasks screen.**
- **One name, "Inbox", on the Desk and in the phone app.** The Desk's alerts button and notifications button merge
  into it. Owner: "let SOP record that inbox is for collecting all alerts and notifications from workflow as well as
  app itself".
- **The Inbox is the home:** the Desk's address opens straight into it; the phone's first screen is the same. The
  word "Tasks" is shown nowhere. What this item builds is the "my work" and "Team" parts of the Inbox.
- **Three cards on top** (owner): approvals; the gist of unread mail; chat mentions. A click on anything opens the
  application it belongs to.
- **Below, one list in three groups** (agent's plan, owner: "ok"): needs my decision; my work; for my information.
  Mail and chat stay cards. One thing appears once. Managers get a switch Mine | Team in the same screen; everyone
  opens on Mine.
- **Added from the owner's words:** turnaround times (days from given to done, share done on time, per person and
  department) and follow-ups (a manager's nudge, on the trail and in the person's Inbox).
- **Replaced:** section 5 above (the Tasks counter beside the bell, the board as a screen of its own) and the
  phone's separate Tasks screen in section 6. The nine dashboards stay screens of their own.
- **Answered by the owner (29 November 2026):** the brand icon "will act as Home button = minimize everything and
  shows inbox on the desk"; search stays in the top bar ("yes"). Full screen, which the brand icon toggled until
  now (P111, P09), is dropped: "full screen not required anymore" (owner, 29 November 2026). P09 (the portal's
  full-screen toggle) is to be closed as no longer wanted. The mail card shows subjects
  (agent's default; the other choice is counts only).
- **Told:** the session that holds the Desk top bar (it changes the bar in public #166 once this is recorded); the
  app developer on public #114 (issuecomment-7249883535).
- **Build order now:** step 2 is the Inbox home on the Desk (cards, groups, Mine and Team, turnaround,
  follow-ups) with one call that returns the whole Inbox; then pick-up (step 3), reminders and escalation (step 4),
  the phone (step 5).

**Changed for the phone only (owner, 29 November 2026, later the same day):** the Desk keeps one Inbox; the phone
splits it into Cockpit, Tasks and Inbox (bar: Cockpit, Tasks, Inbox, Chat, More; details and the owner's words in
P50). For this item:
- The phone has a **Tasks** tab with "my work" and Mine | Team; a task is not also a line in the phone's Inbox. The
  phone therefore asks the tasks part and the Inbox part separately; the one call for the whole Inbox stays right
  for the Desk.
- **Notices are in the Inbox only** (the Notices room in chat is dropped), so the Inbox's call of step 2 must carry
  them ("for my information").
- **"Make a task" on a chat message** (managers): `team_tasks.api.add` must accept the chat message as the source;
  `service.add` already stores a source, the call does not pass one.
- Recorded in public draft #172 (on top of #169). Told to session system32-7c, which holds this item. Not built.

**On the test site (29 November 2026, about 09:00 IST):** step 1 runs on the test ERP in the test combination
`test/desk-top-bar` `2ef6edb` (the other session's `90fc6f1` plus this module). 85 suites in the image; 37 of 37
HTTP checks as the six made-up accounts (`tools/check_team_tasks_levels.py`); receipt
`p121-test-erp-team-tasks-core-2ef6edb`. Three items titled "QA task: ..." are left there to look at. Not checked:
a browser.

**Mock-up (28 November 2026):** the board at three levels (top management, department head, project manager) and
the phone's "My tasks", with made-up figures, on a design canvas shared with the owner (private record). It shows
the layout only; nothing in it is built.

**Depends on:** the notification service (P108, public #151) for alerts and reminders; the Desk top bar (P111,
public #166) for the counter; the app's Inbox calls (P118 to P120), request IDs (P103) and the version handshake
(P104) for the phone; the native app (P50); delegation (P110) for leave; the nine dashboards (P53) for the tiles.
Step 1 depends on none of them.

**How it is tested (outline):**
- Offline: every state change and who may make it; each level sees exactly its slice and nothing else, also when a
  person holds two levels; a source picked up twice makes one task; overdue and escalation by dates; the numbers of
  the board equal the count of the list.
- On the test site, with the made-up accounts of P105 (two projects, six roles): a maintenance log and a document
  near its expiry become tasks with the right person; a manager adds a task by hand and reassigns it; a task done
  with a photo is confirmed; an overdue one reaches the department head; the project manager sees one project, the
  department head one department in both projects, the top level everything, and a person with no role only their
  own; the Desk counter and the phone show the same numbers.
- Not coverable on test: real alerts to real people (mail is muted there); checked on production after release.

**Acceptance:** every pick-up source in step 3 makes its task once, with a person or shown as unassigned; no task
can be finished without what its kind asks for; each of the five levels sees its slice, proved by a test per level;
the Desk counter, the board and the phone agree; an overdue task is escalated on the set day; the SOPs and the
register entries are in the same pull requests as the behaviour.

**Owner, 29 November 2026, about 18:00 IST:** "we planned to build and bring tasks, notifications, dashboards in
inbox that shows on home. i suppose you'll start building it after we're done discussing. right" and "we dont have
data now but pl give some place holders and headers to show how it looks in future". This confirms the hand-over
of step 2 to session system32-7c; building starts after the owner's "done".
- The Desk's one Inbox on the home page shows, in groups with headers: approvals and alerts, tasks (Mine | Team for
  supervisors and above), notices ("for my information"), and the dashboards.
- Where there is no data yet, each group shows its header and placeholder cards marked "Example" with made-up
  figures, so nobody takes them for real numbers; the dashboards use the owner's nine names (P53) as placeholders.
  A placeholder goes as soon as its real source exists.

**Owner, 30 November 2026, on the developer's questions about the phone's Tasks tab: "yes"** to all four
recommendations: (1) no fingerprint to start a task, set it to waiting or add one for oneself; fingerprint for
confirm, cancel, give to someone else and moving a date; (2) the Tasks tab's number = my overdue + due today +
waiting for my confirmation; (3) overdue by the server's date; (4) a new task always has a due date, not in the past
(the server will require it). **"go"** to the server items the app lacks: people's names on tasks, a list of finished
tasks, a photo as proof (built now); applying for and cancelling leave (after the owner's four HR answers).

**Related:** P53, P111, P108, P118, P119, P120, P110, P50, P72, P74, P103, P104, P105.

### P122 — The person's own check-in on the phone: shift, selfie, no location, made-up location, correction, refusal codes

**App:** erp · **Also touches:** mobile · **State:** in progress

**Why (owner, 29 November 2026):** the app developer's questions 5 to 9 and 11 on public #114
(issuecomment-7252371893) showed six gaps in the own check-in. The agent recommended an answer to each; owner:
"go", then "Questions 5, 6, 7, 8, 9 and 11 mean new server work on attendance — you do this while my colleague will
be working on mobile app". Answers posted on #114 (issuecomment-7253057017).

**What (as built):**
1. A Field Site setting "Own check-in without a selfie", off by default (question 5).
2. The server chooses the shift from the time; from two hours before a shift starts, that shift (question 6). The
   two hours are the agent's number (`domain.SHIFT_LEAD`).
3. `self_correct`: a returned own check-in is corrected on the same entry and sent again (question 7).
4. No location at all: accepted with the mark `location_missing`, never approved without an approver (question 8).
5. A location the phone marks as made up is refused; approvers and attendance managers get a note (question 9).
6. A `code` beside the sentence on every refusal of the own check-in (question 11).

**Acceptance (test site):** each of the six, live; the earlier attendance checks still pass; older apps still work.

**Progress (29 November 2026):** public draft #173 (`p122/own-check-in`, `9df8d9f`, on top of #161), CI passed on
`3f0bd2b`. On the test ERP in the combination `test/desk-top-bar` `b2b4791` (receipt
`p122-p108-test-erp-b2b4791`): 94 of 94 custom-hr live checks, among them the 9 new ones; 86 suites in the image.
**Not done:** no phone has used it; the supervisors' screens still refuse with the code `refused`; codes for team
capture, transfer and review are a later step. When #173 and #156 are both merged, the app-contract fingerprint must
be renewed in whichever merges second (done in the test combination: `fd6d98812d72`).

**Merged, not deployed (29 November 2026, owner's "go"):** public #173 at `19e3f95` (16:07 UTC; tested head `f5508e3`, both checks passed). Waits for the evening batch: the test ERP already runs this content (`test/desk-top-bar`, last checked build `471d527`); production gets it in one release after the owner's look.

**Related:** P50, P103, P104, P82, P105.

### P135 — Offline face attendance: the server side, the settings and the agreement

**App:** erp · **Also touches:** mobile, test-site · **State:** in progress

**Why (MD's decisions of 30 November 2026, confirmed by the owner the same day):** most sites have no signal, so recognition also runs on the phone. This supersedes P95's "no team faces on the supervisor's phone". The owner settled the legal point: face attendance is part of attendance and a precondition of the employment, with no withdrawal; the worker still accepts the agreement at registration, and the acceptance is recorded. The supervisor holds the team's face numbers, encrypted, and that is admitted in the guides.

**What:**
- phone hardware key attestation checked on the server (locked bootloader, verified boot, our app's signature), with no face data for a phone that fails it;
- the face numbers of every registered field worker, encrypted to the attested phone key, versioned, with deletions first;
- every synced capture re-checked ("agrees" / "disagrees" to the PM);
- the picked-name table (match; resembles from the floor, counted; below the floor to the PM; another worker's face to the PM and HR);
- failed attempts counted on the server (3 in 7 days, 1 hour apart, 10 minutes as one), and a re-registration request approved by the PM;
- picks capped (5) and a supervisor watch (10 % a week) alerting HR, the PM and the admin;
- 5 failures in 10 minutes means marking by hand;
- `face_withdraw` only for "Employment ended" or "Wrong face found";
- codes on every face refusal;
- the self-update from strong server matches, never replacing the registered templates;
- the add-on and voice files with checksums;
- every limit in one "Field Face Settings" page with defaults and checked ranges; the match line and the floor are owner-only;
- the agreement version 3 and the supervisor's guide (public #213).

**Tested by:** unit tests per point (the attestation with synthetic chains), then the joint test with #212 on the test site.

**Related:** P95, P125, P105, P134, P136; public #212, #213.

### P136 — The team capture refuses a made-up location

**App:** erp · **Also touches:** mobile · **State:** in progress

**Why (found in the review of #212, 30 November 2026; owner: "fix it"):** `service.capture` (team marking) never reads `mock_location`. A supervisor with a location-spoofing app could mark a team present from anywhere, while the app says the server refuses it. Self check-in, correction and check-out already refuse it.

**What:** the team capture refuses a made-up location with the same code and background note as the self paths, with tests.

**Tested by:** unit tests; the joint test with #212 on the test site.

**Related:** P95, P122, P134; public #212.

### P155 — Field attendance fully by face; marking by hand only as a small, watched allowance

**App:** erp · **Also touches:** mobile · **State:** open

**Why (owner, 1 December 2026):** "my objective is to fully automate field attendance so manual errors or lapses can be minimized. at the same time a small allowance is given to supervisor to avoid workers suffering from a genuine issues." The MD's points 1 to 3 on #225 (comments 7307632157 and 7307724598) were answered by the owner with these rules.

**What (business rules in code; numbers as admin settings in P141's list, each checked on save):**
- **Team marking is always by face, at every site, from day one** (owner, 1 December 2026: "go with what my colleague wanted"; the MD). There is no per-site switch and no photo-only rollout. **The server-wide face switch is removed too** (owner, 1 December 2026, the legal opinion done: "remove it. Face is always on, and a company-wide failure is handled by a code fix and a new release"; built in `c27242c`). The only admin switch left is `own_checkin_face` per project. There is no attendance system today, so the first registration day is day one: one release, no rollout plan (owner, 1 December 2026).
- **A project manager anywhere counts as one everywhere** (owner, 1 December 2026, "yes"; `c27242c`): no face registration of them, no team marking and no face files at any site.
- **Marks by a supervisor removed from a site while offline** are accepted, labelled with who made them, and go to the project manager (owner, 1 December 2026, "yes"; `c27242c`).
- **Superseded by P159 (owner, 1 December 2026):** the face is never removed by hand; it is removed automatically when the employee is set to Left (resignation or termination), and the "wrong face" reason is dropped. Team moves are requests by the HR Exec, approved per the approval screen.
- ~~**A face is removed only on set conditions (employment ended, wrong face), and only by HR and Admin** (owner, 1 December 2026).~~ Re-registration removes nothing by hand: the confirmed new face replaces the earlier one automatically. **A project manager, as the approving authority, never enrols or removes**; this applies across the whole organisation and every module.
- **No "Field Attendance Manager" role** (owner, 1 December 2026: the organisation has no such designation; "all as recommended"): the role is retired from the code, and its rights go to the admin (System Manager). At release we check which production users hold it, and the owner decides their roles.
- **A site's project manager cannot also be its supervisor or engineer** (owner, 1 December 2026), so the person who approves never marks. Checked when a site is saved; existing sites that break it are listed before release.
- **Approvers never transact, applied** (owner, 1 December 2026):
  - (a) only HR and the admin move workers between sites or teams;
  - (b) in the face queue, the project manager only approves the server's suggestion or rejects the capture (no choosing a worker by name). A capture with no suggestion is rejected, and the supervisor marks the worker again under the hand-marking rules;
  - (c) a project manager's own check-in is still self-approved inside the fence. Outside the fence it is accepted, because they go out on official work, and is marked as needing HR's confirmation; HR or the admin confirm or reject it. **The check-out is treated the same way** (owner, 1 December 2026, "yes"; `c27242c`). Who confirms is the HR Head by default, on P159's approval screen.
  - (a) is superseded by P159: team setup and changes are requests by the HR Exec, approved per the approval screen; nobody moves workers directly.
- **Second registrations and look-alikes are confirmed by the project manager only** (owner, 1 December 2026), never by the person who registered them.
- **No mark at all for a worker whose face is not registered.** Hand marking is only for registered workers (new workers start after onboarding).
- **A phone that has not synced for `sync_limit_days` marks nobody**, by face or by hand. Default **2** (owner, 1 December 2026: a site without signal needs a day of slack), range **1 to 3**. This replaces `face_stop_days` (3, 1 to 14); `face_wipe_days` must stay above it.
- **Hand marking only after `hand_mark_after_failures` failed face checks in a row** for that worker, with a photo sent to the project manager. Default **5**, range **1 to 5**. This replaces "5 failed checks within 10 minutes".
- **`hand_marks_before_reregistration` hand marks of one worker within a week open re-registration of the face.** Default **3**, range **3 to 5**. This is added to the existing re-registration triggers.
- **`hand_mark_review_percent` of a supervisor's marks done by hand in a week puts the supervisor on review.** Default **10 %**, range **5 to 15**. The alert goes to HR and the project manager, through the existing supervisor watch, which so far counts picks only.
- **(a) Each hand-mark photo is compared afterwards** with the worker's registered face on the server. If it is not the same person, the project manager is told (owner, 1 December 2026: "yes").
- **Picking a name is part of the same allowance** (owner, 1 December 2026, "all as recommended"): it is allowed only after the failed checks in a row. It is then treated as a hand mark: the photo is checked, the entry waits for the project manager, and it counts towards the weekly limits.
- **At the hourly limit of face checks there is no hand marking**; the supervisor waits.
- **How the counts work** (settled by the owner's agent, 1 December 2026): "in a row" means per capture session, one supervisor capturing one person, ended by a recognition or by moving to the next person; the hand mark or pick carries the session's failed checks by their attempt IDs. "A week" means a rolling 7 days.
- **Owner, 1 December 2026 ("all as recommended", with one change):**
  - One supervisor review replaces the older picks watch, and it opens a "Supervisor review" exception (P156).
  - A recognition clears only the run of failed checks; the pick block and the weekly counts stay.
  - **A first face registration also needs the project manager's approval** before the worker starts work (the owner's change).
  - A rejected day is not counted; HR records corrected attendance in HR's own screen, with the reason, linked to the exception.
  - The engineer's check has no send-back either: the engineer confirms or flags, and the project manager decides.
- **(b) A hand-marked entry always waits for the project manager's approval**, even at a site that approves automatically (owner, 1 December 2026: "yes").
- **Own check-in:** the admin setting per project, `own_checkin_face`: `not_required` (the owner's default) or `required`. Where it is required, the server refuses a check-in without the face.
- **No return for correction anywhere:** the `return_for_correction` site switch and the Return decision are removed. The project manager approves or rejects, and **a rejection needs no reason** (owner, 1 December 2026; this replaces the rule of 30 November 2026 that it needed one). A rejection opens an exception (P156).

**Tested by:** offline tests per rule and per range (refused out of range, owner-only); on the test site: an unregistered worker refused; a phone past its sync limit refused; hand marking offered only after the failures; the re-registration and the supervisor review alert triggered with made-up data; an own check-in with and without the face under both settings.

**Related:** P95, P122, P135, P141, P156; public #218, #225.

### P156 — A rejected attendance opens an exception, investigated and corrected by HR and the admin

**App:** erp · **Also touches:** mobile · **State:** open

**Why (owner, 1 December 2026, "yes, a new work item for investigation and correction"; the MD's point 4 on #225):** a rejection is a lapse somewhere (the supervisor, the process, or a technical fault). It is reviewed so it does not repeat. The project manager makes no exception themself.

**What:**
- A record of its own for each rejection: the entry, who marked it, who rejected it and when, any remark, then the review: the cause (supervisor, process, technical, other), what was done, who reviewed it and when, and its state (open, under review, closed).
- An alert to HR and the admin (the alert roles from the deployment settings), with no names in the alert text; open exceptions in their Inbox (P108) and in the app's Inbox.
- A review page in the Desk for HR and the admin, with filters by site, supervisor and cause, and a weekly count per cause.
- Who may review, and how long an exception may stay open before a reminder, are admin settings.
- The app shows "Rejected. HR and the admin will review it."

**Tested by:** offline tests of the record and its states; on the test site: reject a made-up entry, see the alert and the Inbox item, review and close it.

**Related:** P108, P122, P155; public #225. Only rejected attendance entries open an exception (owner, 1 December 2026); a rejected face registration already goes to HR or the project manager.

### P157 — Every save happens once

**App:** erp · **Also touches:** mobile · **State:** in progress (first part)

**Why (owner, 1 December 2026, "all as recommended"; the developer's point I on #225, the MD: "like how Razorpay works"):** a phone on a weak signal resends. A resend must never save twice, and must get the first answer back.

**What:**
- **First, for the first release:**
  - `face_enrol` takes a `request_id`. Today a resend after a lost answer makes a second registration and replaces the consent.
  - `request_log.once` is safe when two identical calls arrive at the same moment. After the unique-index error it re-reads with a plain read, which under MariaDB's REPEATABLE READ may not see the first row, so a save that worked can come back as "already used". The fix: a locking read, or `in_progress` (409) while the first call still runs.
- **Then (S-I1 to S-I9 on #225):**
  - every write takes the number (`request_id`, and the `X-Request-ID` header);
  - the content fingerprint and the full first answer are kept for at least 90 days;
  - a repeat gets the full first answer with `repeated: true`, `self_check_in` and `save_capture` included;
  - the same number with different content is refused (`request_id_mismatch`);
  - "already used" carries a code;
  - `request_status` covers every write;
  - the writes without a number today get one: `face_registration_decide` (done in `392c120`), the face queue, `upload_photo`, workflow approvals (P119), leave (P145), delegation (P110), crash reports (P150) and the exception review (P156);
  - a test on the test site with two identical calls at once, for `submit` and `self_check_in`.

**Tested by:** offline tests per call; on the test site, two simultaneous identical calls.

**Related:** P103, P110, P119, P135, P145, P150, P156; public #218, #225.

### P159 — Teams by department, the HR Exec, and an approval screen

**App:** erp · **Also touches:** mobile · **State:** in progress

**Why (owner, 1 December 2026, answering questions 6, 7 and A to E):** the field organisation works by departments (mechanical, civil, support, survey, crusher and others), each with its own supervisors and engineers; HR has two levels; and who approves what must be set by the admin, not fixed in code, except where it is the project manager's authority. Owner: "unless we've all of this in record, setting up will become a hit & try", so every rule here has an SOP.

**What:**
- **One geofence per project** for this deployment (one Field Site per project; a project's several work sites are not used now).
- **Roles:** HR Head = HR Manager, all projects. HR Exec = HR User, named on the project's member list, that project only; executes registrations and team work at site level, and may also mark attendance for a few support employees (it goes to the project manager like any mark). A project's project manager is never its HR Exec. Admin as before.
- **Teams per department:** a supervisor or engineer marks for the team in their department. The team and supervisor binding is set up once by the HR Exec and approved by the project manager or the HR Head. When a worker changes teams, the HR Exec changes it and the project manager or the HR Head approves. While it waits, the worker stays in the old team.
- **Marking another supervisor's worker in the same department** is allowed and stays a face mark: it is not a hand mark and does not count towards the hand-mark limits. It reaches the project manager flagged, presented like a hand mark for attention, until the team is re-matched. Another department is refused. The supervisor's own "move for this shift" is removed.
- **Attendance is the project manager's only** (owner: "PM is the only authority because he resides in the project and runs the project"): approving, rejecting and attendance exceptions, fixed in code and not on the screen. Only the delegation matrix (P110) can change it later.
- **Face registration and re-registration:** done by the HR Exec, approved by the project manager only (fixed in code). Nobody registers their own face.
- **No removal of a face by hand:** it is removed automatically when the employee is set to Left (resignation or termination). The "wrong face" reason is dropped; a wrong face is fixed by re-registration.
- **Engineer verification** stays an admin setting per project (`engineer_verification`, default off; small projects leave it off). An engineer never checks their own marks: their own team's marks go to the project manager's bulk report.
- **The approval screen** (admin only), choosing per item between the project manager, the HR Head, or either: team setup (default either), team change (default either), a project manager's check-in or check-out away from the site (default HR Head), supervisor review under the 10% rule (default either). Fixed in code: every item has an approver, nobody approves their own request, every change to the screen is logged (owner: "PERFECT").
- **SOPs, in the same change:** project setup from scratch, teams, the roles table, and updates to attendance approval, exception review, leavers and onboarding. The face-registration SOP and "how we use the system" are the developer's (#212) and get the new rules from us.

**Tested by:** offline tests per rule; on the test site: a team set up and changed through approval, a mark of another supervisor's worker flagged, another department refused, a leaver's face removed, the approval screen's choices and its fixed rules.

**Related:** P110 (the delegation matrix, which the owner will write), P141, P155, P156; public #212, #218, #225.

### P178 — Telegram bot: the default channel for short communication with outsiders, built into the ERP

**App:** erp · **Also touches:** general, signin, mobile, test-site · **State:** open

**Why (owner, 3 December 2026):** a priority before the trial run. One channel for short communication with everyone
outside the company, built into the ERP's workflows, answered by selected head-office staff in the company's chat.
It replaces WhatsApp (P04, closed as superseded).

**The final agreement (owner, 3 December 2026; recorded on the owner's "go"):**
1. **Only a company Telegram bot.** Outsiders must use Telegram. No linked employee or company Telegram accounts
   (no `mautrix-telegram`), no Telegram Business account, no web chat or website login. The website carries a link
   and a QR code that open the bot.
2. **The default channel for short communication with all outsiders,** built into the ERP workflow: automatic alerts,
   consents and notifications go through the bot; the department's room members are alerted and can respond.
3. **Matrix stays the internal chat** (P73). Employees do not use personal numbers for outside communication.
4. **Project people do not engage outsiders.**
5. **Two rooms for each head-office department that deals with outsiders:** the internal room (as before) and an
   outside room with a few selected employees. Any member of the outside room may respond.
6. **An outsider's phone number is authenticated at first contact** (shared through the bot, accepted only when
   Telegram shows it is the sender's own), and the conversation is **one permanent thread**.
7. **A proper control of who gets into which room,** so an outsider does not land in the wrong department.
8. **The outsider does not see which employee wrote;** inside the company everyone in the room does.

**How it works (the agent's proposals, accepted with the owner's "go"; the numbers are settings):**
- **Where an outsider lands:** a reply about an ERP alert or consent goes to the department that owns the record; a
  known contact with one relationship goes straight to its department; one with several gets a menu of only the
  departments allowed for them; an unknown number, a duplicate match or any doubt goes to a **front desk room**,
  where a person assigns the department. The admin sets which contact type may reach which department. A wrong
  landing is moved by a member: the outsider is told, the move is logged, and only the messages the mover selects go
  along (what the first department saw cannot be unseen). Someone dealing with two departments has one thread in
  each.
- **Front desk:** two or three head-office people chosen by the admin; the admin is alerted when a message waits
  more than 30 working minutes.
- **Room members:** one list, kept by the admin in the ERP; the rooms follow it. Members cannot invite; anyone added
  by another route is removed and the admin alerted; project staff are refused; leavers and department changes are
  removed automatically; every change is logged; the admin reviews the lists monthly. Top management and department
  heads are **not** added to outside rooms automatically (unlike internal rooms, P121). The notices room has no
  outside twin.
- **Writing:** everything typed in an outside thread goes to the outsider; internal discussion happens in the
  internal room, with a link to the thread. The outside room says so in its name and on screen. Outside threads are
  never archived (internal threads: 72 hours).
- **Names:** the outsider sees only the department's name; the room and the ERP record show the employee and the
  time, and for an automatic alert whose action triggered it. The bot adds no names; a name typed by hand goes out.
- **Edit and delete by employees:** within 15 minutes; an edit shows to the outsider as edited; a deletion removes it
  for the outsider and stays in our log with who deleted it. Later, a correction is sent instead.
- **The record:** everything sent and received is saved on arrival in an ERP log nobody can edit (the chat room alone
  is not enough). Outsiders' edits keep both versions. An outsider can delete on both sides; as far as known the bot
  is not told, so our copy stays without a mark (**to prove on the test site**). Anything important (for example a
  purchase order) also goes by mail or stays reachable through a secure link.
- **Consent and approval:** buttons in the bot; answer, time, exact wording and verified account are stored against
  the record. A record of consent, not a signature.
- **Limits:** the bot cannot message anyone who has not pressed Start, so the ERP mails them the bot link and shows
  the message as not delivered on Telegram; Telegram can read bot chats, so salary, bank and identity details are
  not sent in a message, only a link to a secure page; if Telegram or the bot is blocked, the ERP falls back to mail.
- **Staff with personal phones or other mail** cannot be stopped by code: covered by the SOP.

**Alternatives discussed and set aside (3 December 2026):** WhatsApp through Meta's API (27 November; the owner said
earlier on 3 December to stay with it, then replaced it); `mautrix-telegram` with every employee's own account;
one shared Telegram Business account bridged with `mautrix-telegram` (one chat-room per outsider, so it cannot give
one department room with threads); a website chat with Telegram login; a web chat or mail for people without
Telegram (SMS codes). Facts behind it: Telegram was blocked in India for some days in June 2026 and the High Court
upheld it; as far as outside guides report, a new Telegram account can only be made in the official mobile app (not
tried by us).

**Open:**
- which departments get an outside room, their members, and the front desk people;
- which approvals need more than a button press (legal adviser);
- P82: the WhatsApp sign-up code is replaced; the new check (proposed: the joiner shares the number with the bot) and
  how the phone app uses it are to be designed. The mail code stays;
- which software the bot and connector are built with ("Choosing a tool" before any library is adopted);
- room and memory on production, since chat is not there yet.

**Before the trial run (to do; each build step waits for the owner's "go"):**
1. Design: bot, connector to the chat rooms, ERP records, settings; compare libraries; security check.
2. Create a production bot and a separate test bot (owner's Telegram account; tokens in the secret store).
3. Chat on production (P146, P70).
4. Name the departments with outside rooms, their members and the front desk (owner).
5. Build: first contact and number check; routing and front desk; outside rooms and membership control; threads;
   the append-only log; edit and delete rules.
6. Build the ERP part, first for **onboarding** and **purchase order acknowledgement** (the two uses of P04): alerts,
   consent buttons, mail fallback.
7. Website link and QR code; wording of messages and consents.
8. Write the SOP and bring the guide up to date with what is built.
9. Test site: only enrolled test recipients (P63); prove several members replying with each sender recorded, what
   the bot is told on edits and deletions, and a first sign-up on a phone that never had Telegram.
10. Add it to the launch test round (P144).

**Acceptance:** a made-up outsider opens the bot, shares their own number, lands in the right department, gets an ERP
alert, answers a consent, is answered by a room member without seeing a name; a stranger lands at the front desk; a
project user cannot be added; the log keeps edited and deleted messages; with Telegram off the ERP sends mail.

**Related:** P04 (superseded), P63, P70, P73, P82, P92, P108, P121, P144, P146.

### P179 — Frappe apps inside the Desk: the left pane stays, the module list can be clicked, one section open

**App:** erp · **Also touches:** portal · **State:** in progress

**Why (owner, 4 December 2026):** a form in India Compliance opens without the left pane, leaving no way back; the
entries of the module list drop down but do not respond; opening one menu section should close the others.

**What:** inside the Desk on a computer the left pane stays on every page (the account page never makes a standard
page, so the framework hid the pane); the module list is rebuilt only when it changes (it was rebuilt every frame
while open, so no click landed: our own defect from P170); one foldable section open at a time, a module opening with
only the section of the page shown.

**State:** built (branch `p179/desk-pane-menus`, on P170); not yet on the test site.

**Acceptance:** on test, with real mouse clicks: every module in the list opens; the account page shows the pane;
opening a section closes the others; phones unchanged.

**Related:** P170, P153.

**4 December 2026, module homes (owner):** Accounts, CRM and Setup open their own home page, headed with the menu
name. Why: every other ERPNext module's home carries the module's name; Accounts showed "Accounting", which is
not in its menu (why ERPNext named it so is not known). Setup's home was "Home"; CRM opened on Lead. Display and
landing only (register FRAPPE-5). Tried on test with the new script swapped in; not yet deployed.

### P185 — The vendor page: everything about a vendor, and one dated history

**App:** erp · **Also touches:** mobile, mail, general, dms, drive · **State:** open (next release)

**Why (owner, 4 December 2026):** on a vendor's page, see the business done, their performance, our payment
performance, ledger, dues, credit stretch, pending orders, and their mail and chat. "lets not redo" what ERPNext does.

**Release order (owner, 4 December 2026: "lets keep 1 to 4 in first release ... rest in next release", "go"):**
first release: (1) phone approvals, kill switch and number check (P183, P184); (2) file storage in Drive and the
link page (P181, P182); (3) chat files and Drive in the app (P181, P73, P74, P86, P106); (4) mail, then ERPNext
attachments (P17, P20). Next release: (5) vendor page and history (P185); (6) letters (P21); (7) the combined
view by contact (P186). The owner: our server part starts on 5 December 2026.
The owner's earlier "yes" to a short phone version in the first release is replaced by this order.

**Already in ERPNext 16.60.0 (read in its source on 4 December; not yet seen on our sites):** the Supplier Overview
tab (net purchases against last year, purchases against payments by month, payable, overdue, advances, ageing,
delivery performance, open quotations, pending receipt and billing, overdue deliveries, recent transactions), ledger
and payables reports, frequently bought items, Supplier Scorecard, and the report "Payment Period Based On Invoice
Date". Customers have a similar tab.

**What we add:**
- average and longest payment delay; the most ever owed and the longest stretch; price against other vendors;
- links to Telegram thread, internal chat and Drive documents;
- mail: each person sees own and shared mail; chosen roles see all company mail with the vendor, each viewing
  recorded (owner: choice B);
- "History with this vendor": one list by date of mail, chat, Telegram, files, letters and ERP events, with filters,
  links to the originals, "Mark as key point" with a note, and a "Key points only" view; **no AI** (owner, "yes,
  start without AI"); people see only what they may already see;
- a short version on the phone, using ERPNext's own figures.

**Related:** P21, P178, P181, P186.
