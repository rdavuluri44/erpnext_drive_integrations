# Office phone system (FusionPBX on FreeSWITCH), trial

## Purpose

An office phone system (PBX) of our own (P167): desk phones and softphones get extensions, and later calls go
in and out through the office's landline (through an analog-to-SIP gateway) and chat users can reach phones
(a Matrix bridge). This module is step 1 of P167: the PBX on its own virtual machine with one softphone
extension, and sign-in through authentik tried.

**FusionPBX** is the admin screen and **FreeSWITCH** the telephone engine under it. Both are open source
under MPL 1.1.

## Where it runs, and why there

On **its own small Debian 13 VM on the TrueNAS host**, next to the test site's VM, not inside it and not as a
Coolify stack (owner, 2 December 2026):
- FusionPBX has no official container image; its official installer sets up a Debian machine (nginx, PHP,
  PostgreSQL, FreeSWITCH built from source).
- That installer takes ports 80 and 443, which the test site's proxy already holds, and the test VM runs
  Ubuntu.
- The office's phones must not go down when the test site is restarted or rebuilt, and a phone system, a
  common target, should not share a machine with the test site's copy of production data.
- The trial VM can become the real one.

The phone system is **never on the internet**: phones, softphones and the admin page reach it over the office
network or the tailnet only (an exposed PBX is used for toll fraud). Nothing is forwarded to it from the
router.

## Contents

- `pbx-lock.json`: everything installed, pinned: the Debian cloud image (dated, with its SHA-512), FusionPBX's
  installer, FusionPBX, FreeSWITCH and its libraries, each at a full commit, and the installer options we set.
- `user-data.template.yaml`: the VM's first boot (cloud-init): SSH key sign-in only, no root login, the guest
  agent, automatic security updates. `../../tools/pbx_seed.py` fills it in and writes the seed ISO.
- `install.sh`: the install on the VM, from the lock file (below).
- `harden.sh`: closes what the installer leaves open (run by `install.sh`; run it alone to apply a newer version).
- `pbx-firewall.sh`: the firewall that replaces the installer's.
- `enable_sso.sh`: sign-in through our sign-in service with FusionPBX's OpenID Connect app (below).
- `authentik_test_client.py`: the phone system's client on the test sign-in service (`ak shell`).
- `../../tests/test_pbx.py`: checks the pins, the firewall and that no secret is in the files.

## Requirements

- A TrueNAS host (or any KVM host) with room for a VM: 2 vCPU, 2 GiB memory, 20 GiB disk; the VM's network card
  on the office network.
- Internet access from the VM during the install (Debian packages, PostgreSQL's and PHP's repositories, the
  pinned sources on GitHub).
- An SSH key pair for the VM; `pycdlib` (Python) or `cloud-localds` to write the seed.

## Pinned versions and advisories (checked 2 December 2026)

| Component | Pinned | Licence | Advisories at this pin |
|---|---|---|---|
| Debian 13 generic cloud image | `20261130-2678` | DFSG | kept current by unattended upgrades |
| FusionPBX installer | `6ce315e65062` | no licence file (we run it, we do not copy it) | — |
| FusionPBX | 5.6 branch at `a424cd5f725e` (after 5.6.5) | MPL 1.1 (file headers) | one open: CVE-2026-138398, a low-severity cross-site scripting through a "back" link in the voicemail pages (CVSS 3.1: 3.5), fixed on FusionPBX's master branch only (`44248ff`). The 5.6 branch has the later fixes for CVE-2026-108161 (high) and CVE-2026-130596. |
| FreeSWITCH | 1.11.4 (`795228ad43ec`) | MPL 1.1 | none open; 1.11.3 fixed GHSA-mg63-h38w-8p9p (critical), 1.11.2 eleven others |
| sofia-sip | 1.13.19 plus 6 commits (`f89083529f55`) | LGPL 2.1 | none open; 1.13.18 fixed GHSA-4x4p-fmgg-f2rr and GHSA-whfw-c3jj-99rp |
| spandsp | `0b33192a4679` | LGPL 2.1 | none listed |
| libks | `7efce4292b3b` | MIT | none listed |

Sources: the projects' GitHub security advisories and OSV.dev (GIT ranges). FusionPBX publishes fixes as
"SECURITY" commits on its branches rather than as releases, so the branch commit is pinned, not the tag.

