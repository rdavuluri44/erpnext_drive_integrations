# Work kept offline

Guide: [phone app](../guides/phone-app.md). SOPs: [phone app settings](../sop/phone-app-settings.md),
[own check-in](../sop/own-check-in.md), [team capture](../sop/team-capture.md).

## What it does for a person

They work without signal. What they save is kept on the phone and sent by itself when the signal is back, also while the
app is locked, once and only once. Lists they opened before can be read again for some hours.

## Entry files

- App, `core`: `Outbox.kt` (the rules, and a table that says for every call whether it is kept, never kept or asked
  about), `BackgroundSend.kt`, `Saver.kt`, `Requests.kt`, `ReadBack.kt`, `Recovery.kt`, `OfflineCopies.kt`,
  `TeamOffline.kt`, `Heartbeat.kt`, `Spread.kt` (phones do not all send at the same moment).
- App, Android: `OutboxStore.kt`, `SendJob.kt`, `SendSafe.kt`, `KeptCopies.kt`, `ProofPhotos.kt`, `AutoRecover.kt`,
  `PhoneBeat.kt`.
- Server, `custom_hr`: `request_log.py` (each request ID once), `late_save.py` (the age limit),
  `send_token.py` (what a locked phone may send).

## Server functions

- `custom_hr.api.request_status`: what became of a request ID.
- `custom_hr.api.send_token_issue`, `custom_hr.api.send_token_revoke`: the token for sending while locked.
- `custom_hr.api.phone_heartbeat`: when the phone was last heard of and what waits on it.
- What the token may call is the list `CALLS` in `custom_hr/send_token.py`; every other call refuses it.

## Records

`App Request` (each request ID with its first answer), `Phone Send Token`.

## Kept on the phone

The outbox in the sealed file, opened by the fingerprint. Beside it a second sealed file with its own key, without
fingerprint: only copies of what may be sent while locked and the send-only token (`SendSafe.kt`). Copies of lists for
reading, hidden when the offline limit has passed. A sign-out names what is not sent yet before it erases it (P370).

## Roles

The same for everyone. The phone's own check is not the last one: the server checks the person again when the work arrives.

## Rules that must not be broken

- One request ID per save, kept through every retry; the server carries it out once and repeats its first answer (P103, P157).
- Not so the five calls in `NOT_RESENT` (`SignedDecision.kt`): a zone's circle, its decision, its end and the zone settings, and
  joining the private network. The server keeps no first answer for them, so the app never sends them again; the person looks and
  does it anew, with a new fingerprint.
- A person is never asked to send again what the phone can send itself (P216).
- An answer that is lost is not a refusal: the item stays until the server says what became of it (P319).
- The exception to both: a change or decision that names no document is refused by the server after its first minutes. The app then
  asks what became of it, never sends it again, and never promises that it sends itself (22 December 2026).
- Every send of such a change is noted on the phone before it goes; one that cannot be noted is not sent.
- A late save carries the time it was made and has an age limit set by the admin (OUT-1).
- The send-only token takes only the calls in its list, and never verifies, approves or pays (BG-1b, BG-S4).
- A late save is signed by the phone's key when it is made (BG-S6).
- A database that was undone gives no "done" (22 December 2026).
- There is no offline web app: offline work is the phone app's (P23).

## Tests

`tests/test_request_ids.py`, `tests/test_late_saves.py`, `tests/test_send_token.py`, `tests/portal/test_native_app.py`
(the proxy's route has exactly the token's calls); in the app `OutboxTest.kt`, `OutboxStoreTest.kt`,
`KeptWorkTest.kt`, `LateChangesTest.kt`, `BackgroundSendTest.kt`, `SendJobTest.kt`, `SendSafeTest.kt`, `SaverTest.kt`, `OfflineCopiesTest.kt`,
`KeptCopiesTest.kt`, `HeartbeatTest.kt`.

## What breaks if you change it

- **A new save in the app** needs its row in the table in `Outbox.kt`, or nobody decided what happens without signal.
- **A new call for the locked phone** needs `CALLS`, the proxy's route `cloud-native-send-token` in
  `deployment/config/proxy/cloud-native-clients.yaml` and the app's own list, together.
- **The way an item is stored:** installed phones hold items in the old form; the new version must read them
  (`KeptWorkTest.kt` reads items kept by earlier versions).
- **A server function's meaning for the same fields:** work made days ago under the old meaning still arrives.
- **The answer's codes:** the app decides by them whether to send again, ask, or show the refusal. A phone's clock that is ahead
  has the code of a late signature with the reason `clock_ahead`; the app looks at the reason first (P372).
