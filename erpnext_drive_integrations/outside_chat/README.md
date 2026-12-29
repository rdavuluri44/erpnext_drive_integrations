# Outside communication through the company bot (`outside-chat`, P178)

Short communication with people outside the company through one company Telegram bot, answered by selected
head-office staff in the company's own chat, and kept in the business system. **First part** (5 December 2026):
the bot's connection, first contact, where a message lands, the outside rooms, and the record. **Second part**
(5 December 2026): consent by buttons, moving a thread and the front desk assigning a department, messages from
the business system with mail as the fallback, the front desk's waiting alert, employees' edits and deletions,
and the monthly review reminder. Both are built and not deployed; what is left is under "Not built".

Workflow, rules and set-up for people: [the guide](../../docs/guides/outside-communication.md) and
[the SOP](../../docs/sop/outside-communication.md).

## Purpose

- **The bot's connection.** Telegram delivers the bot's updates to one address of the business system. A call is
  taken only with the secret we gave Telegram, in the header `X-Telegram-Bot-Api-Secret-Token`, compared in
  constant time before the body is read. The body is never logged. The bot answers through Telegram's Bot API
  (`sendMessage`).
- **First contact.** An outsider is unknown until they share their own phone number with the bot's button. It
  counts only when Telegram marks the shared contact as the sender's own (the contact's user id is the sender's
  id). Someone else's number is refused and not written down. The number is compared with the suppliers and
  customers in the business system; a contact that is not a clean match is compared again at every message, so a
  number the admin has since put on the right record lands there by itself.
- **Where a message lands.** A reply to one of our messages (for example an alert about a record) goes to the
  department that sent it. A contact with one allowed department goes there. A contact with several gets a menu
  of only the allowed ones. Unknown, duplicate or doubtful contacts go to the front desk. Which kind of contact
  may reach which department is the admin's list.
- **The outside rooms.** One chat room per head-office department that deals with outsiders, and one front
  desk room. Members come only from the admin's list in the business system; project staff are refused; anyone
  found in a room who is not on its list is removed and reported. What a listed member types in an outsider's
  thread goes to the outsider under the department's name; the outsider never sees who wrote.
- **The record.** Every message received and sent is saved on arrival in a log nobody can edit or delete, with
  the direction, the department, the outsider's thread, the employee who wrote (inside only), the time and
  Telegram's ids. An outsider's edit is a new row; the first version stays.
- **Consent and approval by buttons** (second part). A module of the business system asks an outsider one
  question about one record, with two to four fixed answers as buttons. The exact wording sent, the answer, its
  time and the verified Telegram account are kept against the record (Outside Chat Consent). One answer only; a
  second press changes nothing. An account that has not verified its number cannot answer. A request not
  answered within `consent_expiry_hours` is marked expired. **It is a record of consent, not a signature**; the
  wording sent says so.
- **Moving a thread** (second part). A member of the room where a thread is types `!move <department>` in the
  thread. The outsider is told (department names only), the move is kept (who, when, from, to), the thread is
  closed in the old room, and the outsider's next message goes to the new one. **No message goes along unless
  the mover asks**: `!move <department> +3` takes the outsider's last three. From the front desk this is how a
  person is given a department.
- **Messages from the business system** (second part). One call, `service.notify_outsider`, for any module:
  through the bot when the person has verified a number; otherwise by mail with the bot's link, and the message
  is kept as not delivered on Telegram; by mail too when Telegram is blocked or cannot be reached. A text with a
  word of the admin's sensitive list is refused: only a link to a secure page is sent. The department's room is
  told what was sent and whose action sent it.
- **The front desk's waiting alert** (second part). The admin is alerted once for each thread that has waited
  at the front desk longer than `front_desk_wait_minutes` working minutes; it closes when a member answers or
  the thread is moved.
