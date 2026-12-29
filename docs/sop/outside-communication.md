# Communicating with outsiders through the company bot

**First and second part built, not deployed** (P178). Owner's decisions of 3 December 2026; built 5 December
2026. No ERP document sends a message or asks a consent by itself yet, and there is no screen: steps 12 and 13
describe what happens once a record uses them. Workflow, rules and settings:
[the guide](../guides/outside-communication.md).

- **Purpose:** short communication with outsiders is answered by the right department, and the company keeps it.
- **Who:** outside-room members, the front desk, the admin, the operator.
- **When:** every message from or to an outsider; when a thread is in the wrong department; on a waiting alert;
  once a month (the review); when a room, its members or the bot's secret change.

## Steps for members and the front desk

1. **Members** answer in the outsider's thread in the outside room. Everything typed in a thread there reaches
   the outsider, under the department's name, within about a minute. Discuss internally in the internal room.
2. Write only inside a thread. A message typed in the room outside a thread is not sent to anyone; the bot says
   so in the room.
3. **A file:** attach it in the outsider's thread, from Chat on your computer or in our app. The outsider gets a button that
   opens it, not the file itself. The bot says "Sent" in the thread and "Downloaded" when they have it.
   - Check first that you are in the right thread and that the outsider may have the file.
   - If the bot says we don't know for sure who the person is, ask the admin to put their number on the supplier or
     customer, then attach the file again. Do not send it another way before that.
   - **Sent the wrong file:** withdraw it in My links (Files, in our app); it closes immediately. Or delete your message in
     the thread, at any time: it closes within a minute or two. If the bot had already said
     "Downloaded", they have a copy: tell your department head.
   - Do not copy the address of a file from our chat into a message: it does not go out. Files an outsider sends in Telegram
     do not reach us yet; ask for them by mail.
4. Do not use personal numbers, personal accounts or private mail for outside communication. Project staff pass an
   outsider's request to head office and send them the bot link.
5. Do not sign with your name unless the department wants the outsider to see it. The bot adds no name; a name
   typed by hand goes out.
