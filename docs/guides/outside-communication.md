# Outside communication (Telegram bot)

**First and second part built, not deployed** (P178; owner, 3 December 2026; built 5 December 2026). Built: the
bot's connection, first contact, where a message lands, the outside rooms, the record; files to an outsider as a link (29 December 2026); consent by buttons, moving
a thread, messages from the ERP with mail as the fallback, the front desk's waiting alert, edits and deletions by
employees, the monthly review reminder. Not built yet: the wiring into specific ERP documents (no purchase order
or onboarding step sends anything by itself), any screen, files an outsider sends us, the website link, and the public route Telegram
needs to reach the bot's address. Each part below says which is which. Nothing runs on a site until the feature
is switched on there.

## 1. What it is for, and who uses it

Short communication with everyone outside the company, through one company Telegram bot, built into the ERP.

| Role | Does |
|:--|:--|
| Outsider (Telegram user) | opens the bot, shares their number, writes; answers the ERP's messages and presses a consent button |
| Outside-room member (selected head-office staff) | answers in the outsider's thread; moves a thread that is in the wrong department; may send a message about an ERP record |
| Front desk (two or three head-office people) | answers unknown or doubtful contacts; assigns a department by moving the thread |
| Admin | rooms and members, routing, settings (working hours, the sensitive words), the waiting alerts, the monthly review |
| ERP module (code) | sends a message or asks a consent about one record through the module's calls |
| Operator | the bot's token and secret in the private site config; registers the address with Telegram |
| Project staff | no outside communication |

## 2. Setting it up from scratch

1. Create a bot for production and a separate one for testing (Telegram's BotFather, the owner's account); keep
   the tokens in the secret store.
2. Have chat running ([Chat](chat.md)) with the chat rooms module set up; the chat server reserves the room
   addresses `#outside-…` for the bot (re-render the chat stack once after this change).
3. Operator: put the bot's token, a secret of our own making and the bot's public name (`bot_username`, for the
   link in fallback mails) into the private site config
   (`cloud_outside_chat`; on the test site also `test_recipients`), and switch the feature on
   (`cloud_features.outside_chat: true`). See the module README for the key names.
4. Operator: open the public route for the bot's address (**not built**; the owner decides how), then register
   the address with Telegram (`service.connect`, see the SOP).
5. Admin: make the outside rooms (Outside Chat Room): one per department that deals with outsiders, each with the
   name the outsider sees, and one front desk.
6. Admin: put the members on the list (Outside Chat Member). Project staff are refused.
7. Admin: set which kind of contact may reach which department (Outside Chat Route).
8. Admin: check Outside Chat Settings (part 5): the working hours and days, the front desk's waiting time, the
   list of sensitive words, the consent time, the edit window, the day of the monthly review. The defaults work.
9. Put the bot's link and QR code on the website (**not built**). Agree the wording of the bot's messages
   (**not agreed**; the current words are in `outside_chat/rules.py`).
10. Check on the test site with enrolled test recipients only: first contact, routing, replies, the log.

## 3. The workflow

