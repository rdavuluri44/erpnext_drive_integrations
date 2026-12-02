# App keys: the contract with the phone app and the ERP's sign-up service (P82)

What ERP Mobile must send so that its key is accepted, and what the ERP's approved sign-up must send so that the
app can enrol. The sign-in service checks every point below; anything else is refused. The rule itself is in
[README.md](README.md).

Values that differ per tier:

| | Test | Production |
|---|---|---|
| Sign-in host (the relying party ID) | the test sign-in host (given in the developer thread) | the production sign-in host |
| Allowed signing-certificate digest | the developer's debug key, `04:5D:37:92:56:5B:6E:46:84:40:07:C7:67:43:BC:58:CF:3B:B2:F9:6E:7D:37:CF:8F:A3:07:51:AD:E2:E9:ED` | the owner's release key (when it exists) |

## 1. The key, on the phone

- **AAGUID:** `3afe8bda-553a-4a9d-bf07-f7a98be90bd6` (ERP Mobile; fixed). It goes into the attested credential
  data of the authenticator data.
- **Made in Android Keystore**, in the secure hardware (StrongBox when the phone has it, else the TEE), generated on
  the phone (never imported), EC P-256 (`ES256`, COSE `alg` -7), purpose SIGN only.
- **A strong biometric at every use:** `setUserAuthenticationRequired(true)` with
  `setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)`, and
  `setInvalidatedByBiometricEnrollment(true)`. The attestation then shows the biometric as the only way to unlock the
  key and no time window; a key that a PIN or password can unlock, or that stays unlocked for a while, is refused.
