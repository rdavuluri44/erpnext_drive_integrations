# Personal on thin clients: a site off or on, restricted hours, taking the role from a person, and a misuse report

**Status:** applies once P236 is on production · **Owner of this SOP:** admin · **Last reviewed:** 13 December 2026

## Purpose

A thin client may offer a **Personal** profile next to Work (guide `docs/guides/thin-client-personal.md`): a full,
sealed Chromium kept in memory and wiped at the end. Everyone may use it by default (the role "Personal profile on thin
clients"), at every site, at every hour. Keeping it from a site, an hour or a person relies on a person, as does a
misuse report. A misuse report needs care: the log says who used Personal and when, never what they did there, and
this SOP must not be used to look for more.

## Who

- **Owner:** decides which sites and hours, who is kept out, and what happens after a misuse report.
- **Admin (System Manager):** switches sites, sets restricted hours and short sessions, takes the role away or gives it
  back, sets the extension lists, names the log readers.
- **Log readers** (roles the admin names): read who used Personal and for how long.

## When

- A site has a weak connection, or the owner decides a site should not offer Personal.
- The owner decides on hours when Personal is not offered, or on short sessions during them.
- The owner decides a person may not use Personal.
- Someone reports misuse of Personal (a complaint, a warning from the internet provider, a person seen using it
  wrongly).

## Steps

### 1. Switching a site off (or on again)

1. **Thin Client Profile Settings**, table **Devices**: every thin client of the site has its site (and company if
   there are several). A thin client not listed has no site and is never switched off by a site row.
2. Table **Sites**: add the site with **Offer Personal here** off. Save. A refusal names what to correct
   (`tc_bad_site`, `tc_duplicate_site`).
3. Within a minute the site's thin clients show only Work (the start screen goes straight to the Desk). Personal
   sessions open there end at their next beat (five minutes at most) and are wiped.
4. **On again:** tick **Offer Personal here**, or remove the row.

### 2. Restricted hours and short sessions

1. Table **Restricted hours**: one row per window: **Applies to** Company or Site, the name, the days (empty: every
   day), **From** and **To** (the thin client's own local time; To before From runs overnight, for example 22:00 to
   06:00). Several rows for the same company or site are allowed. A site with its own rows follows only those; other
   sites follow their company's rows.
2. **Short sessions** (on by default): their length (`short_minutes`, 1 to 30, default 5), how many a person may have a
   day (`short_per_day`, 1 to 20, default 3) and the least time between them (`short_gap_minutes`, 0 to 240, default
   30). Turn **Allow short personal sessions during restricted hours** off to offer nothing during those hours.
3. Save. A refusal names what to correct (`tc_bad_time`, `tc_bad_days`, `tc_bad_level`, `tc_setting_out_of_range`).
4. Check on one thin client of the site, inside the hours: without short sessions it shows only Work; with them,
   Guest (Personal) opens, and its red End reads "End (1 min)" one minute before its end.
5. Normal sessions open when restricted hours begin get the five-minute warning and end at their start; hours added
   while a session runs give it five minutes from the next beat.

### 3. Taking the role from a person (or giving it back)

1. The person's **User**, **Roles**: untick **Personal profile on thin clients**. Save.
2. Their next try is refused ("Personal is not open to you"); a session they have open ends at its next beat.
3. **Giving it back:** tick the role again. A migrate never gives it back by itself: it is given to existing users
   only once, at the first migrate after the feature is installed.

### 4. A misuse report

1. **Write down the report** (who reported, what, which thin client, when) in the private records' incident list,
   not in a chat.
2. **Find the session:** `/thin-client-sessions`, latest sessions (filter by person if known), or by the thin client
   and the time. It shows the person, the thin client, the site, the start, the end and how it ended. **There is
   nothing more to find:** no sites, no pages, no downloads. Do not ask the operator to look at the thin client: its
   personal session is already wiped.
3. **If the report is urgent** (ongoing, or a legal risk): take the person's role away (step 3) at once; their open
   session ends within five minutes. Tell the owner.
4. **Bring the facts to the owner:** the report and the session rows. The owner decides what follows (a talk, a
   block for a time, Personal off for the site, a complaint to the provider's abuse desk). Record the decision with the
   report.
5. **Tell the person** what was decided, by the owner's chosen channel.
6. **A pattern** (the same kind of report from several people): the owner may turn Personal off for the site, or ask
   the operator to add a category or a list to the block list (a pull request moving `blocklist-lock.json`, with an
   image update).

## Checks

- Once a month: the Devices table matches the thin clients on the Devices page; the log readers are still the right
  roles; the people without the role are still the ones the owner named; `retention_days` still matches the owner's
  choice.
- After each change: one thin client of the site shows (or hides) Personal as expected.

## Record

- Each change is in Frappe's version history of Thin Client Profile Settings (who, what, when).
- Switching a site off, restricted hours, taking the role from a person, and every misuse report with its decision: the private records (owner's
  decisions, incidents), with no more detail about the person than the report needs.

## When it goes wrong

- **Personal not shown:** the site is off in **Sites**; restricted hours are on and short sessions are off; the thin
  client is not in Devices with the right site; the thin client cannot reach the ERP (it shows Work only until it
  can). Check the thin client's name on the Devices page.
- **The person sees "not open to you":** they do not have the role. **"Not open at this hour":** restricted hours
  without short sessions. **The day's short sessions are used, or "can start at":** the daily number or the gap.
- **A session stays "open" on the admin page:** the thin client lost power or its network; the hourly job closes it
  as `unknown` 30 minutes after its last beat, and the thin client sends its own end when it comes back.
- **A site that should be blocked opens in Personal:** the block list is public and never complete. Note the address
  in the private records; the operator decides with the owner whether to add a list at the next image.
