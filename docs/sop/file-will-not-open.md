# A file will not open in the editor: never delete it

**Status:** in use · **Owner of this SOP:** admin · **Last reviewed:** 1 December 2026 (P162)

## Purpose

A file that will not open, or opens as a blank grid, is almost never lost: its edits are in Drive's versions or parked
in the editor. Deleting it, or uploading a copy, is what loses work: the version history and links go, and the work
splits in two. The owner decided that no edit is lost or deleted and that a failed save is seen within minutes
(21 November 2026, P61).

## Who

- **Everyone:** stops, does not delete or re-upload, and tells the admin.
- **Admin (with server access, or the operator):** recovers the file.
- **The file's owner:** decides which version to keep when two differ.

## When

A file will not open, shows a blank grid, or the editor says a save failed; or the admin inbox shows an
`editor-safety` alarm.

## Steps

### For everyone

1. **Do not delete the file and do not upload a copy.**
2. Close the editor. Tell the admin the file name and the time it happened.

### For the admin

1. Read `/var/lib/cloud-editor-safety/status.json` on the editor's host (or run `tools/editor_safety.py watch`):
   `documents` names the documents with failed saves; the editor log around that time names the file.
2. `tools/editor_safety.py unstick KEY`: forces a save and rescues parked edits. Read what it says.
3. Still not opening: `tools/editor_safety.py unstick KEY --yes` closes it for everyone (warn the people who have it
   open first), then open it again from Drive.
4. Still a blank grid: download the latest version from Drive; `sheetview_sanitize.py FILE.xlsx` shows whether it
   holds unreadable sheet views; if so, `sheetview_sanitize.py FILE.xlsx FIXED.xlsx` and upload `FIXED.xlsx` under
   the same name, so it becomes a new version. A bad save can also be undone by restoring an earlier version from
   Drive's version list.
5. The error window comes at once, at every opening: open the file a second time in the same browser tab. It starts in Default; then View, Sheet View, View
   manager, delete the person's own view "Private - ...". The alarm "the editor runs without our correction" names the correction that is missing: tell the
   operator (register OFFICE-8 to OFFICE-23).
6. A table's headings stand among the records, or one record is missing after a sort (files sorted before the correction OFFICE-20): find the last version in Drive from before
   the sort, and copy the missing record from it, or restore that version. The editor does not repair such a file.
7. Edits rescued into the recovery folder are complete copies. Compare one with Drive's version and decide with the
   file's owner what to keep. Nothing is ever deleted from the recovery folder by this procedure.

## Checks

- The file opens in the editor, with the latest edits the owner expects.
- No copy of the file was uploaded beside it.

## Record

The file, the time, the steps taken and what was kept: an event receipt ([event receipts](event-receipts.md)).

## When it goes wrong

- **Several files at once:** suspect the editor or Drive, not the files; see
  [editor after a Drive restart](editor-bridge-after-drive-restart.md).
- **The disk is full** (the watch alarms at 80 percent): free space by the backup rules, never by deleting the
  editor's cache or parked documents.

## Decisions behind this SOP

- 21 November 2026 (owner, P61): a failed save is seen within minutes, no edit is lost or deleted; parked documents
  are rescued, never removed by a tool.
- 23 November 2026 (owner, P61): private sheet views isolate filters; an unreadable view is repaired, not the file
  deleted.

## Private companion

The editor host and the recovery folder's place in the backup are in the private operations repository.
