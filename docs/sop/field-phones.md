# Field attendance phones: registering, losing and replacing them

**Status:** in use on the test site; production with the first release · **Owner of this SOP:** HR · **Last
reviewed:** 1 December 2026 (P162)

## Purpose

A phone that marks attendance by face holds the faces of the workers it may mark. So only a proven, locked company
phone gets them, only for the sites its person works at, and a lost phone must be cut off at once (owner and
management, 30 November 2026: "without giving face data to a phone that could leak it").

## Who

- **Supervisors, engineers (also one who leads a team), HR Execs, the HR Head and the admin** may have a field
  attendance phone (owner, 1 December 2026). A **project manager never** gets face files, at any site.
- **HR Head** (HR Manager) or the **admin**: removes a phone and lifts a removal.
- **The admin:** keeps the app's signing-key fingerprint and package in the private profile ([native app
  link](native-app-link.md)).

## When

When a person starts marking, gets a new phone, loses one, or leaves the role.

## Steps

### A. A new field attendance phone

1. The person installs the company app (the download page, or the store build the owner names) and signs in.
2. The app asks the server for a one-time challenge and proves the phone with **Android hardware key attestation**:
   a locked bootloader, verified boot, our app's package and signing key, and Google's list of revoked keys. A phone
   that fails is refused and recorded, and gets no face data.
3. The phone then downloads the faces it needs, sealed to its own key: **only the faces of the sites the person works
   at** (owner, 1 December 2026); the HR Head and the admin get every site's. When the person's sites change, the
   phone's faces follow at its next download.

4. **Decisions only on the app's own screens** (owner, 11 December 2026 on #225, O3): every verify, approve and pay
   made on the phone is signed by the person's phone key with their fingerprint, from the app's own screens. A web
   page opened on the phone (the browser, or a page inside the app that is not one of its own screens) cannot sign
   and is refused. Signed approvals are switched on in production only when every decision screen is in the app.

### B. A lost or stolen phone

1. The person tells their project manager and HR **at once**.
2. The HR Head or the admin removes the phone (**Field Face Phone**, "Remove", with a reason). The removal applies to
   the person and to the phone's key: neither registers again until it is lifted.
3. The phone wipes its face data at its next contact, and after `days_without_contact_wipe` days without contact in
   any case (default 7, range 1 to 30, owner-only).
4. The sign-in keys and sessions are ended as in [leavers](leaver-offboarding.md) steps 2 and 7 (the phone part).
5. A new phone is registered as in A after the HR Head lifts the removal with a reason.

### C. A phone that has not synced

A phone that has not synced for `days_without_sync_stop` days (default **2**, range 1 to 3, owner-only) marks nobody,
by face or by hand, until it syncs: connect it and open the app. The default of 2 is the owner's (confirmed on
1 December 2026: "a site without signal needs a day of slack"; it replaced the first answer of 1 day).

### D. The role ends

When a person stops being a supervisor, engineer or HR Exec (or becomes a project manager anywhere), the phone's face
part is taken away at its next contact and by the daily check; marks it took before still reach the project manager
(owner, 1 December 2026, G4).

### E. "Update needed"

An app older than the site's minimum version (`mobile_minimum_app_version`) shows the page "Update the app": the
person taps "Update now" and the app updates itself (P384). An app from before P384 has no such button: install the newer
build by hand once. The server does not refuse calls by version; the admin raises the minimum when a release needs it.

### F. After the server was restored

The app notices a restored server by itself (the restore marker) and asks again about every save it holds; nothing
to do by hand.

## Checks

- Every active field attendance phone belongs to a person who still marks at a site.
- No removed phone is still active.
- The admin's alert inbox has no "revocation list too old" alert open (`attestation_list_max_days`, default 3).

## Record

The Field Face Phone record keeps the phone's state, who removed or lifted it, when and why (version history).

## When it goes wrong

- **The phone is refused at registration:** it is not a locked, original phone, or the app is not the company's
  build. Use a company phone with the company app.
- **"Revocation list too old":** the server cannot check phones; the admin looks at why the daily fetch failed. No
  phone registers until it works.
- **A removal was a mistake:** the HR Head lifts it with a reason; the phone registers again.

## Private companion

The app's package, its signing-key fingerprints and the list of company phones are in the private operations
repository.