- **Edits and deletions by employees** (second part). Within `member_edit_minutes` a member's edit of their own
  message reaches the outsider as an edit, and a deletion removes it for the outsider; both are kept in the log
  with who and when. After the window the bot says in the room that a correction must be sent instead.
- **A file for the outsider** (29 December 2026). A file a member attaches in an outsider's thread goes out as a link of the
  link page (`file-links`), never as the file. See "Files to an outsider" below.
- **The monthly review** (second part). One item in the admin inbox a month to review the member lists.

## Contents

- `erpnext_drive_integrations/outside_chat/**`
- `tests/test_outside_chat.py`, `tests/test_outside_chat_second.py`, `tests/test_outside_chat_files.py`

| File | What it holds |
|---|---|
| `rules.py` | The rules, without Frappe and without a network: settings with defaults and ranges, reading an update, the contact share, comparing numbers, where a message lands, who belongs in a room, the bot's words; second part: consent wording, buttons and presses, the room command and who may move a thread where, sensitive words, working minutes, who may edit or delete |
| `telegram.py` | The site's private settings and the Bot API calls (`sendMessage`, `editMessageText`, `deleteMessage`, `answerCallbackQuery`, `setWebhook`). Every call goes through one function, `http` |
| `api.py` | The bot's address: `erpnext_drive_integrations.outside_chat.api.telegram` (POST, guest, secret header); `api.send_from_record` (POST, signed in: a room's member sends one message about a record) |
| `service.py` | The Frappe side: saves every update, first contact, matching (`match_number`), landing, the background job that passes messages on, the checks of every record; second part: `notify_outsider`, `ask_consent`, `move_thread`, the mail fallback, the scheduled checks |
| `rooms.py` | The outside rooms on the chat server, on the chat rooms module's bot: `sync` (rooms follow the list), `pull` (what members wrote, edited, removed, and the `!move` command), `post_inbound` (an outsider's message into their thread), `tell` (the room is told what the business system sent) |
| `files.py` | Files to an outsider: `send` (from a member's message), `press` (the button), `filled` (the address or code, only while sending), `code_message`, `withdrawn`, `downloaded`. The links themselves: `file_links/telegram_links.py` |
| `hooks.py` | The scheduled runs. Loaded only where the feature is switched on |
| `doctype/` | The eight records below |

Records (module "Outside Chat"; the admin is the role System Manager):

| Record | Who writes it | What it is |
|---|---|---|
| Outside Chat Settings | admin | the numbers below |
| Outside Chat Room | admin (name, department, front desk, switch); the service (chat room, reading position) | an outside room. Never deleted: switched off |
| Outside Chat Member | admin (room, person, switch); the service (why and when someone was taken off) | the one list of who is in which outside room. Rows are not deleted |
| Outside Chat Route | admin | which kind of contact (Supplier, Customer) may reach which department |
| Outside Chat Contact | the service only | an outsider: Telegram account, verified number, what the business system knows, and the department a member moved them to |
| Outside Chat Thread | the service only | the one permanent thread of an outsider with a department; when it was moved away: to where, by whom, when |
| Outside Chat Message | the service only, once | the log. What a saved row says cannot be changed by anyone, the service included; only "passed on" marks move (also: mail instead, room told), and the room, thread and the two message ids are written once. An edit is a new row that names the one it replaces; a member's deletion is a row of its own. A file's rows name its link (`file_link`) |
| Outside Chat Consent | the service only | one question asked with buttons: the exact wording sent, the answers offered, the answer, its time, the verified account. What was asked is fixed; the answer is written once; after that nothing changes. A record of consent, not a signature |

How a message travels:

1. Telegram calls the address. The update is saved in the log and placed (`rules.landing`) in the same request.
   Nothing is sent from the request.
2. A background job (`service.flush`, queued after the save) puts an outsider's message into their thread in
   the department's outside room, and sends the bot's own words to Telegram. One run at a time, on the whole site: a
   job first notes who asked (in the cache), then tries the database's named lock without waiting. If another run holds
   it, that run takes the message next, after the one it is busy with. The lock goes with the database connection, so a
   run that dies holds nothing back; what it left waits for the next minute's run. A busy database (a deadlock, a wait
   for a row that ran out) is no error: the message waits for the next run, and only one kept back for more than ten
   minutes is logged; a message Telegram had taken already is always logged, because it goes out again. When no run could
   begin for ten minutes and a message waits that long, the admin is told.
