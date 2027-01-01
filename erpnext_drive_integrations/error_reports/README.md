# "Report error" (`error-reports`)

## Purpose

A person who is stopped tells the administrators with one button (P107). The rules, the calls and the state are in the [guide](../../docs/guides/report-error.md). So far this module holds the
grey rule: what of a picture, a sentence and a log may leave a device. Written with AI assistance (Claude).

## Contents

- `grey.json`: the rule as data, with examples and the result expected; every page of ours as open or private; the button words that may be drawn again.
- `grey.py`: reads it in Python. No Frappe and nothing of ours: the thin client carries it and `grey.json` unchanged.
- `grey.js`: reads it in JavaScript, for the Windows client and the Desk.

## Requirements

None.

## Reuse

Copy `grey.json` with one of the two readers. `sentence(text, private)`, `log(text)`, `private_page(page)` (`privatePage` in JavaScript) and `label(text)`.

## Configuration

None. What is private is no setting: nobody can switch it off.

## Tests

`python -m unittest tests.test_grey_rule` (needs Node.js). Not covered: names in a log line that nobody quoted and that are no mail address, number or amount.

## Licenses

No outside code.
