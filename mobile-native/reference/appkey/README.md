# ERP Mobile's own passkey: a reference to adapt (P82)

**This is a reference implementation, not part of the app.** Nothing in `mobile-native/app` or `mobile-native/core`
uses it, the app's Gradle build does not include it, and it changes no screen. The app's developer reads it, takes
what fits and adapts it to the app's own screens, safe, network client and error texts. It was written by the owner's
AI agent (Claude) on 2 December 2026, after the owner made the app's own key the top priority; the developer stays
responsible for what goes into the app.

## Purpose

ERP Mobile signs in with a passkey that only ERP Mobile can make: a key in the phone's secure hardware, attested by
Android, unlocked by a strong biometric at every use, never synced. The sign-in service checks every point of that
(the rule and its contract are in the sign-in service's module, `integrations/authentik/app-keys/CONTRACT.md` and
`app_keys.py`, on the P82 and P173 branches until they are merged). Getting one byte wrong means a refused key and a
spent invitation, so this folder holds the client side **matched to the server's checker and proved against it**:
the same bytes, the same calls, the same counter rule.

What it covers, by the contract's sections:

| Contract | Here |
|---|---|
| 1. The key (EC P-256, SIGN, StrongBox or TEE, biometric at every use, invalidated by a new fingerprint, attestation challenge = SHA-256 of the client data) | `android/…/AndroidAuthenticator.kt` (`createKey`) |
| 2. Enrolment: client data, authenticator data (UP, UV, AT; BE and BS 0; AAGUID `3afe8bda-553a-4a9d-bf07-f7a98be90bd6`), the `android-key` attestation object, the second attestation step, `xak-flow-redirect` | `core/…/WebAuthn.kt`, `Cbor.kt`, `Enrolment.kt` |
| 3. Sign-in: the counter rule (odd: the app's own sign-in; even: a computer or another browser), the assertion signed with a `BiometricPrompt` `CryptoObject` | `Counter.kt`, `SignIn.kt` (`OwnSignIn` for 3a, `OtherDeviceSigner` for 3b), `AndroidAuthenticator.sign` |
| 3a. The flow calls: authorize, flow API, identification, the passkey, `xak-flow-redirect`, the code, the token exchange with PKCE | `SignIn.kt` (`OwnSignIn`) |
| 4. Refusal codes and what the app does on each | `Flow.kt` (`RefusalCode`, `FlowStop`) |
| 5.6 The invitation App Link `https://<ERP host>/erp-mobile-invite#itoken=…&flow=…` | `InviteLink.kt` |
| 9. Re-key (same flow, the old key replaced) and the tablet key (`erp-tablet-enrollment`, odd counter only) | `Enrolment.kt`, `Counter.kt` |
| The ERP's open sign-up calls `mobile_signup.request` and `status` (`custom_hr/API.md`, "Phone sign-up") | `Signup.kt` |

## Contents

```
reference/appkey/
  core/                     pure Kotlin (no Android, no library): runs and is tested on any computer
    src/main/kotlin/com/example/erp/appkey/
      Cbor.kt               the CBOR encoder WebAuthn needs (RFC 8949, CTAP2 canonical map order)
      Json.kt               a small strict JSON reader and writer (the app may use org.json instead)
      WebAuthn.kt           the sign-in service address, client data, authenticator data, COSE key,
                            attestation object, the answers to the flow stages
      Counter.kt            the odd/even counter rule, the key record, the counter that is stored before use
      Http.kt               the network interface (no redirects followed), the cookie jar, a plain HttpURLConnection client
      Flow.kt               authentik's flow executor API, refusal codes
      Enrolment.kt          the enrolment flow (phone and tablet, first key and re-key)
      SignIn.kt             3a the app's own sign-in; 3b signing for another device
      InviteLink.kt         the invitation App Link, taken apart against the app's own ERP host
      Signup.kt             mobile_signup.request and status
    src/test/kotlin/…       JVM unit tests and the cross-check's Kotlin half (CrossCheckVectors.kt)
  android/                  Android Keystore, BiometricPrompt, the key records file, the glue (AppKeys.kt)
  crosscheck/
    cross_check.py          feeds what the Kotlin code built to the sign-in service's own checker
    run.sh                  the tests and the cross-check in one command
  settings.gradle.kts, build.gradle.kts, */build.gradle.kts   a small build of its own, same versions as the app
```

**Package names.** The code uses `com.example.erp.appkey` (pure Kotlin) and `com.example.erp.app.appkey` (Android),
beside the app's `com.example.erp.core` and `com.example.erp.app`. The name the sign-in service checks is not a
source package but the **application ID** that Android writes into the attestation (`attestationApplicationId`): the
app's `erpAppId` build property, `in.unformat.erp` for our builds. (`in` is a reserved word in Kotlin, so
`in.unformat.erp` cannot be a Kotlin package without back-quotes; the app does not use it as one either.)

