# App passwords

**State:** built on 29 December 2026, not released. The texts of the alerts are proposals; the owner has not agreed them. Development is assisted by AI agents.

## 1. What it is for, and who uses it

The sign-in service can give an account an *app password*, a password for a program. Our people sign in with a passkey, so **app passwords are not for people**.
Our own service accounts may have one, by name.

| Role | Does |
|:--|:--|
| Administrator | reads the alert and acts ([SOP](../sop/app-password-alert.md)) |
| Operator | installs the rule, keeps the list of service accounts, checks it after an update |

## 2. Setting it up from scratch

1. Write the profile: the list of our service accounts that need an app password, the mode, the minutes
   ([tool](../../integrations/authentik/app-passwords/README.md)). The business system's own account stays off the list.
2. On the sign-in service: `plan`, `apply`, `check` (must be `[]`), `status`.
3. In the business system's site config: `cloud_app_passwords: true`; in mode `refuse`: `"refuse"`. It must say the same as the profile, or the daily check
   raises an alert.
4. **Check at the end:** within two minutes `/admin-alerts` shows "App passwords today" if there are any, and no alert that the rule is missing. Make an app
   password as a made-up test person: the alert and its mail come within about two minutes. Delete it.

**A new service account later:** make the account, put its name on the list, `apply`, and only then make its app password. One made before `apply`, also the
one that comes with the account, ends soon.

**Before an update of the sign-in service:** read whether it changes its table of tokens (`authentik_core_token`). If it does: `take_off`, update, `apply`. An
update that writes new values for all tokens would otherwise give a short end to those that were there. The site config line goes first and comes back last.

**An installation that already runs** takes the same steps. **The way back:** remove the site config line, then `take_off`.

## 3. The workflow

1. **Somebody makes an app password.** In mode `short` it ends after its minutes; in mode `refuse` it is not made.
2. **Within about two minutes** every administrator has a serious alert, also by mail: for whom, by whom, when, and when it ends. For our service accounts too.
   One alert for an account and an hour, with the number; an hour later a new one is mailed again.
3. The administrator follows the [SOP](../sop/app-password-alert.md).
4. **The alert closes by itself** at the next daily check after the app password has ended or is gone.
5. **Once a day** the business system makes one for its own account, looks that the rule holds and deletes it. That raises no alert.

**Exceptions**
- **Many accounts at once:** ten alerts, then one with the number of the rest. At most 100 are open.
- **Made in the sign-in service's own shell:** the alert says "the server". **No note of who did it:** "someone unknown".
- **An app password without its entry in the log**, or an entry that was deleted: told too.
  For an account with more than 20 app passwords only their number is compared.
- **More app passwords than can be told apart** (about a thousand): "App passwords are not being checked" after an hour.
- **The rule is gone:** a serious alert. It is tried again every hour.
- **The sign-in service gives no answer for an hour:** a serious alert.

## 4. The rules (logic)

| Rule | Who, when, why |
|:--|:--|
| An alert when anybody makes one: who and when, never the value | owner, 21 December 2026 (P360) |
| App passwords live only a short time | owner, 21 December 2026 (P360): "short lifetime". Five minutes is our default |
| Our service accounts keep theirs, by name | design, 29 December 2026: programs cannot use a passkey |
| Those that are there are listed once, none is removed | design, 29 December 2026: a person decides |
| Mode `refuse` | built, off. Not decided by the owner |
| One alert for an account and an hour, not for each app password | design, 29 December 2026: nobody can bury an alert under others, and a new one is still mailed |
| The list is compared with the log every minute | design, 29 December 2026: an alert does not hang on one entry |
| A new value for one that is there is never refused, it gets a short end | design, 29 December 2026: an update of the sign-in service must not stop |
| "App passwords today" closes after a week | design, 29 December 2026: it is a list, not a fault |
| A refused try raises no alert | design, 29 December 2026: nothing was opened |

## 5. In the code

| What | Where |
|:--|:--|
| The rule | `integrations/authentik/app-passwords/app_passwords.py`, a trigger in the sign-in service's database |
| Alerts, list, daily check | `erpnext_drive_integrations/custom_hr/app_passwords.py` (`tick`, every minute) |
| Codes in authentik's log | `APP_PASSWORDS_REFUSED`, `APP_PASSWORDS_TABLE_CHANGED` |
| Answers of `tick` | `off`, `done`, `not_read` |
| Register | AUTHENTIK-28 |

| Setting | Default | Range | Who |
|:--|:--|:--|:--|
| `cloud_app_passwords` (site config) | off | `true` (mode short), `"refuse"`, or absent | operator |
| `mode` (tool's profile) | `short` | `short`, `refuse` | operator, on the owner's word |
| `minutes` (tool's profile) | 5 | 1 to 60 | operator |
| `listed` (tool's profile) | nobody | names of service accounts | operator |

**Limit:** what an app password opened lives on until its own end, one hour by default.

## 6. SOPs and related guides

[An app password was made](../sop/app-password-alert.md) · [The admin's alert inbox](admin-alerts.md) · [Sign-in](sign-in.md)
