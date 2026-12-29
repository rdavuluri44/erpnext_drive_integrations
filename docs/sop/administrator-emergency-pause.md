# Emergency pause of an administrator

**Status:** draft, applies when built (P398: the server's part is built; the phone app's screens are not) · **Owner of this SOP:** owner ·
**Last reviewed:** 25 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md).

## Purpose

An administrator's phone is stolen or their account is in wrong hands. Another administrator stops them at once, without waiting for the owner.
It is a judgement no code can make, and it must not become a way to settle a quarrel.

## Who

Another administrator, on their own key phone. Only the owner ends it. **The owner cannot be paused.** For everybody who is not an administrator:
[block a person now](block-a-person-now.md).

## When

An administrator's phone is lost or stolen, or something is done in their name that they did not do. Not for a disagreement: talk to the owner.

## Steps

1. Try to reach the administrator by phone, two minutes at most. Do not wait longer when harm is being done.
2. Pause them, with the reason (5 to 1,000 characters). They are signed out everywhere and refused at every request.
3. Call the owner, although the system tells them too.
4. **Their phone still counts for approving updates.** Take it off the same hour ([SOP](update-approval-phones.md), C).
5. If their phone was on the private network, remove it under Devices. If they administer the sign-in service or the control server, take that away there.
6. The owner looks into it and decides: lift the pause, or remove the administrator. For a lost phone:
   [lost phone](lost-phone-end-all-sessions.md), then a new key, then lift it.

## Checks

The list of administrators shows the person as paused, by whom and why.

## Record

The system keeps who, when and the reason. The owner writes the outcome into the private records.

## When it goes wrong

- **The wrong person was paused:** only the owner can lift it. Call them.
- **The phone key of an administrator of the sign-in service** is not suspended there: the step shows **failed** and the answer is `partly`. Finish it by hand: another
  administrator takes the person out of the administrators' group at the sign-in service and switches the account off. Chat by hand: [block a person now](block-a-person-now.md), step 3.
- **A step failed** (face phones, phone key, sessions, API key): the pause holds all the same, the person is refused at every request. Finish the step by hand as in
  [block a person now](block-a-person-now.md).
- **There is no owner yet (`no_owner`):** nobody could lift a pause, so there is none. Use [block a person now](block-a-person-now.md).
- **Nobody but the paused one was an administrator who can act:** the owner lifts the pause, or adds themselves as an administrator.
- **A paused administrator is needed to stop somebody who asks for ownership:** they cannot. Another administrator or the owner's old phone must.

## Private companion

How to reach the owner at any hour.
