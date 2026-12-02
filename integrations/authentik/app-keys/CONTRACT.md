# App keys: the contract with the phone app and the ERP's sign-up service (P82)

What ERP Mobile must send so that its key is accepted, and what the ERP's approved sign-up must send so that the
app can enrol. The sign-in service checks every point below; anything else is refused. The rule itself is in
[README.md](README.md).

In short: the **AAGUID** is `3afe8bda-553a-4a9d-bf07-f7a98be90bd6` (section 1); the **sign-up calls** are sections 2
and 5; the **sign-in calls** are section 3 (the app as its own client, and a computer through the phone); every
**refusal code** is in section 4; how to **see what was verified** is section 6.

Values that differ per tier:

| | Test | Production |
|---|---|---|
| Sign-in host (the relying party ID) | the test sign-in host (given in the developer thread) | the production sign-in host |
| Allowed signing-certificate digest | the developer's debug key, `04:5D:37:92:56:5B:6E:46:84:40:07:C7:67:43:BC:58:CF:3B:B2:F9:6E:7D:37:CF:8F:A3:07:51:AD:E2:E9:ED` | the owner's release key (when it exists) |

## 1. The key, on the phone

- **AAGUID:** `3afe8bda-553a-4a9d-bf07-f7a98be90bd6` (ERP Mobile; fixed). It goes into the attested credential
  data of the authenticator data.
- **Made in Android Keystore**, in the secure hardware: StrongBox when the phone has it, else the TEE; both are
  accepted (the attestation's security level must be TrustedEnvironment or StrongBox for both the attestation and
  KeyMint). A software-level attestation (an emulator, a phone without hardware-backed keys) is refused. Generated
  on the phone (never imported), EC P-256 (`ES256`, COSE `alg` -7), purpose SIGN only.
- **The certificate chain** must end in one of Google's hardware attestation roots. We trust every one authentik
  ships (py_webauthn 3.0.0 in authentik 2026.8.7: the RSA root in its three current certificates and the ECDSA "Key
  Attestation CA1"; the RSA certificate that expired in May 2026 is left out by py_webauthn), so factory-provisioned
  and remotely provisioned (RKP) chains both pass. No certificate of the chain may be on **Google's attestation
  revocation list** (`https://android.googleapis.com/attestation/status`, revoked or suspended). The sign-in service
  fetches the list at most once an hour and shares it between its processes; when Google cannot be reached it uses
  the last good copy for up to 24 hours and records that it did ("stale since ..." in the decision); with no usable
  copy it refuses the key (`revocation-list-unavailable`). It never accepts a key unchecked.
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

Every assertion: flags UP and UV 1, BE and BS 0; `userHandle` is the `user.id` from enrollment; a signature counter
that is 0 or grows. The service checks that the key is the one recorded at enrollment, that its certificate still
meets today's settings (a removed signing digest stops it), and that no certificate of the chain recorded at
enrollment has been revoked by Google since. If Google's list cannot be read at sign-in, the key (fully checked at
enrollment) is let through and the decision records "revocation-unchecked"; a deployment can make that strict.

