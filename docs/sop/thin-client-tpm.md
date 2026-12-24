# A thin client's TPM: reading it, taking its trust away, registering a release's starts

**Status:** draft, applies when built (P366 steps 1-4, the thin-client update after 24 December 2026) · **Owner of
this SOP:** admin · **Last reviewed:** 24 December 2026

## Purpose

After the admin approves a PC once, its TPM proves it at every later start (P366; owner, 23 December 2026: "steps 3
and 4 on from day 1 / we do this way"): no repeat approval after an update, a reinstall, an expired or moved stick or
a Secure Boot update, and its private-network key renews itself before sign-in. A person still does three things no
code does: reads a PC's TPM (step 1), takes a PC's trust away when it is lost, stolen, sold or repaired, and registers
each released version's starts so proofs pass. Workflow and rules: guide [Thin clients](../guides/thin-clients.md),
section 27.

## Who

- **The admin** (System Manager): reads a TPM, blocks or removes a pin, registers a release's starts.
- **The owner**: the two switches `thinclient_tpm_self_approve` and `thinclient_tpm_renew` (Phone App Settings).

## When

- Step 1: on each kind of PC we use, before relying on it (maker, firmware TPM or chip, maker's certificate).
- A PC lost, stolen, sold, given away, sent for repair (a new mainboard or TPM), or doubted.
- Every thin-client release, when it is published.
- A PC's record says **Pinned by key** with `unknown_maker` and its TPM is from one of our makers: the makers'
  certificates are refreshed (D).

## Steps

### A. Reading a PC's TPM (step 1)

1. Over SSH (SOP [Looking inside a thin client](thin-client-look-inside.md)), run `sudo thinclient-tpm report`. It
   changes nothing.
2. Record the maker, the firmware TPM or chip, whether the maker's EK certificate is there and the start programs, in
   the private records for that kind of PC.

### B. Taking a PC's trust away

1. Open **Thin Client TPM** in the Desk and find the PC by its node name or its six TPM characters.
2. Set **State** to **Blocked** and save. That PC never approves itself again; its next approval waits for the admin.
   Or remove the thin client on the Devices page: that drops the pin and its node together.
3. Do not remove or expire the node only on the control server's command line: the ERP does not see that, and the pin
   stays. Block the pin as in step 2 as well.

### C. Registering a release's starts

1. When a version is released, run `python3 integrations/thinclient/release_starts.py <release folder> --out
   starts.json` on the release's files.
2. In the ERP site: `bench --site <site> execute erpnext_drive_integrations.private_network.tpm.register_released_start
   --kwargs "{'start': open('starts.json').read()}"`, or let the release script do it.
3. Check **Thin Client Released Start** lists the version. Until it does, every PC on that version shows the approval
   page after an update, as today.

### D. Refreshing the makers' certificates

1. Download Microsoft's bundle of TPM makers' certificates (`TrustedTpm.cab`, address in
   `erpnext_drive_integrations/private_network/tpm_roots/SOURCES.md`) and record its SHA-256.
2. Replace the five makers' folders in `tpm_roots/` with the bundle's, regenerate `SHA256SUMS`, update `SOURCES.md`,
   and run `tests/test_thinclient_tpm_makers.py`; through a pull request, like any change.
3. Records already approved keep what they say; a TPM approved again is checked anew.

## Checks

- The weekly line in the admins' alert inbox: counts by result, and how many approved TPMs are trusted by their
  maker's certificate and how many are pinned by key. Many `start_*` refusals after a release mean step C was
  missed; `tpm_other_name` or `tpm_blocked` deserve a look at that PC.
- Each proof is an Activity Log row "Thin client TPM proof: <result>: <name>".

## Record

- Step A's readings and every block (which PC, why, who, when) go in the private records.

## When it goes wrong

- **A PC its TPM approved shows the approval page:** see its Activity Log row for the reason (guide section 27's
  codes). Approve it as today (SOP [Approving a thin client](thin-client-approval.md)); a known TPM's pin is renewed by
  that approval.
- **A PC whose TPM was replaced** (repair): it is a new TPM; the admin approves it once, and the old pin is removed.

## Private companion

Which PCs were read and their results: the private records.
