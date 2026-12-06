# Documents (DMS) and the document worker

## 1. What it is for, and who uses it

The **DMS** is Paperless-ngx (with Apache Tika and Gotenberg): OCR and full-text search over company documents,
opened inside the Desk. The **document worker** takes new files from Drive into the DMS, keeping who may see them,
and leaves a link back in Drive.

| Role | Uses it for |
|:--|:--|
| Enrolled staff | their own documents (personal Drive) and the office's shared documents, searched in the DMS |
| The office processor (one enrolled person) | the account through which the shared office space is processed |
| Admin | enrolment, groups, the worker's state, upgrades |

Receipts, bills and scanned documents go to the DMS first. Site work photos never do (see
[drive-and-work-photos.md](drive-and-work-photos.md)).

## 2. Setting it up from scratch

1. Deploy `deployment/stacks/dms.compose.json` (Paperless-ngx) with our Django app `cloud_session` mounted
   (`PAPERLESS_APPS`, `PYTHONPATH`), so the DMS follows the Desk's sign-in and sign-out.
2. Run `integrations/dms/bootstrap.py` in Paperless's own Django shell with a private enrolment profile: approved
   roles, groups and the worker's enrolment. Returned tokens are captured privately, never shown.
3. Deploy `deployment/stacks/processing.compose.json` (the worker, Tika, Gotenberg) with a configuration like
   `integrations/document-worker/config.example.json`.
4. Enrol each person with `tools/enroll_worker.py`: their Drive user ID and app token, their Paperless user ID and
   API token, and the office group. Name the shared office space (`office_space_id`) and the person whose
   enrolment processes it (`office_processor`).
5. **Never enrol the photo store's Drive account,** and give site people no write rights in project photo spaces.
6. **Check at the end:**
   - upload a PDF to a personal Drive folder;
   - within a cycle it appears in the DMS, owned by that person and tagged "ownCloud Personal";
   - in Drive it gets the tags `paperless` and `dms-<id>`, and a `.url` shortcut in a `DMS Links` folder next to it;
   - the same in the shared office space gives "ownCloud Office", visible to the office group.

## 3. The workflow

1. A person saves a document in their personal Drive or in the shared office space.
2. The worker polls each enrolled person's drives, using that person's own tokens:
   - **personal drives:** only through their owner's own enrolment;
   - **the shared office space:** only through the office processor;
   - **other project spaces:** skipped.
3. A new or changed file (by checksum) is sent to the DMS. A known file updates the same DMS document as a new
   version.
4. When the DMS finishes:
   - the document is tagged "ownCloud Personal" (owner only) or "ownCloud Office" (the office group);
   - a note on it names the Drive source;
   - Drive gets the tags and the `DMS Links` shortcut.
5. People search and open documents in the DMS inside the Desk; the Desk's search runs the DMS's own full-text
   search.

**Exceptions:**
- **A duplicate** is reused only within the same owner and the same sharing scope. A duplicate whose sharing
  differs stops with "manual review required", so a personal document never becomes shared by accident.
- **A failure** is retried later (from 1 minute, doubling, at most 1 hour). Its state survives restarts.
- **The worker never deletes in Drive and never writes the original file.**
- Files larger than `max_bytes`, or of types not on the list, are skipped.

## 4. The rules

- **One sign-in:** the DMS follows the Desk's sign-in and sign-out (register DMS-1, DMS-5).
- **A document keeps its owner's permissions;** shared documents only through the office group, read through the
  office processor's enrolment; a duplicate with a different sharing stops for review; the worker never deletes
  (built with the worker, 19 November 2026; recorded on 1 December 2026 as "The document worker keeps each
  document's owner", P162). SOP [document-worker-enrolment.md](../sop/document-worker-enrolment.md).
- **Project photo spaces stay outside the worker** (owner, 24 November 2026; decision "Work photos in each
  project's Drive space", P74).
- **The DMS inside the Desk** (owner, 28 and 29 November 2026; decision "Drive, the DMS and the editor after the
  owner's look", P111, P114):
  - the green header band is hidden;
  - Manage, Attributes and Administration are three drop-downs with the same look;
  - the version is plain text at the foot of the pane, with no update-check box (our upstream watch does that job).
- **Search:** the Desk asks the DMS to run its own full-text search (P53).
- **The document converter reaches the document system only** (P164; owner, 2 December 2026): Gotenberg shares a
  closed network with Paperless and its own helpers, and cannot reach mail, ERP, Drive, chat, sign-in or the internet
  (GHSA-3v3v-7mvv-p8cw; register GOTENBERG-1 and -2). A render that puts it anywhere else is refused.

## 5. In the code

| Part | Where |
|:--|:--|
| Sign-in adapter and the Desk look | `integrations/dms/cloud_session/` (`middleware.py`, `session.js`) |
| Set-up | `integrations/dms/bootstrap.py` (Django shell) |
| Worker | `integrations/document-worker/document-worker.py`; state in `/state/jobs.sqlite3`, health in `/state/health.json` |
| Tools | `tools/enroll_worker.py`, `tools/retarget_worker.py` (links after a test refresh) |
| Stacks | `deployment/stacks/dms.compose.json`, `deployment/stacks/processing.compose.json` |
| Tests | `tests/test_retarget_worker.py`, `tests/test_rebuild_templates.py`, `tests/test_desk_top_bar.py`, `tests/test_desk_signout.py` |
| Upstream register | DMS-1 to DMS-5 |

**Settings** (worker config, private):

| Setting | Default | Notes |
|:--|:--|:--|
| `files_url`, `paperless_url`, `paperless_public_url` | none | the addresses; private |
| `office_space_id` | none | the shared space processed as "Office" |
| `office_processor` | the first enrolled user | whose enrolment processes the office space |
| `max_bytes` | 41943040 (40 MiB) | larger files are skipped |
| `users[]` | none | per person: Drive and Paperless IDs and tokens, the office group |
| File types | PDF, images, text, CSV, Markdown, Office and ODF files, RTF, EML | fixed in code (`EXT`) |
| Folder depth | at most 20 | fixed in code |
| Retry | 60 s × 2^n, at most 1 hour | fixed in code |

## 6. SOPs and related guides

- SOPs: [document-worker-enrolment.md](../sop/document-worker-enrolment.md) (enrolling and removing people, the
  office processor, after a test refresh), [invite-a-user.md](../sop/invite-a-user.md) (joiner access),
  [leaver-offboarding.md](../sop/leaver-offboarding.md).
- Guides: [drive-and-work-photos.md](drive-and-work-photos.md).
- Work items: P53, P74, P111, P114.
