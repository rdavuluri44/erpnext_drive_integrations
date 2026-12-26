# Help inside the Desk (P198, P347)

## Purpose

A person on a thin client or in our Windows client asks for help from the Desk. Someone above them, or an administrator, takes the
request and, after the person allowed it on the device itself, sees that screen inside their own Desk: view only, never a key or a click,
and only the pages the helper could open with their own sign-in. The workflow, every rule with who decided it, and the setup are in the
guide [help inside the Desk](../../docs/guides/support-help.md); the interface between the parts is section 17 of
`integrations/desktop-client/CONTRACT.md`. Development is assisted by AI agents (Claude Code).

## Contents

- `people.py`: who may help: everyone above the person by `Employee.reports_to`, else the administrators.
- `devices.py`: which device a session is on, from the proofs the ERP holds, and the key that device signs with.
- `requests.py`: the record's states, the locks, what the time does to a request, and the two jobs.
- `pages.py`: `may_show`, whether the helper could open a page themselves. Unsure is no.
- `api.py`: the Desk's calls, of the person and of the helper.
- `device_api.py`: the device's two signed questions, `view` and `answer`.
- `relay_api.py`: the relay's two questions, `redeem` and `still`, with the relay's own key.
- `doctype/help_request/`: who asked, and how the request is now. `doctype/help_attempt/`: one line for each time somebody took it: who,
  taken, allowed, over and why; never overwritten. No picture and no page name in either.
- `hooks.py`: the job every five minutes and the daily clean-up. Feature switch `support_help` in `cloud_features`, on by default.
- `../public/support_help/`: the helper's viewer in the browser: noVNC's core and our wrapper `viewer.js`.

## Requirements

- An approved thin client or Windows client with its signing key (P394, P198), and the private network.
- The support relay (`integrations/support-relay/`) for the picture. Without its key the requests work and `viewer` answers
  `not_available`.

## Reuse

`people.py` and `pages.py` stand alone: another feature may ask who is above a person, or whether somebody else could open a page.

## Configuration

| Setting | Default | Range | Who |
|---|---|---|---|
| `support_help_minutes` (Phone App Settings) | 60 | 5 to 60 | owner |
| `support_help_answer_seconds` (Phone App Settings) | 30 | 10 to 120 | owner |
| `support_help_wait_minutes` (Phone App Settings) | 10 | 1 to 60 | owner |
| `support_help_keep_days` (Phone App Settings) | 365 | 30 to 3650 | owner |
| `cloud_support_relay` (site configuration) `{"key": ...}` | none: no view | 32 characters or more, a secret | operator |
| the same, `"host"`: the relay's own name | empty: the Desk's name | a name below the Desk's, or beside it under the same parent domain; anything else: `not_available` and an entry in the error log | operator |

Codes: `bad_request`, `not_signed_in`, `already`, `device_unknown`, `nobody`, `too_many`, `not_allowed`, `taken_by_other`,
`not_available` (the Desk's calls); `bad_request`, `not_known`, `bad_proof`, `too_many`, `not_available` (the device's);
`not_allowed`, `not_available` (the relay's).

## Tests

`python -m unittest tests.test_support_help tests.test_support_viewer_page`. Not covered: Frappe's own permission code (faked here, the
rows are compared in a real SQL database), two database sessions at the same moment, and a real screen: check these on the test site.

## Licenses

- noVNC — MPL-2.0 — https://github.com/novnc/noVNC (copied, unchanged, with its licence files)
- Frappe Framework — MIT — https://github.com/frappe/frappe

This module's code was written with AI assistance (Claude Code); the maintainers review and test it before use.
