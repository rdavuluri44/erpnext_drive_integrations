# The archive for old files (P397)

**State:** built and tested on generated files; not yet on the test site; nothing released. Every kind of file is off. Files
that came in through a file request can be archived once their module offers its side of it; mail and Drive cannot (see
"The trials").

**What it is for:** the main server gets space back. In total nothing is saved: every archived file is kept twice, in two
other places.

## 1. Workflow

1. **Day one.** Whoever runs the server prepares two stores in two places and a key, and runs the set-up
   ([SOP](../sop/file-archive.md)). An administrator then switches a kind on in File Archive Settings.
2. **Every night,** in the quiet hours, files older than three years are copied to both stores. Both copies are read back and
   compared with the original. Only then does the original go. Its entry stays where it was and says "In the archive".
3. **A person needs the file.** They ask for it at its entry. They read that it will be here within 24 hours, and are told in
   the Desk's fixed place when it is. Others who ask meanwhile are told too.
4. **It is brought back** in the next quiet hours, or earlier when 20 of the 24 hours are over. It stays 30 days, and then goes
   to the archive again. A kind whose files may change: a changed file is copied anew, and the earlier copies go when the new
   ones are safe. A kind whose files never change (what came in through a file request): other bytes are damage; the file is
   made whole from the copies and the administrators are told.
5. **More than 24 hours:** the person and the administrators are told, and it is still tried.
6. **Neither copy is right:** the person and the administrators are told that it could not be brought back.
7. **The end.** When the kind's own rule deletes a file, both copies are deleted in the next quiet hours.
8. **Switching a kind off** stops new moves. What is in the archive can still be asked for, is checked, and is deleted when due.

## 2. Logic

| Rule | Why |
|:--|:--|
| An original goes only when two copies in two places have just been read back and are the same, byte for byte | nothing may be lost, whatever step is cut off (owner, 26 December 2026: two stores, copy, read back, compare, then remove) |
| A copy that was proven right goes only when a newer version has left safely, or the file's own rule deletes it | the original here may be the broken one |
| The two stores may not be one place: not one disk or share, not one machine that serves both (as shares, as buckets, or one of each, also under another name or by its address), not this server's own disk at the set-up | one broken machine must not take both |
| Each store carries a mark with an id, written at the set-up; a store without it is not used | a share that is not mounted is an empty folder on this server |
| Bytes that are here are never replaced by a copy, unless the file's record says that they are damaged | they may be newer |
| "Here" or "In the archive" is asked of the file itself, not taken from the archive's list | a file may have disappeared, or a move may have been cut off |
| Copies no entry names are never deleted by the archive; they can be found and given back to their files (`found.py`) | the database may have been put back to an earlier day |
| An error in one part of a step is told, and the other parts still get their turn | one broken kind must not stop the way back |
| A changed or used file is never removed: the kind removes only the exact bytes the copies hold | somebody may work on it between two steps |
| The way back checks the whole copy first; if one store's copy is wrong, the other's is used and the wrong one is made anew | half a file is never put in its place |
| Both copies are read again every 180 days | copies lie for years |
| Only who may open the file may ask for it; the kind's own rule decides at every call | the archive opens no new door |
| Copies are sealed (AES-256-GCM, a key for each copy) before they leave the server | they lie for years on other machines; who gets a disk there must not read our files or change one unseen |
| Copies have random names; no name of a file is ever part of a path or an address | a name may hold anything |
| One engine at a time, in steps of about eight minutes, with a limit for each second and each night | the server stays quick; a step that is cut off is taken up again |
| What a person asked for is not held back by the night's limit | 24 hours are promised |
| Every kind is off until its trial has passed | owner, 26 December 2026 |

**Losing the key is losing every archived file.** It is in the deployment profile and in the password manager, never beside
a copy and never in the repository.

## 3. The trials

### Mail: not possible in a safe way (Stalwart 1.3.2)

*How it was looked at:* the source of the version we run, and generated mails without a server
(`integrations/file-archive/mail_trial.py`). Not tried on a running mail server.

- **How a mail is kept:** as one whole, named by the fingerprint of its content; the text a person reads is cut out of that
  whole at every reading. A stored mail cannot be changed, only its folders and marks can.
- **So taking an attachment out means** a new mail in place of the old one, with a new id: mail programs load it anew, and
  links to the old one end.
- **What is lost:** the sender's signature on the mail (DKIM) no longer fits, a signed mail (S/MIME) no longer verifies, and the
  mail is no longer what was received. The attachment's words leave the search. Filler of the same length keeps the positions,
  and then opens as a file with other bytes, which is worse.
- **What it would bring:** little. Space comes back only when every copy of the mail is replaced, the one in the
  journal archive included, and nobody may delete from that.
- **Keeping the untouched mail whole in the archive** works (it comes back byte for byte and its signatures hold), but the mail
  in the mailbox would still be a changed one.
- **Finding:** off (`no_safe_way`). To look at again when the mail server can keep old mails in a second, slower place itself.
  Its use of several mail stores at once belongs to the paid edition.

### Drive, and with it chat files: not possible in a safe way (ownCloud Infinite Scale 9.0.0-rc.3)

*How it was looked at:* the real program of the version we run, on 127.0.0.1 with generated files, on GitHub's runner
(`integrations/file-archive/drive_trial.py`); the bytes of files were taken away and put back. The sync client's behaviour is
read in its source (7.2.0), not tried.

- **What works:** Drive keeps the entry apart from the bytes. With the bytes away, the name, size, date, version mark, shares and
  list of versions are unchanged; the file can be renamed, moved, shared, given a new version, set back and deleted. When
  the bytes come back, every version opens again and is the same.
