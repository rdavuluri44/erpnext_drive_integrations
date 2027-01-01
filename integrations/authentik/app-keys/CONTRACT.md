# App keys: the contract with the phone app and the ERP's sign-up service (P82)

What ERP Mobile must send so that its key is accepted, and what the ERP's approved sign-up must send so that the
app can enrol. The sign-in service checks every point below; anything else is refused. The rule itself is in
[README.md](README.md).

In short: the **AAGUID** is `3afe8bda-553a-4a9d-bf07-f7a98be90bd6` (section 1); the **sign-up calls** are sections 2
and 5; the **sign-in calls** are section 3 (the app as its own client, and a computer through the phone); every
**refusal code** is in section 4; how to **see what was verified** is section 6. The devices of P172 (the server rules,
P173): the **ID-token claim** `unformat_device`, the **ERP's calls** (suspend, lift, end second devices) and the
**public key** for the ERP are section 8; **re-key and tablet invitations** are section 9.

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

**If the connection is lost during enrolment** (checked on authentik 2026.8.7's source and on the test service,
2 December 2026):

- **The invitation is spent when step 1 opens it** (authentik deletes a single-use invitation in its invitation
  step). The flow's progress lives in the flow session, that is, the app's cookie jar.
- **Same cookie jar, after a lost answer:** first `GET` the executor URL again (same query). It answers the step the
  flow is at, and the app acts on that answer, never on what it expected:
  - `ak-stage-prompt`: step 2 reached the service and the key is stored. Resend step 3 with **the same**
    `attestationObject` and `clientDataJSON`; the flow's challenge is still the one that key was made for. Tested.
  - `ak-stage-authenticator-webauthn`: step 2 never arrived. The answer carries a **new** challenge, so the app
    makes a new key for it (the attestation challenge is fixed when the key is generated), deletes the unsent one,
    and sends step 2 again.
  - `xak-flow-redirect`: step 3 was accepted and only its answer was lost; the key is enrolled. A sign-in with it
    (section 3) confirms it.
- **A new cookie jar (the app was closed, the session lost):** opening the same invitation answers
  `ak-stage-access-denied` "Invalid invite/invite not found". Tested. The person needs a new invitation from the ERP:
  - a first enrolment if they have no enrolled phone key;
  - a re-key (section 9) if they had one, which then still works, since nothing was replaced.
- **The half-enrolled key** (stored in step 2, never confirmed in step 3) has no record, so it can never sign in. The
  service deletes it when the person's next invitation is opened (tested), or at once if step 3 is refused. The app
  deletes its local copy whenever it starts over.

## 3. Signing in

