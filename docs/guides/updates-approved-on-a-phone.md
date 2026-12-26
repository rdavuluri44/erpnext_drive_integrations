# Updates approved on a phone (P198)

**State:** built on the server and in the updater (25 December 2026), not released. The administrators' page is `/admin-updates`
(26 December 2026), and every step of an administrator is on it. The Windows client's updates use it; the thin client's part is there but switched
off. Tried with made-up keys and the same example files on both sides; not with a real phone (section 7). Development is assisted by AI agents.

## 1. What it is for, and who uses it

Every PC runs what an update gives it, so somebody must say yes to each update. That is an administrator, on their own phone, with the fingerprint,
once for all PCs. No signing key of ours lies on a server, on GitHub or on a computer.

| Role | Does |
|:--|:--|
| Operator | builds a version; puts package and list on the update server |
| Administrator | compares the code and approves on the phone; any one is enough |
| Owner | their phone is the first that counts |

## 2. Setting it up from scratch

1. **How many phones** (owner, 26 December 2026): a test site's list holds only the owner's phone. Production has two, the owner's and one administrator's, and **either one
   approves alone, not both together.** Nothing enforces it: the system takes 1 to 20 phones. ~~Two people have key phones, everywhere~~ (replaced 26 December 2026).
2. The owner, on their own signed-in computer, opens `/admin-updates` and chooses "Use my phone". **Today only an owner who is an administrator too can do
   this** (section 6). Its `product` is the operator's `desktop_updates_product` (section 5); without it, the shown name without spaces.
3. "Download" gives `trusted_phones.json`. The operator puts what is in it into `config.json` in the private deployment profile as `trusted_phones`; `product` there **must be the same word**
   as `product` in the file. It reaches the PCs with the setup file. The button stays until a build that knows these phones was added.
4. **Production only:** the owner adds an administrator's phone on `/admin-updates` and approves that on their own ([SOP](../sop/update-approval-phones.md)). From then on two
   phones count, and one may be lost. On a test site leave this out; when that one phone is lost, every test PC needs a visit.
5. The update server has a name of its own on the ordinary internet ([release SOP](../sop/windows-client-release.md)). The operator names the
   folder `desktop_updates_folder` in the site config, serves it there (or a copy of it), and starts `write_published` every 5 minutes by the server's timer (section 5). Try it once: it answers
   `nothing approved`.
6. The first version is built, approved and published by the same SOP.

Check at the end: `overview` shows the phones of step 1 and the version that is out; a test PC installs it, and its `update-status.json` says `"reason": "ok"`.

## 3. The workflow

1. A build on GitHub makes the package, the setup file and `release-<version>.json`, and prints a **code** like `7F3K-92QM-4T6P-XW2H`.
2. An administrator opens that build **on GitHub itself**, not through the business system, and notes the version and the code.
3. On their own signed-in computer they open `/admin-updates`, add `release-<version>.json` with "Choose file" and start the approval with a reason.
4. Their phone shows what will be signed. They compare version, code and pause with the note, then give the fingerprint.
5. The server checks the approval as a PC would and the list is out. The server's timer writes it into the update server's folder. **So the package must lie
   there before the approval.** No call gives the list to a guest.
6. Every PC checks everything again by itself before it installs.
7. **Before 60 days are over** the version that is out is approved again. The code stays the same.

**On the computer, `/admin-updates`** (texts: owner, 26 December 2026; versions, codes, names and dates are examples; the name is the setting `windows_client_name`):

