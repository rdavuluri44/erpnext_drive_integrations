# Thin clients: build, try and roll out an image, and when a PC will not start

**Status:** in use for the trial (P166: the office boot server runs on the phone system's server since 2 December
2026; no real PC has started from it yet) · **Owner of this SOP:** operator · **Last reviewed:** 2 December 2026

## Purpose

The office's diskless PCs (thin clients) load their whole system from the boot server at every start
(`integrations/thinclient/README.md`). Nothing on a PC needs care, but three things rely on a person:

1. **A new image** is needed when Debian publishes a security fix for Chromium or the system, and when the profile
   changes (a printer's address, the Desk address). If nobody builds one, the PCs keep running an old browser.
2. **Every image is tried before the PCs get it.** A broken image breaks every PC at its next start.
3. **Switching and rolling back** is done by hand on the boot server, by changing one link.

## Who

- **Operator:** builds, tries, copies and switches; rolls back.
- **Owner:** gives the go for a switch (it is a production change for the office's PCs); decides on any change of
  printers, browser rules or packages.
- **Office staff:** report a PC that does not start or a printer that refuses jobs.

## When

- Within a week of a Debian security advisory (DSA) for `chromium` or another package in the image's
  `packages.txt`; sooner for a fix marked as exploited. The upstream-watch digest and Debian's security list say so.
- When the private thin-client profile changes.
- At least once a month otherwise, so the snapshot never falls far behind.

## Steps

### 1. Build

1. Move `debian.snapshot` in the private profile to the newest snapshot time that includes the fix
   (`YYYYMMDDTHHMMSSZ`; snapshot.debian.org shows the times). Commit the profile change in the operations
   repository.
2. On the test VM, in a new scratch folder (mode 700) under the build area, with the module from the branch or
   `main` commit being released:
   `sudo integrations/thinclient/build_in_container.sh --profile <private profile> --out <folder>/out`.
   Check `df` first; the build needs about 4 GB while it runs.
3. Note the version it prints (`<date>-<commit>`), the sizes from `build-info.json`, and compare `packages.txt` with
   the previous version's (the `chromium` line must show the fixed version).

### 2. Try it

1. Build the same commit once more with the **test profile** (reserved addresses, `boot.interface` `br0`,
   `boot.serial_log` true; see the private companion) and run
   `sudo integrations/thinclient/qemu_netboot_test.sh --out <folder>/out-test --version <version>`, once with
   `--firmware bios` and once with `--firmware uefi`.
2. Pass when `summary.txt` shows: both boot loaders over TFTP, `boot.ipxe` over HTTP, the system image fetched, the
   kiosk started, both printer queues listed, and `screen.png` shows the browser full-screen with no other window.
3. Record the boot time, the sizes and the memory line (`thinclient report`) in the release record.
4. Delete the test output and the build's large files once the version is copied (the test VM's disk cleanup
   starts at 80 percent).

### 3. Roll out (owner's go)

1. Copy `out/<version>/` to `boot.http_root/<version>/` on the boot server, and `out/tftp/*` to `boot.tftp_root`
   if they changed. Check `sha256sum -c SHA256SUMS` there.
2. Switch the link in one step (the PCs that start meanwhile get either the old or the new version, never a mix):
   `ln -s <version>/boot.ipxe boot.ipxe.new && mv -T boot.ipxe.new boot.ipxe` in `boot.http_root`.
3. Restart one PC and check: the Desk opens, sign-in with a passkey on a phone (QR code) works, a test page prints on each printer.
4. The other PCs get the new version at their next start (ask the office to restart them at the end of the day).
5. Keep the previous version's folder; delete versions older than the previous two.

### Roll back

Switch the link back to the previous version (step 3.2 with the old version) and restart the PCs. Record it.

### The office boot server

The office's boot server is the phone system's server (P167; set up from 2 December 2026): it answers **every office PC**
that starts from the network (owner: "dont limit to 1 trial pc"), and the PCs open the **test** Desk for now. Its
name, address and port are in the private companion. On that server:

- Debian's `dnsmasq-base` (the program only) runs as `thinclient-dnsmasq` (proxy-DHCP and TFTP; it never hands out
  addresses), and an nginx instance of its own runs as `thinclient-http` on its own port; the phone system's web
  server and configuration are not touched.
- Each of the two services opens its own ports in the firewall (a chain of its own) while it runs, and removes it
  when it stops (`boot.firewall` `iptables`).
- Files: `/etc/thinclient/`, `/srv/thinclient/`, `/var/log/thinclient/`, the two units in `/etc/systemd/system/`.

