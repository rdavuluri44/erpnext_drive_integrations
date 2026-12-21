# Test reports from test phones, without a cable

**Server part built (P331; owner and the MD, 21 December 2026), not deployed.** The phone part (the debug build's
collector) is built by the developer's agent in its own pull request. Every text a tester sees (the "Test reporting
on" line in the app, and the notice testers are given) is still to be agreed by the owner: texts table pending.

## 1. What it is for, and who uses it

Until now a test phone had to be on a USB cable for the developer's agent to read the app's log and take screenshots.
With this, test phones keep the app installed and the agents read the same things in the background, with no cable
and no prompt to the tester, as the admins already do for thin clients ([thin clients](thin-clients.md): the
support report; [look inside a thin client](../sop/thin-client-look-inside.md)).

- **Testers:** use a test phone with the app's debug build, signed in as themselves on the **test site**. They are
  told once, at set-up, that the phone sends our app's logs and pictures of our app's screens to the admins
  ([SOP: test phone reports](../sop/test-phone-reports.md)).
- **The admin** (System Manager) and the agents working for the admins (signed in as an admin on the test site): read
  the reports, and may ask a phone for one now.
- **Nobody on production:** a production site takes no report and keeps none.

## 2. Setting it up from scratch (checklist)

1. The test site is a marked test copy: the deployment tier `test` (`CLOUD_DEPLOYMENT_TIER=test`) **and** the site
   config `cloud_test_copy: true` (set by `operations/bootstrap.configure` for the test tier). Without both, every call
   below answers `test_site_only`.
2. The app is migrated (`bench --site <site> migrate`): Phone App Settings gains the section "Test reports from test
   phones, test site only (P331)". The defaults suit; change them only if a report is too small or the disk too full
   (table in section 5).
3. Phone alerts work on the test site (the Firebase key, [phone alert key](../sop/phone-alert-key.md)), for "send now".
4. Each tester's phone has the debug build installed and is signed in once; the app registers it for alerts as usual.
5. The tester is told, once, what the phone sends ([SOP](../sop/test-phone-reports.md)); the exact words are the
   owner's to agree.
6. Check: an admin asks the tester's phone for a report (`send_now`) and finds it in the list (`reports`) a minute
   later.

## 3. The workflow

1. **After an error or a crash** in the debug build, the app sends a report by itself (`reason` `error` or `crash`).
2. **When asked:** an admin (or the developer's agent signed in as an admin) calls `send_now` for the tester. The
   server queues one data message of the kind `test_report` to that person's registered phone. It carries nothing but
   its kind: no text, no data, no command. The debug build answers with one read-only snapshot (`reason`
   `requested`). Nothing else can be asked of the phone: no other command, no settings change, no remote control.
3. **The report:** the app's own log lines (redacted on the phone: no tokens, cookies, passwords or invitation links),
   at most 2 MB, and pictures of our own app's screens, drawn from our own views. A screen the phone does not capture
   (for example one that shows a face, a key or a password) comes as `screen_state` `not_captured` with no picture;
   the server accepts that. Production's screenshot block (C23) stays as it is.
4. **The server** checks the report, redacts the log once more, and keeps it for the admins: at most 5 per phone (the
   oldest goes when a new one comes), for 14 days.
5. **The admin or the agent** lists the reports (`reports`), reads one (`report`: its description and the log as
   text), and opens its pictures or the log file (`report_file`).
6. **Clean-up:** a daily job deletes reports older than the keep days, and unfinished writes. On a site that is not
   the marked test site it deletes every report.

**Exceptions**

- A phone that sends too often (a crash loop): refused `report_rate_limited` above 6 an hour or 30 a day; nothing
  more is written until the next hour (day).
- A tester with no registered phone, or phone alerts not set up: `send_now` answers `no_phone` or `push_off`; ask
  the tester to open the app once, signed in.
- Asked twice within a minute: `too_soon`.

## 4. The rules (logic)

| Rule | Who decided, when | Why |
|---|---|---|
| Only the marked test site takes, keeps and serves reports: both locks, the tier `test` and `cloud_test_copy` | the MD, 21 December 2026 | a test tool must never run on production; the same pair as P38's restore |
| Signed-in callers only, no open call; a per-phone limit each hour and day; a size cap per log, picture and report | the MD, 21 December 2026 | a crash loop or a wrong build cannot fill the disk |
| Kept in a private folder outside `/files/` and `/private/files/`, readable by the admins only; deleted after 14 days | the MD, 21 December 2026 | as the sign-up photos (P229): no File, no route, no file permission can open it |
| Every answer is `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` | the MD, 21 December 2026 | a report is never kept by a cache or read as another type |
| "Send a report" is one fixed action: one read-only snapshot; the message carries nothing but its kind | owner and the MD, 21 December 2026 | no remote control of a phone |
| The message goes at normal priority | the MD, 21 December 2026; P158 (owner, 1 December 2026) | it shows nothing, and Android lowers an app that wakes the phone at high priority without showing anything, which would hurt real approval alerts |
| The phone keeps the collector in its debug build only and never captures sensitive screens | the MD, 21 December 2026 | the phone side's rule; the server accepts `not_captured` |
| The server redacts the log again | the owner's agent, 21 December 2026 (P331 server part, for both agents' review) | a slip on the phone does not keep a secret on the server |
| Not part of the app contract | the owner's agent, 21 December 2026 (P331 server part, for both agents' review) | only the debug build calls these, and only on the test site; no release app can be too old for them |

