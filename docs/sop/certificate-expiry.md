# Certificates: renewal and the expiry warning (H2)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026

The rules are in the guides [monitoring and alerts](../guides/operations-monitoring-and-alerts.md) and
[building and deploying](../guides/operations-build-and-deploy.md).

## Purpose

Every public name has its own certificate, renewed automatically by the proxy (Let's Encrypt); no copied wildcard
(P11). Renewal can still fail (DNS changed, a route broken, the challenge blocked). The HTTPS probe checks every
minute and fails a target whose certificate expires within `minimum_certificate_days` (default **21**, range 1 to
90; a target without the setting is checked too), which reaches the alert inbox. There is no separate reminder
(owner, 1 December 2026).

## Who

- **Operator.** The admin sees the alert.

## When

When the probe reports "certificate expires in N days" or "certificate check failed", and in the admin's daily look
([alerts and daily checks](admin-alerts-and-daily-checks.md)).

## Steps

1. Read the alert: which name, how many days.
2. Check that the name still resolves to the right server, and that its route answers.
3. Read the proxy's certificate log for that name: why the renewal failed.
4. For names relayed to the test site: check the TLS-ALPN resolver on production
   ([the test site](../guides/operations-test-site.md)).
5. For the mail server's own certificate: check its challenge route.
6. Fix the cause in the repository (route, DNS record, resolver), deploy, and watch the probe clear.

## Checks

- The probe for the name passes again; the certificate's new expiry date is weeks away.

## Record

The cause and the fix in the release record, or as an event if it was a manual change.

## When it goes wrong

- **The certificate expires before the fix:** people see a browser warning; tell the owner, and fix the renewal
  first. Never copy a certificate from another name.

## Private companion

The names and the DNS provider are in the private operations repository.

**Decided** (owner, 1 December 2026): no separate reminder; the probe warns 21 days ahead for the public names (it
was 14), so a failed renewal leaves three weeks (`integrations/monitoring/https_probe.py`, `CERTIFICATE_DAYS`).
