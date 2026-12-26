# The upstream watch, its findings, our copies of upstreams, and licence changes

How we learn every day what changed in the software we run (releases, advisories, end of life, licences), how
every finding gets a decision, and how we keep our own copy of exactly what we pin.

## 1. What it is for, and who uses it

- **Operator** (a person or an agent): reads the digest, checks and records each decision, opens the work items,
  runs the copy drill.
- **Owner:** decides urgent upgrades, accepted risks, the order of upgrades, and licence changes.
- **Admin:** sees the watch's and the copy job's results in the alert inbox.

## 2. Setting it up from scratch

1. **The watch, on a host without production credentials** (today the test VM): a read-only clone of `main`, the
   private profile from `deployment/upstream-watch.example.json` (versions of what is not in the repository,
   `exposure`, `ignore`, `truenas`, `decide_within_days`), an optional read-only GitHub token in a root-only file, the
   service and timer examples, and the alert sender installed first.
2. **What the storage server really runs:** a read-only API key for TrueNAS and its certificate fingerprint in the
   profile (`truenas`), so the watch reads the versions itself.
3. **The pins and their versions:** `deployment/upstream-watch.json` records the version behind every image digest
   and where each component publishes releases and advisories (a test fails when a digest changes without it).
4. **Licences we accept:** `deployment/licence-policy.json` (`suitable` by strength; `holds` empty).
5. **Our copies:** `tools/upstream_copies.py` daily on the test VM into a content-addressed store, synced to the
   versioned bucket `upstream-copies` that the job cannot purge, and a GitHub Actions run of the private repository
   pushing the same copies to a private container registry.
6. **Check at the end:** the first run writes a baseline; the copy store's `catalog.json` lists every pin.

## 3. The workflow

**Every day** the watch compares every pin with public sources only (GitHub releases and advisories, OSV.dev, NVD,
endoflife.date, Debian's madison for a Debian package we replaced with our own build, the CISA list of exploited
flaws) and writes a digest only when something is new, plus a weekly
roll-up. Each finding has severity, whether our version is affected, exposure, fixed version, release notes, a
workaround it may retire, and a recommendation (upgrade now, schedule, ignore). It never upgrades, commits or posts.

**At every session start**, the operator reads the latest digest and raises anything "upgrade now" before new work.

**Every finding that asks for action** (hold, upgrade now, schedule) gets a decision in
`docs/upstream-findings.json` within the set days ([SOP](../sop/upstream-findings-decisions.md)): not affected,
false positive, upgrade (with its P item), wait (with a P item and an until date), or a risk the owner accepted in
writing. An undecided finding past the days becomes an `ALERT` line and a warning in the inbox.

**An upgrade** is a normal change: branch, test, merge, `main`, production, walking the register of our changes
(see [upstream changes and posts](operations-upstream-changes-and-posts.md)).

**A licence change** ([SOP](../sop/upstream-licence-change.md)): read the licence file itself; a licence not on our
list is a **hold**: record it in `holds` with the last suitable version, make sure our copy of it is complete, and
open a work item to part ways (replace the tool or carry the last version). A stronger copyleft goes to the owner
before any upgrade.

**Every quarter:** pull a few copies back from both places and check their digests
([SOP](../sop/upstream-copies-restore.md)).

**Exceptions:**
- **A wrong finding** (a range the watch cannot read): record it as a false positive with the reason.
- **The storage server cannot be read:** the hand-typed versions are used, and the source failure is reported.
- **A copy fails its checksum:** use the other place; find why.
- **A pin has no copy:** run `tools/upstream_copies.py --only <key>` while the publisher still serves it.

## 4. The rules (logic)

- **A daily watch reports releases and flaws from public sources only; it never upgrades.** Decision log, "A daily
  upstream watch reports releases and flaws; it never upgrades (P62)" (owner, 21 November 2026): releases and
  advisories reached us only by chance.
- **Security fixes for what we run come before new features.** Owner (working agreements), after a high Frappe
  advisory was found a day late (decision log, "Security before features and deployments").
- **Every finding that asks for action gets a written decision within the set days; the watch reads what the storage
  server really runs.** Decision log, 30 November 2026, "Every upstream finding gets a decision; the watch reads what
  the NAS really runs (P130)" (owner): 68 findings had piled up undecided, and a hand-typed version hid four
  advisories.
- **Our own copy of everything we pin, in two places, never removed.** Decision log, 30 November 2026, "Our own copies
  of everything we pin, and a licence hold (P124)" (owner, "option C"): a fork is manual, on the same platform and
  copies only source. The servers keep downloading from the publishers ("option D" later, per app).
- **A licence change: stay on the last suitable version and part ways.** Same entry (owner, 30 November 2026). Read
  the licence file itself, not the label.
- **Upgrade checks fail loudly; the watch points every app with a workaround at its register entries.** Decision log,
  "Upgrade checks fail loudly on a changed upstream file, image or commit (P91)".

## 5. In the code

| Part | Where |
|:--|:--|
| Watch | `tools/upstream_watch.py` (`--output` outside the checkout, `--dry-run`; exit 0 fine, 3 finished with warnings such as a failed source or an overdue decision, 2 an urgent finding open, 1 the run broke; the unit counts 2 and 3 as a finished run), `deployment/upstream-watch.json`, `upstream-watch.service.example`, `.timer.example` |
| Storage server versions | `tools/truenas_versions.py` (websocket API, read-only key, pinned certificate) |
| Decisions | `docs/upstream-findings.json`, `tests/test_findings_decisions.py` |
| Licences | `deployment/licence-policy.json`, `tests/test_licence_policy.py` |
| Copies | `tools/upstream_copies.py` (`--store`, `--platform` default linux/amd64, `--push`, `--only`), `upstream-copies.service.example`, `.timer.example` |
| Tests | `tests/test_upstream_watch.py` |

**Settings:**

| Setting | Default | Range | Who changes it |
|:--|:--|:--|:--|
| `decide_within_days` | 7 | 1 to 30 | owner |
| `ignore` (false positives, with reason) | none | finding or advisory ids | operator, by pull request |
| `exposure` per component | from the catalog | public, tailnet, internal, build | operator |
| `holds` (component, last suitable version) | none | `licence-policy.json` | operator, owner reviews |
| Watch schedule | 06:30 daily, random delay up to 15 minutes | timer | via pull request |
| Copy schedule | 07:15 daily, random delay up to 15 minutes | timer | via pull request |

## 6. SOPs and related guides

- SOPs: [decide every finding](../sop/upstream-findings-decisions.md), [licence change](../sop/upstream-licence-change.md),
  [restore from our copies](../sop/upstream-copies-restore.md) (the first drill is still to run).
- Guides: [upstream changes and posts](operations-upstream-changes-and-posts.md), [release and promotion](operations-release-and-promotion.md).
- Work items: P62, P91, P124, P130.
