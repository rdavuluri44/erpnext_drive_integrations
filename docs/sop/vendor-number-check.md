# SOP: The vendor's number check page and public QR code (P184)

**Purpose:** let a vendor prove that a mobile number is theirs without our app, by sending one SMS from that phone
to one of our receiving numbers. It proves control of the number only: not identity, not authority to act for a
company. AI-assisted by Claude Code.

**Who:** the **purchase team** (the staff who invite vendors and review their requests) and the **admin** (who keeps
the receivers working, see [the receiver phones](number-check-receiver-phone.md)).

**Not with the present phone app (23 December 2026):** no receiver phone can hear the vendor's SMS with it. The admin
switches every receiver off ([the receiver phones](number-check-receiver-phone.md)); the page then says it is not
available right now. While a confirmed receiver stays on, the page still names its number, and the vendor's SMS is lost.
Use the call described under "When it goes wrong" meanwhile, and do not hand out the QR code.

**When:** when a vendor is invited, when the public QR code is printed or shown, and when a vendor says the check
does not work.

## Inviting a vendor
1. The invitation carries the vendor's mobile number (the field "invite mobile" of the onboarding record). The
   vendor's number is then accepted only if it is that number (`number_mismatch` otherwise).
2. Give the vendor the address of the page, `/verify-my-number` on the ERP host, or the QR code of that address.

## The public QR code
- The QR code leads to the same page. It gives no access to anything: the page only checks that a phone can send
  an SMS. Print it from the page address with any QR tool; it never changes unless the host changes.
- Do not put a vendor's number or a code in a printed QR code; the page makes the code.

## What the vendor does
1. Opens the page, types the mobile number of the phone in hand, presses Continue.
2. On a phone: presses "Open my messages" and sends the text as it is. On a computer: scans the QR code shown with
   the phone and sends the text. The SMS must be sent **from the number typed**.
3. The page says the number is verified. The code lasts ten minutes (a setting); the verified number can be
   attached to the vendor's onboarding record for an hour (a setting).

## When it goes wrong
- **"Different number":** the SMS came from another SIM than the one typed. The vendor starts again with the right
  number, or types the number of the SIM that sends.
- **"Too many tries":** the number or the internet address used its limits (settings). Wait, or use the next step.
- **A landline, a foreign SIM that cannot send to us, or no SMS balance:** a staff member of the purchase team calls
  the number, hears the vendor answer, and records in the onboarding record's notes: who called, when, what was
  seen. This is a call, not a verified number: the record's "verified mobile number" stays empty. (No in-person
  record for vendors is built yet; this stays a note.)
- **"Not available right now":** no receiver is confirmed, or the feature is off. Tell the admin; see the
  receiver SOP.

## What is recorded
- The check (the number, the times, the receiver used) in the Phone Number Check list, readable by the admin; the
  onboarding record's "verified mobile number", "verified on" and "verified how" once attached. Never the code.
