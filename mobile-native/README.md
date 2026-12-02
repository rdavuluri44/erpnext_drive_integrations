# Native Android app (in progress)

The Android app rebuilt in Kotlin with Jetpack Compose (owner and developer decision, 26 November 2026). It will
replace the Expo app in `mobile/` when it does everything that app does and passes the same checks; until then
the Expo app stays the app in use and this one is installed beside it for testing.

**State: Phase 0 (foundation), the first four parts of Phase 1 (the fingerprint lock, the safe, the connection,
sign-in) and attendance.** Sign-in waits for the server's sign-in client on the test site (P105 part 4); until then
a test build without a server address runs against stand-ins.

- **Attendance** (`core` `Attendance`, `app` `AttendanceScreen.kt`, `TeamScreen.kt`, `ServerAttendance.kt`,
  `PhoneSenses.kt`), under More, Work: "My attendance" (check in and out at the site with the place and, where the
  site asks, a selfie; correct a returned day) and "My team" (mark the workers by hand, present with a photo or
  absent with a reason, and send the sheet for approval with one fingerprint). A real build shows them only while
  someone is signed in and reads `custom_hr` on the server: reading calls as GET (`bootstrap`, `my_attendance`,
  `team`, `my_records`, `entry`), saves as POST with their request IDs, refusals by their `code`. The place is one
  fresh fix with the phone's "made up" mark (permission "precise location while in use", asked when first needed);
  the photo is taken by the phone's camera app into the app's private cache (a FileProvider for that one folder),
  turned upright, made at most 1600 px and the file deleted (also at start and at sign-out). **Not yet:** an entry's
  photo on the team's entry page (`entry_photo` is an image download the connection does not read), face
  attendance, working without a connection.

## Purpose

One app for phones and tablets that staff can read in sunlight, that works without signal, and in which every
tap leads to a finished screen. This folder currently holds the foundation every later feature is built on:

- **The rules module** (`core`): pure Kotlin with no Android in it, so it is tested on any computer and can later
  be shared with an iPhone app.
  - `Money`: exact decimals, shown the Indian way (1,50,000.00); refuses anything that is not a plain amount.
  - `Trace`: the data-flow tracker. Every action gets one tracking number (its request ID); each of eight points
    its data passes (screen, phone store, network, gateway, server function, read-back, follow-up, display) writes
    a mark. The first red mark names where it went wrong. Reports leave values out unless a test build asks.
  - `ReadBack`: after a save, compares what was sent with what the server stored, field by field and by kind
    (text, whole number, decimal, date and time, yes/no); names a time-zone shift as one.
  - `Palette`, `Contrast`, `OutdoorSwitch`: the colours of the three looks (light, dark, outdoor) by their job,
    the WCAG contrast formula, and the bright-light switch with two thresholds so the look does not flicker.
    A unit test checks every text and status colour against every background in every look (7:1 or more;
    10:1 outdoors).
  - `Saver`: the one place every save passes through. It sends, sorts the answer to the point where it failed
    (no connection, signed out, not allowed, refused by a server rule, server failure), reads the record back and
    compares it, writes every step into the trace, and returns a plain sentence for the person. The network itself
    is an interface until Phase 1, so every path is tested without a server.
  - `Format`: the fixed ways of writing dates ("26 Nov 2026", "Today, 08:57") and waiting times ("12 min", "3 h",
    counted from when the thing started waiting), and cutting long text at a word.
- **The app shell** (`app`): a look that adjusts to the person's phone by itself: day or night mode, the phone's
  font size (all sizes in sp, none below 15) and its own font, and **Outdoor mode** in bright light from the
  light sensor (strongest contrast, larger and heavier type), automatic by default and switchable by the person.
  Wallpaper colours are deliberately not used: a status colour must mean the same on every phone. 56 dp touch
  targets, status always as a mark and words, edge to edge with readable system bar icons in every look, no white
  flash at start in night mode. The app's icon is its own mark, a white key on the accent colour, as one drawing
  for every phone's icon shape and for themed icons; Android 12 and newer show it on the page colour while the
  app starts (Android 9 to 11 show the plain page colour). A frame that shows a bottom bar on phones and a side rail on tablets with the
  owner's five places of 29 November 2026 (Cockpit, Tasks, Inbox, Chat, More; the app opens on Cockpit; only More
  is finished, the others are in test builds only, against stand-ins, and a real build shows no made-up number on
  the bar). More is in three groups: Work (Mail and HR, test builds only; More shows the unread mail in words),
  This phone and the app, and Test builds only. A mail alert opens More, Mail. Behind More three
  finished screens: **Data trace** (list and detail; side by side on a tablet), **This phone** (fingerprint sensor,
  secure chip, Android version, checked for real) and **Display** (the look in use and the two Outdoor switches).
