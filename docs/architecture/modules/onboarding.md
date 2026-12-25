# Vendors and answers from outside (`onboarding`)

Guides: [vendor page and view by contact](../../guides/vendor-and-contact-view.md),
[checking a mobile number](../../guides/number-verification.md). README: `erpnext_drive_integrations/onboarding/README.md`.

## What it does for a person

A vendor fills in their own details through one link, without an account. Someone outside answers a question or
reviews a document the same way. Staff see the answer on the record.

## Entry files

`onboarding/vendor.py`, `onboarding/amendment.py` (a later change), `onboarding/kyc.py` (the checks, without Frappe),
`onboarding/respond.py` (links and answers), `onboarding/schedule.py` (a project's plan), `onboarding/monitor.py` (does
outgoing mail work), `onboarding/access.py`; the open page is `www/respond.html`.

## Server functions

`onboarding.vendor.send`, `onboarding.vendor.save`, `onboarding.vendor.submit`, `onboarding.vendor.approve`,
`onboarding.amendment.send`, `onboarding.amendment.approve`, `onboarding.respond.open_link`, `onboarding.respond.answer`,
`onboarding.respond.reset_device`, `onboarding.schedule.get_schedule`.

## Records

`Vendor Onboarding`, `KYC Amendment`, `Response Request`, `Response Request Event` (the trail), `Response Rule`,
`Mail Check Settings`; the result is ERPNext's Supplier.

## Kept on the phone

Nothing; the pages open in a browser.

## Roles

Staff with a right on the record send; an approver decides on the key phone. The outsider has only their link.

## Rules that must not be broken

- A link belongs to one request and to the first device that opens it; staff can reset the device (`onboarding/respond.py`).
- After onboarding, details change only through a KYC Amendment (`onboarding/amendment.py`).
- A test copy gives the link to the sender and mails nobody, unless its own test mail is set up.

## Tests

`tests/onboarding/test_onboarding.py`, `tests/onboarding/test_respond.py`, `tests/onboarding/test_kyc.py`.

## What breaks if you change it

- **The link's form or its key:** links already sent stop working.
- **`respond.py`:** onboarding and amendments use its links too.
- **`kyc.py`:** the same checks judge new vendors and amendments.
