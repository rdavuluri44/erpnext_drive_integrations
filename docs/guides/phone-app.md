# The phone app (UNformat ERP)

Every decision behind the phone app and its server side, in the six-part layout of the workflow guides ("Every
decision written down", owner, 1 December 2026; P162). The app's own code and build guide are in `mobile-native/`;
this guide covers what the server and the people around the app must know. Field attendance itself is in
[field attendance](field-attendance.md).

## 1. What it is for, and who uses it

**One app** (owner and management, 1 December 2026: "its only one app. not two") for every employee: what a person's
roles allow on the web, they can do in the app (owner, 22 November 2026). The face part is an add-on download for the
people who mark attendance or register faces. Used by every employee; built by the developer (the colleague's team);
set up by the admin; signed by the owner with the owner's release key (owner, 12 December 2026, P228; replaces "my
colleague signs the app and we exchange the keys after the development", 1 December 2026).

## 2. Setting it up from scratch

1. **The sign-in client and the app link** ([native app link](../sop/native-app-link.md)): the private profile names
   the app's client ID, package (`in.unformat.erp`) and signing-key fingerprints; the migrate makes the OAuth client
   by code and the server answers `/.well-known/assetlinks.json`.
2. **The release key** ([app signing](../sop/app-signing.md), P228): the owner makes it once and keeps it in their
   password manager; its SHA-256 goes, before the pilot, into production's attestation setting and `assetlinks.json`
   in the same deploy. Release builds come from the private repository's build from `main`; the owner signs them on
   their own computer with `tools/sign_app_release.sh`. Developers' computers make test builds only; one of them is the phone
   test's release build (P387): built like the real app, with TEST in its name and on its icon and the test certificate, and with
   Chat and Mail, which a production release does not show yet. It is made with `gradle :app:checkReleaseContents
   -PerpVersionCode=<number>` and the private values; `assembleRelease` alone skips the checks of the finished file.
3. **The minimum version** (`mobile_minimum_app_version`), raised when a release needs it.
4. **Phones that mark attendance:** [field phones](../sop/field-phones.md).
5. **The test site:** the test client, made-up accounts per role and the debug key's fingerprint (private
   handover).

## 3. The workflow

1. The person installs the app and signs in once, inside the app, with the phone's own sign-in key and one fingerprint;
   the app gets its token by PKCE S256. Where the build has Chat and Mail, the same fingerprint opens them: the app signs
   in to each by itself, with its own code and client, and no browser opens (P392). If one fails, the person stays signed
   in and taps "Sign in to chat" or "Sign in to mail".
2. `bootstrap` tells the app who the person is, what they may do at each site, the server's version and clock, and
   the settings.
3. The app works offline within its limits, keeps every save in an outbox with its request ID, and sends it again
   until the server answers; a resend gets the first answer back.
4. A newer release is offered in the app, which updates itself after a tap (P384); an app below the minimum version shows
   only the page "Update the app"; a restored server is noticed by the restore marker.

## 4. The rules (logic)

- **Native, not a web app:** the Android app is rebuilt in Kotlin with Jetpack Compose (developer, agreed by the
  owner, 26 and 27 November 2026); ~~the Expo app~~ stays only until the native one does everything it does; ~~an
  offline web app~~ (P23) is not built (26 November 2026).
- **Built like a production app** (owner, 22 November 2026: not "vibe-coded"): one build loop for every screen, with a
  second review by a different model for sign-in, security, payments and personal data (owner, 26 November 2026;
  P100).
- **Its name and ID:** "UNformat ERP", app ID `in.unformat.erp` from `brand.json` (owner, 28 November 2026).
- **Its places:** Cockpit, Tasks, Inbox, Chat, More, opening on Cockpit (owner, 29 November 2026); ~~Today, Inbox,
  My HR, Menu~~ (22 November 2026). Cockpit's figures are ERPNext's own number cards, read as the person (owner,
  1 December 2026).
- **Settings, not fixed values** (developer and owner, 30 November 2026): every operational choice is a server
  setting with a default; fixed in the app: every decision for someone else is signed with the fingerprint, and the
  lock stays within 1 to 30 minutes away, 3 to 10 misses, 1 to 24 hours without a connection.
- **The lock and the offline window** (owner, 27 November 2026): the fingerprint again after 3 minutes away, 5 misses,
  12 hours without a connection; photos kept offline at most 200 MB and 7 days, of the person's own sites.
  The time the phone slept counts as time away, measured with clocks nobody can set (24 December 2026).
- **Fingerprint pages** (P386, 24 December 2026): no page draws a fingerprint to touch. The page names its button; the
  phone's own fingerprint box opens after the tap and shows where the sensor is.
- **Sign-up** (owner, 27 November 2026): the user name is the full mail address; 6-digit codes by our own mail and
  WhatsApp, 10 minutes, 5 tries, a new one after 60 seconds.
- **Call limits and lanes** (P333, 22 December 2026): each server call has its own limit (20 s a read, 60 s a save,
  40 s a mail request, a file by its size). At most 6 calls run at once: 4 for ordinary calls, 2 kept for decisions and
  sign-in steps (the start call after a sign-in or unlock, and the one after a refused write, too), so those start at
  once even when 4 uploads or downloads fill the 4. One exception: the pages of the workers' face numbers, one at a time
  on a phone with face work, have no total limit and run beside the 6. The rest wait their turn, never
  refused, and the limit starts at the turn, so a call can take its own limit plus its wait: up to 2 minutes for a
  save, 80 s for a read. A call with no turn in time ends as "no answer", nothing sent, and the outbox or the screen
  tries again by itself.
- **Sign-in** (owner, 30 November 2026; P134): the app's OAuth client is made by code, public, PKCE S256 required;
  a native sign-in lasts at most 30 days from the passkey (owner, 1 December 2026; setting 1 to 90).
- **HR's requests for other people** (P283; Q6 on #383, 15 December 2026; decided by the owner, 16 December 2026): in "People in HR", HR asks for a day off for
  holiday work (compensatory leave), on-duty or work-from-home days (attendance request) or a shift for a person, each
  with the fingerprint and a reason; the person's approver on record who is HR (HR when none, and for a shift) approves or rejects it under "Requests waiting for a decision" on HR's home (an approver without an HR role cannot yet: open for the owner); a waiting request HR does not decide says why, without buttons;
  the one who asked never decides it (and never submits a day off or an attendance request on the Desk either). A
  rejected request is kept, with the reason (the person reads it on their day off or attendance request; on a shift,
  only with the Employee role, else HR reads it). Only the one who asked withdraws a request
  not decided yet; a decided one is cancelled by the one who decides it. Never on one's own or the owner's record, never twice for the same days,
  no attendance request or shift on days payroll is done (a day off for holiday work is allowed), no attendance request
  for a field worker, work from home only on approved work-from-home days. Calls: `custom_hr/API.md`
  "HR's requests for other people".

- **HR's work for other people** (developer, 14 December 2026; P282; decided by the owner, 16 December 2026): HR asks for leave for an employee and withdraws or
  cancels it, marks or corrects an office employee's day, and changes an employee's emergency contact and addresses,
  each as a signed decision on the key phone with a reason, never on their own record, and never for a field worker's
  attendance (the site's marking and the exception path stay the only way). Calls: `custom_hr/API.md` "HR's work for
  other people". The owner's answers on #383 (15 December 2026): HR also gives leave days (Leave Allocation) and changes
  an employee's mobile and personal mail; a mobile another active employee has is refused (one number, one person),
  and after a new mobile the person verifies it with "Verify my number" in More (a duplicate mobile is refused on the
  Desk too). Marking and correcting days on the phone waits for the owner's switch `hr_attendance_on_phone` (off by
  default: HR marks days on the computer's Attendance screen); Work From Home only on an approved work-from-home day.
  The owner's records are never changed from the phone. The HR person who asked for a leave for someone never
  approves it, on the phone or the Desk. A write made without signal and sent later is marked "made offline at
  <time>" in the Activity Log. Guide [HR acting for someone](hr-writes.md); every text in [the texts](hr-writes-texts.md).
- **Site entry and exit times for a missed check-in** (owner, 17 December 2026; P288; agreed on #225): on the key
  phone of a person who checks themselves in, only while the owner's switch `fence_times` is on and the person allowed
  location "all the time", the phone's geofencing notes when it entered and left the person's own site, during the
  shift and its margin; never a position or a route. Kept 45 days (`fence_keep_days`), then deleted. "I was at the site
  but missed my check-in" in HR sends an attendance request the approver decides with that day's times. Guide
  [site entry and exit times](fence-times.md); every text in [the texts](fence-times-texts.md).
- **The round scan and its voice at one's own check-in, on every phone** (owner, 24 December 2026; P381): the camera
  shows the ring of the face trial and speaks each step and hint, also on a phone without the face files. The side to
  turn to lights up and fills with the turn; the ring turns green while the photo is taken; the tick comes only with the
  server's answer. The voice uses the phone's media volume and speaks also on silent or vibrate, but there only the steps and hints, never the
  result: the page goes on to the server's answer, which is shown; at media volume 0 it is
  quiet and one line says so. The app never changes the volume or Do Not Disturb. Other music gets quieter while the
  camera is open and comes back by itself. Marking a team, registering a face and
  the new phone's step are as before.
- **"Looks like you" at one's own check-in** (the owner and the MD, 19 and 21 December 2026; P349): only while the
  owner's switch `own_face_hint` is on. A one-time card on My attendance asks "A quick face hint at check-in?"; on a
  yes the phone downloads the face model once (Wi-Fi) and a sealed copy of the person's own confirmed face (never
  anyone else's), kept in the app's no-backup folder. After the selfie it shows "✓ Looks like you" on a match and
  nothing otherwise; the check-in is never refused, delayed or changed by it, and the server's match stays final.
  The copy goes at sign-out, another person, a deactivation, a key erase or new fingerprint, a new registration, a
  "No, thanks", a tap on "Remove my face from this phone" (My attendance), when the sign-in ends by itself (the yes stays
  for the same person's next sign-in), and after `days_without_contact_wipe` days without the server: the app looks at
  each start and whenever it comes to the front, also locked or without signal. A removal the phone could not finish (a full phone) says so beside that
  button and the next opening finishes it; until then the copy is not fetched again. It also goes, silently, when the server reads faces with another model than the app (numbers
  from two models are never compared): first because nobody is registered with the new model yet, and after the person
  is registered again there is no hint and no card until an app version that has the new model; then the card asks again.
  A person without face work keeps the check-in camera without the face check (with the round scan, P381). The server sends the copy only
  to the app's own phone sign-in (`own_face`, `phone_app_only` for a browser, Desk or tablet), and only for an Employee
  record whose user link counts (#391's stamp). At most 30 asks an hour per person, fixed in code: a safety limit
  protecting the face service, not a setting.
- **The contract and the version** (owner, 27 November 2026; P104): the server answers a fingerprint of the calls
  the app uses and the minimum version; the app shows "update needed"; the server refuses no call by version.
  Since P390 the fingerprint covers every module of ours the app calls and the records whose fields it reads. An installed
  app that does not know a new fingerprint works on and says on This phone: "The company system is newer than this app. If
  something looks wrong, ask for the new version of the app." Until the new app is installed and opened it records no site
  entry and exit times (and offers no missed check-in with them), offers no corner way in a walk, and does not go on with
  a walk by itself after a lost answer.
- **Updates** (P384; agreed: owner, 24 December 2026, #225): the start answer names the newest release (`latest_app_version`)
  and the SHA-256 the owner entered (`latest_app_sha256`). The app downloads that file only from the site's own
  `/app-download` page and installs it only when the SHA-256, the signing certificate, the package and a higher versionCode
  are right. The person taps "Update now", and Android asks them each time; the first time they also switch on "Allow from
  this source" for the app. Mobile data only after a yes. Nothing on the phone is erased. Without a SHA-256 the app only
  shows the page's address. A release this phone refused for good is not loaded again. The page counts each resumed
  download (300 an hour from one internet address): with many phones on one connection some try again later by themselves.
  An older release never goes over a newer one. A phone that has not joined the private network may load this one file too
  (exactly GET `/app-download/app.apk`, no sign-in token); its other calls stay held.
- **Every save once** (owner and management, 1 December 2026: "like how Razorpay works"; P103, P157): a request ID on
  every write, a resend gets the first answer, the same ID with other content is refused.
- **First-release server points** (owner, 1 December 2026; P158): codes on every refusal, the app version on every
  saved entry, the server's clock and time zone, the restore marker, HR and the admin without an Employee record,
  real memberships per site.
- **Alerts** carry a sort and a mark, never the document or the site (owner, 28 November 2026); the rules are in the
  notifications guide on the documentation branch.
- **A late removal never takes a newer alert away** (2 December 2026, S5 on #225): every alert and removal for a
  mark carries `seq`, the order of its waiting record; the phone ignores a removal lower than the alert it shows.
  Why: a removal goes at normal priority and an alert at high, so a removal can arrive after the thing waited again.
- **Chat alerts** (P73; Chat is still a place of test builds and the phone test's release only): the phone registers with the chat server when the
  person opens Chat, and a message then shows "New message" or "New messages in 2 chats" with the normal sound, never a
  name, a room or a text, also on the locked screen; nothing is shown while Chat itself is on the screen. A tap opens the
  app (the fingerprint is asked if it is locked), then the room, if there is only one. The alert goes when Chat is opened
  or everything was read on another device. Signed out, nothing is shown. Through Google go the room's and the message's
  ID, the unread count and the time, no words and no names. If Google gives the phone a new address while chat is not
  running, chat alerts stop until the person opens Chat again. The build needs two private values, the alert
  gateway's address as the chat server calls it (`erpChatAlertsUrl`) and the app's ID there (`erpChatAlertsApp`, the
  stack's `ALERTS_APP_ID`); without them there are no chat alerts and nothing else changes.
- **Chat after a time without a signal** (owner, 27 December 2026; P406): the app reads the older messages of each room again by
  itself. A room that shows nothing yet says "Reading." or "The conversations could not be read yet. The app tries again by
  itself."; "No conversations yet." means that there are none. An open conversation stays open and keeps the typed text.
- **A new role shows while the app is open** (owner and MD, 25 December 2026; P396): when a person's role, place in a site's
  team or account changed, their phone is told, and the open app reads the start answer again. New pages appear at once and
  one line says "Your access has changed. The app is up to date."; what is typed on the open page stays. A page they may no longer
  use closes with a sentence. A fingerprint question, a face capture or a save on its way is finished first. If the alert is
  lost, the app finds the change by one number that comes with a call it makes anyway: at the return to the front and at most
  every 5 minutes. The alert and the number give nothing: only the start answer decides what is shown, and the server
  checks every call, as before.
- **The app asks for alerts by itself, once per install** (owner and MD, 24 December 2026; P382): on the first open after
  sign-in its own page says why and "Allow alerts" opens the phone's question; while approvals cannot ring on the phone,
  Cockpit shows everybody a line with the button that repairs it. Alerts come before the battery question.
- **The battery setting is asked for once** (owner and MD, December 2026; P334): on the first open after sign-in the app
  says one line and "OK" opens Android's own "Allow" pop-up; the phone's settings page only where that does not open. On
  Xiaomi, Redmi, POCO, Oppo, Realme, OnePlus, Vivo and iQOO a card on Cockpit then shows the maker's own steps, also
  after "Allow" (Android's pop-up does not switch on Autostart). Each once per install, never again by itself; the
  buttons under Alerts and under This phone, "Background running", stay. Google Play may refuse the permission.
- **Settings have fixed types** (2 December 2026, S1): yes/no settings are the words `"yes"` and `"no"`, numbers
  are JSON numbers; the table is in `custom_hr/API.md`, held to the code by a test.
- **Dates read 22-Dec-26** (owner and MD, 22 December 2026; P363): day, three-letter month, two-digit year, or
  "22-Dec" where the year is this one. The admin can choose another of the five forms in Phone App Settings
  (`date_format`). The month names are fixed English ones, whatever the phone's language.
- **Every date is picked the same way** (owner, 20 December 2026; P314): one tap on "Today", "Tomorrow" and the like, or
  "Pick a day", which opens a month calendar; for several days, tap the first and then the last. The chosen day always
  stands with its weekday. A day that cannot be picked is struck through with a lock, and a line says why.
- **Offline and on a lost phone** (owner, 23 to 29 November 2026): an offline entry goes to the approvers and nothing
  is kept longer than a day; deciding waits for a connection; payslips and leave are never kept on the phone, and are
  not shown in screenshots or the app switcher; attachments open inside the app, and "Save to phone" is a setting,
  off by default, that only the admin switches on. An open Chat or Mail page is hidden when the offline limit ends, also
  when it ends just while the page asks for it (owner, 23 December 2026); in Mail, once a reading under way has ended. When the app comes back to the front, both
  look at the limit again at once (owner, 24 December 2026). Hidden, they open again by themselves when the signal is back:
  the open, unlocked app asks the server for the start answer when the signal returns, at half of the limit, and past it at
  the automatic recovery (about 5, 15 and 60 seconds, then every 5 minutes); before the limit by itself at most once in
  5 minutes. From half of the limit on, with the network up and no answer, it asks every 5 minutes while it is in front.
  These questions are no use of the app: on the phone only an opening renews the days a key
  may stay unused; the server counts them as a request of the open app (owner and the MD, 24 December 2026). An answer
  that finds those days passed signs the person out as at an unlock, also while the app is open (review of #548).
- **The approvals Inbox** (owner, 23 November 2026): longest waiting first, amber after 1 day and red after 2.
- **No Allow/Deny screen for our own app** (owner, 21 November 2026, on the test client; made by code with no consent
  page wherever the app is live, 30 November 2026).
- **Computer sign-in by QR** (owner, 26 November 2026; P82, not built): through our own app on every phone, keeping
  the Bluetooth check, over the public relay the standard names (Google's); an unused phone key is removed after the
  days the admin sets per group (default 7). The independent security review by a second model (Codex) comes before
  any real sign-in and is the first step of building it. Adding a fingerprint destroys the app's key; removing one
  does not (the correction of 26 November 2026: the record first said "adding or removing").
- **The approvals in the app** (owner, 28 November 2026): Approve and Reject, the workflow's own actions for other
  ERPNext approvals; delegation is a work item of its own (P110); proof that a fingerprint was used, for every
  decision, waits for P82.
  When the server names several amounts for a document, all of them stand above Approve with the server's own labels
  (30 December 2026, P118). An amount that cannot be read, or an expense claim without its granted amount: no Approve,
  the page says why, and Reject stays. The business system sends it for an Expense Claim
  (`facts` in `custom_hr/API.md`).
- **Faces on the phone** only on an attested company phone, only the person's own sites' faces, sealed to its key
  (owner, 1 December 2026; P135, P159).

- **Crash reports go only to our own server, with nothing personal kept** (owner and management, 1 December 2026;
  P150): only the listed fields, the stack trace's code lines (messages cut), times rounded to the hour, the sender
  not stored; signed-in app users only; alerts to the admin inbox for a new kind of crash and for rising crashes.
  Settings on App Crash Settings (`docs/sop/phone-app-settings.md` step 5).
- **Cockpit's figures are ERPNext's own Number Cards, read as the person** (owner, 1 December 2026, S7): our call only
  lists which cards a role sees (Cockpit Settings); a Custom card calls only a method the admin listed.
  With each card the server also says what its list is (27 December 2026): a row opens the whole document only where that
  document type is decided as an approval, else the rows are plain text; Draft, Submitted or Cancelled stands only where
  documents can be submitted; a row is named by its title when the person may read that field (its number then stands below it), else by its number, and
  where the number is only a random code by the figure's name with the day and time.
- **The phone's stored copy carries no amounts** (owner, 1 December 2026; P141): of Cockpit's figures the app keeps, for
  reading without a connection, only the counts (the card's function is Count). A sum, an average or any function the
  app does not know is read live only; without a connection its row says "Not read" and "No connection. This is read
  live from the company system and is not kept on this phone." Figures an older app had kept are removed at the first
  reading after the update is opened and unlocked; every other kept copy and all unsent work stay (`core`
  `OfflineCopies` OC13, `app` `KeptCopies`).
- **Leave from the phone, own requests only** (P145, P237; S-A on #225, 13 December 2026): the person asks for leave,
  reads their own requests and withdraws one still Open, on Frappe HR's own Leave Application as themselves; the
  employee is always their own, a resend never makes two (`request_id`), a request made without signal goes later
  (late save); an approved leave is cancelled by the leave approver or HR. Own check-ins are read by month and the
  team sheet in pages of 500, so nothing needs the web because of a size limit.

- **The home in one answer** (P297, 19 December 2026): on opening, and when the server says its home changed, the
  app asks `app_home` once instead of Cockpit's cards, each count, the Inbox and the bell separately. Every part
  comes from the call the app used before, run as the person, so the business system's permissions decide as
  before; only a count carries a figure there (any other card, an amount, the app reads itself). The Inbox and the
  bell are kept per person in the system's own cache for at most 60 seconds and dropped at once when they change:
  a decision waiting or closed (the notification service), a bell notice, notices marked read in the app. A decision
  also drops the requester's: the document's maker and, when it has an employee (leave entered by HR), that
  employee's user. Cockpit's counts are kept 10 seconds and not dropped by changes, so a morning of check-ins does
  not recompute everyone's home; they are at most 10 seconds old. The app sends the versions it holds and gets back
  only the parts that changed. When a person's home is dropped, their phone gets a data message `home_changed` that
  carries nothing else, at normal priority (it shows nothing), at most one every 10 seconds; a change inside that
  window gets one more message at the next minute's run, so the last change always reaches the phone. Notices
  marked read on the Desk (the business system's own bell) are at most 60 seconds old in the app.
- **An answer counts for the call it belongs to** (P410, 28 December 2026): the app acts on it for the person, the
  sign-in and the kept work the call began with. "Not signed in" (a 401 or a redirect) holds only the document it is about
  until the outbox's next run (the developer's proposal with P410); after a second one in the same run only the person's own check-ins and check-outs and saves
  made online are still tried, each document once.
- **The sign-out names the unsent work it erases, and damaged work is said or asked about** (owner, 23 December 2026;
  P370): the question before the sign-out names what waits: the outbox, how many chat messages, a kept site
  walk, signed fences drawn on the map, a leave request kept as a draft, site entry and exit times, number-check
  messages, and team marks and drawn fences refused for good, also what cannot be read (past the offline hours only how
  many). While the outbox cannot be read, a line says
  so on every screen; it is left as it is. The same line shows while a site entry or exit time cannot be read; the others
  are sent. A walk, a leave request or the receiver's messages that cannot be read stay until the person
  removes them after a question, or until this phone is no longer a receiver (the messages) or is signed out. One team
  result that cannot be read never takes the others with it, and is said until OK. After "account disabled" or "no
  access" a kept site walk, signed fences drawn on the map, a leave request kept as a draft and work that cannot be read
  are erased too, at the next unlock if the app is locked; the person is told how many things went, with the site times and unsent chat messages, or,
  when a part is not known, only that work was erased. Let in again before they read it, they read it once inside the app.
  The question reads what waits first ("Loading…", at most 5 seconds); "Sign out" can be tapped after that. Chat messages are named by how many, also when Chat was not opened since the app
  started (chat keeps that number on the phone, never a word); only when the number is missing or cannot be read, for
  example before Chat was opened once after this update, the question says they could not be counted. A locked app is never taken for damaged work.
- **The admin's start page** (MD, 22 December 2026; P338): "All admin jobs" under More, for the admin only, says what
  waits for this admin and leads to every admin job; it decides nothing and keeps nothing on the phone. "Needs you"
  counts access requests this admin must approve now (owner, 22 December 2026; the others stay on their page), site zones (from the Inbox's waiting list), attendance problems not done yet that this admin
  may answer, and phones with the face part removed, each with the call its screen already made, so the business
  system's permissions decide as before. A list that was cut says "or more"; one that could not be read says so, never
  0. A setting is changed on its own page: the new value beside the one now, a reason, one fingerprint, then what the
  system stored. The owner's settings open read only for everyone else. Jobs the app does not have yet say "Not in the
  app yet" (`core` `AdminConsole`, `app` `AdminConsoleScreen.kt`).
- **The locked phone** (MD, 18 December 2026): with its send-only token the background check may read only how many
  decisions wait and each one's mark (`waiting` answers `{count, items: [{mark}]}` then); `app_home` needs the open
  app.

### Test reports from the phone (P331)

For the first 3 months the release app sends the app team a report of its own state after a problem or when asked
(the owner, #225, 21 December 2026, 10:30Z; the MD: "what sir told follow that").

- **What a report holds:** the app's own log (logcat of its own process only, from this person's start; info, warning
  and error lines: the release drops only debug and verbose lines), the phone's record of how the app's runs ended
  (Android 11 and later: reason, status, time, memory; descriptions cleaned), the current screen drawn from the app's
  own views (no screen recording, no permission prompt; FLAG_SECURE is unchanged), the screen's code name, the app
  and Android versions and the phone model. Field names: `custom_hr/API.md` (`upload_test_report`).
- **Blanked in the picture, always:** fields that work as keys: passwords, invitation links and the QR reader, one-time
  codes (`Modifier.keyField()`). Faces, bank screens, mail and chat are not blanked.
- **Cleaned in the log before keeping:** tokens, cookies, `Authorization` values, key:secret pairs, push tokens,
  sign-in codes, invitation links, message texts, mail addresses and phone numbers become `[removed]`.
- **Sizes:** at most 2 MB a report (log at most 1.5 MB, newest lines kept; picture at most 0.5 MB as base64); at most
  5 reports kept, sealed with the app's own key, deleted unsent after 14 days
  (looked at before each sending and whenever the app's process starts, also with nobody signed in).
- **When it sends:** after a crash or freeze, at the next start; and when the server sends a data message whose only
  field is `kind: test_report` (at most one report per 10 minutes; nothing while nobody is signed in). It sends under
  the sign-in it was made in only; after a 5xx it waits an hour, after a 429 or no answer 15 minutes.
- **By itself at an error, in test versions only** (P388; the owner and the MD, 24 December 2026): when a red error sentence
  is in view, the app takes the same report as when asked, with its picture, under the same consent. At most one in 10
  minutes and the same sentence not twice in an hour. A request has its own 10 minutes. The server keeps and counts such a
  report apart (kind `error`), and it neither pushes another one out nor makes one wait, there or on the phone. The picture is drawn
  from the app's own views, as for a request: faces and mail ARE in it, only the key fields are blacked out. It goes
  without a picture where pay, bank details or a document's amounts show or may show (payslips, pay, approvals, whole
  documents, card lists, sums on Cockpit, amounts in Inbox, opened files; the mark `NoErrorPicture`), where the page is not
  known, and when the page with the error was left before the drawing. An open mail, a chat room, a task's notes and the
  rows "For my information" are in the picture (open, for the owner). A request has its picture there too. When the two
  limits cannot be kept on the phone, nothing is sent.
  The sentence is only in the picture; the phone keeps a keyed hash of it for that hour. A red state (a rejected leave,
  alerts blocked) sends none.
- **At sign-out: one try, then deleted** (the owner, 22 December 2026: "at sign-out the phone first tries to send the
  unsent reports, then deletes whatever is left, along with their mark file and name key."; the MD the same day: "ok").
  The try uses the session that is ending and takes at most 5 seconds in all ("Signing you out…" is on the screen);
  without waiting reports there is no wait. No signal, a busy server (also one whose `Retry-After` still runs: nothing
  is sent before it ends) or a failed send only means the reports are deleted unsent; the person is told nothing about
  it. Until then (the MD, 21 December 2026, 18:22 IST: "i said no for this") a sign-out kept them.
- **What waits is not sent any more:** from the tap on "Sign out" the app's own connection sends only the phone reports
  (and the start call, which carries no work): no waiting save, approval, team mark, receiver's message or face download,
  also not the second call of one item, nor a call that still waits for its turn (P333). The background job sends no save and no site entry or exit, the 15-minute check of
  what waits (P321) neither asks nor rings, and the reports
  no longer carry the waiting check-in that every other call has in a header. Chat is closed too; its library stops in the
  background, so a message may still go in the first moments. Otherwise only a call already on its way ends. The person was told that this work is
  erased; the question before the sign-out names unsent chat messages by how many (P370). If the wipe failed and the same person
  signs in again, that sign-in finishes the wipe first or does not start (P323), so their new work is neither held back nor erased later.
- **The app closed during the try** (swiped away, the phone switched off): the sign-out was marked on the phone first, so
  the next start of the app wipes everything before any screen, job or alert, and sends nothing. The server was not told
  then, so it still holds what the phone has erased: the access token ends within an hour, the sign-in at its longest age
  (30 days as set by default), the send-only token and the mail sign-in until each ends by itself, and this phone's
  alert address stays with the person until someone signs in on the phone; the phone's own copies are erased, and
  a phone without its key shows no alert. If that wipe itself fails, the app starts and says "Sign-out is not finished. Close
  and open the app to finish it.", an unlock signs nobody in, and the next start or sign-in tries the wipe again (P323). An administrator can end the sign-in sooner. A phone too full to take the mark
  makes no try: it wipes at once and tells the server as usual.
- **One state for every screen:** while "Signing you out…" runs, Back does nothing, and an app screen opened again shows
  the same and neither reads nor asks for the fingerprint lock.
- **Deleted without a try**, because no session of that person can be used: another person signing in on the phone, a
  sign-in the server or the phone ended (signed out elsewhere, unused too long), and a sign-out while the app is locked
  or shows a page in place of its screens (it could not start, for example past the offline hours, or needs an update).
- **Wiped** (with the mark and the name key) at a key erase (5 wrong tries, a new fingerprint), a deactivation
  (`account_disabled`, `no_access`, the server's ending codes) and the server's order to remove face work.
  A face withdrawal by role (a role without face work at a start, the attendance part's withdrawal) is not a wipe
  order: it keeps the reports.
- **Android 10 and older:** no exit record, so no crash report; a requested report has the log from the last start.
- **The notice:** each person reads once, right after the sign-in and before the app's screens, what is sent, what is
  blacked out, what can be in the pictures and whom to ask, and taps OK (the owner, 22 December 2026). Since 23
  December 2026 it also says "Once a day it also sends how fast the app worked: which parts of the app you used, when, how
  long they took, how much data they used and if they failed. Your phone's model and the kind and strength of its network
  go with it. It is kept under your account. No names of other people, no places and no amounts of money are in it."
  (P336; the owner and the MD, 23 December 2026), so who tapped OK on the text before
  sees it once more; until that new OK their phone reports go on as they read, and no speed is recorded. It is shown
  wherever reports are switched on, test build or not; only the title differs. After a sign-out it is shown again at the
  next sign-in. **Read first, then send:** until the OK no phone report is taken, drawn or sent, also not when the server
  asks (the older crash report, P150, is separate and still goes); the OK then sends what is kept. So a crash before a person's very first OK may go unreported. Whom to ask is the private build value `erpReportsContact` (`mobile-native/README.md`, "Configuration").
- **The visible line:** More shows "Reporting on: after a problem, or when asked, this app sends its own log and
  screen to the app team. Never other apps." For a person whose speed is recorded (P336, below) it says
  "... to the app team, and once a day how fast it worked. Never other apps."
- **In the code:** `PhoneReports.kt` (the log part), `ScreenCapture.kt` and `KeyFields.kt` (the screen part, removed
  on its own after the first 3 months), `proguard-rules.pro` (the info lines kept).

### How fast the app works (P336, step 1)

While the owner's setting `speed_record` is yes for the person (Phone App Settings; the phone learns it at a start), the
app records its own speed and sends it once a day (the owner and the MD, 22 December 2026).

- **What a record holds:** for each server call its name, request ID, start, the times until its turn came, it was connected, sent,
  answered and done, bytes up and down, the status or how it ended, the kind of network and whether the app was open; for
  each item that left the offline send queue how long it waited and how it ended. Times, sizes, counts and fixed words
  only: never a value, a name, an amount, a place or a network's name. Fields: `phone_app/README.md`, "Speed records".
- **Whose:** only after the person tapped OK on the reports' notice that names it (its text since 23 December 2026; an OK
  on the one before allows none, `Account.speedAllowed`). From that OK on it is on while `speed_record` is yes for the
  person, which is its default; nothing else switches it on. Nothing from before that is recorded: a call on its way
  then, or a queue item tapped earlier, gives no record. With the setting on no at the OK and yes later, the recording
  begins at the phone's next start without a new notice. Another person signing
  in deletes it unsent, and a sign-out or a wipe takes it with the reports. From the tap on "Sign out" on nothing more is
  recorded or sent.
- **Kept:** the records sealed with the reports' key, at most 1 MB; older than 7 days they are never sent and are deleted
  when the app next starts or writes; the oldest go first, and the next batch says how many. A small file beside them is
  not sealed: a keyed hash of the person, a day, a count and when the recording began.
- **Sent:** at a start, after the reports, the first time on the day after recording began and then once a day, by the
  reports' own rules (a batch without an answer waits and goes again unchanged).
- **Never in the way:** a call only hands its record over; a full queue or a fault of the recording loses records, never
  a call. No timer, no wake-up, no new permission.
- **In the code:** `Speed.kt`, core `SpeedRecord.kt`; the marks are set in `HttpTransport.kt`, the waits in
  `OutboxStore.kt` and `SendJob.kt`. A team mark the background job sent has two records: the job's sending and the open
  app's reading of the answer.

## 5. In the code

- **Server:** `custom_hr/api.py` (`bootstrap`), `custom_hr/contract.py` (the fingerprint, tested by
  `tests/test_mobile_contract.py`), `custom_hr/handshake.py` (version and clock), `custom_hr/request_log.py`
  (`once`, `request_status`), `custom_hr/face_phone.py` (attestation, the face part), `portal/native_app.py` and
  `portal/mobile.py` (the OAuth client, the app link, the token gate), `mobile_push/` (alerts), `phone_app/home.py`
  (`app_home`, tested by `tests/test_app_home.py`).
- **Calls the app makes:** `bootstrap`, `request_status`, the field attendance calls, `face_phone_challenge`,
  `face_phone_register`, `face_phone_status`, `face_download`, `face_sync`, `face_reregistration_request`,
  `face_standing`, `face_addon_manifest`, `face_addon_file`, `own_face` (P349), `leave_apply`, `leave_cancel`, `my_leave`, the team tasks
  and Inbox calls, the notification and push calls. Answers and codes: `custom_hr/API.md`.
- **Codes the app handles:** `no_access` (403), `account_disabled` (401, a disabled user, in the body and in the header `X-Unformat-Code`; the app wipes the faces it holds only on this code, never on a 401 without it), `sign_in_expired` (401), `refresh_reused` (401, P216: an old renewal token was used again after its newer pair; the sign-in was ended for safety, the person signs in again), `refresh_raced` (401, P216: another renewal of the same token won; ignored when the app's other request holds the new pair), `client_revoked` (401, P216: the app may not sign in now; nothing was ended, the app tries again later), `in_progress` (409), `request_id_used`,
  `limit_reached` (429), `phone_not_registered`, `phone_not_attested`, `phone_revoked`, `phone_key_unsupported`,
  `face_part_not_granted`, `attestation_list_stale`, `challenge_expired`, `phone_sync_too_old`, `offline_too_old`,
  `clock_invalid`, `mock_location`, and the attendance codes in [field attendance](field-attendance.md).
- **Release signing (P228):** `tools/sign_app_release.sh` (refuses: a file whose SHA-256 is not the build's, a
  commit not on `main`, a `-test` version, a key item without exactly one key store, a result without exactly one
  signer or without a v2 or v3 signature); tested by `tests/test_sign_app_release.py`. The unsigned build: the private
  repository's workflow "App release build (P228)".
- **Settings:**

| Where | Setting | Default | Range |
|:--|:--|:--|:--|
| Site setting | `mobile_minimum_app_version` | none (`0.0.0`) | `number.number.number` |
| Native Sign-in Settings (owner) | maximum age of a native sign-in | 30 days | 1 to 90 |
| Field Face Settings (owner) | `days_without_sync_stop`, `days_without_contact_wipe`, `attestation_list_max_days` | 2, 7, 3 | 1 to 3, 1 to 30, 1 to 14 |
| Phone App Settings (admin) | `date_format` | `dd-MMM-yy` | `dd-MMM-yy`, `d MMM yyyy`, `dd-MM-yyyy`, `dd/MM/yyyy`, `yyyy-MM-dd` |
| The app (`core` `AppSettings`), until `bootstrap.settings` (P141) | lock minutes away, misses, hours offline | 3, 5, 12 | 1 to 30, 3 to 10, 1 to 24 |

### Every setting (P376)

Default and range as the code applies them; "(owner)": only the owner changes it. `tests/test_phone_app_guide.py` stops a pull request
when a row is missing or differs from the code. What a setting does: its label on the settings page, and the rules above.

<!-- settings:start -->
| Setting | Page | Default | Range |
|:--|:--|:--|:--|
| `retention_days` | App Crash Settings | 30 | 7 to 180 |
| `max_report_kb` | App Crash Settings | 64 | 8 to 256 |
| `reports_per_person_hour` | App Crash Settings | 20 | 1 to 120 |
| `rising_per_hour` | App Crash Settings | 20 | 5 to 1000 |
| `new_kind_alerts_per_hour` | App Crash Settings | 5 | 1 to 50 |
| `match_line` | Field Face Settings (owner) | 0.45 | 0.38 to 0.7 |
| `match_margin` | Field Face Settings (owner) | 0.05 | 0.02 to 0.2 |
| `resembles_floor` | Field Face Settings (owner) | 0.3 | 0.2 to 0.4 |
| `reregistration_attempts` | Field Face Settings | 3 | 2 to 10 |
| `reregistration_days` | Field Face Settings | 7 | 1 to 30 |
| `reregistration_min_hours` | Field Face Settings | 1 | 0 to 48 |
| `attempt_window_minutes` | Field Face Settings | 10 | 1 to 120 |
| `picks_before_block` | Field Face Settings | 5 | 1 to 20 |
| `failed_checks_mark_by_hand` | Field Face Settings | 5 | 1 to 5 |
| `hand_marks_before_reregistration` | Field Face Settings | 3 | 3 to 5 |
| `face_count_window_days` | Field Face Settings (owner) | 7 | 7 to 30 |
| `hand_mark_review_percent` | Field Face Settings | 10 | 5 to 15 |
| `days_without_sync_stop` | Field Face Settings (owner) | 2 | 1 to 3 |
| `days_without_contact_wipe` | Field Face Settings (owner) | 7 | 1 to 30 |
| `attestation_list_max_days` | Field Face Settings (owner) | 3 | 1 to 14 |
| `adaptive_templates` | Field Face Settings (owner) | 3 | 0 to 10 |
| `identify_per_hour` | Field Face Settings | 120 | 10 to 600 |
| `capture_per_hour` | Field Face Settings | 120 | 10 to 600 |
| `enrol_per_hour` | Field Face Settings | 40 | 5 to 200 |
| `queue_photo_per_hour` | Field Face Settings | 120 | 10 to 600 |
| `request_keep_days` | Field Face Settings | 90 | 90 to 365 |
| `recheck_tries` | Field Face Settings | 3 | 1 to 5 |
| `recheck_stale_minutes` | Field Face Settings | 5 | 2 to 30 |
| `report_close_margin` | Field Face Settings (owner) | 0.05 | 0.01 to 0.2 |
| `max_sign_in_days` | Native Sign-in Settings | 30 | 1 to 90 |
| `trace_keep_days` | Native Sign-in Settings | 14 | 1 to 30 |
| `mail_read_every_seconds` | Notification Service Settings | 30 | 10 to 600 |
| `mail_sound_every_seconds` | Notification Service Settings | 60 | 0 to 900 |
| `mail_max_age_seconds` | Notification Service Settings | 360 | 60 to 3600 |
| `mail_owners_seconds` | Notification Service Settings | 600 | 60 to 3600 |
| `mail_group_max_members` | Notification Service Settings | 50 | 2 to 500 |
| `reminder_hours` | Notification Service Settings | 4 | 1 to 24 |
| `notice_mail_after_hours` | Notification Service Settings | 4 | 1 to 48 |
| `notice_mail_within_days` | Notification Service Settings | 2 | 1 to 14 |
| `keep_days` | Notification Service Settings | 90 | 30 to 3650 |
| `modules` | Phone App Settings | cockpit, tasks, inbox, chat, mail, hr | cockpit, tasks, inbox, chat, mail, hr, drive |
| `lock_away_minutes` | Phone App Settings (owner) | 3 | 1 to 30 |
| `lock_misses` | Phone App Settings (owner) | 5 | 3 to 10 |
| `offline_lock_hours` | Phone App Settings (owner) | 12 | 1 to 24 |
| `remind_hours` | Phone App Settings | 2 | 1 to 24 |
| `language` | Phone App Settings | en | en |
| `attendance_unapproved_shown_as` | Phone App Settings | waiting | waiting, present |
| `own_request_fingerprint` | Phone App Settings | no | yes or no |
| `leave_apply` | Phone App Settings | yes | yes or no |
| `payslips` | Phone App Settings | yes | yes or no |
| `tasks_small_step_fingerprint` | Phone App Settings | no | yes or no |
| `tasks_count` | Phone App Settings | overdue, today, to_confirm | overdue, today, to_confirm |
| `tasks_soon_days` | Phone App Settings | 7 | 1 to 30 |
| `chat_one_to_one` | Phone App Settings | no | yes or no |
| `chat_announcement_posters` | Phone App Settings | HR User | roles that exist |
| `chat_pin_announcements` | Phone App Settings | yes | yes or no |
| `chat_pinned_rooms` | Phone App Settings | none | room addresses |
| `chat_own_site_first` | Phone App Settings | yes | yes or no |
| `chat_archive_hours` | Phone App Settings | 72 | 1 to 720 |
| `chat_keep_days` | Phone App Settings | 7 | 1 to 30 |
| `chat_make_task` | Phone App Settings | managers | nobody, managers |
| `chat_calls_outside` | Phone App Settings | no | yes or no |
| `mail_save_attachments` | Phone App Settings | no | yes or no |
| `mail_company_domains` | Phone App Settings | none | domain names |
| `auto_check_out_hours` | Phone App Settings | 12 | 1 to 24 |
| `location_max_age_minutes` | Phone App Settings | 5 | 1 to 30 |
| `late_save_max_days` | Phone App Settings | 5 | 1 to 30 |
| `face_approve_on_phone` | Phone App Settings | no | yes or no |
| `exception_record_day_on_phone` | Phone App Settings (owner) | no | yes or no |
| `leave_allocation_second_approver_days` | Phone App Settings (owner) | 0 | 0 to 366 |
| `hr_link_trusted_users` | Phone App Settings (owner) | none | user accounts |
| `hr_link_stamp_since` | Phone App Settings (owner) | none | a date and time, YYYY-MM-DD HH:MM:SS |
| `hr_attendance_on_phone` | Phone App Settings (owner) | no | yes or no |
| `attendance_closing` | Phone App Settings | yes | yes or no |
| `attendance_closing_hours` | Phone App Settings | 2 | 0 to 12 |
| `attendance_closing_from_hour` | Phone App Settings | 9 | 5 to 11 |
| `attendance_closing_head_hour` | Phone App Settings | 12 | 12 to 23 |
| `attendance_closing_on_phone` | Phone App Settings (owner) | no | yes or no |
| `attendance_closing_hr_until` | Phone App Settings | payroll | payroll, limit |
| `day_closing` | Phone App Settings | yes | yes or no |
| `closing_next_working_day` | Phone App Settings | no | yes or no |
| `fence_times` | Phone App Settings (owner) | no | yes or no |
| `fence_shift_margin_minutes` | Phone App Settings | 30 | 0 to 180 |
| `fence_keep_days` | Phone App Settings | 45 | 1 to 90 |
| `own_face_hint` | Phone App Settings (owner) | no | yes or no |
| `send_wake_after_minutes` | Phone App Settings | 30 | 15 to 240 |
| `photo_max_side_px` | Phone App Settings (owner) | 1280 | 640 to 1920 |
| `key_unused_days` | Phone App Settings (owner) | 7 | 1 to 90 |
| `trace_visible_to` | Phone App Settings | admin | admin, all |
| `date_format` | Phone App Settings | dd-MMM-yy | dd-MMM-yy, d MMM yyyy, dd-MM-yyyy, dd/MM/yyyy, yyyy-MM-dd |
| `time_format` | Phone App Settings | 24h | 24h, 12h |
| `latest_app_version` | Phone App Settings | none | up to 40 letters, digits, . + - |
| `latest_app_sha256` | Phone App Settings (owner) | none | 64 hexadecimal characters |
| `app_download_per_hour` | Phone App Settings | 300 | 30 to 3000 |
| `check_in_grace_minutes` | Phone App Settings | 60 | 15 to 240 |
| `presence_day_start_hour` | Phone App Settings | 9 | 0 to 23 |
| `check_in_cue_seconds` | Phone App Settings (owner) | 30 | 10 to 120 |
| `check_in_offline_allowed` | Phone App Settings (owner) | yes | yes or no |
| `same_network_rule` | Phone App Settings | no | yes or no |
| `same_network_check_minutes` | Phone App Settings | 15 | 15 to 30 |
| `second_device_idle_minutes` | Phone App Settings (owner) | 30 | 15 to 60 |
| `second_device_max_hours` | Phone App Settings (owner) | 4 | 1 to 4 |
| `phone_request_keep_hours` | Phone App Settings | 24 | 1 to 72 |
| `apple_pay_limit` | Phone App Settings | 25000 | 0 to 1000000 |
| `apple_signin_approvals` | Phone App Settings (owner) | yes | yes or no |
| `decision_signature` | Phone App Settings (owner) | yes | yes or no |
| `decision_signature_seconds` | Phone App Settings (owner) | 120 | 30 to 600 |
| `decision_resend_hours` | Phone App Settings (owner) | 24 | 1 to 72 |
| `decision_resend_hours_attendance` | Phone App Settings (owner) | 24 | 0 to 24 |
| `decision_resend_hours_team_marks` | Phone App Settings (owner) | 24 | 0 to 24 |
| `decision_resend_hours_leave` | Phone App Settings (owner) | 24 | 0 to 24 |
| `decision_resend_hours_tasks` | Phone App Settings (owner) | 24 | 0 to 24 |
| `decision_resend_hours_machinery_hours` | Phone App Settings (owner) | 24 | 0 to 24 |
| `decision_resend_hours_petty_cash` | Phone App Settings (owner) | 4 | 0 to 24 |
| `decision_resend_hours_purchases` | Phone App Settings (owner) | 4 | 0 to 24 |
| `decision_resend_hours_expenses` | Phone App Settings (owner) | 4 | 0 to 24 |
| `decision_resend_hours_store_issues` | Phone App Settings (owner) | 4 | 0 to 24 |
| `decision_resend_hours_payments` | Phone App Settings (owner) | 0 | 0 to 4 |
| `pay_resend_after_rollback` | Phone App Settings (owner) | no | yes or no |
| `decision_web_view_unsigned` | Phone App Settings (owner) | no | yes or no |
| `send_key_idle_days` | Phone App Settings (owner) | 3 | 1 to 30 |
| `late_signature_kinds` | Phone App Settings (owner) | correction, check_out, tasks | correction, check_out, tasks |
| `thinclient_waiting_minutes` | Phone App Settings | 30 | 5 to 120 |
| `thinclient_tpm_self_approve` | Phone App Settings (owner) | yes | yes or no |
| `thinclient_tpm_renew` | Phone App Settings (owner) | yes | yes or no |
| `thinclient_ticket_proof` | Phone App Settings (owner) | off | off, watch, on |
| `thinclient_key_days` | Phone App Settings (owner) | 7 | 1 to 30 |
| `browser_signin_block` | Phone App Settings (owner) | no | yes or no |
| `browser_apple_phone` | Phone App Settings (owner) | yes | yes or no |
| `browser_apple_mac` | Phone App Settings (owner) | yes | yes or no |
| `computer_sign_in` | Phone App Settings (owner) | no | yes or no |
| `computer_unlock` | Phone App Settings (owner) | no | yes or no |
| `computer_sign_in_wait_seconds` | Phone App Settings (owner) | 30 | 10 to 45 |
| `computer_sign_in_finish_seconds` | Phone App Settings (owner) | 30 | 10 to 60 |
| `computer_sign_in_starts` | Phone App Settings (owner) | 5 | 2 to 20 |
| `computer_sign_in_forgive_minutes` | Phone App Settings (owner) | 2 | 1 to 5 |
| `computer_sign_in_wrong_pc` | Phone App Settings (owner) | 4 | 2 to 20 |
| `computer_sign_in_wrong_person` | Phone App Settings (owner) | 2 | 1 to 10 |
| `computer_sign_in_answer_seconds` | Phone App Settings (owner) | 20 | 10 to 30 |
| `computer_sign_in_silent_seconds` | Phone App Settings (owner) | 5 | 3 to 10 |
| `computer_sign_in_signal` | Phone App Settings (owner) | -75 | -90 to -50 |
| `computer_sign_in_keep_days` | Phone App Settings (owner) | 90 | 30 to 365 |
| `outside_days` | Phone App Settings (owner) | 30 | 1 to 90 |
| `outside_days_most` | Phone App Settings (owner) | 90 | 1 to 90 |
| `outside_session_hours` | Phone App Settings (owner) | 8 | 1 to 8 |
| `outside_idle_minutes` | Phone App Settings (owner) | 15 | 5 to 60 |
| `outside_report_rows` | Phone App Settings (owner) | 1000 | 50 to 5000 |
| `screen_copies_blocked` | Phone App Settings (owner) | yes | yes or no |
| `phone_key_only` | Phone App Settings (owner) | no | yes or no |
| `signin_person_check` | Phone App Settings (owner) | on | off, watch, on |
| `areas_by_top_person` | Phone App Settings (owner) | no | yes or no |
| `mailbox_approval` | Phone App Settings (owner) | watch | off, watch, on |
| `mailbox_emergency_hours` | Phone App Settings (owner) | 24 | 1 to 72 |
| `mailbox_left_days` | Phone App Settings (owner) | 90 | 14 to 365 |
| `mailbox_opened_message` | Phone App Settings | at_once | at_once, over |
| `mailbox_hold_days` | Phone App Settings (owner) | 14 | 1 to 90 |
| `api_key_accounts` | Phone App Settings (owner) | none | user accounts |
| `boundary_corner_points` | Phone App Settings | yes | yes or no |
| `boundary_corner_offset_max_m` | Phone App Settings | 50 | 5 to 100 |
| `boundary_corner_offset_manual_max_m` | Phone App Settings | 15 | 5 to 30 |
| `boundary_corner_min_stood` | Phone App Settings | 3 | 3 to 20 |
| `drawn_max_area_m2` | Phone App Settings | 200000 | 10000 to 500000000 |
| `phone_admin_roles` | Phone App Settings (owner) | Employee, Field Supervisor, Field Attendance Approver, Field Attendance Verifier, HR User | roles that exist |
| `face_report_roles` | Phone App Settings (owner) | HR Manager | HR Manager |
| `signout_on_unauthorized_client` | Phone App Settings | no | yes or no |
| `private_network` | Phone App Settings (owner) | no | yes or no |
| `private_network_roles` | Phone App Settings | none | roles that exist |
| `private_network_key_minutes` | Phone App Settings (owner) | 10 | 1 to 60 |
| `private_network_joins_per_day` | Phone App Settings | 6 | 1 to 48 |
| `test_reports_per_hour` | Phone App Settings | 6 | 1 to 60 |
| `test_reports_per_day` | Phone App Settings | 20 | 1 to 100 |
| `test_reports_kept_per_phone` | Phone App Settings | 5 | 1 to 10 |
| `test_report_store_mb` | Phone App Settings | 1024 | 100 to 4096 |
| `phone_report_screens` | Phone App Settings (owner) | yes | yes or no |
| `speed_record` | Phone App Settings (owner) | yes | yes or no |
| `speed_record_people_off` | Phone App Settings (owner) | none | user accounts |
| `support_help_minutes` | Phone App Settings (owner) | 60 | 5 to 60 |
| `support_help_answer_seconds` | Phone App Settings (owner) | 30 | 10 to 120 |
| `support_help_wait_minutes` | Phone App Settings (owner) | 10 | 1 to 60 |
| `support_help_admin_minutes` | Phone App Settings (owner) | 10 | 1 to 60 |
| `support_help_keep_days` | Phone App Settings (owner) | 365 | 30 to 3650 |
| `computer_change_minutes` | Phone App Settings (owner) | 5 | 2 to 10 |
| `computer_change_keep_days` | Phone App Settings | 30 | 7 to 90 |
| `personal_case_minutes` | Phone App Settings (owner) | 60 | 5 to 60 |
| `personal_window_days` | Phone App Settings (owner) | 7 | 1 to 14 |
| `personal_window_most_days` | Phone App Settings (owner) | 14 | 1 to 14 |
| `full_rights_minutes` | Phone App Settings (owner) | 30 | 10 to 60 |
| `windows_update_alert_days` | Phone App Settings | 7 | 3 to 30 |
| `update_approval_remind_days` | Phone App Settings | 15 | 7 to 30 |
| `problem_remind_minutes` | Phone App Settings | 60 | 10 to 1440 |
| `fault_keep_days` | Phone App Settings | 30 | 7 to 90 |
| `fault_serious_pcs` | Phone App Settings | 3 | 2 to 50 |
| `fault_serious_times` | Phone App Settings | 3 | 2 to 50 |
| `unsaved_form_days` | Phone App Settings | 7 | 1 to 30 |
| `unsaved_form_person_mb` | Phone App Settings | 10 | 1 to 100 |
| `error_reports_per_hour` | Phone App Settings | 6 | 1 to 60 |
| `error_reports_per_day` | Phone App Settings | 20 | 1 to 200 |
| `error_report_parts_days` | Phone App Settings | 14 | 1 to 30 |
| `error_report_store_mb` | Phone App Settings | 1024 | 128 to 10240 |
| `windows_client_name` | Phone App Settings | ERP Desktop | up to 60 characters |
| `request_expiry_hours` | Phone Sign Up Settings | 72 | 1 to 336 |
| `invitation_valid_hours` | Phone Sign Up Settings (owner) | 24 | 1 to 24 |
| `requests_per_address_hour` | Phone Sign Up Settings | 20 | 5 to 200 |
| `requests_per_install_day` | Phone Sign Up Settings | 5 | 1 to 20 |
| `requests_per_person_day` | Phone Sign Up Settings | 3 | 1 to 10 |
| `status_per_install_hour` | Phone Sign Up Settings | 360 | 60 to 3600 |
| `check_code_tries` | Phone Sign Up Settings (owner) | 5 | 3 to 10 |
| `rekey_match_percent` | Phone Sign Up Settings (owner) | 55 | 50 to 95 |
| `rekey_turn_percent` | Phone Sign Up Settings (owner) | 15 | 8 to 40 |
| `rekey_cue_seconds` | Phone Sign Up Settings | 120 | 30 to 600 |
| `rekey_face_tries_day` | Phone Sign Up Settings (owner) | 5 | 3 to 10 |
| `rekeys_before_hr_alert` | Phone Sign Up Settings | 2 | 1 to 10 |
| `rekey_window_days` | Phone Sign Up Settings | 90 | 7 to 365 |
| `rekey_fallback_hours` | Phone Sign Up Settings (owner) | 24 | 1 to 72 |
| `rekey_auto` | Phone Sign Up Settings (owner) | 1 | 0 to 1 |
| `rekey_auto_match_percent` | Phone Sign Up Settings (owner) | 60 | 50 to 100 |
| `rekey_undo_hours` | Phone Sign Up Settings (owner) | 72 | 1 to 168 |
| `rekey_signin_minutes` | Phone Sign Up Settings (owner) | 10 | 1 to 30 |
| `rekey_auto_passkey` | Phone Sign Up Settings (owner) | 2 | 1 to 2 |
| `rekey_undo_watch_hours` | Phone Sign Up Settings (owner) | 24 | 1 to 72 |
| `rekey_prove_minutes` | Phone Sign Up Settings (owner) | 15 | 5 to 60 |
| `rekey_auto_cooldown_days` | Phone Sign Up Settings (owner) | 30 | 1 to 365 |
| `link_refetch_minutes` | Phone Sign Up Settings (owner) | 10 | 1 to 30 |
| `number_check_code_minutes` | Phone Sign Up Settings | 10 | 5 to 30 |
| `number_check_tries_day` | Phone Sign Up Settings (owner) | 5 | 3 to 10 |
| `number_check_inbound_per_sender_hour` | Phone Sign Up Settings | 10 | 3 to 60 |
| `number_check_receivers_max` | Phone Sign Up Settings | 5 | 1 to 10 |
| `number_check_receiver_beat_minutes` | Phone Sign Up Settings | 5 | 1 to 30 |
| `number_check_late_hours` | Phone Sign Up Settings (owner) | 24 | 1 to 72 |
| `vendor_check_tries_day` | Phone Sign Up Settings | 5 | 3 to 10 |
| `vendor_check_per_address_hour` | Phone Sign Up Settings | 20 | 5 to 200 |
| `vendor_check_status_per_address_hour` | Phone Sign Up Settings | 600 | 120 to 3600 |
| `vendor_check_token_minutes` | Phone Sign Up Settings | 60 | 10 to 1440 |
| `photo_views_per_hour` | Phone Sign Up Settings | 30 | 5 to 300 |
| `photo_detail_views_per_hour` | Phone Sign Up Settings | 60 | 30 to 600 |
| `photo_orphan_hours` | Phone Sign Up Settings | 1 | 1 to 24 |
<!-- settings:end -->

Settings without a number, on the same pages:

| Setting | Page | Default | What may stand there |
|:--|:--|:--|:--|
| `day_start`, `day_end` | Notification Service Settings | 07:00, 21:00 | times of day; the day lasts 5 to 24 hours |
| `mail_alerts`, `mail_quiet_at_night` | Notification Service Settings | yes, yes | yes or no |
| `module_rules` | Phone App Settings | none | a role, and the modules it sees |
| `private_network_fallback` | the app only | yes | yes or no |
| `private_network_pins` | the app only | none | SHA-256 pins in base64: the certificate in use and the next one |
| `use_own_cards` | Cockpit Settings | no | yes or no |
| `cards` | Cockpit Settings | none | a role that exists (never Guest or All) and a Number Card, each pair once |
| `allowed_custom_methods` | Cockpit Settings | none | at most 20 read-only calls of this site, never `frappe.client` |

### Refusal codes (P376)

The codes no other guide explains, with what the server says. The rest stand in the guide of their subject. The same test stops a pull
request when a code of the server part, or one the app asks for, is in no guide.

| Code | What it means |
|:--|:--|
| `account_rule` | A rule of the system refused this change (the sentence names the rule when there is one). |
| `action_choice_unknown` | That choice of what was done is not one for this cause. |
| `action_invalid` | A yes or no could not be read: send true or false. |
| `action_missing` | Choose what to do. |
| `action_needed` | Say what was done before closing the exception. |
| `action_too_long` | Keep the action taken under 2,000 characters. |
| `agreement_not_accepted` | Record the worker’s acceptance of the agreement before registering their face. |
| `already_assigned` | This worker has a team already. Ask for a change instead. |
| `already_decided` | This check-in has already been decided. |
| `already_linked` | This exception already has its attendance record. |
| `already_started` | At the server only, never on the phone: this was begun before; the list of mailboxes is not taken in a second time. |
| `already_verified` | This number is already verified. |
| `angles_missing` | Capture the worker’s face from every angle asked for. |
| `approver_unknown` | The kind of approver sent is not one of the two there are. |
| `attempt_id_needed` | A picked worker needs the attempt’s identifier. Update the app. |
| `attendance_cancelled` | This attendance record is cancelled. |
| `attendance_mismatch` | The attendance record must be for the same employee and date as the rejected entry. |
| `attendance_not_found` | There is no such attendance record. |
| `attestation_not_configured` | Field attendance phones cannot be checked yet: the app’s identity is not configured on this site. |
| `capture_invalid` | A capture is either a picked name or marked by hand. |
| `cause_needed` | Say what caused the rejection before closing the exception. |
| `change_not_yours` | Another person's account started this change. You cannot confirm it. Nothing was changed. |
| `checkout_before_check_in` | Check-out cannot be before check-in. |
| `closed_automatically` | This shift was already closed automatically after … hours. |
| `company_mismatch` | Your company does not match this site. |
| `computer_signed_out` | The computer was signed out, so nothing was changed. Sign in there and start again. |
| `correction_not_for_kind` | Only a rejected attendance has an attendance record to link. |
| `correction_reason_needed` | Say why the attendance was recorded after the rejection. |
| `correction_reason_too_long` | Keep the correction reason under 500 characters. |
| `employee_inactive` | This employee is not active. |
| `employment_not_ended` | The employment has not ended: the employee is still active and has no relieving date that has come. |
| `engine_failed` | The face engine could not read this photograph. Try again; if it repeats, tell HR. |
| `exception_closed` | This exception is closed. A closed exception is final. |
| `hr_identity_check_needed` | This worker’s face was deleted before. Registering it again needs HR’s identity check in person. |
| `identity_not_checked` | Check the worker’s identity document before enrolling their face. |
| `lift_reason` | Say why the removal is lifted (10 to 300 characters). |
| `location_invalid` | The device location is invalid. |
| `mailbox_access` | At the server only, never on the phone: the record of who has which mailbox could not be read; it is read again later. |
| `no_department` | Set the worker’s department in their employee record first. |
| `no_number_on_record` | There is no mobile number on your record. Ask HR to add it, then verify it here. |
| `no_open_check_in` | There is no open check-in to close. |
| `no_photo` | This capture's photo cannot be shown. |
| `no_shift` | This site has no shifts. Ask the attendance manager. |
| `not_a_site_shift` | Choose one of this site’s shifts. |
| `not_approver` | You are not an approver for this site. |
| `not_desk_user` | Roles are changed on the phone for desk users only. |
| `not_for_hr` | This check-in does not need HR’s confirmation. |
| `not_ready` | This record is not ready for final approval. |
| `not_registered` | There is no second registration of this worker to confirm. |
| `not_returned` | Only a returned check-in can be corrected. |
| `not_seen` | At the server only, never on the phone: the list of mailboxes was not read from the sign-in service yet, so it cannot be taken in. |
| `not_through_workflow` | A record with an approval way was to be submitted or cancelled beside that way. |
| `not_your_site` | You cannot check in at this site. |
| `not_your_team` | The worker is not in this approver's team. |
| `not_your_worker` | Only the worker’s own supervisor or engineer, or a supervisor or engineer of the worker’s department at their site, can ask for a re-registration. |
| `number_check_not_configured` | The number check is not set up on this site. Tell the admin. |
| `number_check_tries_exceeded` | You have used today's tries. Your manager will call you to verify your number. |
| `other_site` | This worker is in a team at another project. |
| `own_document` | You cannot approve your own document. |
| `page_unknown` | There is no such settings page. |
| `payload_invalid` | What the app sent could not be read. |
| `pick_blocked` | Picking this worker is blocked until their face is registered again. Mark them by hand with a photo; the project manager decides. |
| `receiver_changed_meanwhile` | Another change to the receivers was saved just now. Open the list again. |
| `receiver_clock_wrong` | The phone’s clock is wrong. Set the phone’s date and time to automatic. |
| `receiver_confirmed` | This receiver is confirmed already. |
| `receiver_key_needed` | This receiver phone has not registered its key yet. Open the app while signed in. |
| `receiver_key_not_attested` | This phone did not pass the hardware check (a locked, unmodified phone running our app is needed). |
| `receiver_key_unsupported` | The receiver phone’s key must be an EC P-256 key. Update the app. |
| `receiver_number_taken` | Another receiver has this number. |
| `receiver_signature_bad` | The message was not signed by this phone. |
| `receiver_signature_needed` | The check-in must be signed by this phone. Update the app. |
| `record_day_off` | Recording the worked day on the phone is switched off. Record it in HR's Attendance screen. |
| `remarks_too_long` | Keep review remarks under 2,000 characters. |
| `request_pending` | A team request for this worker waits for approval. Decide it before changing the department. |
| `reregistration_not_open` | Re-registration opens after … failed attendance attempts within … days, the last at least … hour(s) after the first, or after … marks by hand within those days. So far: … attempts, … marks by hand. |
| `same_team` | The worker is already in this supervisor’s team. |
| `selection_size` | Select between 1 and 200 records. |
| `setting_unknown` | This setting cannot be changed on the phone. |
| `signature_used` | This fingerprint was already used for another request. Do it again. |
| `site_disabled` | This site is not enabled. |
| `stale_decision` | It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again. |
| `state_unknown` | Move the exception to Under review or Closed. |
| `status_unknown` | Choose Present, Absent, Half Day or Work From Home. |
| `supervisor_needed` | The new supervisor no longer supervises at this site. |
| `supervisor_records` | Your supervisor records your attendance. |
| `time_needed` | An offline capture needs the time it was taken. |
| `undo_window_over` | The time to undo this new phone is over. HR can suspend the key instead. |

## 6. SOPs and related guides

- SOPs: [app signing](../sop/app-signing.md), [app release](../sop/app-release.md), [native app link](../sop/native-app-link.md), [field phones](../sop/field-phones.md),
  [own check-in](../sop/own-check-in.md), [team capture](../sop/team-capture.md),
  [onboarding](../sop/onboarding-identity-and-biometrics.md), [leavers](../sop/leaver-offboarding.md), and "how we use
  the system" (the developer's, being rewritten on #212).
- Guides: [field attendance](field-attendance.md); sign-in and notifications on the documentation branch (#230);
  [reports from phones](test-phone-reports.md) (P331).
- Work items: P50, P82, P100, P103, P104, P110, P118, P134, P135, P141, P142, P143, P150, P157, P158, P334, P376, P382, P384.