Every assertion: flags UP and UV 1, BE and BS 0; **`userHandle`, when sent, must be the `user.id` received at
enrollment** (base64url, exactly as received; the developer's K16c). The app sends it on the phone. authentik 2026.8.7
does not compare it (it finds the key by its credential ID, and py_webauthn ignores the handle), so the sign-in
service checks it itself, for ERP Mobile keys: a policy on the passkey sign-in step reads the app's answer before the
step does, and a different handle (or one that is not a string) leaves the step out, so no passkey is verified and
the sign-in is refused with `APP_KEY_SIGNIN_REFUSED` (reason `user-handle`). **No handle is accepted** (missing, null
or an empty string; owner, 18 December 2026; until then it was refused as `user-handle-missing`): in the QR route the
computer's browser runs authentik's own flow page, which posts every assertion with `userHandle: null` whatever the
phone returned, so a required handle refused every QR sign-in. The signature, which authentik checks against the
stored key of the device found by its credential ID, already proves the key. The handle is not signed by the
key, so the check catches a key used for the wrong account or an app that lost its `user.id`; it proves nothing
against a client that copies the right one. Apple keys keep whatever Apple sends (not checked; not tested on a real
Apple device). A **signature counter
that grows at every sign-in and tells the route** (P173): **odd** when the app signs itself in on that device (3a),
**even** when it signs in a computer through the phone (3b). The app keeps the counter per key and sends the next odd
or even number above the last one it sent (authentik refuses a counter that does not grow). The counter is inside the
signed authenticator data, so the computer cannot change it; a sign-in with an even counter (or 0) is never a phone
sign-in. A **tablet key** (section 9) signs in only its own tablet: always odd; an even counter with a tablet key is
refused (`tablet-not-for-qr`). The class is taken from the counter of that very assertion, not from a later one.

**Until the app's developer confirms the counter rule**, the sign-in service does not read the counter (the profile
setting `counter_route` stays `off`): every sign-in with an app key is then `qr` (no verify, approve or pay anywhere)
and a tablet key cannot sign in. An app that simply counts 1, 2, 3 would otherwise have half of its computer sign-ins
taken for the phone. The developer confirms with a build that follows the rule; the operator then sets `parity`. The service checks that the key is the one recorded at enrollment, that its certificate still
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

   This direct redirect needs **implicit consent**: the provider's authorization flow has no steps. On test every
   OpenID provider, the ERP's (`test-erpnext`) included, uses `default-provider-authorization-implicit-consent` with
   no steps (checked 2 December 2026). The device rules' authorization check is a policy on that flow itself, not a
   step, so the redirect stays direct (tested: authorize answers the ERP's return address with a code at once).
   `configure_app_keys.sh check` names any provider whose authorization flow has steps. The app never sends
   `prompt=consent` (it would add a consent step). If the answer is instead a redirect to `/if/flow/<flow>/`, run
   that flow through the executor API as in step 2 until `xak-flow-redirect`.

**3b. A computer signs in through the phone.** The computer's browser runs WebAuthn with the phone (the app's own QR
route on every Android version, or Android 14's passkey provider); the browser builds `clientDataJSON` with its own
origin, which is the sign-in host. The app only signs, with the same key and flags, and an **even** counter. Whenever
the app answers a request that did not come from its own sign-in (the QR route, or Android's passkey-provider route,
also for a browser on the same phone), the counter is even: that sign-in is a second device.

## 4. What errors look like

Every refusal is an answer `{"component": "ak-stage-access-denied", "error_message": "<CODE>: <text>"}`. The app
shows the text and acts on the code:

| Code | When | What the app does |
|---|---|---|
| `APP_KEY_INVITATION_REFUSED` | the invitation is not for this flow, not single use, expired, runs longer than allowed, was made by someone not allowed, has wrong fields, names a person who does not exist, is not active or is in no approved group, or names an administrator and was not made by one | stop; the person asks their administrator for a new approval |
| `APP_KEY_REFUSED` | the key or its attestation did not pass (any point of section 1, a challenge or origin mismatch, a certificate not from Google's roots or on its revocation list) | delete the local key; the service has deleted its copy. The invitation is spent: a new approval is needed |
| `APP_KEY_SIGNIN_REFUSED` | a sign-in with a key the rule does not accept (not enrolled, its chain revoked by Google since, its signing digest no longer allowed), or without a passkey | offer enrollment again |
| `APP_KEY_PROVIDER_REFUSED` | a passkey made in another flow (for example the account settings) by a provider that is not accepted; it was deleted | none (not reached by the app) |
| `APP_KEY_SUSPENDED` | the person's keys are suspended (section 8), at sign-in or when an app asks the sign-in service for a sign-in | tell the person to ask HR or the administrator; keep the key |
| `APP_KEY_SESSION_REFUSED` | a second device's sign-in could not be limited (its 4 hours, or the end of the previous second device); it was ended | sign in again |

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
   service's invitation for one is refused (`user-protected`). Where nobody holds full rights in daily work, it is made
   in an approved window of them and counts also after the window has ended.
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
7. **A replacement phone** is a re-key (section 9): a first-enrolment invitation for a person who already has an
   enrolled phone key is refused (`already-enrolled`). When the new key is accepted, the flow removes the person's
   previous phone key (every key recorded as a phone key, and every key with our AAGUID that has no record) in the same
   step, and signs out every session that key made (the old phone, and computers it signed in). A recorded tablet key
   (section 9) stays. A key from an attempt that never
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

## 8. Devices: the ERP's interface (P173, the server rules of P172)

The rules are the owner's decision of 2 December 2026 (decision log, "Device and presence security", P172; SOPs
[second devices](../../../docs/sop/second-devices.md) and
[enrolment and re-keying](../../../docs/sop/app-key-enrolment-and-rekey.md)). This section is what the sign-in service
gives the ERP and what the ERP may ask of it.

### 8.1 The claim `unformat_device`

Every sign-in through the rule is given one device class, and the ERP's tokens carry it:

| Value | When |
|---|---|
| `phone` | the person's phone key, the app signing itself in on that phone (odd counter, section 3) |
| `tablet` | the person's admin-approved tablet key, the app signing itself in on that tablet (section 9) |
| `qr` | the phone key signing in another device: a computer by QR, or a browser through Android's passkey route (even counter) |
| `apple` | an Apple Passwords key of a member of the Apple exception group |

- **Where:** in the ID token and in the userinfo answer of the ERP's OpenID provider (the providers the profile names
  in `device_claim_providers`), under the scope `openid`, which every ERP sign-in asks for. A plain JSON string.