6. Do not type salary, bank or identity details; attach them as a file (step 3).
7. **A mistake in your own message:** for 15 minutes (the admin's setting) you can edit it or delete it in the
   chat app. An edit reaches the outsider as an edit; a deletion removes the message from their chat. The company's
   record keeps every version and who deleted. After the 15 minutes, or for someone else's message, nothing
   changes for the outsider and the bot says so in the thread: send a correction instead. What the outsider has
   already read cannot be unread.
8. Send important documents by mail as well.
9. When the bot says "Not delivered on Telegram" under **your own** message, the outsider has not received it:
   reach them by mail or phone from the office. For a message the ERP sent by itself the bot says in the thread
   how it ended: "Sent by mail instead", or "the record has no mail address: reach the person another way".
10. **Front desk:** the thread's first line says who Telegram says is writing, the verified number, and what
    the ERP knows ("no supplier or customer has this number", "several records have this number", "another
    Telegram account verified this number before"). Check who is writing against the ERP record before
    discussing anything; when in doubt, ask the outsider. Never decide on the name alone. Answer in the front
    desk thread. When you know which department the person needs, move the thread there (step 11). Ask the admin
    to correct the ERP record (the number on the supplier or customer) as well, so the ERP knows the person.
11. **Moving a thread** (a wrong department, or the front desk assigning one). Only a member of the room where
    the thread is can do it.
    1. Decide what the new department needs to see. **Nothing goes along by default.** What the first department
       saw cannot be unseen, and what it holds stays there.
    2. In the outsider's thread type `!move <department>`, with the department's name as the outsider sees it
       (for example `!move Purchase`; `!move Front desk` sends it back to the front desk). To take the outsider's
       last messages along add how many: `!move Purchase +3`. A line that starts with `!` is never sent to the
       outsider.
    3. The bot tells the outsider that their conversation was passed on, with the two departments' names and
       no person's name. It writes in the old thread who moved it and that the thread is closed there, and in
       the new thread who moved it here and what the outsider was told.
    4. If the bot answers "Not moved", it says why: no room of that name (it lists the rooms), the thread is
       already there or already moved, or this kind of contact may not reach that department (the admin's
       routes). For the last one, ask the admin; do not work around it.
    5. Do not type in the old thread any more: it is not sent. The outsider's next message arrives in the new
       room. Tell the new department in its internal room if the matter is urgent.
12. **A message about an ERP record** (when a record has that function): it goes out under the department's
    name, and the bot notes in the thread what was sent and for whom. A text with salary, bank or identity words
    is refused: send the link to the secure page instead (not one of our file links: attach the file in the thread).
13. **A consent or approval button:** the ERP asks, the outsider presses, and the thread shows the answer. It is
    a record of consent, **not a signature**: where a signature is needed, get one. An answer cannot be changed;
    if the outsider says it was a mistake, tell the department head, note it in the thread, and ask again.

## Steps for the admin

14. **Rooms:** in the Desk, Outside Chat Room: one row per department that deals with outsiders (the department,
    and the name the outsider sees), and one row marked "Front desk". The chat room appears within the hour. A
    room is never deleted: switch it off.
15. **Members:** Outside Chat Member: the room and the person. Add and remove members only here. A person on a
    project site or team is refused. To take someone off, clear "On the list"; rows are not deleted.
16. **Routing:** Outside Chat Route: which kind of contact (Supplier, Customer) may reach which department. One
    department for a kind: the contact lands there. Several: the contact chooses from a menu of those. None: the
    front desk.
17. **Review the lists monthly.** The admin inbox shows "review the member lists of the outside rooms" once a
    month (the day is a setting). Then:
    1. Open Outside Chat Member, one room at a time.
    2. For every person: do they still work in that department, and should they still answer outsiders? Clear
       "On the list" for anyone who should not.
    3. Every room has at least two members; the front desk has two or three.
    4. Open Outside Chat Room: every room still needed is on; a department that no longer deals with outsiders
       is switched off.
    5. Look at the versions of the rooms, members and routes for changes you do not recognise.
    6. Mark the inbox item done. Record nothing else: the lists' versions are the record.
18. **When a message is waiting at the front desk** (the alert "a message is waiting at the front desk"; it
    comes once for each waiting thread, after 30 working minutes by default):
    1. Open the front desk room and find the thread (the alert links to the thread's record).
    2. Reach a front desk member (chat, then phone). If nobody can answer, answer yourself if you are on the
       front desk's list, or put a member on the list (step 15).
    3. The alert closes by itself within a minute after a member answers in the thread or moves it. Do not
       close it by hand while the outsider still waits.
    4. If alerts keep coming: the front desk has too few people or the working hours in the settings are wrong.
       Change the list or the settings.
19. **Settings to keep right** (Outside Chat Settings): the working hours and days (they decide when the waiting
    alert counts); the sensitive words (add the company's own; the list cannot be emptied); the hours a consent
    can be answered; the minutes a member may edit or delete.
20. **Alerts in the admin inbox** (source `outside-chat`), and what to do:

    | Alert | Do |
    |:--|:--|
    | Someone not on the list in an outside room (critical) | The bot has removed them or refused their message. Find out how they got in (the chat server's admin tools) and what they could read; tell the owner |
    | An outsider's message reached no room (critical) | Open Outside Chat Message, filter "Not delivered"; answer the outsider by mail or phone; check the chat server |
    | There is no front desk room (critical) | Mark one room as the front desk and give it members |
    | A member was taken off a room's list | They left, joined a project or changed department. Add them again only if they should still answer outsiders |
    | Calls to the bot's address with a wrong secret | Tell the operator: the secret may differ between Telegram and the site, or someone is probing |
    | An outsider shared another number | Check identity with the person before anything is changed; see "When it goes wrong" |
    | One sender is writing too fast | Look at the sender in Outside Chat Contact; the limit is a setting |
    | A room address is held by a room the bot did not make | Tell the operator; nothing is posted there |
    | A message is waiting at the front desk | Step 18 |
    | Review the member lists of the outside rooms (info, monthly) | Step 17 |
    | A room was not told about a message the bot sent | The chat server or the room was away for a day. Open Outside Chat Message, filter "Room told: Not posted", and tell the department what went out |

## Steps for the operator

21. **The bot's token and secret** are kept in the secret store and reach the site through the private site
    config (`cloud_outside_chat`; the names are in the module README). They are never typed into a chat, a
    ticket, a log or the repository. The test site uses its own bot and lists its enrolled test recipients. The
    bot's public name (`bot_username`) goes there too: fallback mails carry its link.
22. **Register the address with Telegram** once, and again after the secret changes:
    `bench --site <site> execute erpnext_drive_integrations.outside_chat.service.connect`. It prints `ok` and the
    kinds of update asked for, nothing private.
23. **Changing the secret or the token** (a leak, a leaver with access, yearly): put the new value in the secret
    store, redeploy the site config, run step 22. Calls with the old secret are refused from that moment. Follow
    [secret exposure and rotation](secret-exposure-and-rotation.md) when it was exposed.

## What is recorded, and where

The ERP keeps every message received and sent (Outside Chat Message: direction, department, thread, the employee
who wrote, the time, Telegram's ids; an outsider's edit as a second row), every outsider with their verified
number (Outside Chat Contact), every thread (Outside Chat Thread), and every change of rooms, members, routes and
settings (their versions). Nobody can edit or delete a message. Also kept: every consent (Outside Chat Consent:
the exact wording sent, the answer, its time, the verified account, against the ERP record; a record of consent,
not a signature); every move (on the old thread: where to, who, when; in the log: what the outsider was told and
copies of the messages that went along); every edit by a member (a new row beside the first version) and every
deletion (a row with who deleted and when); for a message of the ERP: whose action sent it, whether it arrived,
and whether mail went instead. The mover, the member and the admin record nothing by hand.

## When it goes wrong

- **Landed in the wrong department:** move the thread (step 11), and tell the admin if its content was
  sensitive.
- **Moved to the wrong department:** a member of the room it is in now moves it again, or back.
- **The outsider pressed the wrong consent button:** the answer stays as it is. Note it in the thread, tell the
  department head, ask again.
- **A message with a mistake, after the 15 minutes:** send a correction; do not delete in the room and assume
  it is gone.
- **Someone unexpected in an outside room:** tell the admin at once.
- **Telegram or the bot down:** the ERP's own messages go by mail by themselves after a few minutes. For your
  own answers use mail from the ERP; tell the admin.
- **An outsider changes number or account:** the bot does not change the record and does not join histories. The
  admin checks identity (a call to the number on the ERP record) before the ERP record is corrected.
- **The bot does not answer at all:** the operator checks that the feature is on, the secret matches (alert
  "wrong secret"), and that Telegram can reach the address.
