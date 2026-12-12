# Sign a phone app release with the owner's key

**Status:** draft, applies when built (P228) · **Owner of this SOP:** owner · **Last reviewed:** 12 December 2026

## Purpose

Android installs an update only when it is signed with the same key as the app already on the phone. Whoever holds
that key decides who can update the app on every phone. So the release key is the owner's and is kept in one place,
the owner's password manager (owner, 12 December 2026). It never goes to a developer's computer, a build machine,
the test or production server, or GitHub. If it were lost, no installed app could be updated again: every phone would
have to remove the app and install a new one. If it leaked, anyone could publish an "update".

Release builds come from the private repository's own automatic build, from a commit on the public `main`, never
from a person's computer. Developers' computers make test builds only. The owner signs on their own computer with
`tools/sign_app_release.sh`, which refuses a file that is not the one the build recorded or a commit that is not on
`main`.

## Who

- **Owner:** makes the key once, keeps it, starts the release build, signs.
- **Operator or developer:** says which `main` commit is ready, and checks the signed file afterwards
  ([app release](app-release.md)).

## When

- **Once:** making the key (part A), before the first release.
- **Every release:** parts B and C.
- **Once a year:** part D, the backup check.

## A. Make the release key (once)

On the owner's computer, with a JDK 17 (`keytool` is part of it):

1. Make the key store in a new folder outside every repository and synced folder:

   ```
   keytool -genkeypair -keystore app-release.p12 -storetype PKCS12 -alias release -keyalg RSA -keysize 4096 -validity 10950 -dname "CN=<the publisher name>"
   ```

   It asks for a password: a long random one from the password manager's generator. RSA 4096 and 30 years
   (10,950 days): Android never lets an app change its key without the old one, so the key must outlive the app.
2. In the password manager, make one item **"App release signing key"**: the password in its password field, the file
   `app-release.p12` as its attachment, and a field `alias` with the value `release`.
3. Make an offline backup of the same item (an encrypted export of that item kept on a USB stick in a safe place, or
   the password manager's own offline copy), and record where it is in the private companion.
4. Read the certificate's SHA-256 fingerprint (public, not secret):

   ```
   keytool -list -v -keystore app-release.p12 -alias release
   ```

   Give it to the operator for the app link ([native app link](native-app-link.md): the new fingerprint is added on
   every site), for production's attestation setting (the face phones check the app's signer), and for the app
   release check (`checkSignedApk -PsigningCertSha256=...`).
5. Delete `app-release.p12` and its folder from the computer. Only the password manager and the offline backup keep it.

## B. Build the release (every release)

1. In the private repository, **Actions → App release build (P228) → Run workflow**: the full commit id on `main`,
   "Production release" ticked. It refuses a commit that is not on `main`, missing production values and a `-test`
   version.
2. Note the run's number. Its summary shows the version, the commit and the SHA-256 of the unsigned file.

## C. Sign it (every release)

On the owner's computer, in Git Bash (Windows) or a terminal, with the Android SDK build-tools installed and
`ANDROID_BUILD_TOOLS` set to their folder:

1. Unlock the password manager's command line for this window only. With Bitwarden:
   `export BW_SESSION="$(bw unlock --raw)"`.
2. From a checkout of the public repository on `main`:

   ```
   tools/sign_app_release.sh --run <run number> --repo <private repository> --bitwarden "App release signing key"
   ```

   With another password manager: save the attachment to a file, sign with `--keystore <file> --alias release` (the
   password is asked without showing it), then delete the file.
3. The script downloads the build, checks its SHA-256 and that the commit is on `main`, takes the key for this run
   only, aligns, signs (APK signature scheme v3, which every phone from Android 9 reads; apksigner adds v2 only
   when an app supports older phones), checks the signature and prints:
   - the signed file's name (`app-<version>-<commit>-signed.apk`);
   - the **signer SHA-256**, which must be the release key's fingerprint from part A;
   - the **file SHA-256**, which goes to the download page.
4. Lock the password manager again (`bw lock`).
5. Hand the signed file and its file SHA-256 to the admin for the download page ([app release](app-release.md)).

## D. Backup check (yearly, and at the quarterly recovery check when convenient)

Sign a test build with the offline backup instead of the password manager (part C with `--keystore` and
`--not-a-release`): the signer SHA-256 must be the same as part A's. Then delete the copy.

## Checks

- The signer SHA-256 printed is the release key's, character for character.
- The script said nothing about `REFUSED`, and the signed file's version has no `-test`.
- No copy of the key store is left on the computer (the script deletes its own; delete any you saved).

## Record

In the private release record: the version, the commit, the build run, the signer SHA-256 and the file SHA-256, who
signed and when. Never the password or the key.

## When it goes wrong

- **`REFUSED: ... not on ... main`:** the build was made from a branch or an old commit. Build again from `main`.
- **`REFUSED: the APK's SHA-256 is not the one recorded`:** the download was damaged or changed. Download again; if
  it repeats, stop and tell the operator.
- **Wrong signer SHA-256:** the wrong key was used. Do not publish the file; sign again with the right item.
- **The key may have leaked** (a copy left on a shared computer, the password seen): tell the operator at once. The
  key cannot be replaced without the phones noticing: plan a key rotation (Android's APK signature scheme v3 lets the
  old key vouch for a new one) and a new release, and add the new fingerprint to every site.
- **The key is lost and the backup too:** the installed apps can no longer be updated. Every phone removes the app and
  installs a new one signed with a new key (part A again).

## Private companion

Where the offline backup is kept, the private repository's name, and the release records.