| Step | What happens | Built |
|:--|:--|:--|
| First contact | The outsider presses Start; the bot asks for their number with a button; they share it | yes |
| Their own number only | The share counts only when Telegram marks the contact as the sender's own; anyone else's is refused and not kept | yes |
| Who they are | The number is compared with suppliers and customers (the party's own number, its contacts' numbers). A contact that is not a clean match is compared again at every message | yes |
| Routing | A reply to one of our messages goes to the department that sent it; a known contact with one allowed department goes to it; with several, a menu of only the allowed ones; unknown, duplicate or doubtful goes to the front desk | yes |
| Conversation | One permanent thread per outsider in a department's outside room; the bot posts the outsider's messages there; members are alerted by the chat app; any member replies in the thread | yes |
| A member's reply | Read from the room within a minute or two, saved in the log, sent to the outsider as "department's name: text" | yes |
| What is typed elsewhere | Outside a thread, an edit after its time, or by someone not on the list: not sent; the bot says so in the room | yes |
| A file attached in a thread | It is kept in Drive. The outsider gets a message with the file's name, its last day and the button "Open the file"; never the file itself. A press brings a link that works for `telegram_link_minutes`; the browser that downloads in that time can open it again until the last day. A sensitive name is not shown, and the file needs a code that comes in the same chat | yes |
| A file for someone we do not know for sure | Not sent: the number must be proven and fit exactly one supplier or customer. The bot says so in the thread | yes |
| A file taken back | The member deletes their message, at any time. The link closes within a minute or two and the outsider's message says the file is no longer available. For a wrong file, withdraw it in My links (Files, in our app): that closes it immediately. A copy already downloaded stays with them | yes |
| Our own address of a file typed as text, a link made by hand too | Not sent; the bot asks to attach the file again. A link made by hand would open for anybody who gets it | yes |
| The record | Every message in and out is saved on arrival in the ERP log; an outsider's edit is a second row | yes |
| Not delivered | Telegram refuses or cannot be reached: tried again each minute, then marked; the thread is told | yes |
| ERP alert or notice | An ERP module, or a room's member from a record, sends a short text about one record. It goes through the bot under the department's name; the department's thread is told what was sent, for whom, and whether it arrived; a reply comes back to that department | yes (the call; **no ERP document uses it yet**) |
| Sensitive words | A text with a word of the admin's list (salary, bank, identity) is refused; with a link to a secure page only the link is sent, on Telegram and by mail | yes |
| Consent or approval | The ERP asks one question with two to four buttons. The outsider presses one. The ERP keeps the answer, the time, the exact wording sent and the verified account against the record; the bot's message loses its buttons and shows the choice; the department's thread is told. One answer only. A record of consent, **not a signature** | yes (the call; no ERP document uses it yet) |
| Consent not answered | After `consent_expiry_hours` it is marked expired; the buttons go; the thread is told | yes |
| Wrong department | A member of the room types `!move <department>` in the thread. The outsider is told (department names only); the thread is closed in the old room; the next message goes to the new one. Nothing goes along unless the mover adds `+N` (the outsider's last N messages) | yes |
| Front desk assigns a department | The same `!move`, from the front desk's thread. For someone the ERP does not know, the front desk may choose any department | yes |
| Front desk waiting | The admin is alerted once per thread after `front_desk_wait_minutes` working minutes; it closes when a member answers or the thread is moved | yes |
| A member's mistake | Within `member_edit_minutes` an edit of one's own message reaches the outsider as an edit and a deletion removes it for the outsider; the log keeps every version and who deleted. Later the bot says to send a correction | yes |
| Not started the bot | The ERP mails the message with the bot's link and keeps it as not delivered on Telegram; the room is told | yes |
| Telegram or the bot unavailable | Blocked: mail at once. Unreachable or not set up: mail after `delivery_tries` tries. No mail address on the record: the room is told to reach the person another way | yes |
| Monthly review | One item in the admin inbox a month, on or after `review_day_of_month` | yes |

## 4. The rules (logic)

| Rule | Who decided, when |
|:--|:--|
| Only the bot; no employee or shared Telegram accounts, no web chat | owner, 3 December 2026 |
| Default channel for short communication with all outsiders | owner, 3 December 2026 |
| No personal numbers; project staff do not engage outsiders | owner, 3 December 2026 |
| Departments have separate internal and outside rooms; selected members only | owner, 3 December 2026 |
| The number is accepted only when Telegram shows it is the sender's own | owner, 3 December 2026 |
| One permanent thread; never archived | owner, 3 December 2026 |
| The outsider sees only the department's name; inside, the sender is shown | owner, 3 December 2026 |
| Routing and front desk as in part 3 | agent proposal, owner "go", 3 December 2026 |
| The ERP holds the one member list; members cannot invite; additions by another route are removed and reported; project staff refused; leavers and department changes removed; changes logged | agent proposal, owner "go" |
| Top management and department heads are not added automatically | agent proposal, owner "go" |
| Everything typed in an outside thread goes to the outsider; internal talk stays in the internal room | agent proposal, owner "go" |
| Employees may edit or delete for 15 minutes; our log keeps both, with who did it | agent proposal, owner "go"; built 5 December 2026 |
| Everything is saved on arrival in an ERP log nobody can edit | agent proposal, owner "go" |
| Salary, bank and identity details are not put in a message; a link to a secure page is | agent proposal, owner "go" |
| A consent button is a record of consent, not a signature | agent proposal, owner "go"; built 5 December 2026 |
| A wrong landing is moved by a member; the outsider is told; only the messages the mover selects go along | agent proposal, owner "go"; built 5 December 2026 |
| The admin is alerted when a message waits at the front desk more than 30 working minutes | agent proposal, owner "go"; built 5 December 2026 |
| Someone who has not started the bot is mailed its link; with Telegram or the bot blocked the ERP falls back to mail | agent proposal, owner "go"; built 5 December 2026 |
| A file for an outsider without mail goes through the bot as a link of ours, with a record, never as the file | owner, 29 December 2026; built the same day. Replaces "files are not passed on" (5 December 2026) for files we send |
| That link is tied to the checked person, ends by itself and can be withdrawn; a forwarded one does not stay open | agreed with the owner, 29 December 2026 |
| Who may send files: everybody on the outside room's list | agent default, 29 December 2026; the setting `telegram_files_for_everybody` |
| The admin reviews the member lists monthly | agent proposal, owner "go"; reminder built 5 December 2026 |

**Settled while building the first part** (5 December 2026; defaults chosen by the agent under the owner's "go"
of 5 December 2026 to keep building the agreed plan; each can be changed):

| Point | What was built | The alternative |
|:--|:--|:--|
| How a member's reply reaches the ERP | The ERP reads each outside room every minute; the chat server never calls the ERP | The chat server pushes each message to the ERP at once (the bot gets a call-back address) |
| A number written without a country code in the ERP | It gets the site's default country code (a setting, 91); numbers are compared whole | Compare the last ten digits only |
| Two parties of the same kind with one number | A duplicate: front desk | Offer both |
| One supplier and one customer with one number | Two relationships: the menu | Front desk |
| A number another Telegram account verified earlier | A doubt: front desk; histories are not joined | Treat as the same person |
| A verified outsider shares a different number | Not changed; the admin is alerted and checks | Replace the number |
| A message sent before the menu choice | Held, and delivered to the chosen department | Ask to send it again |
| How long a menu choice lasts | `menu_choice_hours` from the last message, then the menu again; `/department` shows it at any time | Until changed |
| A kind of contact with no route | Front desk | Refuse |
| Which kinds of contact exist | Supplier and Customer | Add employees, job applicants, leads |
| A member's department changes | Taken off every outside room's list; the admin is told and adds them again if wanted | Only told |
| A person not on the list found in a room | Removed and reported as critical | Only reported |
| An outsider writing too fast | Above `inbound_per_sender_minute` the messages are dropped unread, not saved; told once | Save everything |
| Files, photos, voice an outsider sends | Not passed on; the thread shows that one was sent, and the outsider is told that we could not take it. Files we send: replaced on 29 December 2026, see the rules above | Pass files on |
| Who may read the log in the Desk | The admin | Also the room's members |

**Settled while building the second part** (5 December 2026; defaults chosen by the agent under the owner's "go"
of 5 December 2026 to keep building the agreed plan; each can be changed):

| Point | What was built | The alternative |
|:--|:--|:--|
| How a member asks for a move | A line typed in the thread: `!move <department>`. A line starting with `!` is never sent to the outsider | A screen in the Desk |
| What goes along with a move | Nothing, unless the mover adds `+N`: the outsider's last N messages, as copies (up to `move_messages_max`) | Choosing single messages on a screen; taking the department's own answers along |
| Where the front desk may send someone the ERP does not know | Any department with an outside room: the person at the front desk decides | Only after the number is on an ERP record |
| Where a known contact may be moved | Only to a department the admin's routes allow for their kind, or to the front desk | Anywhere |
| After a move | The next message goes to the new room until the ERP's records about the number change, or the outsider chooses from the menu | For a fixed time only |
| A reply to an old message of the department the thread left | Goes to the new room; the old thread stays closed | Reopens the old thread |
| Moving back | The person's one thread in that department is used again | A new thread |
| Whom a message of the ERP is for | A supplier or a customer record; sent to the one Telegram account that verified a number of theirs | Any phone number |
| Several verified accounts for one supplier | Not guessed: mail, unless the caller names the number | Send to all of them |
| What the fallback mail holds | The message's text and the bot's link (for a sensitive one: only the link to the secure page) | Only the bot's link, and the message sent on Telegram once the person starts the bot |
| When mail is sent for an unreachable Telegram | After `delivery_tries` tries (about that many minutes: all tries of one minute count as one, and never before a try of its own; longer when more than about ten people wait); at once when the bot is blocked | At once |
| A sensitive word in a text without a link | Refused; the caller must give a link to a secure page | Sent as a note "we have a message for you" without a link |
| Which words are sensitive | The admin's list (`sensitive_words`); whole words; it cannot be emptied | A fixed list in code |
| A member's own typed message with a sensitive word | Not checked (the SOP forbids it) | Refused like the ERP's messages |
| A consent's answers | Two to four fixed buttons, Yes and No by default | Only Yes and No |
| A consent nobody can be asked | Refused (`outsider_not_verified`); the module sends a message instead, which goes by mail | Kept until the person starts the bot |
| How long a consent can be answered | `consent_expiry_hours`, fixed for each consent when it is asked | Until answered |
| A consent Telegram did not deliver | Closed as "Not delivered"; a mail says a question waits in the bot | Left open |
| Working hours | Two hours of the day and the days of the week; Monday to Saturday, 9 to 18 | A holiday list; half days |
| The waiting alert | One per waiting thread, severity warning, only for the front desk | Also for departments; repeated |
| The edit window | Counted from when the ERP accepted the message; the same window for edit and delete | Separate windows |
| Someone else's edit or deletion | Nothing changes for the outsider; the bot says so | Allowed for any member |
| How many runs pass messages on at once | One, on the whole site (owner, 6 December 2026: "go with front desk and the deadlock fix"; built 29 December 2026). Who asks meanwhile is served next by the run under way; a busy database is no error | Several, which locked each other out |
| The monthly reminder | One admin inbox item (info) on or after `review_day_of_month`; the admin closes it | A mail; a task |
| Who may send from a record in the Desk | A listed member of that department's room who may read the record; `member_sends_per_hour` an hour | Anyone with a role |
| Who may read consents in the Desk | The admin | Also the room's members and the record's readers |

**What we cannot control:** outsiders can edit their messages (we are told and keep both) and delete them on both
sides (as far as known the bot is not told; to be proven on the test site, P178). Important documents therefore
also go by mail or stay behind a secure link. Telegram's servers can read bot chats.

**Known limit: a message can arrive twice.** When Telegram takes a message but its answer is lost on the way (or the ERP
cannot save right after it), the ERP cannot know that it arrived and sends it again. Telegram offers no way to ask. We
chose twice over not at all; it is rare, and the log shows one message.

## 5. In the code

Module `erpnext_drive_integrations/outside_chat` (its README lists every file, record and call). Feature switch
`cloud_features.outside_chat`, **off unless set to true**.

| Rule | Enforced in |
|:--|:--|
| A call needs Telegram's secret header, compared in constant time before the body is read | `api.telegram`, `telegram.secret_matches` |
| Only the sender's own number | `rules.contact_share`, `service._share` |
| Matching with suppliers and customers | `service.match_number` (the one place), `rules.full_number`, `rules.match_state` |
| Where a message lands | `rules.landing`, `rules.allowed_rooms`, `service._message` |
| One thread per outsider and department | `service._thread` (record Outside Chat Thread) |
| Members only from the list; project staff refused | `service.check_member`, `rules.member_problem`, `rules.wanted_members`, `rooms.sync` |
| Another route is removed and reported | `rooms.sync`, `rooms.pull` |
| The outsider sees only the department's name | `rules.outgoing`, `rooms.pull` |
| The log cannot be changed or deleted | `service.check_message`, `service.kept`, the record Outside Chat Message |
| Nothing is sent that is not in the log first | `service.send_text`, `service.flush` |
| One run at a time passes messages on; a run that dies holds nothing back | `service.flush`, `service._lock_run` |
| A busy database is logged only when it keeps a message back for more than ten minutes (`BUSY_MINUTES`) | `service._log_fault` |
| No secret in a log, an error or an answer | `telegram.call`, `telegram.TelegramError` |
| A message from the ERP: bot, else mail; the room is told | `service.notify_outsider`, `service._mail_fallback`, `service._tell_room`, `rooms.tell` |
| A sensitive word is never sent, only a link | `rules.sensitive_word`, `service._safe_text` |
| A member may send from a record | `api.send_from_record`, `service.send_from_record`, `service.member_of` |
| A consent: wording kept, one answer, right account, right message, in time | `service.ask_consent`, `rules.consent_wording`, `rules.press_problem`, `service._consent_press`, `service.check_consent` (record Outside Chat Consent) |
| A consent ends when its time is over | `service.expire_consents` (every minute) |
| Who may move a thread, and where | `rules.room_command`, `rules.find_room`, `rules.move_problem`, `service.move_thread`, `rooms.pull` |
| After a move the next message goes to the new room | `rules.landing` (`assigned`), `service._reply_room` |
| The front desk's waiting alert, in working minutes | `rules.working_minutes`, `service.check_waiting` (every minute) |
| A member's edit or deletion: the writer only, inside the window | `rules.change_problem`, `rooms.pull`, `service.edit_for_outsider`, `service.delete_for_outsider` |
| The page opens only while the person is verified and one clean match | `files.still_known`, `telegram_links.problem` |
| The admin is told when no run can begin | `service._check_runs` (every minute) |
| A file: the member's own from this room, a person known for sure, who may send | `files.send`, `telegram_links.chat_file` |
| A press: the right person and message, not too often; the newest address counts | `files.press`, `telegram_links.press` |
| The address ends, or stays with the first browser | `telegram_links.problem`, used by the link page's `service.look`, `send_code` and `download` |
| No address and no code in the log | `files.filled` |
| Taking a file back | `rooms.pull`, `files.withdrawn` |
| The monthly review reminder | `service.review_reminder` (daily) |

**Calls:** `service.notify_outsider(reference_doctype, reference_name, party_type, party, text, room or department,
triggered_by, link, email, number)`; `service.ask_consent(reference_doctype, reference_name, party_type, party,
question, options, room or department, triggered_by)`; `service.move_thread(thread, target, moved_by, take)`; the
whitelisted `api.send_from_record` (POST, signed in). In the room: `!move <department>` and `!move <department> +N`.
The module README has the full signatures and what each answers.

**Settings** (Outside Chat Settings; the admin; ranges are checked on save):

| Setting | What | Default | Range |
|:--|:--|:--|:--|
| `webhook_calls_per_minute` | calls the bot's address accepts in a minute | 600 | 60 to 6000 |
| `inbound_per_sender_minute` | messages one outsider may send in a minute | 20 | 5 to 120 |
| `text_max_chars` | longest message sent to an outsider (characters) | 3500 | 200 to 4000 |
| `menu_choice_hours` | hours a department chosen from the menu stays chosen | 12 | 1 to 168 |
| `delivery_tries` | tries before a message is reported as not delivered | 5 | 1 to 20 |
| `refused_calls_before_alert` | wrong-secret calls in ten minutes before the admin is told | 5 | 1 to 100 |
| `default_country_code` | country code of ERP numbers written without one | 91 | 1 to 999 |
| `pull_events_per_run` | room messages read in one run, per room | 200 | 50 to 1000 |
| `consent_expiry_hours` | hours a consent request can be answered | 72 | 1 to 720 |
| `front_desk_wait_minutes` | working minutes a message may wait at the front desk | 30 | 5 to 480 |
| `working_start_hour` | hour of the day working hours start | 9 | 0 to 23 |
| `working_end_hour` | hour of the day working hours end (later than the start) | 18 | 1 to 24 |
| `member_edit_minutes` | minutes a member may edit or delete a sent message | 15 | 1 to 120 |
| `move_messages_max` | most messages that may go along with a move | 10 | 0 to 50 |
| `member_sends_per_hour` | messages one member may send from records in an hour | 30 | 1 to 600 |
| `review_day_of_month` | day of the month of the review reminder | 1 | 1 to 28 |

Two settings are lists, each with a default and a checked form: `working_days` (default Mon,Tue,Wed,Thu,Fri,Sat;
one or more days of the week) and `sensitive_words` (default: salary, payslip, pay slip, bank account, account
number, ifsc, aadhaar, pan number, pan card, passport, password, otp; 1 to 200 entries of 2 to 40 characters;
empty means the default, so the list cannot be emptied). A number that was never saved counts as its default, a saved 0
as 0; only when the saved working hours end at 9 or before and no start was saved, they count from midnight. Every
setting is the admin's (System Manager) and every change is kept in the versions.

The admin's lists are settings too: Outside Chat Room (departments with an outside room, the front desk, the name
the outsider sees), Outside Chat Member, Outside Chat Route. Default: none.