3. Every minute `rooms.pull` reads what was written in each outside room since the last run. A listed member's
   text in an outsider's thread is saved in the log and sent to the outsider as `<department's name>: <text>`.
   The business system only ever calls the chat server (the bot has no call-back address), so a member's answer
   leaves within a minute or two. Reading and sending are separate jobs, so a slow Telegram keeps no room unread.
4. Every minute `service.heal` tries again what could not be passed on. However many jobs try in one minute, it counts
   as one try. After two rooms, or two people on Telegram, in a row without any answer the rest of that service is not
   asked for the rest of the minute; the next run begins after those two. Waiting unasked counts as a try, but no message
   fails before its own room or person was asked: with more than about ten of them waiting it takes longer. What the
   members could not be told in a run is told later, as for "Room told"; a day after it began to wait it is given up with an alert, also when other silent
   rooms kept its room from being asked. After `delivery_tries` tries a message is
   marked "Not delivered", the thread is told (a message to an outsider) or the admin inbox (a message from an
   outsider that reached no room).
5. Every hour, and right after the admin changes a room or its list, `rooms.sync` makes the rooms match the
   list.
6. Second part. A message the business system sends by itself (`notify_outsider`, `ask_consent`, the word to an
   outsider about a move) is a row of the log like any other and leaves by the same job. When it has arrived or
   failed, the department's room is told in the outsider's thread (`rooms.tell`): what was sent, for whom, about
   which record, and how it ended; tried again each minute while the chat server is away, given up after a day
   (the admin is told). When it failed, mail stands in (`service._mail_fallback`).
7. Second part. A press on a consent button arrives like any update and is settled in the request
   (`service._consent_press`, the consent read with a lock): the answer is saved, then the job answers
   Telegram's callback, edits the bot's message (the buttons go, the choice is shown) and posts the answer in
   the department's thread. `rooms.pull` also reads members' edits (`m.replace`) and removals
   (`m.room.redaction`) and the `!move` command. Every minute `service.expire_consents` ends consents whose time
   is over and `service.check_waiting` looks at the front desk; daily `service.review_reminder`.

**Files to an outsider** (P178, P182; owner, 29 December 2026). Needs both switches, `outside_chat` and `file_links`; without
one of them the room is told `file_not_sent`.

1. The member attaches the file from our Chat; it is kept in Drive and its message carries a mark with the chat's link. The
   mark is only what a program wrote, so it is checked: the link must be one this member sent into this very room, open and
   not a private chat's (else `file_attach_again`).
2. The outsider must have proved their number, and it must fit exactly one supplier or customer, compared again now (else
   `file_person_unsure`). Who may send is the outside room's list; the file link setting `telegram_files_for_everybody` off
   leaves it to the maker roles (`file_role`). `links_per_person_day` counts these links too (`file_limit`).
3. One link is made for that person (File Link, `outside_contact`). The bot's message has the file's name, its size, the last
   day and the button "Open the file"; no address. A sensitive name is not shown. Telegram is told to let nobody forward or
   save it (`protect_content`).
4. A press counts only from that person, on that very message, and at most `telegram_opens_per_hour` times an hour. It makes a new address
   that works for `telegram_link_minutes`; the one before stops. The first browser that downloads in that time keeps it until the
   link's last day. Another browser, or a later one, is told to press the button again (`open_again`).
   At every opening the person must still be verified and one clean match; else the page says the link does not work.
5. A sensitive file also needs a one-time code, which comes into the same Telegram chat.
6. The room is told that the file was sent, once that it was downloaded, and that it was taken back. The member takes it back by
   deleting their message, at any time and also after leaving the room's list, or faster in My links. A file whose message Telegram did not take is closed.

The log says that an address or a code was sent (`[link]`, `[code]`), never which one: both are derived again while sending.

**Calls for other modules** (none is wired into a document type yet; see "Not built"). All only write records
and queue the job, so they are safe inside a request or a document event; none commits.

| Call | What |
|---|---|
| `service.notify_outsider(reference_doctype, reference_name, party_type, party, text, room=None, department=None, triggered_by=None, link=None, email=None, number=None)` | One short message about a record to a supplier or customer. The department is named by its Outside Chat Room or its department. Answers `{ok, message, channel}` with `channel` `telegram` (queued), `mail`, or `none`. `link` (https) is added to the text, or replaces it when the text holds a sensitive word. `email` overrides the party's own address for the fallback. `number` picks one of several verified accounts of the party |
| `service.ask_consent(reference_doctype, reference_name, party_type, party, question, options=None, room=None, department=None, triggered_by=None, number=None, email=None)` | One question with buttons (`options`: 2 to 4 labels of 1 to 30 characters; Yes and No by default). Answers `{ok, consent}`; read the state and the answer from Outside Chat Consent (states Asked, Answered, Expired, Not delivered), or hook that record's `on_update` |
| `service.move_thread(thread, target, moved_by, take=0)` | What `!move` does; raises `rules.OutsideChatError` with the refusal code |
| `api.send_from_record(reference_doctype, reference_name, party_type, party, text, room, link=None, number=None)` | Whitelisted, POST, signed in. For a listed member of that room who may read the record; at most `member_sends_per_hour` an hour. It calls `notify_outsider` with the member as the one whose action sent it |

**In the room** (typed by a member inside an outsider's thread; a line that starts with `!` is never sent to the
outsider):

| Typed | What happens |
|---|---|
| `!move <department>` | The thread moves to that department's outside room (its name as the outsider sees it, or the room's record name; any case). No message goes along |
| `!move <department> +N` | The same, and the outsider's last N messages go along as copies marked "Passed on from ..." (N up to `move_messages_max`) |
| `!move Front desk` (the front desk's name) | Back to the front desk; allowed for anyone |
| any other line starting with `!` | Not sent; the bot shows how `!move` is written |
| an edit of one's own message | Within `member_edit_minutes`: changed for the outsider (shown as edited). Later, or by someone else: nothing changes and the bot says so |
| a removal of one's own message | Within the window: removed for the outsider, kept in the log with who removed it. Later, or by someone else: nothing changes |

## Requirements

Modules: `erp-addon-shell`, `chat-rooms` (its bot and the `chat_rooms` site setting; module `chat` for the chat
server), `phone-app-server` (the refusal helper and the way to the admin inbox), `admin-alerts`, `custom-hr` (the
field sites and teams that tell who is project staff; without them nobody counts as project staff).

ERPNext's Supplier, Customer, Contact, Contact Phone and Dynamic Link records. `requests`, which Frappe ships; no
new library.

## Reuse

Copy this folder, add `outside_chat` to the feature list in `hooks.py` and `Outside Chat` to `modules.txt`, run
`bench migrate`, then follow "Configuration". The chat server must reserve the room addresses `#outside-…` for the
bot (module `chat`, `configure.py`).

