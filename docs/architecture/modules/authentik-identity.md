# The sign-in service's configuration (`authentik-identity`)

The app's side: [sign-in and keys](../sign-in-and-keys.md). Guides: [sign-in](../../guides/sign-in.md),
[inviting and onboarding](../../guides/invite-and-onboard.md). SOPs: [sign-in groups](../../sop/sign-in-groups.md),
[invite a user](../../sop/invite-a-user.md), [passkey providers](../../sop/passkey-providers-change.md).

## What it does for a person

One passkey opens every application. A new person gets it from an invitation, a lost one is replaced through recovery.

## Entry files

`integrations/authentik/configuration.json` (applications, providers, groups), `tools/authentik_blueprint.py` (writes the
service's blueprint), `integrations/authentik/invite-recovery` (invitations and recovery),
`integrations/authentik/identity-support`, `integrations/authentik/passkey-providers.json`, `tools/restore_identity.py`.

## Server functions

None in the business system. It calls the service through `custom_hr/signin_service.py` and `phone_app/signup_authentik.py`.

## Records

People, groups, passkeys and sessions, all in the sign-in service.

## Kept on the phone

The passkey ([sign-in and keys](../sign-in-and-keys.md)).

## Roles

Groups in the sign-in service open applications; roles in the business system decide what a person does there. The two are
separate ([roles and access](../../guides/roles-and-access.md)).

## Rules that must not be broken

- Access only through a passkey made from an invitation that is tied to one mail address (P49).
- Recovery only after the person was checked, and old keys go only when the new one works (P49, P96).
- The configuration comes from the repository; secrets stay in the private profile.

## Tests

`tests/test_signin_clients.py`, `tests/test_signin_settings.py`, `tests/test_invitation_configuration.py`,
`tests/test_invitation_page.py`, `tests/test_passkey_providers.py`, `tests/test_restore_identity.py`,
`tests/test_first_admin.py`.

## What breaks if you change it

- **A provider's client or return address:** that application's sign-in, in the browser or on the phone.
- **A claim** (what the service says about a person): the other applications know the person by it, and the business system
  the device too.
- **A flow's name:** the invitation service and the app's sign-up call flows by name.