| Situation | Text | Buttons |
|:--|:--|:--|
| The owner, first day | "Use your phone to approve updates? It will be the first one that counts." | Use my phone, Cancel |
| Set up (the owner) | "Your phone can approve updates now. Give this file to the person who builds the setup file." | Download |
| No version yet | "No version has been approved yet." | Choose file |
| Add a build | "Add the release file of a finished build." | Choose file |
| Wrong file | "This is not a release file of ERP Desktop. Nothing was changed." | Choose file |
| Nothing new | "All approved. Version 1.4 is out." | Pause |
| A new version; or the one that is out needs a phone again, because its phone was removed or its days are over | "Version 1.5 is ready. Code: 7F3K-92QM-4T6P-XW2H. Compare it with the code on the build's page on GitHub. If they differ, do not approve." | Approve on my phone |
| Waiting | "Open the request on your phone and approve it with your fingerprint." with the QR code, how to scan it and the time left, as on `/admin-computer` | Cancel |
| Approved | "Version 1.5 is approved. PCs get it at their next check." | Close |
| The approval ends within `update_approval_remind_days` | "Approve version 1.4 again before 23 February. After that, PCs stop getting updates." | Approve on my phone |
| This phone does not count (`phone_not_trusted`) | "Your phone cannot approve updates yet. Ask an administrator whose phone can." | Close |
| Add a phone | "Add Ravi's phone? Call them first and compare the code on their phone." and the code | Approve on my phone, Cancel |
| Phone added | "Ravi's phone can approve updates now." | Close |
| Remove a phone (not the last one) | "Remove Ravi's phone? It can no longer approve updates." and the code | Approve on my phone, Cancel |
| Removed | "Ravi's phone can no longer approve updates." | Close |
| Pause | "Pause ERP Desktop on all PCs? People have to stop working in it." | Approve on my phone, Cancel |
| Paused | "ERP Desktop is paused. PCs stop at their next check." | End the pause |
| End the pause | "End the pause? Do this only if version 1.4 is safe after all." | Approve on my phone, Cancel |
| Ended | "The pause has ended. PCs start again at their next check." | Close |
| All phones lost (the owner) | "No phone on the list can approve any more. Start again with your phone? Every PC then needs a visit with a new setup file." | Approve on my phone, Cancel |
| Failure, and a request that ended without the phone | "It did not work. Nothing was changed. Try again." | Try again, Close |

- **"Nothing was changed" is said only when it is known.** A refusal is known. When an answer is lost, the page says "No connection. Look on your phone to see if it was saved. This page
  looks again by itself." and reads the overview until it has it; then it says what holds.
- **The page only asks.** The server checks each request, the phone decides, and approving the same version again keeps its pause and its last day for older versions.
- **Pause is there whenever a version is out and not paused,** also while a new version waits or an approval ends. It always means the version that is out.
- **Every newer version that was added is listed,** the highest first, each with its own code: a file with a very high number hides neither the real new version nor what the one that is out needs.
- **What the phone gets is what the page showed.** Before the QR code is shown, the page compares the text that will be signed with the version, the code, the pause or the phone the person just read. If they differ,
  it takes the request back and says that it did not work. The server makes version and code out of the stored release file, never out of a field beside it. This does not replace the comparison with GitHub.
- **A release file is untrusted:** at most 4,096 characters, one exact form, every name once, of this product and channel. Anything else changes nothing. It gives no right by itself.
- **A person nobody knows any more** stands there with their phone's code instead of a name.
- **Not on the page, because no text is agreed:** a last day for older versions (`too_old_after`) and the PCs without a good check. These are calls.
- **The phone app shows no code of its own phone yet,** so "compare the code on their phone" cannot be done until it does.

**On the phone.** The heading is "Updates of the Windows client" or "Updates of the thin client" (owner, 26 December 2026). The lines:

| Line | Meaning |
|:--|:--|
| `WindowsClient 1.2.3` | product and version |
| `Code 7F3K-92QM-4T6P-XW2H` | the package's; the same as on GitHub |
| `Channel stable` | |
| `Pause: none` | or `every version`, `every version older than 1.2.0`, or both |
| `Older versions stop after 2027-01-31` | only when a last day is given |
| `List ...` | the mark of the whole list; it binds the rest and need not be compared |

**Pausing** goes the same way: the approval says that every version stops ([late browser fix](../sop/windows-client-late-browser-fix.md)). It ends with the approval
of a newer version, or of the same one as a false alarm ("End the pause"). After a pause every later list names the lowest good version by itself.

**What an ended false alarm does:** it frees exactly the version that was paused, and nothing older.

| Was out | Paused | Ended as a false alarm | Later |
|:--|:--|:--|:--|
| 1.4, nothing paused before | 1.4 | every version goes on; no lowest good version | the next versions name none |
| 1.4 as the fix for a flawed 1.3 (lowest good version 1.4) | 1.4 | 1.4 goes on, **1.3 and older stay paused** | every later list names 1.4 or higher |

An old list cannot undo it either way: each PC refuses a list with a lower serial, so a list from before the pause ends no pause, and one from before the flaw was known does not bring the old version back. The server refuses
a false alarm for another version, one without a pause, and one that also asks for another lowest good version (`pause_invalid`).