- **Absent** when the sign-in did not pass the rule: an exempt flow (on test: the federated staff sign-in), the
  administrators' recovery link, a refresh token whose sign-in session has ended, a sign-in made before P173; also
  for a suspended person, and for a second device whose sign-in has not been limited yet (8.4). The ERP
  treats an absent or unknown value as "not the phone" (recommended: a second device, no verify, approve or pay).
- **How it is set, and why a client cannot forge it:** the sign-in gate decides the class on the server, from the
  enrolled key's signed record (phone or tablet) and the signature counter inside the assertion the key signed; it
  writes the class into the flow's `auth_method_args`, which authentik copies into the login event it keeps inside
  the new sign-in session. The claim is read from that login event through the token's own session
  (`token.session`). Nothing a browser, the app or a computer sends is copied into the claim; the configuration check
  refuses another scope mapping of the provider that writes the same claim; the token is signed by the sign-in
  service, and the ERP verifies that signature as it does today.
- **Its sign-in time:** the standard `auth_time` claim is the time of that sign-in (the 4-hour cap runs from it).

### 8.2 The ERP's calls

The ERP's issuing service account (in the invitation issuers' group, portable name `App Key Invitation Issuers`)
calls the sign-in service through authentik's **access check of one application**, `app-keys-commands`. That
application has no provider and no launch address (it is in nobody's library); its only policy, `app-keys-command`,
does the work and checks the caller itself: only the ERP's service account may call, with its API token in
`Authorization: Bearer`, an active account of the type service account, in the invitation issuers' group and no
administrator. Any other caller, and any other evaluation of the application, is refused and changes nothing (`caller`).
An administrator, or a member of a protected group, is never suspended, lifted or signed out by a call
(`user-protected`): an administrator does that in the sign-in service itself. A suspension that an administrator wrote
into the person's attributes with `by_admin` is taken out there too (`suspension-by-admin`).
The application exists only once the full rule is applied (P82's phase `full`); before that a suspension could not
stop a sign-in.

1. **Find the person:** `GET /api/v3/core/users/?username=<user name>`: its `pk` (the account can view people).
2. **Call:** `GET /api/v3/core/applications/app-keys-commands/check_access/?person=<person pk>&action=<action>&reason=<why,
   1 to 280 characters>`, the API token in `Authorization: Bearer <token>`. (A `GET` with an effect: it is the one
   authentik endpoint that runs a policy for a non-administrator without a further right.) For example
   `.../check_access/?person=42&action=suspend&reason=on%20leave%20and%20active`.

| Action (the call in the ERP) | What it does |
|---|---|
| `suspend` (`suspend_key(user, reason)`) | records the suspension on the person (`attributes.app_keys_suspension`: since, reason, by), then ends every sign-in session of the person (back-channel logout to the ERP), every OAuth access, refresh and device token, every flow link and every app password and API token (an administrator's API tokens stay). From then on every sign-in with any of the person's keys is refused with `APP_KEY_SUSPENDED`, every app's sign-in through the service is refused, and no invitation (enrolment, re-key, tablet) is accepted for the person. Calling it again keeps the first record and ends any session again. |
| `lift_suspension` (`lift_suspension(user, reason)`) | removes the suspension: the keys work again. Sessions do not come back; the person signs in again. |
| `end_second_device_sessions` (`end_second_device_sessions(user)`, with a reason such as `network-mismatch` or `idle`) | ends the person's second-device sessions (`qr` and `tablet`) with their tokens; the phone's session and sessions outside the rule stay. |
| `end_other_sessions` (`end_other_sessions(user, reason)`; P183, the kill switch) | ends every sign-in session of the person that is not the phone's (`qr`, `tablet`, `apple`, and sessions outside the rule) with their tokens, so every application signs them out; and records `attributes.app_keys_tablet_blocked` (since, reason, by): from then a sign-in with the person's tablet key is refused (`tablet-blocked`). The phone's session stays. |
| `allow_tablet` (`allow_tablet(user, reason)`) | removes the tablet block: the tablet key signs in again. Sessions do not come back. |
| `status` (no reason) | writes the suspension and the person's sessions by class into the event log; the answer says only `passing`. |

**The answer** (HTTP 200): `{"passing": true, ...}` when the call was done, `{"passing": false, ...}` when it was
refused. The details (`APP_KEYS_OK {...}`, for example
`{"action": "suspend", "already": false, "sessions_ended": 2, ...}`, or `APP_KEYS_REFUSED <code>`) are not in the
answer: authentik shows a policy's messages to administrators only. They stand in the event log. The ERP reads
the result from `passing`, and the suspension itself on the person (`GET /api/v3/core/users/<pk>/`,
`attributes.app_keys_suspension`). Refusal codes, in the event log: `caller`, `command`, `reason`,
`user-not-allowed` (unknown person, or a service account), `user-protected`, `suspension-by-admin`. Every call is an
event `custom_app_keys` (gate `command`) with the caller, the person, the reason and the result.

**The rights:** none beyond the four of section 5 (add and view invitations, view flows, view people, view WebAuthn
devices). authentik lets any signed-in account run an application's access check for itself; the policy decides who
may act. (An earlier plan used the policy test API with `authentik_policies.view_policy`: on test, authentik 2026.8.7
answered every non-administrator with an error for an expression policy, "WrongAppError", so it was dropped and the
role removed.)

### 8.3 The phone key's public key, for the ERP

The ERP reads the public key of a person's enrolled phone key from the signed record on the person:
`GET /api/v3/core/users/<person pk>/`, `attributes.app_keys["<key pk>"]` where `kind` is `phone`:

- `public_key_spki`: SubjectPublicKeyInfo, DER, standard base64 (EC P-256), ready for `load_der_public_key`;
- `public_key_cose`: the same key as authentik stores it (COSE EC2, base64url);
- `credential_id`, `verified_at`, `purpose` (`enrol` or `rekey`).

The record's signed fields prove the key was enrolled through the app's flow (section 5.8); the two key fields sit
beside them (they do not decide a sign-in). The WebAuthn device API does not give the public key. A record written
before P173 has no key fields; it gains them at the next enrolment or re-key (none exist on test).

**Every signature by this key needs the person's strong biometric** (section 1: no time window). The app can therefore
sign what the person does (a check-in, an approval) but not a background heartbeat every 15 to 30 minutes. See 8.5.

### 8.4 Who does what

| Rule (P172) | Sign-in service | ERP |
|---|---|---|
| verify, approve and pay only on the phone | gives the class (8.1) | allows them only when `unformat_device` is `phone` |
| one second device at a time; the phone is never pushed out | a new `qr` or `tablet` sign-in ends the person's other `qr` and `tablet` sign-ins when it opens its first application (the ERP, straight after the login). A login that opens none, such as a computer's lock, ends nothing | ends its own older computer sessions itself (`portal/sso.py`) |
| a tablet key signs in only its own tablet | refuses a tablet key with an even counter | — |
| the kill switch (P183): every other session ends, the tablet stays blocked until the admin allows it | `end_other_sessions` ends everything but the phone and blocks the tablet key; `allow_tablet` lifts it | the phone's call, its own sessions and tokens, the record and the alert; the admin's `tablet_allow` |
| idle 15 to 60 minutes (default 30), owner-only setting | none: authentik 2026.8.7 has no idle timeout (only a session length per sign-in step) | enforces it on its second-device sessions, and on a timeout calls `end_second_device_sessions` so a silent sign-in cannot revive the session without the phone |
| hard cap 4 hours | a second device's sign-in session gets an absolute end 4 hours after the sign-in (also when the sign-in step's length is longer); the session gate does it right after the sign-in step and again at every app's sign-in (a browser that skips the request after the sign-in step is limited there, and has no claim until then); authentik then refuses the session, and removes it with back-channel logout within 5 minutes; the session's cookie no longer ends with the browser | caps its own second-device sessions at `auth_time` plus 4 hours |
| network rule (off by default, 15 to 30 minutes, default 15) | ends the second device on the ERP's call | the heartbeat, the comparison and the call (8.5) |
| absent or on leave but active: key suspended | refuses at every sign-in gate and at every app's sign-in, ends sessions and tokens, gives no claim, lifts on call | decides, calls `suspend` and `lift_suspension` |
| re-key after the face match and the PM's confirmation | takes the re-key invitation, replaces the old phone key (section 9) | decides, creates the invitation |

**Limit (owner's decision):** authentik keeps a session's refresh tokens when the session ends by itself (its 4 hours,
a sign-out, a new sign-in in the same browser): they only lose their link to it, and a refresh never checks the
session. The module deletes them when it ends a session itself (one second device, the ERP's calls, a suspension, a
replaced key). A refreshed token without its session carries no `unformat_device`, so the ERP is not affected; an app
that a computer was given offline access to (Drive, Mail, chat) can keep refreshing after the 4 hours, up to its own
refresh lifetime. Closing it means refusing offline access to second devices, or a periodic sweep.

### 8.5 The network rule: the split

The heartbeat endpoint, its interval and the comparison live in the ERP. When the setting is on and a second device's
address does not match the phone's last heartbeat, the ERP calls `end_second_device_sessions` with the reason
`network-mismatch`, and ends its own second-device session. Two points for the ERP's design:

- **Compare addresses the ERP sees** (the source address of the heartbeat and of the second device's requests, as the
  ERP's own proxy sets it, never a forwarded header the client sent), not an address the phone writes into the
  heartbeat: a reported address can be anything. The same public address proves the same internet exit, not that the
  phone is near: a hotspot counts (as decided), and so do a VPN or a shared office exit; a carrier's shared address or
  the phone on IPv6 while the computer is on IPv4 can give a false mismatch.
- **The heartbeat cannot be signed by the phone key every 15 minutes** (8.3: a fingerprint at every signature). It can
  be authenticated by the phone's own sign-in (a token whose `unformat_device` is `phone`; a bearer token can be
  replayed by whoever holds it, so bind it with DPoP, which authentik 2026.8.7 supports, using a Keystore key without
  the biometric), or by a second app key without the biometric, which the app would make and the sign-in service would
  have to enrol and check. Which one is the owner's choice; this module has no heartbeat key today. A re-key signs out
  the old phone's sessions, so an old phone's token stops with them.

## 9. Re-key and tablet invitations (P173)

Both use the invitation API of section 5 with the same issuing account, link form and checks (single use, at most
24 hours, the person exists, is active and internal, is not suspended).

- **Re-key** (after the ERP's decision: the live face match with a random cue and the project manager's confirmation).
  Flow `erp-mobile-enrollment`, `fixed_data` `{"username": ..., "email": ..., "erp_signup_request": "<the ERP's
  request ID, at most 140 characters>", "rekey": true}` (the JSON value `true`; agreed with the ERP side, 2 December
  2026). Refused for a person with no earlier enrolled phone key (`no-earlier-key`; the earlier key may already be
  gone from the phone). The app enrols exactly as in section 2; the new key replaces the person's phone key (the old
  one is removed in the same step, and every session it made is signed out) and its record says `purpose` `rekey`.
  A re-key is always online: the sign-in service checks the new key in full in the flow. Without `rekey`, a
  first-enrolment invitation for a person who has a phone key is refused (`already-enrolled`).
- **Tablet** (an executive's tablet, case by case, the admin's decision). Flow `erp-tablet-enrollment` (the same steps
  as the phone's), `fixed_data` `{"username": ..., "email": ..., "erp_tablet_request": "<the ERP's record of the admin's
  decision, at most 140 characters>", "tablet_reason": "<why, at most 280 characters>"}`; link
  `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-tablet-enrollment`. Only an administrator or a member
  of the tablet issuers' group (portable name `Tablet Key Invitation Issuers`, empty by default: the ERP's account is
  not in it unless the owner puts it there) may issue one. The person must already have an enrolled phone key. ERP
  Mobile on the tablet makes the key as on a phone (section 1); it is recorded as kind `tablet`, a new tablet key
  replaces the previous one (one tablet per person), and the phone key stays.
- Any other mix of fields, or a phone invitation used in the tablet flow (or the reverse), is refused
  (`APP_KEY_INVITATION_REFUSED`; reasons `invitation-fields`, `invitation-flow`, `invitation-issuer`, `no-phone-key`,
  `user-suspended`, `already-enrolled`, `no-earlier-key`).