**Stop it, in one command** (every office PC then starts from its disk, or shows the firmware's "no boot" message if
it has none): `systemctl disable --now thinclient-dnsmasq thinclient-http`. Start it again with `enable --now`.

**Install or update it:** copy the build's `tftp/`, `server/` and `<version>/` folders to the server and run
`integrations/thinclient/install_boot_server.sh <folder> <version>` as root (it checks the checksums, installs only
`dnsmasq-base`, switches the `boot.ipxe` link and restarts the two services).

**Remove it completely:** `integrations/thinclient/remove_boot_server.sh` as root: it stops both services (their
firewall chains go with them), deletes the files listed above and purges only the packages the install added. The private companion records exactly what
was installed on the server and when.

**A PC that should not become a thin client:** in its firmware's boot order, put its disk before the network. A PC
whose disk starts first never asks for the network boot. (`boot.allowed_macs` can limit the boot answer to listed
PCs instead; the office does not use it.)

## Checks

- Only the boot loaders are in the TFTP folder; the image folders are reachable from the office network only.
- The dnsmasq instance is the proxy-only one rendered from the profile (`thinclient-dnsmasq.service`); the office
  router still hands out the addresses. A network-boot request from another machine on the office network gets two
  answers: the router's, with an address, and the boot server's, with no address (0.0.0.0) and the "Thin client"
  boot menu; asking the boot server on port 4011 then names `undionly.kpxe` (BIOS) or `ipxe.efi` (UEFI), and for
  iPXE the `boot.ipxe` address.
- The previous version is still on the boot server.

## Record

The release record in the operations repository: version, commit, Debian snapshot, `chromium` version, sizes, boot
time, memory, the test results, who gave the go, and the previous version (the way back).

## When it goes wrong: a PC will not start

Look at the PC's screen, then at the boot server's logs (`journalctl -u thinclient-dnsmasq`, nginx's access log).
If the screen stops after the system image is "saved", restart the PC and, in the boot menu (a few seconds after the
network boot starts), choose **"Thin client (show messages)"** with the arrow keys and Enter: the start-up then shows
every message, including the kiosk's own errors. Photograph the screen where it stops. The lines about
`resolvconf` and `network/interfaces` that older images (before the first office PC) printed are harmless.

| What the screen shows | Likely cause | What to do |
|---|---|---|
| The PC's own "no boot device" or "PXE-E..." message | Network boot is off in the firmware, the cable or switch port is down, or the boot server does not answer (dnsmasq stopped, PC not in `boot.allowed_macs`) | Check the firmware's boot order (network first), the link light, `systemctl status thinclient-dnsmasq`, and the dnsmasq log for the PC's MAC address. |
| "PXE-T01" / TFTP error | `undionly.kpxe` or `ipxe.efi` missing or unreadable in the TFTP folder, or another TFTP server is in charge (`boot.dnsmasq_tftp`) | Copy them again from `out/tftp/`; make them world-readable. |
| iPXE text, then "Connection timed out" or "No such file" for `boot.ipxe` | nginx stopped, the `boot.ipxe` link points to a missing version, or the PC is outside `boot.subnet` | Check nginx and the link; iPXE retries every `boot.retry_seconds`. |
| Kernel messages, then "Unable to find a live file system" or a busybox prompt `(initramfs)` | The start-up image could not fetch `filesystem.squashfs` (no address in the initramfs, the network driver or its firmware missing, file missing) | Check the nginx log for the squashfs request; if there is none, the network card needs a driver or firmware (`firmware_packages`); try another PC model. The prompt has no access to anything on the network or the server. |
| A black screen with a mouse pointer, or the browser restarting | The browser cannot start (graphics) | Try `display_scale` or another PC; a test boot with `boot.serial_log` true shows the reason on a serial cable. |
| The browser's "This site can't be reached" | Network, DNS or time | Check the office network; wait a minute (the clock); the address is in the private profile. |
| The browser's "blocked by administrator" page | The page is not in `allowed_hosts` | Add the host to the private profile and build a new image. |
| A printer "has not answered yet" | The printer was asleep or off at start-up | Switch it on; the PC tries again every `printer_retry_seconds`. If it never works, check the printer's address (DHCP reservation) and that IPP is on in its settings. |

If several PCs fail after a switch, **roll back first**, then look for the cause.

## Private companion

The thin-client profile (the Desk address, the boot server's address, the printers' addresses and models), the boot
server's host name and folders, the test profile, and the release records are in the operations repository.
