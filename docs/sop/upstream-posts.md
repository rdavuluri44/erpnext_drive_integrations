# Upstream posts, and following them up (I4)

**Status:** in use · **Owner of this SOP:** operator (person or agent) · **Last reviewed:** 1 December 2026

The workflow and its rules are in the guide [our changes upstream and our posts](../guides/operations-upstream-changes-and-posts.md).

## Purpose

We post the features we need and the fixes we find to the projects we use (owner, 25 November 2026), and a post is
only useful if someone reads the answer (26 November 2026). The list `docs/upstream-posts.json` carries every post
across agents and computers.

## Who

- **Operator:** posts and follows up. **Owner:** reviews each new post's link.

## When

- When we need a feature, or find a bug or a workaround in an upstream project.
- At the start of every session, the follow-up check.

## Steps

**A new post:**
1. Search the project's official channel for an existing request or bug; add to it rather than open a new one.
2. Write it without private details (client identity, hosts, addresses, people, private links, secrets), and say that
   AI assistance was used.
3. Post it, then give the owner the link.
4. In the same session, add it to `docs/upstream-posts.json` (date, link, what and why, the P item, the register
   entry, status, a log), and run `python3 tools/upstream_posts.py render`. A private security report goes in the
   private companion, never linked here.

**Following up (every session):**
1. Run `python3 tools/upstream_posts.py check --gh --record`.
2. Act on what is new: answer questions, test a fix, remove a workaround once a fix ships
   ([upgrade checklist](upgrade-checklist.md), step 6), and log each follow-up in the post's entry.
3. Add threads the account posted on that the list lacks.
4. Mark a post `stopped`, with the reason, only when we stop using that project.

## Checks

- `tests/test_upstream_posts.py` passes; every post has a log entry for each check.

## Record

`docs/upstream-posts.json` and its page.

## When it goes wrong

- **A post held a private detail:** edit or delete it at once, tell the owner, and treat it like client identity in
  public ([client-identity guard](client-identity-guard.md)).

## Private companion

Private security reports are in the private operations repository.
