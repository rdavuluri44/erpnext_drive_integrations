# The Windows client ("WC")

**State:** step 1, the first version, is built (P198, 25 December 2026). **Nothing is released, on test or on production.**
The program and its full package pass their checks on GitHub's Windows; with the real private network, server and phone it
has not run yet (section 7). **Its second round** (calls in Chat, the tick between Windows clients, approval that renews by
itself, two more notifications, the pause) is built and joined, and passes the same checks.

**Its fourth round** (agreed by the owner on 26 December 2026) moves the window from CEF to Electron, sends every file to Drive instead of the PC, opens listed outside websites inside
the window and shows help inside the Desk. The window is built; the parts are being joined.

**Its third round** (agreed by the owner on 25 December 2026) is described here as it will be: new keys, one window, Lock, updates approved on a
phone, the approval's key in the security chip, the owner's list for support viewing (replaced 26 December 2026: [help inside the Desk](support-help.md)). The server's, the Desk's, the node's, the updater's
and the window's own (keys, one window, Lock, the pause's new texts) are built and joined; what is said of the window was seen on GitHub's Windows with a stand-in Desk. The administrators' page for updates is `/admin-updates` (26 December 2026; not tried on a site). Links in mail (P397) are not built. Development of this part is assisted by AI agents (see the repository README).

## 1. What it is for, and who uses it

A Windows app that opens the Desk in its own full-screen window and joins the private network by itself. It is for
people with an ordinary Windows 11 PC. It gives them what a thin client gives: the same Desk, tabs, keys and files
between colleagues. When it works, they use it for our apps instead of a browser.

| Role | Does |
|:--|:--|
| User | installs it without administrator rights, signs in with the phone, works |
| Administrator | approves each Windows user, removes devices, and can see the window when the person asks for help and allows it |
| Operator | builds and publishes versions |
| Administrator whose phone counts | approves each update on the phone, once for all PCs |
| Owner | decides each step, every screen text, and what happens when a browser fix is late |

The module is `desktop-client`. macOS and Linux may follow as other builds of it.

**Not in it** (owner, 24 December 2026: "do we really need them on pc?", "we dont need this either"): calculator, clock,
calendar and volume. Also not: the thin client's Web app, Wi-Fi, sticks and start menu; Windows has its own.

## 2. Setting it up from scratch

Operator, once per company:

1. **The private network** runs ([guide](private-network.md)) with this repository's policy: the tag `tag:desktopclient`
   and its rules. Load the policy, then check that a device with this tag cannot reach the thin clients' sign-in gate. For
   calls, the call server must be on the device tagged `tag:erp`, on UDP 7882.
2. **The approval service** on the control server is the version with `/approve-desktopclient` and `/renew-desktopclient`, and
   `desktopclient_approval.py` lies beside `thinclient_approval.py`
   ([SOP](../sop/thin-client-approval.md), section C).
3. **The ERP** is the version with the Windows client's calls (section 5). `approval_url` is its call
   `private_network.waiting.announce`, which takes a post without a sign-in. It must answer on the ordinary internet: a
   waiting PC is not on the private network yet. **Migrate** (the record Windows Client and a column of the sign-in registry).
   Renewal needs the site settings `host_name` (https) and `cloud_thinclient_approval`.
   **The sign-in service** gets the claim `unformat_login` ([README](../../integrations/authentik/login-claim/README.md)). Without it
   everything works but the renewal: each PC is approved again after 30 days. The order of the two does not matter.
4. **The phones that approve updates** are set up: on a test site only the owner's; in production the owner's and an administrator's, either one approves alone (owner, 26 December 2026; not enforced), and a second administrator's, which approves no update and helps when the owner's phone is lost ([SOP](../sop/update-approval-phones.md)); their list goes into the settings as `trusted_phones`. ~~The
   signing key and its spare~~ (replaced 25 December 2026).
5. **The settings** (`config.json`, section 5) are written in the private deployment profile. In `hosts`, name every
   address of ours that must go through the private network, the sign-in service too, and name that service as
   `sign_in_site`: a release without it is refused. ~~`support_admins`~~ is gone: who may help is worked out ([help inside the Desk](support-help.md)).
   For calls in Chat name `chat_site` and `call_server`. **`update_url` gets a name of its own on the ordinary internet**, never
   one of `hosts`: a paused PC has lost the private way to the ERP and must still get the fix. Packing refuses the wrong kind.
6. **Build, approve, publish** a version ([SOP](../sop/windows-client-release.md), section A).

For each PC:

7. Windows 11, 23H2 or newer, with Bluetooth on. A desktop without Bluetooth gets a USB adapter.
8. Install and approve ([SOP: installing](../sop/windows-client-install.md), [SOP: approving](../sop/thin-client-approval.md),
   section A2).

Check at the end: the Desk opens after the phone sign-in; a page prints; a download arrives in Drive; the keys of section 4 work, F5 and Alt+F4 do nothing;
Lock locks Windows; the window comes back from the taskbar after Esc twice; Alt+Tab, the Win key, Ctrl+Alt+Del and Win+L still
belong to Windows.

## 3. The workflow

1. **Install.** The person runs the setup file once. It asks nothing: it adds the Start menu entry, starts with Windows
   from then on, and opens the window.
2. **Approval.** The first time, the window shows a code. An administrator approves it as a Windows client. The page goes
   on by itself. While it waits, the PC makes a signing key in its security chip (TPM), or without a usable one in Windows' own store; the approval takes
   that key over. The approval is for this Windows user on this PC, for 30 days. **It renews by itself** while its person signs in
   there with a passkey: the first person who does so after the approval. The sign-in must be at most 30 days old. Not used for 30
   days, or ended by an administrator: the code comes again.
3. **Sign-in** by phone only. No password and no passkey is kept on the PC. A newer sign-in on another computer ends
   **With two characters from the phone** (P422; owner, 1 January 2027): the person starts on the phone, types the two characters it shows into the
   field on the sign-in page, and the Desk opens. "Show QR" beside it is the sign-in as it always was, for everybody. While the business system
   has the way off, or does not answer, the page is exactly as before. Only signing in: Windows keeps its own lock.
   this one, with the Desk's own message (P172).
4. **Work.** The Desk full screen, without a window button. Files a page downloads go to Drive, Personal, Downloads, as on a thin client (owner, 26 December 2026); nothing is saved on the PC.
   **Calls in Chat** have camera, microphone and screen sharing, there and nowhere else. For screen sharing the person picks
   each time what to share; our own window is not in that list: to show it, choose "Entire screen". A call goes on while the window is put away and ends at the sign-out or a pause. It uses the
   microphone, loudspeaker and camera that are chosen as default **in Windows' settings** (section 5, limits).
5. **Esc twice** within 2 seconds puts the window away, when nothing had a use for either; so does the line in the person's menu and the taskbar's own menu. Not while a call or a support view runs. It stays on the taskbar, in Alt+Tab and as an icon beside the clock ("Open", "Quit").
   The person stays signed in. Notifications come only now. **Lock**, in the person's menu just above Sign out and in the command box, locks Windows.
6. **With Windows** it starts put away, ready on the taskbar.
7. **No connection.** It says so and tries again by itself. The Inbox and tasks read last can still be read.
8. **LocalSend.** As on a thin client, between Windows clients and thin clients. Received files go to Drive, Personal, Downloads.
   Between Windows clients the tick and the full name appear when the ERP itself vouches for the person at the other PC.
9. **Support.** An administrator on the owner's list asks to view; the PC asks the business system about them first, and again every 20 seconds; the window comes to the front and the person answers Allow or Decline,
   each time. Allow works after one second. A strip with "End now" stays while it runs. While the window is put away,
   nothing is shown.
10. **Update.** The Desk says that one is ready: "Restart now" or "Later" (it asks again after 4 hours). A version that
    is too old does not open the Desk until it is updated. **A pause** (a critical browser flaw without a fix yet, the owner's
    decision) shows its own page instead of the Desk until the version with the fix runs
    ([SOP](../sop/windows-client-late-browser-fix.md)). With unsaved work the question about it comes first, with the time of the pause, and the pause waits
    for it, 30 minutes at most. **The fix then installs itself**, without a question, and the window comes back as it was.
11. **Quit, sign-out or restart.** The last copy of the Inbox and tasks is gone. **A sign-out without a connection** (29 December 2026): the window says "No connection. Trying again by itself." and tries the sign-out again until the server has it; the
   Desk is not loaded before. When the business system has ended its sign-in and the sign-in service has not heard of it yet, the tries go on at the service's own sign-out. What our sites kept is wiped then, or at the next start. With unsaved work, Quit and the Desk's sign-out ask first. **A sign-out from
    the phone or the server does not ask.** ~~A sign-out closes the windows for Files, Mail and the editor without asking~~ (one window since 25 December 2026).
    A sign-out also deletes what our sites kept on this PC, sign-ins and drafts too; the next person finds nothing of the last one.