- **Attestation challenge:** `setAttestationChallenge(SHA-256(clientDataJSON))` of this registration (below).
- **The phone:** locked bootloader and verified boot (Android's "green" state). A phone with an unlocked bootloader
  or a custom system is refused.
- **Never synced or exported:** the flags BE (backup eligible) and BS (backed up) are 0, always.
- **User verified:** the flags UP and UV are 1.

## 2. The enrollment flow

The app enrols in its own HTTP session (a fresh cookie jar), through authentik's flow API at
`https://<sign-in host>/api/v3/flows/executor/erp-mobile-enrollment/`, with `Accept: application/json`. Send back
the cookies the service sets; when it sets an `authentik_csrf` cookie, send its value as the `X-authentik-CSRF`
header on every POST.

1. **Open the invitation.**
   `GET .../erp-mobile-enrollment/?query=itoken%3D<invitation id>`.
   The answer is `{"component": "ak-stage-authenticator-webauthn", "registration": {...}}`, where `registration`
   holds the standard creation options: `rp.id` (the sign-in host), `user.id` (keep it: it is the user handle for
   sign-in), `user.name`, `challenge` (base64url), `pubKeyCredParams`, `authenticatorSelection`
   (`residentKey` and `userVerification` "required") and `attestation` "direct".
2. **Send the key.** Build `clientDataJSON` as UTF-8 JSON:
   `{"type":"webauthn.create","challenge":"<the challenge exactly as received>","origin":"https://<sign-in host>","crossOrigin":false}`.
   Keep these exact bytes: they are hashed into the key's attestation challenge and into the signature.
   - `authenticatorData`: SHA-256 of the sign-in host (rp ID hash), flags UP, UV and AT set (BE, BS 0; ED only with
     extensions), sign count 0, then the AAGUID, the credential ID length (2 bytes), the credential ID (32 random
     bytes recommended; 16 to 1023 allowed) and the public key as COSE EC2 (`{1: 2, 3: -7, -1: 1, -2: x, -3: y}`).
   - `attestationObject`: CBOR `{"fmt": "android-key", "attStmt": {"alg": -7, "sig": <signature>, "x5c": [<the key's
     certificate chain from KeyStore.getCertificateChain, leaf first, DER>]}, "authData": <authenticatorData>}`. The
     signature is ECDSA SHA-256 by the new key (after the biometric prompt) over `authenticatorData` followed by
     `SHA-256(clientDataJSON)`. Send the whole chain; the root may be left out.
   POST `{"component": "ak-stage-authenticator-webauthn", "response": {"id": "<credential ID, base64url>", "rawId":
   "<same>", "type": "public-key", "response": {"clientDataJSON": "<base64url>", "attestationObject": "<base64url>",
   "transports": ["internal"]}, "authenticatorAttachment": "platform", "clientExtensionResults": {}}}`.
   The answer is `{"component": "ak-stage-prompt", ...}` with two fields, `app_key_attestation_object` and
   `app_key_client_data`.
3. **Send the attestation again.** POST `{"component": "ak-stage-prompt", "app_key_attestation_object": "<the same
   attestationObject, base64url>", "app_key_client_data": "<the same clientDataJSON, base64url>"}`.
   The sign-in service keeps only part of the attestation, so this step lets it check all of it.
4. **Done:** the answer is `{"component": "xak-flow-redirect", ...}`. The key is recorded for the invited person,
   and the person's previous phone key is removed (one phone per person). The flow does not sign the app in: the
   app now signs in with the new key in the usual way (OpenID Connect with the passkey).

## 3. Signing in

The usual passkey sign-in, in the app or from a computer's browser through the phone. The assertion's flags UP and
UV are 1 and BE and BS 0; `userHandle` is the `user.id` from enrollment. The service checks that the key is the one
recorded at enrollment and that its certificate still meets today's settings (a removed signing digest stops it).

## 4. What errors look like

Every refusal is an answer `{"component": "ak-stage-access-denied", "error_message": "<CODE>: <text>"}`. The app
shows the text and acts on the code:

| Code | When | What the app does |
|---|---|---|
| `APP_KEY_INVITATION_REFUSED` | the invitation is not for this flow, not single use, expired, runs longer than allowed, was made by someone not allowed, has wrong fields, or names a person who does not exist, is not active or is in no approved group | stop; the person asks their administrator for a new approval |
| `APP_KEY_REFUSED` | the key or its attestation did not pass (any point of section 1, a challenge or origin mismatch, a certificate not from Google's roots or on its revocation list) | delete the local key; the service has deleted its copy. The invitation is spent: a new approval is needed |
| `APP_KEY_SIGNIN_REFUSED` | a sign-in with a key the rule does not accept, or without a passkey | offer enrollment again |
| `APP_KEY_PROVIDER_REFUSED` | a passkey made in another flow (for example the account settings) by a provider that is not accepted; it was deleted | none (not reached by the app) |

An unknown or already used invitation answers `ak-stage-access-denied` with authentik's own text ("Invalid
invite/invite not found"). If authentik itself refuses the key in step 2 (a bad signature, a chain that does not
reach Google's roots), step 2 answers `ak-stage-authenticator-webauthn` again with `response_errors`; after three
tries the flow is refused.

The exact reason (for example `wrong-signing-key`, `boot-state`, `biometric-not-required`, `challenge`) is not sent
to the app. It is in the sign-in service's event log (`custom_app_keys`), where the administrator (or, on test, we)
can read it.

## 5. The ERP's sign-up service: the invitation

After the project manager and the administrator have approved the person:

1. The person exists in the sign-in service: active, an internal account, user name and mail address set, and in an
   approved group. The flow never creates people.
2. Find the flow: `GET /api/v3/flows/instances/erp-mobile-enrollment/` (its `pk`).
3. Create the invitation: `POST /api/v3/stages/invitation/invitations/` with
   `{"name": "<unique, letters, digits and dashes>", "flow": "<pk>", "single_use": true, "expires": "<at most 24
   hours ahead, ISO 8601>", "fixed_data": {"username": "<the person's user name>", "email": "<their mail address>",
   "erp_signup_request": "<the ERP's sign-up request ID, at most 140 characters>"}}`. No other `fixed_data` fields.
   The answer's `pk` is the invitation id the app opens in step 1.
4. The account that calls this is an administrator or a member of the invitation issuers' group (portable name
   `App Key Invitation Issuers`), with permission to add and view invitations and to view flows. It uses an API
   token; the token stays on the ERP's server.
5. Hand the invitation id to the app over the app's own signed-in channel, never by chat or mail.

## 6. Outside this rule

- The administrators' recovery link (`ak create_recovery_key` on the server, then `/recovery/use-token/...`) signs
  an administrator in directly, without any flow. Only an administrator with access to the server can make one; it
  stays the backup door and is not used by the app.
- Federated sign-ins whose upstream sign-in service applies its own rule (listed in the deployment's profile).
- Apple Passwords, for members of the Apple exception group only, until the Apple version of the app exists.
