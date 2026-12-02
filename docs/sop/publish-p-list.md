# Publishing the public work list (I3)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The rules are in the guide [work items and records](../guides/operations-work-list-and-records.md).

## Purpose

The work list (P items) is kept privately and published here in full, with private identifiers replaced: never
shortened or summarised (owner, 21 November 2026). A copy that leaks a client's name, a host or a person, or that
silently drops a line, does harm either way.

## Who

- **Operator:** publishes. **Owner:** merges the pull request.

## When

Whenever a P item changes (new item, scope, state or priority), in the same session.

## Steps

1. Edit the item in its app list in the private repository.
2. Run the private `tools/p_index.py` to refresh the index.
3. Run the private `tools/publish_p_list.py` with this repository's `docs` folder as the target.
4. **Read its report:** every substitution is listed; the leak scan must be clean. It never removes or summarises a
   line, and refuses to publish when a private item number or a sensitive token appears.
5. Open a pull request here with the regenerated `docs/p-list.md`, `docs/p-list/` and `docs/p-closed.md`.

## Checks

- The leak scan is clean; the client-identity check passes on the pull request.
- Line counts match the private lists (nothing was dropped).

## Record

The pull request; the private handover notes it.

## When it goes wrong

- **The leak scan finds a token:** fix the rules or the text, never shorten the list.

## Private companion

The tools and the publication rules are in the private operations repository.
