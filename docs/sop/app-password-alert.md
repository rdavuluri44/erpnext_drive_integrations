# An app password was made

**Status:** draft, applies when P360 is released · **Owner of this SOP:** admin · **Last reviewed:** 29 December 2026

## Purpose

App passwords are not for people ([guide](../guides/app-passwords.md)). When one is made, an administrator finds out why.

## Who

An administrator. Not the person the alert names.

## When

At once, on the alert "App password made for ...", also by mail.

## Steps

1. **Read the alert:** for whom, by whom, when, and when it ends.
2. **One of our service accounts, and the work was planned?** Nothing more to do.
3. **Otherwise delete it:** in the sign-in service, Directory, Tokens and App passwords.
4. **Ask that person** by phone or face to face, not by mail or chat.
5. **They did not do it, or you cannot reach them:** [block the person now](block-a-person-now.md) and tell the owner. An administrator's account: the
   [emergency pause](administrator-emergency-pause.md).

**"App passwords have no short end any more" or "App passwords are not being checked":** tell the operator. The operator runs `check(profile)` of the
[tool](../../integrations/authentik/app-passwords/README.md) and looks who changed it.

**"App passwords today":** comes once, at the start. Delete each that belongs to no service account of ours.

## Checks

The app password is gone from the list. The alert closes by itself within a day.

## Record

For step 5: who, when, what was found, in the private records.

## When it goes wrong

Deleting it does not end what it already opened; that ends by itself, after one hour by default. Blocking the person ends their sign-ins at once.
