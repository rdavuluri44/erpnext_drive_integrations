# Signing in on a computer with two characters from the phone app (P422)

**State:** the server side is built; not released. Off by default. Until the phone app has its part, nobody can use it and the QR code works as before.

A person presses the button in the phone app and gives the fingerprint. The phone shows two characters. Computers of ours nearby that are signed out open a small field.
The person types the two characters at the one they mean and is signed in there.

## Workflow

**Every day**

1. In the phone app the person starts the sign-in and gives the fingerprint.
2. Each thin client and Windows client nearby that is signed out opens a field for 15 seconds.
3. The phone shows two characters. The person types them at one computer; the other fields close.
4. That computer is signed in. The phone says "Signed in on <PC>" with "Sign out".

**A locked thin client** opens the field only for the person whose session is behind the lock. A Windows PC keeps Windows' own lock.

**When it doesn't work**

| What happened | What the person sees | What they do |
|---|---|---|
| Wrong characters | The field closes: one try for each computer and start, three for each start in all | Start again on the phone |
| Nothing typed in 15 seconds, or the app's page was left | The field closes | Start again |
| No computer heard the phone in 30 seconds | The phone says so | Go nearer, or use the QR code |
| Several wrong codes lately at this computer or for this person | The phone asks "Sign in on <PC>?" before the sign-in | Yes, or No |
| Signed in on a computer that isn't theirs | "Signed in on <PC>" on the phone | "Sign out", then tell an administrator ([SOP](../sop/phone-code-misuse.md)) |

**People from outside** use the QR code of their own phone. So do iPhones until their app is out.

**The administrators** get an alert when the sign-in service no longer confirms its rules, when several wrong codes were typed at a computer, and when a person pressed No.

## Logic

| Rule | Decided | Replaced |
|---|---|---|
| The order is: tap, fingerprint, two characters, signed in. Nothing more is asked in the ordinary case | owner, 1 January 2027 | a page with the person's name first, and a question on the phone every time |
| The characters stand small on the phone and live 15 seconds | owner, 1 January 2027 | 60 seconds |
| The browser's own check of the computer goes away, **for this way only**. That the phone is near is still proven, by Bluetooth. The QR code keeps both checks | owner, 1 January 2027: "yes, the browser's check can go away for code sign-ins" | the rule of 25 and 26 November 2026 (P82) that every computer sign-in goes through the browser's own passkey check |
| A Windows PC is unlocked by Windows' own lock, not by this way | owner, 1 January 2027: "yes, keep Windows' own lock on Windows PCs" | an exception to "what changes on one client changes on the other", for unlocking only |
| The phone is asked first only after several wrong codes: 4 at a computer or 2 for a person in 30 days | owner, 1 January 2027: "yes, ask on the phone only after several wrong codes" | |
| A wrong code counts for every start the computer has open | ours | |
| A wrong code is forgiven when the same person is in at the same computer within 2 minutes. If other people's codes were live too, a person clears the computer once in 30 days only, so nobody covers guesses with their own sign-in | ours | |
| Somebody who uses another person's code commits serious misconduct | owner, 1 January 2027 | a technical hurdle for everybody |
| One computer sign-in for each person | unchanged | |
| A computer may match only starts that it reported itself, desk by desk | ours | |
| One try for each desk, not for each PC: the desks of one PC are different people's, and a neighbour's mistyping must not close their field. Three tries for each start is the limit however many desks or PCs there are, and the count over 30 days is for the whole PC | ours | |
| Who started it and who gave the fingerprint are the same person. The signed note names the person, and the sign-in service compares | ours | |
| "Not signed in" on the phone is true: however a start ends without success after the code was typed, a sign-in that did happen ends too. Only that one; a sign-in by QR code meanwhile stays | ours | |
| A locked thin client opens the desk only after the business system accepted its `unlocked`; otherwise it stays locked. Accepted is final: the phone never says "Not signed in" for that start afterwards. After "Sign out" on the phone the same end is no longer accepted | ours | |
| The switch can't be turned on, and the way closes by itself, while the sign-in service doesn't confirm all guards of today's sign-in, the rules of the phones' keys (P173) by name among them | ours | |

**What is actually exchanged.** The two characters only choose the computer. The app makes a secret number, proves the person to the sign-in service with the phone's key for the
hash of that number, and sends the number by Bluetooth only. The business system knows the hash, never the number. The sign-in service lets a browser in only when four things meet:
the fingerprint some seconds ago, the number heard near the phone, the business system's signed note for that one browser and that one person, and all guards of today's sign-in. None of the three sides can sign somebody in alone.

**What stays possible.** Somebody who reads the characters over the person's shoulder and types them first at another computer nearby is signed in as that person. The person sees the
wrong computer's name and presses "Sign out". Every approval still needs their own fingerprint. The owner accepted this on 1 January 2027; the [SOP](../sop/phone-code-misuse.md) says what follows.

