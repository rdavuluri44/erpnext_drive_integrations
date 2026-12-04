# Files and links

**Planned, not built** (owner, 4 December 2026). One home for files and the links that replace copies (P181, P182, P17, P20).

## 1. What it is for, and who uses it

Everyone who sends or receives a file, in chat, mail, ERP or Telegram; the admin sets the lists and times.

## 2. Setting it up from scratch

1. Set the link life (default 30 days) and the keeping period of sent versions (default 7 years).
2. Set the sensitive file types (ID proofs, salary, bank documents) and the legal reasons for a full copy.
3. Set the one-time code (10 minutes, 5 tries) and the download page's notice, confirmed by the lawyer.
4. Check on the test site before production.

## 3. The workflow

1. A person attaches or receives a file. The original is saved to Drive; documents are processed by Paperless
   (a picture only when ticked "This is a document").
2. The app where it was shared keeps a link, and for a picture a small preview.
3. Sending it on creates a link per recipient on our page, valid until a stated date.
4. The recipient sees the recording notice, passes the code for a sensitive file, and downloads. Staff sign in.
5. The send record and the locked sent version stay for the keeping period after the link ends.

Exceptions: a full copy by mail only where legally required (SOP); without signal a file waits encrypted on the phone
for at most one day; a deleted chat message leaves the file in Drive.

## 4. The rules (logic)

| Rule | Decided |
|:--|:--|
| Drive is the one home; links, not copies | owner, 4 December |
| Full documents by mail only where legally required; not negotiable | owner |
| Every size goes as a link in mail; small signature images stay | owner; images: agent proposal |
| Chat files only in Drive; other upload routes refused | owner; refusal: agent proposal, owner "go" |
| ~~Chat server keeps chat photos~~ (29 November) | replaced 4 December |
| ~~Mail links only over 200 KB~~ (24 November) | replaced 4 December |
| Videos at most 60 seconds, 720p | P106 |
| Every link expires, inside too; validity line in mail | owner |
| IP and time recorded, and said on the page | owner |
| No password for ordinary files, one-time code for sensitive | owner |
| Locked sent version and send record | agent proposal, owner "go" |

## 5. In the code

Nothing is built yet; calls, refusal codes and doctypes are written here by the pull request that builds them.

Open: Paperless's second copy, folder rules and version locking in oCIS (P181, P182).

## 6. SOPs and related guides

SOP [legal copy by email](../sop/legal-copy-by-email.md). Guides [chat](chat.md), [mail](mail.md), [Drive](drive-and-work-photos.md), [documents](documents-dms.md).

AI-assisted by Claude Code.
