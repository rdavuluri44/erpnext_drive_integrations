# Cameras: who may watch, and the ERP's account on the recorder

**Status:** *draft, applies when built* (P87 stage 1 on the test site) · **Owner of this SOP:** admin ·
**Last reviewed:** 29 November 2026

## Purpose

The Cameras application on the Desk shows live view and recordings from the camera recorder (Frigate). Two things
are not enforced by code and rely on a person:

1. **Who may watch.** Anyone with the camera role sees every camera. Today that role is the administrators' role
   (owner, 29 November 2026: "admin for now"), so giving someone that role also gives them the cameras.
2. **The ERP's account on the recorder.** Frigate has no API keys, so the ERP signs in with an account of its own.
   It is made by hand in Frigate's user screen, and its password is kept in the ERP's site settings.

## Who

- **Owner:** decides who may watch.
- **Admin:** gives and removes the role; creates the recorder account and changes its password.
- **Operator:** puts the password into the ERP's site settings on the server (never through chat, mail or Git).

## When

- A person needs to watch, or no longer may (role change, leaver: see [leavers](leaver-offboarding.md)).
- A new recorder is set up, or the recorder account's password must change (yearly, after someone with access to
  it leaves, or when it may have been seen).

## Steps

### Give or remove camera access

1. Only on the owner's word. Note who asked and why.
2. Today camera access is the administrators' role in the ERP; giving it gives much more than cameras. Until a
   separate camera role exists, prefer not to give the role to someone who needs only the cameras: ask the owner.
3. Removing the role removes the Desk entry and every camera address at the person's next request (the ERP checks
   each one).

### Create the ERP's account on the recorder

1. In Frigate (over the private network only): **Settings → Users → Add user**. User name `erp_gateway`, role
   **viewer** (never admin). Generate the password in the password manager (at least 24 characters) and save it
   there as "Frigate: ERP account".
2. The operator writes it into the ERP's site settings `cloud_cameras.recorder_password` on the server (on the test
   site: the root-only file named by `test_cameras.password_file` in the test profile), without showing it.
3. Open **Cameras** on the Desk: the stills appear and one camera plays live.

### Change the recorder account's password

1. Change it in Frigate's user screen and in the password manager.
2. Write the new one into the site settings (step 2 above).
3. **Clear the ERP's cached recorder token** (`bench --site <site> execute frappe.cache().delete_value --args
   "['cloud_cameras_recorder_token']"`): Frigate keeps accepting a token it gave out until it expires, even after
   the password changed (register FRIGATE-1). The ERP signs in again at the next request.

## What is checked

- The recorder account's role is **viewer**, never admin.
- After any change: a person with the role sees the cameras; a person without it gets no Desk entry, and a camera
  address opened by hand answers 403.

## What is recorded and where

- Who was given or lost camera access, on whose word and when: the private operations records (handover or the
  work item), not in public.
- Recorder account created or password changed (date, by whom): the same place. Never the password.

## When it goes wrong

- **The page says the recorder cannot be reached:** check that the recorder is up and reachable from the ERP server
  on its private address, and that its account still signs in (a changed password not yet in the site settings).
  The ERP logs "Cameras: the ERP could not sign in to the recorder" without any value.
- **The password may have been seen:** change it at once (above) and tell the owner.
- **Someone saw cameras they should not:** remove the role, tell the owner, and record what they could see and for
  how long.

See the private companion for the recorder's address and the sites' camera names.
