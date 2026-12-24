# Looking up a LocalSend transfer: who sent whom which file

**Status:** draft, applies when built (P329) · **Owner of this SOP:** admin · **Last reviewed:** 20 December 2026

## Purpose

The ERP keeps a record of every file sent or received with LocalSend on our thin clients (owner, 20 December 2026:
"LS: server need to keep a track of who sent whom and what"; "only admin"). Finding the right record and passing the
facts on is done by a person when someone asks (a lost file, a complaint, a file sent to the wrong person, a virus
found). The record holds no copy of the file.

## Who

- **Admin (System Manager):** the only role that can open the record.
- **Owner:** decides what follows a complaint or a misuse.

## When

- Someone asks where a file went, or who sent them one.
- A virus was found in a received file, or a file went to someone outside the company.
- The owner asks for the transfers of a person or a thin client.

## Steps

1. **Write down the request** (who asked, what, roughly when) in the private records' incident list when it is a
   complaint or a misuse report.
2. In the Desk's menu, **LocalSend transfers** (or `/app/localsend-transfer`). Filter by **Person**, **Thin client**,
   **File**, **Result** or the time; the search box finds a file name, a full name or a LocalSend name.
3. Read **From**, **To**, the **File** (name, size, SHA-256 fingerprint), the **Result** and, for a received file,
   **Saved in Drive** (the receiver's Personal → Downloads). `✓` marks one of ours (a colleague on one of our thin
   clients); `?` a device we do not know, with its network address.
4. **Same file?** Compare the SHA-256 fingerprint with the file the person has (`sha256sum <file>` on a computer, or the
   other record of the same transfer: a transfer between two of our thin clients is two records).
5. **A transfer to an unknown device (`?`)**: the record shows only its LocalSend name and network address; the private
   network's or office network's own records say which device that was (see the private companion).
6. **Bring the facts to the owner** (the request and the records, by export if needed). Nothing in the record is
   changed or deleted by hand: it is read only, and the daily job deletes records older than the retention.

## Checks

- The person and thin client in the record match what was asked about; the time is the thin client's clock.
- A transfer you expected but cannot find: the thin client may not have reported it yet (it keeps reports while the
  ERP cannot be reached and sends them later), or it was between two devices that are not ours (not seen).

## Record

- Complaints and misuse reports with the owner's decision: the private records' incident list.
- The retention (`localsend_retention_days` in **Thin Client Profile Settings**, 365 days by default, 30 to 3650) is
  changed only on the owner's decision; Frappe's version history records who changed it.

## When it goes wrong

- No **LocalSend transfers** in the menu: the account is not System Manager.
- No records at all from a thin client: its image is older than P329, or it cannot reach the ERP; see
  [Looking inside a thin client](thin-client-look-inside.md).

## Private companion

The office network's address ranges and how to find a device by its address.
