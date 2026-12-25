# Approving a thin client or a Windows client

**Status:** draft, applies when built (P234): the admin's page "Thin clients waiting" and the approval service are
built and tried on the test site; the typed-code command is in use · **Owner of this SOP:** admin ·
**Last reviewed:** 25 December 2026 (Windows clients and their keys, P198; the desks' own keys, P394; not tried with the real service yet)

## Purpose

A thin client that is not on the private network yet (a new PC, a stick moved to another PC, or one whose 30 days
ran out) shows "This stick needs an administrator's approval" and a code. Until the admin approves it, it cannot reach
the Desk. Approving lets that one device into the private network as a thin client.

Owner, 13 December 2026: "mobile phones are personal but thinclients are shared ... adding a usb.key to a pc is a one
time process ... giving QR is a bad idea. lets just keep this to admin only. is sending code necessary? can the admin
see code on his panel? user spells out over phone to confirm".

So only the admin approves, and only while the person at the PC is on the phone: the person reads the code on the
screen, the admin finds the same code on the page and types its last six characters as the person spells them.
Anyone can plug in a stick and make a waiting entry appear on the page, so the page never approves without that match.
An approval nobody checked lets an unknown PC in.

## Who

- **The person at the PC** (whoever sets up or moves the PC): phones the admin and reads the code.
- **The admin** (System Manager): approves or refuses on the page; sets how long an entry waits.
- **The operator**: installs the approval service, rotates its secret and key, keeps the typed-code command.
- **The control server's administrator**: the typed-code command, when the page is not available.

## When

- A thin client shows the approval screen: a new PC set up from a stick, a stick moved to another PC, a thin client
  whose time on the private network ran out.
- The service's secret and key: at set-up, when someone who held them leaves, after any suspected exposure, and every
  year.

## Steps

### A. Approving on the page (the person at the PC and the admin, on the phone)

1. **The person** phones the admin and says which PC it is and where. The admin checks that a new or moved PC is
   expected there.
2. **The admin** opens **Thin clients waiting** in the Desk's application menu (`/thinclient-approvals`). Each entry
   shows the thin client's name, its code (in groups of four, as on the screen), when it asked, and the public address
   it asked from (the office's, when it is in an office). An entry leaves the list after
   `thinclient_waiting_minutes` (30) minutes, or within three minutes once the PC stops waiting.
3. **The person** reads the whole code on the screen. **The admin** finds the entry with the same code (and the
   expected name and address).
4. **The person** spells the code's **last six characters**; **the admin** types them into that entry's box (capital
   or small letters do not matter) and presses **Approve**. The page answers "Approved: <name>, on the network until
   <date>"; the thin client joins within a few seconds and opens the Desk.
5. If the stick was moved from another PC: delete the stick's old node (the same name, the older "last seen") on the
   Devices page or on the control server, as in SOP [thin-client image](thin-client-image.md), step 8.

**A PC with a TPM 2.0 (P366, owner, 23 December 2026):** its code ends in six more characters from its TPM, and the
admin types those last six as before. That approval also records the PC's TPM, so after an update, a reinstall, an
expired or moved stick or a Secure Boot update the PC approves itself and does not wait here again. If such a PC does
show the approval page, approve it as above; the reason is in its Activity Log row. SOP
[A thin client's TPM](thin-client-tpm.md) takes a PC's trust away.

**The PC's signing key (P394, with the thin clients' next image):** your approval also takes over the key the PC sent while it waited. It lets a PC **without** a
TPM, or whose proof failed, open sessions until that approval ends. So a failed proof is a reason to look at the PC, not only to approve it again: see its
Activity Log row "Thin client TPM proof: <code>: <name>" first. The waiting list itself does not name the failure.

Approve and Refuse follow the rule of every private-network change (P196, owner 7 December 2026): the admin's own
account (not the built-in Administrator), and the presence rule of an approval (the key phone, a check-in today).

### A2. Approving a Windows client (P198)

The same page and the same steps as A, for our Windows app ([guide](../guides/desktop-client.md)). What differs:

- The PC shows "This PC needs an administrator's approval" and a code. The entry on the page says **Windows client** and the
  PC's name. The name is only what the PC says of itself: go by the code the person reads out.
- **One approval is for one Windows user on one PC.** Two people on the same PC are two approvals. Ask who is at the PC and
  whether they are expected to have the program.
- Type the code's last six characters and press **Approve**. The device gets `tag:desktopclient`: it reaches the ERP, and
  LocalSend on other Windows clients and thin clients, never the thin clients' sign-in gate.
- The approval is for 30 days (`HEADSCALE_DESKTOPCLIENT_EXPIRY_DAYS`) and **renews by itself** while the person signs in there with
  a passkey. **The first one who does so after your approval is that client's person**, so approve only while the right person
  sits at the PC, and let them sign in right away. After 30 days without use, or after Expire, the PC shows a new code: approve
  it again, and remove the old device if it is still in the list.
- **The key of the Windows client** (owner, 25 December 2026; built, not released). The entry shows what kind of signing key the client has: in the PC's
  security chip, or kept by Windows (the two names shown there: text to be agreed). A chip's key cannot be copied to another PC. **It is only what the client says of
  itself,** no proof, and neither kind shows that Windows is clean. Both are approved in the same way.
- A client's key is never swapped. A cleared chip, a repaired PC or a set-up anew means a new code. An entry of a PC you approved before, now with another key,
  is a reason to call the person.
- A PC that asks for approval every month although it is used: it was approved without the program's signing key, or another
  person signs in on that Windows account, or the sign-in service does not send its claim, or the person's last sign-in with the
  passkey is more than 30 days old (they sign out and in again). An Activity Log row "Windows client
  renewal: ..." exists for each change.
- **There is no typed-code fallback:** `approve-thinclient.sh` makes thin clients only and undoes a Windows client's code. When
  the page or the service is down, the Windows client waits; the person uses a thin client or, while that is allowed, a browser.
- Record who it is for: the device is named `wc-` and eight characters, which name neither the PC nor the person. A leaver's
  device can be found only from this record.

### B. With the typed code (the fallback)

1. Check the move or the new PC is expected, as in A1.
2. On the control server's host, run `integrations/headscale/approve-thinclient.sh 'CODE'` (copied to the host;
   spaces in the code do not matter). It registers the request and tags it `tag:thinclient`.
3. Delete a moved stick's old node, as in A5 (SOP [thin-client image](thin-client-image.md), steps 8 and 9).

### C. Setting up the page (operator, once per site)

1. **The service's Headscale user:** `docker exec <headscale container> headscale users create thinclient-approvals`.
   It owns no device and the access policy gives it no rights; an approved device is owned by `tagged-devices` once
   tagged.
2. **The order of an update:** this service first (both Python files), then the ERP with its migrate. The older service refuses the new field with `bad_request`.
   **The service's files:** copy `integrations/headscale/thinclient_approval.py` and `desktopclient_approval.py` (Windows
   clients, P198) to `/opt/headscale/`, side by side, and
   `integrations/headscale/systemd/headscale-thinclient-approval.service` to `/etc/systemd/system/`.
