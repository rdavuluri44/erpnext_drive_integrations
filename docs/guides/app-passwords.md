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
3. In the business system's site config: `cloud_app_passwords: true`.
4. **Check at the end:** within two minutes `/admin-alerts` shows "App passwords today" if there are any, and no alert that the rule is missing. Make an app
   password as a made-up test person: the alert and its mail come within about two minutes. Delete it.

**An installation that already runs** takes the same steps. **The way back:** remove the site config line, then `take_off`.

## 3. The workflow

1. **Somebody makes an app password.** In mode `short` it ends after its minutes; in mode `refuse` it is not made.
2. **Within about two minutes** every administrator has a serious alert, also by mail: for whom, by whom, when, and when it ends. For our service accounts too.
3. The administrator follows the [SOP](../sop/app-password-alert.md).
4. **The alert closes by itself** at the next daily check after the app password is gone.
5. **Once a day** the business system makes one for its own account, looks that the rule holds and deletes it. That raises no alert.

**Exceptions**
- **Many at once:** ten alerts, then one with the number of the rest.
- **Made on the server itself:** the alert says "the server".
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
| `cloud_app_passwords` (site config) | off | `true` or absent | operator |
| `mode` (tool's profile) | `short` | `short`, `refuse` | operator, on the owner's word |
| `minutes` (tool's profile) | 5 | 1 to 60 | operator |
| `listed` (tool's profile) | nobody | names of service accounts | operator |

**Limit:** what an app password opened lives on until its own end, one hour by default.

## 6. SOPs and related guides

[An app password was made](../sop/app-password-alert.md) · [The admin's alert inbox](admin-alerts.md) · [Sign-in](sign-in.md)
