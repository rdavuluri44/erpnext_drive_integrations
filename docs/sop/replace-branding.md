# Replacing the branding for a deployment (J2)

**Status:** in use, partly (the phone app's icons follow later, P85) · **Owner of this SOP:** operator · **Last
reviewed:** 1 December 2026

The workflow and its rules are in the guide [branding and client identity](../guides/operations-branding-and-client-identity.md)
and [`branding/README.md`](../../branding/README.md).

## Purpose

Our own Unformat brand is the public default. A deployment that runs the software under another name replaces it
through its private profile, never by changing the repository: a client's logo and name never enter it.

## Who

- **Operator.** The client's brand files come from the owner.

## When

For a new deployment, or when a client's brand changes.

## Steps

1. Keep the brand files outside the repository, with the same names and sizes as `branding/unformat/`: an SVG logo
   and all seven favicons (`favicon.svg`, `favicon-16.png` to `favicon-512.png`). An incomplete set is refused.
2. In the private runtime profile: `company_logo`, `company_favicon_dir`, `website_title`, `website_name`.
3. The phone app: its name and app ID through its brand settings (default **UNformat ERP**, `in.unformat.erp`); a
   deployment shipping the app as its own product replaces both.
4. Render the runtime and deploy, **test site first**. Every file reference carries `?v=<release commit>`, so
   browsers fetch the new files.
5. For the test site's own look, use its own settings (`erp_site_settings`), never shared code.

## Checks

- The logo, the favicon and the names show in the Desk, the business system, the sign-in page and the front page.
- The client-identity check still passes: nothing of the brand is in the repository.

## Record

The deployment's brand files and their source, in the private operations repository.

## When it goes wrong

- **An old logo still shows:** check the file reference's version; the browser may be caching an unversioned file.

## Private companion

The client's brand files and profile values are in the private operations repository.
