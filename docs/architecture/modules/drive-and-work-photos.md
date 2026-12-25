# Drive and work photos (`drive`, `drive-store`)

Guide: [Drive and work photos](../../guides/drive-and-work-photos.md). SOPs:
[spaces and access](../../sop/drive-spaces-and-access.md), [the photo store's account](../../sop/photo-store-drive-account.md).

## What it does for a person

They open the company's files in the Desk, and take site photos in the app that land in the project's folder by themselves.

## Entry files

`integrations/drive/workspace.js` and `integrations/drive/mail-picker.js`; `drive_store/api.py`, `drive_store/drive.py`
(the few calls to Drive), `drive_store/guards.py`; in the app `DriveFiles.kt` (core) and `ServerFiles.kt`.

## Server functions

`drive_store.api.upload_photo`, `drive_store.api.photos`, `drive_store.api.photo`, `drive_store.api.files`,
`drive_store.api.file`.

## Records

`Drive Photo`, `Drive Project Space`.

## Kept on the phone

Files the person opened, until the wipe.

## Roles

A photo is seen by the site's people, the same rule as attendance. In Drive itself a space's members see it.

## Rules that must not be broken

- The phone never talks to Drive for photos; the business system does, with an account of its own (P74).
- Nobody deletes a work photo (P74).
- Receipts, bills and scans go to the documents app, not here (P74).

## Tests

`tests/test_drive_store.py`, `tests/test_mail_picker.py`, `tests/test_downloads_to_drive.py`,
`tests/test_drive_open_dialog.py`, `tests/test_drive_recent.py`; in the app `DriveFilesTest.kt`, `ServerFilesTest.kt`.

## What breaks if you change it

- **`Drive Photo`:** its fields are part of the contract.
- **`drive_store/drive.py`:** file links, files in chat and files on records go through the same account.
- **A space's folder names:** links and photos already stored point at them.