## Install

1. **VM on TrueNAS** (TrueNAS API, `midclt`):
   - download the image in `pbx-lock.json` and check its SHA-512;
   - a zvol (20 GiB) for the disk, the image written to it with `qemu-img convert`;
   - the VM: 2 vCPU (host-passthrough), 2 GiB memory, UEFI, autostart, VirtIO disk, VirtIO NIC on the office
     network interface, a CD-ROM with the seed ISO.
2. **Seed:** `python3 tools/pbx_seed.py --key <public key> --hostname pbx --out pbx-seed.iso` (needs
   `pycdlib`; or `--dir` and `cloud-localds`).
3. **On the VM** (key sign-in as `debian`), from a checkout of this repository at the commit being installed:
   `sudo sh integrations/pbx/install.sh`. It takes about an hour on 2 vCPU, most of it building FreeSWITCH.
4. Optionally `/etc/pbx/site.json` (`{"allowed_v4": [...], "allowed_v6": [...]}`) narrows the firewall to the
   office network and the tailnet; without it, the private IPv4 ranges and the tailnet's ranges are allowed.

### Our changes to the installer

`install.sh` changes the installer's files on the VM only (register: PBX-1):
- options in `resources/config.sh` from `pbx-lock.json` (the 5.6 branch; FreeSWITCH 1.11 from source; the
  speech, transcription and language-model extras off, as they call outside services);
- every `git clone` the installer makes (FusionPBX, FreeSWITCH, libks, sofia-sip, spandsp) is followed by a
  checkout of our pinned commit; the script stops if a clone line differs from the one reviewed, and checks
  after the install that every tree is at its pin;
- the administrator's password is made by us (below) instead of printed by the installer;
- after the install (`harden.sh`): SNMP is removed (the installer starts it with the read community "public");
  FreeSWITCH's control port (event socket, loopback only) gets a new random password instead of the well-known
  default "ClueCon" (FreeSWITCH, FusionPBX's settings and a root-only `/etc/fs_cli.conf`); FusionPBX's settings
  file, which holds the database password, becomes readable by root and the web server only (the installer leaves
  it readable by every local user); and the installer's firewall, which accepts SIP, call audio and the admin page
  from anywhere, is replaced by `pbx-firewall.sh`. FreeSWITCH is restarted and must run both SIP profiles.

## Sign-in

`enable_sso.sh` adds FusionPBX's OpenID Connect app at its pinned commit and points its generic plugin (named
"microsoft" in the app; the discovery address, client and claim mapping are all settings) at our sign-in service.
The Google and Okta buttons are switched off. It reads the client from `/root/pbx-secrets/oidc-client.json` and the
sign-in service's host from `/etc/pbx/site.json` (`sso_domain`), and never prints the secret.

How it works, from the app's code: the authorization-code flow with a `state` check; the code is exchanged over a
direct TLS connection with the client secret. It sends no PKCE challenge and no nonce, and it does not check the ID
token's signature (it trusts the direct TLS answer). A person is let in only when a FusionPBX user with the same
e-mail address already exists; **groups are not mapped**: what a person may do comes from their FusionPBX groups.
Signing out of FusionPBX does not end the sign-in service's session. Results of the trial: "Trial results".

## The backup door and passwords

- **Local administrator** (`admin`): the backup door when single sign-on is down, reached over the office
  network or the tailnet. Its password is made on the VM and kept in `/root/pbx-secrets/admin-password`
  (root only); it is never printed. Copy it from there to the owner's password manager.
- Extension passwords are made by FusionPBX and stay in its database; the trial extension's is kept in
  `/root/pbx-secrets/` too.

## Network

| Port | What | From |
|---|---|---|
| 22/tcp | SSH (key only) | office network, tailnet |
| 80, 443/tcp | admin page (nginx; self-signed certificate) | office network, tailnet |
| 5060 to 5091, UDP and TCP | SIP | office network, tailnet |
| 16384 to 32768/udp | call audio (RTP) | office network, tailnet |

Everything else is refused. fail2ban (from the installer) blocks repeated failed SIP and admin sign-ins.

## Configuration

- `pbx-lock.json` `settings`: the installer options (the FusionPBX branch, FreeSWITCH from source, PHP and
  PostgreSQL versions, optional extras). Change them only with a new review of the installer.
