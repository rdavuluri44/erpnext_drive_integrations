# App passwords are not for people (P360)

authentik lets an account have *app passwords*: a password of its own for a program. Our people sign in with a passkey, so they need none. `app_passwords.py`
installs one trigger on authentik's own table of tokens. The rule therefore holds for whatever stores a token, and stays after a restart, an update of authentik
and a restored backup.

| Mode | An app password of an account that is not on the list |
|:--|:--|
| `short` (default) | ends some minutes after it was made, whatever was asked for. No later change gives it more time |
| `refuse` | cannot be made. A new value for one that is there already gives it a short end |

In both modes:

- **Accounts on the list** (our own service accounts, by user name) keep theirs.
- **What was there before stays as it is.** It is only never given more time. A new value or a new account for it counts as a new app password.
- **Every new one leaves an entry** `custom_app_password` in authentik's event log: whose, when it ends; never the value or its name. The business system reads it
  and tells the administrators ([guide](../../../docs/guides/app-passwords.md)). A try that was refused leaves none.
- **Other tokens** (outposts, recovery links, the API) pass untouched.

## The profile (private; no secret)

```json
{"expect_base_url": "https://sso.example.com", "caller_group": "ERP callers",
 "mode": "short", "minutes": 5, "listed": ["backup-reader"]}
```

| Setting | Default | Allowed |
|:--|:--|:--|
| `expect_base_url` | none | this sign-in service's https address; on another one the tool stops |
| `caller_group` | none | the group of the business system's service account. It may read the list of tokens (no value) and the event log |
| `mode` | `short` | `short`, `refuse` |
| `minutes` | 5 | 1 to 60 |
| `listed` | nobody | user names of service accounts. Not the business system's own: it makes the daily check |

The settings stand in the profile and not in the admin panel, because they become part of the database's own text.

## Run it (operator, on the sign-in service's host, in `ak shell`)

1. `exec(open('/tmp/app_passwords.py').read())`, then `plan(profile)`: what it would change, and what stops it.
2. `apply(profile)`. Everything or nothing; it tries one app password by itself and throws it away. Another setting: change the profile, `apply` again.
3. `check(profile)` must be `[]`; `status(profile)` also lists every app password there is: whose, and until when.
4. **Undo:** `take_off(profile)`. authentik is then as it was; app passwords that were shortened stay short.

## Before and after an update of authentik

If the update changes the table `authentik_core_token`: `take_off` before it and `apply` after it. The trigger refuses nothing for a row that already is an app
password, so an update that rewrites them goes through; but new values would count as new app passwords, and those not on the list would end soon.

Afterwards run `check(profile)`. The trigger names no column in its definition, so an update can change the table. If it renames one the trigger reads, authentik starts and
works, but no new token of any kind can be stored (`APP_PASSWORDS_TABLE_CHANGED` in its log) until this tool is adapted or taken off. The daily check tells the
administrators.

| In authentik's log | Means |
|:--|:--|
| `APP_PASSWORDS_REFUSED` | mode `refuse`: somebody tried to make one |
| `APP_PASSWORDS_TABLE_CHANGED` | an update changed the table of tokens |

## Limits

- What an app password opened **lives on until its own end** (the application's access token, one hour by default).
- Whoever works on the database, or may run code inside authentik, can take the trigger off. That is noticed within a day, not prevented.

## Tests

`tests/test_app_passwords.py` (stand-ins). On a real authentik, `.github/workflows/full-rights-real.yml`: `test_native.py` (installed on an older release, updated to
the pinned one, every way of making one, a restart), `test_copy.sql` (a restored copy, a renamed column), `test_business_system.py` (the alert and the daily check).

Register entry: AUTHENTIK-28 (`docs/upstream-customizations.md`). Written with AI assistance (Claude).