- **Building blocks with rules built in** (`Parts.kt`): a plain status line cannot be tapped and must not name an
  action; a message that needs the person to act cannot be created without its action. The look of every screen
  comes from these: a cool white page with white **row cards** (an icon in a tinted square, a title, one line, and
  a status **pill** that moves under the text at large font sizes), tinted **notice cards**, and one wide main
  button. The tints behind a status are part of the tested palette; Outdoor mode uses heavy lines and no tints.
- **The Welcome screens** (`core` `Welcome`, `app` `WelcomeScreen.kt`): the app's first screen is decided by a
  rule, never by the person, from what the phone knows (its key) and what the server says about this phone's
  access request: request access, pending approval (two approvers, with cancel that asks once more), refused with
  the reason, ran out, approved and make your key, unlock, and "your key is gone" with the reason. A key on the
  phone always wins; "approved" needs both approvers in any order. "How it works" opens from every situation and
  leads back. The sign-in's own screens ("Sign in", "Signing you in", "Not finished" with try again or sign out,
  and "Update the app", which offers nothing else) are real. **Not live:** the server part for access requests and the fingerprint lock do not exist yet, so the
  screens run against a stand-in (`WelcomePreview.kt`) that only test builds can reach; no key is made and
  nothing is sent.

- **The fingerprint lock** (`core` `Lock`, `app` `PhoneLock.kt`): the app opens only after a strong fingerprint
  match. A key is made inside the phone's secure chip (StrongBox where the phone has one) that can be used only
  for the moment of one match: no PIN, no pattern, no weak face unlock. After making it the app reads back what
  the phone really did and deletes a key that is protected less than asked. That key locks a random data key, and
  holding the data key (in memory only, overwritten when dropped) is what "open" means, and the safe (below) is
  locked with it. Rules (the numbers are settings with these defaults, see Settings): 5 misses in a row erase the key (each miss is written at once, so closing the app does
  not give tries back; the miss that makes the phone lock its own sensor counts too); a fingerprint added to the phone destroys it (the chip does this); away from the app for
  3 minutes, or the app's process ended, and the fingerprint is asked again. The real "Welcome back", "Make your
  key" and "Your key is gone" screens are in use. A key is made only after a sign-in. **Stand-in:** a test build
  without a server or client ID has nobody to sign in, so a phone without a key goes straight to "Make your key"
  (a real build never does).

- **The safe** (`core` `Seal`, `app` `Safe.kt`): the one place for anything secret on the phone (the sign-in tokens
  from the sign-in part on). Each value is sealed with AES-256-GCM under the data key, with its own random starting
  number and its name bound in, so a stored value cannot be read without a fingerprint match, passed off under
  another name, or changed unnoticed. A locked app writes nothing, and the data key cannot be wiped in the middle of a use. The safe is emptied when the key is erased and
  when a new key is made; nothing is in a backup. It holds the sign-in tokens and the server's last start answer
  (see Sign-in), and in test builds a test note saved from "This phone".

