# Alerts to the phone (`mobile-push`)

Guide: [notifications and phone alerts](../../guides/notifications-and-phone-alerts.md). SOP:
[phone alert key](../../sop/phone-alert-key.md), [the phone alert watch](../../sop/admin-alerts-and-daily-checks.md). The whole way: [approvals and alerts](../approvals-and-alerts.md).

## What it does for a person

The phone gets its alert also when the app is closed, and again when the network was away. When alerts are stuck on the server,
the admin is told within minutes.

## Entry files

`mobile_push/sender.py` (sending, tries, the watchdog), `mobile_push/rules.py` (what a message may hold),
`mobile_push/api.py`, `mobile_push/events.py`; in the app `AlertCenter.kt` and `Alerts.kt`. The watch outside the scheduler:
`mobile_push/alert_watch.py`, started every 5 minutes on the server by `tools/alert_watch_host.py`
(`deployment/alert-watch.service.example`, `deployment/alert-watch.timer.example`). `events.py` follows every save of a User and
a Field Site and tells the person whose role, account or place in a team changed (P396).

## Server functions

`mobile_push.api.register_device`, `mobile_push.api.unregister_device`. Not open to the app, only for the server itself:
`mobile_push.alert_watch.check`, `mobile_push.alert_watch.retire`.

## Records

`Mobile Device` (one phone per person), `Mobile Push Send` (what is still being tried), `Native Sign-in Settings`,
`App Request Trace`.

## Kept on the phone

Its push address and the marks of the alerts shown.

## Roles

Each person for their own phone; the records are the admin's.

## Rules that must not be broken

- Data only: the app writes every word (P50, P108).
- A message holds a sort, a mark and a few short fields; anything else is dropped (P108).
- Only Google's "unregistered" removes a phone; no other error does (P158).
- `access_changed` carries nothing but its kind and gives nothing: the app asks the server what the person may do (P396).
- An account that is switched off gets that one alert last; its phone is off with the save itself, so no other reaches it (P396).
- Every try of one alert has the same alert ID, so the phone shows it once (P299).
- A try goes to the person's phone of today, not to the one of the first try (P352).
- The watch needs no scheduler, no worker and no mail queue, and one problem is one alert and one mail (P351).
- A scheduler switched off on purpose is not called stuck; after 2 hours the admin gets one warning (P351).

## Tests

`tests/test_mobile_push.py`, `tests/test_mobile_push_behaviour.py`, `tests/test_alert_watch_host.py`, `tests/test_access_changed.py`; in the app `AlertCenterTest.kt`, `AlertsTest.kt`.

## What breaks if you change it

- **A message's fields:** they are part of the contract, and installed apps read them.
- **`queue` or the job's names:** alerts wait behind other work or are sent twice, and the watch looks for the jobs by name.
- **The two watches know each other:** while the one outside the scheduler has its alert open, `watchdog` in `sender.py` gives
  only a warning, and it says when the other has stopped.
- **`Mobile Device`:** the notification service asks it whether a person has a phone, and mails them if not.
