# Enrolling a company's thin clients

**Status:** draft, applies when built (P235) · **Owner of this SOP:** admin (the company's administrator) · **Last reviewed:** 15 December 2026 (one code, and the reset)

## Purpose

The Universal Client is one image for every company (guide `docs/guides/thin-clients.md`, section 8). Since the one
code (15 December 2026) each PC learns its company at its first start from the **company server's address** typed
there, and keeps it only once the company's administrator **approves its one approval code**. If the company has not
published its enrolment, a new PC cannot be set up. The approval is the check: an administrator approves only a PC
that someone at the company is setting up now, and gives the code back by phone or on the page.
*Replaced 15 December 2026:* the enrolment code and its QR code typed at the PC. Sticks written from the 20261214
image still ask for them until they take the update, so the sheet with the code stays in use for those.

## Who

- **The company's administrator:** publishes the enrolment and keeps the sheet.
- **IT, or the person at the PC:** types the company server's address at the PC's first start (on a stick from the
  20261214 image: the address and the code) and reads the approval code to the administrator.
- **The company's administrator (private network):** approves the PC's code (SOP "Approving a thin client"); removes a
  reset PC's old node.
- **The operator (us):** builds and publishes the Universal image; never handles a company's keys.

## When

- **Once per company**, before its first Universal Client, and again whenever its settings key changes (the code
  changes with the key).
- **At every new PC or new stick**, and after a PC was erased (P233) or its vault was made anew (a stick moved to
  another PC; a Secure Boot change the seal did not survive; a weak PC at every start).
- **Not** for a PC that updated from an image built for its company: it takes its company by itself (check below).

## Steps

### A. The company's enrolment (the company's administrator, once)

1. On the computer where the company's settings are signed, with the current repository: run `sign_settings.py` as
   for every settings change (SOP thin-client image, "The signed settings file"). The profile must have `settings.url`,
   `settings.keyring_b64` (and its spare), `tailnet.login_server` and `update_url`. The run now also writes
   `enrol.json` and `enrol.json.sig`, checks the signature with the company's keyring, and prints
   `enrolment bundle signed ... server <address>, code <XXXX-XXXX-XXXX-XXXX-XXXX-XXXX>`.
   - If people will type another address than the settings address's host, add `--enrol-server <address>`.
   - "the signing key is not in settings.keyring_b64": the key used is not the company's settings key; nothing was
     published. Sign with the right key.
2. Publish `enrol.json` and `enrol.json.sig` with `settings.json` (the same folder on the settings server). Check from
   any browser that `https://<address>/thinclient/settings/enrol.json` opens.
3. The sheet: `enrolment.txt` (server, code and the QR code's text) and, when zxing-cpp is installed
   (`apt install zxing-cpp-tools`), `enrol-qr.svg`. Print the server, the code and the QR code on one page. To print it
   again later without signing: `sign_settings.py --profile <profile> --show-enrolment --out <folder>`.

### B. A new PC (IT or the person at the PC), one code (images from 15 December 2026 on)

4. Start the PC from the stick (or set it up as usual). Without a cable, choose the Wi-Fi network first. ("No network":
   as in step 4 below.)
5. The screen "Set up this Universal Client" opens. Type the **company server's address** (the private-network
   server, such as `vpn.example.com`) and press "Set up".
6. The screen "This PC needs your company administrator's approval" shows the address typed and **one approval code**.
   Check the address. Read the code to the company's administrator, who approves it (SOP "Approving a thin client").
   The PC joins, gets the company's settings and logo, and the Desk opens.
   - Wrong address: press "Type another address" while the PC waits, or restart the PC; nothing was kept.

### B (old). A new stick written from the 20261214 image (still asks for the code)

4. Start the PC from the stick (or set it up as usual: install, P218; erase and install, P233). The start screen shows
   the Unformat logo. Without a cable, choose the Wi-Fi network first.
   - If the enrolment page says **"No network"** (P248): plug in a network cable, or press **"Choose a Wi-Fi
     network"** and choose one; the Wi-Fi page comes back to the enrolment page. If it says "A USB Wi-Fi adapter was
     found but has no working driver: <USB ID>", use a cable and send the USB ID to the administrator (the support
     report has it too). If it says "This PC has no Wi-Fi card", use a cable or a USB Wi-Fi adapter.
