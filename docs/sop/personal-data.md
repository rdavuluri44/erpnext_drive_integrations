# Personal data: one record for an administrator, a window for setting up or migration

**Status:** draft, applies when released (the server's part is built; the screens wait for their texts) · **Owner of this SOP:** owner ·
**Last reviewed:** 27 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md), "Personal data".

## Purpose

No administrator sees personal data. Sometimes one has to: to repair one record, or to set a company up and bring its data in. The system
cannot see whether the reason is good, whether the right records came in, or whether a file with personal data still lies on somebody's computer.

## Who

**One record:** the administrator asks, the HR Head answers; the owner answers when the record is about the owner or an HR Head. **A window:** the owner opens, the
administrator works and ends, the HR Head checks the result.

## When

- **One record:** something is wrong with one person's record and the HR Head cannot repair it.
- **A window:** the first setting up of a company with real data, or a migration.

## Steps

### A. Before the release that brings these rules

1. On the server, list the administrators who would lose a role that opens personal data:
   `bench --site <site> execute erpnext_drive_integrations.custom_hr.personal_roles.affected --kwargs "{'unconfirmed': True}"`. It changes nothing.
2. Show the owner the list **before** they confirm. No migrate takes a role while no owner has confirmed, also when an owner stands in the site config
   (`custom_hr_owners`). The roles come off the moment the owner confirms, and wait for the owner, who gives back on the phone the ones that are needed.
   The role HR Manager comes off every administrator then too, and does not wait. **Tell each of these people yourself** before the owner confirms.
3. Tell the person who runs Insights which reports stop (guide, "Personal data").
4. Make sure at least one HR Head is not an administrator **before the release**. An administrator who does HR's work today without the role HR Manager loses
   sight of the personal records at the migrate; who has both roles loses HR Manager when the owner confirms. Only an HR Head links accounts to employees. The owner links the
   HR Head's own record and the administrators' ([first day](hr-requests-for-someone.md)); the HR Head's account stands in Phone App Settings before that.
5. The order on the day: the release and its migrate; the owner confirms on the phone (one who does not stand in the site config is named first), and the
   roles settle by themselves. If the migrate prints "Roles
   of administrators were left as they are", the site has no confirmed owner yet: do that step, nothing else is needed.
   If it prints "settings from before show hidden personal values elsewhere", it changed none of them; the list also stands in the owner's record. For each one
   ask the person who made it what it is for, then remove it on the server.
6. **Before the release,** on the test site with this release and a fresh copy of production's data, list the company's own print formats, letter heads,
   notifications, mail templates and web pages that stop, by name and with the reason:
   `bench --site <site> execute erpnext_drive_integrations.custom_hr.personal_data.formats_that_stop`. It changes nothing.
   - `stops`: the text looks up personal data, a bank account or a booking while it prints, or uses a function it no longer has. Change it so that it
     prints the record it is given, or take it out of use, before production.
   - `print_one`: the command cannot tell. Print one record with it.
   A record type that is not on the list of what a text may read (`personal_rules.OPEN_MODULES`, `OPEN_TYPES`, `OPEN_TEXT`) stops it too.
   Show the list to the people who use them.
7. Count the public files of personal records: `bench --site <site> execute erpnext_drive_integrations.custom_hr.personal_data.public_papers`. The HR Head
   makes them private one by one (tick "Is Private" on the file).

### B. One record

Possible once the phone app has the page for it and `personal_record_answers` stands in the site config. Until then the HR Head does the repair (step 1).

1. Ask the HR Head to repair it first. Only if that does not help, the administrator asks for the one record and writes the reason.
2. The HR Head speaks to the administrator, then says yes with the fingerprint, or no. Is the record about the owner or an HR Head, also a hiring paper or
   a payroll run that lists them, the owner does this.
   - Nobody answers their own question, also not with a second account. If you know that two accounts are one person and the system let it through, tell the owner.
   - An administrator who also has the role HR Head cannot answer. Ask an HR Head who is no administrator.
   - No HR Head: nobody can answer. The owner gives a person the role HR Head first. Do not use a window instead.
   - **An investigation:** if the person must not hear of it yet, the HR Head asks the owner while saying yes, before the record is read; later is too late.
     Only the owner can agree. After 14 days the owner is asked again every day.
3. The administrator reads the record within the hour. At the first look the person gets a message: who read what, when, who approved it and why. So write
   the reason so that this person may read it. It closes by itself; the HR Head can end it earlier.
4. The owner reads the opened records in the Monday report and asks the HR Head about one they do not expect.
   Does the request say that the person has left, or counts as the one who asks? Check that with HR before you say yes: they will not be told.
   Does the report say that somebody could not be told? Their account was off or missing when the record was read. Ask the administrator why; the message goes out when
   the account is on again.
5. The person asks HR about the message: the HR Head explains. A record about several people (a payroll run) sends no message: the HR Head tells those people
   where it is needed. No message goes out during set-up, or about
   work inside a window (part C). A single record that was approved is always told, also while a window is open.

### C. A window

1. Agree with the owner: which administrator, which kinds of records (employees, leave, pay), how many days (7; 14 at most).
2. The owner opens it on their own computer, signed in with the key phone: Desk, Admin, "Open a window for data moving". Choose who, what and the days, write
   why, press "Continue on your phone" and scan the code with the app (Admin, "Confirm a change from the computer"). Check the name and the kinds on the phone
   before the fingerprint. The page then says until when it is open. "Already has an open window": end that one first.
   Until the app shows "Confirm a change from the computer" to every owner, the owner must be an administrator too for this step.