- **What breaks while they are away:** opening the file, an old version or a link to it answers "server error" (500), and so does
  downloading the **whole folder** it lies in and copying it. Nothing says "in the archive".
- **Sync clients:** a computer that has the file already is not disturbed. One that has not (a new computer, or a file kept online
  only) gets the error, marks the file as failed and tries again, at growing distances up to a day, for every archived file.
- **Also:** Drive's own check of its storage calls every such file's bytes missing, so a real loss would no longer be seen. The
  bytes would have to be moved behind Drive's back, on its own disk.
- **Finding:** off (`no_safe_way`). It becomes possible when Drive can answer "not here now" for a file, or can keep old
  files in a second place itself.

## 4. Code

| What | Where |
|:--|:--|
| The steps, their order, what is taken up after a cut | `erpnext_drive_integrations/file_archive/engine.py` |
| Settings, ranges, states, times | `rules.py` |
| Stores, their marks, one place or two | `stores.py` |
| Encryption | `sealing.py` |
| Records, states changed one by one and committed at once | `ledger.py`; nobody else may write them (`guards.py`) |
| The jobs (every ten minutes), alerts, set-up, `forget`, `is_out` | `service.py` |
| Calls | `api.py` |
| Copies without an entry, after the database was put back | `found.py` |
| What a kind of file must offer | `kinds/__init__.py`; file requests: `kinds/links.py` |

**Calls** (`erpnext_drive_integrations.file_archive.api.`…, signed in):

| Call | Answer |
|:--|:--|
| `ask(kind, id)` | `{ok, state}`: `asked`, `coming` (somebody asked already), `here` |
| `state(kind, ids)` | `{ok, files: {id: {state, until, open}}}`: `here`, `archived`, `coming`; at most 100 files; files the person may not open are left out |
| `news()` | what the fixed place tells this person: `[{id, event, kind, file, name, until, open}]`; `event`: `arrived`, `late`, `failed` |
| `seen(id)` | the person has read it |
| `entries(start)` | administrators: 50 at a time; for a private file no name, only the person and the date |

`open` is the path on our own host where this person opens the file (a file that came in through a file request:
`/received-file?id=…`, with an id that works for this person only), or empty when it is not here or its kind has none.

**Refusals:** `not_available` (this kind has no archive), `not_found` (no such file, or not theirs to open: one answer for
both), `too_many`, `not_allowed`.

**Settings** (File Archive Settings, administrators):

| Setting | Default | Range |
|:--|:--|:--|
| `archive_links`, `archive_mail`, `archive_drive` | off | on is refused while something is missing |
| `archive_after_days` | 1095 | 365 to 3650 |
| `archive_back_days` | 30 | 1 to 365 |
| `archive_quiet_from`, `archive_quiet_to` | 22:00, 06:00 | at least one hour |
| `archive_night_gb` | 20 | 1 to 500 |
| `archive_speed_mb` | 20 | 1 to 200 |
| `archive_asks_per_day` | 50 | 1 to 500 |
| `archive_check_days` | 180 | 30 to 730 |

Fixed in the code: 24 hours are promised; from 20 hours on it is brought back outside the quiet hours too; a file above 5 GB stays
where it is.

**Codes** in the list of archived files, in the log and at the switches:

| Code | What it means |
|:--|:--|
| `no_profile`, `stores_wrong`, `keys_wrong` | the deployment profile has no stores or key, or a wrong one |
| `stores_not_set_up` | the set-up has not been run |
| `module_missing` | the module of this kind does not offer its side yet |
| `no_safe_way` | see "The trials" |
| `store_missing` | a store does not answer, or is not the one that was set up |
| `same_place` | both stores are one place |
| `store_full`, `store_error` | the store has no room, or refused |
| `no_room_here` | the server's own disk has no room for a copy on its way |
| `copy_wrong` | a copy was not the same when it was read back; the original stays |
| `in_use` | changed or in use; tried again the next night |
| `damaged_here` | the file here is not the one its record names; no copy is touched, and it is made whole when a copy is right |
| `gone_here` | the file had disappeared here; the copies are right, and it is "In the archive" again |
| `key_missing` | a copy was sealed with a key the deployment profile does not hold |
| `copy_mended`, `one_copy_only` | one copy was wrong and was made anew, or could not be yet |
| `both_copies_wrong` | neither copy is right |
| `put_back_wrong` | the file was not the same after it was put back; the copies stay |
| `original_missing` | the file has its record, but no bytes here and no right copy the archive knows of |
| `not_deleted` | a copy could not be deleted yet |
| `failed_…` | anything else, with the kind of error |

## 5. Setup checklist

- [ ] Two stores in two places, neither on this server, neither the place of the other; each keeps deleted copies for a while
      (versions or snapshots) in a way this server cannot switch off.
- [ ] The key is made, in the deployment profile **and** in the password manager.
- [ ] The set-up answered `ok`, and the switch of the kind can be put on.
- [ ] The test site has stores and a key of its own.
- [ ] The first night was looked at: files "In the archive", no alert; one of them was asked for and opened.

## 6. Open

- Texts that nobody has agreed yet are codes: why a switch is refused, one good copy left, too many files asked for, a
  damaged file (`damaged_here`), copies that could not be deleted (`not_deleted`).
- One machine with several addresses, or two virtual machines on one computer, look like two places; the SOP asks.
- After a deletion at the end of the keeping time, a bucket with versions or a NAS with snapshots holds the sealed copy
  until its own time is over.
- Who takes over the ERP server holds the key and may delete in both stores. Only versions or snapshots that the server cannot
  remove protect against that.

AI-assisted by Claude Code.