## Requirements

- The app as it is on `main`: Kotlin 2.2.10, the Android plugin 9.2.1, minSdk 28 (Android 9), compileSdk 37,
  `androidx.biometric:biometric:1.1.0` (already in the app). No new library: CBOR, JSON and DER are written here.
- The sign-in service with the app-keys rule (P82) and its device rules (P173), authentik 2026.8.7.
- A phone with hardware-backed keys, a locked bootloader and a strong biometric enrolled. An emulator's attestation
  is software-level and is refused by the service (`not-secure-hardware`).

## Reuse

### Wiring it in (for the developer)

1. **Move the parts:** the files of `core/src/main/kotlin/com/example/erp/appkey/` into `mobile-native/core` (they
   need nothing but the JDK), their tests into `core/src/test`, and the three files of `android/` into
   `mobile-native/app`. Keep the tests with them, and keep `crosscheck/` running against the server's checker in the
   app's checks.
2. **Network:** `UrlConnectionHttp` follows no redirect, speaks https only and keeps no cookies of its own; the app's
   `HttpTransport` style can replace it if it keeps those three properties. The flows need the redirects handed
   back, because every address is checked against the configured sign-in service before it is followed.
3. **Threads:** every call blocks (network and the fingerprint prompt). Run the flows on a background thread;
   `AndroidAuthenticator.sign` refuses the main thread and shows the prompt there itself.
4. **Configuration:** the sign-in address, the ERP address, the client ID and the return App Link come from the
   build (private `gradle.properties`, as `erpServer` today), never from a link or an answer. The enrolment runs
   against the configured sign-in service only; the invitation link gives nothing but `itoken` and `flow`.
