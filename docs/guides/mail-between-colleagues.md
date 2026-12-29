# Mail between colleagues

A new mail that goes only to our own people belongs in Chat. An administrator chooses how firmly the mail server says so (P17).
Written with AI assistance (Claude).

**State:** built on 29 December 2026, off at first, on no site. The words on the screens are proposals.

## 1. Workflow

1. **A person writes a new mail** to one or more colleagues, or to a shared mailbox, and presses Send.
2. **The webmail asks the business system** (`check_inside`). Depending on the administrator's choice the mail goes, a red banner warns, or a small
   window says that it does not go.
3. **"Take me to Chat"** saves the mail in Drafts and opens Chat with its text in the message field, not sent. When it cannot be saved, the person stays
   in Mail and reads so. A mail to one colleague opens the chat with that person, joins it when that person has asked for one, and makes it when there is none. For several people, and for a shared mailbox, the person picks the chat and the text comes along.
   Files stay with the draft.
4. **"Ignore"** (only with the warning) sends the mail.
5. **The mail server has the last word.** Its filter asks the business system about every such mail (`may_send`) and refuses it with a sentence, whichever
   of our apps sent it. The refusal is the answer to the app's sending; the mail stays in Drafts.
6. **The administrators** see numbers for each day in the list **Mail Count**.

## 2. Logic

| Rule | Who and when |
|:--|:--|
| Four choices: Allow; Allow with a warning; Restrict (default); Restrict, except some people, with a list of designations | owner, 29 December 2026 |
| It counts only for a **new mail whose recipients are all ours**: people and shared mailboxes, in To, Cc and Bcc. One outside address, and it is no such mail | owner, 29 December 2026 |
| An answer to a mail and a forward of a mail always go | owner, 29 December 2026 |
| That a mail is an answer or a forward is said by the app: only our own apps send for people (P18). An answer has the usual `In-Reply-To` or `References`, a forward our header `X-Cloud-Forwarded: yes`, which leaves with no mail. No record is kept of who wrote to whom, and nobody's mailbox is read for this | with the build |
| The addresses a mail really goes to count, not the ones written in it | with the build |
| A mailing list of ours counts as the people on it, also a list on a list: with one outside member it is no mail only to colleagues | with the build |
| A mail to an address of ours that belongs to no person and no shared mailbox (a program), and a mail only to oneself, go. When a colleague gets it too, it is counted | with the build |
| What is under one of our domains (`site.example.com` under `example.com`) is ours, in the mail server's filter as in the business system | with the build |
| Mails of the business system and of the servers, receipts, and invitations to appointments with their answers are no letters: they go | owner (the first), with the build (the others) |
| **When nobody can say, the mail goes and is counted.** This is a rule about habit; no fault of ours may stop the mail between colleagues | with the build |
| From a shared mailbox the person who is signed in counts: the mail server names them (tried on 29 December 2026, sign-in with a password). Should it name the mailbox, then nobody can say who writes, and with the fourth choice the mail goes and is counted | with the build |
| With the fourth choice only a designation on an **active** employee record counts. Who has no such record or no designation is refused, also the owner and the administrators | with the build |
| Two ways around stay open and are only counted: an outside address in copy, and an old thread used for something new. Numbers only, no names and no subjects | owner, 29 December 2026 |
| Off at first, with a switch of its own as the way back. **On production it goes on only when everybody has Chat** | owner, 29 December 2026 |

## 3. In the code

| Part | Where |
|:--|:--|
| The rule, the numbers and the two calls | `erpnext_drive_integrations/file_links/inside_mail.py`; `mail_files.check_inside` for the apps, `inside_mail.may_send` for the filter |
| The mail server | `inside_mail` in `integrations/mail/filter/mail_filter.py`; it learns the switch with its half-minute report and brings its counts along |
| The webmail | `lib/cloud-inside-mail.ts`, `components/cloud-inside-mail.tsx`; the forward's header in `lib/cloud-mail-files.ts` and `lib/cloud-mail-client.ts` |
| The Desk's page between Mail and Chat | `public/mail_files/desk.js` (`check_inside`, `to_chat`), `www/place_holder.html` |
| Chat | `integrations/chat/web-module/index.js`, message `write` |

The call for the apps stands in [Files and links](files-and-links.md), section 7.

| Setting (File Link Settings) | Default | Range | Who |
|:--|:--|:--|:--|
| `inside_mail_on` | 0 | 0, 1 | System Manager |
| `inside_mail` | Restrict | Allow; Allow with a warning; Restrict; Restrict, except some people | System Manager |
| `inside_mail_designations` | empty | at most 100 designations that exist; at least one for the last choice | System Manager |

Every change is in the settings' own history. Without our own mail domains (`company_mail_domains`) the rule is off, because nobody could tell who is a
colleague. Fixed in code: 60 questions a minute for one person (then the app sends and the mail server decides), 5 seconds for the filter's question, 400 days for the numbers.

| Mail Count | Means |
|:--|:--|
| Refused | new mails to colleagues that did not go |
| Sent after the warning | they went, with the second choice |
| Sent by people who may write | they went, with the fourth choice |
| Outside address in copy only | every address in To is ours, and somebody outside gets it too: in copy, or as a member of a mailing list of ours, because the mail server takes the list apart first |
| Answers and forwards among colleagues | they always go |
| Also to an address that is no person | colleagues get it, and an address of ours that is a program's or that nobody has |
| Not checked | the business system did not answer, or could not tell who writes from a shared mailbox |

A mail that the app sends once more is counted once more.

## 4. Setting it up

1. The mail server's filter runs and takes its switches from the business system ([Files in mails](files-in-mail.md), section 6).
2. `company_mail_domains` holds all our mail domains.
3. **Production: check first that everybody with a mailbox has Chat.** Who has none cannot write to a colleague at all.
4. **For the fourth choice: look at the employee records first.** Everybody who may write needs an active record with a designation on the list, the
   owner and the administrators too.
5. Choose in File Link Settings, then tick **Mail between colleagues follows the choice below**. Within half a minute the mail server follows.
6. Try it: a new mail to a colleague, an answer, a forward, a mail with somebody outside.
7. Way back: take the tick away.

## 5. Known limits

- The filter believes our apps. Somebody who sends with a program of their own could write `In-Reply-To` into a new mail; no such program has access (P18).
- An address that a sender identity puts in copy by itself is not seen by the webmail's question; the mail server sees it.
- On the webmail's own address, outside the Desk, there is no question before sending: the mail server's refusal shows.
- While every switch of the filter is off, the mail server shows it no mail, and the header `X-Cloud-Forwarded: yes` stays in a forward. It says nothing about the forwarded mail.
- A mail marked as phishing that somebody sends on to a mailbox of ours counts as a new mail.
- The chat with one person is made when there is none, before anything is written in it; that person sees an invitation.

## 6. Tests

Tried on 29 December 2026 on a closed trial server (Stalwart 1.3.2, the real filter, the ERP's code on a stand-in), with the webmail's requests sent by a script:
the four choices, an answer, a forward, a shared mailbox, mailing lists, a program's address and oneself. The mail server takes a mailing list apart **before** it asks
the filter. A refused sending is answered with `forbiddenToSend` and the sentence, and the draft stays.

`tests/test_mail_files_filter.py` and `tests/test_mail_files_erp.py` (class `BetweenColleagues`), `tests/test_desk_mail_files.py`,
`integrations/mail/trial/cloud-mail-client.test.ts` (in the prepared webmail) and `integrations/chat/files-test/trial.py` (in the real Element).