3. Bring the data in with Data Import. **Leave the columns "User ID" and "Create User Automatically" out:** a row with one is refused
   (`owner_only`). Afterwards the HR Head links the accounts, many at once with Data Import (update; columns ID and User ID). Keep the source files in one folder on one computer.
4. When finished, the administrator or the owner ends it the same day. Do not wait for the last day.
5. **Delete the source files** from the computer, the download folder and the recycle bin. The system cannot do this.
6. When it closes, the system sends every HR Head a message that asks them to check. They open ten people and compare names, pay and bank accounts with the source.
7. If more time is needed, the owner opens a new window.

## Checks

- After the end the administrator opens the list of employees and one payslip: name, department, phone and account show; the payslip is refused.
- The owner reads the week's report: the lines of the window carry its number.

### Checks on the test site

Not covered by the tests in the repository; do them before the first release and after every upgrade of Frappe, ERPNext, Frappe HR or Insights:

1. An administrator opens an employee: no date of birth, address, bank or pay, also not in the list's columns, a report, an export, the history at
   the bottom of the form and the attached files.
2. The HR Head sees all of that, saves an employee and runs a payslip. The HR Exec sees the personal part and no pay. The person sees their own.
3. The owner, while an administrator, sees what they saw before.
4. The administrator who sets up faces registers one face: only the picture just taken shows.
5. A window for pay: import two payslips, end it during a larger import, and see the import stop.
6. **An administrator with an employee record of their own:** Frappe limits such an account to that one employee (User Permissions). If the
   window shows them nobody else, the HR Head takes that User Permission off for the time of the window.
7. Sign in as the built-in Administrator with a password, a reset link and an API key: each is refused, and the owner hears.
8. An Insights query of the HR Head on payslips answers; the same query of an administrator is refused.

9. An administrator who is also an employee opens Attendance, Leave Application, Expense Claim, Driver, Activity Cost and Timesheet: only their own, also
   with the role Fleet Manager or Projects User. A person of the fleet or a project without administrator rights sees them as before. An approver sees those they decide.
10. An administrator opens Bank Account: no employee's. A person with Accounts User pays an employee as before.
11. The reports Employee Birthday, Shift Attendance and Salary Register: refused for an administrator, shown to the HR Head. A stock and a project report run.
    An HR Exec changes "User ID" on an employee, and uses "Create User": both refused; the HR Head does both. An outside auditor gets the role Auditor from the owner.
12. A person opens their own profile: birth date, address and pay details show. They correct their address there and load the page again: the new one shows.
13. Print a payslip, an invoice and an offer letter with the standard formats and with the company's own; send one of each by mail.
    A format with `frappe.get_all('Bank Account', 'party,iban')` in it is refused.
14. A workflow with a condition, an assignment rule and a notification about a business record still work.
15. The owner, as an administrator, opens the HR Head's employee record, clears "User ID", saves, sets it and saves; then `release_report` no longer lists
    it. The HR Head links two employees with Data Import (update), and both count.
16. The way back, once, on a copy: "If it goes wrong", last point.
17. An administrator merges a new, empty role into Accounts User, and two employees into one: both refused; two items merge. The HR Head merges two test employees.
18. A person with Purchase User only runs Accounts Payable: suppliers, no employees; with the party type Employee it is refused.
19. An HR Exec saves an office worker as Inactive without an account, and submits an Employee Transfer to another company ("Create New Employee Id") for a person
    with an account: the new record has the account, and `release_report` does not list it.
20. An administrator asks for a payslip: the HR Head is told, the owner is not. The HR Head says yes, the administrator reads it, and the next Monday report has
    one line for it. The same for the payslip and the hiring papers of the HR Head and of the owner: only the owner can say yes. An administrator with the role HR Head is refused.
21. With one Form 16 on the site: an administrator finds neither it nor a TDS Return, in a list, a report, an export or a link field, and sees no UAN on the employee. The HR Head reads
    all of it. Somebody with Payroll Manager from the owner makes and files as before.

21. An administrator opens the lists Presence Incident and Field Face Reregistration, and "Away-day incidents" on the phone: nothing there. The HR Head sees and decides them.
22. Give the HR Head of the test site a leaving date of yesterday, the account still on: within the hour the owner hears that there is no HR Head, and a question about a record finds nobody to answer; the owner and the HR Head get the sentence about the staff record, once. Empty the date again.
23. Give a test administrator a leaving date of yesterday and ask for the owner's new phone by the master password: that administrator still gets the warning and can stop it. The HR Head tries to change the leaving date of the owner: refused.

## If it goes wrong

- **The wrong kinds or person:** the owner ends it and opens a new one.
- **The administrator saw more than was needed, or a file is lost:** tell the owner and the HR Head the same day; note who and what.
- **A payslip mail was not sent:** the HR Head opens Email Queue, which shows them only mails about personal records, and presses "Retry Sending" (or "Send Now").
- **Back to the release before:** a migrate of the older release alone leaves administrators without rights it expects.
  1. End every open window.
  2. With this release still running: `bench --site <site> execute erpnext_drive_integrations.custom_hr.personal_data.way_back`. The rights of the
     administrators return, the personal fields open again, and it prints which roles wait for the owner. No migrate of this release after that.
  3. Put the older release on and migrate. Give the printed roles back by hand. The roles Owner Records and Records Window stay, without rights.
  4. From that moment administrators see personal data again: tell the owner and the HR Head before you start.
- **Wrong data came in:** what was imported stays. The HR Head corrects it; many wrong records need a new window.

## Records

Each question and window with its reason, person, times and end stays in Personal Data Case; what was opened stands in the record of what
administrators do.