Bot tokens and the secret are not settings: they are in the private site config (`cloud_outside_chat`), with the
bot's public name (`bot_username`).

The settings of files (`telegram_files_for_everybody`, `telegram_link_minutes`, `telegram_opens_per_hour`) are with the other
links' settings: [Files and links](files-and-links.md).

**Refusal codes:** the bot's address `not_available`, `not_permitted`, `too_large`, `rate_limited`, `failed`;
rooms `room_label_needed`, `room_department_needed`, `department_taken`, `front_desk_exists`; members
`member_user_invalid`, `project_staff`, `member_duplicate`; routes `route_invalid`, `route_duplicate`; settings
`setting_out_of_range`; the kept records `service_only`, `log_unchangeable`, `kept_record`; a member's message not
sent `text_empty`, `text_too_long`, `file_attach_again`, `file_not_sent`, `file_person_unsure`, `file_role`, `file_limit`; a press
on a file's button `file_gone`, `file_ended`, `file_used_up`, `rate_limited`; a message not passed on `file_withdrawn`, `telegram_blocked`, `telegram_unreachable`,
`telegram_failed`, `not_configured`, `not_test_recipient`, `chat_not_configured`, `room_not_made`, `room_not_ours`,
`chat_failed`, `no_front_desk`, `not_started`, `several_accounts`; a message about a record `room_unknown`,
`record_needed`, `party_unknown`, `sensitive_text`, `link_invalid`, and from the Desk `not_a_member`,
`record_not_permitted`, `rate_limited`; asking a consent `consent_options_invalid`, `outsider_not_verified`; a
press on a consent button `consent_not_yours`, `consent_not_verified`, `consent_answered`, `consent_expired`; the
consent record `consent_closed`; a move `move_not_member`, `move_thread_closed`, `move_unknown_room`,
`move_same_room`, `move_not_allowed`, `move_count_invalid`; a member's edit or deletion `edit_nothing`,
`edit_not_writer`, `edit_already_deleted`, `edit_window_passed`.