## 5. In the code

- `phone_app/test_reports.py`: the calls, the store, the clean-up and the response headers (`after_request`).
- `phone_app/test_report_rules.py`: the checks without Frappe, the redaction, the ceilings.
- `mobile_push/rules.py`: the kind `test_report` in `QUIET_KINDS` (normal priority, never collapsed, kept an hour).
- `custom_hr/app_settings.py`: the settings; `custom_hr/app_settings.test_tier` is the two-lock check.
- Store: `sites/<site>/private/test-phone-report/tr-<32 hex>/` with `report.json`, `log.txt`, `screen-<n>.<png|jpg|webp>`
  (folders 0700, files 0600). Not in `bench backup --with-files`.
- `hooks.py`: the daily `test_reports.clean_up`, outside the feature switch.

**Calls** (`/api/method/erpnext_drive_integrations.phone_app.test_reports.<name>`; full fields in
[the module README](../../erpnext_drive_integrations/phone_app/README.md)):

| Call | Who | Refusal codes |
|---|---|---|
| `upload` (POST, multipart: `meta`, one `log` file, zero or more `screen` files) | a signed-in app account | `test_site_only`, `not_available`, `not_signed_in`, `not_allowed`, `report_rate_limited`, `report_invalid`, `report_field_not_allowed`, `report_too_large`, `screen_invalid`, `request_id_mismatch` |
| `reports` (GET, optional `user`) | the admin | `test_site_only`, `not_signed_in`, `not_allowed` |
| `report` (GET, `name`) | the admin | as `reports`, and `not_found` |
| `report_file` (GET, `name`, `file`) | the admin | as `reports`, and `not_found` |
| `send_now` (POST, `user`) | the admin; at most 30 an hour per admin | as `reports`, and `not_found`, `no_phone`, `push_off`, `too_soon` |

**Settings** (Phone App Settings, section "Test reports from test phones"; the admin, System Manager; not sent to the
phone; changes are versioned like every Phone App Setting):

| Key | Default | Range |
|---|---|---|
| `test_report_keep_days` | 14 | 1 to 30 |
| `test_reports_kept_per_phone` | 5 | 1 to 20 |
| `test_report_log_kb` | 2048 | 64 to 2048 |
| `test_report_screen_kb` | 1024 | 64 to 4096 |
| `test_report_screens_max` | 5 | 0 to 10 |
| `test_report_total_kb` | 8192 | 512 to 16384 |
| `test_reports_per_hour` | 6 | 1 to 60 |
| `test_reports_per_day` | 30 | 1 to 500 |

**Fixed in code:** the ceilings (log 2 MB, picture 4 MB, 10 pictures, 16 MB a report, 30 days); one `send_now` per
phone a minute; 30 `send_now` an hour per admin; the two locks; the second redaction.

## 6. SOPs and related guides

- SOP: [test phone reports](../sop/test-phone-reports.md) (telling testers once; reading reports).
- Guides: [the phone app](phone-app.md), [notifications and phone alerts](notifications-and-phone-alerts.md),
  [the test site](operations-test-site.md), [thin clients](thin-clients.md).
- Work item: P331.
