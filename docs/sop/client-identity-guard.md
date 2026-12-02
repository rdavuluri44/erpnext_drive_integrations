# The client-identity guard (J1)

**Status:** in use · **Owner of this SOP:** operator; the owner decides after a leak · **Last reviewed:** 1 December
2026

The workflow and its rules are in the guide [branding and client identity](../guides/operations-branding-and-client-identity.md).

## Purpose

A client's identity (every form of its name, domains, mail addresses, people, documents) and our own people's names
and mail addresses never enter a public repository. A check runs on every push and pull request, forks included, and
compares fingerprints, so the public repository never holds the list itself.

## Who

- **Operator** (and every contributor): checks before each push.
- **Owner:** keeps the private list; decides whether history is rewritten after a leak.

## When

- Before every push to a public repository.
- When a new client is added.
- When a leak is found.

## Steps

**Before every push:**
1. Search the diff for client identifiers and private details (hosts, addresses, server paths, mail addresses, names).
2. Check the author name and mail address of the new commits: a brand or neutral name and the account's GitHub private
   address, never a personal one.
3. Run `tools/check_client_identity.py` (the same check runs on the pull request).

**A new client:**
1. Add every form of its identity to the private list in the operations repository.
2. Run `python3 tools/check_client_identity.py --make` with the terms on standard input, and commit only the printed
   lines to `.client-identity-fingerprints`.
3. Check that a test text with a listed name fails the check.

**A leak** (a client identifier, or a personal name or address, reached a public repository):
1. Tell the owner at once.
2. Open a private work item.
3. Remove it from the current files, and stop the cause (a template, a tool, an account setting).
4. The owner decides whether the history is rewritten; stopping the cause does not remove what is published.

## Checks

- "Offline checks" pass on the pull request.

## Record

The private work item for a leak; the fingerprints file for a new client.

## When it goes wrong

- **A short name matches by chance:** names under 6 characters match only as whole words, so this should not happen;
  report it.
- **A client identifier, a real person's name or a business file's name is found in a public file:** tell the owner
  at once, replace it in the current files with an invented one in the same day, and open a private work item. The
  owner decides whether the git history is rewritten; so far (26, 27 and 28 November 2026) the owner chose each time
  to leave the history as it is and clean the current files only (decision log, P84).

## Private companion

The plain list of identifiers is in the private operations repository only.