**All phones on the list are lost.** The owner, who must be an administrator too, sets up a new key phone, starts a new beginning on the page and approves it on that
phone ([SOP](../sop/update-approval-phones.md), D). It is refused with `phones_exist` while one phone of the list belongs to an administrator who can act: that one adds the owner's phone, and no PC is
visited. A paused administrator does not count as one who can act, so lift the pause first, if it is to end anyway. **After a new beginning every PC needs a visit** with a new setup file;
until then it goes on with the version it has, and no update reaches it.

**Which PCs get no updates.** The Desk on a PC tells once an hour when its updater last looked. For a PC in use without a good look for 7 days the
administrators get "A Windows PC gets no updates." and "PC-12, used by Ravi, last checked for updates on 18 December. Check that ERP Desktop is
running and connected on it." (agreed; the names are examples). A PC that never had a good check counts from its approval: "PC-12 has never looked for updates."

**Whose phone is it?** `overview` shows for each phone the person, and whether they can act as an administrator now. The administrators get an alert each day while a phone on the list belongs to nobody
who can: "Ravi's phone still approves updates, but Ravi is no longer an administrator. Take the phone off the list." That is said only when it is so. For somebody who is only paused, has a new phone, or is not known, no
sentence is agreed; the alert shows the name or code with `phone_paused`, `phone_replaced` or `phone_unknown`.

**The other alerts to the administrators** (owner, 26 December 2026), looked at once a day:
- "Approve version 1.4 again before 23 February. After that, PCs stop getting updates.", from `update_approval_remind_days` before the end until somebody approves, also after the last day.
- "Calls with people on other Matrix servers was changed. It takes effect after the server has been updated.", once for each change of that setting.

## 4. The rules (logic)

| Rule | Who, when, why |
|:--|:--|
| An administrator approves each update with the fingerprint, once for all PCs; any one is enough | Owner, 25 December 2026 |
| A test site's list holds only the owner's phone; production has two, and either one approves alone. Not enforced | Owner, 26 December 2026. *Replaced* "two at least" everywhere |
| The page asks for an approval again 15 days before its end; the number is the administrators' (design) | Day 45, when the release procedure approves again |
| No key outside a phone. ~~An Ed25519 key and a spare, kept by the operator~~ | Owner, 25 December 2026: "i dont want any other keys apart from the one stored on the user phone". *Replaced* the key of 24 December 2026 |
| A new administrator's phone counts only after a phone that counts already has approved it; the owner's counts from the start | Owner, 25 December 2026: nobody lets themselves in |
| A pause can be asked for whenever a version is out; a false alarm can be ended on the page, on a phone | Owner, 26 December 2026. *Replaced* "only when nothing is new" |
| An ended false alarm frees only the paused version (design) | An older version with a known flaw must not come back by the way of another version's false alarm |
| A list counts for 60 days | Owner, 25 December 2026. A list held back by somebody else ends by itself |
| Staff get the Windows client only with a browser engine that has Chromium 156.0.8078.159 or later | Owner, 24 and 25 December 2026 |
| The alert after 7 days without a check; the number is the administrators' | Owner, 25 December 2026 |
| A day counts as "in use" when the Desk was open and there was no newer check; two such days are needed (design) | A PC back from a holiday raises nothing |
| The two products share nothing: builds, phones, chain and list are each their own (design) | An approval for one is never one for the other |
| The code is compared with GitHub, not with the business system (design) | A business system in wrong hands can show anything, but it cannot change the code |

**What it protects, and what not, when the business system is in wrong hands:** nobody there can sign, so no PC takes a list that no trusted phone signed. **Two
things rest on the person:** comparing the code, and approving a new phone only when they asked for it themselves. The app does not show a phone's
code anywhere else, so a foreign phone looks like the expected one. Once approved, it signs every later update. The server can also hold back updates
and pauses; the 60 days are the limit of that.

**On the Windows client the approval protects against** the download server and the network, **not against a program that runs as the same Windows user.** The client is installed in that person's own folder, without administrator
rights, so such a program can change its files, the updater and the phones it trusts.

**When every phone that counts is lost,** each PC needs a new setup file. Known and accepted (owner, 25 December 2026).

## 5. In the code

| Where | What |
|:--|:--|
| [`erpnext_drive_integrations/desktop_updates/`](../../erpnext_drive_integrations/desktop_updates/README.md) | lists, texts, approvals, the PCs' last checks; the calls with who may use them |
| `www/admin-updates.html`, `www/admin_updates.py`, `public/desktop_updates/admin-updates.js` | the administrators' page, in the look of `/admin-computer`; `tests/test_desktop_updates_page.py` |
| Record types **Desktop Release**, **Desktop Update List** | the builds; the lists with their approvals |
| `custom_hr/computer_changes.py` (P364) | "started on the computer, approved on the phone": the QR code, the screen, "Not me" |
| [`integrations/desktop-client/update/`](../../integrations/desktop-client/update/README.md) | the reader on the PC, packing, the codes on the PC's side |
| `tests/desktop_update_vectors.py` | the example files both sides are tested with |

