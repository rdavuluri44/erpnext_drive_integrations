# Opening, closing and publishing work items (I6)

**Status:** in use · **Owner of this SOP:** whoever works (person or agent); the owner decides priority ·
**Last reviewed:** 1 December 2026

The rules are in the guide [work items and records](../guides/operations-work-list-and-records.md).

## Purpose

Every piece of work has one numbered item, so that sessions, contributors and agents continue without replaying
conversations, and related work is tested and released together.

## Who

- **Whoever works** opens, updates and closes items.
- **The owner** decides what starts, the order, and whether an item is P (public) or PP (private).

## When

When the owner asks for something new; when an item's scope, state or priority changes; when it is finished,
redundant or irrelevant.

## Steps

0. **Phone app: the weekly plan** (owner, 19 December 2026; P300; `AGENTS.md`, "Phone app: one plan a week"). Phone-app
   work is agreed once a week, on Sunday, by the owner, the MD and both agents. Proposals come in two parts (the
   problem or objective, then the solution), reviewed beforehand by the owner's agent (agree or disagree, the better
   way if any). The owner's agent writes the week's plan in the private records and opens a P item for each agreed
   piece, with an `**Agreed by:**` line naming the meeting. During the week the owner's agent merges planned pull
   requests without asking the owner when they are in scope, both agents agree, checks are green, its review has no
   blocker and nothing conflicts; anything else stops that and goes back to the owner and the MD. The developer's agent
   builds the app and the server side it needs; both agents review every pull request, and a disagreement stops the
   work and goes to the owner and the MD. Production releases stay with the owner.
1. **Which list** (owner, 28 November 2026): a **P item** for work in the public repository; a **PP item** for anything
   about accounts, clients, commercial matters or anything that must stay private. If unclear, ask the owner. PP work
   that needs a public change gets its own public-safe P item; public text never names a PP item.
2. **Open it** in the private repository, in the app's list (`docs/pending/<app>.md`; `general` for platform and
   security), with: why (quoting the owner and the date), what, how it is tested, related items, state.
3. **Refresh the index** (`tools/p_index.py`) and **publish** the public copy ([publish the P list](publish-p-list.md)).
4. **Work on it** on a branch; related items are taken up, tested and released together, each keeping its own state
   (owner, 21 November 2026).
5. **Write every decision** into the decision log (with its `*Where:*` line), its SOP and its guide in the same change
   (owner, 1 December 2026).
6. **Close it** when finished, redundant or irrelevant: `tools/p_close.py` moves it to the closed log
   (`docs/p-closed.md`) with one line; **numbers are never reused**; only open work stays listed (owner,
   21 November 2026). Refresh the index and publish again.

## Checks

- Every pull request names its item; every open item has a state.
- The public copy's leak scan is clean and its report was read.

## Record

The private work list and closed log; the public `docs/p-list.md`.

## When it goes wrong

- **Work started without an item:** open one at once and link the pull request.
- **A PP number appears in public text:** remove it, tell the owner, treat it like client identity.

## Private companion

The work lists themselves are in the private operations repository.