12. **The phone's sign-out signs this PC out too,** at once ([sign-in](sign-in.md)).
13. **One window.** A link to one of our own pages opens in the running Desk, without a reload and without a question. Only the print view, and Windows' own
    phone sign-in, are windows of their own; a report the business system prints "from a new window" opens the print window too. An empty new window of Mail, Drive or Chat is refused, there
    are no small video windows, and one of our own addresses that has no place in the Desk opens nothing (a file goes to Drive), nor does one with the parameter `cmd`, which calls something on the server. **Outside websites** on the administrators' list open in the same window, below the Desk's bar, one tab for each ([outside websites](thin-client-web.md)); the PC's own browser is never started.
14. **Removal** from Windows' list of installed apps takes the program and its data away. **The PC's device stays on the
    private network until an administrator removes it** ([SOP](../sop/private-network-devices.md)).

**The person's screens** (agreed by the owner on 24 December 2026; the blocked download, the pause and the last two notifications
on 25 December 2026, the pause and Lock once more that day; the texts are in `app/pages/`, the app and the Desk; `<name>` is the shown name in the settings):

| Situation | Text | The person can |
|:--|:--|:--|
| Starting; no network after 8 seconds | "Starting"; "Waiting for the network" | wait |
| Waits for approval | "This PC needs an administrator's approval" "Give this code to an administrator:" "This page goes on by itself once it is approved." | give the code |
| Sign-in failed | "The sign-in could not be finished and was ended. Sign in again." | "Sign in again" |
| The sign-in page, the phone's way on | "Initiate login on your phone" (only while this PC can hear a phone), "Show QR" | start on the phone, or use the QR |
| A phone near this PC has started | a field for two characters and a bar for the 15 seconds; after typing the bar alone | type them; the second one sends |
| The characters were wrong; they came too late, or anything else went wrong | "Wrong code. Start again on your phone."; "Not signed in. Start again on your phone." | start again, or "Show QR" |
| Bluetooth is off | "Bluetooth is off. Turn it on to sign in with your phone." | "Open Bluetooth settings" |
| No Bluetooth | "Phone sign-in is not available on this PC right now. Ask your administrator." | ask |
| No connection | "No connection. Trying again by itself." With a last copy: "No connection. This is the last copy. Deciding needs a connection." or "… Changing a task needs a connection." | read, wait |
| Update ready (the Desk's) | "An update is ready. Restart to finish it." | "Restart now", "Later" |
| Too old | "This version is too old. Update it to go on." Failed: "It did not work. Nothing was changed.", or its cause (below) | "Update now", "Try again" |
| Settings missing | "This program is not set up on this PC. Ask your administrator." | "Close" |
| The engine does not start | "The program could not start. Restart the PC. If it happens again, ask your administrator." | "Close" |
| **The disk is full,** at an update or a setup (this row and the next seven: owner, 31 December 2026) | "The disk is full. Nothing was changed." | "Try again"; "OK" in Windows' own box |
| The disk is full, at the start | "The disk is full. Free some space." | "OK" |
| No network during an update | "No connection. Nothing was changed." | "Try again" |
| The update file or the setup file is damaged | "The file is damaged. Nothing was changed." | "Try again"; "OK" |
| The program is still open during an update | "The program is still open. Restart the PC." | "Try again"; "OK" |
| Started while an update, or another start, runs | "An update is running. Try again in a minute." | "OK"; "Try again" |
| Windows is too old, at the setup | "This Windows is too old." | "OK" |
| The new version did not start, the old one is back | "The update did not work. The earlier version is back." | "OK" |
| A LocalSend file arrived (the Desk's) | the same words as on a thin client: "Saved to Drive → Downloads: ..." ([LocalSend](thin-client-localsend.md); owner, 26 December 2026). ~~"The file is in your downloads."~~ | |
| A page's download (the Desk's) | the same words. It did not come through: "The file was not downloaded. Try again." ~~"The file is in your downloads.", "Open", "Show in folder"~~ (replaced 26 December 2026: nothing is saved on the PC) | "Close" |
| A download from another site is blocked | "This file was blocked. It is not from one of our sites." | |
| A download of a refused type (the Desk's; section 4) | "This file was blocked. This kind of file is not allowed." (owner, 26 December 2026) | "Close" |
| A website that is not on the list, typed or clicked | the tab's own page asks why it is needed ([outside websites](thin-client-web.md)) | "Ask admin to allow", "Cancel" |
| A website not allowed to take or give files | the Desk says it ([outside websites](thin-client-web.md)) | |
| Paused | "<name> is paused for a security update. Use your phone for now." ~~"Use the ERP in your browser for now."~~ | "Close" |
| A pause comes, with unsaved work | "<name> will pause for a security update at 14:30. Save your work in <app> before then, or it will be lost." | "Keep working", "Close anyway" |
| Lock did not work (the Desk's) | "It did not work. The screen is not locked. Try again." | "OK" |
| A browser on the PC, for a person whose block is on ([sign-in](sign-in.md)) | "Use ERP Desktop on this PC to sign in. Ask your administrator if you do not have it." | |
| A helper asks to see the window | "<name> wants to help you and asks to see this window. Nothing is shown unless you allow it. You can end it at any time." (owner, 26 December 2026) | "Allow", "Decline" |
| A helper sees the window | "<name> is seeing this window." On a page the helper may not see: "<name> can't see this page." | "End now" |
| Quit, with unsaved work. It names what is still unsaved, and goes by itself when nothing is | "You have unsaved work in <app>. If you close now, it will be lost." | "Keep working", "Close anyway" |
| Something waits, window put away | "An approval is waiting for you." "You have new mail." "You have a new chat message." "A task is overdue." "Someone wants to send you a file." "Someone is seeking help." "Sign in again to keep getting notifications." | click it |
| Somebody calls in Chat, or a call starts in a room, window put away | "Ravi is calling." "Call started in Accounts." | click it: the window opens with the call's message |

**When a cause is named.** Only when Windows or our own check says it for certain, never by the words of an error: the disk is full (Windows' errors 112 and 39), a file is in use (32) or a program
of ours does not end, there is no connection or it broke off, a signature, checksum or size does not fit. Everything else keeps "It did not work. Nothing was changed." or "The program could not
start. ...". Which check said no stands only in `update.log`. **After something was changed no text says that nothing was:** a setup that fails after the switch says what the start says.
An update that the program installs by itself while it is paused, and a setup started with `--quiet`, show none of these boxes when the update does not come. The texts stand once, in
`integrations/desktop-client/update/internal/wcu/texts.go`; a test compares the page, the program and this table with it.

## 4. The rules (logic)

The owner's decisions of 24 December 2026 (decision log: "The Windows client's first version" and "The Windows client"),
unless a line says otherwise.

| Rule | Why |
|:--|:--|
| Same experience as the thin client: tabs, Admin's tabs, the Ctrl+Tab strip, the session message and the update notice are the Desk's own, shared. **Every change of a thin-client screen also names what happens in the Windows client** | Owner: "i want experience to be simiar on both platforms" |
| Full screen, ~~only a Close button. Close puts the window away~~ no window button: Esc twice puts it away (replaced 28 December 2026: the row took room of the screen), ~~and Alt+F4~~ (Alt+F4 does nothing since 25 December 2026); it stays on the taskbar and in Alt+Tab | Owner: "it starts on full screen with only close button, no minimize", "its always available on alt+tab". A window that is only beside the clock would leave Alt+Tab, so it is minimised too |
| Installs and starts with Windows without asking | Owner. Pinning to the taskbar cannot be done without Windows asking the person, so starting with Windows takes its place |
| Notifications on by default, only while the window is put away, no names and no amounts, but for a call (next line) | Owner: "so the user knows if something is waiting for him"; other people can see the screen |
| The notification of a call names the caller or the room (owner, 31 December 2026). **While the PC is locked, a call shows nothing there.** If it still rings when the PC is unlocked, the notification comes then; one that is shown goes when the PC is locked. When the program can't read whether the PC is locked, it counts as locked. It also goes when the Desk's page goes: a pause, a version that is too old, a page that crashes or does not load, a sign-out | A person must know who calls; Windows can show a notification on its lock screen, to anybody |
| Sign-in by phone only | As on thin clients; no secret on the PC |
| Electron, with Chromium's sandbox on for every page and no Node.js in any page (owner, 26 December 2026, after a trial; sections 5 and 6) | The sandbox keeps a page that exploits a flaw away from the person's files |
| Only our own sites load in the Desk. Another address the person clicks goes to the Desk, one per click: a listed website opens inside the window, for any other the person can ask. An address may be typed in a new tab (owner, 27 December 2026). Nothing opens in the PC's own browser (owner, 26 December 2026) | One rule for thin clients and Windows clients |
| **Outside websites** open below the Desk's bar, one tab for each. A page whose website is taken off the list closes at once, wherever its tab began. They have a memory of their own that is wiped at the sign-out, share nothing with the Desk, and reach only the hosts on the list, never this PC or a private network. Uploads and downloads only where an administrator ticked them; a file for an upload comes from Drive, never from the PC (owner, 26 December 2026) | An outside page must not reach our data or carry a file away |
| The **+** at the end of the outside websites' tabs takes a typed or pasted address. On the list it opens in that tab; otherwise the person can ask an administrator, with a reason and the full address. When no answer comes within 20 seconds, the page says "No answer yet. It may have been sent. Ask again only if nobody answers."; "Nothing was sent" stands there only when that is certain. No history, nothing kept after the sign-out (owner, 27 December 2026) | People ask for the page they need, and the administrator sees which one |
| **Words** in that box, as "gst portal", open the results of DuckDuckGo (`html.duckduckgo.com`) in that tab, only while that website is on the administrators' list. Otherwise, and for what would carry something of ours outside (another kind of address, a mail address, a number address, a name of a private network, the short name of a site of ours), the box says "This is not a website address. Check it and try again." A full address of our own sites opens in the Desk, as a link to it does. A clicked result counts as any clicked address. This replaces "no search engine" of the same day (owner, 27 December 2026: "lets go with 'a' / when she type gst portal, load the duckduckgo results automatically with gst portal as the string") | People know the name of a site and not its address. The administrators switch it on or off with their list |
| The window, the row above the Desk, the tabs and our own pages have the colour that the person chose in the Desk; before the sign-in and after the sign-out the default counts (owner, 27 December 2026) | It looks like one application, and nobody sees whose PC it was |
| The name and the time stand over the outside websites too, as over the Desk (owner, 27 December 2026). A website is not to be seen before them; if they do not come within 10 seconds, it is shown without and the log says so | A photo of the screen shows whose screen it was, there as well |
| **Full rights in the sign-in service** open below the Desk's bar too, in a memory of their own, and end after the time, with "End full rights now" or at the sign-out (owner, 28 December 2026: "build A"; [full rights](full-rights.md)) | In the Desk's place the sign-in service would count as a sign-out and wipe what is open |
| An outside website never fills the whole screen (design) | Without our tabs above it, a site could pass for the Desk |
| Downloads only from our own sites (`desk`, `sites`, `sign_in_site`), or made by one of their pages; checked again after a redirect (security review, 25 December 2026). **They stay in memory and go to the person's Drive, Personal, Downloads, never to the PC's disk** (owner, 26 December 2026) | Files of ours never land on the PC, and a page cannot bring a stranger's file |
| Scripts, pictures, fonts and connections that our own sites take from elsewhere are **not** blocked by the program (design) | It could not stop every kind (WebSockets), and it would break pictures in mail and Drive's maps. Each site's own content security policy decides |
| "No Bluetooth" and "sign-in failed" come up only over the sign-in site (`sign_in_site`) or the Desk's own sign-in | The engine does not say when a page asks for a passkey, so a setting names the site |
| **The phone's two characters** (P422): the PC only listens for a number of our own over Bluetooth, and only while the sign-in page is in front, nobody is signed in and the screen is on. No pairing, no question of Windows | The phone must be near, and the PC tells nobody anything |
| The page's own passkey question waits for "Show QR" while the way is on (at most 3 seconds when nobody has said yet whether it is); with the way off the page is not touched | The QR must not appear and vanish; and everybody keeps the way they know |
| The characters, the phone's number, the note and the browser's number go to the node and into the body of one request to the sign-in service, never into an address, the log or a fault report | Whoever had them could try to sign in as that person |
| "Not signed in" never stands before a login: when the sign-in service's answer is lost, the app asks it once who is signed in, as it did before. Nobody then and somebody now: signed in. Anything else: its cookies in this window are deleted first; a login that stayed at the service is ended by the business system. One try for each start and PC | The business system ends the sign-in when it hears that it failed; page and phone must say the same |
| The characters count only for the browser they were typed in: its number is part of what the PC signs, with its own key | A note is worth nothing in another browser |
| Browser security fixes **as soon as Electron has them**; when a critical one is late, the owner decides ([SOP](../sop/windows-client-late-browser-fix.md)) | Electron follows Chrome by days; we cannot be faster than Electron |
| No release to staff with a Chromium older than 156.0.8078.159 | It fixes a critical flaw (CVE-2026-155242). Electron 45.8.2 has it. Enforced: `chromium_min` in `app/electron.lock.json`; a release with an older engine cannot be put together, so no phone is asked to approve one |
| A trial build, for our own test PCs, may have an older engine. It has its own channel and file names, and never mixes with a release | Testing must go on while Electron is late, without a way for that build to reach staff |
| Approval per Windows user, for 30 days | One person cannot use another's device; a forgotten device ends by itself |
| It renews by itself while its person signs in there with a passkey (owner, 25 December 2026: "go = all others", to the recommendation). At most once in 24 hours, never past one full period, never after an administrator's Remove or Expire. The passkey sign-in is at most 30 days old, and never older than one period of the approval (security review, 25 December 2026) | A PC in daily use needs no monthly visit; an unused or removed one still ends. Without the age limit, one passkey sign-in long ago would renew for as long as the session lives |
| Other programs get no picture of the window: a screenshot or a recording shows what is behind it, or black (owner, 27 December 2026). It pauses only while the person shares a whole screen that the window is on, or a helper looks, and comes back by itself, also after a crash. Sharing another window needs no pause | What is on the screen stays in the program. A photo taken of the monitor is not stopped by this |
| Camera, microphone and screen sharing for Chat's site only (owner, 25 December 2026: "webcam /mic th user ever need in the app is for matrix calls") | Every other page has no need of them |
| Calls go over the private network to our call server only. The relay in the program is the only server a call gets: servers the page names itself are left out, and without the relay there is no call | [Calls in chat](../sop/chat-calls.md); the relay in the program checks address and port of every packet |
| A pause comes in the signed update list and lasts until the version with the fix runs. After it, every list names the lowest good version (`paused_below`), so an older one stays paused for good | A PC must not go on with the old engine because the fix failed to install, or because it was off during the pause |
| A pause waits for unsaved work, 30 minutes at most (owner, 25 December 2026: "build the 30 minutes"). Then it comes and what is not saved is lost | People can finish a sentence, but nobody goes on for days in an engine with a known flaw |
| While paused, a ready fix installs by itself, without a question (design) | The Desk is closed anyway; nobody has to know that a restart is needed |
| ~~"Open" starts documents and pictures only; every other type is only shown in its folder~~ | Replaced 26 December 2026: no file lands on the PC, so there is no "Open" and no folder |
| Some types are never taken: lnk, url, scf, pif, website, library-ms, search-ms, searchconnector-ms, theme, themepack, deskthemepack, `desktop.ini`, names that end in `{...}` (security review, 25 December 2026; kept 26 December 2026) | Windows may contact somebody's server when such a file is only shown in its folder, also later, on a PC that takes it from Drive |
| Support sees no picture before the strip with "End now" is on the person's screen. Not there within 5 seconds, or gone while the window is shown: the view ends (design, security review, 25 December 2026) | Nobody is watched without seeing it |
| When Windows does not say clearly whether the PC is locked, it counts as locked and the picture is blank (design) | The safe side |
| Every sign-out gives the calls a new password; only a page of Chat made afterwards gets it (design, security review, 25 December 2026) | The page of the person who left cannot call again, however slow it goes |
| **At a sign-out everything our own sites kept in this program is deleted** (sign-ins, lists, drafts, work without a connection), as on a thin client. What pages load, opened files too, never comes to the disk at all (security review, 27 December 2026) | Several people may use one PC. Three cookies stay that hold nobody's data: which program this is, a random number that marks the sign-out, and "signed out by a sign-in elsewhere" |
| An outside website never gets the picture of the screen, also not with the camera ticked. Its PDF counts as a download, and it cannot print (security review, 27 December 2026) | The Desk would be in the picture; the PDF reader's own buttons could save and print |
| No spell checking (security review, 27 December 2026) | Its word lists would come from an outside server |
| At a sign-out every outside website closes, and Chat ends (security review, 25 December 2026) | Otherwise a chat window could go on, or call, for the person who left |
| The Desk and Chat each have page processes of their own (security review, 25 December 2026) | Chromium would put all sites under one domain together; what takes over one page would then be in the others too |
| Updates come over the ordinary internet, never through the private network | The network's part of a pause closes the ERP; the fix must still arrive |
| A tag of its own, `tag:desktopclient`, never the thin client's | "Thin client only" (P193) is enforced by the network, not by a check in a program people can change |
| The private network's port on the PC asks a password made new at each start | Every program on the PC can try that port |
| Support sees our window only, view only, after Allow each time, and nothing while the window is put away | The rest of a person's screen is theirs |
| Allow counts only once the question has been in front for one second, and only for the question shown; Decline counts at once (security review, 25 December 2026) | The question can come up under a hand that is already clicking |
| The last copy is in memory only, up to 12 hours with sleep counted; own decisions and own tasks; no line with pay or an amount ("The last copy", section 5) | A file on a PC can be opened by any program running as the same person |
| LocalSend only with our own thin clients and Windows clients, over the private network, while signed in | Those devices were approved by an administrator |
| A Windows client's own word is never believed. The tick between Windows clients comes from the ERP, for the person signed in there and exactly that address (owner, 25 December 2026: "need it now", replacing "no tick for now") | On a PC any program of the person can speak for the app ([LocalSend](thin-client-localsend.md)) |
| One window (owner, 25 December 2026: "users never need 2nd window of the WC"). Only the print view and Windows' phone sign-in are their own | A second window hides work, and closed without a question at a sign-out |
| The same keys as the thin client; reload keys and Alt+F4 do nothing, in every frame (owner, 25 December 2026: "we dont need this anywhere") | A reload or a closed window loses what is not saved |
| The approval's key lies in the PC's security chip where there is one; a failed proof or no chip means the administrator's code (owner, 25 December 2026) | A key in the chip cannot be copied to another PC. **It does not show that Windows is clean,** and that it is a chip's key is the client's own word |
| A key is never swapped under an approval (design) | Otherwise a copied client could bring its own |
| Who may view is the list "Who may view screens for support" in the business system (owner, 25 December 2026); the owner's setting, and only administrators can be on it (design) | Taking somebody off works in seconds, not with the next release. It opens other people's screens, and administrators are equal |
| Copy and paste with other programs allowed | People work with other programs beside it |
| Every update is approved by an administrator on their phone, and each PC checks that itself ([guide](updates-approved-on-a-phone.md); owner, 25 December 2026). A new version that does not start gives way to the previous one | Whoever takes over the download address or our server cannot give the PCs a program |
| No paid code signing. Without a signature, test PCs only | Staff should not learn to click past Windows' warning |
| Windows 11 only | The company has no Windows 10 PCs |
| ~~Every update is checked against our own key, kept by the operator with a spare~~ | Replaced 25 December 2026: "i dont want any other keys apart from the one stored on the user phone" |
| ~~`support_admins` in the program's settings~~ | Replaced 25 December 2026 by the list in the business system |
| ~~Close and Alt+F4 put the window away~~ | Replaced 25 December 2026: only Close; 28 December 2026: Esc twice, the menu's line and the taskbar |
| ~~Ctrl+Tab switches apps, Ctrl+PageDown / PageUp tabs~~ (24 December 2026) | Replaced 25 December 2026 by the keys below |
| ~~Files, Mail and the editor may open windows of their own~~ | Replaced 25 December 2026: one window |
| ~~"Use the ERP in your browser for now." during a pause~~ | Replaced 25 December 2026 by "Use your phone for now." |
| ~~Full screen with a minimise button~~ | Replaced 24 December 2026 by "only a Close button" |
| ~~The last copy is gone when the window is closed~~ | Replaced 24 December 2026: closing only puts away; the copy goes at Quit, sign-out, restart or after 12 hours |
| ~~Security fixes within days~~ | Replaced 24 December 2026 by "as soon as the engine has them" |
| ~~CEF (C++) as the browser engine~~ | Replaced 26 December 2026 by Electron, section 6 |
| ~~Downloads and LocalSend's files in the PC's Downloads, with Windows' mark~~ | Replaced 26 December 2026: they go to Drive |
| ~~Other websites open in the PC's own browser~~ | Replaced 26 December 2026: listed websites open inside the window |
| ~~Velopack as installer and updater~~ (a recommendation of step 0) | Replaced 24 December 2026 by our own small program, section 6 |
| ~~`tag:desktopclient` reaches the ERP and nothing else~~ | Replaced 24 December 2026: LocalSend's port too, and administrators reach the viewing port |
| ~~The trial runs on Windows 10 and 11~~ | Replaced 24 December 2026 by "Windows 11 only" |
| ~~The developer's side builds it~~ | Replaced 24 December 2026: our side builds it |
| ~~A sealed offline copy on the PC~~ | Replaced 24 December 2026 by "in memory only" |
| ~~Alt+Tab switches the WC's apps~~ | Replaced 24 December 2026: Windows keeps Alt+Tab |
| ~~Camera and microphone blocked everywhere~~ | Replaced 25 December 2026: allowed for Chat's calls |
| ~~An approval ends after 30 days unless an administrator approves again~~ | Replaced 25 December 2026: it renews by itself while in use |
| ~~A pause is made on the control server only~~ | Replaced 25 December 2026: the program has a pause of its own; the control server's comes with it |

**The keys, the same as on the thin client** (owner, 25 December 2026; workflow and code of the Desk's part: [the Desk](desk-portal.md)):

| Keys | What they do |
|:--|:--|
| Ctrl + the key above Tab, by its place (Shift: back) | the applications in rotation; the person's menu, "User", is one of the stops |
| Ctrl+Tab (Shift: back) | the tabs of the application in front |
| Alt+Space | the command box, for commands only, only while the window is in front. Ctrl+Shift+Space is on record only, not built |
| Alt + the key above Tab, by its place; Alt+Home still works | the Desk's Home (owner, 28 December 2026: "operating everything with left hand") |
| Ctrl+PageUp / PageDown | the editor's own: previous / next sheet |
| Alt+PageUp / PageDown | no job from us; the editor's own stays |
| Alt+F4, F5, Ctrl+R, Ctrl+F5, Ctrl+Shift+R, Ctrl+N | nothing, in every frame and in the print window |
| Shift+Tab | a typing key, as everywhere |

**What is typed right after Alt+Space** goes to the command box in order; Enter, Tab, Escape and other keys do nothing until the box has the keyboard, 1.5 seconds at most. After a key that switches applications, letters do nothing
for that moment either. What an input method (Chinese, Japanese) composes is not held.

**The Desk does not answer** (owner, 1 January 2027; the same on the thin client; CONTRACT.md, section 9). ~~Ctrl + the key above Tab is only the Desk's~~ (25 December 2026) -> while the Desk's page hangs, this key also brings the
client's own small box. The person presses it once; 6 seconds without an answer from the Desk's page, and the box is there.

| Situation | Text | The person can |
|:--|:--|:--|
| The Desk answers within 6 seconds (a big sheet keeps it busy for some) | nothing | go on |
| No answer for 6 seconds | "The Desk isn't answering.", under it "What isn't saved will be lost." | "Wait" (also Enter and Esc), "Load again"; in the box's first second no key counts, and no click on "Load again", because it can come up while the person types or clicks; "Wait" takes the mouse at once |
| The Desk answers while the box is open | the box goes by itself, nothing was loaded | go on |
| "Wait" | nothing; it comes again only after the key and another 6 seconds | wait, or press the key again |
| "Load again" | our start page, then the Desk | sign in only if the sign-in has ended |

Nothing loads again by itself. "Load again" ends the page's process, because a page that hangs does not leave; it asks nothing about unsaved work, the box has said it. Only the Desk loads: outside websites, an update and the program go on.
No box at the sign-in, on the locked PC, over another box or question, or when another program is in front; with Shift the key brings none. A Desk's page that is older than this is never asked about. A page that **crashes** still comes
back by itself after 2, 5, 15 or 30 seconds. Code: `src/silent.js`, `loadAgain` and `deskKey` in `src/app.js`; the Desk's answer: `deskKeys.answer` in `www/place_holder.html`. Any answer to that key or a later one counts: a key held down sends many. The box is a small window of our own (`pages/silent.html`, `askSilent` in `src/app.js`), because Windows' own message box takes every key at once. The 6 seconds and the
1 second are constants (`Silent.AFTER`, `Silent.QUIET`), not settings: the same on both clients.

**A box of Windows is open** (a page's own message, a file or print window; 29 December 2026): it is in front of our window, over a website too, and has the keyboard. A click on the window behind it, a second start, the icon's Open and a
clicked notification bring that box; the keys of the Desk do nothing until it is closed. When it closes, our window has the front, unless the person works in another program by then. Two messages at once come one after the other. The log says only "Desk", "local page" or "embedded page". **When a page, an editor or a website
ends by itself,** the page in front gets the keyboard back, so both pairs of keys work without a click.

The tab shown last stays when applications are switched. The print window closes with Esc and its own Cancel. Windows keeps Alt+Tab, the Win key, Ctrl+Alt+Del and
Win+L. There is no keyboard hook, and a page that asks for Keyboard Lock is refused. The browser's other commands (Ctrl+T, W, S, F11, F12 and the like) go to the page
only, so Ctrl+S saves in the Desk and Ctrl+W closes nothing. Copy, paste, print, find and zoom work as in a browser.

## 5. In the code

| Part | Where |
|:--|:--|
| How the parts talk to each other | [CONTRACT.md](../../integrations/desktop-client/CONTRACT.md) |
| The window, on Electron 45 (JavaScript) | [`app/`](../../integrations/desktop-client/app/README.md) |
| Our own pages: start, approval, no connection and the others | [`app/pages/`](../../integrations/desktop-client/app/pages/README.md) |
| Private network, LocalSend, support viewing, the call relay (`calls.go`), the renewal's proof (`renewal.go`): `wc-node.exe` (Go) | [`node/`](../../integrations/desktop-client/node/README.md) |
| Setup, updates, removal (Go) | [`update/`](../../integrations/desktop-client/update/README.md) |
| Updates: builds, approvals, the PCs' last checks | [`desktop_updates/`](../../erpnext_drive_integrations/desktop_updates/README.md) |
| Help: who may see the window | [help inside the Desk](support-help.md); the node asks the business system |
| The approval's key in the chip | `node/`, through Windows' own key store; `private_network/client_renewal.py`; `desktopclient-keys.json` beside the approval service |
| The browser block, and the gate ERP Desktop signs in through | `erpnext_drive_integrations/portal/browser_block.py`; `integrations/authentik/browser-block/`; `integrations/headscale/signin-gate-desktop.compose.yml` |
| The Desk's part: notifications, unsaved work, last copy, update notice, LocalSend | `erpnext_drive_integrations/www/place_holder.html` (`P198-WC`), `public/session.js`; it knows the WC only by `window.desktopClient` |
| Which lines may be kept for reading without a connection | `erpnext_drive_integrations/team_tasks/offline_copy.py`, asked with `home?offline=1` |
| Waiting and approval, shared with the thin clients | `erpnext_drive_integrations/private_network/waiting.py`, `thinclient_approval.py`; `integrations/headscale/desktopclient_approval.py` |
| Renewal: who may, the proof, the record Windows Client | `erpnext_drive_integrations/private_network/client_renewal.py`; the service's `/renew-desktopclient` in `integrations/headscale/desktopclient_approval.py` |
| "Signed in with a passkey" | `integrations/authentik/login-claim/`, read by `erpnext_drive_integrations/portal/sso.py` (`claim_login`) |
| LocalSend's record, and the ERP's word for a person (`peer_statement`, `check_statement`) | `erpnext_drive_integrations/thinclient_sessions/localsend.py`, `localsend_api.py` |
| What each device may reach | `integrations/headscale/policy.hujson` |
| Builds and checks on GitHub's Windows | `.github/workflows/desktop-client.yml`, `desktop-client-update.yml`, `wc-node.yml`; the rules and the approval service on a real Headscale (Linux): `headscale-real.yml` |

Installed in `%LOCALAPPDATA%\Programs\<product>\`: the starter `wc.exe`, `versions\<version>\`, and `data\` (browser
profile, the node's sealed identity, `app.log`, the support record). Beside them, the updater's own files:
`current.json`, `state.json`, `phones.json` (the newest list of phones that approve), `waiting.list` (the approved list of the version that waits), `update.log` and
`update-status.json`. Nothing of ours is written elsewhere.

**`update-status.json`: does this PC still get updates?** Written at each start and each look for an update: `version`,
`channel`, `paused`, `offered`, `list_issued`, `last_good`, `last_try` and `reason` (`ok`, `not_checked`, `version_failed` or a code
below); times by the PC's clock, in UTC. **The Desk on the PC tells the business system once an hour** (since
25 December 2026; ~~nothing reads it~~), and the administrators are told of a PC in use without a good check for 7 days ([guide](updates-approved-on-a-phone.md)). A PC that never
had a good check counts from its approval. Not told: one whose Desk no longer opens. An old list that is still in date looks good to the PC.

**What the log holds** (`app.log`): times, what happened and the kind of place ("desk", "sign-in site", "own site 2", "own
page", "outside"). Never an address, not even a site's name, and no password, key, person or text of a page.
**Every start names what runs** (owner, 29 December 2026): `this system: <version>, settings <sha256>`, the checksum of the bytes of
`config.json` in that version's folder; `missing` without a file, `unreadable` when Windows does not give it. Whoever looks into a PC or a
test compares it first with the package: `certutil -hashfile config.json SHA256` gives the same digits. Our own checks stop when it differs
(`tests/e2e/check.py`, `package.ps1`).

**The last copy leaves out:** notices, alerts, the team's work and work given to others; money and pay documents and tasks
made from them; every line whose words name an amount or pay: four or more digits, however separated, "5L", "2.5cr", "10k",
"twelve thousand", any number beside a money word, a year standing alone; and **every title in a script other than Latin**,
because the filter cannot read it. Full dates, months with a year, financial years, times and record numbers stay. When it
cannot tell, it leaves the line out. **It is a filter, not a proof:** a small bare number ("Handed 500 to Ravi") or slang
still passes.

**Settings: `config.json`.** Written when the package is built, from the deployment's private profile. Who may change
them: the operator, with a new version. The person has none. Missing or wrong settings show "This program is not set up
on this PC"; the log names the rule, never the value.

| Setting | Default | Allowed |
|:--|:--|:--|
| `desk` | none, needed | the Desk's `https` address |
| `sites` | the Desk's own | other sites that may load: `https://name` or `https://name:port`, no path |
| `sign_in_site` | none: "No Bluetooth" never comes up. **Needed for a release** | the sign-in service, `https://name`; its `name:port` must be in `hosts`. It may load without being in `sites` |
| `control_url` | empty: no private network | the control server, `https` |
| `approval_url` | none; needed with `control_url` | the ERP's call `…private_network.waiting.announce` (a post, without a sign-in), on the Desk's own origin |
| `hosts` | none; needed with `control_url` | `name:port=100.x.y.z:port`, the Desk's name among them. These go through the private network only |
| `chat_site` | empty: no calls | `https://name`, one of `sites`, not the Desk's own and not `sign_in_site`; together with `call_server` or not at all. Packing does not check the two "not"s: the program then says that it is not set up |
| `call_server` | empty: no calls | `100.x.y.z:port`, the call server's address on the private network; the port must be the one the policy names (7882) |
| `offline_hours` | 12 | 0 (off) to 12 |
| `support_consent_seconds` | 30 | 10 to 120 |
| `support_session_minutes` | 60 | 5 to 60 |
| `product` | none, needed to install | 2 to 40 letters, digits, `.`, `_`, `-`; folder, registry and Windows id. **Never change it later** |
| `name` | none, needed to install | up to 60 characters: Start menu, notifications, installed apps, icon beside the clock, file properties, the pause's text; a change reaches the Start menu with the next update |
| `publisher` | none, needed to install | up to 60 characters: installed apps and file properties. The real one stands only in the private profile. Windows' warning on a downloaded setup file says "unknown publisher" until the file has a Windows signature |
| `update_url` | none, needed to install | the `https` address of `updates.list`; the package lies beside it. On the ordinary internet: a name that is in `hosts` (on any port), or an address of a private network, is refused when packing and when signing. What a name resolves to is not checked: try it from outside |
| `update_channel` | `stable` | small letters, digits, `-`, up to 20; a name that begins with `trial` is refused (a trial build sets its own) |
| `trusted_phones` | none, needed to install | the first list of phones that approve updates, as the business system gives it: `owner`, and at most one `admin` and one `helper`, all different; the owner alone is refused, except on a test site and in a trial build ~~1 to 20 phones without roles~~ ([guide](updates-approved-on-a-phone.md)). ~~`update_key`, `update_key_spare`~~ |

**Set in the business system** (Phone App Settings), without a new version:

| Setting | Default | Allowed | Who |
|:--|:--|:--|:--|
| `support_help_...`: help inside the Desk | | [its guide](support-help.md) | owner |
| `windows_update_alert_days` | 7 | 3 to 30 | administrators |
| `update_approval_remind_days` | 15 | 7 to 30 | administrators |
| `windows_client_name`, the shown name on `/admin-updates` | ERP Desktop | up to 60 characters; the same as `name` below | administrators |
| `browser_signin_block` | no | yes or no; for everybody; switched on only after the Windows client is in production ([guide](sign-in.md)) | owner |
| `browser_apple_phone`, `browser_apple_mac` | yes | yes or no; the Apple group's browser until our apps for these devices are out | owner |
| `screen_copies_blocked` | yes | yes or no; an open program follows within 10 minutes. It is blocked until the server has answered that copies are allowed, and again after two missed answers in a row (no answer, a refusal or an error; it asks again after a minute), so at most about 12 minutes after the last answer. A change is recorded and the owner is told | owner |

**Support viewing** is help inside the Desk since 26 December 2026 ([guide](support-help.md)): no list of viewers, no viewer program, and only the relay (`tag:support-relay`) reaches the viewing port. ~~The owner's list,
the group of administrators and their own viewer, 25 December 2026.~~

**Set when a list is approved** (administrator, on the phone): the version, a pause (`paused`), the lowest good version (`paused_below`, carried on by itself), a last day for old
versions (`too_old_after`), the end of a false alarm. It counts for 60 days. ~~`pack sign`, `pack pause` and their options~~ are gone with the signing key.

**Set in the repository** (developer, by pull request): `chromium_min` in `app/electron.lock.json`, the oldest Chromium a release may
have, now 156.0.8078.159. It is raised whenever Chrome fixes a critical flaw or one that is used in attacks
([SOP](../sop/windows-client-release.md), A1).

**Set on the control server** (operator): `HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS` 30 (1 to 365), in
`/etc/headscale-thinclient.env`. Waiting time, approvals per day and renewals per day (`RENEWALS_PER_DAY_MAX`, 500; 1 to 2000;
counted apart for Windows clients) are the thin clients' settings, shared
([private network README](../../erpnext_drive_integrations/private_network/README.md)).

**Fixed in the code:**

| What | Value |
|:--|:--|
| Looks for an update; reads whether one is ready, or a pause | 2 minutes after the start, then every 4 hours; every 15 minutes and after each look |
| A pause waits for unsaved work | 30 minutes at most, from the first look that asked for it; the question comes again every 15 minutes; sleep counts, the PC's clock does not; after a restart it does not wait |
| A fix during a pause | one try after each good look for updates; the window stays put away if it was, for 5 minutes at most |
| The support strip must be reported | within 5 seconds of the start, and of the window coming back |
| Keys held after Alt+Space or a switch of applications | 1.5 seconds at most |
| After a sign-out | no page may open a window for 5 seconds, longer while Chat is not gone yet; a chat still in the Desk after 2 seconds: the Desk loads again (up to 10 seconds later while the Desk is leaving for the server's sign-out) |
| A sign-out that the server answers only with errors (500 and the like) | ends after 5 of them, about a minute and a half: what our sites kept is deleted, then the sign-in comes. Without an answer (no connection, 502 to 504) the tries go on |
| What our sites kept is deleted | 3 seconds after the page that follows a sign-out has loaded, or before the Desk loads again, or at the next start if the program ended first |
| A new version is accepted | when its window stayed 5 seconds, within 90; after two failed starts the previous version is back |
| Support viewing: the Desk's page went away | another document, closed, crashed: covered at once, and the view ends; no answer from it: covered after 2 seconds, the end after 30 |
| Support viewing: the business system is asked | before the question and every 20 seconds; a no ends the view at once, no usable answer 50 seconds after the last yes |
| The Desk tells when the updater last looked | once an hour |
| "No connection" appears | after 5 seconds without the private network, once the Desk has been open |
| The two characters | 15 seconds to type them; the sign-in ends 30 seconds after the typing at the latest |
| Whether the phone's way is on | asked every 10 minutes while the sign-in page stands; an answer counts 15 minutes |
| Starts near this PC that nobody uses | after 3 within 5 minutes the field stays away for 5 minutes; only then the line is a button, and a press ends that time |
| The passkey question behind "Show QR" | older than 4 minutes, or used before: the page is loaded again and asks anew |
| The Desk is tried again | after 2, 5, 15, then every 30 seconds |
| The node is started again if it ends | after 1, 2, 5, 15, 30, then every 60 seconds |
| Waiting for approval: tells the ERP | every minute |
| LocalSend | 10 MB, documents and images; 60 seconds to answer, 120 for the other device; 20 requests a minute; 3 going out at once; records wait up to 30 days; one record per offer that came to nothing, at most 40 of one address and 200 in all waiting |
| Renewal | the Desk asks at the sign-in, then every 6 hours; a client is renewed at most once in 24 hours (the service: not within 20); a challenge is good for 2 minutes, once, 20 an hour. The passkey sign-in is at most 30 days old, or one period of the approval if that is shorter; after `sign_in_too_old` the Desk asks again after 6 hours or at the next sign-in |
| The ERP's word for the tick | good for 10 minutes and while that sign-in stands; 60 an hour per person; 1200 checks an hour |
| Calls | 16 relayed ports at once, 20 Mbit/s each way in all, 12 hours per connection; the other limits in the node's README |
| Connections to the node that have not shown the password | 1024 each at the call relay, the helper and the browser's port. One more takes the place of the oldest, once that has had half a second; never of one that has shown it |
| Support viewing | TCP 5900 on the private network only, from the relay only, one view at a time; starts covered; a change of what is covered is confirmed within 2 seconds or the view ends; the last 1000 lines are kept in `support-record.jsonl` |
| Allow | after one second in front, checked by the page and by the program |
| The strip while a helper looks | a row of our own at the top of the window, above everything a page can draw, also when a page fills the screen; the Desk moves down for it |
| A version is switched to | only if its folder came from the package the signed list names; the list's signature and every file are read again just before |
| The Desk's part | counts once a minute, unsaved work every 5 seconds, at most 50 decisions and 50 tasks in the last copy |

**Refused without asking the person:** camera and microphone outside Chat, location, notifications of pages, Keyboard Lock, client
certificates, password boxes, wrong certificates. Given: the clipboard, several downloads after one click, and the
Desk's calls to the node on this PC.

**Limits to know:**
- **One click or key asks for at most one outside address, and a script may choose it.** Chromium counts what a page does in
  the 5 seconds after a click or a key as the person's own step. A double click counts as one. Further ones are blocked and logged.
- **A blocked address inside a page** (a picture, a frame) shows no message; only the log has it. Only a page that a person would go to is told to the Desk.
  (Alt+click, or a server that passes it on to another site); an ordinary link to another site is treated as a link.
- ~~Files, Mail and the editor in windows of their own close without a question.~~ There is one window now, and its unsaved work is asked about.
- **A link that waits for unsaved work shows nothing** until it opens. A text for that is to be agreed.
- **If a page's own script leaves the Desk after a click while work is unsaved,** the engine's own "Leave?" may still come first. The work stays either way.
- **At every sign-out running downloads stop:** nothing of them is left. Files that Drive has are safe; for others the Desk asks first.
- **A file on its way is held in memory,** 500 MB at most for one; a larger one does not come through.
- **Until the program starts again, the engine's own files can still hold remains of what was deleted at a sign-out.** Pages cannot read them; the next start deletes the whole folder if nobody has signed in since, or if the deletion did not finish.
- **A sign-in page can load once more** a few seconds after a sign-out, when it had begun with something of the last person.
- **Without Bluetooth, or with it off, the page that says so lies over the sign-in page,** as before: the QR needs Bluetooth too. Where only the
  listening does not work, the line is left out and "Show QR" stays.
- **The name over the outside websites is not in help's picture:** it is a window of its own, and help sees only our main one. The helper knows who it is from the Desk and from the request.
- **Outside websites:** their own "Leave this page?" does not come; a question of theirs (OK, Cancel; the title is the website's host) comes at most three times until the person clicks in the page, and never while the window is put away or a page of ours is in front; a window they open cannot lead the page that opened it to another address; they do not work without a connection.
- **A website that sends a file as plain bytes, without a file's name, is refused without a message:** page statistics look the same.
- **A click on a website's upload box shows nothing** when no file was picked in the Desk first ("Add a file from Drive").
- **Printing shows Windows' own dialog,** without a preview (Chrome's was there until the third build).
- **A file inside a zip is not looked at,** also not one of a refused type.
- **What the approval of an update on a phone protects against:** the download server and the network. **Not against a program that runs as the same Windows user:** ours is installed in that person's own folder, without
  administrator rights, so such a program can change its files and settings.
- **A script hole in the business system's own pages reaches the Desk's powers:** LocalSend, Lock, the last copy, sign-out. Those pages share the Desk's address, and the program cannot tell them apart. Pages of our other sites have none of
  these powers.
- **Variables left in the person's Windows environment are cleared** at the start of every process, among them `SSLKEYLOGFILE`, which would write the keys of all connections into a file (the list: `app/README.md`). That stops a setting
  somebody left behind, not a program of the same Windows user.
- **A pause restarts the program when the fix is there,** also while a file is being downloaded: that download ends (not tried).
- **The program itself cannot be shared as a window** in a call; "Entire screen" shows it (next point). **The PC's sound is not shared.**
- **Calls use Windows' default microphone, loudspeaker and camera,** chosen in Windows' settings. In the Desk, Chat's list of devices has no names:
  Chromium looks at the page around it, and the Desk is refused the devices. There is no window of Chat's own any more (one window), so a headset cannot be chosen by name inside Chat.
- **The page for "share your screen" is ours,** with pictures of the screens first and then the windows.
- **Chat's page can reach other programs' ports on the same PC,** because its relay is there and Chromium allows this by site, not by
  port. Our own ports ask for a password; another program's port without one could be reached.
- **Who may put Chat into a page:** only the Desk, by the chat server's `frame-ancestors 'self' https://<the Desk>`
  ([register](../upstream-customizations.md), CHAT-7). `'self'` must stay, because the call is a frame of Chat in Chat. **Never add another
  site:** in this program it would come between the person and the microphone. Read in the repository, not on a live server.
- **A sign-in that ends on the server while the Desk stays open and says nothing** does not end Chat in the program.
- **When the node starts again during a call,** the call stands still until its page restarts the connection. LiveKit does (read in its
  source, not seen in a real call).
- **Another program's window, and Windows' own dialogs (the print window), can cover the strip.** It stays above our pages only.
- **Any program of the same Windows user can use that person's connection** to the private network ("What protects the
  device's identity").
- **Camera and microphone in Chat only**, so no scanning in this program.
- **What the chip does not show:** that Windows or our program is unaltered, and that it is a chip at all; the kind of key is the client's own word. A PC whose chip was
  cleared, or that was approved without one and has one now, keeps its approval to its end and then needs one more code.
- **Whose client it is** is decided by the first passkey sign-in after the approval that passes the proof. Two people on one
  Windows account: only that one renews it.
- **The proof of a renewal shows the PC and the Windows user, not an unaltered program.**
- **Someone who got the ERP's word can report a transfer that never happened** ([LocalSend](thin-client-localsend.md)): compare both
  sides' records before relying on one line.
- **A PC hears of a pause at its first check,** about 2 minutes after the program starts, and runs the old version until then; one
  that cannot reach the updates hears of none (`last_good` in its `update-status.json` is then old). Whoever holds the update server
  can hold a pause back, but cannot make one. The network's policy does not depend on either.
- **A program on the same PC, also another Windows user's, that floods the node's ports with connections** can keep new ones out while
  it lasts: calls, LocalSend and new connections to the ERP. It gains no access and closes nothing that is open. Windows' own queue for
  the port is full then, before the node sees anything. **None refused at 600 connections** that keep coming back; measured on GitHub's
  machine, 6 tries each (nothing between 600 and 1000 was measured, and a PC of another speed gives other numbers):

  | Port | None refused up to | First refusals | All refused |
  |:--|:--|:--|:--|
  | Browser (the Desk) | 600 | 1000 (3 of 6) | 1100 |
  | Helper (LocalSend) | 600 | 1000 (2 of 6) | 1500 |
  | Call relay | 1200 | 1300 (4 of 6) | 1500 |

- **The tick can stay up to about 2.5 minutes** in a Desk that is already open after the other person signed out.
- **An approval can outlive the last passkey sign-in by up to two periods,** 60 days with the usual 30: renewed for the last time on
  the sign-in's 30th day. For a leaver or a lost PC, remove the device.
- ~~No release to staff until CEF has Chromium 156.0.8078.159~~: Electron 45.8.2 has it (section 4).

**Refusal and failure codes.** For logs and callers; a person sees only the texts of section 3.

| Where | Codes |
|:--|:--|
| Window, exit code | 0 ended normally or already running; 3 the engine did not start |
| Node | `bad_config`, `join_failed`, `state_unreadable`, `already_running`, `listen_failed` |
| Node, the phone's two characters | `phone_refused`: `wrong_code`, `failed` (everything else); `phone_deaf`: `no_radio`, `switched_off` and Windows' other reasons, for the log |
| Node's door for the browser | 407 no or wrong password, 403 not one of `hosts`, 502 not reachable on the private network, 400 |
| Node's call relay | none of ours: the browser gets TURN's own answers; after 3 wrong passwords the connection is closed |
| Node, `/renewal/proof` | `bad-request` (400), `not-ready`, `no-key` (the chip was cleared), `new-key` (another key waits for its approval) (409), `too-many` (429) |
| Node, `/localsend/statement` | `bad-request` (400), `not-signed-in` (409) |
| The Desk's calls for full rights | `rights.open`: `not_now` (the Desk is not in front), `not_here` (no sign-in service is given) |
| The Desk's calls for outside websites | `web.open`: `not_listed`, `never_allowed`; `web.give`: `no_file`, `upload_off`, `failed`; the Desk's answers to a question for a website (`web.answered`): `sent`, `waiting`, `allowed`, `never`, `no_reason`, `too_many`, `not_address`, `failed` |
| LocalSend helper | the thin client's codes ([guide](thin-client-localsend.md)); new: `old-session` (409), and 500 to the sender when the file could not be saved |
| Support record | the reasons of [help inside the Desk](support-help.md), section 3 |
| Update: the list and its approval | `list_missing`, `list_too_large`, `list_damaged`, `list_invalid`, `list_product`, `list_channel`, `list_serial`, `list_expired`, `list_not_yet`, `chain_broken`, `approval_unknown`, `approval_other`, `approval_damaged`, `approval_clock` |
| ERP, help | [help inside the Desk](support-help.md), section 3 |
| ERP, the browser block | [sign-in](sign-in.md) |
| Update: the download | `not_https`, `redirect`, `network`, `server_wrong`, `package_missing`, `package_size`, `package_checksum`, `disk`, `disk_full`, `file_in_use` |
| Update: the package | `package_damaged`, `package_unsafe`, `package_incomplete`, `package_product`, `package_channel` |
| Update: settings | `config_missing`, `config_damaged`, `config_invalid`, `config_key` |
| Update: switching | `nothing_ready`, `app_gone`, `version_incomplete`, `version_damaged`, `version_unsigned`, `other_channel`, `older`, `still_running`, `start`, `register`, `busy`, `not_installed`, `windows_too_old`, `unexpected` |
| Approval service `/approve-desktopclient` | `bad_request` (400), `unauthorised` (401), `not_allowed_from` (403), `unknown_code` (404), `key_mismatch`, `not_a_desktop_client` (409), `daily_limit` (429), `headscale_unreachable` (502), `headscale_refused` |
| Approval service `/renew-desktopclient` | `bad_request` (400), `unauthorised` (401), `not_allowed_from` (403), `unknown_node` (404), `not_a_desktop_client`, `node_expired`, `renewed_recently`, `key_changed` (409), `keys_unreadable` (503; also at the approval), `daily_limit` (429), `headscale_unreachable` (502), `headscale_refused` (Headscale's own status) |
| ERP `client_renewal.challenge` and `renew`, in the answer; no screen shows them | `not_signed_in`, `not_by_passkey`, `sign_in_too_old`, `not_available`, `too_many`, `bad_challenge`, `busy`, `not_known`, `bad_proof`, `other_person`, or the approval service's code. After `unknown_node`, `not_a_desktop_client`, `node_expired` and `key_changed` only a new approval helps |
| ERP `localsend_api.peer_statement` | `ls_signed_out` (403), `ls_bad_request` (400), `ls_too_many` (429); `check_statement` never says why |
| ERP `localsend_api.windows_ticket` | `ls_signed_out` (403), `ls_bad_request` (400); in `report`: `tc_old_ticket` (403), `ls_signed_out` (403), `ls_id_taken` |

What each means is in the part's README.

**What protects the device's identity.** The key that renews the approval is in the security chip where there is one, and never leaves it. The network's keys are in one file, sealed by Windows for that Windows user (DPAPI).
Another ordinary user, and a copy of the file on another PC, cannot open it. **Not protected:** any program running as
the same person, and an administrator of the PC. Such a program can open the file and join as this PC, or read the port's
password from memory and use the connection while the program runs. It reaches what the network's rules give a Windows client
(the ERP's address, the calls' port and LocalSend), and the ERP still asks for its own sign-in. That is why a Windows client's
own word is never believed, and why a renewal needs the person's passkey sign-in as well. For a lost PC, an administrator removes its device; the file is then
worthless.

## 6. Why these parts

- **Electron instead of CEF** (owner, 26 December 2026, after a trial with the Desk, outside websites and the phone sign-in). It gives views, sessions, downloads
  and tabs that we had to build ourselves in C++, and its own check that only our code runs. The newest stable line is pinned,
  now 45 with Chromium 156. How fast it follows Chrome's critical fixes is not measured yet; CEF took four to six days for the updates of 1 and 8 December 2026.
- **What Electron does not do, and we do:** it has no protection against pages that call this PC or the private network, so outside websites go
  through a filter of ours; it would write a download to the disk before it can be refused, so files are taken earlier, into memory.
- **CEF set aside after three builds** (24 to 26 December 2026; nothing with it was released), and **CefSharp** before it: that one switches the sandbox off in its code
  ([`CefSettingsBase.h`](https://github.com/cefsharp/CefSharp/blob/v158.0.70/CefSharp.Core.Runtime/CefSettingsBase.h)).
- **WebView2 set aside:** closed source (decision log).
- **Our own setup and updater instead of Velopack** (read at version 1.2.161): its helper shows a progress window, asks
  for administrator rights when it cannot write, switches with two renames that a power cut can leave half done,
  deletes the old version, and checks no signature. NSIS would have needed the same updater of ours, so it was not
  needed either. Inno Setup and WiX were set aside for their licence terms.
- **Every update is a full download** (197 MB). Sending only the changed parts was measured: 79 instead of 111 MB for
  the largest file, not worth a second way that can fail. On the disk: 410 MB, twice that with the previous version.
- **Phone sign-in is Windows' own window** on Windows 11 from 23H2
  ([passkeys.dev](https://passkeys.dev/docs/reference/windows/)); from 24H2 Windows asks once whether the app may use
  passkeys ([Microsoft](https://learn.microsoft.com/en-us/windows/security/identity-protection/passkeys/)).

**A free signature from SignPath Foundation is looked at later** ([conditions](https://signpath.org/terms.html), read
24 December 2026). In our favour: an open licence, a public build. Against or open: an unsigned release must exist
first; the repository is young; the phone app in the same repository uses closed Google parts. Also needed: a signing
policy with the team's roles, a privacy statement and two-step sign-in for the team. Windows would show **SignPath
Foundation** as the publisher. Nobody has applied.

**What the office editor does with the keys** (ONLYOFFICE's source, `sdkjs` at `v10.0.0.176`; not tried in the WC with a
real document):

| Key | Spreadsheet | Text document | Presentation |
|:--|:--|:--|:--|
| Ctrl+PageUp / PageDown | previous / next sheet (`cell/model/Shortcuts.js` 108-109); since 25 December 2026 the window leaves them to the editor | nothing | nothing |
| Alt+PageUp / PageDown | previous / next sheet (same lines) | previous / next page (`word/Editor/Shortcuts.js` 289-290), or the header above / below (116-117) | nothing |
| Ctrl+Tab | nothing assigned; the Tab code would move one cell (`cell/view/EventsController.js` 1155); the window takes it first | nothing | nothing |
| Alt+Home | the Home code would go to the first column (`EventsController.js` 1302-1303); the window takes it first | nothing | nothing |

## 7. What was tried, and what was not

**Seen to work** (24 December 2026):
- the owner's phone sign-in from the trial window, once, on a Windows 11 PC, with a passkey on the phone;
- the trial's node on the test control server: joined in 4.7 seconds, back in about 3; the ERP's sign-in page came
  through with its certificate; the sign-in gate, a thin client and another server could not be reached;
- on GitHub's Windows: the setup, update, going back and removal with a stand-in app; the node with Tailscale's own test
  control server, LocalSend both ways against the thin client's code, support viewing of a window.

**The window's own check in the first rounds, on CEF** (GitHub's Windows, real keys and mouse, a stand-in Desk; commit `74580c509`, run
51744705833; P198): 395 of 395 points pass, in seven parts. Among them: approval, the Desk through the node's port, sandbox and bridge, every
key of section 4, other sites blocked or opened outside, one address per click, a download from another site blocked, a refused sign-in,
downloads with Windows' mark, the print window
and a print to PDF, putting away and coming back, a notification and the click on it, the last copy, support's question
and End now, unsaved work, Windows ending the session, a version that is too old. **New in the second round:** calls with a made-up
camera and microphone, sharing the screen, the relay given to Chat only, a node that starts again, the end of Chat at a
sign-out, a blocked download, the two new notifications, a pause with and without unsaved work, a fix that installs itself; and
the real node on Tailscale's test network, with a call through its relay to a stand-in call server.

**The full package** (as it was before the third round; the same run): the real app and the real node built, signed with a key made on the spot, installed and
started with an ordinary user's rights, updated from 1.0.0 to 1.1.0, paused while it ran, brought back by a fix that installed
itself, and removed without a trace. No control server was there, so the node did not connect.

**The second round** (25 December 2026):
- the real Headscale 0.29.8 on GitHub's runner, with our approval service, our policy and real nodes: approval, renewal, what each
  tag reaches, and the pause's policy there and back;
- the node's tests, among them a stand-in call through the running program over Tailscale's test network, and the ERP's and the
  updater's tests with stand-ins;
- after the security review: with 300, and with 600, connections that come back at once, none of 6 new requests failed at any of the node's three ports; the updater's new pause,
  with stand-ins;
- before it, with throw-away code on one laptop: 720p video and sound through a relay in the node, about 4 Mbit/s, no loss.

**The third round** (25 December 2026):
- the list approved on a phone: made and read by the server's and the updater's tests from the same example files, with made-up keys; **never with a real phone;**
- the approval service with the new key field: with stand-ins;
- the window's keys, one window, links and Lock: on GitHub's Windows, with a stand-in Desk;
- the last security review's changes (section 4) have tests with stand-ins in the code; **not tried on a real PC:** a support view that ends because the strip is missing, a refused type from a real site, a call after a
  real sign-out, typing after Alt+Space with the real Desk;
- **not:** this window with the real Desk of the same branch.

**The fourth round, the window on Electron** (26 and 27 December 2026; GitHub's Windows, real keys and mouse, a stand-in Desk and stand-in sites; commit `207522423`,
run 51995478453; the checks are listed in [`app/README.md`](../../integrations/desktop-client/app/README.md)):
- every part passed: the window and its keys, links, files that go to the Desk without touching the disk, outside websites with and without the ticks, calls and
  sharing, help's question and strip, a pause, the real node on Tailscale's test network;
- the full package with the real updater: installed as an ordinary user, updated, paused, brought back by a fix that installed itself, removed without a trace;
- **not:** the real Desk, the real sign-in service and a real control server with this window; the change from the last CEF version on a real PC. People sign in once
  more after it, because the browser's data begins anew.

**Not tried yet** (P198, step 1's test on real PCs):
- the program's memory after about 50 sign-outs with an outside website open each time: the engine keeps each emptied session until the program ends;
- a key in a real security chip: no test machine had a working one;
- the owner's list with a real administrator's computer, and the name the control server gives for it; an update from a real server, approved on a real phone;
- the end of the PC's session after a real sign-out on the phone; the browser block with the real sign-in service;
- a real call between two PCs, in Chat, with our call server, the real Element Call and a real camera, microphone and headset; sleep and a
  changed network during a call;
- the 30 minutes before a pause in full, and with a PC that sleeps (the rule was checked with jumps in time, the window with 50
  seconds instead); a pause while a file is being downloaded, which would end the download;
- the memory that the Desk's and Chat's own page processes cost with the real pages (with nearly empty ones: 102 instead of 57 MB);
- the real sign-in service: installing the claim and its way back, and what a real passkey, code or recovery sign-in gives. So no
  renewal has gone through from end to end;
- the migrate and the new record on a real site; the approval's lock with two requests at once on a real MariaDB; a real token's
  `auth_time`;
- the tick with the real Desk, node and ERP together;
- the pause on a person's PC, the new policy lines and `/renew-desktopclient` on our own server; `docker exec` and `docker kill` as the SOP has them;
- the two new notifications as a person sees them, and the publisher as Windows shows it;
- phone sign-in in this program (only in the trial window), and ERP Mobile as the passkey;
- the two characters from a phone (P422): no real phone, no real radio in this program (GitHub's machines have none) and not the real sign-in service; the
  phone, the business system and the sign-in service are stand-ins in the tests;
- the real Desk as the counterpart, and the real node with our control server, the approval service and the ERP;
- sites that are not in `hosts`, which go directly over the ordinary internet;
- a real printer, and a page that calls `window.print()` by itself;
- two monitors, sleep and a changed network;
- Windows' own keys (Alt+Tab, the Win key, Ctrl+Alt+Del, Win+L), and the keys in a real document in the office editor;
- notifications as a person sees them, and whether the name in the notification of a call stays in Windows' list of past notifications (Electron has no "don't keep" for this kind); and whether a mail's notification that came after a call's stays when the call's is taken away;
- a file window or a message is open and another program is in front: whether the icon's Open and a clicked notification bring that box (the shortcut is tried at every build);
- a second PC and a clean PC;
- LocalSend between two real PCs, and a helper's view through the relay;
- a large download through the private network, and many people at once.

## 8. SOPs and related guides

- [Approving a device, Windows clients included](../sop/thin-client-approval.md), [the private network's devices
  (removing)](../sop/private-network-devices.md), [a leaver](../sop/leaver-offboarding.md), [installing on a
  PC](../sop/windows-client-install.md), [viewing a person's window](../sop/windows-client-support-viewing.md),
  [making, approving and publishing a version](../sop/windows-client-release.md), [the phones that approve updates](../sop/update-approval-phones.md), [a critical browser fix is
  late](../sop/windows-client-late-browser-fix.md).
- [Updates approved on a phone](updates-approved-on-a-phone.md), [the owner and the administrators](owner-and-administrators.md).
- [The private network](private-network.md), [Thin clients](thin-clients.md), [LocalSend](thin-client-localsend.md),
  [The "thin client only" group](thin-client-only.md), [Sign-in](sign-in.md), [Office editor](office-editor.md),
  [The Desk](desk-portal.md).
- Work items: P198 (this client), P375 (one repository, reusable modules), P193 ("thin client only"), P172 (one computer
  session).
