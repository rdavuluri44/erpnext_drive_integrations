# DMS: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 2 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# DMS: P items

Paperless document management and the Drive-to-Paperless processing worker.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P20 — Paperless document links on ERP transactions

**App:** dms · **Also touches:** erp · **State:** open

**Owner, 4 December 2026 (first release, step 4, after mail):** files attached to ERP transactions follow the one-home
rule of P181: kept in Drive, processed by Paperless where they are documents, linked from the transaction; a file
sent out goes as a link (P182) unless legally required in full (P17).

**Status:** revised integration work pending; replaces the former direct object-storage/S3 task. Paperless and the Drive processing worker are already deployed, but the read-only ERP schema audit found no DMS/Paperless transaction-link fields.

Keep authoritative scans/OCR in Paperless and associate stable document IDs/links with ERP transactions through permission-checked upload/select/link flows. Agree eligible document classes, fields, shared references, retry/processing status and access/revocation behavior. Preserve historical associations and originals until any migration is copied, verified and accepted. Existing Drive originals are not deleted by this plan. Test previews, exports/printing/email dependencies and consistent ERP+DMS recovery. See [revised transaction design](../roadmap.md#6-erp-transactions-reference-paperless-documents).

### P114 — DMS inside the Desk: its header band and logo removed

**App:** dms · **Also touches:** portal · **State:** in progress

**Status:** built on a branch and on the test site (same pull request and receipt as P111), 28 November 2026; **not on production**. Earlier status: recorded 28 November 2026 (owner, with a screenshot of the test site); **nothing built**. Not ranked yet.

**What the owner asked for**
- Inside the Desk, the DMS's green header band goes, together with its logo, and the Desk's top bar (P111) takes
  that place, **if the licence does not forbid it**.
- The band's Upload button goes with it and is **not** replaced: the dashboard has its own upload box, and files
  can be dropped on any page.
- The band's search and bell are replaced by the universal ones (P111); its user menu by the Desk's user button.

**To check before building:** what Paperless-ngx's licence (GPL-3.0) and notices require us to keep visible, and
whether naming it with its version in About (P111) covers it. Under P112 the DMS is not opened on its own, so
there is no separate case to design.

**Records:** register entry for the overlay on the DMS's screens, in the same pull request (see P111).
