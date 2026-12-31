# Private copy of an unsaved form (`form-copy`)

## Purpose

When the sign-in ends before a person saved a form of the business system, they get it back after the next sign-in, still unsaved. The rules, the texts, the refusal codes
and what stays possible are in the [guide](../../docs/guides/desk-portal.md), "A form that was not saved comes back". Written with AI assistance (Claude).

## Contents

- `rules.py`: what a copy may hold and which types have none. No Frappe in it.
- `service.py`: who is asking, today's rights, the store, which copies count as lost, and everything that deletes them.
- `api.py`: the four calls of the person's own page. What is sent leaves the request before anything else runs, so no log has it.
- `doctype/unsaved_form/`: one row for a form in a window. No role has a right on it. It is written with plain SQL, never as a document.
- `../public/form-copy.js`: the page's side, in the business system's own pages.

## Requirements

Frappe Framework 16 on MariaDB, `custom-hr` (the setting), `portal-sso` (`session.js` says when the page leaves although nobody clicked).

## Reuse

Without our Desk the page asks by itself at its top. `www/place_holder.html`, block "P198-FORMS", is the Desk's question.

## Configuration

| Setting (Phone App Settings) | Default | Range |
|---|---|---|
| `unsaved_form_days` | 7 | 1 to 30 |

Feature switch `form_copy` in `cloud_features`, on by default; the deletion runs also while it is off. The hook `form_copy_left_out` names more types without a copy. The size, the
number of rows and of copies, and the 30 seconds are fixed: they are guards, not choices.

## Tests

`python -m unittest tests.test_form_copy`. `tools/form_copy_trial/` with the real Frappe and ERPNext and a browser runs on GitHub ("Unsaved forms").

## Licenses

AGPL-3.0-or-later, as the repository. It calls Frappe (MIT) and copies none of its code.