**Settings:**

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `windows_update_alert_days` (Phone App Settings) | 7 | 3 to 30 | the administrators |
| `update_approval_remind_days` (Phone App Settings) | 15 | 7 to 30 | the administrators |
| `windows_client_name` (Phone App Settings) | ERP Desktop | up to 60 characters; the same as `name` in `config.json` | the administrators |
| `desktop_updates_folder` (site config) | none: nothing is written | a whole path that exists and that only the business system can write to | the operator |
| `desktop_updates_product` (site config) | none: `windows_client_name` without spaces and signs | 2 to 40 letters, digits, `.`, `_`, `-`; the same as `product` in `config.json`. Set it before the first phone | the operator |
| `trusted_phones` (`config.json`) | none, needed | 1 to 20 phones, as `first_phones` gives them | the operator, with a new setup file |
| the product `thinclient` (`products.py`) | off | on or off | the developer, after the owner's decision |

**The timer's command:** `bench --site <site> execute erpnext_drive_integrations.desktop_updates.service.write_published`. It writes `windows/updates.list` in one step, only when it changed, and
never takes one away. It answers `off`, or for each product `written`, `the same` or `nothing approved`.

**What the public can read in the list:** what the phone signed, because the PCs check exactly that. The reason is always "Approval of updates"; what the administrator typed stays in the business
system. Also there: times, a one-time ID, the phones' public keys, and **the approving person's sign-in name** (section 6).

**Refusal codes, server:** `release_invalid`, `release_trial`, `release_exists`, `release_unknown`, `release_older`, `release_phones` (the build trusts phones that are not
known here), `pause_invalid`, `day_invalid`, `product_invalid`, `product_unknown`, `product_off`, `field_not_possible`, `phones_invalid`, `phones_exist`,
`phones_missing`, `phone_not_trusted`, `person_invalid`, `approval_other`, `nothing_to_change`, `owner_only`, `admin_paused`, and those of a change started on a computer
(`not_allowed`, `computer_only`, `sign_in_again` among them).

**On the PC** (`update.log`): `list_missing`, `list_too_large`, `list_damaged`, `list_invalid`, `list_product`, `list_channel`, `list_serial`, `list_expired`, `list_not_yet`,
`chain_broken`, `approval_unknown`, `approval_other`, `approval_damaged`, `approval_clock`; the others are in the updater's README.

## 6. Differences between what was agreed and what is built

These wait for the owner's decision (P198):

- **An owner who is not an administrator approves no updates.** "The owner's phone counts from the start" was agreed, and an owner need not be an administrator
  ([owner and administrators](owner-and-administrators.md)). Every call asks for an administrator who can act (`not_allowed`, `person_invalid`). The owner may add themselves first.
- ~~A removed or paused administrator's phone goes on counting.~~ *Closed 25 December 2026:* the person is checked too. Their phone starts and approves nothing on the server, and the daily alert asks for it to
  be taken off. **A PC looks at phones only,** so take it off all the same.
- ~~When every phone is lost, the server cannot begin a new list.~~ *Closed 25 December 2026:* `restart_phones`.
- **The approving person's sign-in name is in the public list.** Today's phone app signs it. A small change in the app and the server can put a mark of the phone's key there instead. Lists approved before
  keep the name, so it is to be decided before the first real approval.
- ~~A PC that never had a good check raises no alert.~~ *Closed 25 December 2026.* Still not told: a PC whose Desk no longer opens.
- ~~An alert before the 60 days end.~~ *Closed 26 December 2026.* **Not agreed yet:** a notice to the owner when a phone is added. It does not exist.

## 7. Not tried yet

The page on a real site, in the Windows client and with a real phone; the approval's text on a real phone; the migrate; a real update server and the timer that fills its folder.

## 8. SOPs and related guides

- [Making, approving and publishing a version](../sop/windows-client-release.md), [the phones that approve](../sop/update-approval-phones.md),
  [a critical browser fix is late](../sop/windows-client-late-browser-fix.md).
- [The Windows client](desktop-client.md), [approvals on the phone](phone-approvals.md).
- Work items: P198, P364.
