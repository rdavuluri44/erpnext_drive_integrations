# The phone alert key (Firebase)

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026 (P162)

## Purpose

Phone alerts (approvals waiting, new tasks, new mail, chat) go to Google's messaging service with a service-account
key. The key is placed on each server by hand. Whoever holds it can send alerts to every phone of the app, so where
it lives and who may see it matter.

## Who

- **Owner:** owns the Google (Firebase) project, makes the key, and restricts it to the app (only the owner can do
  this in Google's console).
- **Operator:** places the key on the server and checks.

## When

- At set-up of a site (test first; each site has its own key).
- When the key may have been seen, or yearly.

## Steps

1. The owner makes a service-account key in the app's Firebase project (the app's Android package added there).
2. The operator places it on the server outside the site folder, readable only by the Frappe user, then
   `bench --site <site> set-config mobile_push_fcm_key_file <path>` and restarts web and workers.
3. For chat alerts, the chat stack's own gateway uses its own copy (`fcm-key.json` in the stack's root-only key
   folder, started with the `alerts` profile).
4. **Never put the key in the repository, a chat, a ticket or a mail.**
5. Check: an approval rings a signed-in phone; the phone shows only the sort ("Payment waiting"), never a name or an
   amount; deciding elsewhere removes the alert.

## Checks

- The key file is readable only by the Frappe user (or root for the chat stack).
- Without the key nothing is sent and nothing fails: decisions and work still go by mail.

## Record

Where each site's key is and when it was placed or rotated: in the private companion.

## When it goes wrong

- **The key may have been seen:** the owner deletes it in Google's console at once and makes a new one; the operator
  replaces it; record it as an incident.
- **Phones stop ringing:** check the key's path in the site config, then the ERP's Error Log; Google's trouble never
  stops a notice (it is still in the Inbox).

## Decisions behind this SOP

- 26 November 2026 (owner, P108): alerts go directly to Google FCM, data only.
- 28 November 2026 (owner): an alert carries a sort and a mark, never the document, its ID, the site or a name.
- 29 November 2026 (owner, P123): only Google's `UNREGISTERED` switches a phone off; Google's trouble never stops a
  notice.

## Private companion

The Firebase project, the key's path per site and the rotation dates are in the private operations repository.
