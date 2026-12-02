# Drive: P items

> **Generated file: do not edit by hand.** Published from the maintainers' private list on 2 December 2026
> with every line kept; only identifying names, addresses, paths and links to private records are
> replaced by placeholders (see the [P list index](../p-list.md) for the rules).

# Drive: P items

oCIS Drive: web, desktop and phone clients, spaces, calendar and contact sync.

Part of the P list: back to the [index and priority order](../p-list.md). Items are numbered across the whole project; a new item goes into the list of the app it belongs to (or `general`), and `python3 tools/p_index.py` refreshes the index.

### P10 — Desktop/iPhone Drive and calendar/contact clients

**App:** drive · **Also touches:** mail · **State:** open

**Status:** native ownCloud desktop synchronization is available and Drive web/Desktop/iOS SSO clients are configured and display Drive; actual device/folder-sync completion is not established after the hostname changes. A new custom desktop-sync implementation is not pending.

- Verify ownCloud iPhone sign-in, callback and file access using https://drive.example.com/.
- Choose the Desktop local sync folder and verify actual upload/download synchronization; preserve existing local files.
- Check required desktop platforms, shared folders/Spaces, offline conflicts, rename/delete propagation, interrupted transfers and token revocation. Server revocation does not erase local downloaded copies. See [desktop reconciliation](../roadmap.md#4-native-drive-desktop-synchronization).
- Verify native CalDAV/CardDAV discovery, authentication and synchronization on the intended devices. Earlier server protocol round trips passed, but device acceptance remains due.

### P115 — Drive inside the Desk: header band removed, Spaces first, one look for folders

**App:** drive · **Also touches:** portal · **State:** in progress

**Status:** built on a branch and on the test site, all five points (same pull request and receipt as P111), 28 November 2026; **not on production**. Earlier status: recorded 28 November 2026 (owner, with three screenshots of the test site); **nothing built**. Not
ranked yet.

**What the owner asked for**
1. The blue header band goes; the Desk's top bar (P111) takes that place. Its search and bell are replaced by the
   universal ones, its account button by the Desk's user button.
2. **Preferences** moves from the account button to the left pane, beneath Deleted files.
3. The **"open side bar"** button moves down, to the left of the view buttons.
4. Drive **opens straight into Spaces**, not Personal.
5. A space's **top level looks like a folder inside a space**: the path line with the three dots beside the current
   name, without the large tile.

**To settle in the design:** the large tile carries the space's picture and description; without it they are not
shown (the three-dots menu with members, rename and the rest stays beside the name). The version line at the
bottom left stays; the same versions appear in About. (oCIS 9.0 removes the web version from the left pane and
the About page shows the backend version only: P126, change-remove-web-version-from-ui.)

**Records:** register entries for each overlay or setting on Drive's screens, in the same pull request (see P111).

### P126 — Drive: upgrade ownCloud Infinite Scale from 8.2 to 9.0, keeping our registration workarounds

**App:** drive · **Also touches:** editor, dms, mobile · **State:** in progress

**Status:**
- Decided by the owner on 30 November 2026 ("B": stay on oCIS and plan the 9.0 upgrade, keeping our registration
  workarounds).
- Then: "cant we build 9 now?" and "ok 9 rc3". So the plan is to build against 9.0.0-rc.3 now, run it on the test
  site, and move to the final 9.0.0 (due 4 December) before production. 8.2.4 is skipped (P127).
- **Built:** public draft #192 (`p126/ocis-9`). The rc.3 image is pinned by digest. Checked from the source:
  every setting we use is unchanged; the web page parts, embed messages and token key our scripts use are still
  there; the theme assets and the configuration structure are unchanged; no storage migration is needed. The
  three security fixes are in rc.3.
- **rc.3 lacks two dependency updates** (crewjam/saml, gobwas/ws) that are on stable-9.0 for 9.0.0, so rc.3 is
  for the test site only.
- **On the test site since 30 November, 12:09 IST**, at the owner's choice, inside system32-7c's waiting batch:
  - combination `test/desk-top-bar` at `72b240b` (system32-7c's `5ad7bf3` plus #192's commit);
  - Drive and its bridge on 9.0.0-rc.3; receipt `p126-test-drive-ocis-9-rc3-72b240b`.
- **Passed:**
  - Drive healthy, with no errors in its log.
  - The P80 editor check. A restart of oCIS alone still loses the editor registration (the bug is not fixed in
    9.0), and `editor-restart` repairs it.
  - The photo store's calls (spaces, listing, photos and 256 px previews), with a temporary token.
  - Tags and file IDs.
  - In a headless browser as the made-up account: Drive inside the Desk with the batch's script, then a new
    document opened, edited and saved in ONLYOFFICE, with a version recorded.
- **Found, existing before 9.0:** the test ERP's saved Drive tokens are refused: the photo store's
  since 29 November 19:55 and the document worker's since 27 November 19:20, both on 8.2.3. **Renewed on
  30 November (owner "go")**: new 30-day tokens for both. The photo store lists its spaces again; the worker is
  healthy and a Paperless round trip passed. Receipt `p126-test-drive-tokens-renewed-20261130`. The cause is not
  known; watch both after the next Drive restart.
- **Later the same day (owner "ya go"), passed:**
  - the test-copy scrubber on a copy of the 9.0 data, which a throwaway 9.0 Drive then opened;
  - a Drive backup into the trial store, restored with 4,082 of 4,082 stored files, and opened by a throwaway
    9.0 Drive;
  - the document worker's Drive-side writes (tags, folder, shortcut).
- **Mail "Files" picker:** 9.0's embed message is the same as 8.2.3's, but the picker does not work end to end,
  for two reasons that are not from 9.0:
  1. the batch's proxy rule redirects the picker's Drive window into the Desk. system32-7c will exempt embed
     mode on #166 when the owner lets new work start;
  2. `mail-picker.js` (DRIVE-2) loses its one-time code to a timing gap in Drive's start-up. **Fixed on
     30 November (owner "go"), public #208:** the bridge also reads the code from the window name
     (`office-file-picker-<nonce>`), which survives Drive's three sign-in reloads. On the test Drive (file put in
     by hand), Mail received the whole file in 4 of 5 runs; the old script, as a control, received nothing.
     Receipt `p126-test-drive-mail-picker-window-name-8a162d0`. **Merged at `9db1f2c` (30 November, owner "go"); merged, not
     deployed:** it reaches production with the next Drive release (the P126 batch). (This morning's check had used the repository's
     parameter name, not the test site's; the control with the right name confirmed the defect anyway.)
  Point 1 was fixed on #166 (merged): Drive's embed mode is no longer sent into the Desk.
- **Not checked:**
  - the desktop client: installing it on the laptop was blocked by the session's permission check;
  - the iPhone client: it needs the owner's phone;
- **Remaining:** on 4 December, steps 1 and 3 again with the final 9.0.0, then production with the batch.
- Also in 9.0, for the upgrade: ownCloud added a command to remove trash-bin access from existing space viewers
  (stable-9.0 #13591, after rc.3). Look at whether we run it.

**Why:**
- 8.2 is likely to lose patches soon after 9.0 ships. ownCloud says it focuses on the latest release.
- 9.0 carries three security fixes that no 8.2 release has (P127).
- Stalwart's file storage and the OpenCloud fork were considered and set aside (decision log, 30 November 2026).

**Correction:** on 30 November the agent read the owner's "go" as the trial of OpenCloud and ran part of one on
the test VM. It was removed the same day. Its findings are in the decision log, and its stack is on the
unmerged public branch `p126/opencloud-trial`.

**Plan (agreed with the owner on 30 November 2026):**
1. **When 9.0.0 is out:**
   - Read its release notes and the upgrade notes from 8.2.
   - Check advisories (GitHub, OSV, owncloud/security-advisories), and confirm in the code that OCISDEV-1383,
     #12572 and #12573 are in it.
   - Pin the image by version and digest.
   - Wait for the first patch release if 9.0.0 has open upgrade bugs.
2. **Our settings against 9.0's breaking changes.** Checked 30 November; none apply to us:
   - the `owncloudsql` and `posixfs` drivers (removed);
   - `GRPC_MAX_CONNECTION_AGE`;
   - the LDAP filter for several instances;
   - OIDC through the proxy settings;
   - fetch instead of axios in Web extensions.

   Check again against the final notes.
3. **On the test site, in a batch:**
   - rollback point (data copy and the 8.2.3 image kept as a file);
   - upgrade;
   - every register entry DRIVE-1 to DRIVE-9 and the OFFICE entries re-applied or re-checked;
   - the workarounds of P80 (editor registration after a restart) kept and checked;
   - the photo store, the document worker, the mail picker, the Desk's Drive screens (P111, P115), the test-copy
     scrambler and restore (DRIVE-6), the desktop and iPhone clients, backups.
4. **Production** from main after the owner's look, with the drift check and a document opened after the release
   (P81 E).

**Not in this item:** 8.2.4, which is skipped (P127).

**Depends on:** 9.0.0's release; the test site free of other batches; P127.

### P127 — Drive security: oCIS 8.2.4, and three fixes the 8.2 line does not have

**App:** drive · **Also touches:** editor · **State:** in progress

**Status:**
- Owner, 30 November 2026: build 9.0 now ("ok 9 rc3"). 8.2.4 is skipped, and the three fixes come with 9.0
  (P126). No backport is asked for.
- Confirmed from the code on 30 November: all three fixes are in 9.0.0-rc.3. The reva version rc.3 uses contains
  owncloud/reva#795; #12572 and #12573 are in 9.0.0-rc.1.
- **No limit on share links meanwhile:** we do not restrict public links for anyone (all Drive users may make
  them, oCIS's default), so OCISDEV-1383, which bypasses such a restriction, has nothing to bypass here.
- **Done when** 9.0.0 is on production (P126).

- **oCIS 8.2.4** (26 November 2026) replaces our 8.2.3: dependency security updates (crewjam/saml GO-2026-6909,
  gobwas/ws GO-2026-6940) and a viewer fix (#13585). It goes into the next Drive batch, with the register checks
  (DRIVE-1 to DRIVE-9) on the test site first.
- **Not in any 8.2 release** (read from release notes and branch history, not from the code; to confirm):
  OCISDEV-1383 "enforce sharing permissions when updating links" (in 8.0.11 and 9.0; first noted 25 November);
  #12572 "harden embed-mode origin validation" (our mail picker uses embed mode); #12573 "restrict group member
  data to authorized users". All three are in 9.0.0-rc.1.
- **Options for the owner:** ask upstream for a backport to 8.2; or take them with the next big Drive move (oCIS
  9.0 or OpenCloud, P126); meanwhile limit who may edit share links.
