# Guest on thin clients: a site off or on, restricted hours, taking the role from a person, and a misuse report

**Status:** applies once P236 is on production · **Owner of this SOP:** admin · **Last reviewed:** 28 December 2026

## Purpose

A thin client may offer a **Guest** profile next to Work (guide `docs/guides/thin-client-personal.md`): a full,
sealed Chromium. What a person does there stays on that thin client only for them, or nothing is saved. On the thin clients it is called Personal until their next update. Everyone may use it by default (the role "Guest profile on thin
clients"), at every site, at every hour. Keeping it from a site, an hour or a person relies on a person, as does a
misuse report. A misuse report needs care: the log says who used Guest and when, never what they did there, and
this SOP must not be used to look for more.

## Who

- **Owner:** decides which sites and hours, who is kept out, and what happens after a misuse report.
- **Admin (System Manager):** switches sites, sets restricted hours and short sessions, takes the role away or gives it
  back, sets the extension lists, names the log readers.
- **Log readers** (roles the admin names): read who used Guest and for how long.

## When

- A site has a weak connection, or the owner decides a site should not offer Guest.
- The owner decides on hours when Guest is not offered, or on short sessions during them.
- The owner decides a person may not use Guest.
- Someone reports misuse of Guest (a complaint, a warning from the internet provider, a person seen using it
  wrongly).

## Steps

### 1. Switching a site off (or on again)

1. **Thin Client Profile Settings**, table **Devices**: every thin client of the site has its site (and company if
   there are several). A thin client not listed has no site and is never switched off by a site row.
2. Table **Sites**: add the site with **Offer Guest here** off. Save. A refusal names what to correct
   (`tc_bad_site`, `tc_duplicate_site`).
3. Within a minute the site's thin clients show only Work (the start screen goes straight to the Desk). Guest
   sessions open there end at their next beat (five minutes at most) and are wiped.
4. **Only save nothing there:** leave **Offer Guest here** on and take **Keep Guest here** off. Boxes that exist stay locked and go after the days
   without use.
5. **On again:** tick **Offer Guest here**, or remove the row.

### 2. Free time, restricted hours and short sessions

1. **Guest without a time limit outside office hours:** add one row for the company, or for one site,
   chosen from the list (a site must first be in **Devices** or **Sites**). Tick **Limit Guest
   to free time**, set the **Office hours** and the days under **Open all day on**. **Also on company holidays** uses the
   company's holiday list in ERPNext: enter next year's list before the old one ends. The page says when a list is missing
   or has ended; until then holidays count as ordinary days. A site with a row of its own follows only that; its row with
   the limit off means open all day there.
2. Other hours: table **Restricted hours**: one row per window: **Applies to** Company or Site, the name, the days (empty: every
   day), **From** and **To** (the thin client's own local time; To before From runs overnight, for example 22:00 to
   06:00). Several rows for the same company or site are allowed. A site with its own rows follows only those; other
   sites follow their company's rows.
3. **Short sessions** (on by default): their length (`short_minutes`, 1 to 30, default 5), how many a person may have a
   day (`short_per_day`, 1 to 20, default 3) and the least time between them (`short_gap_minutes`, 0 to 240, default
   30). Turn **Short sessions during office hours** off to offer nothing during those hours; it counts for both
   kinds of rows.
4. Save. A refusal names what to correct (`tc_bad_time`, `tc_bad_days`, `tc_bad_level`, `tc_duplicate_site`, `tc_setting_out_of_range`).
5. Check on one thin client of the site, inside the hours: without short sessions it shows only Work; with them,
   Guest opens, and its red End reads "End (1 min)" one minute before its end.
6. Normal sessions open when restricted hours begin get the five-minute warning and end at their start; hours added
   while a session runs give it five minutes from the next beat.

### 3. Taking the role from a person (or giving it back)

1. The person's **User**, **Roles**: untick **Personal profile on thin clients**. Save.
2. Their next try is refused ("Guest is not open to you. Ask your administrator."); a session they have open ends at its next beat.
3. **Giving it back:** tick the role again. A migrate never gives it back by itself: it is given to existing users
   only once, at the first migrate after the feature is installed.

### 4. A misuse report

1. **Write down the report** (who reported, what, which thin client, when) in the private records' incident list,
   not in a chat.
2. **Find the session:** `/thin-client-sessions`, latest sessions (filter by person if known), or by the thin client
   and the time. It shows the person, the thin client, the site, the start, the end and how it ended. **There is
   nothing more to find:** no sites, no pages, no downloads. Do not ask the operator to look at the thin client: its
   personal session is wiped or locked with the person's own passkey; nobody else can open it, an administrator neither.
3. **If the report is urgent** (ongoing, or a legal risk): take the person's role away (step 3) at once; their open
   session ends within five minutes. Tell the owner.
4. **Bring the facts to the owner:** the report and the session rows. The owner decides what follows (a talk, a
   block for a time, Guest off for the site, a complaint to the provider's abuse desk). Record the decision with the
   report.
5. **Tell the person** what was decided, by the owner's chosen channel.
6. **A pattern** (the same kind of report from several people): the owner may turn Guest off for the site, or ask
   the operator to add a category or a list to the block list (a pull request moving `blocklist-lock.json`, with an
   image update).

### 5. What Guest keeps

1. **Space and days:** **Space per person on a stick (MB)**, **Space per person on a hard disk (MB)** and **Delete after no use for (days)** in Thin
   Client Profile Settings.
2. **Somebody leaves:** set their staff record to Left, as always. Their boxes go by themselves. Switching the account off, or a leaving date alone,
   closes them and deletes nothing.
3. **A thin client without a TPM** that was approved before this came keeps nothing until it is approved again once.
4. **A new phone:** the person's old box does not open with the new passkey and is not deleted. What happens then is not decided yet.

## Checks

- Once a month: the Devices table matches the thin clients on the Devices page; the log readers are still the right
  roles; the people without the role are still the ones the owner named; `retention_days` still matches the owner's
  choice.
- After each change: one thin client of the site shows (or hides) Guest as expected.

## Record

- Each change is in Frappe's version history of Thin Client Profile Settings (who, what, when).
- Switching a site off, restricted hours, taking the role from a person, and every misuse report with its decision: the private records (owner's
  decisions, incidents), with no more detail about the person than the report needs.

## When it goes wrong

- **Guest not shown:** the site is off in **Sites**; restricted hours are on and short sessions are off; the thin
  client is not in Devices with the right site; the thin client cannot reach the ERP (it shows Work only until it
  can). Check the thin client's name on the Devices page.
- **The person sees "not open to you":** they do not have the role. **"Guest is closed at this hour.":** restricted hours
  without short sessions. **The day's short sessions are used, or "can start at":** the daily number or the gap.
- **A session stays "open" on the admin page:** the thin client lost power or its network; the hourly job closes it
  as `unknown` 30 minutes after its last beat, and the thin client sends its own end when it comes back.
- **A site that should be blocked opens in Guest:** the block list is public and never complete. Note the address
  in the private records; the operator decides with the owner whether to add a list at the next image.
