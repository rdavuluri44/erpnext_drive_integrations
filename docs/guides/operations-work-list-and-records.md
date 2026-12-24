# Work items, the public work list, and the records that go with them

How planned work is organised in numbered P items, published in full in this repository with private details
replaced, closed when done, and tied to the decision log, the SOPs and these guides.

## 1. What it is for, and who uses it

- **Owner:** decides what starts and in which order, and merges the publication pull requests.
- **Agent or maintainer:** records each item, keeps its state, publishes the public copy, closes finished items.
- **Contributors:** read the public list to see the roadmap and the reasons behind it.

## 2. Setting it up from scratch

1. **The private source:** an index (`docs/pending.md`: how to use the list, the priority order, the by-app tables)
   and one list per app (`docs/pending/<app>.md`, `general` for platform and security) in the operations repository.
2. **The private publication rules:** which categories are replaced (organisation name, host names, IP addresses,
   server paths and rollback folders, mail addresses, people's names and third parties' internal products, business
   file names, links to private records).
3. **The public copy here:** `docs/p-list.md` (the index) and `docs/p-list/<app>.md`, and the closed log
   `docs/p-closed.md`.
4. **The decision log** `docs/decisions.md`, the SOPs `docs/sop/` and the workflow guides `docs/guides/`.
5. **Check at the end:** a test publication's leak scan is clean and its report lists every substitution.

## 3. The workflow

