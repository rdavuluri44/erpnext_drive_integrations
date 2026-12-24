# HR acting for someone

**Status:** decided (owner, 16 December 2026; #383, P282; risk accepted: HR may change a person's mobile and mail, the person is mailed at once) · **Owner of this SOP:** HR · **Last reviewed:** 16 December 2026

The workflow and its rules are in the guide [HR acting for someone](../guides/hr-writes.md); every text is in
[the texts](../guides/hr-writes-texts.md).

## Purpose

Do a person's HR work for them when they cannot (no phone, on leave, asked at the office), without HR ever deciding
its own requests and with a record of who did what and why.

## Who

- **HR** (HR Manager, HR User): acts, on the key phone.
- **The person's leave approver:** decides a leave HR asked for.
- **Another HR person:** acts when the record is HR's own.

## When

The person asks HR (in person, by phone, in writing) to ask for leave, withdraw or cancel it, give leave days, mark
or correct an office day, or change their contact details.

## Steps

1. Open the person on the phone. If it says "This is your own record" or "This is the owner's record", stop: another
   HR person does it, or the owner.
2. Choose the act and fill it in. Write the reason the person gave, with where it came from (for example "Asked at
   the office, 16 Dec").
3. Sign with the fingerprint. Read the answer.
4. Leave: tell the person it waits for their leave approver. A new mobile: tell them to open More, Verify my number.
5. Without signal: leave the act on the phone; it sends by itself. Check the answer later.

## Checks

- The answer says done (not "kept on this phone").
- A contact change: the person got the mail "Your contact details were changed" at their old address.

## Record

The server writes each act with the reason in the Activity Log (`hr-phone: ...`). Nothing else to write.

## When it goes wrong

- **"You may not act for this person."** HR cannot read that employee in the company system: check the person
  exists and that HR has no "own Employee only" User Permission (guide, setup checklist 3).
- **"Payroll for these days is done"**: the day is paid; the owner decides, the pay is put right in the next payroll.
- **"This changed meanwhile"**: read the person again, then act on what is there now.
- **A field worker's day:** not here; use Attendance exceptions.
- **The person says they did not ask:** undo it the same way (withdraw, cancel, correct back), with the reason, and
  tell the owner.