- **The connection** (`app` `HttpTransport.kt`): the one real `Transport` behind `Saver`, built on the platform's own
  HTTP client (no added library). It talks to the one configured server and to nothing else (a redirect is handed
  back, never followed, and reads as "signed out"), encrypted only (the device's own loopback address is the single
  exception, for the tests' pretend server; the manifest forbids cleartext as well), sends the tracking number with
  every call (`X-Request-ID`) and the sign-in token only as a header. It reads ERPNext's answers: the record's
  fields, the server's own refusal sentence, 401 as signed out, 403 as not allowed; a page where an answer should
  be (a hotspot's or a sign-in page) is never taken for "saved". Numbers are written out in full (never "1.25E7"),
  so an amount of a crore or more stays an amount. Every call carries the signed-in person's token (see Sign-in);
  test builds have "Try the connection" on Data trace, which makes one real call and shows where it stopped.

- **Sign-in** (`core` `SignIn`, `app` `Account.kt`): the person signs in with their passkey in the **phone's own
  browser** (never a page inside the app), through the server's OAuth with PKCE S256 (a public client, no secret,
  scopes `all openid`). The browser hands back a one-time code through an **https App Link** (one host, one path,
  `autoVerify`; no private scheme). The link is believed only as the answer to the attempt this phone started: its
  `state` is compared first, it is used once, within 10 minutes (the server's code lives that long), and for one
  host and path; anything else is refused and nothing is sent. The code is exchanged for tokens, which wait in
  memory until the key is made and then live **only in the safe**. Then `bootstrap`: who the person is, their sites,
  `settings` (through `settingsMap` and `AppSettings.parse`), `contract` and `minimum_app_version`. An app older
  than the minimum shows "Update the app" and nothing else; an unknown `contract` lets the person in with one line
  that the server is newer. The three lock numbers are kept unsealed (the door needs them before the fingerprint),
  each the **stricter** of the kept and the sent value. Without a connection the app opens from the last start
  answer, kept in the safe.
  - Every call carries the token; a token about to run out is renewed first; a 401 gets **one** renewal and the
    call once more; a refused renewal (or a second 401) means signed out: the tokens go, the person's other data
    stays for them. No answer to a renewal keeps the sign-in. One renewal at a time.
  - **Sign-out** (More → This phone, asked once more) wipes, before anything is sent: the attempt in the browser,
    the fingerprint key with its locked data key and misses, the safe whole (tokens, start answer, test note), the
    open app, every alert and the reminder, who was signed in and the kept lock numbers, Data trace, the unsent
    leave form and new task with their request IDs, and the settings in use. Then the server is told (the alert
    address removed, the token revoked); without a connection it says so. Not wiped: the two Outdoor switches.
  - **A different person** signing in on a phone that holds another's data: the same wipe, first. The same person
    again keeps their data.
  - The path table (30 rows, one test each) is at the top of `core` `SignIn.kt`; `SignInTest` checks the rules,
    `AccountTest` plays every row against a pretend server.
  - **Not tested until the server's sign-in client exists on the test site (P105 part 4):** a real passkey sign-in,
    the App Link's verification on a phone (Chrome and Samsung Internet), the gateway with the app's own token,
    revoke, and how long the server's tokens and the browser session last.

- **Chat screens** (`core` `Chat`, `app` `ChatScreen.kt`), to the owner's layout (P73, draft #171): spaces, then
  the department rooms of a space, then conversations (open first; archived after 72 hours without a message, by
  the clock; a reply brings one back), then a conversation's messages with the writing line. Spaces and rooms come
  from the server in its order; rooms the person is not in, and spaces left empty, are never shown. Writing only
  where the server lets the person post (`mayPost` per room; in the announcements room every member may post unless
  the server says otherwise); "Make a task" on a message for managers only (the server's rule; a setting can only
  switch it off), behind a confirm page; the task carries the room and the message (`chat_room`, `chat_event`), the
  server makes one task per message, and after a lost answer the page is locked as sent ("Try again" or "Discard"). One line says that company chat is not
  private. A message written without a connection waits, marked in words. The 7-day keep is a rule in `core` (`Chat.kept`), used once messages are stored on the phone. Phone: one
  view at a time; tablet: lists and conversation side by side. **Not live:** no chat library, chat server or
  sign-in yet, so the screens run against a stand-in (`ChatPreview.kt`, test builds only, with test switches for
  the signal and for "manager"); nothing is sent or stored.

- **Tasks** (`core` `Tasks`, `app` `TasksScreen.kt`), the owner's team tasks (P121, draft #169): Mine (overdue,
  today, this week, later, to confirm, given by me) and Team (for supervisors and above, overdue first); a task's
  page with its state, people, what finishing needs and its history; only the actions the server's `can` list
  offers, each with what it does and whether it can be taken back, a reason or note where needed, signed with the
  fingerprint; a new task, always with a due date, today or later (the server's rule, `date_needed`), sent with a
  request ID that a retry repeats (after a lost answer the page says the task may already have been added and to
  look in Mine first); the result page, including "changed since you opened it". The rules follow #169's
  `rules.py` row by row (73 path-table rows, one test each). **Not live:** the screens run against a stand-in
  (`TasksPreview.kt`, test builds only). The task calls are on main: names next to the people, `finished()` and a
  `photo` as proof on `act` (#198), and `request_id` on `add` and `act` (#202: the same ID again after a call that
  was carried out answers its first answer; a refused call keeps nothing; the same ID with other content is refused).
  Connecting the screens to them is the next piece; until then the app sends no `request_id` on `act` and keeps
  its careful words after a lost answer.

- **HR** (`core` `MyHr`, `app` `HrScreen.kt`), under More: leave balances, "Ask for leave" with its rules and plain
  refusals (dates, half day, holidays, overlap with my own requests, balance, reason length), my requests and
  cancel (confirmed first, signed), my attendance this month, payslips (net pay through `Money`, hidden until
  "Show", forgotten when the page is left), holidays. The unsent form and its request ID survive leaving HR; a new
  ID only after the server accepted. Nothing to sign without a connection. **Not live:** the stand-in
  (`HrPreview.kt`, test builds only) sends through the real `Saver` to a pretend server. Missing on the server: a
  call to apply for and cancel leave; the HRMS calls are those of the Expo app, not yet confirmed against HRMS 16.

- **Mail screens** (`core` `Mail`, `app` `MailScreen.kt`): the received mail as conversations (the list is called
  "Received", because "Inbox" is the approvals place), folders, reading, reply, reply to all, forward and a new
  mail. Built in: mail from outside the company says so (only an exact company domain counts as inside);
  pictures from the internet are not loaded until asked for; a link shows the host it really leads to (a name before an "@" ignored) and is opened only after a yes; a link
  the app cannot be sure about cannot be opened at all (special or look-alike letters, which programs convert
  differently from browsers; a host written as a number or without a dot; any character outside plain ASCII); a mail to someone
  outside says so before it is sent; Send exists only when the mail can be sent. Attachments open inside the app;
  "Save to the phone" appears only when its setting is on (off by default, owner's decision). **Not live:** there is no mail sign-in
  yet, so the screens run against a stand-in (`MailPreview.kt`) that only test builds can reach; nothing is sent,
  no link is opened, and there is no file viewer and no picture loading yet.

- **Cockpit, the first place** (`core` `Today`, `app` `TodayScreen.kt`): cards made by one rule from what the server
  says exists for the person, never from a job title: my attendance, my team, returned to me, waiting to send, to
  verify, to approve, face queue, access requests, my sites, faces missing, my requests, chat, mail. Only what
  applies is shown; counts only, never a name, an amount or a message (what Today knows holds no free text from
  the server at all); a deadline today (or a missed one) comes first and
  says its time. One status line (up to date, no connection with the age of the numbers, a phone clock that is off), and
  "nothing is waiting" is never said when a check failed (the failed check is named) or without a connection. A card is a button only when
  its screen exists. **Not live:** it runs against a stand-in (`TodayPreview.kt`) with made-up days for seven
  roles and six situations, in test builds only; nothing is asked from a server.

- **Inbox** (`core` `Inbox`, `app` `InboxScreen.kt`): what waits for the person's decision, what they decided, and
  where what they sent is now (three views). Waiting: what was rejected back to me first, then what is due today,
  then each kind with its oldest first, last what I delegated. An item shows its trail (who did what, when) and
  its evidence, with what is unusual said in words. **Two decisions only: Approve and Reject.** Each is signed
  with the fingerprint, and the fingerprint question says what is signed (for money with the amount); a miss
  counts as at the door. Approve is offered only after the person said they looked at the evidence. A rejection
  has an optional reason, and the sender is told (for attendance it goes back to be corrected; other approvals have the
  actions their workflow defines, which the real connection must show). There is no "decide later": a person
  who does not decide now delegates it or taps "Remind me in 2 hours". Without a connection
  nothing can be decided; nothing is shown as decided before the answer came; "someone else decided first" and
  "it changed after you opened it" each have their own answer. **Not live:** it runs against a stand-in
  (`InboxPreview.kt`), test builds only, with made-up items; the fingerprint question is the real one. Not built:
  approve many, the history filter, tablet side by side, correcting a rejected item.

- **Attendance, worker by worker** (`core` `Review`, `app` `ReviewScreen.kt`): an attendance approval shows one card
  per worker (what was recorded, what is unusual, the photo on request). All are approved unless marked "Reject";
  a rejected worker needs a reason; the button and the fingerprint question count both sides ("Approve 4, reject
  1"), one fingerprint signs them, and the answer says what happened to each group. Entries the person marked
  themselves are shown and are not theirs to review. Rejecting all at once is the same step with one reason for
  all and covers only the person's own entries; nothing is signed from the narrowed list. The reasons offered fit the kind of approval. **Not live:**
  made-up workers, no photos; the server's calls (one decision and one reason per call) are prepared in the rules.

- **The normal alerts** (chat, mail, notices): one alert per kind with a count ("New messages in 2 chats", "3 new
  mails"); chats are counted by chat, not by message; a message in a busy room makes no sound, one to
  the person alone does; mail never does. (A "notice" kind exists in the rules but is not used: no notice signal
  comes from the server; a notice arrives as a chat alert for the Notices room.) With one chat or one mail the tap opens exactly that one, after
  the fingerprint. "Read elsewhere" lowers the count or removes the alert; looking at Chat or Mail removes that
  place's alert; approvals go by a decision only. The chat server's own signal shape (a room number and an unread
  count) is read as well as the app's kinds. **While the app is open and unlocked** nothing is put over it: an
  approval shows one line at the top with one sound, chat and mail only change the number on their place. The
  numbers on the bar are the stand-ins' made-up counts; the real ones are the servers' own counts, never a count
  of alerts. **Not live:** only test signals exist.

- **Delegation** (`core` `Delegation`, `app` `DelegateScreen.kt`): one "Delegate" button on an approval, on the
  full page of an alert and under More. "Only this one" can go to the deputy, a peer or the higher official, never
  to the thing's sender. "All my approvals until a date" goes to the deputy or a peer only, only while the person
  is on approved leave, for the leave days or fewer, and not to someone on leave in those days. Delegating is
  signed with the fingerprint, whose question says who receives what. The person who delegated can still decide;
  the receiver cannot delegate again; nothing is passed on automatically. **Version 1 makes no difference between
  kinds of approval** (a design decision, to change later). **Not live:** people, leave and the delegation itself
  are a stand-in in memory, test builds only; who may receive, the record, the leave check and the check at the
  decision belong to the server.

- **Alerts** (`core` `Alerts`, `app` `AlertCenter.kt`, `AlertsScreen.kt`): what the phone shows when something
  waits, also while the app is closed. A signal carries a kind and short fields only (for an approval: a short code
  for the sort of thing and the server's own mark of it; no document type, no document name, no site); **every word shown is a
  fixed sentence in the app, and nothing shown is ever taken from a signal**, so a wrong or forged signal cannot
  put a name or an amount on a locked phone, and an unknown kind is dropped (the server must send data-only
  signals; a ready-made notification text would be shown by Google's library itself). One alert per kind with its count
  ("3 approvals waiting"); a reminder says that it is one and for how long; "decided elsewhere" lowers the count
  quietly and the last one removes the alert. Approvals ring (the phone's silent mode wins) and, on a locked phone, show a full page with the
  alert's words, as the earlier app did; the ringing stops after 30 seconds and a quiet entry stays in the list.
  One thing waiting: the alert says its kind ("Payment waiting", never a name or an amount) and offers "Approve"
  and "Reject"; both only open that thing in the app, behind the phone's lock and the app's fingerprint, where it
  is seen first and the decision is signed. **Nothing is decided on the lock screen.** Several waiting: "Open".
  On a phone in use the phone itself shows only a banner; where the person allowed the app to show over other
  apps (permission `SYSTEM_ALERT_WINDOW`, their own switch, offered on the Alerts screen) the same full page opens
  then too: only for an approval the phone did not know yet or a reminder the person asked for, never during a
  call, at most once a minute. The app draws nothing over other apps. Phones without that setting keep the banner.
  "Remind me in 2 hours" has no chooser (the hours are a setting, 2 by default), rings at every hour of the day and repeats until nothing waits;
  it is kept by the phone's alarm service and set again after a restart (permission `RECEIVE_BOOT_COMPLETED`). Rejected items and chat messages use the normal sound, mail and notices
  none; each kind has the phone's own switch. An alert
  decides nothing: a tap opens the app behind its fingerprint lock (asked again after 3 minutes away, by default) and shows the place. A lost key
  removes every alert, and a phone without its key shows none. The Alerts screen (under More) says whether alerts can show and what fixes it, and has
  "Test my alerts" for every person. Signals arrive through Google's messaging library (the messaging part only;
  its four values are private build properties, there is no settings file and no build plug-in). **Not live:**
  nothing sends real signals yet and no phone is registered with the server (that needs sign-in); test builds
  have one button per kind of signal and show the phone's delivery address for one test from Google's console.
  The tests arrive through the phone's alarm service, so they also come when the app was closed. Until the real Inbox exists the
  reminder ends only on a "decided" signal and has no upper limit, so it stays in test builds.

## Settings

Every operational choice is a setting, not a fixed value in the app (settings register of 30 November 2026, Part
B): for example how long a chat stays open, who may make a task from a message, one-to-one chats, the pinned rooms,
the company's mail domains, whether attachments may be saved, whether leave is asked for in the app, payslips, the
fingerprint on one's own requests and on small task steps, the modules shown, the lock's minutes (3), misses (5)
and offline hours (12, one site shift; not used yet), and the reminder's hours. Only the logic decided with the
owner (Part A) is fixed, and what the server refuses otherwise: a new task's due date (always one, today or later)
and who makes a task from a chat message (managers only) are not settings.

**The fingerprint is checked on the phone only.** `act` and `add` carry no proof of it, so until the server can
check it, a signed step means the phone asked for the fingerprint, nothing more.

- **The server decides:** `bootstrap` → `settings`, one object of plain values (yes or no, whole numbers, words,
  lists), turned into plain values by `settingsMap` (a JSON null becomes "not set", a JSON list a list). The app
  reads it with `core` `AppSettings.parse`; a missing value is its default, a wrong or out-of-range one is its
  default plus a line in the list of problems, and nothing there can crash the app.
- **The defaults live in one place:** `core` `AppSettings.kt`, each with its limits and its number in the register.
  The screens get the settings through `FrameState(settings = ...)`; the lock and the reminder alarm, which run
  without the screens, read the same values (`SettingsInUse`).
- **The lock never goes past its hard limits:** they are logic in `LockRules` (asked again after 1 to 30 minutes
  away; 3 to 10 misses; 1 to 24 hours offline), which holds them for every caller. A lock value outside them is
  the nearest limit (and a problem); a wrong type is the default.
- **A module that is off** is not in the bar or under More, a Cockpit card does not lead to it, More says no mail
  count without Mail, and "Make a task" in chat needs Tasks; More and its own screens always stay.
- **A step for someone else is always signed** (A7): the fingerprint settings for one's own requests and for small
  task steps cover only the person's own leave and their own tasks.
- **Test builds only:** More → Test builds only → *Settings preview* shows every setting, its value and whether it
  came from the default, the server or a change on this phone, and lets the tester change them for the stand-ins.
  Until the bootstrap exists, test builds start from a stand-in server that sends only the made-up mail domain. Like
  the other previews it ships as unreachable code: it cannot be reached in a real build.

## Contents

- `core/`: the rules module and its tests.
- `app/`: the Android app.
- `build.gradle.kts`: pinned versions and the one check command.
- `gradle/verification-metadata.xml`: the SHA-256 checksum of every library and build tool; a changed or
  unexpected file stops the build.

## Requirements

JDK 17, the Android SDK (platform 37) and Gradle 9.9.2 or newer (older Gradle versions have open security
advisories, see `docs/decisions.md`). No Gradle wrapper is committed. The app needs
Android 9 or newer.

## Reuse

`core` has no dependency besides the Kotlin standard library and can be copied into any Kotlin project. The
building blocks in `app` depend only on Compose Material 3.

## Configuration

The server address is set privately as well (`erpServer=https://...` in the user's own Gradle properties, outside
this repository). Without it the build reaches no server. The same holds for alerts: `erpAlertsApp`,
`erpAlertsKey`, `erpAlertsProject` and `erpAlertsSender` (the app's values in the deployment's Google project).
Without them the build shows test alerts and receives none.

Sign-in needs three more, also private: `erpClientId` (the public ID of the server's OAuth client for this app;
not a secret, but the deployment's own), `erpAppLinkHost` (the host of the return link; the server's own host
when not set) and `erpAppLinkPath` (default `/app/signed-in`). The server registers `https://<host><path>` as
the client's return address and serves `/.well-known/assetlinks.json` on that host, publicly, with the app ID and
the signing key's SHA-256. Without a client ID the build signs in nowhere and says so.

The app ID defaults to the neutral `com.example.erp.next`. A deployment sets its own in a private
`gradle.properties` (`erpAppId=...`), never in this repository. Signing keys and service files stay outside the
repository (`.gitignore`).

## Tests

```
cd mobile-native
gradle checkAll
```

runs the rules module's unit tests (287), Android lint with warnings as errors, the app's screen, connection and sign-in tests (181) and a
debug build. CI runs the same command on every push and pull request (job `native-app` in
`.github/workflows/check.yml`, Gradle 9.9.2 checked against its published checksum).

The screen tests run on the computer (Robolectric). **The robot that walks every link** opens every place in the
frame and every item on it, in the light, dark and outdoor looks, at phone and tablet width and at normal and
double font size, and fails when a destination is missing, when anything that can be tapped is under 48 dp, or
when text runs off the side. Proven once by breaking the rule on purpose (smaller buttons: five tests failed).
`tests/test_mobile_native.py` checks from the repository's side that the app stays neutral, keeps its backup and
screenshot protection, and keeps the "no action words without an action" building blocks.

Checked by hand on a phone on 26 November 2026 (Oppo, Android 15): the app starts, Data trace shows a failed and a
complete sample trace, and the detail shows the eight points with the failed one and its reason; the look turns
dark and light with the phone's night mode, the Outdoor switch changes the look, and the light sensor is read.
The key store and the fingerprint question cannot run on a computer: the lock's rules are unit-tested and its
protections are checked as text by `tests/test_mobile_native.py`. No automated test yet proves that a miss is
stored, that the fifth erases, or that leaving the app locks it; those are checked by hand on phones. Open points
from the second review: growing waits between tries (in the decision record, not built), a second copy of the
screen opened by another app can lock the app early, and a stored data key that can no longer be opened after a
match has no way out except clearing the app's data.
Checked by hand by the developer on 27 November 2026 (same phone): a key is made and opens the app; a test note
stays in the safe across a full close and reopen; five wrong fingers count the tries down, end in "Your key is
gone", and the safe is empty after a new key; the fingerprint is asked again after more than 5 minutes away (the default then) and
not before; "Try the connection" without a server address stops at the network point. The same checks were repeated by the developer on a
second phone (Samsung, Android 13) the same day. Not reported yet: a fingerprint added in the phone's Settings.
The connection tests run on the computer's own HTTP client; the phone's differs in details and has not met a real
server yet. `Safe` itself has no behaviour test (its sealing has, in `core`); its rules are checked as text.
Not yet covered: picture comparison (the robot measures sizes and positions, it does not see overlapping or
ugly layouts), Android 9 to 14, a real tablet. Not yet looked at by a person in real sunlight or at the largest
font size.

## Licenses

Our own code, AGPL-3.0-or-later like the repository. Libraries (all Apache-2.0 unless noted; the connection uses Android's own HTTP client and JSON reader), Firebase
Cloud Messaging 26.0.2 (Google) with the Google Play services and Firebase parts it brings: Kotlin 2.2.10
(JetBrains), Jetpack Compose (BOM 2026.09.00: UI, Material 3, adaptive navigation suite), AndroidX Activity
1.12.4 and Biometric 1.1.0, the Android Gradle plugin 9.2.1; for tests only: JUnit 4.13.2 (EPL-1.0), Robolectric
4.18 (MIT) and Compose's UI test library.

The icons and the app's mark are simple line drawings made for this app (our own work, same licence).

## AI-assisted development

Written with Claude Code and checked by the developer.
