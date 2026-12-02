# The backup door: getting in when single sign-on is down

**State:** the rule is decided (working agreements, 27 November 2026; P102), but the two doors per admin tool are
**not built**. What exists today is the first administrator's recovery and the servers' SSH keys over the private
network. Last checked against the code: 1 December 2026 (main `00630bb`).

## 1. What it is for, and who uses it

People and admin tools sign in through single sign-on. When the sign-in service is down, or an administrator has
lost their passkey, there must be another way in that does not depend on it. That way in must not be open to the
internet.

- **The owner:** holds the server SSH keys, the local administrator passwords and the recovery essentials, in the
  password manager.
- **The operator:** uses the backup door during an outage, and tries it at every quarterly recovery check.

## 2. Setting it up from scratch

For each admin tool (Grafana, Coolify on production and on the test VM, TrueNAS, Frigate), as decided in P102:
1. Check the tool's own single sign-on support at the version we pin. Use it where it exists; otherwise put a
   single sign-on gate in front.
2. Keep **one local administrator account**, reachable only over the private network (tailnet), with its password in
   the owner's password manager.
3. Never publish the tool on the internet, even behind single sign-on.
4. Make sure the private network's own login does not depend on the sign-in service. This also holds when our own
   coordination server replaces the hosted one (P29).
5. Write the tool's backup-door steps into the SOP, and try them at the quarterly recovery check (P41).

**For the sign-in service itself:**
- the first administrator is created by `first-admin.sh` (see [invite and onboard](invite-and-onboard.md));
- keep the server's SSH access in the password manager: it is the way back in.

## 3. The workflow

**An administrator lost their passkey:**
- **An administrator created by `first-admin.sh`:** rerun it for the same mail address. It prints a new one-time
  link, and the previous link stops working.
- **Any administrator:** from a root shell on the server, run `docker exec <server container> ak create_recovery_key
  10 <username>`, then open the printed path within 10 minutes.
  - It signs them in once. Add a passkey from an approved provider, and remove the lost one under the user's MFA
    devices.
  - Never paste the link into logs or tickets.

**Single sign-on is down:** reach each admin tool on its private-network address and sign in with its local
administrator. Once P102 is built, that's the only way. Today each tool keeps whatever sign-in it already has.

**The internet is down but the private network works:** sign in to the servers over the private network (see the
[admin alerts SOP](../sop/admin-alerts-and-daily-checks.md)).

## 4. The rules

| Rule | Who decided, when, why | Decision log |
|:--|:--|:--|
| Single sign-on by default; admin tools reachable only over the private network and never published, even with single sign-on; one local administrator each, password in the owner's password manager. | Owner, 27 November 2026 (working agreements, "What every project's system has", point 3; P102). **Not built.** | — (no project decision-log entry yet; see gaps) |
| The private network's own login never depends on the sign-in service. | Owner, 27 November 2026 (P102). | — |
| The backup door is tried at every quarterly recovery check and has an SOP. | Owner, 27 November 2026 (P102, P41). | — |
| A fresh sign-in service has a chosen first administrator; `akadmin` stays switched off, so upstream's setup page cannot reopen. | Owner, 25 November 2026 (P77). | "Choose the first administrator at setup; switch off `akadmin` (P77)" |
| The recovery essentials (backup password, NAS admin, SSH keys, provider and account logins with recovery codes) are kept outside the servers and reviewed every three months. | Owner, 18 November 2026. | "Recovery essentials kept by the owner" |

## 5. In the code

**Where:**
- `integrations/authentik/first-admin/` (`first-admin.sh`, `first_admin.py`);
- `docs/disaster-recovery.md`;
- `tools/restore_identity.py` (rebuild with production's secret key).

**Settings:**
- `FIRST_ADMIN_EMAIL`, `FIRST_ADMIN_NAME`, `FIRST_ADMIN_YES=1`, `FIRST_ADMIN_BASE_URL`, `DOCKER` (for
  `first-admin.sh`);
- `--akadmin-only` for an existing instance. It refuses when no other active administrator has a passkey.

**Fixed:** the first administrator's link lasts 24 hours; upstream's recovery key lasts the minutes given (10 in our
steps).

**Tests:** `tests/test_first_admin.py`.

## 6. SOPs and related guides

- **SOPs:** [first administrator and emergency sign-in](../sop/first-administrator-and-emergency-sign-in.md) (A3);
  [the quarterly recovery check](../sop/quarterly-recovery-check.md) (F1), which tries the backup door. Still to
  write when P102 is built: one backup-door SOP per admin tool. See [disaster recovery](../disaster-recovery.md) and [admin alerts](../sop/admin-alerts-and-daily-checks.md).
- **Guides:** [sign-in](sign-in.md), [roles and access](roles-and-access.md).
- **Work items:** P29, P41, P44, P77, P102.
