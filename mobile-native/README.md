# Native Android app (in progress)

The Android app rebuilt in Kotlin with Jetpack Compose (owner and developer decision, 26 November 2026). It will
replace the Expo app in `mobile/` when it does everything that app does and passes the same checks; until then
the Expo app stays the app in use and this one is installed beside it for testing.

**State: a test build that signs in against the test site** (the fingerprint lock, the safe, the connection,
sign-in, the phone's own sign-up and the re-key by face with the project manager's Confirm new phone, attendance with
the own signed check-in and the outbox, and the parts listed below). A test build without a server address runs
against stand-ins.

- **Attendance** (`core` `Attendance`, `app` `AttendanceScreen.kt`, `TeamScreen.kt`, `ServerAttendance.kt`,
  `PhoneSenses.kt`), under More, Work: "My attendance" (check in and out at the site with the place and, where the
  site asks, a selfie; a rejected day is final, P155) and "My team" (mark the workers by hand, present with a photo or
  absent with a reason, and send the sheet for approval with one fingerprint). A real build shows them only while
  someone is signed in and reads `custom_hr` on the server: reading calls as GET (`bootstrap`, `my_attendance`,
  `team`, `my_records`, `entry`, and `entry_photo` as a picture in memory only), saves as POST with their request IDs, refusals by their `code`. My days says when the automatic check-out is due or was made, when `my_attendance` sends `auto_checkout_at` (S3, AT-1; O43). My days shows the newest 31 days; "Show older days" adds 31 more up to the 100 sent; past them: "Older days are in HR, under My attendance, month by month." (R4). The place is one
  fresh fix with the phone's "made up" mark (permission "precise location while in use", asked when first needed);
  the photo is taken by the in-app camera (`FaceCamera.kt`: CameraX and MediaPipe's face finder, taken by itself with no button once the
  frame is good, in memory only, its long side at most the server's `photo_max_side_px` (1280 px by default), never a file). **Not yet:** face
  attendance, working without a connection. Re-registration is asked from My team by the worker's own supervisor
  only (the team row's `supervisor`): an engineer cannot ask it there until the server gives a per-row flag.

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
    is an interface until Phase 1, so every path is tested without a server. "No connection. Nothing was sent." is
    said only when nothing left the phone; when the request went out whole and its answer was lost (the connection
    notes it, streaming the body with its length), and for a server failure, it says "No answer came back, so the
    app cannot tell whether it was done. Tap Try again: it is the same request, so it is done only once."
  - `Format`: the fixed ways of writing dates ("26 Nov 2026", "Today, 08:57") and waiting times ("12 min", "3 h",
    counted from when the thing started waiting), and cutting long text at a word.
  - `Spread` (b56, 8 Dec 2026): so about 200 phones of one site do not all ask in the same second when signal
    returns, every automatic wait (recovery's 5 s, 15 s, 60 s, 5 min; the outbox's `in_progress` 5 s; the heartbeat's
    minutes) is 0.7 to 1.3 times as long, at random (SecureRandom), never under 1 s; after a
    returned network recovery's first pass waits 0 to 10 s more, and the outbox's first send 2 s plus 0 to 60 s (a
    site of 50 phones on one tower). A tap is never spread.
    `SlowDown`: a 429 or 503 with Retry-After (seconds or a date, capped at 30 minutes, bad values ignored) holds that
    call: `HttpTransport` reads it from the answer and sends nothing for that call until then, by itself or at a tap
    (answered at once; a save says "Please try again later."). The outbox clears an item only for a lasting refusal
    the server named with a code this app knows (Outbox OB3, OB10, as the team marks' rule): a gateway's answer without
    a code (a 404 during a deploy, 408, 413, 425, a 403 page), an unknown or passing code, and any 429 keep it waiting
    until its age limit; it is asked `request_status` first at the next chance. An own online check-in or check-out goes at the latest a minute before
    its minutes end, whatever a hold or that wait says (OB12); the outbox times its own next send (a hold's end, that
    last call, `request_status` that a busy server did not answer: when the wait it named is over, else after as long as the save waited already,
    5 s to 5 min; for a save made without signal always about 5 min), and a slow-down on a screen says the kept words ("Saved on this phone. It is sent by itself ...").
  - Bounded reads (b55, 8 Dec 2026; app `OfflineReads`): the reads through `OfflineReads.read` (Cockpit and its figures,
    My attendance, My team, HR's first page, Inbox and an entry, Tasks and a task page, other sign-ins) and the bar's
    Inbox and Tasks numbers end within 40 s, all their calls together. Past that the screen is answered as without a
    connection (a kept copy where there is one) and reads again by itself (Recovery); Cockpit, My attendance and My
    team say "No answer in time." (with a copy: "No answer in time. Shown as of ..."). Not bounded beyond each call's
    own limits yet: the one-call reads of away-day incidents, number checks, payslips, pay, exceptions, phones, access
    requests, an approval's page and face registration's workers (cleanup list).
  - `StartWait` (b133, 18 Dec 2026): the gate after a long time closed does not wait on one slow server answer. Past
    the offline hours nothing kept is shown until the server answers (B46 stays); the start is asked at once, and a
    stuck start (no answer within its 20 s limit, a server failure) is asked again by itself after 2, 4, 8, 15, 30 s,
    then every 30 s while the screen is in front, and at every return of the network (Recovery). After 5 s the screen
    says "The company system is slow. Still trying… 7 s" with the seconds; a failed try says so; no network says "No signal".
    "Try again" stays as an extra, never the only way. A try the server answered (try later, unreadable) gets the
    neutral "Trying again by itself… 23 s"; only a try without any answer says "No answer from the company system yet".
    Unchanged: "Open" on a ringing approval leads into MainActivity's gate, so it shows the same screen and line.
    P308 review: the quick tries only for no answer or a 5xx (`Door.Stuck.quick`), also past the offline hours; an
    unreadable start, a gateway's 403, a refused safe connection or a paused app keep Recovery's pace. The screen's timer is core `StartTimer`
    (one try counted per door change, planned only in front, nothing runs while locked).
  - `StartAgain` (24 Dec 2026): the open, unlocked app asks for the start answer by itself, so Chat, Mail and the kept
    copies hidden by the offline hours (B46) come back without an unlock: when the network is back, at half of the hours,
    and past them at Recovery's passes (`MainActivity.askStart`); before the hours by itself at most once in 5 minutes; never
    while the network is known to be lost. From half of the hours on, with the network up and no answer, it asks every 5
    minutes while it is in front. A failed question changes nothing on the screen; an answer works as at an
    unlock, but is no use of the app (S34): it checks `key_unused_days` and does not renew them. An unlock's own question waits for one on its way and then goes (`OneAtATime`).
  - `AccessWatch` and `OpenWork` (P396, 25 Dec 2026): a new role shows while the app is open. Two things only say "read the
    start answer again" (`MainActivity.followAccess`): the alert `access_changed`, whose content is never read, and another number
    in the header `X-Unformat-Access` than the start answer's `access_number`. The number is asked for with a call the app
    makes anyway: the first after the return to the front, then one every 5 minutes; no call is added. The start answer alone decides
    what is shown. The page on screen stays; one that is no longer the person's closes (`AccessWatch.PAGE_CLOSED`, until "OK"),
    and one line says `AccessWatch.UP_TO_DATE`. An open fingerprint question, a face capture and a screen's save on its way
    (`OPEN_WORK`), and 2 s after, come first: the question waits, and an answer that came meanwhile waits too (`followDoor`). Without
    an answer it stays owed and goes at Recovery's passes. The outbox stays and goes on sending, except where the start answer itself ends the
    access (`account_disabled`, `no_access`): the erase of the unsent work, the faces and the copies is the existing rule and is said with
    its count, but an open app now meets it within seconds of the alert, not at its next call.
  - `Recovery` (b42, 6 Dec 2026): automatic recovery while the app is open and unlocked. One watcher in the app
    (`ConnectionWatch`: the platform's default-network callback, validated networks only, no library) gives one
    "pass" 2 s after the connection returns, at the start, the unlock and every return to the front, and again after
    5 s, 15 s, 60 s and then every 5 minutes while something on screen still fails; at most one every 2 s, nothing
    while locked. A pass reads again what could not be read for the connection (Cockpit and its figures, the bar's
    numbers, Inbox, Tasks, HR, attendance and team, away-day incidents, number checks, other sign-ins, sign-up
    checks, faces of the team), asks `request_status` for a check-in or mark whose answer was lost (settled once it
    arrived, never sent twice), and looks for the place again (a rough fix or outside the site: every 3 s for 20 s;
    location off: every 3 s; no fix: at the pass). The waits are shared by all screens: one pass serves every screen,
    and while any screen still fails, all wait the same steps. "Try again" shows only after the fast tries, or after a
    minute of failing (a network the phone never marks validated), as a quiet text button. Refusals keep their card and
    are never read again by themselves (core `Recovery` R11, R13) where the screen knows the reason: Cockpit's figures,
    HR, number checks, away-day incidents, other sign-ins (by `Why`), Tasks' list and the faces' agreement and workers
    (by the answer's code, R13). Cockpit's attendance, My attendance, My team, Inbox, approvals and sign-up checks do
    not yet carry the reason out of their reads: a refusal there is read again at the passes (a read only; cleanup row).
    Nothing that decides, approves, pays or signs is automatic. One write is (OUT-2, MD 8 Dec): an own check-in or
    check-out whose answer was lost waits in the outbox for its minutes, and while it waits each pass runs the outbox,
    which asks `request_status` and sends the same request, unchanged, only when it never arrived (`ResendLost`).

- **The app shell** (`app`): a look that adjusts to the person's phone by itself: day or night mode, the phone's
  font size (all sizes in sp, none below 15; the design's type of 6 December 2026 on every screen: page titles 24,
  card titles 17, normal text 16, button words 15) and its own sans-serif font (nothing bundled), and **Outdoor mode** in bright light from the
  light sensor (strongest contrast, larger and heavier type), automatic by default and switchable by the person.
  Wallpaper colours are deliberately not used: a status colour must mean the same on every phone. 56 dp touch
  targets, status always as a mark and words, edge to edge with readable system bar icons in every look, no white
  flash at start in night mode. The app's icon is its own mark, a white key on the accent colour (the pine green of the day look), as one drawing
  for every phone's icon shape and for themed icons; Android 12 and newer show it on the page colour while the
  app starts (Android 9 to 11 show the plain page colour). A frame that shows a bottom bar on phones and a side rail on tablets with the
  owner's five places of 29 November 2026 (Cockpit, Tasks, Inbox, Chat, More; the app opens on Cockpit; More and,
  while someone is signed in, Tasks, Inbox and Cockpit are finished (a real build then opens on Cockpit), the others are in test builds
  only, against stand-ins, and in the phone test's release the real Chat and Mail (P387, "Release build"); a real build shows no made-up number on the bar). The bar is on its own surface with a thin
  line along its top; the selected place has a pale pill behind a filled icon and a bold label in the accent, the others
  an outlined icon and a muted label (told by more than colour); a place's number is a round badge at its icon's top
  right corner, clear of the icon. Cockpit's icon is the design's four tiles and Tasks' the checklist, each drawn
  heavier or filled when selected (the same shape, never another picture). The bar's text follows the phone's font size up to 1.15 times only, and a label is
  always one line (it shrinks to 15 before it is cut), so the five places and a number fit a small phone at double font
  size (tested). A stated exception to "every text follows the phone's font size": the bar's labels and badge follow
  the phone's font size up to 1.15 only; the owner, 5 December 2026. More is in three groups: Work (HR, real while signed in; Mail, test builds and the phone test's release only; More shows the unread mail in words),
  This phone and the app, and Test builds only, and a fourth, Admin, for the admin and a project manager (AD0, below). Since the delta of 5 December each group is one card of rows (60 dp or
  more, an inset hairline between them, a 44 dp tile with the row's own icon, the title, our own line of what it is for, a chevron), with
  its heading in words, not capitals; rows grow and the page scrolls at a large font size. The design's "Handover" group
  is not shown: its one row, Delegation, is a stand-in and stays under Test builds only until the server keeps
  delegations. Display keeps its own sentence for the look in use ("Light: follows your phone's day mode"); there is no chooser of looks (the
  design's four choices): the look follows the phone, and Outdoor has its two switches. A mail alert opens More, Mail. Behind More three
  finished screens: **Data trace** (list and detail; side by side on a tablet), **This phone** (fingerprint sensor,
  secure chip, Android version, checked for real) and **Display** (the look in use and the two Outdoor switches).
- **Building blocks with rules built in** (`Parts.kt`): a plain status line cannot be tapped and must not name an
  action; a message that needs the person to act cannot be created without its action. The look of every screen
  comes from these (colours, corners and type weights follow the design handoff of 5 Dec 2026; where one of its
  colours failed our contrast rules, a passing value replaced it): a warm paper page with white **row cards** (an icon in a tinted square, a title, one line, and
  a status **pill** that moves under the text at large font sizes), tinted **notice cards**, and one wide main
  button. The tints behind a status are part of the tested palette; Outdoor mode uses heavy black lines and pale tints (10:1 or more).
  Cards have 20 dp corners (the green card 22, a dialog card 28), a 1 dp line of the look (2 dp outdoors) and, in the
  day look only, a soft shadow; buttons are round-ended. **The design delta of 5 December 2026** (the designer's review of
  six Samsung screenshots, `09_SAMSUNG_6_SCREEN_REDESIGN_AND_PARITY.md`): the night look's cards are a neutral
  near-black (`#161B24` on `#0E1117`) with a calm `#687385` line (3.6:1 on a card, 3.1:1 on a track, 3.2:1 on a
  highlight, which was darkened to `#0B2A21` for that), the day look's line is `#7E7A6F` (4.3:1); the green card has its
  own rim (`#4EA88B` at night, black outdoors); every drawn pair is held by `LookTest`. Cards have no inner divider
  lines (the spacing separates the rows), 16 dp padding, and the crew card's progress is a solid 6 dp bar inside the
  look's line (so an empty track is still seen: 3:1), with the accent filling it in proportion. The designer's sizes are
  taken as written (corners, paddings, gaps, row heights, 44 dp tiles with 22 dp glyphs, type sizes); ours stay only
  where a rule needs them: 48 dp tap targets (chips, filter chips), every text 15 sp or more and two more outdoors,
  status as a mark and words, nothing cut that carries information, and our sentences.
  A refusal shown to the person (`RefusalNotice`, `RefusalBuzz`; also a failed face check, MD 1 Dec "2 b") gives
  one short "no" buzz when it first shows: the screen's own touch feedback, so **no VIBRATE permission**; nothing
  when the phone is on silent without vibration or touch vibration is off (Android 9-10: a long-press buzz instead).
- **The Welcome screens** (`core` `Welcome`, `Signup`, `app` `WelcomeScreen.kt`, `SignUp.kt`): the app's first screen is
  decided by a rule, never by the person (`signedOut`, path table W1-W9): an invitation in memory makes the key, an
  enrolled key signs in, otherwise the request's own screens. **Sign-up (P82, the owner's API.md 06100d2):** "Request
  access" (work mail, mobile, first name and optional surname as on the ID, in English letters only: A to Z first,
  then A to Z, spaces and . ' -, up to 60, with the hint "As on your identity document, in English letters." under
  each name field; N20, the owner's round 7; the server's `name_invalid` says the same; a face photo from the in-app camera,
  the SOP's confirmation text confirmed with the fingerprint, `confirmation_version` "1"), sent once per request ID
  to `phone_app.mobile_signup.request` without a token; then the **check code** large ("Show this code to your
  project manager") and `status` asked every 20 s (60 s after no connection) only while that screen is open and in
  front; every state and every refusal code in plain words; "Start again" asks once more. The **install ID** is
  made once (32 random bytes, base64url), kept in the app's private storage, never in a backup and wiped only by
  uninstalling. The invitation link is never kept or shown. The test builds' stand-in (`WelcomePreview.kt`) shows
  every screen with made-up data and starts no camera. **The project manager's and the admin's side** (`core`
  `SignupCheck`, `app` `SignupChecks.kt`): a `Phone Sign-up Request` in the Inbox opens its own page (`detail`: the
  person's details and photo), with exactly the server's decisions: confirm the identity (the 6-digit code typed from
  the person's phone, the document's type, the phone's fingerprints and faces checked), approve, refuse with a reason,
  each signed with the fingerprint and sent once per request ID (`busy` 409: Try again, the same ID). **Access
  requests (AD0 to AD3, the designer's spec of 6 December 2026):** for the admin, a project manager and HR (core
  `Access.accessRequests`, R16), and for anyone else (a line manager told of a new phone, b104) while `pending`, read
  each time More is shown, lists them a request, More has a fourth group,
  "Admin", with one row, Access requests, and its count in words from `pending` ("3 waiting"); the note of what is
  done on a computer is gone since b113 (R30: the admin's jobs are on the phone, below). The list (`AccessRequestsScreen.kt`, `pending` read strictly: one
  damaged item makes it unreadable) is in the design's sections (To approve; Approved, not on their phone yet;
  Waiting for the identity check; New phones), each only when it has a request, each request with its kind, its state in
  mark and words and "Runs out ..." or "Has run out"; from 840 dp the list is at the left (40%) and the request at the
  right (60%). The request's page shows the header, who asked, the checks done (who checked the identity, by role, never
  their user ID; when; the document; "You confirmed this person's identity, so another admin approves." when the
  reader did; a Replacement; the number verified or not, round 8 `number_verified`; a re-key's reason, face check and
  confirmer) and the history; a refusal goes through its own sheet with the reason counted as the server counts it
  (0 / 280). The photo is kept only for the one who checks the identity: never for the admin, even when an answer
  carries one. No screenshot of these pages in any build. A re-key with `confirm_rekey` (b37 phase 2, SC20-SC22) shows who may
  confirm (the project manager; the line manager or the HR Head only when there is none or it waited too long), the
  straight photo for the confirmer only, "Confirm only after you have talked to this person." and "Confirm new phone with
  fingerprint" (`name`, `version`, `request_id`); done names the role the server recorded; `key_suspended` is said. **Undo new phone (b104, S10 / P217, SC23-SC27):** a new phone accepted at once (passkey + face
  match, `rekey_confirmer_role` `auto`) is listed to its recorded confirmers with `undo` in actions: "<name> moved to a new
  phone", "Undo possible until HH:MM, date" (`undo_until`), the kept photo in memory only (`has_photo` read; the P224
  photo call not used yet, cleanup 3.69), and "Undo new phone" whenever the server lists `undo` (it decides the window, never the phone's clock), with a reason (5 visible to 1,000
  characters as the server counts them, never cut), signed with one fingerprint and kept and sent again by itself after a
  lost answer (`rekey_undo`: `name`, `reason`, `request_id`); `undo_window_over`, `decided`, `not_allowed`, `phone_only`
  and the signature refusals are said in plain words.
  **Re-key by face (P172, round 8, b37 phase 1; path table RK1-RK24 in `Signup.kt`):** a person who had a key ("I had
  the app before" on Request access; "Prove it's you with your face" on "Your key is gone" when an enrolled key was
  lost; "Give up this key" on the sign-in) fills mail, mobile and why (`fingerprint_added`, `new_phone`, `lost_key`;
  preset from what the phone knows), confirms the SOP text with the fingerprint and sends `rekey_request` (no token,
  once per request ID). The record has no check code (kept as "-"; a code with the face states, or none with the
  identity states, is unreadable). "Take the face check" asks `rekey_cue` (only `turn_left` / `turn_right`, the
  person's own side, mapped in one function `Signup.rekeyCue`) and opens `FaceCamera`'s pair mode (default off; the
  check-in's camera is unchanged) in a secure dialog: the straight photo by itself while one face looks straight on,
  the turned one by itself once per `CueJudge` pass and only if the photo itself is turned past the goal to the side
  asked; both go at once to `rekey_face`, unmirrored. Cue and photos are in memory only, dropped at the answer, at
  the cue's end (at most 120 s, checked again on every resume), when the phone erases its lock key and with every
  wipe (a late answer after a wipe changes nothing); a lost answer sends the same photos
  with the same request ID while the cue lives. Every refusal code has its sentence; "too many today" hides the face
  check until the phone's next date; after two non-matches (by the code `face_not_matched`) "Ask HR to register your face again in person." is added;
  while a `status` runs, the face buttons say "Still checking. Please wait a moment and try again."
  Then `status` every 20 s until the project manager confirms, and the invitation runs the sign-up's own key path.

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
  every call (`X-Request-ID`), the app's version on every call (`X-App-Version`, P158: from this client only, never
  from a web page) and the sign-in token only as a header. Every call but the pages of the workers' face numbers (`FacePhone.DOWNLOAD`) has a total time limit (b59,
  `core` `CallLimits`: 20 s for a read or a sign-in step, 60 s for a save or the token endpoint; b83: a file streamed to the phone
  30 s plus 1 s for every 32 KiB of its expected size (8 KiB for a Drive file or a mail attachment, which start again), at most 30 minutes; its part file kept for the next try's resume and never written after the limit), name lookup and request body included;
  past it the connection is ended and the call answers as "no answer", as a lost connection does. P333: at most 6 calls
  run at once, 4 ordinary ones and 2 kept for decisions and sign-in steps (so those never wait behind photo saves or file
  downloads; the start call counts as one after a sign-in, an unlock or a refused write, not when a screen reads it). The
  face-number pages, one at a time, run outside both pools, so there can be a 7th call; the rest wait their turn (never refused), and a call's limit starts at its turn, the wait having its own
  allowance (its limit, at least 60 s), so a call can take its limit plus that wait (a save up to 2 minutes); one that
  gets no turn ends as "no answer", nothing sent, and never runs later. A token renewal holds
  no lock during its network call: a call that needs the same renewal waits for it at most 25 s. Every write the app makes carries its request ID under
  the key the server's API.md names (P157), the same value as the tracking number; a repeat answers the first
  answer (`repeated: true`, said as "done only once"), and `request_id_mismatch`, `request_id_needed`,
  `request_id_used` and `attempt_id_needed` have plain sentences (`core` `Requests`, which also reads
  `request_status`, asked by the outbox before every resend, and `face_capture_states` for the offline face work, not built yet). It reads ERPNext's answers: the record's
  fields, the server's own refusal sentence, 401 as signed out, 403 as not allowed; a page where an answer should
  be (a hotspot's or a sign-in page) is never taken for "saved". Numbers are written out in full (never "1.25E7"),
  so an amount of a crore or more stays an amount. Every call carries the signed-in person's token (see Sign-in).

- **The face files and the phone's face registration from the server** (`core` `FaceAddon`, `FacePhone`; `app`
  `face/FaceFiles.kt`, `face/PhoneFaces.kt`; P135, P159): a regular build carries no face models. For a person whose
  role does face work (the server's facts: supervisors, engineers, who registers; never a project manager), every
  start (1) hides and locks the downloaded faces once `wipe_after_days` without an answer are proven (see below), (2) registers the phone once
  (`face_phone_challenge`, a key in the secure chip with the challenge as its attestation: EC P-256 for key agreement
  on Android 12 and newer, RSA 2048 with OAEP before; `face_phone_register` with the certificate chain) or asks
  `face_phone_status`, (3) downloads the faces of the person's own sites (`face_download`, page by page; each page
  opened with that key and accepted only when its sealed data names this phone, this version and this page; applied
  only after the last page; kept sealed with the fingerprint's data key in the no-backup folder), and (4) checks the
  face files (`face_addon_manifest`): each file downloads in pieces that continue after a lost connection (HTTP
  Range), only on Wi-Fi unless the person taps "Download on mobile data", after a check of the free space; a file is
  kept only when its SHA-256 is the manifest's (and the app's own pin where it has one), and checked again at every
  load: a file that fails is deleted and never loaded. The MiniFASNet sums are the manifest's (cleanup 2.60); the
  field build keeps its APK copies and their pins until it goes (2.43). `phone_revoked`, `face_part_not_granted`,
  `wipe` or `face_part: false` (read even when the rest of the answer is damaged), and the server ending the
  sign-in, delete the faces, the key and the registration (a sign-out, another person or a lost key also delete
  the downloaded face files: MD, 2 Dec). The time limit (`wipe_after_days`) is checked at every start of the screen,
  signed in or not, and only hides and locks (owner, 6 Dec 2026): past it no face is matched or shown ("No answer
  from the server for too long, so face matching is locked. Connect to the internet to open it again."), nothing is
  deleted (not the faces, the registration, the key, the phone's own face store, the hand-mark counts or work not
  yet sent), and the server's next good answer unlocks the same faces. Only these delete: the server's `wipe` or
  `face_part: false`, `phone_revoked` or `face_part_not_granted`, registering again (`phone_not_registered` or a
  lost key: the faces, the key and the registration only), a sign-out or another person, deactivation, and a key
  erase (5 misses, a new fingerprint). An answer whose time cannot be saved (storage full) deletes nothing either. Within one start of the phone the running time since the answer decides. After a restart the phone's
  clock is never asked, behind or ahead: the faces are locked, not deleted ("Connect once after the restart to check
  the time for face matching. Marking by hand stays open."), until the network's own time (Android 13 and newer,
  measured against the server's `server_now_utc` of the last answer) or the server's next answer says how long it
  has been; meanwhile only the running time the phone has itself seen counts towards the limit. A server answer
  always unlocks while the app keeps running (also on a phone that cannot read its start count); the start count
  alone is never believed against a check that saw another start (it can be set back), and once a check saw the
  answer's start end the phone stays locked until the network's time or the next answer. While locked, past the
  limit, with no answer kept or while a wipe's last sync runs, the app hands out no faces at all. An answer whose
  time cannot be saved deletes nothing: while the app runs its own time may still count (it stays in memory), and
  after a restart the older answer's time counts (or none: no faces given). Known gap (cleanup 2.73):
  a holder with developer options who sets the phone's start count back before the app has checked after a restart,
  once the phone has run longer than at the last check before the restart, is counted by the running time seen and
  not by the time the phone was off. An ending of the sign-in that the phone's clock can decide (too long unused, `key_unused_days`)
  deletes no faces and no unsent work: only the server's word does. EC key agreement only with
  KeyMint or a key in the chip, else RSA, and RSA after `phone_key_unsupported`. More, This phone shows it all
  ("Downloading the face files: 12 of 30 MB").
  Team marking without signal (`core` `TeamOffline`, path table X1-X31; `app` `face/TeamMarks.kt`): without signal,
  My team (from the kept copy) marks a worker the phone recognises with the server's `match_line` and `match_margin`
  ("Save on this phone"); each mark is kept sealed with the exact bytes for an identical resend and waits in the one
  outbox (C12, one item per capture; the outbox asks `request_status` before a resend, keeps the order across
  restarts and lists it at sign-out). Its answer is read per capture ("Checking: the face is being checked again.",
  then recorded, with the project manager, or not recorded with a reason, by `face_capture_states`); `limit_reached`
  goes again later with a new request ID. Every contact with nothing waiting sends one empty `face_sync`
  (`complete: true`) whose answer starts the 2-day stop anew, kept as a true time, so it survives a restart and a
  phone clock set wrong; with signal the server decides. Before the server ends the role's face work, an empty probe
  first: a removed phone uploads nothing (G4); otherwise every waiting mark goes up before the wipe (the wipe waits
  for the run that got its order). The marks live beside the faces, not with them: a withdrawal of the faces (a bare
  403, a second 401, the role's end) keeps them; a sign-out, another person, a key erase and `no_access` take them.
  Too old is judged on the true times only; a write that fails keeps the mark; a mark cut off from its outbox item
  gets it again at the next run. Only the server's code decides what happens to a kept mark: `phone_revoked` or
  `face_part_not_granted` refuses it for good (its photo goes and the outbox bar says so); any other refusal keeps it
  for later; it never holds up another item.

- **One's own face for a quick hint at check-in** (P349; `core` `OwnFace`, rows OF1-OF16; `app` `face/OwnFaceKeep.kt`):
  only when the server offers it (`own_face` in bootstrap, the owner's switch `own_face_hint`) and the person said yes
  on a one-time card on My attendance (the server's sentence, else ours; every text in `OwnFace`). A yes also brings
  the face files (the P324 model download, Wi-Fi only) to a phone without face work; no hint before they are here.
  The person's own confirmed face only (the server takes no employee and answers only this app's phone sign-in; another
  user's answer is refused here too), sealed with the fingerprint's data key in the no-backup folder. It only adds
  "Looks like you" to one's own check-in; a mismatch shows nothing, never refuses or waits, and nothing it decides is
  sent: the server's match stays final. Deleted at sign-out, another person, a deactivation, a key erase or new
  fingerprint (every `PhoneFaces.wipe`; for people with face work also the server's wipe order), every `Safe.wipe`, a new face version, `registered:
  false`, a no on the card, any ending of the sign-in (the yes stays then), and when the proven time passes
  `wipe_after_days` (1 to 30): looked at when the app's process starts (`ErpApp`) and whenever its screen comes to the
  front (`MainActivity.onResume`; both also locked, signed out, without signal or at "update needed"), when a start finds
  the offline limit passed, at every start answer that lets the person in and at every use. A time that cannot be
  trusted only locks it. "Remove my face from this phone" on My attendance takes the yes back and the card asks again
  later. A removal the storage refused is marked by an empty file, holds every fetch and finishes the next time the app starts or comes to the front, with
  a sentence beside the row until then. A person without face work keeps the plain check-in camera (the last start's role answer,
  kept in a small plain file); the face engine alone (`FaceKit.engineOnly`, no voice, Kokoro or stores) reads the photo
  for the hint only. Numbers from two face models are never compared: the app knows its own model (`OwnFace.MODEL_ID`,
  the server's `model_id`); an answer or a kept copy of another model is not used, silently. When the server changes its
  model it first says `registered: false`: the copy goes, the yes stays. After the person is registered again the yes is
  noted as met by another model: no message, card, fetch or download, until the app has a new model, the server a new
  sentence, or the person signs in anew. Only a copy still held when the other model's answer comes, or found by an
  updated app, goes together with the yes, and the card asks once more. A yes given without signal can start one
  download of the model files (Wi-Fi only) before the phone hears of the other model; the next start deletes them.

- **The signed own check-in** (P172, P173; contracts 62148e689e35, f35a04c22c24 and 9dcad2aef121, launch rounds 2 to 8; `core`
  `Attendance` O29-O37, `CueJudge`): every own check-in asks the server for one step (`check_in_cue`: blink, turn left
  or turn right), takes the selfie only after the camera saw the step done by the one face in the picture (MediaPipe's
  blink scores and the nose's place between the face's sides, the face trial's measures). Without the face files the
  pass holds only while that same face stays in view: any frame with no face or two, 3 s without the photo, or a 20 %
  change of the face's size or eye gap (or one frame's jump) cancels it (`CueJudge.HOLD_MS`, `CHANGE`, first guesses for
  the MD's phone test). No face box, no step; the photo is used only for that same pass, and is itself read once more:
  exactly one face, where and as big as just before (an instant swap left to the server's live check). With the face
  files the trial's session asks the step and the photo comes from its straight-on look before the step; reading the
  face straight on again after it is what ties the step to that face. It is signed by the phone's own sign-in key after
  one fingerprint (`AppKey.sign`, `unformat-check-in-v1\n` + the JSON bytes that `signed` decodes to, never the ASCII of
  `signed` (CI-2, the owner 6 Dec; the same for every signed document, its prefix naming the kind); `signed` is base64url
  without padding of the JSON of the contract's fields, `photo_sha256` over the photo's bytes as sent, and since round 8
  (CI-7) also `mock_location`, `gps_captured_at` and `clock_offset_s` as sent; an absent one is left out). The selfie
  stays in memory only. A lost
  answer is tried again exactly, with no new step or fingerprint. Each new refusal code has its sentence. A check-out is
  unchanged (no photo, no signature). **Not yet:** `check_in_cue_seconds` is not read (the server's `expires_in_s` and
  refusals decide). Cleanup row 2.76.
  **Smooth check-in (b136, MD 18 Dec; `core` O45-O49, `HeldStep`, `StepRenewals`, `SteadyFace`, `StepWatch`):** the
  camera opens first; the step is asked only once one steady, well-lit single face has been in view for 0.5 s, so the
  step's time is not spent finding the face. The step's time is counted on the phone from the ask (`expires_in_s`);
  with 2 s (a fifth of a shorter window) or less left, or on the server's `cue_expired`, a new step and a new photo
  follow by themselves ("One moment…"), at most 2 per tap (the person's own "Again" after a failed face check is not
  counted), then the `cue_expired` sentence, or the face check's reason when captures failed. Only a photo taken after the newest step's answer
  is signed and sent. An accepted face check goes straight on to the fingerprint (no "Use this" tap). While reading,
  only calm hints (no red cross, no red ring or buzz, no error colour; the cross stays for a real refusal of a live face); under 10 s left a
  slim line without a number shows under the camera. The face voice plays at the media
  volume, also on silent and vibrate (P381; until then it said nothing there), but there only the steps and hints: the
  result is not spoken (owner, 25 Dec), and the page goes on to the server's answer as before; at media volume 0 it says nothing, the app
  never raises the volume, and one line, never spoken, says "Sound is off. Turn up the media volume to hear the
  steps." Other music gets quieter while the camera is open (`QuieterMusic`, Android's audio focus) and comes back when the
  page closes, the camera fails or the app goes to the back. P318 (owner and MD, 20 Dec): the
  calm hints and this voice rule are for the self check-in only (a flag from its caller); registration, team marking, the
  new phone's step and the trial page keep their earlier look and voice. Cleanup row 3.79.
  **The round scan and voice on every phone (P381, owner 24 Dec; `CheckInScan.kt`, `CheckInVoice.kt`):** a phone without
  the face files shows the face trial's ring (`FaceGuide`) round the camera too: empty until a face came, a light running
  round it before the step, the side to turn to filling with the turn `CueJudge` measures (`lean`, a picture only, never
  judged on), its side green once the step is seen, the whole ring green while the photo is taken, never a tick (that
  waits for the server's answer on the check-in page). Fifteen fixed sentences are spoken there: the three steps at once
  and again after 8 s, the same three after "Once more.", and "Look at the camera." and the eight hints of `PhotoCheck`
  once they have lasted 3 s. They are sounds in the app (`res/raw/check_in_*.ogg`, 213 kB together), made once by
  `tools/make_check_in_sounds.py` with the voice Heart; a changed sentence fails a test until its sound is made again.
  A frame still under way when the app goes to the back starts no sentence. At large text on a small phone the ring keeps
  164 dp and Back stays whole; the words between them scroll. The judging, the photo and what is sent did not change. Not
  tried on a real phone yet.

- **The outbox** (b35, MD 6 Dec: "when signal returns, send anything the app could send safely"; `core` `Outbox`, path
  table I1-I8 and OB1-OB7; `OutboxStore`): every save is classed QUEUE, NEVER or ASK (rows C1-C55; decisions, sign-up,
  registration and money never: "Needs a connection."). A QUEUE save without signal, or whose answer was lost, is kept
  sealed in the safe with its request ID and exactly what it sends: the own check-in and check-out, and as late saves
  (OUT-1, owner 6 Dec; contract cc5065183fe5) a new task and a step on one's own task, with `made_at` (the phone's clock
  with its zone) and `clock_offset_s`, within `late_save_max_days` (B68, 7 by default); `confirm`, `reopen` and every
  decision stay online only, and `too_old_to_save`, `time_invalid`, `time_future`, `clock_invalid` and `online_only`
  have their sentences. It is sent by itself when the network returns, at start and at unlock, oldest first per
  document, `request_status` first for anything that may have left already (`in_progress` waits), never past the
  server's limit (an offline check-in: one day after its capture (OF-1); a late save: `late_save_max_days`; each shown
  as "Send by ..."; the person is told what to do). The own check-in without signal
  (round 8; owner's switch `check_in_offline_allowed`, B67) takes the app's own random step (passed or failed, no
  `cue_id`), the selfie and the key's signature after one fingerprint, with `offline`, `device_captured_at` and
  `clock_offset_s` from the last start answer; while it waits every call carries `X-Unformat-Pending-Check-In`. The
  person sees "Saved on this phone, N waiting to send." over the app, "Waiting to send: ..." on the screen, and each
  answer once with OK. A phone that does not hold the person's sign-in key (This phone's "Sign-in key" row) refuses the
  own check-in and check-out at the tap, with or without signal, before any step, camera or fingerprint, and keeps
  nothing (b107); a check-in kept earlier and refused `phone_only` when sent is told "Not accepted: ... Nothing was
  recorded." and cleared (a check-out in its own words, b109). The sign-in key signs a document (check-in, walk, late
  save, decision) only when it is the one the sign-up names as this person's enrolled key; any other key record on the
  phone signs nothing, and a key the sign-up gives up (a new key asked for, or refused by the sign-in service) is
  deleted with its record (b109). Only the signed-in person's items are shown or sent; the sign-out question lists them before
  they are erased, with what waits outside the outbox (P370, `otherUnsent`: a kept site walk, the signed
  fences drawn on the map (read from the safe when the question opens), a sealed leave draft, site
  entry and exit times, the receiver's messages, how many chat messages (`ChatStore.unsentCount`; while chat is closed the number in `noBackupFilesDir/chat/unsent`, a count only; a chat sign-in that made a new, empty store notes 0 there), team marks and drawn fences refused for good; past the offline hours only how many); a key erase and another person erase them too, and so does `no_access`. An outbox that
  cannot be read (`Safe.read`: stored, but not opened by the open key; never a locked app) is never written over: a line over
  the app and the sign-out question say so, and `no_access` or `account_disabled` erases it uncounted; both take the kept site walk, the sealed leave draft and the signed drawn fences too (`Account.forgetUnsent`; a fence the server had refused goes uncounted), counted with the site times and the unsent chat messages that go at the same moment; the same person let in again before they read the count reads it once in the app (`OutboxStore.tellErased`). The question is read off the main thread (`unsentParts`, at most 5 s); until then "Sign out" cannot be tapped. **Not yet:** team face marking without
  signal (the next piece), sending while the app is closed, an offline check-out without the offline copies (b34),
  the correction (`self_correct`: a late save, but no screen calls it), and the ASK rows (leave, chat, mail, a
  manager's done on someone else's task) until the owner decides. Cleanup row 2.78. Only a phone shows the camera's step and the
  fingerprint question.
- **S7 on the outbox** (P214, contract 5222f136c096; `core` `Attendance` O44, `TeamOffline` X32, `Alerts`): the online
  signed own check-in also carries `device_captured_at` (the selfie's phone time) and `clock_offset_s`, signed, so a
  resend after a lost answer keeps the first time (the server holds it inside the cue's window). A team mark refused
  with `marks_final` beside `phone_not_attested` (only a final hardware verdict; never for a removal or the end of a
  role, which keep their own handling) is never sent again: the outbox says at once "<name>: this mark can't be sent.
  Mark the worker again.", and My team shows the same until OK is pressed; the mark itself stays stored (a server
  mistake must not cost real attendance) under a waiting mark's limits: hidden at the offline limit, deleted at the
  age limit on the true time, and wiped at sign-out, key erase or `no_access`. Google's `send_wake`
  (nothing in it but its kind) is never shown: while the app's screen is alive and unlocked it runs the sending after
  the same random 0 to 60 s as a network's return, so the phones of one site do not all send in the same second.
  A closed or locked app plans the background job on it (BG-1 below).

- **Sending while the phone is locked or the app is closed** (BG-1, b43; owner, Release 1, #225; MD, 11 Dec 2026:
  "the background send should work for each and every record"; the owner's contract 4aec240c266b, `send_token.py` on main;
  `core` `BackgroundSend`, path table J0-J20, L2-L6, N1, U1; app `SendSafe`, `SendJob`): the platform's own job
  scheduler (no new library, no new permission) runs one send pass when a validated network is there, after the same
  random 0 to 60 s as a network's return, and on Google's `send_wake` when Google's services are there (nothing depends
  on them). While a token is held for the person, every item the job may send has a send copy, exactly what it sends (a
  team mark's photos and a task step's proof photo included, never the words a screen shows), each in its own sealed
  file, only while it waits: it goes the moment it is settled or discarded. A copy too old, refused for good or not one
  the job may send goes for good (the open app decides); one made before a restart goes and is copied again by the open
  app. The job sends what the send-only token takes today: an offline own
  check-in and a team mark (`face_sync`; the open app sends it again under the same ID at its next opening to read the
  answer per capture). An offline check-out, `self_correct` and one's own task add / start / wait / done go once they
  carry their late signature; an online check-in or check-out and `save_capture` are not taken by the token, so they
  are never copied. Each goes with the token in `X-Unformat-Send-Token` alone (never `Authorization`, a
  cookie or the waiting check-in's header), asks `request_status` first after a lost answer (an answer to that question
  that cannot be read, from a busy server, a gateway or a hotspot's page, plans the job again, J8), follows Retry-After and
  the busy hold, and runs one at a time with the open app's sending. The token and the copies are sealed with a second
  key in the chip that needs no fingerprint (StrongBox where the phone has it; deleted when the chip did not make it in
  hardware, AES-256 and without a fingerprint; usable only after the first unlock since a restart). Every wipe takes that
  safe, its copies, its key and the job: sign-out, the lock's key erased or destroyed, a new lock key, `no_access`,
  `account_disabled`, and the server's ending of the sign-in (a sign-out for safety too). A refused token takes the
  token and every copy and stops the job until the next unlocked start asks for a new one. The job shows, reads and decides nothing and
  posts no notification; its answers are told at the next opening. **Not yet:** the late signature at save time (no
  save screen asks a fingerprint for it today), and the heartbeat (Phase 3). Cleanup row 2.83.
- **A backup for a lost approval alert** (P321 = b127, A1, A2, A4; the owner's field `alert_id`, P299; `core` `Alerts.missed`, `counted`, `kept`, `readAt`, `seqOf`, `unlisted`, `listedMarks`, `repeatKey`; app
  `WaitCheck`, `AlertCenter.checked`, `receive(once)`): with the app closed, the platform's job scheduler reads "what waits
  for me" (`waiting`) with the send-only token every 15 minutes (5-minute flex, no early retry) with a validated network
  (one missed while offline runs when the network is back), and once after Google threw this phone's pushes away
  (`onDeletedMessages`). Something new that no shown alert stands for and that was not in the last list read (by this
  check or by Inbox) rings once with the count only ("2 waiting for you") and stays on "Approvals: in the list"; a tap
  opens Inbox, and Inbox's next whole reading takes it away. The check never rings twice for the same thing: a late Google
  alert for a mark in the last list read is shown quietly, except `approve_on_phone` (P183: pressed on a computer just
  now), which always rings, and a document's next step (the same mark, a higher `seq`), which rings also when the first
  step's alert and removal were both lost. "Higher" is measured against the alert kept for the mark and against the time
  kept with the list, in `seq`'s own unit (microseconds of the **site's wall clock**, not UTC): for the check the FIRST
  reading that listed the mark (the answer's `Date` less the call's duration, in `bootstrap`'s `time_zone`; a later
  reading never raises it), for Inbox the row's own `waiting_since`. Not known (a list from an earlier version, no
  `Date` or one more than 2 minutes from the server time the phone expects, no zone, another zone since): it rings. What is new while the app just opened or its alerts are off is
  not kept as seen, so a later check rings; a removal that applied lets the document ring again when it waits anew. A "Several approvals"
  alert quiets nothing: it names no documents, so one whose own alert was lost still rings once, and that alert may be
  followed by one more ring.
  Nothing runs signed out, for another person, past the offline hours, without the lock's key, with the app open, or
  while the server asks to wait. A push sent twice (a server retry) shows once: by the server's `alert_id`, else by kind,
  mark and `seq`; one without either always shows. The plain entry is always shown from the push alone, before anything
  is fetched. Planned only while the server lists `waiting` among the send-only token's `calls` (P297): removing it there
  stops every phone's check at its next start.
- **Signed decisions** (S10, P217, contract e63c2e9a2173; joined onto the owner's main 7bb79a40: 2fcbbe845df8; `core` `SignedDecision` SD1-SD11, `app` `Decisions`,
  `AppKey.arm`): every verify, approve and pay the app makes (`SignedDecision.METHODS`) carries
  `X-Signed-Decision: <signed>.<signature>`, signed by the phone's app key (prefix `unformat-decision-v1`) over
  `user`, `method`, `request_id`, `body_sha256` (of the exact body sent; a decision's body is written with sorted keys),
  `signed_at` (the phone's clock with its zone) and `clock_offset_s`. The decision's own fingerprint question is the
  app key's: its match unlocks one signature, made right after when the body is known (no second touch); without an
  app key on the phone the lock's question as before, and the server refuses the unsigned decision in words. A Try
  again, a renewal's second try and a resend carry the same header: it is never signed again. A decision whose answer
  was lost, or that met no signal, a 5xx, a 429 or `in_progress`, is kept in the outbox with its header ("Approval
  saved on the phone. It sends by itself while the app is open.", no Try again) and sent by itself under the same request ID after
  `request_status` (an approved payment too, MD 11 Dec), told "Approval sent." (a whole sheet partly refused: "Sent. 1 worker was not changed. Read the sheet again.", the count only, P315; with a rejection in it and all done "Done: 1 approved, 1 rejected."; an answer that cannot be read is said to be unknown; core `SheetReview` S16); past the start answer's
  `decision_resend_hours` (B72, default 24) or on `signature_expired`: "This approval could
  not be sent in time. Please approve again."; with the reason `clock_ahead`, on every page that signs, the server's own
  sentence about the phone's clock instead (P372, `ClockAheadPagesTest`). `signature_used` asks `request_status`; carried out, the same call once
  more gives its first answer. Every signed body carries the revision the person saw (`revision`, `version`), so a
  late resend is compared by the server; `decision_too_old` or `stale_decision`: "This approval could not be sent in
  time. Open it again and decide again." (never signed again by itself). Zone calls are signed but never kept (the
  server keeps no request ID for them). b137: `busy` (another approver at the same moment) is never final: sent
  again by itself twice (2 s, then 4 s) with the same ID and header, kept in the outbox before the first wait (from the
  first `busy` on, a stopped app loses nothing; the server does one request ID once); in the outbox it stays and is sent again, never "Not
  accepted" (SD17). A kept decision decided first by someone else is told by its document: "Not
  accepted: Leave Application HR-LAP-0042 was already decided by someone else." (SD18). On the other approvals page an answer that cannot be read, or a failed
  check of an earlier decision, and on the attendance, team request and whole sheet pages a lost answer or `in_progress`, is checked with `request_status` by itself
  ("Checking by itself whether it arrived."), with "Try again" only when the server never got it or its first answer cannot be read either. While kept
  decisions wait and the app leaves the front, one plain entry says how many ("1 decision is waiting to send. Open the
  app to send it."; no document, name or amount), once more when a network returns if there was none when the entry was made, and once for each one 2 hours before its window ends
  (`DecisionReminder`, SD19; also for a decision kept only after the app left; silent as the app leaves and at night, 21:00 to 07:00; its count follows the outbox, and a silent job takes a decision out of it when its window ends; when all ended: "1 decision ran out of time. Open the app to see if you must decide again."); the app still
  sends them only while open (SD10).
- **Changes the server refuses late** (`SignedDecision.NO_LATE`, SD20 to SD23; the same list as API.md "No late
  resend"): roles, account access, settings, sites and shifts, block, lift, receivers, tablets, a number checked in
  person, a whole attendance sheet. Kept only `decision_windows.signal_seconds` from the fingerprint, on the time since
  boot; the page says "No answer yet. This must reach the company system within 2 minutes. When there is a connection, open this again and look before you do it again." and has no
  button (`heldWhere`). Every send is noted first (`OutboxStore.leaving`, called by `Account.noted`, also for a try after `busy`). Past them only `request_status` is asked (`OutboxStore.once`; a busy server again and again by itself, at most 5 minutes apart, or after the wait it names in `Retry-After`): made (or partly), not made, or could not be checked, naming
  the change (`Pending.about`: screen only) with one button "Open" (`changeTool`; only "OK" after a block, as a worker without a desk account is in no list of people). A phone's clock that is ahead (`clock_ahead`) is never "too late": `RefusalCodes` hands on no code, so the server's own sentence is shown (`Sessions.tabletSaid` and `PrivateNetwork.refusal`, with fixed sentences of their own, look at the code and that reason first; the reason beside another code changes nothing, `SignedDecision.clockAhead`). "Not made" needs `Pending.unsent` (no
  send left the phone whole) or 15 minutes after the last possible send. A call the server takes late one day: take it out
  of `NO_LATE`. The entry outside the app (SD19) never counts them, and never says that they ran out of time.

- **Contract 301c914b7eed** (#218 `ead47fb`, the test site since 2 December 2026): a check-in or check-out without a
  location is offered only at a "Poor GPS site" (`check_in_sites[].no_location_allowed`); elsewhere the page says "Turn
  on location to check in." (or out), and so does `location_needed`. There, a check-in without a location always takes
  the selfie with the live face check of oneself (`no_location_face_required`). Who marked an entry is
  `captured_by_name`, never an ID. An HR confirmation is listed once, from `waiting` (reason `hr_confirm`), with its
  `hr_confirmations` row attached by name. Re-registration is offered where the server's `team` row says
  `may_ask_reregistration` (contract 3a83b2c49787); a row without it offers it only to the worker's own supervisor or
  another team of the worker's department (then "The project manager is told").

- **Contract 3a83b2c49787** (#218 `3da0443`): settings read by API.md's table; a place older than
  `location_max_age_minutes` is read again before every own check-in, check-out and team mark (also after the selfie);
  every photo's long side at most `photo_max_side_px`; dates and times in the server's `date_format` and `time_format`
  (an ISO date keeps its year); after `key_unused_days` without an opening the person signs in again (counted by the
  time since the phone started; after a restart by the server's own time at the start answer, nothing kept shown until
  then if the phone's clock says too long; the server is told as at a sign-out). Without
  a start answer for `offline_lock_hours` nothing kept is shown ("Try again"; `LockRules.offlineDue`).

- **Offline copies for reading** (`core` `OfflineCopies`, path table OC1-OC13; `app` `KeptCopies.kt`; b34, MD 6 Dec):
  after a good, whole read of a covered screen, each answer is kept as received with the server's time of that answer,
  sealed with the data key in the safe's own file (`Safe.COPIES`, `Seal`), named by a hash of the signed-in user and
  the call with its arguments. Without a connection (never on a refusal, a failure or a sign-out) the screen shows the
  copy read-only under "No connection. Shown as of today, 10:42." with Try again, and its change buttons say "Needs a
  connection" and send nothing; the bar's numbers, alert removals, the team's last sync and the clock offset never come
  from a copy. Without a connection the bar's Inbox and Tasks numbers stay as last read live, drawn outlined in muted
  figures and said "as last read" (b120, P286). The frame's background readings of those two numbers keep their whole live
  answers as copies too, as the screens' own readings do (the same calls, the same user and the same checks).
  So the bar's background reading now saves the Inbox (and Tasks) list's offline copy under these same rules: the same
  user, the same checks, hidden after the offline hours, wiped at sign-out (b120, P286). Past `offline_lock_hours` (`LockRules.offlineDue`, the lock's own clocks) no copy is shown anywhere, also
  one already on screen, until the server answers again. Covered: Cockpit's attendance cards and those of its figures that are counts (never an amount: OC13, P141); Tasks (Mine,
  Team, a task page already opened); Inbox's waiting list and an attendance entry already opened; My attendance; My
  team's lists; HR's balances, leave requests, holidays and month; Sessions. Never kept: payslips and pay, photos and
  faces, request states, sign-up and number checks, the other approvals' details, a field named like a token or
  secret. At most 256 KB a copy and 2 MB in all (the oldest go). Wiped at sign-out, another person, the server's
  ending, a refused account and the key's erase (`Safe.wipe`); every write and wipe of the copies takes one lock, a
  copy and its list are one write, and a 403 or 404 takes that copy. Once the connection is back, a task page or an
  Inbox row opened from a copy is read again (Inbox: the live list) before anything can be changed or decided, and
  the Tasks day comes only from a live read.

- **Crash reports** (`core` `CrashReport`, `app` `Crashes.kt`; P150): an uncaught exception is written down as one
  report (the newest only) in the app's no-backup folder: the exception's class and its causes' and this app's own
  frames only, never a message; the app's version and build, the Android level, the maker and model. The next start
  answer of a signed-in person sends it once to `phone_app.api.report_crash` (its report ID is also the request's
  ID); it stays while it may still go (no answer, rate limited) and goes once refused for good. No crash library.
  Android 11 and later: a freeze (ANR, kind `anr`) or a native crash (kind `native`) of an earlier run, read from the
  phone's own record of how the app ended (`getHistoricalProcessExitReasons`, since the last one read, none from
  before a sign-out), becomes the same one report; a freeze carries the main thread's frames only (names and
  file:line, at most 40), a native crash only its first line. Every report names the screen on show by its fixed code
  name (`screen`, for example `COCKPIT` or `MORE.ATTENDANCE`). Low-memory and other ends are passed over: the server
  takes no kind for them.

- **Sign-in** (`core` `SignIn`, `app` `Account.kt`): the person signs in with the phone's own sign-in key inside the app
  (P82, below) or, in test builds, with their passkey in the **phone's own browser** (never a page shown inside the app),
  through the server's OAuth with PKCE S256 (a public client, no secret,
  scopes `all openid`). The browser hands back a one-time code through an **https App Link** (one host, one path,
  `autoVerify`; no private scheme). The link is believed only as the answer to the attempt this phone started: its
  `state` is compared first, it is used once, within 10 minutes (the server's code lives that long), and for one
  host and path; anything else is refused and nothing is sent. The code is exchanged for tokens, which wait in
  memory until the key is made and then live **only in the safe**. Then `bootstrap` (GET): who the person is, their sites,
  `settings` (through `settingsMap` and `AppSettings.parse`; yes/no settings arrive as "yes" and "no"),
  `settings_version`, `employee_name` and `role_word` (This phone shows "Name (Supervisor)", never the user ID; since
  our server PR S4 every other person a row names too, from `<field>_name` and `<field>_role_word`, `core`
  `Format.person`: "Meena (HR Exec)", the name alone without a word, today's words without a name: faces to check,
  captures, approvals' "Marked by", exceptions, face phones),
  `latest_app_version`, `latest_app_sha256` and `app_download_url` (a newer release: the app updates itself, P384; without
  the SHA-256 one line on This phone with the download address as text, never opened by the app), `has_mailbox` and `mailboxes` (Mail only with a mailbox), `contract` and
  `minimum_app_version`. An app older
  than the minimum shows "Update the app" (P384) and nothing else; an unknown `contract` lets the person in with one line
  that the server is newer. The three lock numbers are kept unsealed (the door needs them before the fingerprint),
  each the **stricter** of the kept and the sent value. Without a connection the app opens from the last start
  answer, kept in the safe.
  - Every call carries the token; a token about to run out is renewed first; a 401 gets **one** renewal and the
    call once more; a refused renewal (or a second 401) means signed out: the tokens go, the person's other data
    stays for them, the workers' faces too. A sign-out for safety by the server's ending codes (`refresh_reused`,
    `sign_in_ended`, `sign_in_expired`; b93, MD 11 Dec 2026), at the renewal or on the call after it, takes the
    downloaded workers' faces as well (the existing withdrawal, `FaceKit.withdraw`); unsent check-ins and other unsent
    work stay. A 401 with `account_disabled` (DA-1; in the body, or in an `X-Unformat-Code` (S2, DA-2),
    `X-Error-Code` or `WWW-Authenticate` header; a header only on a 401), first or after the renewal, gets no renewal: the account is switched off, and its
    copies, grants, faces and unsent work go (while locked, the unsent work at the next opening, counted). A write's
    401 without a code is checked once with a read of the start, whose code decides. No answer to a renewal keeps the sign-in. One
    renewal at a time.
  - **Sign-out** (More → This phone, or the stuck sign-in screen; one dialog: "Sign out? Your private key and your
    data on this phone will be erased." with "Sign out" and "Cancel") first tries once, for at most 5 seconds, to send
    the test reports that wait (P331; no try with none waiting, or from the stuck screen or while locked). It is marked
    on the phone's storage before that, so an app closed meanwhile is wiped at the next start of its process, before any
    screen, job or alert, with nothing sent (the server is then not told); a mark the storage refuses: no try, wiped at
    once. Then it wipes, before anything else is sent: the attempt in the browser,
    the fingerprint key with its locked data key and misses, the safe whole (tokens, start answer, test note), the
    open app, every alert and the reminder, who was signed in and the kept lock numbers, Data trace, the unsent
    leave form and new task with their request IDs, the test reports not sent, the kept site maps, and the settings in use. The person then reads only "Your
    sign-out is successful. Your private key and data are erased." Then, best effort and never shown, the server is
    told (the alert address removed, then the token revoked). Not wiped: the two Outdoor switches,
    the text size, whether the battery question and card were answered (P334), and whether the page about alerts was (P382).
  - **An interrupted or failed sign-out wipe (P323):** a note is written before the first step and removed after
    the last; a wipe stopped half-way (the app killed, the phone switched off) is finished at the next start, before
    any screen, job, alert or receiver can use the account. Each step is caught: a failing step never stops the others
    or the app's start, and the whole wipe runs again at the next start and before any new sign-in. A key the phone's
    chip does not delete, still lists or does not answer about is a failing step too. While it is not
    finished the person reads "Sign-out is not finished. Close and open the app to finish it.", nobody can sign in, the
    sign-up sends no request and spends no invitation, and the background send job sends nothing. If the storage
    refuses the note (full), the file of the kept copies, the opened files and the kept site maps (P298) are deleted first to make room; if it still
    refuses, every step runs, nobody signs in on that run, and the note is written after the steps, for the next
    start. Refused then too with less than 1 MB free (`Account.storageFull`), the person reads "This phone's storage
    is full. Free some space, then come back to this app to finish signing out." in place of the first sentence. Known
    limit: refused then too (or the app stopped before then), closing the app ends the retries, unless the
    sign-out's mark (P331) is on the storage: a wipe with a failed step keeps it, and the next start runs the wipe and
    counts. What could not be deleted stays until another person signs in: the safe sealed with its key deleted, the plain account file (name,
    user ID, lock numbers) as it was.
  - **The erase button (P323):** a wipe that failed at three starts of the app's process (`Account.finishWipe`, the
    count beside the note, written before the wipe runs) puts `EraseActivity` in place of the app: one button, one
    question, then Android's own `ActivityManager.clearApplicationUserData()`, which ends the app. The wipe is still tried at every start. A count the
    storage refuses: the page comes 24 hours after the last write of the note's file, or of the account's file
    with the sign-out's mark (P331) while there is no note (a failed wipe writes that file again but keeps its time);
    that mark alone counts a start too. Refused by Android: the
    block stays. From the fourth start on the app waits five seconds for a wipe that hangs, then shows the page. An
     alert, a due reminder, the entry for decisions waiting to send (P319: one already shown goes), a new delivery address, a site crossing, a text message and the send job ask `Account.wipeDue`
     (or `signOutDue`, which asks the mark too) first and do nothing. A note the storage refuses: the wipe runs
    again each time the app comes back to the front (`MainActivity.onStart`), as long as this run lives.
  - **A different person** signing in on a phone that holds another's data: the same wipe, first. The same person
    again keeps their data.
  - The path table (30 rows, one test each) is at the top of `core` `SignIn.kt`; `SignInTest` checks the rules,
    `AccountTest` plays every row against a pretend server.
  - **Not tested until the server's sign-in client exists on the test site (P105 part 4):** a real passkey sign-in,
    the App Link's verification on a phone (Chrome and Samsung Internet), the gateway with the app's own token,
    revoke, and how long the server's tokens and the browser session last.

- **The app updates itself** (P384; `core` `SelfUpdate`, whose path table lists every way in and out, and `UpdateWords`, the
  owner's agreed sentences; `app` `AppUpdate.kt` the download, the checks and Android's installer, `UpdateCard.kt` the card,
  its buttons and what goes on by itself). When `latest_app_version` is newer and `latest_app_sha256` is there, a card on
  Cockpit and on This phone offers "Update now" and "Later" (back the next day; This phone keeps it). Below
  `minimum_app_version` the page "Update the app" has the same update, without a way around. Without a SHA-256 the old line
  with the page's address stays.
  - **The file** comes from `/app-download/app.apk` on the build's own server only (never an address from an answer, no
    sign-in token, no redirect, the app's certificate rules), into the app's own no-backup folder, going on where it stopped
    after a lost signal or a closed app. On mobile data only after a yes.
  - **Before Android gets it:** the owner's SHA-256, the same package, the same signing certificates, a higher versionCode; a
    file that fails one is deleted. The bytes given to Android's installer are hashed once more while they are given.
  - **Work not sent yet** goes first; after a minute the person is told that at least so many things wait, and decides
    (`unsentForUpdate`: the outbox's items and each kind of `otherUnsent`, P370, so one of them may stand for several).
    While the app is locked most of it cannot be read: then the last count seen, or the send copies with what is known
    without the key if that is more; nothing can be sent either, so the question comes at once.
  - **A release refused for good** (`SelfUpdate.FOR_GOOD`) is remembered by its SHA-256 (with the reason and the Android version,
    beside the display settings, gone with a wipe) and not loaded again; its sentence stays, without a button. A required
    release that was unreadable or did not work on the phone is offered again after OK (`SelfUpdate.forGood`): that may have
    been a passing problem, and the page "Update the app" has no other way on. A release that passes every check after all is no
    longer called refused. After a file that was not the owner's,
    "Try again" asks for the start answer first (`Account.askUpdate`).
  - **Nothing opens by itself:** Android's settings page and Android's question come only after a tap. An update erases
    nothing. The app downloads only while Android lets it run (no background permission); it goes on when it is opened again.
  - **One big file at a time** (lane 4): the update gives the place up at the next megabyte when another file waits, and goes
    on from there; while it waits itself, its row and "Stop" stay. A sign-out or another wipe ends it and deletes its folder.
  - **The private network:** a phone that has not joined it loads the file all the same: exactly GET `/app-download/app.apk` is
    exempt from the hold (`PrivateNetwork.publicFile`, core row PN25; decision P384), with no sign-in token and every check of
    the file unchanged. Every other address and method stays held. A joined phone loads it through the node; after the app's lock, or before the join is done, over the public address.
  - **Limits:** a locked app cannot ask for the start answer again; with the Cockpit module off the card is only on This phone; a locked app on the page "Update the app" with no
    release to offer asks the server again only after it was closed and unlocked.
  - **Never tried on a phone:** the install itself, Android 9 to 12 reading the file's certificates, the makers' own
    installers, a phone that closes the app when "Allow from this source" is switched on.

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
  **The real chat's seam, without the library** (b39, `core` `ChatConnect`, `app` `ChatLink.kt`; plan of 6 Dec): the
  chat connection trusts only ISRG Root YR and X1 (backups X2, YE; `res/raw`, the phone's own store off); chat runs only
  when the person has it, has a chat name, the phone is 64-bit ARM, the app is open, within the offline hours and the
  roots are exactly the four; the chat session and the store's key only in the safe; the store in
  `noBackupFilesDir/chat`, closed on lock, deleted with every wipe; the chat sign-in's address and return checked
  (PKCE S256; an https return in real builds). **The library** (`sdk-android` 26.11.17, MD 8 Dec; arm64 only;
  `MatrixChat.kt`, the one file that may use it, with the uniffi workaround, cleanup 2.85): sign-in through its own
  PKCE round (`MatrixSignIn`), then reading only (phase 1, cleanup 2.86); its own TLS with the four roots; a refused
  certificate says "Chat cannot connect safely. Update the app." (or the wrong-clock sentence, C22). The chat server,
  issuer and client ID are private build values (`erpChatServer`, `erpChatIssuer`, `erpChatClientId`), empty by
  default: chat shut. **Wired** (b60, P1b): while someone is signed in, the Chat place is `ServerChatScreen.kt` on `ChatLink` (the gate's sentence, "Sign in to chat" through the library's round, walked inside the app (P392, below), or the chat screen); it is drawn again when the library says spaces, rooms or messages changed (no timer asks the server); a read that failed is tried again after 30 to 60 s only while Chat is in front; chat's client closes with the lock. **Sending text** (P1b phase 3): through the library's own send queue (kept in the sealed store, sent by itself when the signal is back), where the room's power levels let the person write; "Waiting to send" while queued, "Not sent: the message did not go through." when the library gave up, with "Try again" (the same transaction) and "Delete". The person's chat name is the start answer's `chat_name` (S3, CH-T2; `ChatConnect.chatName`, C23): none from a server without it; Chat is still a place of test builds (`Place.CHAT` test-only) and of the phone test's release (P387), not of a production release; without a name every build says "Your chat name is not set yet. Ask the admin." (P392) **Chat alerts** (P73, phase 4): while chat runs, the phone's Google address is registered with the chat server as its pusher (kind `http`, format `event_id_only`: the alert carries IDs, never a name or a text), each time chat starts (the person opens Chat after an unlock) and when Google gives a new address while it runs; a call that fails is made again up to 5 times over about 15 to 30 minutes while chat runs; a new round begins when the network is back (after the 2 s and the random 0 to 60 s of everything that waits), at "Try again" on the Alerts screen and at chat's next start. The alert gateway's address and the app's ID there are private build values (`erpChatAlertsUrl`, `erpChatAlertsApp`), empty by default: no pusher, chat works as before. The chat server calls the gateway, the phone never does. Every wipe of chat with the app unlocked (sign-out, another person, the ERP or the chat server ending the sign-in) reads the session first and afterwards, best effort and on a thread of its own, removes the pusher and ends the chat sign-in (`ChatStore.goodbye`, C24); without signal, or locked, the server is not told and what still arrives is dropped. Nor is it told when the key is erased, after five misses or for a new fingerprint on the phone (`PhoneLock.erase` empties the safe first), when Android clears the app's data, or when the sign-in ended because it was unused too long (chat is not wiped then: the pusher stays, and what arrives is dropped). The safe is never read while the chat store's lock is held: the app's lock takes the two the other way round. How a chat push is read and shown: "The normal alerts" below. **Must-fixes before wiring** (b60, P1b phase 1): a read that fails (one space, one room, the whole hierarchy) is skipped and the last structure kept; one job makes and takes down everything of the library, so closing while it opens leaves no sync running, and the next client opens the store only after the last one closed it; every wipe (also `no_access`) deletes the store folder only once the client closed it; the store's key exists before the chat sign-in opens the store; every native object handed over is closed; the library's certificate refusal is read from its own error class (cleanup 2.87).

- **Tasks** (`core` `Tasks`, `app` `TasksScreen.kt`, `ServerTasks.kt`), the owner's team tasks (`team_tasks`, #218 ead47fb,
  which the test site runs): Mine (overdue, today, this week, later, to confirm, given by me) and Team (the board, for
  supervisors and above, overdue first); a task's page read from `task` with its state, people, what finishing needs
  and its history (or "The history of this task is not shown to you." where the server hides it); only the actions
  the server's `can` list offers, each with what it does, a reason or note where needed, signed with the fingerprint
  (small steps on one's own task only when B50 says so); a new task, always with a due date, today or later. **Live
  in a real build** while someone is signed in: `mine`, `board` and `people` are read whole or not at all (a damaged
  answer is "could not be read", never an empty list); `act` and `add` go through the Saver with one request ID each
  (argument and `X-Request-ID`), kept in memory for Try again after a lost answer, a server failure or `in_progress`,
  so the server does it once (`repeated: true`: "done only once"); a refusal by the rules (HTTP 200 `ok: false`) is
  refused by its code, never saved. Names come from the server; a mail address is never shown. Path table R01-R92.
  A task that needs a file is finished with a photo of the work taken in the app (`ProofCamera.kt`: the rear camera,
  no face check, in memory only, a screen no screenshot shows), sent as `act`'s `photo` with the same request ID; without
  signal the step is kept in the outbox and its photo in its own sealed file (`ProofPhotos.kt`, at most 40 or 80 MB),
  sent by itself with the same bytes (R90, PP1-PP5); the photo taken is shown on the step's page. b112 (R7, R91, R92):
  beside "Take a photo", "Choose a file" opens the system's file picker (JPEG, PNG and WebP while the server takes no
  PDF; no storage permission), the file read into memory (at most about 3 MB, else said) and sent as the same `photo`
  data URL; a file that is no picture is refused on the phone before the fingerprint, and a kept proof refused later
  as `bad_value` is told the same: "The company system takes only pictures (JPEG, PNG or WebP) as proof for now". No
  task says "finish it on the web" any more. "Finished tasks" (in the Team
  view "Finished in your team") lists `finished`, newest first, 50 at a time with "Show more"; a task opened from it
  goes back to it (R88, R89). Test builds without a server keep
  the stand-in (`TasksPreview.kt`). **Drawn to the owner's design of 5 December 2026 (group D):** the title with a
  "New task" capsule beside it; Mine | Team as one segmented switch; the filter chips All, Overdue, Today, To confirm,
  48 dp high (the design's 32 to 40 is below our rule; no "Done" chip, since the server sends open work only); each
  task a card of 56 dp or more with the whole title (as many lines as it needs), the status pill at its right and under it the
  project, the due date and the person; section headings in words, never in capitals; the task's page as one grouped
  card with its pills (how urgent it is, its state where that says more, its kind, its priority), the title, "Given by
  A → B", where and when, the description, what finishing needs, then "What happened so far" and the server's buttons
  (the design's "Cannot finish" and "Send back" are not server actions; its action sheet stays a page, since a sheet
  opens its own window outside FLAG_SECURE); the new task as one grouped card with "Today" and "Tomorrow" chips over
  the day-by-day buttons (no date-picker dialog: a second window with Material's own sizes and colours); the locked
  unanswered task shows its request ID. Titles 17, headlines 24 (the theme's own); 16 dp margin on a phone, 24 from 600
  dp; from 840 dp the list stays at the left (40%) and the open page is at the right. The words on buttons and fields
  stay ours ("Add", "Back to the list"), as the fingerprint question and the other screens use them. **The delta of 5
  December:** "New task" is a filled 48 dp capsule beside the title; the filter chips are hidden only when they could
  not narrow anything (every task in view is in one bucket: each chip would keep all or none); each task card has a 44
  dp icon tile (not above a font size of 1.3); under the list one muted line that counts the tasks shown above it, each once, for the chosen chip ("3 open tasks.") and a centred tonal "Read it again" pill (48 dp high,
  180 dp wide or more) in place of the full-width outline.

- **HR** (`core` `MyHr`, `app` `HrScreen.kt`), under More: leave balances, "Ask for leave" with its rules and plain
  refusals (dates, half day, holidays, overlap with my own requests, balance, reason length), my requests and
  cancel (confirmed first, signed), my attendance this month, payslips (net pay through `Money`, hidden until
  "Show", forgotten when the page is left), holidays. The unsent form and its request ID survive leaving HR; a new
  ID only after the server accepted. Nothing to sign without a connection. **Not live:** the stand-in
  (`HrPreview.kt`, test builds only) sends through the real `Saver` to a pretend server. Missing on the server: a
  the request ID for leave (the real HR sends online only, see below).

- **HR, real** (`core` `HrRead`, `LeaveSend` in `MyHr.kt` with rows LS1-LS6, `app` `ServerHr.kt`), under More while someone is signed in:
  my leave balances (`hrms.api.get_leave_balance_map`), my requests and their states (`my_leave`, the owner's P237,
  50 at a time; "Show older requests" reads the next page while `more`, R5; a server without it: Frappe HR's
  `hrms.api.get_leave_applications`, the newest 50; which server has the leave calls is read from the start
  answer's contract, LS7: b0a2a89e096e or one newer than any known), my attendance by month (`my_attendance`; when its newest 100 stop
  inside a month, that month and up to 24 earlier ones are read by `month`, R3; a server without `month` says "Older
  check-ins of this month are not sent to the phone yet"), holidays (`hrms.api.get_holidays_for_employee`; weekly days
  off are not in it), payslips (`frappe.client.get_list` on Salary Slip, only rows of my own Employee ID, P144) and
  pay and bank details (`custom_hr.pay_privacy.my_pay_details`). Payslips and pay are read only when their page opens,
  hidden until "Show", the account number masked to its last 4, and forgotten when the page is left. Each part that
  cannot be read says why (no connection, signed out, not allowed, not offered, server failed, unreadable) and never
  shows as empty or zero. **Asking for leave and cancelling (R1; P145 with the owner's P237, contract b0a2a89e096e)**
  while the admin's `leave_apply` is on: the shared leave form (kind, days, half day, work from home, reason) sends
  `leave_apply` with its request ID (never the employee or a leave approver: the server takes the person and the
  Employee's own approver); "Cancel this request" on one's own Open request sends `leave_cancel` with the `modified`
  read; both only on a server with the leave calls (else the off sentence). The request being sent is sealed in the
  safe first with when it was made (and the clock offset when the clock is trusted); after an app stop it joins the
  outbox by itself at the next start under the same request ID and time (never one still on its way), and only when
  the outbox cannot take it does HR offer Try again or Discard. A send without an
  answer is kept in the outbox as a late save (`made_at`, `clock_offset_s` inside `payload`;
  core Outbox C51, C52) and sent by itself, done once; without a server time it is Try again under the same ID. Each
  refusal code has plain words (the work-from-home ones too); Frappe HR's own refusals are shown in its words. A kept
  request is cleared only by a code the server named or a refusal in Frappe's own frame (a 403, 404, 409 or 417 with `exc_type`
  or `_server_messages`); a gateway's page, a proxy's refusal or a code-less conflict keeps it. Approved leave: "Approved leave can
  only be cancelled by your leave approver or HR." `leave_apply` off: "Leave requests in the app are switched off by
  your company. Ask HR." (R2). No sentence points to the web. Not yet tried against the test site (P237 not merged).

- **Files, project files through the ERP** (Drive plan of 6 December 2026, door A; the owner's `file_links` at ad5f1c32; `core`
  `DriveFiles` with its path table DF1-DF28, `app` `ServerFiles.kt`, `FileOpen.kt`), under More, Work, while someone is
  signed in and `modules` holds `drive`: the projects and the folders of the person's own sites (`places`), a folder
  (`drive_store.api.files`), one file (`details`) and its bytes (`fetch`), all with the ERP's own token at the ERP's
  own host. A file opened is written to `filesDir/drive-open/<random>/` and used only after its length and the
  `X-File-SHA256` the server sent match; pictures and PDFs show inside the app (Android's `PdfRenderer`, no
  library); any other kind goes to an app the person picks through the app's own FileProvider (not exported, one
  folder in its paths, a read grant for that one opening, taken back on return); a file the server marks
  `sensitive`, or that is an app to install or a script (`.apk` and the like, DF22), opens inside the app only (owner, DR-4). `sensitive` is a word match on the server (the admin's
  `sensitive_words` in the file's name or folder) and can miss a private file, so it is the least the app does, never a
  proof that a file is safe: a `details` answer without the flag is unreadable and nothing opens. The file is deleted on return, when Files is left, at lock (also while the
  app is out of sight), at every start and in every wipe. Nothing is kept for no signal (the screen says so); a certificate the app refuses, or a wrong date on the phone, says so and is never "no signal" (DF21); a file
  over 20 MB on mobile data is asked about first. Share makes a link (`make`, one request ID per request) and sends
  only its text (name, address, validity) through the share sheet, never the file; My links (`mine`) lists them and
  withdraws an open one (`revoke`, asked once); links put in chat (`inside`) are listed apart and never sent on (DF23). Pictures are decoded as a scaled-down copy however large they are (R26), PDF pages capped likewise; plain text
  and CSV show inside the app as text, a page at a time (DF24). **A large file in parts** (b115, R27, the owner's
  `fetch` with `start` and `version`; DF25-DF30): when `details` answers `part_bytes` and a `version`, the file comes part after part
  into its private folder, each part checked (its start, the file's size and version, its length and `X-Part-SHA256`)
  before it is added, then the whole against Drive's SHA1 from `X-File-Checksum` when Drive gives one; a lost signal,
  `rate_limited`, `drive_unavailable`, 429 or 5xx waits (2, 5, 15, then 30 s) and goes on by itself from the first byte
  it lacks while the page is open; `file_changed` or `part_invalid` starts again from `details` (at most 3 times);
  `too_large_for_parts` is said before anything is fetched, and so is a phone without room for the file and one part
  more (also when it fills up on the way; Android's StorageManager count, the file system's own when that call fails); Back or leaving Files stops the part on its way and asks for no more, and
  nothing stays; a restart that brings a larger version on mobile data asks again. An older server without
  `part_bytes`, or a file without a `version`, keeps the whole-file fetch. Office files are not shown yet (an office preview waits for the owner, R28); no Drive sentence points to the
  web or a computer. **Not yet:** the person's own Drive files (door B, waits for the owner),
  files in chat (`chat_link`, `chat_upload`, `chat_file`: the rules DF16, DF17 are in `core`, the screens wait for
  chat), mail links, ERP record attachments, a link's download record (`record`). Not yet tried against the test
  site or on a phone.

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
  **Our own JMAP reading, rules only** (b61 phase 1, `core` `Jmap`, path table J1-J30; no library): the session is
  believed only when its addresses are https on its own host and its mail sign-in is one of `bootstrap` `mailboxes`;
  every mail account it lists is shown (shared mailboxes). One request per refresh (`Mailbox/get`, `Email/query`
  newest first without a total, `Email/get` by result reference, list fields only, always named); later refreshes ask
  `Email/changes` from the kept state, and when that cannot be told only the newest 100 are read again. A mail's text
  only when opened (64 KB, then "Show the rest", asked first on mobile data, a full phone said as such, Back stopping it before the next part: each text part's own file kept in a private folder while the mail is shown and read a page at a time in its charset, never whole in memory; an HTML-only part made plain text from its first 2 MB, J36), never its HTML parts or pictures; attachments listed, fetched only on
  a tap. An inline picture in the text is left out; an HTML-only mail is turned into plain text in `core` (no web
  view, nothing loaded); attachment names are cleaned; an answer past 2 MiB says to try again, then tell the admin; the mail
  types never print their contents in a log. The mail sign-in's rules (`MailSignIn`): the webmail's own client, PKCE S256, scopes `openid email profile
  offline_access office_mail`, return `/mail-signed-in` on the ERP's host.
  **The mail sign-in** (b61 phase 2, `app` `MailLink.kt`): a second sign-in with the same sign-in service as the ERP's,
  walked inside the app (P392, below), its return read and never opened; it is finished only for the person who started it, within
  10 minutes, and only while the app is open. The pair, the session and the kept recent mail live in their own sealed
  file (`Safe.MAIL`), renewed one at a time with the new renewal stored before it is used; a refused renewal or a second
  refused access ends mail only. Mail is emptied with every wipe (sign-out, another person, the key erased or made
  anew) and with any ending of the ERP sign-in, `account_disabled` and `no_access` too, all through `MailLink.wipe`:
  every write of mail checks the wipe count under the same lock, so a call on its way never undoes a wipe. A return
  while the app is locked exchanges nothing and keeps the attempt; a pair that cannot be kept is revoked. Mail calls
  go through `HttpTransport.mail` (the mail host only, the same trust roots, 2 MiB, 40 s in all by `CallLimits`). The mail values (`erpMailClientId`,
  `erpMailSession`, `erpMailLinkPath`) are private build settings, empty in git; without them Mail says it is not set up.

  **The real Mail** (b74 phase 3, `app` `ServerMailScreen.kt`, `core` `Jmap` J31-J34; test builds and the phone test's release (P387) only until ML-2): in a
  build with the mail values, More's Mail asks the gate first every time (locked, past the offline hours, signed out of
  mail: nothing kept is shown), then offers "Sign in to mail" or the list: the person's mailboxes and folders as chips,
  Received first, new mail said in words, the kept list without signal with a line that says so. A mail opened is read
  then and never kept ("Show the rest" for a long one, R24). Attachments: a picture, a PDF, plain text or CSV of at most 100 MB opens inside the app
  (`InsideView`) from the opened-files folder and is deleted on Close, when Mail closes, at lock, at start and in every
  wipe (over 20 MB on mobile data asked first); any other kind is listed with its name and size, "The app cannot show
  this kind of file yet.", and is never fetched or handed to another app. Mail reads again
  every 60 s while shown, after a mail alert and on "Read it again". Mail is kept off screenshots and the recent apps; an attachment is shown only when its first bytes are its kind's; the gate is asked again the moment the offline hours end. Reading only: no read marks, no writing yet.

- **Cockpit, the first place** (`core` `Today`, `app` `TodayScreen.kt`): cards made by one rule from what the server
  says exists for the person, never from a job title: my attendance, my team, returned to me, waiting to send, to
  verify, to approve, face queue, access requests, my sites, faces missing, my requests, chat, mail. Only what
  applies is shown; counts only, never a name, an amount or a message (what Today knows holds no free text from
  the server at all); a deadline today (or a missed one) comes first and
  says its time. One status line (up to date, no connection with the age of the numbers, a phone clock that is off), and
  "nothing is waiting" is never said when a check failed (the failed check is named) or without a connection. A card is a button only when
  its screen exists. **The page (design stage 2):** the first row as the owner's picture of 5 December 2026 has it:
  a small muted line (the site and the date) over the title "Cockpit"; at the right, 48 dp round buttons: the
  account button (dark green, the signed-in person's initials from the name the server gave at sign-in, a person
  glyph without one; it opens More, where signing out and This phone are) and, left of it, the QR button for signing
  in on a computer (the owner wants it seen, 5 December): where the route is offered it opens "Sign in on a computer";
  where it cannot run a tap shows only a notice with why (a build without a sign-in host: "Sign in on a computer comes
  in a later build."; a tablet; a phone without Bluetooth LE advertising): a 28 dp rounded card with a 44 dp tile and the heading "Computer sign-in", that sentence and one 48 dp "Close" capsule, as wide as the card from 1.5 times the phone's font
  size; cleanup row 2.74). The first line is one line where the site and the date fit side by side, and neither is ever cut; the date
  ("5 Dec 2026") never breaks; "Cockpit" is 24 sp; the QR button is 48 dp with a line, the account circle 44 dp in a 48
  dp slot, 8 dp apart; from 1.3 times the phone's font size, and wherever the site and the date do not fit beside the buttons, the line is over the title and the buttons, at the page's
  width (with more than two lines of sites it is under them, so the buttons stay at the top); where the two do not fit side by side the site takes the lines it needs and the date goes on its own line under it (tested on 360 dp, and at double font size on 411, 360 and 320 dp). The notice is 340 dp wide at most on a
  phone and 400 on a tablet, over a 64% scrim, and scrolls. Under it "Online" or "Offline" (a pill of 36 dp or more) and the
  status line at 15 sp. The page's clock moves on every minute: the date turns at midnight and what is due
  that day becomes urgent without a new reading. Then
  **the green card** (the owner, 5 December 2026: the design's C1 shape and size, nothing more; compact since the delta
  of 5 December: about 190 to 200 dp, 22 dp corners, 16 dp padding, the chips at the right of the label on the same
  line, the figure 30 sp, the pill 48 dp), the one dark card,
  only when something needs the person: a short label, the total as the big figure ("20 waiting"), one summary line of
  the two kinds, the most pressing first (a kind due today or already, then to decide, then to verify: "8 to decide,
  the oldest 2 h · 2 to verify", "12 to verify, due 23:30"), the chip "! 12 urgent" for decisions due today or overdue,
  and one white pill as wide as the card, "Open Inbox". **One number per thing (b125, seen on the Samsung 17 Dec):** the
  card counts exactly the rows the bar's Inbox number counts (core `Approvals.counted`), so the figure, the line and the
  bar never differ. An entry returned before 1 December (R9, HR closes it) and a rejected team entry (P159: the day is
  not counted, the project manager reviews it; the supervisor corrects nothing) are never counted and never make a card;
  they stay in Inbox and My sent records as information with their state word. What the card holds follows from what
  the server gives the person, never from a role's name: a verifier what to verify, an approver or a manager what to
  decide, HR both. Its label says "Waiting for fingerprint" only when everything counted is decided with the
  fingerprint on the phone (an entry to approve or verify, a day HR may confirm, the other approvals the phone opens);
  an away-day incident or an HR row the person cannot confirm make it "Needs you now". Never an amount, a name or a
  title: those are inside the place it leads to, after the fingerprint. The pill signs nothing. Nothing needs the
  person: no card (the status line says "Up to date."). Without a connection the card keeps the count the bar keeps and
  says "· no connection, as last read". A list that could not be read: the card stays under a plain label ("Offline"
  without a connection, "Approvals" with one), without a number, with "Try again", and the unreadable list is said
  there once. In the night look its line makes it stand off the dark page.
  Then **the attendance cards** ("Your attendance today"; "Crew Attendance" with marked / total once, as the figure,
  "Marked so far." with the state beside it, a bar and where it leads), **Tasks Today** (the card's own title with the bar's number; one row per kind:
  overdue, due today, to confirm; counts only, never a task's words, the owner's decision of 5 December 2026; no
  mark that looks like a box to tick; one tap to Tasks) and the other cards. Titles are 17 and headlines 24 on
  every screen, as the design has them; a capsule that names
  where a card leads is 48 dp high. The cards are 12 dp apart (the delta of 5 December), the figures 20 under them. A phone has a 16 dp margin, a tablet 24 dp from 600 dp of width, and from 840 dp two columns: the green card and the person's own day at the left (40%, the owner's split; the design has 45), the crew, the tasks and the figures at the right (60%). Signed in, the
  frame reads the server's Inbox list and the person's own tasks (`mine` alone, never the team's board) once for the
  bar's numbers and hands the same readings to Cockpit, so the vault card and "Tasks Today" always say the bar's
  numbers; Cockpit reads neither itself. They are read again when something arrives, when the app comes back, after
  Inbox or Tasks was open (a decision there may not have been read back before the person left), when the day turns
  (tasks are counted on the server's day of their reading) and at "Try again", not on every return to Cockpit; a
  person without Inbox or Tasks causes no reading of them; what is kept is one sign-in's. Left out of the design for want of server data: the queue of unsent work, the warning across
  teams, the count of face captures and the time of the last reading. **The stand-in** (`TodayPreview.kt`) has made-up days for seven roles and six situations, chosen from a strip
  of capsules under "Test build data", in test builds only; nothing is asked from a server.
- **Cockpit's figures, real** (`core` `Cockpit`, `app` `CockpitCards.kt`; P150): signed in, Cockpit shows the
  person's Number Cards from `phone_app.api.cockpit_cards`, each figure read live through the card's own call as the
  person (ERPNext's permissions count it), money with ₹ and the Indian grouping; only a count is kept, as an offline copy for reading (b34, OC13). A card without a screen
  of its own opens its list in the app (R20, MD 13 Dec 2026: everything in the app; `core` `DocLists`, `app`
  `DocListPage.kt`): its document type with the card's own filters, exactly as the figure counts them, read live as
  the person through `frappe.client.get_list` (never kept), 20 rows at a time with "Show more"; a row opens the whole
  document (`ApprovalDocumentPage.kt`, kept off screenshots). The card's filters go on exactly as they came (a list or an object, ordered with `name` last so pages never repeat a row); a card with unreadable filters, a child-table card, or a type with the app's own place (attendance for someone without Inbox) shows its figure only. The admin sees each card the phone cannot show with the
  server's `skipped[]` reason in words (R22); anyone else is told the admin can see why. No card points to the web; a
  figure that cannot be read says so on its card only; the figure itself is never read through `frappe.client`. Each figure is a row of 64 dp or more (the delta of 5 December): a 44 dp tile
  with the card's own icon (an hourglass for the entries waiting for the engineer, a ticked sheet for those waiting for
  approval, a person for incidents, the Cockpit tiles for the rest), the bold count (20 sp), one line of words and a
  chevron; a row that opens Inbox or its list says "Opens Inbox." or "Opens its list." to the screen reader only (the
  chevron shows it); a card whose document type is no name has no list, says so and is no button. The hourglass is chosen from the server's fields only (`Cockpit.withEngineer`, K7: a
  Field Attendance Entry card with an "=" filter on `state` for the engineer's state), never from the label's words. A
  figure of zero stays in its place as one quiet 48 dp row in the muted ink, in the admin's own words ("<label>: 0";
  money as money) with a chevron and opens what its card opens. A real build has Cockpit only while someone is signed in. One rule
  (`Approvals.lead`) says where a document type opens in the app, for a Cockpit card and an Inbox row alike: a
  Field Attendance Entry in Inbox, a Presence Incident in the Away-day incidents tool for a person who has the tool (never the web, no browser;
  a person without it gets the card's list), a Field Attendance Exception in the Attendance exceptions tool likewise.
- **People in HR** (R29; `core` `DocLists` L4 to L7, `app` `DocListPage.kt`): under More (group Work) for HR and the HR
  Head only (`Access.hrArea`, from `bootstrap` `hr` and `hr_head`), only with the server's part. Search by name or ID
  (the person's own `%` and `_` are letters, never wildcards), 20 at a time with "Show more"; a person's page lists
  their leave requests and their submitted attendance days, each read live as HR through `frappe.client.get_list`
  (ERPNext's permissions decide every row; a row of another employee makes the list unreadable), never kept, every page
  off screenshots. HR's decisions are the approvals already in Inbox (one tap) and Attendance exceptions; HR's other
  changes to these records are not in the app yet (cleanup list).
- **Read one personal record** (owner and MD, 27 December 2026; `core` `PersonalRecords` OR1 to OR11, `app`
  `PersonalRecordsScreen.kt`): under More (group Work) only for who the start answer names (`answers_personal_records`: the
  owner, and an HR Head who is no administrator; `Access.personalRecords`), never worked out from a role. The page lists the
  administrators' questions about one record (`personal_api.owner_data_list`, read live, never kept). A question's page
  shows who asks, which record, whose it is (or that the name is not shown), why, and for how long, all before the
  fingerprint; when the server says that this person is not told (`person_is`: has left, or is the one who asks), that too.
  The app reads the list once more and signs nothing when the question changed or went. Yes and no are the
  signed decision `owner_data_decide` (outbox C71, never kept): without a clear answer the open page sends the same request again by
  itself, only while the server takes the signature (`signal_seconds`). "End it now" (`owner_data_end`, C72; only in a row whose `may_end` says yes; from a server without that field, only in a row that names whose record it is) is asked once and
  needs no fingerprint. From an older list without signal nothing can be decided, and after a refusal the older list is dropped. A refusal is said in words, never as
  its code, and once the signature's time is over the page only leads back to the list, read again. A row that could not be
  read is said. On a server without the calls there is no row and no page. No screenshot, no picture with an error report.
  The server's alert is the ordinary one of an approval (type `Personal Data Case`, no kind, nothing of whose record): its
  Inbox row and its tap open this page (`Approvals.lead`), never the page of the other approvals. The owner's windows and the administrators' roles stay
  on the computer.
- **Mailboxes** (owner and MD, 27 December 2026; `core` `Mailboxes` MA1 to MA11, `app` `MailboxesScreen.kt`): under More (group
  Work) only for who the start answer names (`decides_mailboxes`: an HR Head who is no administrator, and the owner;
  `Access.decidesMailboxes`, R23), never worked out from a role. The page lists who opens which mailbox
  (`mailbox_access.mailbox_list`, read live, never kept), with "Extend" where the row's `may_extend` says so and "Close" on every
  row; the reader's account (`user`) stands under it and before both steps. "Open a mailbox" goes page by page: which one (only where `may_decide` says yes; for the owner also through a reader
  with `owner_may`; any other says why not; the signed-in person's own is left out), who (only readers marked `shared` or `personal`), then for a personal one the
  emergency's warning, the reason, and for a leaver the tick who takes over. `until` is in seconds and shown in the site's time
  zone; `hours` and `left_days` are the list's. For a leaver's mailbox "Who takes over from ...?" names whom
  senders are told to write to, or nobody (`mailbox_left.mailbox_successor`; it opens nothing). The four steps are signed decisions (outbox C73 to C76, never kept): the app
  reads the list once more before the fingerprint and signs nothing when it changed; without a clear answer the open page sends
  the same request again by itself, only while the server takes the signature, and after that only leads back to the list. A refusal, also of that
  second reading, drops the older list. The reason and the tick are emptied for another mailbox or reader, and the end said after an opening is the
  answer's `until`. The server sends its `mailbox_...` refusals as bare codes; the app says the agreed sentence of each, and one general sentence for a code it does not know. No sentence with a refusal holds a name
  or an address, since a red one goes into a test build's report. No screenshot, no picture with an error report. On a server
  without the calls there is no row and no page. Left out: `changes`, `new_shared`, `messages`, `no_staff_record`, and
  who takes over at present (the list's `successor`).
- **Heads and administrators** (owner and MD, 27 December 2026; `core` `Installed` IN1 to IN10, `app` `InstalledScreen.kt`): under
  More (group Admin) only for who the start answer names (`chooses_heads`: the owner, before the handover the first administrator;
  `Access.choosesHeads`, R24), never worked out from a role. The page reads `installed_list` and `installed_choices` together, live
  and never kept. "Choose a person" goes page by page: person, role, department for a head; another person starts without a role,
  another role without a department. "Take off" stands on every row. For a new owner (`to_confirm`) the list is one signed page
  with "Yes, confirm the list" (it sends the `mark` of the list shown) and "Later", which sends and keeps nothing and says "The list waits for you. Everybody can work."; while `merged_lines` has
  sentences they stand in place of the question (one that cannot be read is said, and the list cannot be confirmed until it can be read); a list with a
  row that could not be read is never confirmed. The three steps are signed decisions (outbox C77 to C79, never kept), through
  the same step as Mailboxes (`SignedStep.kt`): both readings once more before the fingerprint, nothing signed when what was shown
  changed, the same request again only from the open page and only while the server takes the signature. A department is said by
  its label, by its record name where two have one label. The department somebody works in and the sign-in name tell
  people apart, on the list, before the fingerprint and in its question; the account is shown only where two of one name would look
  the same without it. A refusal is the server's agreed sentence for the codes the app
  knows, else one general sentence; a refusal also drops the older list. Above the list stands that the handover has not happened (`handover_done`
  false) and that an administrator and an HR Head have one name. Before the handover "Until the handover only." stands before the
  yes for the first administrator themselves as HR Head, and for a head where the server says so (`head_until_handover`). `setup_line` is shown as sent;
  `no_top_line` (words not agreed) and `setup_uncounted` are not shown. An `ended` that cannot be read keeps the list from being
  confirmed. No screenshot, no picture with an error report. On a server without the calls there is no row and
  no page.
- **HR's requests for other people** (Q6 on #383; `core` `HrRequests` HQ1 to HQ11, `app` `HrRequestsScreen.kt`): in
  People in HR, only on a server with `hr_request_make` (contract `fedeecfdd66f` or newer; `no_employee`, `link_untrusted` and "Link to this user again" (`hr_employee_relink`) from `ca564738c547`). A person's page lists their
  days off for holiday work (Compensatory Leave Request), on-duty or work-from-home days (Attendance Request) and
  shifts (Shift Assignment), each with its status as a pill (mark and words: Waiting for a decision, Approved,
  Closed), "Ask ..." for each kind, and on a row "Withdraw this request" (waiting) or "Cancel this request"
  (approved). A closed row's page reads `hr_request_outcome`: Rejected (✕), Withdrawn or Cancelled, with HR's reason
  (a rejected request is kept, never deleted). "Requests waiting for a decision" lists the drafts of the three kinds that someone else asked for;
  the person's approver on record (HR for a shift or when none) approves or rejects each; a request's page first reads who decides it (`hr_request_outcome`'s `you_decide`, HQ13) and shows why, without buttons, to HR who does not. Every write is a signed decision with a reason (the admin's change page:
  one fingerprint, the answer in words, a lost answer kept and sent again by itself, outbox C66 to C68). The server
  refuses one's own and the owner's records, the maker's decision, duplicates, days payroll is done, field workers'
  attendance requests and work from home outside approved days, in the words of `HrRequests.refusal`.

  off screenshots. HR's decisions are the approvals already in Inbox (one tap) and Attendance exceptions. On a server
  with HR's writes (`core` `HrWrites`, HW1 to HW17), HR asks for leave for the person, withdraws or cancels it, gives
  leave days (a Leave Allocation), changes the contact details, the mobile and the personal mail (a new mobile: "ask
  them to verify it"; one number belongs to one person), and, only while the owner's `hr_attendance_on_phone` (B75) is
  yes, marks or corrects a day; each a signed decision with a reason, never on HR's own record or the owner's, never a
  leave whose approver is HR itself. Leave days above the server's `leave_allocation_second_approver_days` wait for a
  second HR manager: they are listed at the top of People in HR ("Leave days waiting for a second HR manager") for an
  HR manager only, never the rows they asked for themself, where another HR manager approves or rejects them, signed;
  the one who asked never does (HW18). A write kept without signal says when it was made ("made at ..."); "Made offline
  at ..." comes only from the server's answer.
  On a server with P290 (`core` `NewFaces`, N1 to N5), "New face registrations" lists every first face registration,
  newest first, 20 at a time (`face_registrations_list`, HR only; the server decides each site): the worker, who
  registered it and when, the closest score against another person's face, and its state in a mark and words
  (waiting, confirmed with who and when, rejected, stopped). No photos; a damaged row makes the page unreadable.
  On a server with P24 (`core` `ApprovedDays`, CD1 to CD11; `ApprovedDaysScreen.kt`), "Approved days" lists the approved
  days of one site and one date (`attendance_days_approved`, HR of that site only, 20 at a time): worker, site, date, shift and
  state, no photo and no place. The shift (its recorded name, or "No shift recorded") is also on the day and in the fingerprint question, because one worker
  may have two days of one date; the cancel sends the entry's name and revision, not the shift. From a server that does not send it nothing is said of it. A day opens to "Cancel this day": a reason and the fingerprint, signed as every other
  decision (outbox C70: one without signal, or whose answer was lost, is kept, as "Cancel a day", and sent again unchanged; one closed
  without being taken has its own words, CD9). The cancelled day then waits under Attendance
  exceptions, under Done, as "Approved day cancelled" (X20; the list asks for this kind with `cancelled_days`), where photo and place open as after a rejection. The worker's notice
  has "Open the day" (`attendance_day_cancelled`): that one day and its shift with the notice's own sentence, without photo and place, never kept on the phone.
  My attendance (also by month in HR) and My team say of a cancelled day whether it is not counted or now a Half Day (`half_day`); where the server does
  not say, or another attendance of that date decides (marked by hand, corrected, a leave), only that HR changed it.
- **Other approvals of any kind** (R12): a workflow document without its own kind code (a Journal Entry, a Sales
  Order, a Task) opens on the same approval page as payments and purchases, through the same `approval` and
  `approval_decide` calls and the same signed decision; a document without a kind is money unless the server sends `money` false, so one without
  its amount is "Amount hidden from you" and not decided (fail closed); such rows never promise a fingerprint in Cockpit's counts. Only a kind code this app does not know is not decided,
  with words that never point to the web.
- **Attendance exceptions** (`core` `Exceptions`, `app` `ExceptionsScreen.kt`; AD3, the owner's API.md "Attendance
  exceptions"): under More (group Work) for the admin, HR and a project manager (core `Access.exceptions`, R18), only
  with the server's part (never a stand-in); an Inbox row or alert of a `Field Attendance Exception` opens it. The
  list (`attendance_exceptions`, read strictly: one damaged row makes it unreadable) has chips for the state (Not
  closed, the server's default; Open; Being reviewed; Closed), the kind and the sites seen, each sent to the server;
  a row shows the kind in words ("Day rejected", "Supervisor review", "No location"), the person (never the
  supervisor's user ID), the site, "Open 4 days" and the state in mark and words. The page
  (`attendance_exception_detail`) says what it is about in one sentence, the rejected entry or capture in words, an
  earlier review, and, only with the server's `can_review` on an exception not closed, the cause (the server's
  `causes`, in its order), "What was done" counted to 2,000 as the server counts, "Save, keep open" and "Close it"
  (asked once more: "A closed exception cannot be opened again."), each signed with the fingerprint and sent once
  (`attendance_exception_review` with `revision` and one request ID; Try again sends the same; `changed`,
  `not_found`, `exception_closed` read it again). Every refusal code has its sentence. b112 (R17, X15): "See the photo"
  shows the rejected entry's photo (`entry_photo`) or, for a reviewer, the rejected face capture's photo
  (`attendance_exception_photo`, batch S-D, not on the owner's main yet), in memory only, its refusals in words. b112
  (R18, X16): with the detail's `can_record_day` (batch S-D, admin setting `exception_record_day_on_phone`), HR's
  "Record the worked day": Present or Half day, a reason up to 500, one fingerprint, a signed decision
  (`attendance_exception_record_day`, never kept in the outbox), each refusal in words. From 840 dp: list 40 %, page
  60 %. No screenshot; nothing kept.
- **Teams** (`core` `TeamRequests`, `app` `TeamsScreen.kt`; A3, P159): under More (group Work) for who asks for team
  setups and changes (`sites[].may_request_team`: a site's HR Exec, the HR Head, the admin; core `Access.teams`, R20),
  only with the server's part. A site's waiting requests by name (`team_requests`, read by the same reader as the
  decisions' page, core `TeamDecisions`; the Teams screen's reads are not kept on the phone), "Ask for a first team" (workers
  without a team, `unassigned`) and "Change a worker's team" (the site's `team`, with its search); a worker with a
  waiting request is not offered; the new lead from the site's `supervisors[]`, optional remarks up to 2,000, one
  fingerprint (the plain question: not a signed decision), `team_request` sent once with its request ID; a lost answer
  or no signal is kept in the outbox (C58) and sent by itself under the same ID ("Request saved on the phone. It will
  send by itself."). The approver decides it (Inbox, R8). Path table TR1-TR7.
- **My team past 500 workers** (b112, R6, T33, T34): with the owner's paging (PR #359, `offset`, `next_offset`) "Show
  next 500" reads the next page and adds it to the list and its search; an older server shows its first 500 and the
  count, never "marked on the web desk".
- **Away-day incidents** (`core` `Presence`, `app` `PresenceScreen.kt`; P173): each row and its page show the
  person's name (`employee_name`) and the site's label (`site_label`) when the server sends them, else the Employee
  ID and the site. A decision's reason needs five visible characters (spaces, zero-width and control characters do
  not count), else "Give a reason of at least five characters, not counting spaces."; the server's `reason_needed` says the same.
- **Faces to check** (`core` `FaceRegistration` R16, R17 and `FaceQueue`, `app` `FaceChecksScreen.kt`; piece 2 of the
  8 Dec plan): under More, Work, for a site's project manager only (`Access.faceChecks`, R19; not the admin, HR or a
  supervisor as such, P159). Two lists read live, nothing kept: the face registrations to confirm
  (`face_registrations_pending`: the kind in words, the date, a re-registration's reason, "Confirming replaces the face
  in use now."; Confirm or Reject with a reason of 1 to 500 characters, only with `may_decide`) and the team photos to
  check (`face_queue_pending` for each site where the person is `approver`: who took it and when, the shift, "Taken
  without signal.", the place's accuracy, the note, the face match; Reject with a reason; never a photo the person took).
  "Yes, it is <name>" (only with `can_approve`, never another worker) shows only when the admin's setting
  `face_approve_on_phone` is yes (B69, default no; `FaceQueue` Q8), once the photo was seen in the app. With it off the
  page says "Your company's admin has switched off approving face photos. You can reject this photo; the supervisor
  then marks the worker again." (the server refuses an approval from any device then). Each decision is signed with the
  fingerprint and sent once through the Saver with one request ID kept for Try again (a lost answer, `in_progress`); a refusal leads
  back to the list read again with its sentence. **S10 (b99, P217; `FaceQueue` Q9 to Q11):** a row with `has_photo`
  offers "See photo" (switch on, a waiting photo the person did not take): `face_queue_photo` (GET) is read into memory
  only (never a file, never an alert, the screen kept off screenshots) and goes with the page (back, lock, sign-out);
  "Yes, it is <name>" is enabled only after the photo was opened on that page ("Open the photo first, then approve.",
  also the server's `photo_not_seen`); `limit_reached` and `no_photo` are said in plain words. R19 (b114, MD 13 Dec:
  no web pointer): every row's photo is streamed this way, an older row's (`photo` without `has_photo`) too.
  **Not yet:** Inbox rows that open it (NP-7), who registered the face (NP-8).
- **Team requests** (b114, R8; `core` `TeamDecisions` T1 to T11, the page in `TeamDecisionPage.kt`): a worker's first team or a
  change of team, asked by the HR Exec, the HR Head or the admin, is decided in the app by whom the approval screen
  names. The server's `waiting` does not list them, so every reading of Inbox's list also reads `team_requests` and
  adds the rows with `can_decide` ("Team request to decide"); unreadable, the whole list is unreadable (never shorter).
  The page reads the request again by its name: worker, site, department (and a new one), the team now and the new
  team lead, who asked and when, remarks; then "I have looked at everything above", an optional remark and Approve or
  Reject, signed with the fingerprint (SD1) with the `version` seen and one request ID; `changed`, `own_request`,
  `already_decided` and the rest in plain words. No decision for this person now: "Nothing here is yours to decide
  now ..." and "Read it again". Never the web. **Server need:** `waiting` (and alerts) for team requests.
- **No web pointer where the server gives no button** (b114, R10, R16, R14): an attendance entry read again with no
  decision for this person, an HR row not theirs and a sign-up request without actions say so in plain words with
  "Read it again" (a fresh `entry` or `detail`); the whole-sheet page says when the 200 sent may not be the whole sheet
  ("Decide these, then read the sheet again for the rest."). **Server need:** paging for `approvals`.
- **Kept signed decisions on every decision page** (b99, `SignedDecision` SD13): Faces to check, Presence,
  Exceptions, the Inbox's attendance decisions and the sign-up requests say "Approval saved on the phone. It will send
  by itself." with no button while the outbox still keeps that document's signed decision, as the approval page does.
  SD12: `signature_used` while `request_status` says `not_received` is kept like `in_progress` (a slow first call answers
  the same while it runs); only once the first send is 15 minutes old (the server's abandoned-call time is 10) and the
  answer is still `not_received` is it closed once ("This approval was not carried out. Open it again and decide
  again."). When the outbox finishes a held decision while its page is open, Faces to check and Presence go back to
  the list read again and Exceptions reads the page again.
- **Re-key answers of S10** (b99, `Signup` RK26, RK27): `rekey_face` answering `approved` says "Your new phone is
  ready. The app makes your sign-in key now." and the next `status` brings the key's link; `face_mismatch_review` waits
  for the project manager ("Your project manager will confirm your new phone.").
- **Site zones** (`core` `Zones`, `app` `ZonesScreen.kt`; P215, our server PR S8, b86: the admin and a project manager,
  More, group Admin): each site's zones (name, circle or walked, state: waiting for approval, in use, declined, no longer
  used, with who proposed and decided it) and its three settings. The admin changes who approves (project manager or
  admin), what happens to a check-in outside every zone (keep for review or refuse) and the distance limit (1 to 200 km)
  with `zone_settings`; only what changed is sent, with a reason. The admin or the site's project manager adds a circle zone with this
  phone's place (only when it is known within 20 m; or a typed one) and a radius (`propose_circle`). The zone approver (the server's `may_decide`)
  approves, declines or stops using a zone (`decide_zone`, `retire_zone`). Since b92 (S8 after the owner's review,
  `89bdaff6678a`, P172) each decision and settings change carries a reason of 5 to 1,000 characters (`reason`;
  "Why? (at least 5 letters)", too short is said on the phone and nothing is sent) and is taken only from the key phone
  under the presence guard: `phone_only`, `reason_needed`, `no_check_in`, `away_today`, `key_suspended` and `send_only`
  are said in the words of the other signed decisions. A person who may approve zones may give a reason with a new
  circle or zone walk (Z13, W26), and the zone can then be in use at once (the server may still leave it waiting); without one, or for anyone else, it waits for
  approval, and the page says so. The admin sees the open
  walk invitations and cancels one, and invites someone found by name (`people`, at least 2 letters; `issue_token`,
  b91, cleanup 3.56 f; the department tells people of the same name apart; a second open invitation is refused
  `token_already_open` in its words; the token is never shown). The admin walks the site's edge or a new zone from
  here (b91). Each step is signed with the fingerprint and sent once; the zone
  calls take no request ID, so a lost answer is never sent again by itself and the list is read again. An Inbox row of a
  waiting zone opens Site zones. Approvals say "Outside every zone of the site." (`outside_zones`), and a whole sheet
  keeps an entry the server skipped (`review_one_by_one`) with "Approve this one on its own" and its Open button. An own
  check-in kept outside every zone says "Saved outside the site's zones, so your manager will check it." **Not yet:** a
  map.
- **Walk a site** (`core` `BoundaryWalk` W1-W26, `app` `WalkScreen.kt`; P177, S5, P215, S8; b91, cleanup 3.56 a): the
  site's edge, or (only on a server whose walk takes `zone`, S8: `Zones.zonesServer`) a new zone by its name, walked or
  ridden; elsewhere a zone walk is not offered and sends nothing (Frappe would drop `zone` and replace the edge). The admin starts it from Site zones; an invited person under
  More, "Walk a site", while `bootstrap` `granted` holds the invitation. While the page is open (the screen stays on;
  no location in the background, no new permission) the phone's place is read again and again; a point is kept when it
  is within the server's `point_accuracy_m` (rounded up) and 5 m or more from the last one; a rougher or made-up place
  is said and left out. The page shows the points, the distance so far and what is sent. Points go in walking order
  in batches of 50. On an S5 server (`3b1c4c8c58ca`, `ca5cbfaaff58`, `0290a0959b72`, `2f46d81a615b`, and the S4-S9 joins `d0428a2c64e4`, `669353f820fe`, `ec963aa6c1ef`, S10 with S4 and S5 `1e27474ad5a5`, and S10 on the owner's main 7bb79a40 `2fcbbe845df8`, which has S8's zones too) each batch carries `seq` and a lost answer goes
  again by itself at the app's recovery pass; on a server without `seq` (S8 among them) a lost `add_points` or `start`
  is told ("cannot tell whether..."), with "Cancel this walk" for the walk the points went to, and `session_open` (S8
  sends the code only) says "A walk is still open at this site. If it is yours, cancel it and walk again." with the same
  cancel. `busy` goes again by itself on both. The walk (its points, its open walk on the server, a signed close) is
  kept sealed in the safe (`ServerWalk.KEPT`, wiped with it), so after the app was stopped "Go on with the walk" resumes
  from the server's `count` (S5); a walk ended meanwhile by the server is never mixed into a new one, and a walk kept
  with its signed close is settled first by reading `boundary` (a zone walk: the same close again), never by a new
  `start` (a kept zone close only on a zone server). A refused close (a signature refusal, a shape) offers "Cancel this
  walk"; a close sent again and refused as closed offers none (it may have been saved: "cannot tell"). Finish: once every point is
  sent, one fingerprint signs the walk (`AppKey` `BOUNDARY`, N16) and `close` is sent; a lost close is settled by
  `boundary` or sent again (W18, W21); a zone name taken meanwhile asks for a new name and sends the same signed close
  (W20), or the walk is cancelled. With a typed reason, a person who may approve zones signs the zone's approval with
  the same fingerprint (`core` `ZoneApproval`, `AppKey` `BOUNDARY_APPROVE`; only where `zones` answers
  `approve_signed`; #225): the question names the zone, the site, the area, the time and the whole reason, these go as
  they were signed at every resend, and a new name asks for a new fingerprint. Cancel, and removing another site's kept walk or one that cannot be read (P370: never
  replaced by a new start), after a question. One walk at a time on a phone.
- **Draw a new zone on the map** (P298, b144; `core` `DrawnFence` F1-F23 with `FenceShape`, `app` `DrawFenceScreen.kt`,
  `MapLibreFenceMap.kt`, `SiteMaps.kt`): beside the walk, for the same people (the admin, or an invited person; the
  server decides), offered only when `bootstrap` has `drawn_zones` (the shape limits and the check-in margin). The
  site's own map file (one Sentinel-2 picture per site made by the server's map-maker) comes from
  `site_map.site_map` (`map`, bounds west, south, east, north), is checked (size and SHA-256) and kept sealed with the
  app's data key, so the page also works without signal, or while the server is busy or something in front of it answers (408, 429, a
  gateway's 404); only the server's own answer (no `map`, or a refusal's `code`) removes it. A plain copy for the map
  engine (MapLibre Native, OpenGL ES build) lives only while the page is open. The building outlines in the file's
  details (`SiteShapes.kt`; at most 8 MB unpacked, as on the server) are drawn on a plain ground, sharp at every zoom, and the page
  opens on them, looking straight down (plain outlines, so no roof leans over the ground). Tilted, they are 3D blocks, each in one of three close shades taken from its own outline, so that buildings wall to wall do not look like one, under one fixed light; a touch on the tilted
  map changes no corner, it turns the map flat first. "Photo" and "Map" switch. A height the file does not give is drawn 6 m and
  said so under "Map data". Roads (major, minor, path), water and green areas in the details are drawn under the
  buildings, without names; each may be missing. A file without buildings, or whose details cannot be read, opens on the photo. While the fence is drawn on a phone the app's bottom bar
  is away (`MapRoom`); it is back however the page is left. The map then fills the page over a dock: the corners, the area and what is
  wrong or missing, then "Undo", "Add corner" (a corner under the cross in the middle of the map) and "Done"; for a tapped
  corner "Delete corner N", "Move" (to the cross) and "Cancel". Walking instead, clearing and removing the saved map are in the menu.
  "Done" opens the name, the reason and the signature under the closed shape; Back leads to the same corners. From 840 dp, and on a
  phone lying down, the same words and buttons stand at the left (40 %; on such a phone with large text, half). The phone's place is a
  blue dot in a ring as wide as its accuracy, read again about every 2 s after each answer while the page is open and in front (never kept
  or sent; a made-up place never counts), and "Where am I" is always there; without a place one line says what to do (also when only the approximate place is allowed). The map opens on the
  phone's place when that lies on it, else on the site's saved point, else on its middle. The saved point is a pin with its radius as a
  dotted circle, only when the start answer has them (`check_in_sites[]`, the sites where the person checks in). Two fingers turn the map; while it is turned a button with the letter N and a red tip to the north turns it back. Taps make corners (7 decimals), where the finger came down; a corner is dragged to move it (not the one under the cross,
  none while one is picked, and never out of the map in view), tapped to
  pick it; no corner changes before the map was drawn once; the extra room the server allows is shown as a band; the app
  checks the shape at every corner as the server checks a walked boundary and shows the area ("About 1.2 hectares"). The credit
  is always on a solid panel over the map, clear of the buttons and the cross: "Contains modified Copernicus Sentinel data <year>",
  read out of the file's credit; the whole credit is under "Map data", and on the map itself when it has no such sentence (owner,
  24 December 2026). On a map too low for that, at least its first whole line stands there, underlined, and a tap opens all of
  it. While the photo is shown its date stands there too, or behind that tap where it would take the credit's room. Then the zone's name, one fingerprint ("Sign the fence",
  its own first line `unformat-drawn-zone-v1`), and one call `site_zones.propose_drawn` (`label`, `points`,
  `request_id`), kept sealed until answered and sent again by itself after a lost or busy answer. A typed reason lets
  the same fingerprint approve the zone, as for a walk (`DRAWN_ZONE_APPROVE`, `unformat-drawn-zone-approve-v1`). A drawn zone counts
  for attendance only once approved and confirmed on site (the server's `site_confirmed`, `needs_site_confirm`,
  `counts`); the server confirms it when its drawer or the project manager checks in inside it, or by a corner walk
  (`start` with `confirm`, not offered by the app yet).
- **All admin jobs** (`core` `AdminConsole`, `app` `AdminConsoleScreen.kt`): the admin's start page, the first row of
  More, group Admin, for the admin on a server with the calls of the next item. "Needs you" counts the access requests
  this admin must approve now (the others stay on their page; owner, 22 December 2026),
  the site zones waiting in Inbox, the attendance problems not done yet (open or under review) that this admin may answer (`can_review`) and the phones with
  the face part removed, each from the list its own screen reads (the zones from Inbox's waiting list, not from Site
  zones); the longest waiting first. A list the server cut
  (`AdminQueue.most`) says "or more". A list that cannot be read says "Could not be read", never 0, and "Nothing in
  these lists waits for you." only once every list was read; what is not counted is named under it. The zones row opens the site of
  the oldest waiting zone. The lists are read again when Inbox is (a new alert, a return to the app). Then eight
  groups with every admin job. It only leads: each job is its own screen as before, and leaving it comes back here. A
  job the app does not have yet says "Not in the app yet" and leads nowhere. "Approval rules" and "Face check
  settings" are the settings pages `approvals` and `face` on their own; the approval rules also list the two rules fixed
  in the company system. From 840 dp the list and what is open stand side by side (40 / 60), "/" goes to the search and
  Esc one step back; while a signed change is on its way the list, Back and Esc do
  not leave its page, and turning the phone keeps it; the app's own bar or an alert can still leave it, and then its answer
  is not shown. Nothing is kept on the phone.
- **People, Settings and Site setup** (b113; `core` `AdminPhone`, `app` `AdminPhoneScreens.kt`; plan rows R30, A1, A2,
  A4; MD, 8 and 13 Dec: every admin job on the phone): under More, group Admin, for the admin only (`manager`) and only
  where the start answer's `contract` has the calls (`AdminPhone.ADMIN_CONTRACTS`, `fa6ff30a58d0`; an older known server
  shows none of them). People (`admin_users`): search by name, each person's roles and account state; give or take one
  role of the server's `assignable` list (`admin_role_set`), turn company system access off or on (`admin_user_enable`; P242 "ERP access off": only
  the company system, not the person's sign-in; the off
  page says plainly that mail and files still work, that their phone then deletes the workers' faces and unsent work
  (DA-1) while blocking deletes nothing, and that "Block this person now", on the same page (`person_block`), cuts
  them off); never one's own. An account holding a role beyond the owner's list is switched on by the owner only
  (`owner_only`); a rule of the system (`account_rule`) is shown in the server's own words.
  Settings (`admin_settings`): each page and setting with its value, default and allowed range; a change
  (`admin_setting_set`, empty: the default; a list one per line; with `before`, the value as read, so a setting
  changed since is refused `stale_decision`, never overwritten), found by words and by the filters "Changed" and "Owner
  only"; the value now stands beside the new one, then the reason and the fingerprint on a page of their own, then
  "Saved." with the old and the new value and the request ID; a value of the approval rules is picked, never typed; the
  owner's security settings (`may_change` false) open read only with "Only the owner can change this security setting.".
  A block done only in part lists each step with its own mark and may be tried again with a new fingerprint. Site setup: the sites (`frappe.client.get_list`
  on Field Site), "Make the two standard shifts" (`create_shifts`), a new site or a change (`frappe.client.get`, then
  `save_site` with the whole form and the site's `modified` as read, so a site changed since is refused
  `stale_decision`; a read without its members, assets or `modified` is unreadable, never empty; each member keeps its
  own on or off, shown "Switched off", and the site's own switch is never sent; logins never shown as names: name, company, project, both shifts, place, the three switches, people with their team
  role, machines; `setup_options` for the choices). Every change: a reason of 5 to 1,000 characters, one fingerprint
  (`act`, a signed decision, `X-Signed-Decision`), one request ID; the server keeps each request ID, so a lost answer is
  kept and sent again by itself (SignedDecision SD6) and the page says so while it is kept (SD13). Receivers (A5) were
  already on the phone (below).
- **Confirm a change from the computer** (P364, part 3; `core` `ComputerChange`, `app` `ComputerChangeScreen.kt`; owner and
  MD, 22 Dec 2026): under More, group Admin, and under Settings of the start page, for the admin on the phone that holds
  their key, where the start answer's `contract` has the calls (`ComputerChanges.CONTRACTS`). The QR reader below takes only
  a computer's change here (`ERP-CHANGE:1:` and an ID); a sign-in code is refused. The change is read with the app's own
  sign-in (`computer_change`) and shown on the settings change's own page: the setting, Now, After, the reason and when it
  was started; one fingerprint signs exactly that (`admin_setting_set` with `computer_request`). It is read once more just
  before the fingerprint, never kept in the outbox (SignedDecision SD24), and asked again by the open page after a lost
  answer, with the same request ID, until the code's time is over (then "Try again"); each scan has its own request ID. "Not me" (`computer_change_stop`) stops it without a fingerprint and leads to "Sign out
  other devices". No alert, link or other app opens it; no screenshot by the phone.
- **Phones and Number-check receivers** (`core` `AdminLists`, `app` `PhonesScreen.kt`, `ReceiversScreen.kt`; AD5, AD6,
  R17: the admin only, More, group Admin): every phone with the face part (`admin_face_phones`), its state in words and
  its last contact; "Remove the face part" (3 to 300 characters) and "Lift the removal" (10 to 300, on the key phone
  after the day's check-in), each signed with the fingerprint and sent once per request ID. The receivers
  (`admin_number_check_receivers`): on or off, in use or waiting for the test message, battery, last check-in, the
  silent mark ("Silent: no check-in for over 30 minutes.", S6 NP-16), only the number's last four digits; "Send the test
  message" opens the messaging app with the text ready (`number_check_receiver_test`, no SMS permission); S6 (MD-2):
  "Add a receiver phone" (`number_check_receiver_add`: the person's sign-in address, the SIM's number), "Switch off"
  and "Switch on again" (`number_check_receiver_remove`, `_add` with the row's own person), each with a reason of 5 to
  1,000 characters, signed with the fingerprint and sent once per request ID (since b113 a signed decision, `act` and
  `X-Signed-Decision`, as the server guards them as approvals; kept and sent again by itself after a lost answer).
  **While this version cannot hear number checks** (`ReceiversScreen` `hears` is false) the page says "This version of the
  app cannot receive number checks.", shows a receiver that is on as "Switched on" (never "In use" or silent) and offers
  only "Switch off". The receiver's own part (S6 option A,
  b88; `core` `NumberReceiver`, `app` `ReceiverScreen.kt`): "Receive number checks" under More, only while `bootstrap`
  `granted` holds `number_receiver` and someone is signed in. **In this version the page only says "This version of the
  app cannot receive number checks.": the app hears no SMS** (Play Protect blocks an install from a web
  page when the SMS permission is declared), so it makes no key there and never checks in (`ReceiverScreen` `hears` is
  false; a check-in would tell the server that the phone works). What follows is
  kept unused; a way without the permission is being looked at.
  On opening, the phone makes its own receiver key
  (`number-receiver`: EC P-256 in StrongBox or the trusted environment, no fingerprint, so a locked phone can sign;
  apart from every other key) over the server's challenge, registers it with its attestation chain
  (`number_check_receiver_key_challenge`, `_register`), and checks in signed (`number_check_receiver_beat`:
  `unformat-number_check_receiver_beat-v1` + the server's canonical JSON, byte for byte, the server's own test vectors
  in `NumberReceiverTest`), on the server's time, again every `every_s` while the page is open. A key the server does
  not know is made and registered again once by itself, a challenge that ran out is asked again once; a wrong clock, a
  phone that failed the check and no connection are said in plain words. The key goes at sign-out, a different person
  and the lock's erase. The SMS side (`app` `ReceiverInbox.kt`): nothing calls `heard` now. An SMS is looked at once in
  memory: only one that begins with the word, a space and a code (RV-S2) is kept, sealed in its own file of the
  safe while the app is open (in memory while locked), at most 20, none older than 24 hours; every other message is
  dropped on the spot. Each is handed over (`number_check_receive`) signed by the receiver key under its own request ID,
  the same on every try, one call at a time with the check-ins: when it arrives, at each start answer and at each
  check-in, while the app is open; messages an earlier version kept go at the next start answer. Every start answer
  without `number_receiver`, every wipe and sign-out empty the file. The page says only how many wait. A sealed list that cannot be read is never replaced by the
  next message: the page asks before it is removed, and new ones are sealed beside it until then; one message that cannot be read stays in the list the same way (P370). Not yet: check-ins and hand-overs while the app is
  closed or locked, and `receiver_wake` (cleanup 3.58). Without signal a list read before stays on screen "As of 10:42,
  no connection". "Block this person now" (`person_block`, MD-3) on a phone's page: a reason of 5 to 1,000
  characters, the fingerprint, one request ID; each of its three steps is said in words, and "Partly done. See what
  failed below." when one failed. Its request ID, like every admin step's, is kept in memory only: an app that is closed
  before the answer comes sends a new one next time (the server's steps then mostly find nothing to do, and its log may
  show the block twice).

- **Inbox** (`core` `Inbox`, `app` `InboxScreen.kt`): what waits for the person's decision, what they decided, and
  where what they sent is now (three views). Waiting: what was rejected back to me first, then what is due today,
  then each kind with its oldest first, last what I delegated. An item shows its trail (who did what, when) and
  its evidence, with what is unusual said in words. **Two decisions only: Approve and Reject.** Each is signed
  with the fingerprint, and the fingerprint question says what is signed (for money with the amount); a miss
  counts as at the door. Approve is offered only after the person said they looked at the evidence. A rejection
  has an optional reason, and the sender is told (for attendance a rejection needs no reason and is final: HR and the admin review it, P155; other approvals have the
  actions their workflow defines, which the real connection must show). There is no "decide later": a person
  who does not decide now delegates it or taps "Remind me in 2 hours". Without a connection
  nothing can be decided; nothing is shown as decided before the answer came; "someone else decided first" and
  "it changed after you opened it" each have their own answer. **Not live:** it runs against a stand-in
  (`InboxPreview.kt`), test builds only, with made-up items; the fingerprint question is the real one. Not built:
  approve many, the history filter, tablet side by side, correcting a rejected item.

- **Inbox in a real build** (Release 1, MD 1 Dec 2026; `core` `Approvals` in `Inbox.kt` with its path table,
  `app` `ServerInbox.kt`): while someone is signed in, Inbox lists what waits for them from the server
  (`notifications.api.waiting`, GET), each row in the app's own words ("Attendance to approve", "Payment to
  approve") with how long it has waited and its deadline. **An attendance entry opens on the phone** (`custom_hr.api.entry`):
  the worker, the day, what was recorded and what is unusual (the engineer's flag and remark, no location, marked
  by hand or by a picked name, a photo that does not match), with the server's buttons only: `can_review` gives
  Approve and Reject (`review`; a rejection needs no reason, P155), `can_verify` gives Verify and Flag (`verify`; a
  flag needs a remark of at most 2,000 characters; there is no Return). Every decision (a rejection is final) is offered only after
  "I have looked at everything above", and only for an entry that came with its `revision` (else only "Read it
  again"). Each decision is signed with the fingerprint, whose question says what is signed ("Approve attendance:
  Worker, Site A, 1 Dec 2026, Day shift"; a flag also its remark, shortened), and goes through the Saver with the
  revision seen and one request ID; Back waits while it is asked or sent ("Sending your decision. Wait for the answer." in place of the
  buttons), a new alert's tap waits for that answer, and a fingerprint answer for an item no longer shown sends
  nothing; the ID is kept in memory after a lost answer, no connection or 409 `in_progress` (checked by itself
  with `request_status`, "Try again" only when the server never got it) and after a `busy` the phone could not keep (the page
  sends the same request again by itself while it is open), so the server does it once, and wiped at sign-out. A changed entry (417 `TimestampMismatchError`, read as
  `changed`) is read again. **Payments, purchases, leave, petty cash and the store** (the owner's P118; `core`
  `OtherApprovals.kt` with its path table P1-P26, `app` `ServerApprovals.kt`): their rows carry the title, who sent
  it, how long it waited and the amount from `notifications.api.approvals` (every page of 100, `after`/`next`, at
  most 10 pages; a damaged item makes the details unreadable, never a shorter list, and the rows still open); each
  opens on the phone read live (`approval`): title, amount through `Money.shown` (₹1,50,000.00; every decimal the
  server sent, never rounded; another currency by its code with its own decimals; a money amount whose currency the server left out says
  "Currency not sent", never rupees, and is not decided; a money document, by the server's
  `money` (P238) or the app's own list, whose amount did not come says "Amount hidden from you", never 0, and is then
  not decided: the last guard only), who sent it, since when, the state, who else it waits for. "Show the whole
  document" (R11, R15, `core` `ApprovalDocument.kt` with its path table D1-D10, the server's P238
  `approval_document`): its stage and amount, the fields its printed form shows by their labels, each table (items,
  taxes) line by line, 50 lines at a time (a table past the server's 500 lines says so), numbers by their type exactly
  as sent (Currency with Indian grouping, never rounded, a currency code only where the server sends one for that
  field; a 8 MB answer limit, past it "too large for the phone"), and its attachments, a picture or a PDF opened inside the app
  after its first bytes match (`download_file`; at most 25 MB, over 20 MB on mobile data asked first), deleted on Close and at every lock. A cancelled document offers "Make
  a corrected copy" (`approval_amend`): a reason of 5 to 500 characters, one fingerprint, a signed decision with one
  request ID kept for Try again, and every refusal in plain words. Nothing sends anyone to the web. The buttons are exactly the workflow's
  `actions`, after "I have looked at everything above", each signed with the fingerprint ("Approve payment
  ₹1,50,000.00: <title>") and sent to `approval_decide` with `version`, `state` and one request ID; there is no
  "Decide later" (MD, 28 Nov): Back goes back and sends nothing. Every answer has its sentence: `done` (the new state), `queued` (ERPNext finishes it in the
  background into `next_state`), `decided` (who decided first and when, from `now`), `changed` (read again and asked
  again), `busy` (kept and sent by itself; not kept: sent again by the page while it is open; a payment: read again, and the
  person decides again), `in_progress` (Try again with the same ID), `own_document`, `not_allowed`, `refused` (ERPNext's
  own sentence), `own_screen`, `not_through_workflow`, `no_workflow`, `version_needed`, `phone_only`, `apple_pay_limit`,
  `no_check_in` (with "Check in"), `away_today` and `key_suspended` (with "Sign out", after the one question), the request-ID codes; a lost
  or damaged answer keeps the ID; a damaged one is checked by itself, and Try again first asks `request_status` (a done
  first answer stands, otherwise the same call again). A document of any other kind (no kind code) opens on the same page (R12); only a kind code the
  app does not know is not decided, and nothing opens on the web (MD, 13 Dec 2026). A server that
  asks a reason for a rejection (`reason_needed`, `review` or `hr_confirm`) gets it typed in the app (N26, 5 Dec): "The
  server asks for a reason. Write it below, then reject again.", a reason of at least five visible characters, sent in
  `remarks` and named in the fingerprint question; never the web. `review` and `hr_confirm` are guarded like every
  approval: `phone_only`, `sent_to_phone`, `no_check_in`, `away_today` and `key_suspended` say the approval pages'
  own sentences, with their way on (Check in, or Sign out) as there. A reason page or a flag left open is closed by
  "Look at it again", and "I have looked" is asked again. Nothing of the Inbox is stored on the phone. A tapped
  alert (ring page, banner, list entry, the in-app line) opens Inbox on that item's detail after the fingerprint,
  looked up in a reading of the list that began after the tap (an approval that just rang is not in an older list);
  a mark no longer listed says so. **The delta of 5 December:** a row that came back (the server's reason `returned`) has its own return icon and,
  since b125, the information chip "HR closes it" (R9: nothing is asked of the person; it is not in the bar's number);
  under the list the muted line "No other requests need you right now."
  (only when the whole list was read just now, with HR's part, and has fewer than 50 items: a list that long is not promised whole) and the centred "Read it again" pill. "No other requests need you right now." is the designer's, adopted by the MD, 5 Dec ("Needs fix" was too, until b125). The stand-in's
  three views are one segmented bar, Waiting | Done | Sent, 48 dp high (its parts one above the other when a word would not fit its part, and always from a font size of 1.3); the real Inbox has only Waiting (the other two
  are not built against the server), so it shows no bar. **A whole sheet in one step** (b72, P315; `core` `SheetReview` rows S1-S23, `SheetScreen.kt`):
  "Approve a site's attendance" under a live list with an attendance entry to approve, from a server that takes it; one
  site's `approvals` read live (never kept), each worker with the entry page's own warnings. "Ready to approve": the
  workers without a warning, approved unless rejected in their row. "Look at these first": the workers with a warning;
  the list can only reject them, and "Open <Worker>" opens the single review page, the only place that approves them
  (P332: the server refuses them in a batch approval). "Approve these on their own page": outside every zone, checked
  out away from the site, or warnings that `approvals` did not send. The button waits until the list was seen to its
  end; the fingerprint question says the site, both counts and the rejected workers; one `review_many` call with each
  entry's revision and decision and one request ID, kept and sent again by itself when its answer was lost or there was no signal (SD6), but only
  within `decision_windows.signal_seconds` of the fingerprint (120 by default), not for hours like a decision on one entry
  (`SignedDecision.NO_LATE`): after that the app only asks what became of it and says so; the answer per entry by its
  `code` and `rule`. A warned worker left alone is not sent and goes on waiting; the answer says so, with the button
  that opens the worker's page. The site and each Reject (with the entry's revision) are held by Inbox (`SheetHeld`,
  memory only) while one worker's page is open. A Reject goes when the server did it, when it is undone or when
  another site is chosen. An entry that changed since it was rejected is never approved in the step: it moves to
  "Look at these first" and says "This changed after you opened it." After the step it counts as not decided, with its
  Open button, never as one to approve. A rejected worker whose entry left the list (someone else decided it) is named
  with the same sentence until the next step was answered or another site is chosen; not after the person's own
  decision settled it or may have (kept on the phone, or no clear answer; a refused one settled nothing), at any later
  reading, and not under a full answer of 200, where the entry may stand further down. While the phone still keeps that
  decision, the worker is shown with "Approval saved on the phone. It sends by itself while the app is open." and the step sends nothing for
  this worker. A worker decided on the own page, or perhaps decided (also one with no warning and never rejected in the
  sheet), who is still in the list while this sheet stays open is not approved by the step: that worker is decided alone again or rejected again,
  and a Reject chosen before no longer counts. After a clear refusal there nothing changed: the step shows its choice as before. While the phone still keeps this site's
  whole step (sent, its answer lost), the page says "No answer yet. This must reach the company system within 2 minutes. ..." and has no button (right after sending "Back to the Inbox"); when it ended, the list is read again. With large text or
  on a low screen the headline and the button's bar scroll with the list, the bar after the last worker. The Rejects are in memory only: the app locking, leaving Inbox or
  the app being closed (by the phone too) closes the sheet and drops them. Opened again it starts with nothing rejected: a
  worker rejected before who has no warning shows "Will be approved", and nothing is sent without a new fingerprint question,
  which says how many are approved. A photo check of "No clear face", and any value of
  `face_chosen_by` or `hand_photo_check` the app does not know, counts as a warning.
  **Not built:** "Remind me", "Delegate",
  "Decided by me" and "Sent by me" against the server, the entry's photo.
  **Approve on the phone, started on a computer** (owner's P183, 4 Dec; `core` `Approvals` rows PP1-PP4, `Alerts`):
  verify, approve or pay pressed on a computer signed in by this phone's QR code (or a tablet) rings on the phone as
  the alert `approve_on_phone` with the fixed words "An approval was sent to your phone from a computer." (never the
  kind, a name or an amount), under the item's own mark, so it is removed like any approval. Several documents
  approved together send one more such alert with `about` = `approvals` and a mark of no item: it says "Several
  approvals wait on your phone" (never a number from the alert), its tap opens Inbox's list, and its mark is not
  counted; while it is shown another approval keeps its words, it stays when documents are decided, goes when
  Inbox reads `phone_pending` empty or is told this is not the key phone (never on a bare 404 or another 403; one
  that arrives during that reading stays; when its documents expire or are cancelled while Inbox is never opened,
  it stays until Inbox is next opened), rings once when sent twice, and its reminder says "Reminder: several approvals are still waiting". Every such alert that comes while the app is open has the list and `phone_pending` read again. The
  refusal `sent_to_phone` may carry `phone_request`; the app ignores it. Inbox reads
  `phone_pending` (GET) after `waiting` (the list shows first and is never held by it): the rows it lists then come
  first in Waiting, in its order, with the chip "From your computer" (`from` null or unknown: no source, the row
  stays). When an item's `version` differs from the version it had when its page last loaded on this phone, or from
  its `pressed_version` (the version when the button was pressed on the computer; U1-a, 5 Dec; then also at the first
  look; null says nothing; anything but text, or a blank text, makes the answer unreadable), "This
  item changed; review it again." is said under the row and on the item's own page above its decisions, by a row's
  tap and by an alert's; a page that did not load is not a version shown (the item is read live; deciding happens
  only on the open item, with the usual calls). A server without the call, or one that says this is not the key
  phone, lists no such rows; an unreadable answer is said under the list, and every row still waits and opens.

- **What the admin gave this app** (`bootstrap` `granted`, contract round 6; `core` `Access.granted`, rows G1-G5):
  `{module: number_receiver, state}` and `{module: site_boundary, site, site_label, expires_at, expires_in_s}`, read
  strictly (a damaged list is empty, never granted; a module the app does not know is left out), kept in memory from
  the server's own answers only (`Account.granted`: every start answer when the app comes to the front, and read again
  on the alert of a decision or of work while the app is open, off the alert's thread, one reading at a time, and
  dropped when a start answer came meanwhile), and empty after sign-out. `number_receiver` shows "Receive number checks"
  (b88) and `site_boundary` shows "Walk a site" (b91). The walk's sending rules
  are in `core` `BoundaryWalk` (our server PR S5, path table W1-W25, used by `WalkScreen.kt`): `add_points` carries
  `seq` (the walking number of the batch's first point) only for a server whose `contract` is the S5 one
  (`SEQ_CONTRACTS`); a lost answer, a server failure or `seq_gap` sends again from the right point by itself, `busy`
  sends the same call again by itself, `start`'s `session_open` with `yours` resumes the open walk from `count` + 1,
  and for the admin or the HR Head (`may_cancel`) asks "A walk is still open here. Cancel it?"; on an older server no
  `seq` is sent and a lost answer or an open walk is told, never guessed. b84b: a resume only into the walk the held
  points went to (W16), nothing sent or closed before the first point (W17), a `count` above what was sent is damaged,
  and a lost close is settled by itself: `boundary` is read, and an unaccepted walk gets the same signed close again
  (W18).

- **Round 8, work from home on the own check-in** (P174; `core` `Attendance` rows O38-O42): on a day the server marks
  `check_in_sites[].work_from_home_today`, the place line says "Work from home today (approved)." instead of inside or
  outside, and the fence never warns or blocks; a real location is still needed (never "without a location", a Poor
  GPS site too) and the selfie always goes with the own face check ("Work from home: a selfie with your own face check is
  needed."). `wfh_not_for_supervisors` says "Work from home is
  not for supervisors. Check in at your site."; an answer with `work_from_home` says "Work from home." on the result
  line. Work from home is asked with the leave in HR (R1).

- **Round 8, the network rule's heartbeat** (`core` `Heartbeat.kt`, rows H1-H8; `app` `PhoneBeat.kt`): while the
  setting `same_network_rule` is "yes" (B65; default "no"), this phone holds the taken sign-in key and the app is signed
  in and unlocked, `phone_heartbeat` (POST, no fields: no `network`, the app reads no network identity, only the
  connection's X-Request-ID header) goes at each new start answer (so also after unlock) and at resume, at most one a
  minute and one at a time (a send without a connection or with a server failure does not count), and then every `same_network_check_minutes` (B66, 15 to 30, default 15; the server's
  `check_minutes` when it sends one). `phone_only`, `network_needed` or `rule_on` false stop it until the next start
  answer, with nothing said; `ended` above 0 gives one quiet line on Sign out other devices ("Signed out N other
  devices: they were not on this phone's network."). **A closed or locked app sends none** (no WorkManager): the person's second devices
  may then be signed out with `network_mismatch`, never this phone. Cleanup row 2.79.

- **Sign out other devices** (the kill switch, owner's P183; `core` `Sessions.kt` with its path table KS1-KS7, `app`
  `SessionsScreen.kt`; under More, "This phone and the app", while someone is signed in): the person's other sign-ins
  from `my_sessions` (GET), each by its device in fixed words ("A computer signed in by this phone's QR code", "A
  tablet", "An Apple sign-in", "Another sign-in"; never the server's text, never the session's ID) with when it
  started and was last used on the phone's clock (a time outside the years 2000 to 2200 is unreadable); one button
  "End other sessions with your fingerprint" (`end_other_sessions`, POST, one request ID), offered also when the
  list could not be read, but not to an account that may not or is signed out. "Try again (the earlier request)"
  sends the same request after a lost answer or `in_progress`, also after leaving the screen and coming back; a
  repeat is said ("This was your earlier request.") and a fresh end then gets a new ID; two taps within 2 seconds
  are one. The answer in fixed sentences: how many sign-ins were ended
  ("This phone stays signed in."), "N approvals sent to this phone were cancelled.", each `not_ended` code
  (`signin_service`, `other_apps`, `tablet_block`) and "The tablet's key is blocked until the admin allows it again.";
  `phone_only` and the request-ID codes have their sentences, any other refusal a fixed one. The admin (the server's
  `manager` fact) also gets "Allow a tablet again": the person's user ID and a reason of 5 to 1,000 characters, signed
  ("Allow the tablet of <user> again. Reason: ..."), sent to `tablet_allow` with one request ID and done only when the answer's `code` is `done`; `not_allowed`,
  `own_request`, `reason_needed`, `not_found`, `signin_service_error` and the approval refusals each have a sentence.
  The list is kept for reading offline (b34); nothing else is kept on the phone, and the request IDs in memory are wiped at sign-out.

- **Attendance, worker by worker** (`core` `Review`, `app` `ReviewScreen.kt`): an attendance approval shows one card
  per worker (what was recorded, what is unusual, the photo on request). All are approved unless marked "Reject";
  a rejected worker needs a reason; the button and the fingerprint question count both sides ("Approve 4, reject
  1"), one fingerprint signs them, and the answer says what happened to each group. Entries the person marked
  themselves are shown and are not theirs to review. Rejecting all at once is the same step with one reason for
  all and covers only the person's own entries; nothing is signed from the narrowed list. The reasons offered fit the kind of approval. **Not live:**
  made-up workers, no photos; the server's calls (one decision and one reason per call) are prepared in the rules.

- **The normal alerts** (chat, mail, notices): one alert per kind with a count ("New messages in 2 chats", "3 new
  mails"); chats are counted by chat, not by message; a message in a busy room makes no sound, one to
  the person alone does; mail sounds only when its signal says `sound: normal` (P149; `silent`, none or anything
  else: no sound). (A "notice" kind exists in the rules but is not used: no notice signal
  comes from the server; a notice arrives as a chat alert for the Notices room.) With one chat or one mail the tap opens exactly that one, after
  the fingerprint. "Read elsewhere" lowers the count or removes the alert; looking at Chat or Mail removes that
  place's alert; approvals go by a decision only. **The chat server's own push** (P73) has no `kind`, so it is told
  apart by its shape and read strictly (`Alerts.chatPush`): a room ID with an event ID is a message, `unread` 0 takes
  the alert away, anything else, or too much of it, is dropped; the unread number is never shown. It is dropped too while
  nobody is signed in to the app and to chat, while a sign-out is due, without the lock's key, and while Chat itself is on
  the screen (C26). The same message pushed twice counts once (by a fingerprint of its event ID). The tapped room opens
  after the unlock, once chat has read its rooms, and only if it is one of them; leaving Chat before that, or another
  person signing in, forgets it.
  **While the app is open and unlocked** nothing is put over it: an
  approval shows one line at the top with one sound, chat and mail only change the number on their place. The
  numbers on the bar are the stand-ins' made-up counts; the real ones are the servers' own counts, never a count
  of alerts. **Not live:** only test signals exist; chat's wait for the alert gateway's two values in the build.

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
  One thing waiting: the alert says its kind ("Payment waiting", never a name or an amount) and offers "Open"
  (the test build without a server also "Approve" and "Reject" for its stand-in); it only opens that thing's detail in
  the app, behind the phone's lock and the app's fingerprint, where it is seen first and the decision is signed.
  The tap carries the server's mark and the sort's code (one of the app's own), accepted only with the app's own
  random word. **Nothing is decided on the lock screen.** Several waiting: "Open".
  On a phone in use the phone itself shows only a banner; where the person allowed the app to show over other
  apps (permission `SYSTEM_ALERT_WINDOW`, their own switch, offered on the Alerts screen) the same full page opens
  then too: only for an approval the phone did not know yet or a reminder the person asked for, never during a
  call, at most once a minute. The app draws nothing over other apps. Phones without that setting keep the banner.
  "Remind me in 2 hours" has no chooser (the hours are a setting, 2 by default). One thing is reminded of at most twice (P320): the first rings when asked, the
  second, set by itself, only from 07:00 to 21:00; then it stays under "Needs you now" as overdue. The list's own reminder (several things) is held the same way: twice for the same waiting things, the second by day;
  it is kept by the phone's alarm service and set again after a restart (permission `RECEIVE_BOOT_COMPLETED`). Rejected items and chat messages use the normal sound, mail and notices
  none; each kind has the phone's own switch. An alert
  decides nothing: a tap opens the app behind its fingerprint lock (asked again after 3 minutes away, by default) and shows the place. A lost key
  removes every alert, and a phone without its key shows none. The Alerts screen (under More) says whether alerts can show and what fixes it, and has
  "Test my alerts" for every person. Signals arrive through Google's messaging library (the messaging part only;
  its four values are private build properties, there is no settings file and no build plug-in). **This phone
  is registered** for the signed-in person (`mobile_push.api.register_device`, one phone per person) after each
  start answer and whenever Google gives a new address, once per sign-in and address, through the Saver and the
  signed connection with its own request ID; the address is kept in memory only and never logged (the phone keeps
  only a yes that it registered). Sign-out removes it (`unregister_device`) before the token is revoked, after any
  registration on its way (one lock, so none can arrive after the removal); when this run does not know the address
  it asks Google for up to 5 seconds. All of this is best effort and never shown: alerts that still come are dropped
  (a phone without its key shows none), and the server moves the address to whoever signs in on this phone next. Test builds have one button per kind of signal and show the
  phone's delivery address for one test from Google's console.
  **Until Chat and Mail are in a real build** (and for Inbox while nobody is signed in), a tapped alert (the list
  entry, the in-app line, the full page) says "Open this on the web for now." with "Open the web" (the server in the
  phone's browser) and "OK", instead of opening nothing; a place this person's roles or modules hide says "This is
  not available for you.", and the full page and the banner of a real build offer "Open" only, never "Approve". The full page blocks screenshots in a real build, as the app does.
  The tests arrive through the phone's alarm service, so they also come when the app was closed. "Remind me" is in every
  build (P320); after the second reminder the full page and the banner offer "Stop" in its place (stop the ringing; the
  alert stays in the list). The server's own reminders come besides.
  **Where each kind of signal leads (b11):** `approval`, `verify` and `returned` with one thing waiting open that item
  in Inbox by its mark (an attendance entry opens on the phone, "Returned before 1 December" says HR closes
  it, other kinds say in plain words that they stay in the list until the app can open them; never the web, b114); several waiting, or a `reminder`: the Inbox list; `given` and `overdue` (work, a
  normal sound, its own phone switch "Tasks") lead to Tasks; mail to More, Mail; chat to Chat; a real build without
  that place says "Open this on the web for now.". `remove` clears decisions, what came back and work; each reading of
  the Inbox list also takes away the alerts of marks it no longer lists (a lost removal; never one whose alert arrived
  again while the list was being read, and only decision alerts: the list holds only `decide` records, so a `work`
  alert that shares a decision's mark stays, N30), and a removal while the app
  is open makes the frame read Inbox's number (and, with Inbox on screen, its list) again, as an arrival and a return
  to the app do, after half a second so a burst is one reading. When such a later reading fails, the list on screen
  stays with a notice that it could not be read again and "Read it again" (the bar shows no number); only a first
  reading that fails says "Nothing could be read". A `remove` whose `seq` is lower than the highest kept for the shown
  alert (a late removal of an earlier alert for the same thing) is ignored; the kept `seq` never goes down (an older
  alert arriving late, or one without `seq`, leaves it); a damaged `seq` never removes an alert;
  a new alert is always shown. Sign-out clears every alert, the reminder and what they remembered.
  The Alerts screen also says, while signed in, "This phone gets your alerts." or "Not registered yet: open the app
  while connected." (never the address), and under "When the app is closed" the steps for this phone's maker
  (Samsung, Xiaomi/Redmi/POCO, Oppo/Realme/OnePlus, Vivo/iQOO, others), whether Android's battery optimisation is on
  for the app, and "Open this app's settings" (the app's page, else the battery list, else Settings). It never
  promises that alerts will arrive.
  **Once by itself after sign-in (P334):** core `batteryStep` decides, `BatteryAsk` keeps what was asked. On every phone
  Android's own battery question (`REQUEST_IGNORE_BATTERY_OPTIMIZATIONS`), after one line of the app; the settings pages
  only when it does not open. Then, on Xiaomi/Redmi/POCO, Oppo/Realme/OnePlus and Vivo/iQOO, one card on Cockpit with the
  maker's steps, also after "Allow", which does not switch on the maker's Autostart. Each once per install (sign-out
  keeps it), never together, only over the first page.
  **Alerts asked for by itself (P382), before the battery:** `AlertAsk` keeps what was asked, once per install. Where the
  phone does not allow the app's alerts (Android 13 and newer), the app's own page comes over the first page after sign-in
  and "Allow alerts" opens the phone's question. `alertLine` is Cockpit's line while approvals cannot ring (alerts off, the
  kind "Approvals: ringing" off or silent), for everybody; its button opens the phone's question once more, then the
  phone's settings. It wins the place of the battery card. The phone's own test has its own two entries and its own "Stop",
  so it never replaces or silences a real approval's; while one rings, a test shows only its entry.
- **The app's own sign-in key (P82, the owner's contract d6097fb):** `core` `WebAuthn` writes the WebAuthn bytes (client
  data, authenticator data with user present and verified and never backed up, counter 0, the COSE P-256 key, the
  `android-key` attestation object, strict canonical CBOR); `AppKey` makes one key per account in the phone's chip
  under the lock's rules. **Enrolment** (`core` `AuthFlow`, `app` `KeyFlow.kt`, path table FL1-FL21): on the first
  `approved` answer with `invitation_url` (or the verified App Link `/erp-mobile-invite` on the ERP host, only for a
  request this phone sent), the token is read from the link's fragment and the flow `erp-mobile-enrollment` runs at
  the app's own sign-in address through the flow API, in its own cookie jar (`X-authentik-CSRF` on every POST, no
  redirect followed): the registration, the key (origin exactly `https://<sign-in host>`, its rp ID, the challenge
  as received), the WebAuthn answer (`transports` ["internal"], `authenticatorAttachment` "platform"), the same
  attestation again in the prompt step, then `xak-flow-redirect`: the key is confirmed. `APP_KEY_REFUSED` deletes
  the key; every refusal has its sentence. **A lost answer or a second start (P395, FL20, SU18, SU19):** after the key was
  sent, a step without an answer is read again by the app itself (a GET, three times), and nothing is sent twice by
  itself. A new start keeps a key nobody confirmed until the service asks for a new one or says it does not hold it, or the
  person asks for access again ("Request access", "I had the app before", "Ask again", "Start again"). After
  "Invalid invite" the page names that key's account and offers "Sign in with fingerprint" with it (`SignupDesk.tryKey`):
  only the person's tap and fingerprint start it. **The app's own sign-in (3a):** PKCE S256 as before, each redirect taken
  by the app itself on the ERP or the sign-in host only, the flow API at `/if/flow/<slug>/` (identification with the
  user name the key was made for, the passkey step signed with the fingerprint), up to the return address, which goes
  through the same checks and token exchange as before. `APP_KEY_SIGNIN_REFUSED` offers the sign-up again. "Ask for a
  new key" is offered only when the phone's key can never sign in again (its count or record is lost), or the sign-in
  service says the account has no key or asks for other keys than this phone's (the key is kept until the person
  says yes), never after no connection, a suspension or an ended session, and it asks once first; giving it up leads to
  the re-key ("your key is gone" offers the re-key only when an enrolled key went with the lock's key). Besides a sign-in the key signs only a payload under one of two fixed first lines (PK35). Test
  builds keep "Sign in in the browser" beside it (`TestParts.browserSignIn`; cleanup list). **Open:** the ERP's
  token for the app's own sign-in (see the handbook, P82 point Q1).

- **One sign-in for the ERP, Chat and Mail** (P392, `app` `OneSignIn.kt`; 24 December 2026): after the app's own sign-in its
  cookies wait in memory (`SignInJar`) for the start answer; then mail and chat sign in with them by themselves, once, one
  after the other, 60 seconds in all, each with its own code, PKCE proof and client; then the cookies go. A tap on "Sign in
  to chat" or "Sign in to mail" is a round of its own with fresh cookies and one signature, whose question names the
  service. The lock, a sign-out, a wipe, any ending of the ERP's sign-in and 10 minutes end every round at once
  (`SignInJar.endAll`). A round never touches the sign-in key, `SignupStore`, the ERP's tokens or the door. A round walks to
  two hosts only, the service's own and the sign-in service, and stops at anything it does not know (`KeyFlow.Round`).
  Not in a production release (`CHAT_AND_MAIL`).

- **Verify my number** (`core` `NumberCheck`, `app` `NumberCheckScreen.kt`; P184, owner 4 Dec 2026), under More, "This
  phone and the app", while someone is signed in (never a stand-in): the person's own phone sends one text message with
  a one-time code to the company's receiving number, and the server matches the code and the sender with the mobile
  number on the person's record. "Verify my number" asks the server for a code (`number_check_start`, through the Saver
  under one request ID: a lost answer is tried again with the same ID, so no second try is used) and opens the phone's
  messaging app with the server's `to` and `text` filled in exactly as sent (`ACTION_SENDTO`, `smsto:`; the app has no
  SMS permission and never sends a message itself): "Your messaging app opens with the text ready. Press Send there,
  then come back." The time the code has left counts down on the phone's steady clock; while it has time left only
  "Open the message again" and "Check again" are offered (a new start would spend a try and end the waiting code), and
  the status is read again every 20 seconds, only while the app is in front and only until the time is over; a code the
  server says ran out, matched or came from another number is forgotten on the phone. A `to` that is not `+` and 6 to 15
  digits never reaches the messaging app ("The answer has a number this app cannot use. Ask your admin."). `number_check_status`
  gives the state, each with its fixed sentence and a status pill: not verified yet; waiting; "Your number is
  verified."; "The code ran out. Ask for a new one."; "The message came from a different number. Use the SIM of the
  number on your record."; and, first whenever the server says so, "Your manager will call you to check your number.";
  with "N tries left today". Refusals: "Number checks are not switched on yet.", "There is no mobile number on your
  record. Ask HR.", "Today's tries are used up. Your manager will call you." The person's number is never typed and
  never shown (no answer carries it); the code is never shown; `request_status` is not asked (it never returns the
  code). **The project manager's fallback:** "Number checks waiting" (`number_checks_pending`) appears only when the
  server lists someone (no role is guessed); an Inbox row or alert for a `Phone Number Check` opens this tool for who
  has it (`Approvals.lead`), never the browser: the person by name (else Employee ID, never the mail address) and the
  number on record to call; the page confirms with a reason (5 to 280 characters) and the fingerprint
  (`number_check_in_person`, through the Saver, Try again with the same request ID), each refusal in plain words.
  Everything kept (the start's ID, the live code, the in-person IDs) is in memory and goes at sign-out.
- **Signing in on a computer, the own QR route (P82; ported from the owner's trial `Hybrid.kt`, 2 Dec; switched off again
  9 Dec, b66, until the live test):** the phone side of the FIDO hybrid transport (CTAP 2.2, 11.5) in `core`
  `hybrid/` (the QR code, the advert, the Noise KNpsk0 handshake, the encrypted channel, CTAP2 getAssertion, the time
  limits, one sign-in at a time, each code once; path table H1-H24) and `app` `hybrid/` (the relay's WebSocket over
  the phone's own TLS, the Bluetooth advert, the screen More, "Sign in on a computer", the key through `AppKey`). The
  crypto is the platform's; HKDF, the Noise steps, the point decompression and the CBOR reader are written here and
  tested, also against fixed outside values: RFC 5869 cases 1-3, Chromium's KnownQRs point in full and SEC 2's base
  point G, 40 Wycheproof P-256 point cases (Apache-2.0, as data), and an advert built from fixed parts. The relay is
  the standard's number 0 (Google's; owner's decision). The code is read by `hybrid/QrReader.kt` (MD, 5 Dec 2026):
  ZXing core 3.5.4 (QR codes only) on the brightness of the app's own CameraX frames, with a preview and no photo
  taken or saved; the camera is asked for as the in-app camera asks it and stops on Back and when the screen is left;
  only a `FIDO:/` code goes on, any other says "This is not a computer's sign-in code. ..." and reading goes on. (The
  admin's change from the computer uses the same reader with its own kind of code, also where this route is off.)
  A computer's sign-in is signed with the app's key after the fingerprint, with an even counter (the owner's P173, AppKey
  PK34); the fingerprint question adds "Only if you just scanned the code on the computer in front of you."
  Tightened after an outside review (9 Dec, b66): **no key is ever made on this route** (makeCredential gets CTAP
  "invalid command" and the sign-in ends before any fingerprint is asked); getAssertion with "up" false is refused
  ("invalid option"); getInfo claims only "FIDO_2_0"; the tunnel ID is upper-case hex as Chromium writes it; list
  entries of another type than "public-key" are skipped; the end fills the code's secret, the handshake's keys and
  the channel's keys with zeros. One switch, a per-build setting since the owner's agent's K11 review (17 Dec 2026,
  b130): `HybridRoute.ON` is `BuildConfig.QR_ROUTE`, from the Gradle property `erpQrRoute` (`on` or `off`, default
  `off`; anything else stops the build). Off, More and Cockpit's QR button say it is not ready. A test build is made
  with `-PerpQrRoute=on`; `checkAll` runs without it (the tests check the default is off), and a production release
  refuses it (RC5) until the owner decides. Any build with it on stops unless `erpServer` is the test site (its host
  is `erpTestServer`'s, and `erpSignInHost` is `erpTestSignInHost` when that is set; owner's agent, 22 Dec 2026; with
  no test sign-in host set, the build cannot tell the sign-in service apart; the test site shares it), and
  `HybridRun.start` refuses while it is off. When on, offered where `erpSignInHost` is set, on a phone (never a
  tablet: K15c, refused until the owner says otherwise) that can send Bluetooth LE adverts. After the K11 review also:
  a code of a kind other than "ga" is refused when scanned (a code without a kind counts as a sign-in) ("mc", make a
  key, with its own sentence), before the relay or the advert (H24); a fault while starting opens the one-at-a-time
  gate again; the handshake is tested against a computer without the QR code's private key (its frames are never
  accepted) and against a fixed-key vector from an independent Noise library (noiseprotocol 0.3.1;
  made again with `tools/noise_vector.py`, not run by `checkAll`). Whether the test site's sign-in service
  accepts a computer signed in through the app's key is not known here.
  Risk notes: (L6) the Bluetooth nearness check proves that the computer heard this phone's advert, not that it is in
  the room: someone with a Bluetooth relay near the phone can forward the advert to a computer far away, and the
  protocol cannot stop that. What limits it: the person must have just scanned that computer's code, the fingerprint
  question says so, each code works once, and the sign-in ends after 3 minutes.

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
- **Two admin switches (the MD, 9 Dec; not in the server's settings table yet, so the default "no" holds until it sends
  them):** `face_approve_on_phone` (B69: project managers approve team photos on the phone, see Faces to check) and
  `signout_on_unauthorized_client` (B70: when the login service answers a token request with `unauthorized_client`,
  yes signs the person out like `invalid_grant`, no keeps the sign-in and treats it as no answer; `SignIn` S35).
- **A step for someone else is always signed** (A7): the fingerprint settings for one's own requests and for small
  task steps cover only the person's own leave and their own tasks.
- **Test builds only:** More → Test builds only → *Settings preview* shows every setting, its value and whether it
  came from the default, the server or a change on this phone, and lets the tester change them for the stand-ins.
  Until the bootstrap exists, test builds start from a stand-in server that sends only the made-up mail domain. Like
  the other previews it ships as unreachable code: it cannot be reached in a real build.
- **Test builds only (b102):** More → Test builds only → *Make my key from an invitation* makes the sign-in key from
  an administrator's single-use first-enrolment invitation (sign-in service contract 5), for a test site where no
  administrator has a key phone to approve a sign-up. The link is pasted (a hidden field) or opened: while someone is
  signed in and this phone has no open request of its own, the app link brings it to this page (otherwise it is
  refused as before). It is read with `Signup.invitation` (https, this ERP host, the invite path, the fragment only,
  the app's own flow), held in memory only, and run by the sign-up's own key steps (`SignupDesk.testInvitation`): the
  fingerprint question names the account, another person's data is named and wiped only on the tap. A real build has
  no such page (src/release TestParts draws nothing, `invitations = false`) and `checkReleaseContents` fails if the
  page or the desk step is inside the release APK. **This phone** says in every build whether the phone holds the
  person's sign-in key (the key the login service took).

## Contents

- `core/`: the rules module and its tests.
- `app/`: the Android app.
- `pn/`: the private network's node (b94, stage 1, not in the app yet): a small Go package on `tailscale.com/tsnet`
  v1.106.4 (userspace, no VPN; Go 1.27.4; the build tags of `pn/tags.txt`, so no log upload), with a proxy on
  127.0.0.1 that lets the app's own HTTPS reach exactly the server's name, carried to its private address. Its test
  runs only against a test control server (`PN_CONTROL`, two one-time keys) and is skipped otherwise. Stage 2 (b98):
  `pn/build-aar.sh` builds the Android library (`pn/out/pn.aar`, arm64-v8a only, gomobile from go.mod's pinned tool
  lines, NDK r27d and a Temurin JDK checked by SHA-256, 16 KB pages) on a build machine only; the library is never
  committed. Gradle builds it in only with `-PpnShip=true` and when its SHA-256 is the one in `pn/pn-aar.sha256`
  (`checkPnLibrary`, before every build), through `PnLibrary` and `app/src/pn/.../PnBinding.kt`; a release with it
  needs every module of `pn/go.mod` in the notices' section 7 (`checkReleaseContents`). Otherwise (`app/src/nopn`)
  `PrivateLink.library` stays null. A pin change is merged only after a second machine with empty caches built the
  same SHA-256. A 32-bit phone cannot load the library: its join fails and the app works as before.
  **Not live:** the regular build has no library, so the setting `private_network` (B71, no by default) on gives one
  quiet line and changes nothing; the owner's control server and how the library reaches the build are his to
  decide. Off, every connection is opened exactly as before; the Go library is loaded only at a first join.
  Stage 3 (b108, off by default, core rows PN13-PN23): the join call is the server's
  `custom_hr.api.pn_join`, a signed decision (POST `{"request_id": ...}` with `X-Signed-Decision`): only after the
  person taps Join under This phone and gives one fingerprint ("Allow this phone to join the company network"), with a
  new request ID every time and never sent again by the outbox (a signature counts once); each refusal code is said in
  the app's own words, and This phone offers Join again where a new try can help; the tunnel's
  certificate must also match one of the pins the company system sends (`private_network_pins`, B74, current and next,
  any key of the chain the phone's own trust rules verified for the server's name, never the certificates as sent;
  none from the default or a change on this phone; no pins: never joined; no match: "unsafe",
  never a fallback); while the node is not joined, the server's calls use the normal route only when
  `private_network_fallback` (B73, yes by default) allows it, otherwise they are held as "no connection" (sign-in, the
  start answer, the join and exactly GET `/app-download/app.apk` (PN25) excepted; the rule read at every call, and kept on the phone for a background send and the
  time before the start answer), unsent work stays and goes by itself once joined. More → This phone shows
  "Company network: Off / Joining / On / Not joined" (mark and words, with the reason) and "Background running" (the
  maker's steps and the settings button, as under Alerts). Waiting for the owner (`OWNER-AGENT` in the code, #225
  3e-3g): the pins' setting and which key is pinned, the fallback's name and default, the one-time background page.
- `build.gradle.kts`: pinned versions and the one check command.
- `gradle/verification-metadata.xml`: the SHA-256 checksum of every library and build tool; a changed or
  unexpected file stops the build.
- **No statistics to Google** (MD, 30 November 2026): MediaPipe (the in-app camera's face finder) and the messaging
  library both send usage or delivery statistics through Google's data transport. The manifest removes the
  transport's only backend (`TransportBackendDiscovery`), so the transport refuses every event. MediaPipe's own
  engine also carries an uploader of its own (to `play.googleapis.com`), so `res/xml/network_security.xml` refuses
  Google's logging addresses outright with pins no certificate matches. Text checks fail if either goes. **On every
  update of MediaPipe, Firebase or CameraX:** open the final manifest
  (`app/build/intermediates/merged_manifest/debug/.../AndroidManifest.xml`) and check that no `datatransport` backend
  or other statistics service came back under a new name, and look in the libraries for new logging addresses to add
  to `network_security.xml`.
- **Four trusted roots** (owner, CH3-ERP): the app's own connections (ERP, mail, chat) trust only ISRG Root YR and X1
  (backups X2 and YE) from `res/raw/chat_root_isrg_*.der`, through the base-config of `network_security.xml`; the
  phone's built-in store is kept only for Firebase Installations, FCM registrations and the QR relay. If a server of
  ours moves to another certificate authority, the app cannot reach it until it is updated.
  A refused certificate (or one for another name) is its own reply, `Reply.Unsafe`: "This app cannot connect
  safely. Update the app.", never "no signal", so the offline copies and offline rules never see it (sign-in steps:
  cleanup 2.84). Only the app's own update says it in words of its own (P384, `UpdateWords`).

## Requirements

JDK 17, the Android SDK (platform 37) and Gradle 9.9.2 or newer (older Gradle versions have open security
advisories, see `docs/decisions.md`). No Gradle wrapper is committed. The app needs
Android 9 or newer.

## Reuse

`core` has no dependency besides the Kotlin standard library and can be copied into any Kotlin project. The
building blocks in `app` depend only on Compose Material 3.

## Configuration

The app's name, as people see it on the launcher, the Welcome titles and the sign-up approval, is set privately:
`erpAppName=...` in the user's own Gradle properties (for example `~/.gradle/gradle.properties`), never in this
repository, because it is the company's name. Letters, digits, spaces, dots and dashes, at most 40. Not set, the app
is called "ERP". A production build (a release with `erpServer` set) without `erpAppName` stops with a message that
says so. Nothing the app does depends on the name.

Whom the notice about the phone reports (P331) names, a name and a phone number, is private in the same way:
`erpReportsContact=...` in the user's own Gradle properties, never in this repository and never on the command line
(command lines are logged). Letters, digits, spaces and `. , ( ) + -`, at most 80. An app that is made with `erpServer`
set, a test build too, sends reports, so without a contact (letters and at least 10 digits) it stops with a message that
says so and never repeats the value (`reportsContactProblem`, tried by `checkProductionGuard`). Without `erpServer`, as in
the public checks, none is needed and no notice is shown.

The server address is set privately as well (`erpServer=https://...` in the user's own Gradle properties, outside
this repository). Without it the build reaches no server. The same holds for alerts: `erpAlertsApp`,
`erpAlertsKey`, `erpAlertsProject` and `erpAlertsSender` (the app's values in the deployment's Google project).
Without them the build shows test alerts and receives none.

Sign-in needs three more, also private: `erpClientId` (the public ID of the server's OAuth client for this app;
not a secret, but the deployment's own), `erpAppLinkHost` (the host of the return link; the server's own host
when not set) and `erpAppLinkPath` (default `/signed-in`, the server's return path since contract 64089e43b406; the App Link
filter follows the same setting). The server registers `https://<host><path>` as
the client's return address and serves `/.well-known/assetlinks.json` on that host, publicly, with the app ID and
the signing key's SHA-256. Without a client ID the build signs in nowhere and says so.

The app ID defaults to the neutral `com.example.erp.next`. A deployment sets its own in a private
`gradle.properties` (`erpAppId=...`), never in this repository. Signing keys and service files stay outside the
repository (`.gitignore`).

## Release build

Release plan of 6 December 2026, step 2 (builder b44).
Decided by Claude under the project rule "decide tooling yourself":

- **Version** (plan section 1): `versionName` `MAJOR.MINOR.PATCH`, Release 1 = `1.0.0`; `versionCode` =
  `MAJOR*10000 + MINOR*100 + PATCH` (1.0.0 = 10000), never reused, never lowered; a way back is a new, higher number
  with the old code. Every build that is not a production release says `-test` after it (`1.0.0-test`): test builds
  always, a release built without `-PerpProduction=true` as well. A file whose version ends in `-test` is never
  published on production's download page; nor is one that says `-test.<number>`. `checkReleaseContents` checks that name and number agree.
  A test build may carry its own number (owner, 21 Dec 2026): `-PerpVersionCode=<digits, above 10000>` (the caller
  computes 100000000 + minutes since 1 Jan 2026 UTC) gives a debug build that `versionCode` and the name
  `1.0.0-test.<number>`, so each test build installs over the one before; the update line compares that number between
  test builds only. A production release never reads it.
- **The phone test's release build** (P387; the owner, 24 Dec 2026): a release built with `-PerpVersionCode` and without
  `-PerpProduction=true` is the real build (R8, not debuggable, no test material) for the phones of a test. It carries that
  number and the name `1.0.0-test.<number>`, "TEST" after the app's name and on its icon (`app/src/testRelease/res`). It
  also shows the real Chat and the real Mail (`CHAT_AND_MAIL`, false in a production release and in a release without a
  number), never their stand-ins; `checkReleaseContents` stops when either page is missing from its file, or is in the
  file of another release, and when the ERP sign-in's return link is missing or any link but it and an invitation's is there. **One command makes the file:**
  `gradle :app:checkReleaseContents -PerpVersionCode=<number>`, with the private values set; it builds
  `app/build/outputs/apk/release/app-release-unsigned.apk` and checks it. `assembleRelease` alone skips these checks of the file. It is
  signed after the build with the test certificate, so it updates the test app on a phone; a production release has the
  release key, which only the key holder has, and `checkSignedApk` refuses every file whose version says `-test`.
- **A test build with its own number** (debug or release) stops without a server, when that server is not the test site
  (`erpTestServer`, compared by host), when any other address in it (sign-in, return link, chat, chat's alerts, mail) has
  a host that is neither that one nor in `erpTestHosts` (the test site's hosts, private, spaces or commas between them),
  together with `-PerpProduction=true`, and when `erpTestServer`, `erpTestHosts`, the app's ID or a sign-in, chat, mail or
  alert setting is empty (`testBuildProblem`; the message names the settings, never a value): one was handed out without
  the chat and mail settings, and neither page could open. `checkProductionGuard` tries it with each of them empty and
  with each address elsewhere.
- **R8 on** (RC2): code and resources shrunk, nothing renamed (`-dontobfuscate`, plan question 2: a crash report stays
  readable without a mapping file), file names and line numbers kept, `Log.v/d` removed (`app/proguard-rules.pro`).
  R8 still merges, inlines and outlines code, so a frame can name the class code was merged into: the build's
  `app/build/outputs/mapping/release/mapping.txt` is kept privately with each production release to read reports
  with `retrace` (R8 ignores `-optimizations`; its no-merging options are test-only). Protocol buffer messages keep
  their fields (read by name).
  ONNX Runtime and MediaPipe ship no keep rules and their native code finds Java classes by name: both are kept whole;
  `checkReleaseContents` checks that every Java class named inside a native library is still in the release.
  Chat's engine (matrix-rust-sdk's uniffi bindings) and JNA ship no rules either (P324): both are kept whole, and the
  check covers JNA's native library too. The check covers the map's library as well (org.maplibre). Chat's native library names
  none of its Java classes (JNA binds them from the Java side), so every class of its AAR (`org.matrix`, `uniffi`) must be in the file. The face add-on's MiniFASNet goes in as LiteRT only: its .onnx pair stays out
  of the APK (`ignoreAssetsPatterns`).
- **Unsigned** (RC1): the release has no signing setting; the output is `app-release-unsigned.apk`. The key holder
  signs it with `apksigner` (v2 and v3); the signed file is checked again with
  `gradle :app:checkSignedApk -PsignedApk=<path> -PunsignedApk=<path> -PsigningCertSha256=<digest>` (RC13): the SDK's
  `apksigner verify --print-certs` accepts it and its only signer certificate has the release key's SHA-256 (given
  privately, never in the repository and never printed); its version (read with `aapt2`) has no `-test` in it; it is the
  frozen unsigned file apart from the signature (every entry by the SHA-256 of its bytes); no test material, the
  notices, 16 KB pages. `checkReleaseContents` tries these on every build: a forged copy that keeps an entry's old CRC
  is caught, apksigner refuses the unsigned file, aapt2 reads its version. If the release key is ever rotated, give the new key's
  digest: the check accepts exactly one signer certificate.
- **Certificate trust** is not changed here: `network_security.xml`'s roots are a separate piece. Checked here (RC6):
  no cleartext, no user-added certificates, no debug overrides.

**A production release** (plan step 5) is built with `gradle :app:checkReleaseContents -PerpProduction=true` and the
production values in the private `gradle.properties`, plus `erpTestServer` (the test site's address, private too).
It refuses to build (RC5) when `erpAppId`, `erpServer`, `erpClientId`, `erpSignInHost`, one of the four alert values
or `erpTestServer` is empty (or spaces only), when one of `erpServer`, `erpSignInHost` and `erpAppLinkHost` (the
server's when not set) has no host or has a test site's host (`erpTestServer`, and `erpTestSignInHost` when set, both
private) (compared in any letter case, a port, a path or a final
dot ignored), when `erpFaceModels` is set (RC16: the regular app only), or when `erpQrRoute` is `on` (the QR route,
until the owner decides). `checkProductionGuard` (part of `checkAll`)
runs the guard over made-up cases, and the QR route's own guard (any build with `erpQrRoute=on` must have `erpServer`
on the test site's host). The messages name the setting, never its value. `gradle checkAll` builds the same release without
the switch, with the building PC's values and a `-test` version.

`checkReleaseContents` (part of `checkAll`) checks the unsigned release APK: no signature (RC1), no test material
(RC3, RC4), the version rule, the notices against the release libraries (RC10), the native libraries' Java classes
(RC2), 16 KB alignment (RC13), and on the **merged** release manifest (the app's and every library's): not debuggable
(RC4), only `MainActivity` open to other apps besides Google's alerts receiver and AndroidX's profile installer, each
behind its permission (RC8), and every permission (`uses-permission` and `uses-permission-sdk-23`) with its reason
below (RC9). It also tries `checkSignedApk`'s comparison on copies of the APK.

**Size (RC16), 8 Dec 2026, b44 (main f795f70c merged):** the unsigned release APK is 109,618,947 bytes (104.5 MiB), without face models;
nearly all of it is the native engines for two phone kinds (64-bit and 32-bit ARM), stored uncompressed and 16 KB-aligned
so the phone maps them in place (ONNX Runtime alone about 62 MB). The scan finds 19 Java classes named inside the
engines' native code (ONNX Runtime 13, MediaPipe 6): all inside.

Still open from the list: RC14 (the production contract fingerprint goes into `KNOWN_CONTRACTS` when the batch that
goes live is known: a step of the freeze, plan step 5), and the release-day reviews (RC10-RC12 are checked on every
build already; the MASVS review is plan step 4).

### Permissions in the release

The merged release manifest asks for exactly these (the app's own ID is written APP); `checkReleaseContents` fails
when one is added or removed without its line here. No SMS or MMS permission, notification listener or accessibility
service, also not from a library: Google Play Protect then blocks the install from the download page. The task
`checkDebugInstallsFromTheWeb` / `checkReleaseInstallsFromTheWeb` stops the build before an APK or a bundle with one is written.

| Permission | Why |
|:--|:--|
| `android.permission.INTERNET` | The connection to the one server of the build |
| `android.permission.ACCESS_NETWORK_STATE` | The face files download by themselves on Wi-Fi only (P135); Google's alerts library checks the connection |
| `android.permission.POST_NOTIFICATIONS` | Alerts (asked on Android 13 and newer, by itself once after sign-in, P382) |
| `android.permission.USE_FULL_SCREEN_INTENT` | The full page over a locked screen when an approval rings |
| `android.permission.SYSTEM_ALERT_WINDOW` | The same page while the phone is in use, only when the person switched it on; nothing else |
| `android.permission.REQUEST_IGNORE_BATTERY_OPTIMIZATIONS` | Android's own question whether the app may run in the background, asked once after sign-in (P334); Google Play may refuse it if the app is ever published there |
| `android.permission.RECEIVE_BOOT_COMPLETED` | "Remind me in 2 hours" set again after a restart |
| `android.permission.USE_BIOMETRIC` | The fingerprint lock |
| `android.permission.USE_FINGERPRINT` | The same on Android 9 (added by AndroidX Biometric) |
| `android.permission.ACCESS_FINE_LOCATION` | Attendance: where the phone is at check-in, while the app is in use |
| `android.permission.ACCESS_COARSE_LOCATION` | The same, when the person allows only the approximate place |
| `android.permission.ACCESS_BACKGROUND_LOCATION` | Site entry and exit times (P288): only where the company switched it on and the person allowed "all the time"; the phone notes only when it enters or leaves the person's own site during the shift, never a position |
| `android.permission.CAMERA` | The in-app camera: selfie, the worker's photo, the computer sign-in's QR code |
| `android.permission.BLUETOOTH` | Signing in on a computer: the phone announces itself nearby (Android 11 and older) |
| `android.permission.BLUETOOTH_ADMIN` | The same (Android 11 and older) |
| `android.permission.BLUETOOTH_ADVERTISE` | The same (Android 12 and newer, "Nearby devices") |
| `android.permission.REQUEST_INSTALL_PACKAGES` | The app's own update (P384): a newer version of itself, from its own server and checked, given to Android's installer; Android asks the person to allow it once |
| `android.permission.WAKE_LOCK` | Google's alerts library: an alert is handled while the phone sleeps |
| `com.google.android.c2dm.permission.RECEIVE` | Google's alerts library: receiving alerts |
| `APP.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION` | AndroidX: the app's own in-app receivers stay closed to other apps |

## Tests

```
cd mobile-native
gradle checkAll
```

runs the rules module's unit tests (1351), Android lint with warnings as errors, the app's screen, connection and sign-in tests (2009, one of them skipped) and a
debug build. CI runs the same command on every push and pull request (job `native-app` in
`.github/workflows/check.yml`, Gradle 9.9.2 checked against its published checksum). Since P312 it runs once per push
(a newer push cancels the older run), only when a file under `mobile-native/` or the workflow changed (otherwise the
job ends green with "no app file changed: app build skipped"; a push to main always builds), never for a description
edit, and with Gradle's downloads and Robolectric's pinned Android jars kept between runs. Test and build results come from the build cache while every declared input is unchanged; to force a
fresh run by hand, add `--rerun-tasks` (for example `gradle checkAll --rerun-tasks`).

**No silent skip** (`checkSkippedTests`, part of `checkAll`, P312): it reads the test reports and fails when a test was
ignored or skipped by an assumption and is not in `allowed-skips.txt` (`test id | reason`); a line there that skipped
nothing gets a warning.

**The face rules' 82 cases** (`RulesTest`, P309) run in every build on made-up strangers (random numbers from a fixed
seed, never a face). They run a second time on the real stranger numbers, which need the strangers file from the face
models folder, never in this repository. `gradle checkAll -PerpFaceModelsForTests=<folder>` hands the folder to the unit tests only, so the app
under test stays the regular one (no face add-on; `erpFaceModels` still means a field build with the models inside, and
is used by the test when the new setting is not given). With the folder set, a missing `strangers.bin` or one whose
SHA-256 is not the app's own pin (`STRANGERS_SHA256` in `face/Trial.kt`) fails the test; without it that second run is skipped and says "SKIPPED".
The other files in that folder are pinned in the repository too: `deployment/face-models.json` (each file's
SHA-256) and, for the two `.tflite` files, `face/FaceFiles.kt`; a build machine's folder is checked against those sums.

**The call budget** (`CallBudgetTest`, b57) counts the server calls against a pretend server and fails, naming the
call, when a change adds one: an app open on Cockpit makes 8 reads (the start answer once, not once per half of the
attendance cards), in two waves of at most 2 on their way at once each (b58's lanes); the sign-in's own start answer at an unlock is 1 more (`AccountTest`
cb0); one signed check-in makes 4 (step, check-in, then the start answer and the days again); three marks waiting
when the signal returns are sent one at a time. Verify my number and a sign-up's waiting screen ask again only while
shown, every 20 s +-20 % (core `PollSpread`), and the tasks are no longer read at midnight by a timer.

**The lanes and the busy hold** (core `Lanes`, b58; path table L1-L12): attendance and the outbox (lane 1) pass no
lane and wait only for their own call's "slow down"; the person's tap (lane 2: a screen opened, Try again there) waits
in no lane either, one try (both take their turn among the 4 ordinary calls, P333; a signed decision has the 2 kept ones); background reads (lane 3: Cockpit's readings and the bar's numbers, marked by `OfflineReads.background`
and decided in `KeptCopies.around`, where every screen read passes) go at most two at a time, are not sent during the
busy hold (a kept copy with its "Shown as of" line, else "Please try again later."), and the same read within 5 s is not
sent again unless the person tapped, a save went through or something arrived in between; one recovery pass runs at the hold's end (core `Recovery` R15: "It is read again by itself shortly."); big transfers (lane 4: the face files, through
`Account.fetch`) go one at a time and wait while waiting attendance is being sent or the busy hold is on (at most 30 min).
The busy hold is one shared "come back after" time from any 429 or 503 with Retry-After (b56 `SlowDown`, steady clock,
so a change of the phone's clock does not move it); every sign-out, ending and key erase clears it.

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

The face code contains code ported from OpenCV 5.0.0 (Apache-2.0, with BSD-3 portions incl. Berkeley SoftFloat):
`FaceLab.kt` (from color_lab.cpp, clahe.cpp, softfloat.cpp) and the homography in `FaceImage.kt` (from fundam.cpp,
ptsetreg.cpp), each with its upstream notices. `THIRD-PARTY-NOTICES.md` holds every notice word for word: the ported
code and OpenCV's COPYRIGHT file, every library in the release build (made by `tools/notices.py` from the Gradle cache),
ONNX Runtime's third-party notices, the face add-on's files and the Apache License 2.0. The build bundles it, the app
shows it under More → Licences, and `checkReleaseContents` checks that the release APK carries it.

## AI-assisted development

Written with Claude Code and checked by the developer.