**Origin and relying party.** authentik 2026.8.7 compares the client data's `origin` with its own address
(`https://<sign-in host>`, from the request) and the relying party ID with its own host name, at enrollment and at
sign-in. So whenever the app itself is the WebAuthn client (enrollment, and the app's own sign-in), it writes
`"origin": "https://<sign-in host>"` and uses the sign-in host as `rpId`. An App Link origin
(`android:apk-key-hash:<hash>`), which Credential Manager would give a native caller, is refused by authentik itself
before our rule runs; supporting it would need a change to authentik. This is safe because only the app can use the
key: the key, the biometric and the attestation tie it to ERP Mobile, not the origin string.

**3a. The app signs itself in** (every Android version; the only route on Android 9 to 13, where the app cannot be
the browser's passkey provider). The app runs the sign-in in its own HTTP session, without a browser:

1. `GET https://<sign-in host>/application/o/authorize/?client_id=<the app's client>&response_type=code&redirect_uri=
   <the app's return address>&scope=openid%20email%20profile&state=<random>&code_challenge=<S256 of a verifier>&
   code_challenge_method=S256`, without following redirects. The answer is a redirect to
   `/if/flow/<sign-in flow>/?next=...`; keep its query string.
2. `GET /api/v3/flows/executor/<sign-in flow>/?query=<that query string, URL-encoded>`: `ak-stage-identification`.
   POST `{"component": "ak-stage-identification", "uid_field": "<the person's user name>"}`.
3. The answer is `ak-stage-authenticator-validate`; its `device_challenges` holds one with `device_class` "webauthn"
   and `challenge` (`challenge`, `rpId`, `allowCredentials`, `userVerification` "required"). Build
   `clientDataJSON` `{"type":"webauthn.get","challenge":"<as received>","origin":"https://<sign-in host>",
   "crossOrigin":false}` and `authenticatorData` (rp ID hash, flags UP and UV, the counter), sign
   `authenticatorData` followed by `SHA-256(clientDataJSON)` with the key (biometric prompt), and POST
   `{"component": "ak-stage-authenticator-validate", "webauthn": {"id": "<credential ID>", "rawId": "<same>",
   "type": "public-key", "response": {"clientDataJSON": "...", "authenticatorData": "...", "signature": "...",
   "userHandle": "<user.id>"}}}` (base64url).
4. Accepted: `{"component": "xak-flow-redirect", "to": "/application/o/authorize/?..."}`. GET that address in the
   same session without following redirects: the answer redirects to the app's return address with `code`;
   exchange it at `/application/o/token/` with the PKCE verifier, as today.

**3b. A computer signs in through the phone.** The computer's browser runs WebAuthn with the phone (the app's own QR
route on every Android version, or Android 14's passkey provider); the browser builds `clientDataJSON` with its own
origin, which is the sign-in host. The app only signs, with the same key and flags.

## 4. What errors look like

Every refusal is an answer `{"component": "ak-stage-access-denied", "error_message": "<CODE>: <text>"}`. The app
shows the text and acts on the code:

| Code | When | What the app does |
|---|---|---|
| `APP_KEY_INVITATION_REFUSED` | the invitation is not for this flow, not single use, expired, runs longer than allowed, was made by someone not allowed, has wrong fields, names a person who does not exist, is not active or is in no approved group, or names an administrator and was not made by one | stop; the person asks their administrator for a new approval |
| `APP_KEY_REFUSED` | the key or its attestation did not pass (any point of section 1, a challenge or origin mismatch, a certificate not from Google's roots or on its revocation list) | delete the local key; the service has deleted its copy. The invitation is spent: a new approval is needed |
| `APP_KEY_SIGNIN_REFUSED` | a sign-in with a key the rule does not accept (not enrolled, its chain revoked by Google since, its signing digest no longer allowed), or without a passkey | offer enrollment again |
| `APP_KEY_PROVIDER_REFUSED` | a passkey made in another flow (for example the account settings) by a provider that is not accepted; it was deleted | none (not reached by the app) |

An unknown or already used invitation answers `ak-stage-access-denied` with authentik's own text ("Invalid
invite/invite not found"). If authentik itself refuses the key in step 2 (a bad signature, a chain that does not
reach Google's roots, an origin or relying party it does not expect), step 2 answers
`ak-stage-authenticator-webauthn` again with `response_errors` ("Registration failed. Please contact your
administrator."); after three tries the flow is refused. At sign-in, authentik's own refusals come back on
`ak-stage-authenticator-validate` with `response_errors` ("Invalid device", "Assertion failed", "Invalid device
type"); a person whose every key is of a refused provider gets `ak-stage-access-denied` with "No (allowed) MFA
authenticator configured." before the passkey step.

The exact reason (for example `wrong-signing-key`, `boot-state`, `biometric-not-required`, `challenge`,
`user-protected`, `revoked`) is not sent to the app. It is in the sign-in service's event log (`custom_app_keys`), where the administrator (or, on test, we)
can read it.

## 5. The ERP's sign-up service: the invitation and the enrolled key

(Agreed with the ERP side's sign-up, 2 December 2026.)

1. **The person exists** in the sign-in service: active, an internal account, user name and mail address set, and in
   an approved group. The flow never creates people. An administrator (a superuser, or a member of a protected group
   such as "authentik Admins") gets a phone key only through an invitation an administrator made; an issuing
   service's invitation for one is refused (`user-protected`).
2. **When:** the ERP creates the invitation at the app's first sign-up `status` call after both approvals, not at
   the approval itself, so it is fresh when the app uses it.
3. **Find the flow:** `GET /api/v3/flows/instances/erp-mobile-enrollment/` (its `pk`).
4. **Create it:** `POST /api/v3/stages/invitation/invitations/` with `{"name": "<unique: letters, digits and
   dashes>", "flow": "<pk>", "single_use": true, "expires": "<at most 24 hours ahead, ISO 8601>", "fixed_data":
   {"username": "<the person's user name>", "email": "<their mail address>", "erp_signup_request": "<the ERP's sign-up
   request ID, at most 140 characters>"}}`. No other `fixed_data` fields. The answer's `pk` is the token. The ERP
   keeps only the invitation's `name`, and finds it again with `GET /api/v3/stages/invitation/invitations/?name=<name>`
   (checked on 2026.8.7: exactly one result).
5. **The issuing account:** an administrator or a member of the invitation issuers' group (portable name
   `App Key Invitation Issuers`), with the permissions to add and view invitations, view flows, view people and view
   WebAuthn devices; its API token stays on the ERP's server.
6. **The link to the app:** `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment`, a
   verified App Link on the ERP's host (its `/.well-known/assetlinks.json` names the app). The token is in the
   fragment, which browsers and link previews never send to a server, and nothing spends it until the app runs the
   flow. ERP Mobile reads `itoken` from the fragment and runs section 2 with its own HTTP client at its own configured
   sign-in address, never one taken from the link. Never by chat or mail.
7. **A replacement phone:** when the new key is accepted, the flow removes the person's other ERP Mobile keys (every
   key with our AAGUID, and every key recorded as a phone key) in the same step. A key from an attempt that never
   finished (made but not accepted) is removed when the person's next invitation is opened. The ERP removes any key
   that is still left and alerts the admin if it cannot.
8. **Seeing that the key is enrolled:** an accepted key has our AAGUID **and** a signed record on the person:
   - `GET /api/v3/authenticators/admin/all/?user=<person pk>`: the person's keys; the WebAuthn ones have `type`
     `authentik_stages_authenticator_webauthn.WebAuthnDevice` (compare case-insensitively);
   - `GET /api/v3/authenticators/admin/webauthn/<pk>/`: its `aaguid` (the list above does not give the AAGUID of a
     key authentik does not know, which ours is); ours is `3afe8bda-553a-4a9d-bf07-f7a98be90bd6`, never all zeros;
   - `GET /api/v3/core/users/<person pk>/`: `attributes.app_keys` holds one entry per accepted key, keyed by the
     key's `pk`. A key with our AAGUID but no entry was made in a step the app did not finish, or outside the app's
     flow: it is **not** enrolled and cannot sign in.

## 6. Seeing what was verified

For a joint check on the test sign-in service (the developers and us):

- `configure_app_keys.sh <server container> <profile> inspect <user name>` (on the server) prints the person's keys:
  what authentik stored for each (AAGUID, the stored attestation certificate's subject, issuer and serial, and its
  Android extension: security level, package, signing digests, boot state, locked), the signed record, the rule's
  verdict on that key now, and the person's last ten decisions.
- Every decision is an authentik event `custom_app_keys` (admin interface, Events, with the person) and a line
  "app-keys decision" in the server's log, with the gate, the result and the reason code. An accepted enrollment
  also records the format (`android-key`), the chain's subjects, the trusted root it ends in (SHA-256), the security
  level, boot state, signing digests and how the revocation list was read.

## 7. Outside this rule

- The administrators' recovery link (`ak create_recovery_key` on the server, then `/recovery/use-token/...`) signs
  an administrator in directly, without any flow. Only an administrator with access to the server can make one; it
  stays the backup door and is not used by the app.
- Federated sign-ins whose upstream sign-in service applies its own rule (listed in the deployment's profile).
- Apple Passwords, for members of the Apple exception group only, until the Apple version of the app exists.
