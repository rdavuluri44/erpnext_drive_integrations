# Decide every upstream finding within the week

**Status:** in use from P130 (30 November 2026) · **Owner of this SOP:** operator (a person or an agent);
the owner for an accepted risk · **Last reviewed:** 30 November 2026

## Purpose

The daily upstream watch (P62) finds new releases, security advisories, end-of-life dates, licence changes, and
updates the TrueNAS server offers for itself and its apps. A finding nobody decides protects nothing: on 30 November
2026, 68 were open, among them a RustFS update and security fixes for the NAS's Tailscale, and none had been looked
at. Every finding that asks for action (hold, upgrade now, schedule) now gets a written decision within the set days
(`decide_within_days` in the watch's profile, 7 by default), or it becomes an alert.

## Who

- **Operator:** reads the finding, checks it, records the decision, and opens the work item for an upgrade.
- **Owner:** decides whatever is the owner's: accepting a risk, the order of upgrades, a licence change
  ([licence change](upstream-licence-change.md)).

## When

- At the start of every session, with the digest (working agreements: upgrade now first).
- When the watch alerts "no decision for N days" (a line starting `ALERT`, through the alert inbox, P72).

## Steps

1. **Open the finding** in the latest digest or weekly roll-up (on the test VM, the watch's output folder). Its id
   is on its last line ("Finding: `...`").
2. **Check it yourself** against the version we run: for an advisory, its affected range and fixed version (the
   advisory page, not the summary); for a release, its notes since our version; for a TrueNAS offer, the app's
   release notes and advisories. The watch reads the versions from the NAS itself; for anything else, the version is
   the pin in this repository.
3. **Record one decision** in `docs/upstream-findings.json`, by the finding's id (or the advisory's GHSA/CVE id):
   - `not affected` or `false positive`: say why;
   - `upgrade`: name the P item that carries it (security fixes first; NAS apps in one batch with a snapshot first);
   - `wait`: a P item and an `until` date, for a fix that does not exist yet or a release that is not out;
   - `mitigated`: a workaround is in place but the fix is not (for example a network limit while the fixed version
     breaks another app): a P item and an `until` date to look again at whether the fix can replace it;
   - `accepted`: only the owner, in writing (`by: owner`), with an `until` date.
   Every entry says what was `checked` (the source and the version reviewed) and the `reason`, so the record meets the
   working agreements' "check date, source link, exact version reviewed and disposition".
4. **Open the pull request** with the decision; the tests check that every entry is complete.
5. **Act on it:** an upgrade goes through the normal release rule (branch, test, merge, main, production); a wait is
   looked at again by its `until` date, when the watch shows it as undecided again.

## Checks

- The daily summary line says "N without a decision (M over 7 days)": M is 0 on a normal day.
- `status.json` on the test VM lists `overdue` as empty.

## Record

The decision file (public), the P item for each upgrade or wait, and the release record when the upgrade is done.

## When it goes wrong

- **A finding is wrong** (a range the watch cannot read, a version it got from the wrong place): record
  `false positive` with the reason, and open a P item to fix the watch if it will recur.
- **The NAS cannot be read** ("TrueNAS versions" under sources that failed): the hand-typed versions in the profile
  are used meanwhile; fix the key or the address the same day, because those versions go stale.

## Private companion

None needed: the findings, versions and decisions are public; the NAS's address and key stay on the test VM.
