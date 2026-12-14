# Enrolling a company's thin clients

**Status:** draft, applies when built (P235) · **Owner of this SOP:** admin (the company's administrator) · **Last reviewed:** 13 December 2026

## Purpose

The Universal Client is one image for every company (guide `docs/guides/thin-clients.md`, section 8). Each PC learns
its company at its first start from the company's **enrolment code**, typed or read from a QR code. If the company has
not published its enrolment, a new PC cannot be set up; if the wrong code is used, the PC refuses it and nothing
changes. A person checks the code once and keeps the sheet, because no code can tell a PC which company it is in.

## Who

- **The company's administrator:** publishes the enrolment and keeps the sheet.
- **IT, or the person at the PC:** types the code or shows the QR code at the PC's first start.
- **An administrator of the private network:** approves the PC afterwards (unchanged; SOP thin-client image).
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
   - So the ERP's admin can read them too (owner, 14 December 2026): the operator puts the server and the code into
     the ERP site's deployment profile (`cloud_thinclient_enrolment`: `server`, `code`, exactly as step 1 printed them)
     and deploys. The admin's page **Thin clients waiting** then shows "Setting up a Universal Client" with both, and
     says whether the published `enrol.json` has that code. If it says "another code", stop: do not set up PCs until
     the code in the profile and the published enrolment agree (sign and publish again, or correct the profile).

### B. A new PC (IT or the person at the PC)

4. Start the PC from the stick (or set it up as usual: install, P218; erase and install, P233). The start screen shows
   the Unformat logo. Without a cable, choose the Wi-Fi network first.
5. The screen "Set up this Universal Client" opens. Type the **server address** and the **enrolment code** from the
   sheet and press "Set up"; or, with a USB camera plugged in, hold the sheet's QR code in front of it.
6. The page says "This PC now belongs to <company>. Getting its settings...". The company's logo appears and then the
   **approval code**.
7. Ask a private-network administrator to approve the code (SOP thin-client image, steps 8 and 9). The Desk opens.

### C. A PC that updated from an image built for its company

8. Nothing to do. After the update the PC starts as before; its support report says `enrolled: ... (migrated)`
   (`thinclient-enrol status`). If it shows the enrolment page instead, follow B with the company's code and report it
   (the earlier system did not pass its check).

## Checks

- Step 2: `enrol.json` opens at the address on the sheet.
- Step 6: the company's name on the page is the right company. If not, stop: the code or the address belongs to
  another company. Erase the PC (P233) and enrol it again with the right sheet.
- After step 7: the PC shows the Desk of this company.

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
| "does not belong to this server's company" | The code and the address are of different companies. Use one sheet. |
| "not signed by the company's key" or "logo does not match" | Stop. Tell the company's administrator: the published bundle was changed or signed with another key. Repeat A. |
| "already belongs to a company" | The PC is enrolled. To move it, erase it (P233) and enrol it again. |
| "nowhere to keep its enrolment" | Send the support report; the PC's vault could not be opened. |

## Private companion

The companies, their server addresses, codes and where their sheets are kept are in the private operations
repository, never here.