## Configuration

**Switch.** `cloud_features` -> `"outside_chat": true`. Unlike the other features this one is **off unless
switched on**. While it is off the address answers `not_available`, nothing is scheduled, and the records stay as
they are.

**Site config** (private, from the deployment profile, never in Git; names only here):

| Key | What |
|---|---|
| `cloud_outside_chat.bot_token_file` or `cloud_outside_chat.bot_token` | the bot's token from Telegram's BotFather: a file's path, or the value |
| `cloud_outside_chat.webhook_secret_file` or `cloud_outside_chat.webhook_secret` | the secret Telegram sends with every call: 32 to 256 of `A-Z a-z 0-9 _ -`, made by us |
| `cloud_outside_chat.test_recipients` | on a test site: the list of Telegram user ids the bot may hear and write to. Everyone else is ignored. Leave it out on production |
| `cloud_outside_chat.bot_username` | the bot's public name (5 to 32 letters, digits, `_`; not a secret). A fallback mail carries `https://t.me/<name>`; without it the mail has no link |
| `chat_rooms` | the chat rooms module's setting (the chat server and the bot's token) |

A missing or malformed token or secret means "not set up": every call is answered `not_permitted`, the same
answer as for a wrong secret.

**Register the address with Telegram** (once, and after the secret changes):
`bench --site <site> execute erpnext_drive_integrations.outside_chat.service.connect`. It gives Telegram the
site's address and the secret, and asks only for private messages, their edits and menu buttons. Telegram must be
able to reach the address from the internet: see "Not built".