5. **The invitation App Link:** an intent filter in the app's manifest for the ERP host and the path
   `/erp-mobile-invite`, with `android:autoVerify="true"` (the ERP host serves the app's `assetlinks.json`):
   ```xml
   <intent-filter android:autoVerify="true">
       <action android:name="android.intent.action.VIEW" />
       <category android:name="android.intent.category.DEFAULT" />
       <category android:name="android.intent.category.BROWSABLE" />
       <data android:scheme="https" android:host="${erpHost}" android:path="/erp-mobile-invite" />
   </intent-filter>
   ```
   `AppKeys.enrolFrom(intent)` takes the fragment apart; the token is never stored, logged or shown (an `Invitation`
   prints without it). The same parser reads `status`'s `invitation_url`.
6. **Storage:** `FileKeyRecords` keeps the key records in the no-backup folder, written atomically. A record has no
   secret (the private key never leaves the Keystore) but its counter must never come back from a backup: a restored,
   older number makes every sign-in fail. The app may keep the records in its safe instead.
7. **Tokens:** `OwnSignIn` ends with the token endpoint's answer; storing and renewing the tokens stays with the
   app's `SignIn`/`Account` code as today.

### The counter rule

Every assertion carries a signature counter above the last one the key sent (the service refuses one that does not
grow), and its parity tells the route (P173): **odd** when the app signs itself in on this device, **even** when it
signs for anything else (a computer by QR, Android's passkey-provider route, a browser on the same phone). The app
keeps the last number per key and steps to the smallest odd or even number above it (`CounterRule.next`):
0 → 1 (own) or 2 (other); 1 → 3 or 2; 2 → 3 or 4. `SignCounter.reserve` stores the number before it is used, so a
crash or a cancelled prompt only leaves a gap, never a repeat, and two sign-ins at once never share a number. A tablet
key is refused for another device before anything is signed (`tablet-not-for-qr` on the service). A new key (a
re-key) starts again at 0. 2³² sign-ins use a key up (`CounterExhausted`: re-key).

### What is not here

- **The QR transport itself** (3b on Android 9 to 13): being a FIDO "hybrid" authenticator for a computer's browser
  (the BLE advertisement and the tunnel) is a component of its own. `OtherDeviceSigner` is what it calls once it has
  the request: the relying party ID and the client data hash; it returns the authenticator data and signature.
- **Android 14's passkey provider** (`CredentialProviderService`): the same `OtherDeviceSigner` signs for it. Only a
  browser's request carries the sign-in host as origin; a native caller's `android:apk-key-hash:` origin is refused by
  authentik (CONTRACT.md section 3).
- The screens, texts and the heartbeat of the network rule (CONTRACT.md 8.5).

## Configuration

No settings of its own: every value here is fixed by the sign-in service's contract (the AAGUID, the flow slugs
`erp-mobile-enrollment` and `erp-tablet-enrollment`, the prompt field names, the counter rule, the 32-byte credential
ID, the scopes `openid email profile`). The deployment values (sign-in address, ERP address, client ID, return App
Link, application ID) are build properties of the app, set privately; this folder has placeholders only
(`sign-in.example.test`, `erp.example.test`).

## Tests

Two parts, both run by `crosscheck/run.sh`:

1. **JVM unit tests** (`core/src/test`, JUnit 4.13.2 as the app): the CBOR encoder against the examples of RFC 8949
   appendix A and the canonical order; JSON; the authenticator data byte by byte (registration and assertion); the
   COSE key; the attestation object, its signature and its chain (parsed by the JDK's own X.509 reader); the counter
   rule, its ends and concurrency; the invitation link; the enrolment and both sign-ins against a pretend sign-in
   service that checks every request (cookies, CSRF header, the second attestation step with the same bytes, refusal
   codes, a redirect off the service, a wrong `state`, PKCE); the sign-up calls.
2. **The cross-check with the server's own checker.** `CrossCheckVectors` builds registrations and sign-ins with the
   code above (a software key and a made-up attestation chain stand in for the Keystore, built exactly like the
   server's `testvectors.py`), and `cross_check.py` hands them to `app_keys.check_attestation`, the function the
   sign-in service runs, with that run's fake root as its only trusted root. It checks the verdicts (a genuine key
   accepted, ten cases in all, the bad ones refused with the right code), rebuilds the attestation object and the
   authenticator data with the server side's encoder and compares them **byte for byte**, verifies every sign-in's
   signature, flags and counter with `route_of` and `device_class`, and, when `py_webauthn` is installed
   (3.0.0, as in authentik 2026.8.7), runs authentik's own first-step checks too
   (`verify_registration_response` with the fake root, `verify_authentication_response` with the stored counter).

The fake root is made fresh at every run, lives only in a temporary folder outside the repository that the script
deletes, and the script checks that no JSON file of the repository names it (as `test_app_keys.py` does).

```sh
# with Gradle:
mobile-native/reference/appkey/crosscheck/run.sh --checker integrations/authentik/app-keys/app_keys.py
# without Gradle: a Kotlin 2.2.10 compiler and the two JUnit jars
KOTLIN_HOME=/path/to/kotlinc JUNIT_CP=/path/junit-4.13.2.jar:/path/hamcrest-core-1.3.jar \
    mobile-native/reference/appkey/crosscheck/run.sh --checker /path/to/app_keys.py --webauthn required
```

The Android part (`android/`) was type-checked with the Kotlin compiler against the Android 37 platform and
`androidx.biometric` 1.1.0, but **not built with Gradle, not linted and not run on a phone**: the Keystore,
StrongBox, the prompt and the real attestation need the trial phones. On a phone, check first that the service
accepts the enrolment (CONTRACT.md section 6, `inspect`), on Android 9 or 10 as well as on 11 and newer.

`tests/test_mobile_native_appkey_reference.py` (in the repository's Python tests) checks that this reference keeps to
the contract's fixed values and stays out of the app's build.

## Licenses

AGPL-3.0-or-later, like the repository. No code is copied from elsewhere. It uses the platform (JDK, Android
Keystore) and AndroidX Biometric (Apache-2.0, already in the app); the tests use JUnit 4 (EPL-1.0); the optional
cross-check uses py_webauthn (BSD-3-Clause) and the sign-in service's own `app_keys.py` and `testvectors.py` from this
repository, loaded in place, not copied.

Written with AI assistance (Claude, the owner's agent); reviewed and adapted by the app's developer before use.