1. **Phone app only, before anything else:** the weekly Sunday plan (P300, `AGENTS.md`, "Phone app: one plan a
   week"): proposals (problem, then solution) reviewed by the owner's agent, agreed by the owner, the MD and both agents
   at the Sunday meeting; only then the P item. During the week, planned pull requests are merged by the owner's agent
   under the conditions in `AGENTS.md`; any change stops that and goes back to the owner and the MD.
2. **A new piece of work** becomes a P item before a pull request: why, what, how it is tested, what it depends on,
   and its state (open, in progress, blocked, parked, recurring, done, closed). Its home is one app; the `**App:**`
   line names the other apps it touches.
3. **Related items** (same module, stack or decision, or one depends on the other) are built on one branch, tested
   together and merged as one release; each keeps its own state.
4. **Every change to an item:** edit it in its app list, run `tools/p_index.py` (the index), then regenerate the
   public copy with the private `tools/publish_p_list.py --public-docs <this repository's docs>`, read its report, and
   open a pull request here for the owner.
5. **An item finished, redundant or irrelevant:** close it in the same session with `tools/p_close.py --finished` or
   `--item Pnn --outcome completed|redundant|irrelevant|superseded --reason "..."`; it leaves one line in the closed
   log, and numbers are never reused. Then refresh and publish.
6. **Every decision** goes into the decision log in the same change that implements it, into the SOP when it creates
   or changes a manual step, and into the workflow guide of that workflow.
7. **Commits, pull requests, release records and handovers** refer to the P numbers.

**Exceptions:**
- **The leak scan finds a sensitive token:** the tool refuses to publish; fix the rules or the text, never shorten the
  list.
- **It is unclear whether an item is public:** ask the owner before writing it.

## 4. The rules (logic)

- **Work is organised in numbered P items; related ones are taken up together.** Decision log, "Work is organised in
  numbered P items, related ones taken up together" (owner, 21 November 2026): continuity between sessions,
  contributors and agents without replaying conversations; a stack is changed and promoted once.
- **The P list is published in full, with identifiers replaced; never shortened or summarised.** Decision log, "The P
  list is published in full, with identifiers replaced" (owner, 21 November 2026).
- **Phone app: one plan a week, agreed on Sunday by the owner, the MD and both agents; full speed on it during the
  week, no detours and no additions; production stays with the owner.** Owner, 19 December 2026: "we sit together and plan once in a week. Sunday. like we'll have first of such meeting tomorrow / what we all agree, we go full speed and you both will work in synch and you do merges without asking me as long as you both agree and you dont have conflict / this way, we can plan 1 week at a time"; then
  "once agreed on a weekly plan, no detours and no additions. if any additional or change of plans, we stop auto mode and decide together again"; then "phone app only, production stays with me. go". Decision log, "Phone app: one plan a week" (P300). It builds on the earlier rule of the
  same day:
- **Phone app: a work item only when the owner and the MD both agree, after the owner's agent has reviewed the
  proposal; nobody works on it before.** Owner, 19 December 2026: "app's gone so much beyond the original plan / colleagues agent is aggressively building so much features i'm not aware of / best if we could discuss and agreed on the plan whenever theres a change"; then "its not like whose go / as far as mobile app is concerned, both has to agree before one p item is registered and anybody starts woring on it"; then "what the agent is proposing, review and think about any better ways of doing it / bring it to me of your agreemen or disagreement / then it goes to build"; and
  "this way we can consolidate our position, efforts and we will not drift off our objectives". Decision log, "Phone app: a work item only when the owner and the MD both agree" (P300).
- **The P list is organised by app.** Decision log, "The P list is organised by app" (owner, 21 November 2026).
- **Only open work stays in the list; numbers are never reused.** Decision log, "Only open work stays in the P list"
  (owner, 21 November 2026).
- **Every adopted plan change gets a decision-log entry in the same change.** Owner, 18 November 2026 (`AGENTS.md`,
  "Decision log").
- **Every decision-log entry names where a person finds it** (a `*Where:*` line: its SOP and guide, or "no manual
  step" with the reason). Owner, 1 December 2026 (P162; checked by P161): a decision only in the log is never read by
  the people who use the system.
- **The public repository carries the application's internal name, `erpnext_drive_integrations`.** Decision log,
  28 November 2026, "The repository carries the application's internal name (P113)": one name on GitHub, in the
  ERP's installed apps and in About; GitHub redirects the old address. No manual step after the rename; working
  copies use the new address.
- **Pull requests are reviewed by the [pull request review SOP](../sop/pull-request-review.md):** work item, overlap
  brief, another author's work accepted by name, the tested commit recorded. Working agreements (owner, 22 and
  29 November 2026) and decision log, 29 and 30 November 2026 (P123).
- **Opening, closing and publishing work items follow the [work items SOP](../sop/work-items.md):** P items public,
  PP items private, only open work listed, numbers never reused. Owner, 21 and 28 November 2026.
- **A standing session routine: read the newest handover and the priority list at the start, update the private
  records after every merge and production change, write a handover at the close.** Decision log, "A standing
  session routine, written into CLAUDE.md" (P59): a stack was missed in one promotion and an incident went
  unrecorded.
- **SOPs are written alongside the build.** Decision log, 26 November 2026, "Standard operating procedures are written
  alongside the build (P96)" (owner); design decisions about use are written into the SOPs in the same change
  (decision log, "Design decisions about use are written into the SOPs in the same change (P96)").
- **Every decision written down as a guide: workflow, logic, code.** Owner, 1 December 2026 (working agreements):
  without it, setting up becomes trial and error. These guides are that rule.
- **Every decision since day one is in its SOP** (owner, 1 December 2026: "not from today … we need to reflect all
  decisions in the SOP … I'll not remind you on this"; P162). Each decision-log entry carries a Where line naming the
  SOP or guide that holds it, or "no manual step: <reason>".
- **Every decision is checked for its record** (owner, 1 December 2026: "build the check"; P161).
  `tools/check_decisions_documented.py` runs on every push and pull request, forks included. A pull request fails
  when:
  - a decision entry it adds or changes names no SOP or guide in its Where line (or "no manual step: <reason>");
  - a named file is missing;
  - an SOP or guide it changes has an open point without a P item;
  - it changes behaviour without changing its SOP or guide, unless its description says "No doc change: <reason>".

  `--all` lists the older entries still to bring in (P162); when P162 is done, the check covers every entry.

## 5. In the code

| Part | Where |
|:--|:--|
| Public copy | `docs/p-list.md`, `docs/p-list/<app>.md`, `docs/p-closed.md` |
| Private tools (operations repository) | `tools/p_index.py`, `tools/publish_p_list.py` (`--public-docs`, `--report`), `tools/p_close.py` (`--finished`, `--item`, `--outcome`, `--reason`, `--dry-run`) |
| Records here | `docs/decisions.md`, `docs/sop/`, `docs/guides/` |
| The record check (P161) | `tools/check_decisions_documented.py` (`--base origin/<branch>` in a pull request, `--all` for the worklist), run by `.github/workflows/check.yml` |
| Session routine | `CLAUDE.md`, `AGENTS.md` |

**Settings:** none.

## 6. SOPs and related guides

- SOPs: [event receipts](../sop/event-receipts.md) (I1), [session records](../sop/session-records.md) (I2),
  [publishing the P list](../sop/publish-p-list.md) (I3).
- Guides: [release and promotion](operations-release-and-promotion.md), [branding and client identity](operations-branding-and-client-identity.md).
- Work items: P35, P59, P96.
