# Refreshing the test site's data (G9)

**Status:** in use · **Owner of this SOP:** owner · **Last reviewed:** 25 December 2026

The workflow and its rules are in the guide [the test site](../guides/operations-test-site.md); the module is described
in [`docs/modules/test-refresh.md`](../modules/test-refresh.md).

## Purpose

The test site holds a scrambled copy of production: the last 60 days only, every personal detail replaced
irreversibly, documents as placeholders, no mail, and outbound mail, WhatsApp and payments off. It flows one way,
production to test. A refresh pauses production briefly, so it is done rarely and on purpose.

## Who

- **Owner,** or a System Manager on the test site whom the owner allows (`cloud_test_refresh_users`).

## When

Rarely: when tests need recent data. Never during a production release or the nightly backup.

*Draft, applies when P51 is built* (owner, 19 November 2026): pressing "Refresh data" no longer starts at once. The
request is queued for the window **8 pm to 8 am** (Asia/Kolkata): a request made before 8 pm waits for 8 pm; one made
inside the window runs at once, but only if it is expected to **finish by 8 am** (estimated from earlier runs plus a
margin), otherwise it waits for the next 8 pm. Repeated presses merge into one run; the page shows who asked, when it
will run, and its progress; a queued request can be cancelled. Until then, press it in the evening yourself.

## Steps

1. Tell the people using the test site: everything entered there is overwritten.
2. On the test Desk, open the refresh button and choose **Refresh data**.
3. Production copies its files while it runs, then the changes during a short pause (about 45 seconds). The copy is
   scrambled on production before anything leaves it.
4. The test worker validates the archive, restores it, and switches off outbound mail, webhooks, schedulers, API keys,
   sessions and provider credentials.
5. Watch the progress on the page until it shows the new time of the last successful refresh.
6. **The owner of the test site** (P398; built, not tried in a real refresh): the refresh drops production's record of the owner, the pauses, the master
   password and the recovery email. The owner is then the one named in the test site's own configuration (`custom_hr_owners`), else nobody. That person confirms
   again on their phone ([SOP](owner-setup-and-passing-on.md), A4 to A6) before anything about the owner is tested.

## Checks

- The page shows the new refresh time.
- The test site's owner is its own, never production's, and the administrators are the ones expected there.
- Testers can sign in; people outside "Testers" kept nothing but scrambled data.

## Record

The time of the refresh is kept on the test Desk; note it in the private handover.

## When it goes wrong

- **The refresh fails:** the worker refuses to touch services; read its status, fix the cause in the repository, and
  run it again.
- **Real data was entered on test:** it is overwritten at the next refresh and never flows back.
- **Never** restore test data into production.

## Private companion

The exporter's and worker's profiles are in the private operations repository.
