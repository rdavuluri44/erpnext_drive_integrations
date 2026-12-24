# SOP: The number check's receiver phones (P184)

**Purpose:** keep the phones that receive people's verification messages working. People verify their mobile number
by sending one SMS with a one-time code to one of a few receiving numbers. Each receiving number is a SIM in a
person's own Android phone, where our app hands the verification messages to the business system, which decides
whether they match. The phone decides nothing and keeps no code. There is one app for everyone: the receiver module
shows only on a phone the admin designated (owner, 5 December 2026).

**Who:** the **admin** designates the receivers and handles their alerts. Each **receiver** (the person whose phone
holds the SIM) keeps the app open and the phone charged. Who they are is in the private companion.

**Not in the present app version (owner, 23 December 2026):** the app no longer asks for Android's SMS permission,
because Google Play Protect then blocks its install from the download page. No phone can receive number checks with
this version: "Receive number checks" says so, the phone does not check in, and the admin gets the two alerts below.
A way without the permission is being looked at.
- **Switch every receiver off now, and add none.** A confirmed receiver that stays on is still named to people and, on
  the public page, to [vendors](vendor-number-check.md), when none is checking in; their messages to it are lost.
- With every receiver off, no number check starts. The project manager's list for the check
  [in person](number-check-in-person.md) then stays empty too: it shows a person only after the day's tries are used
  up, and no try can start. So with this version nobody's number is verified in the app.

**When:** when a receiver is added, changed or removed; at once when an alert about a receiver arrives; whenever a
receiver's phone or SIM changes, or the person leaves.

## Choosing the receivers (admin)
- Choose people who are at their desk or on site through the working day, with a reliable Android phone and good
  signal. An iPhone cannot be a receiver: it cannot read an incoming SMS, and the system refuses it.
- Use more than one: two or three share the load and stand in for one another. The limit is a setting
  (`number_check_receivers_max`, default 5).
- Tell each person what it means, and get their agreement: **only messages that contain our word (`VERIFY`) leave
  their phone.** Their bank, family and other messages are never read by the app's server side and never leave the
  phone. The number will be shown to colleagues who verify their own number.
- A receiver gets no authority from it: they approve nothing and see no one's data.
- **Vendors use the same receivers:** a vendor who verifies a number on the public page sends their text to one
  of the confirmed receivers, chosen as for staff ([vendors' number check](vendor-number-check.md)). There is no
  separate tick for outsiders (owner, 6 December 2026): the number is not published anywhere, a vendor sees it
  only as the address of the text they send.

## Adding a receiver (admin, with the person)
1. The person has the app on their own key phone and is signed in.
2. In the Desk open **Number Check Receiver**, add a row: the person, and the mobile number of the SIM in that
   phone, with the country code. Save. The state shows "Waiting for its test message". The system gives the person
   the role SMS Receiver by itself; nobody gives it by hand.
3. The person opens the app. The receiver module shows; they allow it to read SMS when Android asks, and switch off
   battery saving for the app as the app asks. At this first sign-in the app registers the phone's own receiver key
   by itself (made inside the phone, it never leaves it); every message the phone hands over is signed with it. If the
   app says the key could not be registered, the phone failed the hardware check: use another phone.
4. In the Desk press **Show the test message** on that row, and send that text as an SMS to the number, from any
   phone.
5. Within a minute the row shows **Confirmed**. Only now is the number given to people. If it does not: see "When
   it goes wrong".
6. Record the receiver in the private companion (who, which number, since when).

**From the admin's phone (MD-2, 10 December 2026):** steps 2 and 4 can be done in the app's admin screen instead of
the Desk: add the person and the number with a reason, then show and send the test message. Removing a receiver there
switches it off, with a reason; its role goes with it. A receiver added again waits for its test message again. Each
change is in the Activity Log (subject `number-check-receiver`). The list there shows each number by its last four
digits and marks a receiver that has gone silent.

## What each receiver does
- Keeps the app installed, signed in and allowed to run in the background; keeps the phone charged.
- Does not answer or forward verification messages by hand; the app does it.
- Tells the admin before changing phone or SIM, going on leave, or travelling without signal.

## When an alert arrives (admin)
Each receiver's phone checks in every few minutes (`number_check_receiver_beat_minutes`, default 5), with its
battery level. The system sends each new check to the receiver that is checking in and in the best shape, taking
turns.
- **"A number check receiver phone is not checking in"** (a warning; the daily summary): one receiver missed three
  check-ins. The others stand in. The alert names the number and what its battery last said. Ask the person: phone
  on and charged, data on, app open and signed in, battery saving off for the app. It closes by itself at the next
  check-in.
- **"No number check receiver phone is checking in"** (critical; mailed at once): nobody can verify a number by SMS
  now. Get one receiver back first; meanwhile tell the project managers, who verify waiting people
  [in person](number-check-in-person.md).
- A message that arrived while a phone had no data is handed over when the data returns and counts from when it
  arrived, so people who sent in time are still verified.

## Changing or removing a receiver (admin)
- **Leave, travel, a phone in repair:** switch the row **off**. Switch it on again afterwards; it stays confirmed.
- **A new SIM or number, or another person:** change the row. It waits for a new test message (steps 4 and 5).
- **A new phone, same SIM:** the person re-keys their new phone as anyone does; then check that the row checks in.
- **The person leaves, or the role should end:** delete the row or switch it off. The system takes the role away
  and the receiver module disappears from their app. A leaver's row is removed on their last day
  ([leavers](leaver-offboarding.md)).
- Codes already sent to a number that was switched off are lost; those people start again.

## The phone is lost or stolen
1. The person tells the admin at once. The admin switches the row off, and the person's key is removed and their
   sessions ended as for any lost phone.
2. Nothing can be verified from a lost receiver phone: it holds no codes, and a code counts only when it comes from
   the number on the person's record, on the receiver the system named.

## When it goes wrong
- **The row stays "Waiting for its test message":** the SMS must be sent to exactly that number, and that person's
  phone must hand it over. Check the number, that the app is open in receiver mode, and that the test text was sent
  unchanged. A test handed over by another phone does not count.
- **"Only an Android phone can receive":** the person's registered phone is an iPhone. Choose someone else.
- **"This person has no phone registered for alerts yet":** they sign in to the app once, then add the row.
- **People say the SMS was sent but nothing happens:** look at the Phone Number Check record: "Wrong number" means
  it came from another number than the one on their record; "Expired" means it arrived too late.

## What is recorded
- The receivers, with every change (who, when), in Number Check Receiver.
- Each number check keeps which receiver it was sent to and what happened (matched, wrong number, expired).
- The alerts and their closing in the admin inbox.

## Not checked yet
- Whether a SIM's provider puts any condition on receiving verification messages on an ordinary SIM.
- The app's receiver module on real phones: staying awake for days, and the silent wake-up.
- A way to receive number checks without the SMS permission: it is being looked at.

AI-assisted by Claude Code.
