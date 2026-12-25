# Setting up the owner, passing ownership on, adding and removing administrators

**Status:** draft, applies when built (P398: the server's part is built; the phone app's screens are not) · **Owner of this SOP:** owner ·
**Last reviewed:** 25 December 2026

The rules are in the guide [the owner and the administrators](../guides/owner-and-administrators.md).

## Purpose

The system lets only the owner decide who runs it. It cannot see whether the right person was named, whether the master password was written
down, or whether somebody holds the administrator role who should not.

## Who

The first administrator (the person who sets the system up), the owner, and later each new administrator. Meet in person for A and B.

## When

A: once per system. B: when ownership changes hands. C: when an administrator joins or leaves. D: when the owner's phone, mail or password changes.

## Steps

### A. The first owner

1. **The first administrator lists who holds System Manager,** service accounts too, and takes the role from everyone who should not have it.
   Do this before the release that brings these rules: afterwards only the owner can.
2. Check that the owner has an account, a key phone ([founding phone keys](first-admin-phone-key.md)) and a registered face.
3. The administrator names the owner on the phone. Read the name aloud together before the fingerprint. It is asked for once and ends by
   itself after 7 days.
4. The owner, on their own phone: confirms with the fingerprint and makes the master password. **The owner writes it on paper alone** and keeps it
   in a safe place, not with the phone. Nobody else sees it, the administrator neither.
5. The owner adds a recovery email **outside the company's own mail** and enters the code sent there. It must be a mailbox only the owner opens.
6. The owner accepts their registered face.
7. If the owner will also do administration, they add themselves as an administrator.

**A system that already names its owner on the server** starts at step 4 after the update. If several people are named there, the operator leaves
one first.

### B. Passing ownership on

1. The owner and the next owner meet. The next owner has an account, a key phone and a registered face.
2. The owner passes it on, on their own phone. The next owner does A4 to A6.
3. Until the next owner has confirmed, the present one stays the owner and can take it back.
4. Go through the phones that approve updates together ([SOP](update-approval-phones.md)): add the new owner's, remove the old one's.

### C. Administrators

1. **Adding:** the owner, on the phone, after the person has a key phone. Speak to them first.
2. **Removing:** the owner, on the phone.
3. **Stepping down:** the administrator, on the phone. The last one can leave only when the owner's phone is set up; the owner is then the
   administrator.
4. **After every removal or stepping down,** the same day: take the person's phone off the phones that approve updates
   ([SOP](update-approval-phones.md)), take them off "Who may view screens for support", and out of the sign-in service's and the control
   server's administrators. The system does none of these by itself.

### D. Changes of the owner's own

A new master password or recovery email: the owner, on their own phone, at any time. Destroy the old paper.

## Checks

- The list of administrators holds exactly the people expected.
- The owner's page shows that a master password, a recovery email and an accepted face are there.
- Once a year the owner looks whether the paper is still where it should be and the recovery mailbox still opens.

## Record

Date, who named whom, who confirmed, in the private records. **Never** the master password, the code or the recovery address.

## When it goes wrong

- **The wrong person was named:** the administrator takes the naming back before it is confirmed. After that only the new owner can pass it on.
- **"The owner's phone is not set up yet. Set it up first, then you can leave.":** do that first.
- **The server says that the record cannot be read** (`owner_record_unreadable`): [the last resort on the server](ownership-last-resort-on-the-server.md).
- **`role_profile`:** the person has the administrator role through a role profile. Take the profile from them first.

## Private companion

Who the owner and the administrators are; the date of the last yearly check.
