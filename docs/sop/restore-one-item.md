# Restoring one file, record or mailbox (F6)

**Status:** in use; who approves decided by the owner on 1 December 2026 · **Owner of this SOP:**
operator · **Last reviewed:** 1 December 2026

The rules are in the guide [backups and recovery](../guides/operations-backups-and-recovery.md).

## Purpose

People sometimes lose one thing: a file, a document in the business system, or mail. Most of it can be brought back
inside the application itself; the backups are the last resort. A restore must never overwrite other people's newer
work, and must not hand someone data they may not see.

## Who

- **The person,** or their manager, asks.
- **Admin:** first tries the application's own way back.
- **Operator:** restores from the backup.

## When

On request.

## Steps

1. **Try the application first:**
   - Drive keeps versions and a trash; a file that will not open is never deleted (see the
     [office editor guide](../guides/office-editor.md): its file safety watch and `unstick`);
   - the business system keeps a document's versions and deleted documents for a time;
   - mail keeps deleted messages in Trash, and the mail archive holds every message (read only by the archive reader,
     on a business or legal request).
2. **From the backup,** only when step 1 cannot help:
   - restore the night's snapshot **on the test host or a throwaway machine**, never onto production directly;
   - a file: take it from the restored paths;
   - a record: import the dump into a throwaway database and copy the one record;
   - mail: take the messages from the restored mail data.
3. Give the item back through the application (upload the file, re-create the record, import the messages), as the
   person who asked, so the application's own permissions and history apply.
4. Wipe the throwaway copy.

## Who approves a restore for someone else

When the item is not the asker's own (owner, 1 December 2026):
- **work files:** the person's manager approves;
- **HR records:** HR approves;
- **mail:** the owner approves.

Nobody approves a restore they asked for themselves.

## Checks

- The person who asked may see the item (it was theirs, or it was approved as above).
- Nothing on production was overwritten.

## Record

Who asked, what was restored, from which snapshot, and who approved it, in the private operations repository.

## When it goes wrong

- **The item is not in any snapshot** (created and lost within the same day): say so; nothing more can be done.

## Private companion

Hosts and profiles are in the private operations repository.

