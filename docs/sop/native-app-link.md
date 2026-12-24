# Register the native app with a site (sign-in client and app link)

**Status:** draft, applies when built (P134) · **Owner of this SOP:** operator · **Last reviewed:** 30 November 2026

## Purpose
The native Android app signs in through the ERP site's own OAuth and comes back through an https App Link. Two things
only a person can supply make that work: the client ID the app build carries, and the SHA-256 fingerprint of the key
the app is signed with. The site makes its OAuth client and its `/.well-known/assetlinks.json` from them. Without the
fingerprint Android opens the return link in the browser, not in the app, and nobody can finish signing in. A wrong
fingerprint looks exactly the same. The same file also verifies the app's mail and chat return links on the ERP's
host, `/mail-signed-in` (P148) and `/chat-signed-in` (P147), so a missing or wrong fingerprint stops those sign-ins too.

## Who
- **Owner:** holds the app's signing key and gives the fingerprint (it is not secret, but it must be the right one).
- **Operator:** writes the values into the private deployment profile and deploys.
- **Maintainer of the app build:** puts the same client ID and return path into the build's private settings.

## When
- Before the first sign-in on a site (test first, then production).
- When the app is signed with another key (a new upload key, a second key, a key rotation): add the new fingerprint
  before the new build reaches phones, and remove the old one only when no phone runs it any more.
- When the app ID (package name) or the return path changes.
- Before each release of the chat stack: check the private deployment profile for `CI_CHAT_CONFIGURE_APP_REDIRECT`.
  Remove it or set it to `https://<ERP host>/chat-signed-in`; any other value (an old `<app-id>:/chat` scheme)
  now stops the chat deploy (P147).

## Steps
1. Choose the client ID once per site: 8 to 40 small letters or digits, not used by any other OAuth client there.
   It is not a secret; keep it with the deployment, not in this repository.
2. Get the fingerprint from the owner: the SHA-256 of the signing certificate, 32 pairs of hex digits joined by
   colons (from `keytool -list -v` on the key store, or from the app store's signing page when the store signs).
3. In the private deployment profile, set `native_app` (test profile; `tools/prepare_test_profiles.py` turns it
   into the site's settings and switches native sign-in on) or, in the production operator profile's
   `site_settings`, `cloud_native_app` together with `cloud_native_mobile_enabled: true`. The values: `client_id`,
   `package` (the app ID), `fingerprints` (a list), and `link_path` only when the build uses another path than
   `/signed-in`; it is the only path the site accepts (Frappe redirects `/app` to `/desk` with the sign-in code, and
   the sign-in gate lets only `/signed-in` through). `/signed-in` is a plain page that drops the code and says "Open
   the app".
   While the app is still under test (P38), add `under_test: true` on production: the client is then made but
   kept blocked there (an `urn:blocked:` return link and the consent page), and the test site opens it after every
   refresh. Remove it when the owner releases the app to production.
4. Deploy (the migrate makes or puts back the OAuth client; on the test site the bootstrap does too). The client is
   usable only while `cloud_native_mobile_enabled` is true and P38 does not block the app; otherwise the migrate
   blocks it. To take the app off a site, remove `cloud_native_app` (or switch native sign-in off) and deploy: the
   client is blocked, not left usable. A block you set by hand with another `urn:blocked:` return link is kept.
5. Give the app build the same `client_id` (`erpClientId`) and `link_path` (`erpAppLinkPath`); its server is the
   site's own host.

## Checks
- `https://<site host>/.well-known/assetlinks.json` opens without signing in, as JSON, and names the app ID and every
  fingerprint; any other `/.well-known/` path is not opened by it.
- In the Desk, OAuth Client `<client_id>`: Authorization Code, scopes `all openid`, token endpoint authentication
  "None"; where the app is live, Skip Authorization ticked and one redirect URI `https://<site host><link_path>`;
  where it is under test or native sign-in is off, an `urn:blocked:` redirect URI and Skip Authorization unticked.
- On a phone with the build: signing in returns to the app (not to a browser page), `bootstrap` answers, and an
  account without access gets the "may not use the app" message.
- The chat stack's `CI_CHAT_CONFIGURE_APP_REDIRECT` is `https://<site host>/chat-signed-in` on the same host, and
  `office-mail` lists `https://<site host>/mail-signed-in` (SOP [mail in the phone app](mail-in-the-phone-app.md)).
- Optionally Google's checker:
  `https://digitalassetlinks.googleapis.com/v1/statements:list?source.web.site=https://<site host>&relation=delegate_permission/common.handle_all_urls`.

## Record
The client ID, the app ID and the fingerprints (with which key and build each belongs to), the date and the site, in
the private release record of the deployment that set them. Never the key itself.

## When it goes wrong
- The link opens in the browser (the page says "Open the app"): compare the fingerprint in `assetlinks.json` with the
  key the build was signed with; Android rechecks after the app is reinstalled.
- **Moving a site from the old `/app/signed-in` (1 December 2026):** set the profile's `link_path` to `/signed-in`
  (or remove it), deploy, and check the OAuth client's redirect URI; give the build `erpAppLinkPath` `/signed-in` in
  the same round. A build still sending the old path gets "redirect_uri mismatch" until it is updated.
- The migrate stops with "cloud_native_app ...": a value is wrong; the message names it. Fix the profile and
  deploy again.
- Sign-in answers "Mobile sign-in requires PKCE S256" or "authorization has expired": the app's sign-in flow, not
  this SOP; tell the app's maintainer.

## Private companion
The sites' client IDs, the app ID used in production and the fingerprints with their keys are in the private
operations repository.