**Settings** (Outside Chat Settings, admin; every change is kept in the versions). Defaults and ranges are in one
place, `rules.SETTINGS`, and checked when the record is saved; a stored value out of range falls back to the
default.

| Setting | What | Default | Range |
|---|---|---|---|
| `webhook_calls_per_minute` | calls the bot's address accepts in a minute (all senders) | 600 | 60 to 6000 |
| `inbound_per_sender_minute` | messages one outsider may send in a minute; the rest is dropped unread | 20 | 5 to 120 |
| `text_max_chars` | longest message sent to an outsider, in characters | 3500 | 200 to 4000 |
| `menu_choice_hours` | hours a department chosen from the menu stays chosen, from the last message | 12 | 1 to 168 |
| `delivery_tries` | tries (one a minute) before a message is reported as not delivered | 5 | 1 to 20 |
| `refused_calls_before_alert` | calls with a wrong secret in ten minutes before the admin is told | 5 | 1 to 100 |
| `default_country_code` | country code of numbers kept without one on suppliers, customers and contacts | 91 | 1 to 999 |
| `pull_events_per_run` | room messages read in one run, per room | 200 | 50 to 1000 |
| `consent_expiry_hours` | hours a consent request can be answered; then it is marked expired | 72 | 1 to 720 |
| `front_desk_wait_minutes` | working minutes a message may wait at the front desk before the admin is alerted | 30 | 5 to 480 |
| `working_start_hour` | hour of the day (site time) working hours start | 9 | 0 to 23 |
| `working_end_hour` | hour of the day working hours end; must be later than the start | 18 | 1 to 24 |
| `member_edit_minutes` | minutes a member may edit or delete a message sent to an outsider | 15 | 1 to 120 |
| `move_messages_max` | most messages that may go along when a thread is moved (none go unless asked for) | 10 | 0 to 50 |
| `member_sends_per_hour` | messages one member may send from records in the Desk in an hour | 30 | 1 to 600 |
| `review_day_of_month` | day of the month the admin is reminded to review the member lists | 1 | 1 to 28 |

Two settings are not numbers; each has a default and a checked form (`rules.TEXT_SETTINGS`):

| Setting | What | Default | Allowed |
|---|---|---|---|
| `working_days` | the days of the week that count for the front desk's waiting alert | `Mon,Tue,Wed,Thu,Fri,Sat` | one or more of Mon Tue Wed Thu Fri Sat Sun, separated by commas |
| `sensitive_words` | words and short phrases that are never sent in a bot message; matched as whole words, in any case | salary, payslip, pay slip, bank account, account number, ifsc, aadhaar, pan number, pan card, passport, password, otp | 1 to 200 entries of 2 to 40 characters, separated by commas. Empty means the default list, so the list cannot be emptied |

