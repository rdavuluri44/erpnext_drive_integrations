# Server parts only the phone app uses (`phone-app-server`)

Guides: [phone app](../../guides/phone-app.md), [inviting and onboarding](../../guides/invite-and-onboard.md),
[checking a mobile number](../../guides/number-verification.md), [reports from phones](../../guides/test-phone-reports.md).
SOPs: [app key and re-key](../../sop/app-key-enrolment-and-rekey.md),
[number check](../../sop/number-check-and-sms-receiver.md), [reports from phones](../../sop/test-phone-reports.md).

## What it does for a person

They ask for access, prove their mobile number and see their figures on the first page. If the app fails, a report reaches us
without their help; a test version also sends one when a red error sentence shows.

## Entry files

`phone_app/signup.py` with `phone_app/signup_rules.py` and `phone_app/signup_authentik.py`, `phone_app/mobile_signup.py`
(the calls), `phone_app/number_check.py`, `phone_app/vendor_check.py`, `phone_app/cockpit.py`, `phone_app/home.py`,
`phone_app/crash.py`, `phone_app/test_reports.py` with `phone_app/test_report_rules.py`; in the app `SignUp.kt`, `NumberCheckScreen.kt`, `CockpitCards.kt`,
`Crashes.kt`, `PhoneReports.kt`.

## Server functions

`phone_app.mobile_signup.request`, `phone_app.mobile_signup.approve`, `phone_app.api.cockpit_cards`,
`phone_app.api.app_home`, `phone_app.api.number_check_start`, `phone_app.api.number_check_receive`,
`phone_app.api.report_crash`, `phone_app.api.upload_test_report`.

## Records

`Phone Sign-up Request`, `Phone Sign-up Settings`, `Phone Number Check`, `Number Check Receiver`, `App Crash Report`,
`App Crash Settings`, `Cockpit Settings`, `Cockpit Card`.

## Kept on the phone

The sign-up's request until it is answered; a crash report and phone reports until they are sent. No figure of the Cockpit (P141).

## Roles

Anyone may ask for access; the project manager confirms, the admin approves. A receiver phone is named by the admin.

## Rules that must not be broken

- Two people let a new person in: one confirms the identity, one approves (P82).
- The figures are ERPNext's own cards, read as the person (1 December 2026).
- A number check proves control of the number, nothing more (P184).
- Crash reports hold no personal data and stay on our server (P150); reports from phones are read only by their reader (P331).
- A report a test version sends by itself at an error (kind `error`) is kept and counted apart from all others, gives its place
  first when the store is full, and has no picture where pay may show (P388).

## Tests

`tests/test_phone_signup.py`, `tests/test_number_check.py`, `tests/test_vendor_number_check.py`,
`tests/test_phone_app_cockpit.py`, `tests/test_app_home.py`, `tests/test_phone_app_crash.py`,
`tests/test_phone_test_reports.py`, `tests/test_phone_speed.py`.

## What breaks if you change it

- **`mobile_signup.py`:** a person without a key has no other way in; its calls are part of the contract.
- **`signup_authentik.py`:** presence, re-key and the kill switch use the same client of the sign-in service.
- **A new kind of report:** the server first, then the app. A server that does not know the kind refuses it for good, and the phone
  deletes the report.
- **`home.py`:** one answer for several places of the app; a slow part delays the first page.
