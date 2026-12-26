# Help inside the Desk

A person asks for help from their Desk. Somebody above them, or an administrator, takes the request. After the person pressed
Allow, the helper sees that window inside their own Desk. They can look, not click or type (P198, P347; owner, 26 December
2026). Built, not released: nothing of this has run on the test site yet.

Modules: `support-help` ([README](../../erpnext_drive_integrations/support_help/README.md)), `support-relay`
([README](../../integrations/support-relay/README.md)), the viewing part of the Windows client's
[node](../../integrations/desktop-client/node/README.md). The interface between them is section 17 of
[the contract](../../integrations/desktop-client/CONTRACT.md). What people do by hand is in the
[SOP](../sop/windows-client-support-viewing.md).

## 1. Workflow

1. **The person** opens "Get help" in their menu and says whether it is about their work or about the computer. They see it only
   on a thin client or a Windows client that can be viewed.
2. **Everyone who may help** sees the request at the same moment. The first to press Help gets it; it goes away for the others.
   Nobody after 10 minutes: the person may keep waiting or cancel.
3. **The person's device** asks: who wants to see this window, Allow or Decline. The device draws this question itself, never a page. No
   answer in 30 seconds counts as no; the helper may ask again, or lets go, and the request goes back to the others.
4. **After Allow** the picture opens in the helper's Desk. The person sees who is looking, and End now, all the time.
5. **Pages the helper may not open themselves are covered** with a grey box before they are drawn. The person's own screen stays normal.
6. **It ends** when either ends it, at the person's sign-out, after 60 minutes, when the helper may not help any more, or when the connection breaks.

## 2. Logic

| Rule | Who and when | Why |
|:--|:--|:--|
| Help with work goes to everyone above the person (`Employee.reports_to`, up the line), at the same time; the first gets it. Nobody above: the administrators | owner, 26 December 2026 | anyone higher up can help a junior person |
| A problem with the computer goes to the administrators | owner, 26 December 2026 | |
| There is no list of helpers. ~~"Who may view screens for support" (`support_viewers`), 25 December 2026~~ | owner, 26 December 2026 | the line and the role decide, read anew at every step |
| The helper sees it inside the Desk. ~~UltraVNC's viewer on an administrator's computer, 21 December 2026~~ | owner, 26 December 2026 | no program to install; helpers' computers get no way to other computers |
| A helper sees a page only if they could open it with their own sign-in. Not sure: covered. Mail, chat and private files always | owner, 26 December 2026 | help must not show more than the helper's rights do |
| Only the page is covered; top bar and menus stay, but tab names and messages that name a covered page are covered too. Where a box is not certain, the whole picture | owner, 26 December 2026 | |
| View only: no key, click or clipboard. The relay and the device each drop them | owner, 21 December 2026 | the baseline of support viewing |
| The person allows each time, for one helper | owner, 20 December 2026 | the person is the lock |
| At most 60 minutes (the setting goes no higher, nor do the relay and the Windows client); 30 seconds to answer; 10 minutes to the reminder | owner, 26 December 2026 | settings |

Decided while building, with the reason:

- **The walk up ends at a loop, at somebody who left and at a switched-off account.** Somebody without an account is passed over. A wrong line then asks fewer people, never more.
- **Lists are compared by rows.** Two people may open the same list and see different rows. The list is shown only when the helper's rights
  cover every row the person's rights cover. A report is shown only when it is one fixed query and the helper has no user permissions; script and
  custom reports may choose their rows by who asks and are covered.
- **A record not saved yet is covered.** Duplicate and "Create" open it already filled from another record.
- **Custom pages, prints, dashboards, calendars and boards are covered**: no rule tells what they show.
- **An address that is not written as the Desk writes it is covered.** Where it can be read in two ways, both must be allowed.
- **The device asks the business system itself**, signed with the key it was approved with. A page only names the request. So a page that
  was taken over cannot start a view, and the question's name cannot be made up.
- **The view ends with either sign-in**, the person's or the helper's.
- **The helper's Desk gets the picture over the private network only.** The proxy refuses every other address. ERP Desktop comes that way; a thin client
  when the relay has a name of its own, which its settings send through the thin clients' gate: only the picture takes that way, the Desk does not
  ([relay](../../integrations/support-relay/README.md), "A name of its own").
- **A view starts covered.** A picture leaves only after the first message about boxes, and the boxes are painted into the raw picture before
  it is packed. When a change is not confirmed within 2 seconds, the view ends.
- **Only the relay reaches the viewing port** (`tag:support-relay`, TCP 5900). Administrators' devices no longer do.
- **The first reason of an end stands.** Device, relay and both Desks may report one.

**Ways around it, and what closes them**

