# The day closing of papers (`day-closing`)

## Purpose

Every morning the papers of the day before that are not finished are listed (leaves, goods receipts, invoices, payments), to be settled by noon. A paper that is too old is not
taken any more, and one that comes after its noon is marked late. The rules, who decided them and what is still open are in the
[guide](../../docs/guides/day-closing.md). Written with AI assistance (Claude).

## Contents

- `rules.py`: the types of paper, their age, noon and the texts. No Frappe in it.
- `service.py`: `check` at every save, `cancelled` at a cancellation, `run` every 15 minutes, `is_late(day, entered_at, company=None)` for reports, `allow_old_day(doc)` for a correction that has been checked, `count_as_new(doc)` for a receipt that gets its first goods, and who sees the list.
- `setup.py`: the two marks on the papers, one record for each type, the index of the payments.
- `doctype/`: Unfinished Paper (the list), Unfinished Paper Type (who sees which type), Unfinished Paper Role (its roles).

## Requirements

Frappe Framework 16, ERPNext 16 and Frappe HR 16 on MariaDB; `custom-hr` (the settings, the hours and the shifts of the attendance closing).

## Reuse

Another type of paper is one line in `rules.KINDS`; the next migrate makes its marks and its record.

## Configuration

| Setting (Phone App Settings) | Default | Range |
|---|---|---|
| `day_closing` | yes | yes or no |
| `closing_next_working_day` | no | yes or no |
| `late_save_max_days` | 5 | 1 to 30 |
| `attendance_closing_from_hour` | 9 | 5 to 11 |
| `attendance_closing_head_hour` | 12 | 12 to 23 |

In Unfinished Paper Type, for each type: listed or not, the roles that see it (empty: nobody) and its department. Feature switch `day_closing` in `cloud_features`, on by default.

## Tests

`python -m unittest tests.test_day_closing`. `tools/new_site/papers.py` tries it on the real Frappe and ERPNext on GitHub ("New site").

## Licenses

AGPL-3.0-or-later, as the repository. It calls Frappe (MIT), ERPNext and Frappe HR (GPL-3.0) and copies none of their code.
