# SOP: The private network's devices (approve, remove, keys)

**Purpose:** let a thin-client stick back onto the private network when it waits for an administrator, take a lost
device off it, and make a one-time key for a new device. The page is **Devices** in the Desk menu
(`/private-network`, P196); the same steps can be done on the control server with `headscale` commands when the ERP
is down. Owner, 7 December 2026: a moved stick, or one whose 30 days ran out, waits for an administrator's approval.

**Who:** an administrator (the role in `cloud_private_network.role`, default System Manager). Private details (the
control server's address, the service user) are in the private companion.

Every change on the page (approve, remove, expire, a one-time key) also needs the administrator's own strong sign-in, as an HR
approval does: signed in with the phone key and checked in today. If the page answers that the key phone or the
check-in is missing, do that first (the person's day check-in), then repeat the action.

## A stick waits for approval

**When:** a PC shows "This stick needs an administrator's approval" and a code. It happens when:
- the stick was moved to another PC, or the PC's main board, processor, disk or network card was changed (repair);
- its time on the network (30 days by default) ran out.

**Steps:**
1. Ask the person at the PC which PC it is and why it waits (moved, repaired, or just the 30 days). Do not approve a
   stick you cannot place: a stolen stick also shows a code.
2. Open **Devices**, type the code under "Approve a waiting stick", type it again, and approve.
3. In the list, find the stick's **old** device (same name prefix, now offline) and **Remove** it, typing its name.
4. The PC joins within a minute; the new device is online with `tag:thinclient`.

**On the control server instead:** `integrations/headscale/approve-thinclient.sh '<code>'`, then
`headscale nodes delete -i <old id>`.

**Record:** the inbox entry is made by the page. For a repair or a move, add the PC's new place to the device record.

## A build VM or a developer PC joins

Who: an administrator. When: the owner agreed to a build VM for a developer (owner, 8 December 2026).

1. **The VM:** on the Headscale host make a single-use key that expires in 10 minutes with `--tags tag:buildvm`, and
   pass it to the VM's `tailscale up --login-server <the network's address>` on the servers only (never through a
   chat, ticket or mail).
2. **The developer's PC:** the developer runs `tailscale login --login-server <the network's address>` and leaves the
   code on screen; register it on the Headscale host (`headscale auth register`) and tag the node `tag:builddev`.
3. **Check:** from the PC, SSH to the VM works; from the VM, nothing else on the network answers.
4. **Record:** the two node numbers, the date and who agreed, in the private records.
5. **Remove:** delete both nodes when the work ends or the developer leaves (as below).

## The admin's build machine for the thin clients' build VMs (P279)

Who: an administrator. When: the owner agreed to use the thin clients as build machines (owner, 16 December 2026), and
the private network's rules `tag:admin-builder` → `tag:thinclient:2222` and `tag:admin-builder` → `tag:builder:22`
(`integrations/headscale/policy.hujson`) have been applied with the owner's word. Guide: `docs/guides/thin-clients.md`
section 14.

1. **The build machine:** the administrator runs `tailscale login --login-server <the network's address>` on it and
   leaves the code on screen; register it on the Headscale host (`headscale auth register`) and tag the node
   `tag:admin-builder` (never `tag:thinclient`, `tag:admin` or a phone's tag).
2. **Its key:** the build machine's SSH **public** key goes into the signed settings, `admin.ssh_keys` (P287's list: the
   same keys open the thin client's own SSH and the build VM's; at most 10; never a private key), and the settings are
   signed and published as usual.
3. **Check:** from the build machine, `ssh -p 2222 build@<thin client's name>` reaches a thin client that offers the
   build VM (its support report: "waiting for the admin ... yes"); the first connection starts the VM and waits for it
   (up to 4 minutes); from a phone or another thin client the port does not answer; the thin client's report lists the
   connection's source address.
4. **Record:** the node number, the key's comment, the date and who agreed, in the private records.
5. **Remove:** when the machine is retired or its key is lost, delete the node (as below) and take its key out of
   `admin.ssh_keys` in the next signed settings.

## A thin client's build VM joins the private network as its own machine (P279)

Who: an administrator. When: a thin client offers the build VM (support report "waiting for the admin ... yes") and the
admin wants to reach that VM directly on the private network (`builder-<6 hex>`), for example to spread builds over
several thin clients. Optional: without it the VM is reached through the thin client's port 2222.

1. **The key:** on the Headscale host, `headscale preauthkeys create --user <id> --expiration 1h --tags tag:builder`
   with its output written straight into a root-only file on the admin's build machine (for example
   `umask 077; ssh <headscale host> 'headscale preauthkeys create ...' > key`), never printed, pasted or sent in a chat.
   Single use, not ephemeral (the VM keeps its node state on its own disk and comes back at every on-demand start), one
   key per thin client.
2. **Hand it over:** `ssh root@<thin client's name> thinclient-buildvm join < key` (P287's admin SSH, private network
   only), then delete the file (`shred -u key`). The thin client answers "kept"; it keeps the key root-only on its
   `TC_BUILD` until the VM's next start, passes it to the VM once and deletes it. A running VM joins after its next
   stop and start (stop it by leaving it idle, or `systemctl stop thinclient-buildvm` as root on the thin client).
   `thinclient-buildvm join --forget` deletes a key not yet used.
3. **Check:** after the next start, `headscale nodes list` shows `builder-<6 hex>` with `tag:builder`; from the build
   machine, `ssh build@builder-<6 hex>` answers while the VM runs. A key that expired or failed: make a new one and
   repeat 1 and 2 (the thin client's journal says "a private-network join key goes to the VM", never the key).
4. **Record:** the node, the thin client it lives on, the date, in the private records.
5. **Remove:** when the thin client is retired or the builds stop, delete the `builder-` node as below; its disk goes with
   `TC_BUILD` when the PC is erased.

## A device is lost, stolen or retired

1. Open **Devices**, find it, **Remove** (type its name). It is off the network at once; a stick can come back only
   through an approval.
2. If a one-time key was handed out for it and not used, it expires by itself within hours; nothing to do.

## A Windows client is removed: a leaver, a lost PC, or the program is no longer used (P198)

Each Windows user of a PC is a device of its own: `wc-` and eight characters, `tag:desktopclient`. **Removing the program from
Windows does not remove the device here.** It stays until somebody removes it or its 30 days end. **Those 30 days renew by
themselves while its person signs in there with a passkey**, so a leaver's or a lost PC does not run out in time: remove it.

1. Find the device by the record made at its approval (person, PC, device name); the list shows no person and no PC name.
2. **Devices**, find it, **Remove** (type its name). It is off the network at once. Another Windows user of the same PC is not
   affected.
3. **A lost or stolen PC:** remove the device of every Windows user of that PC the same day, and end the person's sessions
   ([lost phone, end all sessions](lost-phone-end-all-sessions.md) has the steps for sessions). The keys left on the PC are then
   worthless.
4. **The PC stays with us:** the person, or IT signed in as that Windows user, uninstalls the program (Windows Settings, Apps,
   Installed apps). If the device is removed first, the program shows a new code: do not approve it.

There is no way to approve a Windows client with a command on the control server; the page is the only way.

**End or remove a Windows client on this page, not on the control server.** The page also ends the ERP's record of it, so nothing can
renew it. If the page is down and it must be done on the server, **delete** the device (`headscale nodes delete`), do not end it: a
renewal at the same moment would bring an ended one back for a full period; a deleted one stays deleted (both seen, 25 December
2026). If it was ended there all the same, look at the list again a few minutes later, and delete it if it is back.

## A new device needs a one-time key

1. **Devices** → "Make a one-time key": pick the tag (`tag:thinclient` for a stick), the hours (1 to 24; 1 is
   enough when you write the stick now), type the tag to confirm.
2. Copy the key once into the stick build (`docs/sop/thin-client-image.md`) or the device; it is not shown again.
3. Never paste it into a chat, a ticket or a mail.

## A PC flagged "weak PC IDs"

Its board reports blank or factory-default IDs, so the stick is bound to fewer hardware IDs. It still works; note the
PC in the device record, and prefer a PC with a security chip (TPM) for places where sticks may be taken.

## The page's API key expires or leaks

1. On the control server: `headscale apikeys create --expiration 90d`; put the new key in the deployment profile and
   the password manager; redeploy the ERP's site settings.
2. `headscale apikeys expire --prefix <old prefix>`.

## When it goes wrong

- **"The control server could not be reached":** the ERP cannot reach the control server; use the server commands
  above, and check the control server's health.
- **"The control server answered 401":** the API key expired or was removed; replace it (above).
- **"This is not the code a stick shows":** retype it from the screen (letters and digits; spaces do not matter).
- **The approval worked but the PC does not join:** restart the PC; if it shows a new code, the first approval went
  to an older request; approve the new one and remove the extra device.