3. **The Headscale key, written straight into a root-only file, never shown:**
   `install -d -m 700 /etc/headscale-thinclient-approval`, then
   `umask 077; docker exec <container> headscale apikeys create --expiration 365d | tail -n 1 | tr -d '\r\n' >
   /etc/headscale-thinclient-approval/headscale-api-key`. Record the key's prefix (`headscale apikeys list`) and its
   expiry in the private companion; never the key.
4. **The ERP's secret:** make one on the host (`python3 -c 'import secrets; print(secrets.token_urlsafe(32))'` into a
   root-only file), write its SHA-256 (hex) into `/etc/headscale-thinclient-approval/erp-token-sha256`, put the secret
   in the ERP's site config through the deployment profile (`cloud_thinclient_approval`: `url`, `token`; see the
   private-network README), then delete the host's copy. The service keeps only the SHA-256.
5. **The settings** (no secret): `/etc/headscale-thinclient-approval.env` with `APPROVAL_BIND` (the host's
   private-network address), `APPROVAL_ALLOW_FROM` (the ERP's addresses as the host sees them: the ERP container's
   network addresses on the same host, or its private-network address), `HEADSCALE_URL`, and the others in the
   Headscale README if they differ from their defaults.
6. **The firewall drop-in:** `/etc/systemd/system/headscale-thinclient-approval.service.d/allow.conf` with
   `[Service]` and `IPAddressAllow=` the ERP's addresses, the host's address that Headscale listens on, and, when
   Headscale runs in Docker with a published port, the Headscale container's own addresses (`docker inspect`): Docker
   forwards the host address to the container's address, and without it the service answers
   `headscale_unreachable`.
7. `systemctl daemon-reload; systemctl enable --now headscale-thinclient-approval.service`; check
   `journalctl -u headscale-thinclient-approval` says "listening on ... for N address(es)".
8. **The thin clients** need the Desk's address in their signed settings (`desk_url`, as today): they send their
   message there. Nothing else changes on them.
9. **Try it** with a thin client waiting (or a stand-in, as in the pull request's live test): approve one on the
   page, refuse one, and approve one with the typed code.

### C2. The desks of a multi-desk PC (P295, owner, 18 and 19 December 2026)

**One approval per desk, no service.** A PC with several desks (P281) is approved once, with its own code ("This
PC"). Each of its desks then shows its own approval page on its own monitor ("This desk needs an administrator's
approval. Send this code to your administrator." with the code), once: approve it as any thin client (A, or B with
the typed code). The desk shows no first-start page (it takes the company from its PC), later starts need no code,
and it is named after its PC: `<PC's node name>-d<N>` (for example `thinclient-71d070-d2`), so the waiting list and
the node list show which PC it belongs to. Nothing is set up on the server for this.

- **Each desk has a key of its own (P394):** the approval of the PC covers none of its desks, and a desk's none of the others. Removing the PC on the Devices page deletes its
  desks' keys too; their nodes stay in the list until removed.
- **When a desk is removed** (the PC gets fewer desks, stops being a host, or is retired): its node stays in the node
  list, offline. The admin deletes it there (`<PC's node name>-d<N>`; a desk approved before this update may still
  carry a name of its own; its last-seen time shows it no longer connects). Record it as in "Record".
- ~~**Optional: the desks' keys service** (the desks of an approved PC joined with keys the PC got from a service on
  this server, with no code of their own; signed setting `host.desk_keys`).~~ **Replaced** (owner, 19 December 2026:
  "i wanted that undone completely at the server level and at the client level", then "remove it completely"): the
  service needed a Headscale API key with full control of the private network kept on the server; one-time approval
  per desk instead. The service, its unit, the sign-in gate's port 8088, the policy line and the setting are gone
  from the repository and the thin client.