| Way | Closed by |
|:--|:--|
| Somebody changes who a person reports to, to see their screen | the person must still allow it by name; the change needs the right to edit staff records and is in its history |
| A page draws a false question | the question is a window of the device; a click by a program does not count |
| A picture leaves before the box is there | the box comes first, and the order is kept by one lock in the node |
| A ticket or the one-time word is used twice | each leaves the server once; the device keeps its SHA-256 and takes it once |
| Somebody fills the relay's places, or one thin client the gate's, so others get no picture | only addresses the ERP signed take a place, two for each attempt; the gate counts for each thin client |
| Another device on the private network connects | the network's policy, and the device checks the caller's tag |
| The helper photographs their screen | **open**: nothing prevents it; the record says who looked and when |
| A covered page speaks or notifies outside the page | names in tabs and messages are boxes; anything else is for the Desk to name |

## 3. Code

| Part | Where |
|:--|:--|
| Who may help | `support_help/people.py` |
| The request and what the time does to it | `support_help/requests.py` |
| Which device a session is on | `support_help/devices.py` |
| May the helper see this page | `support_help/pages.py` (`may_show`) |
| The Desk's calls | `support_help/api.py`: `ask`, `cancel`, `keep_waiting`, `end`, `mine`, `list`, `take`, `drop`, `viewer`, `may_show` |
| The device's calls | `support_help/device_api.py`: `view`, `answer` |
| The relay's calls | `support_help/relay_api.py`: `redeem`, `still` |
| The road of the picture | `integrations/support-relay/` |
| Capture, boxes, the viewing port on Windows | `integrations/desktop-client/node/support/` |
| The helper's picture | `public/support_help/viewer.js` with noVNC beside it |
| Who reaches the viewing port | `integrations/headscale/policy.hujson` |

**Settings**

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `support_help_minutes` (Phone App Settings) | 60 | 5 to 60 minutes | owner |
| `support_help_answer_seconds` (Phone App Settings): the time to answer the question. Both clients use it. A thin client with an image from before 27 December 2026 uses its own signed setting `support.consent_timeout_seconds` (30, 10 to 120), a newer one only when the ERP names no usable time | 30 | 10 to 120 seconds | owner |
| `support_help_wait_minutes` (Phone App Settings) | 10 | 1 to 60 minutes | owner |
| `support_help_keep_days` (Phone App Settings) | 365 | 30 to 3650 days | owner |
| `support_help` in `cloud_features` | on | on or off | operator |
| `cloud_support_relay` (site configuration) | none: no picture | a `key` of 32 characters or more; `host`, the relay's own name (empty: the Desk's), below the Desk's or beside it under the same parent domain | operator |
| The relay's own settings | | [its README](../../integrations/support-relay/README.md) | operator |

Fixed in the code: 10 requests an hour for each person; a ticket is good for 30 seconds and once; the device's challenge for 60
seconds and once; device and relay ask every 20 seconds and stop 50 seconds after the last yes; a device silent for 75 seconds ends the view; a request nobody takes ends after 12 hours.

**Codes**

| Where | Codes |
|:--|:--|
| The Desk's calls | `bad_request`, `not_signed_in`, `already`, `device_unknown`, `nobody`, `too_many`, `not_allowed`, `taken_by_other`, `not_available`, `waiting` |
| The device's calls | `bad_request`, `not_known`, `bad_proof`, `too_many`, `not_available` |
| The relay's calls | `not_allowed`, `not_available` |
| Why a request ended | `cancelled`, `declined`, `no_answer`, `ended_person`, `ended_helper`, `lost`, `time_limit`, `not_allowed`, `cover_failed`, `signed_out` |

**Record.** Help Request: who asked, and how the request is now. Help Attempt: one line for each time somebody took it, with the helper, when it was taken,
allowed and over, and why; a line is never overwritten, also when the same helper asks again. No picture and no page name, not
in the logs either. The device keeps its own lines.

## 4. Setup checklist

1. The staff records name who each person reports to. Where it is empty, the administrators get the request.
2. The policy with `tag:support-relay` is on the control server ([private network](private-network.md)).
3. The business system is released with its migrate. The four settings show their defaults.
   A Windows client is known to a sign-in from the proof it gives there or at the Desk's next start.
4. The relay runs, is healthy, and its key is in the site configuration too ([its README](../../integrations/support-relay/README.md), "Setting it up"). For helpers at thin clients it has a name of its own.
5. For thin clients `thinclient_ticket_proof` is `watch` or `on`, and they start an image that can be viewed this way. An older image cannot be viewed at all.
6. The Windows client is the version with this part.
7. Try it: ask, allow, open a page the helper may not open (it must be grey), end it from each side; then two helpers at the same moment.

## 5. Not tried

The whole road with a real person and a real helper; Frappe's own permission code on a real site; two database sessions taking a request at
the same moment (shown with threads and a stand-in for the database's locks); the relay on a real control server; many views at once; two monitors.
