# The company front page

**Status:** in use · **Owner of this SOP:** operator · **Last reviewed:** 1 December 2026 (P162)

## Purpose

The company's public front page is served on `www`, and the bare domain redirects to it; "Employee Zone" leads to
the sign-in, and the business apps stay behind it. Its texts, logo and colours come from the private profile, and on
production its route is installed by hand, so the steps are written here.

## Who

- **Owner:** decides the texts and the look, and approves DNS changes.
- **Operator:** fills in the profile, deploys and installs the route.

## When

- At set-up, and when the company's texts, logo or colours change.
- When the domain or DNS changes.

## Steps

1. Fill in the private profile keys: `website_title`, `website_name`, `website_zone_url`, `website_zone_label`,
   `website_zone_style`, `website_zone_color`, `website_tagline`, `website_art`, `company_logo`,
   `company_favicon_dir`. Without them the page shows neutral placeholders. Our own Unformat branding is the
   default; a client's branding stays in the private profile ([replace the branding](replace-branding.md)).
2. Deploy `deployment/stacks/website.compose.json` (pinned, read-only nginx).
3. **Production:** with DNS already pointing at the proxy, install `deployment/production/website.traefik.yaml`
   with the real domain: `www` serves the page, the bare domain redirects permanently to `www`.
4. **Test site:** the same page is served at `/` of the test host, only to visitors without an ERP session.
5. Check: the page loads signed out; "Employee Zone" leads to the sign-in; once signed in, `/` is the Desk.

## Checks

- No client name, logo or address is in the repository; they come from the profile.
- The bare domain answers with a permanent redirect to `www`.

## Record

The deploy is a release record; the production route is a production-only file, checked in the browser right after
promotion and recorded in the release log.

## When it goes wrong

- **The page shows placeholders on production:** the profile keys are missing; fill them in and redeploy.
- **The bare domain does not redirect:** check DNS first, then the route file.

## Decisions behind this SOP

- "Company front page on www; the bare domain redirects to it": a public address that is always open while apps
  stay behind sign-in; our own drawing avoids a licence question.
- 26 November 2026 (owner, P85): Unformat is the default brand, public and replaceable; client branding is private.
- 20 November 2026 (P56): sign-out ends on the website.

## Private companion

The real domain, the profile values and the logo files are in the private operations repository.