- **A server where the service was set up (a test server):** stop and remove it there in the same change window:
  `systemctl disable --now headscale-thinclient-desks.service`; remove the unit, its drop-in folder
  `headscale-thinclient-desks.service.d` and `/etc/headscale-thinclient-desks.env`, then `systemctl daemon-reload`;
  render and load the policy and recreate the sign-in gate from the repository (both no longer have port 8088); delete
  the Headscale API key it used (`headscale apikeys expire`, by its prefix) if it was made for it alone. Record what
  was removed, as in "Record".

### D. Rotating the secret or the key (operator)

1. Secret: make a new one (C4), write its SHA-256, change the ERP's site config through the profile, restart the
   service. The old one stops working at once.
2. Key: make a new one (C3), restart the service, then `headscale apikeys expire --prefix <old prefix>`.

## Checks

- The code the person read is the entry's code, the six typed characters are its last six, and the PC is expected.
- After an approval: the thin client shows the Desk; on the Devices page (or `headscale nodes list`) the device is
  tagged `tag:thinclient`, owned by `tagged-devices`, with an expiry.
- After the set-up: `/healthz` answers from the ERP's backend and nothing answers from elsewhere; the files under
  `/etc/headscale-thinclient-approval/` are root-only.

## Record

- Every approval and refusal on the page, and every refused attempt (a wrong last six, an expired entry, someone who
  is not the admin), is in the ERP's **Activity Log**: subject "Thin client approval: approved: <name>",
  "Thin client approval: refused: <name>" or "Thin client approval: <refusal code>: <name>", with the person and the
  time. Approvals and refusals also reach the admin inbox. Kept as the Activity Log is kept.
- The service logs each approval and refusal to the host's journal (device number and name, never the code, the key
  or the secret).
- A moved stick: record the move with the device record (SOP [thin-client image](thin-client-image.md)).

## When it goes wrong

- **An entry nobody expected** (a name nobody set up or moved, an address that is not one of our offices, nobody on
  the phone): press **Refuse**. Its request is turned down and it is not listed again with that code. Then check for a
  lost stick: look for its name on the Devices page; if a stick of ours is missing, remove its node and record it as an
  incident. If it keeps coming back with new codes, tell the operator (the address it comes from is on the page and in
  the log).
- **The code the person reads is not on the page:** the PC may have restarted (a new code) or the message did not
  reach the ERP (no Desk address, no internet yet): press Refresh after a minute, or use the typed code (B).
- **The page says**:
  - `code_mismatch`: the six characters are not the end of this entry's code. Ask the person to read the code again;
    check you are on the right entry. Approve only when it matches.
  - `entry_expired`: the entry waited longer than `thinclient_waiting_minutes`. Ask the person to restart the thin
    client; it shows a new code.
  - `not_waiting`: it was approved, refused, or stopped waiting; Refresh.
  - `not_allowed`: only the admin, signed in with their own account.
  - `unknown_code`: the control server has no request with that code any more (approved with the command, or the PC
    restarted); look at the screen again.
  - `key_changed` (Windows clients, at a renewal): the client came with another signing key than the approved one. Nothing is renewed; it needs a new code. Ask
    the person whether the PC was repaired or set up anew. If not, treat it as an incident.
  - `keys_unreadable` (Windows clients): the service cannot read its file `desktopclient-keys.json`. The operator restores it, or deletes it: each
    client's key is then recorded anew at its next renewal. Thin clients are not affected.
  - `key_mismatch`: another device answered to the code; the service removed it and approved nothing. Treat it as an
    incident.
  - `not_a_thin_client`: the control server found a device that is not one of our thin clients; nothing approved.
  - `daily_limit`: the service's own ceiling for the day; use the typed code (B).
  - `busy`: another approval at the same moment; try again.
  - `not_available` or `approval_service_error`: the page is not set up or the service is down; use the typed code
    (B) and tell the operator.
  - a presence refusal (`phone_only`, `no_check_in`, ...): as for every approval; see the sign-in guide.
- **The secret or key may have been exposed:** rotate both (D) and check the journal and the Activity Log for
  approvals nobody made.

## Private companion

The host and its addresses, the ERP's addresses in the allowlist, the offices' public addresses, and the key's prefix
and expiry are in the private operations repository.