- `/etc/pbx/site.json` on the VM (private; not in this repository): the networks the firewall allows.
- Extensions, ring groups, hours, voicemail and the rest are operational choices made in FusionPBX's own admin
  screen, not here.

## Reuse

The module is self-contained: copy `integrations/pbx/` and `tools/pbx_seed.py` to install the same pinned phone
system on any Debian 13 VM. Nothing in it names our organisation or hosts.

## Tests

`python3 -m unittest tests.test_pbx`: the pins are full commits and a dated image with its checksum, the
FreeSWITCH and sofia-sip pins include the October 2026 security fixes, every installer clone is followed by our
checkout and checked afterwards, the password is kept out of the log, the firewall accepts nothing without a
source network and never the whole internet, and the seed takes only a public key. On the VM: the checks in
"Trial results" below.

## Licenses

Our files are under this repository's licence (AGPL-3.0-or-later). FusionPBX and FreeSWITCH are MPL 1.1,
sofia-sip and spandsp LGPL 2.1, libks MIT; they are downloaded and built on the VM, not copied here. We change
none of their files; the installer's files are changed only on the VM (PBX-1). The design and code of this
module were written with AI assistance.

## Trial results (2 December 2026)

On a Debian 13 VM on the TrueNAS host (2 vCPU, 2 GiB, 20 GiB), installed from this branch (`bd3f90f`, hardening
from `0fc10f6`):
- **Install:** about 20 minutes. Every source tree at its pinned commit; FreeSWITCH reports
  `1.11.4-release ... git 795228a`. FreeSWITCH runs its internal and external SIP profiles (IPv4 and IPv6).
- **First attempt failed, fixed in the repository:** the whole installer ran under `umask 077`, so
  `/etc/fusionpbx` became root-only and FreeSWITCH started no SIP profile. The VM was rebuilt from a fresh image
  with the fix.
- **Softphone:** a SIP client on the office network registered as extension 1001 (digest sign-in, UDP) and
  called the echo test (`*9196`) three times for 20 seconds each. It sent a 1 kHz tone and got it back at the same
  level (RMS 0.353 of 0.354 sent, measured 975 Hz), so call audio flows both ways. Codec G.711.
- **Load:** idle about 3.5% CPU on average; during a call 2.2% average, 4.2% peak. FreeSWITCH uses 84 MiB; the
  VM uses about 620 MiB of 2 GiB.
- **Sign-in through the test sign-in service:**
  - the login page offers the single sign-on button, and the Google and Okta buttons are off;
  - a made-up account with a FusionPBX user of the same e-mail address (admin group) lands signed in on the
    dashboard;
  - a made-up account that can sign in to the sign-in service but has no FusionPBX user is not let in;
  - signing out of FusionPBX ends its own session, but the sign-in service's session stays: the button signs
    the same person in again without a password (known limit of the app);
  - the button reads "Sign in with Microsoft" (the app's default for its generic plugin); our own label needs
    an image set in `microsoft_image`.
- **Backup door:** the local administrator signs in with its own password over the office network; a wrong
  password is refused.
- **Exposure:**
  - from the office network, the open TCP ports are 22, 80, 443, 5060 and 5080, as designed;
  - from a source outside the allowed networks, the VM's public IPv6 address (the office router hands out global
    IPv6 addresses) answers on no TCP port;
  - not checked: UDP from outside, and the office router's IPv4 port forwards (no router access).
- **Defaults closed:**
  - the administrator's password is ours (root-only file);
  - no sample extensions or users;
  - SNMP removed;
  - the event socket's default password replaced;
  - the settings file is 640;
  - fail2ban runs six jails (FusionPBX, nginx, SSH).
- **Left as is:** FreeSWITCH's CDR posting password (random, made by the installer) is in a file readable by
  local users; the VM has no local users besides the administrator.
- **Not done:** joining the tailnet (needs an auth key from the tailnet's owner); backups and monitoring; a
  fixed office-network address.

## Not yet

- The landline (step 2: the analog-to-SIP gateway, once bought), the Matrix bridge (step 4).
- Backups of the VM and of FusionPBX's database, and monitoring (uptime, SIP registration, disk).
- A fixed office-network address (needs a reservation on the office router).
