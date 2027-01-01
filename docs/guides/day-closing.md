# The day closing of papers

P417. Built, not on the test site yet. The attendance of the day before has its own list: [Field attendance](field-attendance.md), "The daily attendance closing".

## What it is for, and who uses it

Every morning the papers of the day before that are not finished are listed, to be settled by noon. A paper that comes late is still taken for 5 days and is marked as late.

- **The people chosen for a type of paper** see its list. Who they are is **not decided**: every type starts empty, and then nobody sees it and nobody is told.
- **Everybody who enters papers** meets the limit of 5 days. **Administrators** set the hours and the limit, and choose who sees the list.

## Setting it up from scratch

1. In **Phone App Settings** check: `day_closing` yes, `attendance_closing_from_hour` 9, `attendance_closing_head_hour` 12, `late_save_max_days` 5, `closing_next_working_day` no.
2. Only if that last one is yes: the company has a holiday list; without one every day is a working day.
3. Open **Unfinished Paper Type**. There are five records: Leave Application, Purchase Receipt, Purchase Invoice, Sales Invoice, Payment Entry. Each says "Nobody sees this list yet."
4. Once the owner has decided who sees a type, add those roles under "Roles that see them", and the department the papers belong to. ERPNext's papers carry no department; a leave has the person's.
5. Check: leave a payment as a draft today. Tomorrow after 9:00 a person with the role finds it in **Unfinished Paper** and gets one notice; a person without the role finds nothing.
6. Check: a payment with a posting date of six days ago is refused.

## The workflow

1. **From 9:00** (later when a night shift of yesterday ended later than 7:00: two hours after its end, the time the phones need) the unfinished papers of yesterday and of any day since the list was switched on
   are listed. Each person who is to see them gets one notice: "3 papers are not finished." It names no person and no amount.
2. **Until noon** they are finished or deleted. A row settles by itself within 15 minutes; nothing is ticked off.
3. **At noon** the same people are told once what is still open. The row stays until the paper is settled.
4. **A goods receipt** that waits for its inspection is listed as **Waiting**. Nobody is told of it again at noon.
5. **A paper of yesterday entered after noon** is marked **Entered late**; a paper of a closed day that is cancelled or corrected is marked **Changed late**. Both can be filtered in the lists of ERPNext.
6. **After 5 days** a paper is refused: "Posting Date is more than 5 days ago. Use today's date." The sentence names the date as the form does. A goods receipt that was
   taken in at the gate (P418) says "Arrival Date is more than 5 days ago. Ask the person who may correct it.", so that nobody writes a false arrival.

**Drafts from before the update.** A draft that is older than 5 days on the day of the update can be opened, changed and saved as before. When it is submitted, the sentence above says what to do: tick "Edit Posting Date
and Time", set today, submit. The vendor's own date (`bill_date`) stays. A goods receipt is submitted with its arrival date, however long ago.

## The rules (logic)

| Rule | Who, when |
|:--|:--|
| Each department has a list in the morning of what is not finished for yesterday, settled by noon | owner, 30 December 2026 |
| A late paper is taken for 5 days and shown as late; the limit is a setting | owner, 30 December 2026 |
| Production reports are not in this version | owner |
| A goods receipt may wait for its inspection: its age counts at its first entry only | owner, 30 December 2026 |
| The limit is for what a person types, not for what the system makes | chosen with the build |
| A day is settled by noon of the next day | owner, 30 December 2026 |
| A wrong arrival date is put right also after 5 days, by the role that may, with a reason that is logged | asked for with the build (P418) |
| Goods that come into a receipt which had only a service count as entered on that day | settled with the build (P418) |
| A person sees only papers they may open, also when their role is chosen | chosen with the build |
| Nothing from before the day the list was switched on is listed | chosen with the build |

**Not decided yet.** Each is one setting or one place, and the default is a proposal:

| Question | Now | Where |
|:--|:--|:--|
| Who sees which papers | nobody | Unfinished Paper Type, "Roles that see them" |
| How long HR may enter a missing day | until payroll is done | `attendance_closing_hr_until` |
| Who closes Saturday when Sunday is off | noon of the next day, Sunday too | `closing_next_working_day` |
| A vendor's late bill | counts by its posting date, the day it is entered; the vendor's date is free | `rules.KINDS` |
| Papers that bring no material | treated as every other paper | `rules.KINDS` |
| Cancelling or changing a paper of a closed day | allowed, and marked | `service.cancelled`, `service.check` |
| Month end and payroll | Journal Entry has no limit, so a payment can still be booked with an old day that way | `rules.KINDS` |
| A leave of a day long ago | no limit | `rules.KINDS` |
| A payment or bill that was entered in time and is approved after day 5 | refused until its posting date is today; who may approve but not change it asks the person who entered it | `rules.must_be_young` |

**What passes the limit,** and where it is tried (`tools/new_site/papers.py`, unless named):

| What | Why it passes | Tried |
|:--|:--|:--|
| Depreciation, deferred income, payroll, month end | they are Journal Entries, which have no limit | "a journal entry has no limit"; the jobs themselves are not tried |
| The system's own jobs (repeated papers, stock posted again) | they run as the built-in Administrator and answer no request; posting stock again saves no paper | "the system's own job"; those two jobs themselves are not tried |
| Matching an old payment with an old invoice, and taking it apart | the papers are not saved anew | both |
| Cancelling | never refused, marked | yes |
| A corrected copy that keeps its day and its customer or supplier | it is no first entry; the server looks the cancelled paper up; marked | yes, saved and then submitted; with another old day or another party it is refused |
| A wrong arrival date that is put right | `allow_old_day`, called after the role and the reason are checked | yes, and that it is refused without |
| A return | it carries its own day, today | yes; typed with an old day it is refused like any paper |
| Data import and opening bills by an administrator | the start of the books. ERPNext keeps "Is Opening" on bills only, never on an ordinary payment: old payments come by Data Import. An accounts manager who uses ERPNext's Opening Invoice Creation Tool is refused: an administrator does it | yes, and that others keep the limit |
| A till's bills put together by ERPNext | they carry the till's day; known by a mark only the server gives | not tried; that a request which sends `is_consolidated` is refused, is |

**Known limits.** A paper nobody has started is not seen; the goods that came and that nobody entered join when the gate keeps arrivals. Journal Entry, POS Invoice, Subcontracting Receipt and Stock Reconciliation can carry any day. A draft that is deleted and entered again is a new first entry. A payment
made from an old bank line keeps that line's day and is refused after 5 days; give it today's. Days can not be confirmed by hand. A run lists at most 500 papers of a type; the next one goes on.

## In the code

- `erpnext_drive_integrations/day_closing/`: `rules.py` (types, age, noon, texts), `service.py` (`check`, `cancelled`, `allow_old_day`, `count_as_new`, `run`, `is_late`, `query`, `has_permission`), `setup.py` (the marks, the records, the index).
- `custom_hr/closing_rules.py` and `custom_hr/attendance_closing.py`: the morning, the noon and the days off, shared with the attendance list.
- Refusal codes: `too_old_to_post` (a paper), `too_old_to_enter` (HR's entry, only while that setting is `limit`).
- Records: Unfinished Paper (the server writes it, everybody else only reads), Unfinished Paper Type (administrators; its changes are kept), Unfinished Paper Role.
- On the papers: `custom_entered_late`, `custom_changed_late`; read-only, set by the server whatever the page sends.

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `day_closing` | yes | yes or no | administrator |
| `closing_next_working_day` | no | yes or no | administrator |
| `attendance_closing_hr_until` | payroll | payroll or limit | administrator |
| `late_save_max_days` | 5 | 1 to 30 | administrator |
| `attendance_closing_from_hour` | 9 | 5 to 11 | administrator |
| `attendance_closing_head_hour` | 12 | 12 to 23 | administrator |
| `attendance_closing_hours` | 2 | 0 to 12 | administrator |

## SOPs and related guides

[The unfinished papers of the day before](../sop/unfinished-papers.md), [The daily attendance closing](../sop/daily-attendance-closing.md), [Field attendance](field-attendance.md). Work items: P417, P416.