5. The screen "Set up this Universal Client" opens. Type the **server address** and the **enrolment code** from the
   sheet and press "Set up"; or, with a USB camera plugged in, hold the sheet's QR code in front of it.
6. The page says "This PC now belongs to <company>. Getting its settings...". The company's logo appears and then the
   **approval code**.
7. Ask a private-network administrator to approve the code (SOP thin-client image, steps 8 and 9). The Desk opens.

### C. A PC that updated from an image built for its company

8. Nothing to do. After the update the PC starts as before; its support report says `enrolled: ... (migrated, earlier
   system verified ...)` or `(migrated, earlier system unverified ...)` (`thinclient-enrol status`). If it shows the
   enrolment page instead, follow B with the **private-network server's** address (not the ERP's address; on an
   image that still asks for it, also the code from the sheet), and report it (the earlier system did not pass its
   check). The PC stays the same private-network node: no new approval when it is the same server (with one code it
   joins with its saved approval and keeps the company at once). If nobody enrols it, it goes back to the version
   before after two starts.

### D. Reset this thin client (back to the first start)

9. Restart the PC; hold **Space** while the PC starts, press Enter on the one line that shows ("Started from: USB stick" or "Started from: this PC (installed thin client)"; on an old BIOS PC Space opens the menu at once). Choose **"Reset this thin client"** in the start menu (P296). From a thin-client stick
   the same reset of the thin client installed on that PC is **"Reset the installed thin client"**: the screens are
   the same, titled so.
10. The screen says what is removed (the company's settings and key, the PC's place in the private network, its logo)
    and what stays (the system, its updates, saved Wi-Fi networks). Type `RESET` and press Enter; anything else stops
    with nothing changed.
11. The PC restarts, removes the company and shows "Set up this Universal Client". Continue with B (address, approval).
12. The company's administrator removes the PC's old node on the control server (`headscale nodes list`, then delete
    the old one), as after an erase.

## Checks

- Step 2: `enrol.json` opens at the address on the sheet.
- Step 6: the company's name on the page is the right company. If not, stop: the code or the address belongs to
  another company. Erase the PC (P233) and enrol it again with the right sheet.
- After step 7 (or 6 with one code): the PC shows the Desk of this company. `thinclient-enrol status` in its support
  report says `enrolled: ... (approved) ...`.
- After a reset (D): the first-start page shows, and saved Wi-Fi networks still connect.

## Record

- The company's records (private companion): the date, the code, the server address and where the sheet is kept. The
  code is not a secret, but it belongs to the company: never in the public repository.
- The PC's own log keeps the enrolment (code, server, source: `enrolled` or `migrated`); the support report sends it.

## When it goes wrong

The page names the reason; the guide's section 8 lists each with what to do. In short:

| The page says | Do this |
|:--|:--|
| "has a typing mistake" / "has 24 letters and digits" | Type the code again from the sheet. Nothing was fetched. |
| "could not be reached" | Check the cable or Wi-Fi and the address. |
| "has no enrolment for thin clients" | The address is wrong, or step 2 was not done. |
| "is not the company's settings server" | The address is the ERP's (or another site's). Type the settings server's address from the sheet, or scan the QR code. |
| "does not belong to this server's company" | The code and the address are of different companies. Use one sheet. |
| "not signed by the company's key" or "logo does not match" | Stop. Tell the company's administrator: the published bundle was changed or signed with another key. Repeat A. |
| "already belongs to a company" | The PC is enrolled. To move it, erase it (P233) and enrol it again. |
| "nowhere to keep its enrolment" | Send the support report; the PC's vault could not be opened. |
| "sends its PCs to another private-network server" | The address is not the company's private-network server. Ask the administrator for that address. The company's administrator checks `tailnet.login_server` in its profile. |
| "The company's settings key changed while this PC waited" | Type the address again; a new approval follows. If it repeats, the company's administrator checks what is published. |
| The waiting screen shows no code after 2 minutes | The address answers but its private-network server does not: check the address, or type another one. |
| The wrong company's Desk after the approval | Reset the PC (D) and set it up with the right address; tell the administrator who approved it. |
| "No network" (P248) | Plug in a cable, or press "Choose a Wi-Fi network". An adapter "has no working driver: <USB ID>": use a cable and send the USB ID to the administrator. Nothing was fetched. |

## Private companion

The companies, their server addresses, codes and where their sheets are kept are in the private operations
repository, never here.