## Code

| Part | Where |
|---|---|
| The business system's calls | `erpnext_drive_integrations/private_network/phone_signin.py` |
| The sign-in service's flows and rules | `integrations/authentik/phone-signin/` ([README](../../integrations/authentik/phone-signin/README.md)) |
| A sign-in that comes back after "Sign out" on the phone is refused | `portal/sso.py`, `on_session_creation` |
| The lists | "Computer Sign-in" and "Computer Sign-in Wrong Code"; never the characters, the number, a secret or a note |
| Tests | `tests/test_phone_code_signin.py`, `integrations/authentik/phone-signin/test_guards.py` |

**The calls** (`private_network.phone_signin.…`)

| Call | Who | What |
|---|---|---|
| `start`, `get`, `answer`, `refuse`, `sign_out` | the person, on their own key phone | begin; what the phone shows now, once a second; the question's answer; stop; end the computer sign-in. The app sends the number by Bluetooth only after `start` said ok. `start` sent again with the same number by the same person gets the same answer with the seconds that are left, and counts once; after the code was typed or the start is over, `too_late` |
| `offered` | anybody | whether the way is on, and the weakest Bluetooth signal |
| `heard`, `typed` | an approved computer, signed with its own key | it heard a phone; the characters typed there |
| `state` | whoever holds the secret of that field | how the start stands, and how it ended at the computer. With an end the answer has `accepted`: whether the phone now says "Signed in" or "Unlocked" |

**Refusal codes:** `bad_request`, `limited` (with `retry_after`), `not_allowed`, `not_available`, `not_proven`, `not_yours`, `too_late`, `wrong_code`. Turning the switch on is refused with `sign_in_service_not_ready`.

**Settings** (Phone App Settings; the owner only)

| Setting | Default | Range |
|---|---|---|
| `computer_sign_in` | no | yes or no |
| `computer_unlock` | no | yes or no |
| `computer_sign_in_wait_seconds` | 30 | 10 to 45 |
| `computer_sign_in_finish_seconds` | 30 | 10 to 60 |
| `computer_sign_in_starts` | 5 | 2 to 20 |
| `computer_sign_in_forgive_minutes` | 2 | 1 to 5 |
| `computer_sign_in_wrong_pc` | 4 | 2 to 20 |
| `computer_sign_in_wrong_person` | 2 | 1 to 10 |
| `computer_sign_in_answer_seconds` | 20 | 10 to 30 |
| `computer_sign_in_silent_seconds` | 5 | 3 to 10 |
| `computer_sign_in_signal` | -75 | -90 to -50 |
| `computer_sign_in_keep_days` | 90 | 30 to 365 |

Fixed: the 15 seconds, one try for each computer and start, three for each start, 30 days of counting. A computer that opened its field three times in 5 minutes with nothing typed stays quiet for a while; it counts that itself.

**Calls in a minute, fixed** (then HTTP 429): 600 for each PC or desk and for each field, counted after its signature or secret was right; 600 wrong ones for each address, counted apart, so a stranger
behind the same gate doesn't close the way for the PCs there; 30000 of each call for each address, against a flood.

**When the sign-in service doesn't answer** while a sign-in must end, a job asks again each second for 95 seconds. After that, and when the sign-in service finds no sign-in to end, the error log says
"a sign-in could not be ended for sure" with the row of the list; an administrator looks at that computer and, if needed, ends the person's sessions. For an unlock that came too late this line is normal: the desk stayed locked.

**A computer that never says how it went** is signed out after the finish seconds, when the phone or the computer asks; when neither does, by a job each minute, about 90 seconds after the typing at the latest.

**Clearing the count:** an administrator who looked into it deletes the rows of that computer or person in "Computer Sign-in Wrong Code".

## Setup checklist

1. The rules of the phones' keys (P173) stand on the sign-in service.
2. Release the business system; the switches stay at no.
3. Install the sign-in service's part as its README says, in that order. Its `check` must answer with an empty list.
4. Turn `computer_sign_in` on. It is refused while step 3 isn't complete.
5. Try it: one thin client, one Windows client, a wrong code, "Sign out", and a QR sign-in, which must work as before.
6. Turn `computer_unlock` on and try a locked thin client: the desk's work must still be there.
7. Tell everybody the rule of the [SOP](../sop/phone-code-misuse.md).

After every change of a flow, a policy or the sign-in service's version, run `check` again.

**The way closes by itself** when a guard of today's sign-in or a rule of the phones' keys changed or is gone, or when the login claim doesn't name `computer-signin`. The QR code is there meanwhile.
`check` finds more than that, for example a changed field or a changed stage of this way's own flows. Such a finding doesn't close the way: turn `computer_sign_in` off until `check` is empty again.

Written with AI assistance (Claude Code).
