# DNS changes at the registrar (H3)

**Status:** in use, occasionally · **Owner of this SOP:** the owner (registrar access is the owner's) ·
**Last reviewed:** 1 December 2026

The rules are in the guide [building and deploying](../guides/operations-build-and-deploy.md) and the decision log
("Every public name has its own certificate; no copied wildcard (P11)").

## Purpose

A name change reaches people only through the registrar, and a wrong record takes a service off the internet or
breaks its certificate. So every change is planned, checked and recorded.

## Who

- **Owner:** makes the change at the registrar (the login is in the password manager).
- **Operator:** prepares the exact records and checks the result.

## When

A new public name, a cutover to another server, a retired host, a mail record change.

## Steps

1. **The operator writes the change down first:** the record name, type, old value, new value, and why.
2. **Lower the record's time-to-live** a day before a cutover, where the registrar allows.
3. **The owner makes the change** at the registrar.
4. **The operator checks** from outside: the name resolves to the new value from two public resolvers; the service
   answers over HTTPS with a certificate for that exact name (each public name has its own certificate); mail
   records still pass.
5. **Record** it in an event receipt and the private runbook.

## Checks

- The uptime and certificate probes are green for the name.

## Record

An event receipt and the private runbook (record names and values).

## When it goes wrong

- **The service is unreachable after the change:** put the old value back first, then find the cause.

## Private companion

The domain names, records and the registrar's steps are in the private operations repository.
