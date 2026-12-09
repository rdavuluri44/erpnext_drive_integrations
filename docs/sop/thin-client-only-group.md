# The "thin client only" group: adding and removing a person

**Status:** applies once P193 is on production · **Owner of this SOP:** admin · **Last reviewed:** 9 December 2026

## Purpose

Members of the group sign in only on our thin clients (guide `docs/guides/thin-client-only.md`). Adding someone at
the wrong moment locks them out of their work; adding them without ending their sessions leaves the old ones open.

## Who

The administrator, on the owner's decision of who is in the group. Never an administrator account itself.

## When

When the owner names a person, and only once a thin client is on that person's desk and they have signed in on it
once. Removing: when the owner says so, or when the person no longer has a thin client.

## Steps

1. **Check the thin client:** the person's thin client is approved and online (the Devices page, or
   `headscale nodes list` on the control server) and runs an image with the sign-in gate (`tailnet.signin_address` in
   its settings).
2. **Add:** on the sign-in service's host, in `ak shell`, load `thinclient_only_access.py` and run
   `add_member(profile, "<username>")` with the production profile (private companion). It refuses an administrator,
   and it refuses when the group's rule is not in place. It ends the person's sign-in sessions and tokens.
3. **End the applications' own sessions** of that person: the business system (Session Defaults: the person's
   sessions, or `bench --site <site> destroy-all-sessions --user` equivalent from the private runbook), chat (the
   Matrix authentication service's sessions of that person), Drive (the person's app tokens), mail (app passwords).
4. **Tell the person:** from now on they sign in only on a thin client; other browsers and the phone app show
   "This account signs in only on the company's thin clients."
5. **Check:** the person signs in on the thin client (the Desk opens); a sign-in from another browser is refused.
6. **Remove:** `remove_member(profile, "<username>")`. They can sign in anywhere again at the next sign-in.

## Checks

`check(profile)` returns `[]` before and after; the person is in the group exactly while the owner wants it.

## Record

In the private records: who was added or removed, on whose decision, when, the sessions ended (counts), and the
check result.

## When it goes wrong

- **The person cannot sign in on the thin client:** the thin client has not joined the private network (its
  approval page shows), or its settings lack the gate. Remove the person from the group until the thin client works.
- **`add_member` refuses "the group's rule is not in place":** run `check(profile)`, then `apply` again; a new sign-in
  flow may have been added.
