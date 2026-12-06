# Preparing a spreadsheet before uploading it: clear the filters

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 3 December 2026 (P61)

> **Needed only on an editor without the correction of register OFFICE-8.** Once the correction runs on a server,
> nothing has to be cleared there.

## Purpose

A spreadsheet that arrives with a **date filter** switched on cannot be saved once a sheet view is made on that sheet,
and this system makes a private view for every person by itself. The editor then shows errors and the changes are not
saved. Until the editor is fixed, filters are cleared before a file goes in.

## Who

- **Everyone** who uploads a spreadsheet, or imports one into Drive.
- **Admin:** helps with a file that already fails.

## When

Before every upload of a spreadsheet, and when someone has filtered a date column in the shared Default view.

## Steps

1. Open the file in the program it comes from (for example desktop Excel).
2. On **every sheet and every table**, clear the filter (Excel: Data, Clear).
3. Check that no rows are still hidden by a filter (row numbers run without gaps).
4. Save, then upload. The filter arrows may stay; only an **active** filter matters.
5. In the editor, filter dates **in your own view** ("Private - <name>"). If you filtered a date column while the
   notice says you are in the shared Default view, clear that filter before you close the file.

## Checks

- The file opens, a change is saved (Drive shows a new version within about 3 minutes), and it opens again.

## Record

Nothing, unless a file fails; then follow [a file will not open](file-will-not-open.md).

## When it goes wrong

- **The editor reports an error or does not save:** stop editing. Do not delete the file. Follow
  [a file will not open](file-will-not-open.md). If the file still has its filters, upload a cleared copy under a new
  name only after the admin has kept the failing one.

## Decisions behind this SOP

- 3 December 2026 (owner, P61): "we make it a practise to remove filters before uploading", and watch whether that is
  still needed after an editor update.

## What was measured (3 December 2026, ONLYOFFICE Docs 10.0.0 build 169, test host)

| File | New sheet view | Saved |
|---|---|---|
| date filter (table or sheet filter) | yes | **no** |
| date filter | no, edits only | yes |
| number filter, value filter on text, or no filter | yes | yes |
| date filter made in the editor's shared view, then a new view | yes | **no** |
| date filter made inside a view, then another new view | yes | yes |

Step 5 comes from the last two rows. Other kinds of filter (colour, "above average" and the like) were not measured,
which is why step 2 clears all of them.
