# The daily attendance closing

**Status:** built (owner, 29 December 2026; P416), not yet on the test site; the texts wait for the owner's review · **Owner of this SOP:** HR ·
**Last reviewed:** 31 December 2026

The workflow and its rules are in the guide [Field attendance](../guides/field-attendance.md) ("The daily attendance closing").

## Purpose

Nobody stays without attendance: for every worker without a mark, HR finds out what happened that day and enters it, with the reason.

## Who

- **HR Exec** of the site: enters. **HR Head:** enters at every site, and sees to what is still open.
- **Project manager** of the site: only looks, and answers HR's questions. They enter nothing.
- **Another HR person** enters the day of a worker of one's own team, or one marked or checked that day.
- **The day of an HR person** is entered by the HR Head; the HR Head's own by any other HR person. Nobody enters, changes or cancels their own.

## When

Every morning, for the day before, day and night shift together. The list is ready at 9:00, or two hours after the end of a night shift that ends later than 7:00.
Settle it **by noon**: what is still open then goes to the HR Head. After a late night shift the time until noon can be short. Both hours can be changed in Phone App Settings.

## Steps

1. On the computer open **Missing attendance** (Desk, Shift and Attendance).
2. **Missing:** ask the supervisor or the person what happened: worked, half a day, did not come, on leave.
3. Press **Enter**, choose the attendance, write the reason and who told you (for example "Worked, phone was broken; asked the supervisor") and press **Save**.
4. **On Leave:** choose the kind of leave as well. The leave approver decides it; until then the row says "Leave asked for".
5. **Waiting:** the mark is there and somebody has to decide it. Remind the engineer or project manager; you cannot enter it.
6. **Late mark:** a phone sent the mark after you entered the day. Compare the two. If your entry is right, press **Seen**; if the mark is right,
   press **Change** and enter it again.

## Checks

- The page says "Nobody is missing." or only rows that wait.
- **HR Head, once a week:** in the Attendance list, filter by "Entered by HR" and read the reasons. Many days for one site or supervisor means that
  marking does not work there.

## Record

The Attendance keeps who entered it and the reason; the row keeps when it was listed, when the HR Head was told and who saw a late mark. Write nothing else.

## When it goes wrong

- **"Another HR person enters this":** it is your own day, or you marked that worker. Ask another HR person.
- **"Nobody else in HR can enter this":** the owner or an administrator gives another person an HR role at this site, or names an HR Head.
- **"Payroll is done":** the day is paid. The owner decides.
- **Every entry of an HR person is refused**: their account may only open their own employee record. An administrator takes that
  User Permission off ([HR writes](../guides/hr-writes.md), setup checklist 3).
- **"This day waits for a decision first.":** see step 5.
- **"This changed meanwhile. Read it again.":** press Refresh and look at the row again.
- **Your entry was wrong:** press **Change** and enter it again with the new reason, until payroll is done.
- **A person is listed on every day off:** their holiday list is missing. Set it on the company or the employee; the administrators are told too.
- **A person is listed who does not work at the site:** their team or the site's member list is wrong
  ([teams](field-teams.md), [field project setup](field-project-setup.md)). Correct it; the day itself is still entered.
- **Somebody worked before they were put on the site's member list:** those days are not listed. Put people on the list before their first day; else HR records
  the days in the Attendance screen.
- **Somebody is listed every day although they work:** they have two employee records. Set the wrong one to Left.
- **No list yet at 9:00:** the site's night shift ended late; the list comes two hours after its end.
- **No list came:** ask the administrator to check that `attendance_closing` is yes in Phone App Settings and that the background jobs run.