**Checked automatically:** `tests/test_outside_chat.py`, `tests/test_outside_chat_second.py` and `tests/test_outside_chat_files.py` fail when a
setting or a refusal code in the code is missing from this guide or the module README.

## 6. Setup checklist

- [ ] Two bots exist (production, test); tokens in the secret store.
- [ ] Chat runs; the chat stack was re-rendered so `#outside-…` is reserved for the bot.
- [ ] `cloud_outside_chat` is in the private site config; on the test site with `test_recipients`.
- [ ] `cloud_features.outside_chat` is true.
- [ ] The public route for the bot's address exists (P178, not built) and `service.connect` answered ok.
- [ ] Rooms, the front desk, members and routes are entered; each room shows a chat room after the hourly run.
- [ ] A made-up outsider shares their number, lands in the right department and is answered without a name.
- [ ] A stranger lands at the front desk; a project user cannot be put on a list.
- [ ] `bot_username` is in the site config; a message to a supplier without Telegram arrives by mail with the
  bot's link.
- [ ] The working hours, the working days and the sensitive words are what the company wants.
- [ ] A front desk member moves a stranger's thread with `!move <department>`; the next message lands there.
- [ ] A made-up outsider presses a consent button; Outside Chat Consent shows the answer, the time and the wording.
- [ ] A member edits and deletes a message within the window; the outsider's chat follows; the log keeps both.
- [ ] A member attaches a file; the made-up outsider presses the button and downloads it; the member deletes the message and
  the file opens no more. Try it in Telegram's own browser on an Android phone and an iPhone.

## 7. SOPs and related guides

[Outside communication SOP](../sop/outside-communication.md); [Chat](chat.md); [Sign-in](sign-in.md);
[Inviting and onboarding](invite-and-onboard.md); [Admin alerts](admin-alerts.md); work items P178, P73, P146,
P144.

AI-assisted by Claude Code.
