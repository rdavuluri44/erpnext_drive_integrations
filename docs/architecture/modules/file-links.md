# Links instead of copies (`file-links`)

Guides: [files and links](../../guides/files-and-links.md), [file requests](../../guides/file-requests.md) (P397). SOPs: [file links](../../sop/file-links.md),
[attachments and mail links](../../sop/erp-attachments-and-mail-links.md),
[a legal copy by mail](../../sop/legal-copy-by-email.md).

## What it does for a person

They send a link that ends by itself. The recipient opens it without an account, and the sender can show later what
was sent and when it was downloaded. Files in chat and on records stay in Drive.

## Entry files

`file_links/service.py` and `file_links/rules.py` (links), `file_links/public.py` (the open page's calls),
`file_links/inside.py` (files in chat, a project's space), `file_links/mail_links.py`, `file_links/erp_mail.py`,
`file_links/erp_files.py`, `file_links/drive_files.py` (reading from Drive), `file_links/drive_history.py` and
`file_links/sent_files.py` (the version that was sent stays available); the page is `www/file_link.html`.

## Server functions

`file_links.api.make`, `file_links.api.mine`, `file_links.api.revoke`, `file_links.api.places`, `file_links.api.details`,
`file_links.api.fetch`, `file_links.api.chat_upload`, `file_links.api.chat_file`, `file_links.api.mail_links`; open:
`file_links.public.look`, `file_links.public.send_code`, `file_links.public.download`.

## Records

`File Link`, `File Link Event` (written once, never changed), `File Link Settings`, `Drive Attachment`, `Full Copy Record`, `Sent File`, `Sent File Rescue`.

## Kept on the phone

A file the person opened, until the wipe.

## Roles

Which roles may make links is a setting. A file in chat is opened by the people in its room, a file on a record by whoever
may read the record.

## Rules that must not be broken

- Links, not copies; a full copy only where the law asks for it, with its reason recorded (P181, P17).
- Every link ends, and the record of what was sent stays (P182).
- Only the module itself writes its records (P182).
- It loads only where `cloud_features` switches it on.

## Tests

`tests/test_file_links.py`, `tests/test_chat_files.py`, `tests/test_mail_erp_links.py`, `tests/test_file_requests.py`.

## What breaks if you change it

- **A link's form or the open page's path:** links already sent, and the proxy's route for them.
- **`erp_files.py` and `erp_mail.py`** stand in front of the framework's own upload and mail calls.
- **`inside.py`:** every file in every chat room is opened through it.