Fixed in code: an update larger than 256 KB is refused unread; a secret shorter than 32 characters is not
accepted; a consent has 2 to 4 answers of at most 30 characters (Telegram's buttons); the room is told about a
message of the business system for at most 24 hours; the bot's words (`rules.py`, until the wording is agreed).

**The admin's lists:** Outside Chat Room (one per department, one front desk), Outside Chat Member, Outside Chat
Route. With no route for a kind of contact, that kind lands at the front desk.

**Refusal codes**

| Where | Codes |
|---|---|
| The bot's address | `not_available` (switched off), `not_permitted` (no secret, a wrong one, or not set up), `too_large`, `rate_limited` (Frappe's limiter), `failed` (could not be saved; Telegram sends it again) |
| Saving a room | `room_label_needed`, `room_department_needed`, `department_taken`, `front_desk_exists` |
| Saving a member | `member_user_invalid`, `project_staff`, `member_duplicate` |
| Saving a route | `route_invalid`, `route_duplicate` |
| Saving the settings | `setting_out_of_range` |
| The kept records | `service_only` (changed by hand), `log_unchangeable` (a saved message changed, by anyone), `kept_record` (deleted) |
| A member's message that is not sent (said in the room) | `text_empty`, `text_too_long`, `file_attach_again` (a text with an address of ours for a file, a link made by hand on `/file-link` too, or a file that is not this member's own from this room), `file_not_sent` (files are switched off), `file_person_unsure`, `file_role`, `file_limit` |
| A press on a file's button (the outsider gets a fixed sentence; kept in the log) | `file_gone` (taken back, not theirs, another message, or no longer one clean match), `file_ended`, `file_used_up`, `rate_limited` |
| Why a message was not passed on (kept on its row) | `file_withdrawn` (the member took the file back before it left), `telegram_blocked`, `telegram_unreachable`, `telegram_failed`, `not_configured`, `not_test_recipient`, `chat_not_configured`, `room_not_made`, `room_not_ours`, `chat_failed`, `no_front_desk`; for a message of the business system also `not_started` (nobody verified a number of that supplier or customer), `several_accounts` (several did, and the caller named no number) |
| A message about a record (`notify_outsider`, `send_from_record`) | `not_available`, `room_unknown` (no such department room, or it is off, or the front desk), `record_needed`, `party_unknown` (not an enabled supplier or customer), `sensitive_text` (a word of the sensitive list and no link), `link_invalid`, `text_empty`, `text_too_long`, `file_attach_again`; from the Desk also `not_a_member`, `record_not_permitted`, `rate_limited` |
| Asking a consent (`ask_consent`) | the codes above, and `consent_options_invalid`, `outsider_not_verified` (no single verified account to ask) |
| A press on a consent button (kept in the log as a refused press; the outsider gets a fixed sentence) | `consent_not_yours` (unknown, someone else's, another message, an answer never offered), `consent_not_verified`, `consent_answered` (one answer only), `consent_expired` |
| The consent record | `consent_closed` (anything changed after it was asked, or after it was answered or ended), `service_only`, `kept_record` |
| Moving a thread (said in the thread) | `move_not_member`, `move_thread_closed`, `move_unknown_room`, `move_same_room`, `move_not_allowed` (the contact's kind may not reach that department), `move_count_invalid` |
| A member's edit or deletion (said in the thread) | `edit_nothing` (not a message sent to an outsider), `edit_not_writer`, `edit_already_deleted`, `edit_window_passed` |

**Alerts to the admin inbox** (source `outside-chat`): calls with a wrong secret; one sender writing too fast;
no front desk room; an outsider's message that reached no room; someone not on the list in an outside room or
writing there (critical); a member taken off a list; a room address held by a room the bot did not make; an
outsider sharing another number; second part: a message waiting at the front desk (one per waiting thread,
closed by an answer or a move); the monthly review of the member lists (info); a room that could not be told
about a message the bot sent; messages that wait because no run can begin (critical, closed by the next run). No alert carries a message's text, a mail address, a number or a secret.

## Tests

`tests/test_outside_chat.py`, `tests/test_outside_chat_second.py` and `tests/test_outside_chat_files.py` (offline; one file per run:
`PYTHONUTF8=1 PYTHONPATH=. python tests/test_outside_chat.py`). The real modules, the real chat bot and the
records' own checks run on a small Frappe; Telegram is stood in for at the one function `telegram.http`, the chat
server by an in-memory one behind the bot's transport, the mail queue by a list. The second file builds on the
first one's stand-ins.

Tested: a call without the secret or with a wrong one (refused before the body is read); the same answer when
the bot is not set up; the switch off; one update saved once; the per-sender limit; a contact share of someone
else's number; a number matched on the supplier, on a contact's phone row and on the customer; every landing rule
(reply about a record, one relationship, the menu and its refusals, unknown, duplicate, disabled party, a number
another account verified, no route, no front desk); the chat server away; rooms made for the list; project staff
and people without a login refused; someone who got in by another route removed and reported; a member who
joins a project, leaves or changes department taken off; a member's message reaching the outsider without a
name; what is not sent (outside a thread, not text, an edit, too long, a writer not on the list); a message
Telegram does not deliver; the log unchangeable by hand and by the service; an outsider's edit keeping both
versions; the token and the secret absent from every log, error, alert, record and answer; every setting's range;
this README and the guide naming every setting and refusal code.

Tested, second part: the exact wording sent is the wording kept; a press storing answer, time, account and
wording, answering the callback and editing the message so the buttons go; a second press; an account that has
not verified its number; a press and the minute's run after the time; a forged press (a wrong secret, another
person, another message, an answer never offered, an unknown consent); the consent record fixed for hand and
service; a question Telegram does not deliver; a move by the front desk with nothing going along; a move by a
non-member (in the room and by the call); a move to a department the contact's kind may not reach, to an unknown
room, to the same room, with too many messages, a mistyped command; exactly the messages asked for going along as
copies; the outsider's next message and a reply after a move; a closed thread; moving back into the same thread;
a message through the bot with the room told; not started, several accounts, no mail address; blocked at once
and unreachable after the tries; a bot that is not set up; a mail that fails; a sensitive word refused and
replaced by the link on Telegram and in the mail; the admin's own list; the Desk call for a member and for
everyone else, its hourly limit; the waiting alert inside and outside working hours, raised once, closed by an
answer and by a move, only for the front desk, with the admin's hours and days; an edit and a deletion inside
and outside the window, by another member, by a non-member, of something never sent, refused by Telegram; the
monthly reminder once a month; the room copy tried again and given up; no secret, message text, mail address or
number in a log line, an alert or an error; every new setting and code in the documents.

Tested, files: the message, its button and what the room is told; a file of somebody else, of another room, of a private
chat, ended or withdrawn, and forged marks; a person who is not one clean match; the role setting and the day's limit;
either switch off; a fault with one file; a blocked bot; a press by another person, on another message or on a link of our
chat; the minutes, the newest press, the first and a second browser; the presses in an hour; ended and used up; the code for a
sensitive file; taking back before and after it left, with Telegram away, from the list of links, by another member; a moved
thread; neither address nor code in any record or log.

**Not tested, files:** how Telegram shows the button and `protect_content`; whether Telegram's own built-in browser downloads a
file or asks for another browser (then the button must be pressed again there); a real Drive.

**Not tested** (to try on the test site): the real Telegram Bot API (the secret header, the contact share's user
id, edits, what Telegram sends when an outsider deletes a message, a blocked bot's answer); the real chat server
(reading a room's messages from a saved position, threads as Element shows them, the creator of a room, kicks
and invitations in the outside rooms); Frappe's own rate limiter, scheduler and row locks; two workers passing
the same message on at the same moment (tested only with a stand-in for the database's named lock); real ERPNext
contact records.

Not tested, second part (to try on the test site with the test bot and the real chat server): inline buttons
and a real `callback_query` (its `message.message_id`, the 64 bytes of button data, the wait mark stopping);
`editMessageText` removing the buttons with an empty set, and showing "edited"; `deleteMessage` in a private
chat (Telegram allows it for 48 hours); Telegram's wording for "not modified" and "not found"; whether the chat
server's `/messages` gives edits and removals with a type filter, and what Element sends when a thread message is
edited or removed; a member's `!move` as Element sends it; the mail queue and the mail's look; two presses at the
same moment against a real database lock; the scheduler's daily and minute runs; `frappe.has_permission` for the
Desk call; the site's time zone in the working hours.

**Limits to know:** a message can reach an outsider twice. When Telegram takes a message but its answer is lost on the
way, or our own saving fails right after it, the message counts as not sent and is sent again: Telegram offers no way to
ask whether it arrived. In our chat rooms this cannot happen, the chat server keeps one message per key.
Also: the business system's own database tools (`frappe.db.set_value`, SQL, a restore) can change
any record, the log included, as for every Frappe record: the log's protection is against the Desk, imports, the
API and code that saves a document. Frappe's own cleaning of text that looks like HTML applies to the log's text.
Telegram puts the bot's token in the address of every call it receives: a proxy or library that logs outgoing
addresses would log it; nothing in this module does.

Limits of the second part: a consent is a record that a button was pressed on a verified account's phone, not
proof of who held the phone, and not a signature. The edit window counts from when the business system accepted
the message, read a minute at a time, so it is exact to about a minute. The sensitive list is a list of words: it
does not understand a text, and a member's own typed message is not checked against it (the SOP forbids it).
`notify_outsider` looks through all verified contacts to find the party's account. The fallback mail's address
is kept on the message's row. Holidays are not known: only hours and days of the week.

## Not built

- **Wiring into specific documents.** No ERPNext document calls `notify_outsider` or `ask_consent` yet: no
  purchase order acknowledgement, no onboarding step, no hook. The calls and the Desk call exist; which
  documents use them, and with which words, is the next step.
- **Any screen.** No button on a record, no page for consents, moves or the log beyond the records' own lists.
  A thread is moved by typing in the chat room.
- **Files, photos and voice an outsider sends.** They are not taken; an outsider's file is noted in the thread as
  not passed on, and the outsider is told so (`rules.FILE_NOT_TAKEN`, once a minute at most).
- **The website link and QR code** that open the bot.
- **The sign-up check of P82** (a joiner sharing their number with the bot).
- **The agreed wording** of the bot's messages and of consents (the current words are in `rules.py`), and which
  approvals need more than a button press.
- **Other kinds of contact** than Supplier and Customer (employees, applicants, leads).
- **Sending a kept message later:** a message that went by mail because the person had not started the bot is
  not sent again on Telegram when they start it.
- **Holidays** in the working hours.

**The public route for the bot's address** (owner's go, 6 December 2026): Telegram needs one POST path that
passes without a sign-in. It is the router `cloud-native-telegram-webhook` in
`deployment/config/proxy/cloud-native-clients.yaml`: POST to `outside_chat.api.telegram` only. The call itself
refuses everything without the webhook secret (`not_permitted`) and everything while the feature is off
(`not_available`), and it is rate limited (`webhook_calls_per_minute`). Not built: limiting the route to
Telegram's published address ranges.

## Licenses

- Frappe Framework — MIT — https://github.com/frappe/frappe
- ERPNext — GPL-3.0 — https://github.com/frappe/erpnext (its Supplier, Customer and Contact records are read)
- Synapse — AGPL-3.0 — https://github.com/element-hq/synapse (the chat server this module talks to; no code of it
  is included)
- Telegram Bot API: a service, not software we ship; its terms apply to the bot's owner. No Telegram library is
  used.

Upstream licenses are as published by each project; verify them at the pinned version before redistributing
(LICENSES.md).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude Code); changes follow the repository →
permanent test → production workflow and are accepted by the owner (see AGENTS.md).
