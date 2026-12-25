# The Desk, sessions and the app's tokens (`portal-sso`)

The phone's side is on [sign-in and keys](../sign-in-and-keys.md). Guides: [the Desk](../../guides/desk-portal.md),
[sign-in](../../guides/sign-in.md). SOP: [sign-in check after a deploy](../../sop/sign-in-check-after-deploy.md).

## What it does for a person

They sign in once and reach every application from one bar; signing out in the Desk ends all of them.

## Entry files

`portal/sso.py` (sessions, sign-out), `portal/mobile.py` (the app's tokens), `portal/native_app.py`, `portal/guard.py`,
`portal/desk.py` (the top bar), `portal/app_access.py` (who sees which application), `portal/file_tabs.py`,
`portal/web_app.py`, `portal/push.py`, `portal/trace.py`, `portal/signin_name.py`; `www/place_holder.py` (an
application's place in the Desk).

## Server functions

`portal.sso.start_signin`, `portal.sso.callback`, `portal.sso.session_status`, `portal.sso.backchannel`,
`portal.sso.finish_logout`, `portal.mobile.check_access`, `portal.native_app.assetlinks`, `portal.desk.counts`.

## Records

None in its own folder; it reads `Native Sign-in Settings`, `Desk App Access`, `Desk Web Settings` and `Desk File Tab Settings`.

## Kept on the phone

Nothing beyond the app's sign-in.

## Roles

Everyone. Which applications a person sees is the admin's choice (P189); a hidden entry is not a right taken away.

## Rules that must not be broken

- The app's token lives only with the passkey session it came from (P134, P173).
- Sign-out is in one place: unsaved work first, then every application, then the sign-in service (P53).
- Framework code is extended through hooks, never edited.

## Tests

The files in `tests/portal`, `tests/test_logout_and_signin.py`, `tests/test_desk_signout.py`,
`tests/test_app_signin_return.py`, `tests/test_desk_top_bar.py`, `tests/test_desk_app_switch.py`,
`tests/test_desk_file_tabs.py`.

## What breaks if you change it

- **`sso.py` and `mobile.py`** run before every request, of the Desk and of every phone.
- **The return addresses:** they are registered with the sign-in service and named in the app's link file.
- **`place_holder.py`:** every application in the Desk opens through it.
