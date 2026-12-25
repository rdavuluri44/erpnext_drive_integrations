# A new module or feature: what changes together

One page to go through before and while building. Which work is taken up, and when, is in `AGENTS.md` ("Phone app: one
plan a week"); the way to production is in [releasing a change](../guides/operations-release-and-promotion.md).

## 1. Before the first line

- [ ] It is in the week's plan, with its P number, its scope and its screen texts.
- [ ] ERPNext, Frappe HR or a module of ours does not do it already.
- [ ] It has a home: a module of `modules.json`, or a new entry there with its paths, tests, README (the sections
      `tests/test_module_manifest.py` asks for) and `depends_on`.
- [ ] What it uses of other modules is covered by `depends_on`. Where that cannot be (it would make a circle, or a module
      would drag in much more than it needs), the crossing gets its line in `CROSSED` in that test: from, to, the file and a
      plain reason. Listed with a reason, never hidden.

## 2. A switch

- [ ] A new server module has a `hooks.py` and its name in the list of features in `erpnext_drive_integrations/hooks.py`; the
      site's `cloud_features` switches it. A feature is on unless switched off; one that must wait for a decision goes
      into `_OFF_UNLESS_ON`.
- [ ] A choice of the admin is a setting with a default and limits checked on save (`custom_hr/app_settings.py` for the
      phone app), never a number in the code. The admin console says of each one its topic and when a new value counts
      (`admin_board/setting_facts.py`; `tests/test_admin_console_settings.py` fails without it).
- [ ] A new settings page is in `PAGES` in `settings_fill.py`, or named there with the reason why not, so that an update never
      leaves its boxes empty (`tests/test_settings_fill.py`).
- [ ] Switched off, it is gone cleanly: no menu entry, and its calls answer that it is not available.

## 3. Who may use it

- [ ] Roles are asked for in one place (`custom_hr/access.py` for sites and HR), not written out in each function.
- [ ] Every function checks the person itself. What the app hides is comfort, not a check.
- [ ] Records that hold rights or settings have "Track Changes" on.
- [ ] Verify, approve and pay go through `presence.guard`, and the kind of decision has its entry in
      `custom_hr/presence_rules.py` ([approvals and alerts](approvals-and-alerts.md)).

## 4. The server's functions

- [ ] Writing functions take POST only and a `request_id`, and run through `request_log.once` (P157).
- [ ] An open function (no sign-in) has a rate limit and its exact path in the proxy's route file.
- [ ] A refusal has a code; the app decides by the code, the person reads the sentence.
- [ ] A message to a person goes through `notifications.service.notify`. If only the phone app can open what it is about, its
      reason is in `APP_ONLY` in `notifications/rules.py`, so that no link leads to a refusal.
- [ ] `custom_hr/API.md` says what the call takes and answers.
- [ ] A function the app does not name has its line in `tests/endpoint_classes.txt`.

## 5. The contract between app and server

- [ ] When a call, a field or a record of the contract changes, `custom_hr/contract.py` gets the new fingerprint, and the
      app's contract lists get it too (`tests/test_mobile_contract.py`).
- [ ] Decide and write down whether older app versions still work, or whether the oldest accepted version goes up.

## 6. The app

- [ ] Rules and their tests in `mobile-native/core`, without Android; then the client (`Server*.kt`); then the screen.
- [ ] The screen shows by the start answer (`Access.kt`), never by a role name guessed on the phone.
- [ ] Every new save has its row in `Outbox.kt`: kept, never kept, or asked about.
- [ ] A new signed call is in `SignedDecision.kt`, with a line in `ClockAheadPagesTest.kt` (a phone's clock that is ahead is said
      in the server's words, P372). If it names no document, so that the server refuses it late, it is also in `NO_LATE` there (or in
      `NOT_RESENT`, when it keeps no request ID on the server) and in the "No late resend" list of `custom_hr/API.md`
      (`tests/test_decision_windows.py` compares them).
- [ ] A page that shows pay or a person's amounts carries `NoErrorPicture` (`Parts.kt`), so that the report a test version sends
      by itself has no picture there (P388).
- [ ] Sent while locked: only if it may be, and then in all the places [work kept offline](offline-work.md) names.
- [ ] Anything new kept on the phone is sealed and is in the list at `Account.wipe`.
- [ ] A new library or model file: licence and source first, then `docs/open-source.json` and the app's licence page.

## 7. Written down in the same pull request

- [ ] The decision in `docs/decisions.md`, with its Where line; the guide or SOP that describes the workflow; the page here
      if it became wrong.
- [ ] `python tools/check_repository.py`, `python tools/check_client_identity.py`, `python tools/run_unit_tests.py`; for the
      app also `checkAll`.

## 8. Rolling out

- [ ] The test site first, with the tested commit written in the pull request (`AGENTS.md`).
- [ ] On phones in steps: the admin or a test person, then one site, then everyone it is for. Between two steps look at
      the reports and the refusals.
- [ ] Know the way back before each step: the switch, and what happens to work already kept on phones when it is off.
