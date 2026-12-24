# Looking inside a thin client

**Status:** draft, applies when built (P287): built and tried on the test site's virtual PCs; on production once the
update carrying it is released and the admin keys are in the signed thin-client settings · **Owner of this SOP:** admin ·
**Last reviewed:** 17 December 2026

## Purpose

When a thin client misbehaves (it will not install from Windows, it does not start from its own disk, it sends no
report), the admin needs to see what the PC is and what happened on it without asking the person at the PC for model
numbers, screenshots or logs. The admins reach every thin client over SSH on the private network, by key, and
`tc-diag` prints everything in one go: the PC's make, model, board and firmware, a fresh support report, the disk
controllers and their mode (AHCI, Intel RST, Intel VMD), the disks and partitions, the firmware's boot entries, the
thin client's logs, and the Windows installer's own notes from the PC's Windows partition.

Owner, 17 December 2026: "you should be able to probe and see inside without waiting forever"; "the best i can do is
boot off usb.key and give you the code"; "dont limit yourself. those are company owned computers and we can do whatever
is needed. internal policy is what should be the limit".

## Who

- **The person at the PC:** starts the PC from a thin-client stick and reads out the approval code, as for any new PC.
  Nothing else.
- **The admin** (on an admin machine on the private network, `tag:admin`): approves the PC, connects, reads, decides.
- **The operator:** keeps the admins' public keys in the deployment profile (`admin.ssh_keys`) and the P287 rule in the
  private network's policy.

## When

- A PC fails to install, fails to start the thin client, or behaves differently from the others.
- A PC sends no support report, or its report leaves a question open.
- Before telling anyone to change a PC's firmware settings (for example Intel RST to AHCI): look first.

## Steps

1. **Once, per admin:** make a key on the admin machine (`ssh-keygen -t ed25519`), give the operator the `.pub` line
   (one line: `ssh-ed25519 AAAA... name`). Never give the private key file. The operator adds it to `admin.ssh_keys`
   and signs and publishes the thin-client settings.
2. **The PC joins:** the person starts it from the stick; the admin approves the code (SOP
   [Approving a thin client](thin-client-approval.md)). SSH answers once the PC has its settings (a minute or two after
   the approval).
3. **Find its private-network address** on the control server's node list (`headscale nodes list`, the `100.x.y.z`
   address of the node just approved).
4. **Look inside**, from the admin machine: `ssh root@100.x.y.z tc-diag > pc.txt` (everything), or
   `ssh root@100.x.y.z tc-diag storage,windows`; more log lines: `ssh root@100.x.y.z TC_DIAG_LINES=2000 tc-diag journal`.
   The sections: `hardware`, `report`, `storage`, `disks`, `boot`, `journal`, `windows`, `usb` (the USB devices and the
   USB block), `media` (the sound and camera devices and whether a driver took each, from the update after v1.14).
   On v1.13 and v1.14 `tc-diag` without sections stops at `usb` with a `KeyError`: name the sections there, for
   example `tc-diag hardware,report,storage,disks,boot,journal,windows,usb`.
   The first connection asks to trust the PC's host key: it is the PC's own and stays the same while its vault does.
   **Earlier starts** (P296, from the update that carries it): the log is kept across restarts where the PC's TC_DATA
   has room. `ssh root@100.x.y.z journalctl -D /var/log/journal --list-boots` lists the starts kept;
   `ssh root@100.x.y.z journalctl -D /var/log/journal -b -1` shows the start before this one (also a "Make a new
   stick" or other menu tool run, which has no network of its own). `journalctl -u thinclient-journal` says whether it
   is kept and, if not, why (no room: the log stays in memory as before).
5. **Read it.** First `the PC` (make, model, firmware), then `disk controllers and storage mode`: a controller marked
   `WITHOUT A DRIVER`, or "NVMe disks remapped behind it are hidden", means this system cannot see that PC's disk, so
   an install on it cannot start. Then `Windows installer files`: `install-checks.txt` (what the installer found) and
   `install.json` (the stage it reached), and `firmware boot entries`.
6. **Changing something** on the PC (a company computer: the admins may) follows the project's release rule: a fix
   goes into the repository and the next update; a one-off change by hand is written in the private records with what,
   why and how it was checked.
7. **Keep the answer** with the work item in the private records (it holds no secrets, but it names the PC's
   hardware: private records only, never a public pull request).

## What is checked and recorded

- The thin client logs every session (`journalctl -u thinclient-ssh`: the key's fingerprint, the source, the time); its
  support report carries the lines. A session nobody made is an incident.

## When it goes wrong

| What happens | What it means | Next step |
|:--|:--|:--|
| `Connection timed out` | The admin machine is not on the private network, the PC has not joined, or the policy does not let the machine reach port 22 | Check the machine is `tag:admin` (or in `group:admins`) and online; check the node is online |
| `Connection refused` | The PC has no admin key in its settings yet, or not yet its settings | Wait a minute after the approval; check `admin.ssh_keys` was published |
| `Permission denied (publickey)` | The key used is not in `admin.ssh_keys` | Use the right key, or have the operator add it |
| `REMOTE HOST IDENTIFICATION HAS CHANGED` | The PC made new host keys: its vault was made anew (a new stick, a reset vault, a weak PC) or no vault is kept | Check it is the PC meant (the node list), then remove the old line from `known_hosts` |
| `windows`: `encrypted with BitLocker: not readable here` | The Windows partition is encrypted | Read the installer's notes in Windows (`C:\ProgramData\ThinClient`) |

## Related

- Guide: [Thin clients](../guides/thin-clients.md), section 13.
- Module: `integrations/thinclient/README.md`, "The admins' SSH and tc-diag".
- Work item: P287.

Written with AI assistance (Claude Code).
