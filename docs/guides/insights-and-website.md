# Insights and the company front page

Two small parts in one guide: **Frappe Insights** (reports and dashboards inside the ERP) and **the company front
page** (the public address).

## 1. What it is for, and who uses it

| Part | For | Who |
|:--|:--|:--|
| Insights | reports, charts and dashboards on the ERP's data, opened inside the Desk | people with Insights access in the ERP |
| Front page | a public page at `www.<domain>`: the logo, a drawing, "Launching soon..." and an "Employee Zone" link to the staff sign-in | anyone; no business data |

## 2. Setting it up from scratch

**Insights:**
1. Pin Insights in `deployment/upstream-lock.json`.
2. The ERP add-on build runs `integrations/insights/patch_session.py <insights app dir>` before compiling Insights'
   frontend. Every line it changes must appear exactly once upstream, or the build stops.
3. **Check:** Insights opens inside the Desk, signed in as the person, with its sidebar and "Workbooks" marked while
   editing.

**Front page:**
1. Add `website` to the profile's `projects` and fill in the private profile keys:
   - `website_title`, `website_name`;
   - `website_zone_url`, `website_zone_label`, `website_zone_style`, `website_zone_color`;
   - `website_tagline`, `website_art`;
   - `company_logo`, `company_favicon_dir`.
   Without them the page shows neutral placeholders.
2. Deploy `deployment/stacks/website.compose.json` (a pinned, read-only nginx).
3. On production, install `deployment/production/website.traefik.yaml` with the real domain: `www` serves the page,
   and the bare domain redirects permanently to `www`. DNS must point at the proxy first.
4. On the test site the same page is served at `/` of the test host, but only to visitors without an ERP session.
5. **Check:** the page loads signed out; "Employee Zone" leads to the sign-in; once signed in, `/` is the Desk.

## 3. The workflow

- **Insights:** people open it from the Desk. It takes the person's identity from the ERP's own signed-in API,
  never from shared cookies.
- **Front page:** a visitor sees the page. "Employee Zone" pulses after the first click and ignores more clicks
  until the page changes, because the sign-in hops take a few seconds. Signing out brings the page back.

## 4. The rules

- **Insights takes its identity from the ERP's signed-in API,** because shared parent-domain cookies collided
  between production and test (register INSIGHTS-1).
- **Desk, Raven and Insights pages always open inside the portal** (decision "Portal deep links: app pages always
  open inside the portal", 18 November 2026; register INSIGHTS-2).
- **Upgrade checks fail loudly on a changed upstream file** (decision "Upgrade checks fail loudly", P91).
- **The company front page on `www`; the bare domain redirects to it** (decision "Company front page on www").
  Why: a public address that is always open while apps stay behind sign-in. Our own drawing avoids a licence
  question.
- **Unformat is the default brand, public and replaceable** (owner, 26 November 2026; decision "Unformat is the
  default brand", P85). Client branding is private (decision "Tenant branding is private").
- **Demo test site: the portal at `/` once signed in** (decision of P63).
- **The upgrade tour waits to be asked for** (owner, 4 December 2026): it no longer opens by itself after an upgrade;
  the card at the bottom of Insights' menu ("Review") opens it when something is left to do (register INSIGHTS-4).

- **Web server** (P163): the front page runs nginx 1.30 (pinned by digest); 1.28 reached end of life.

## 5. In the code

| Part | Where |
|:--|:--|
| Insights patch | `integrations/insights/patch_session.py`; tests `tests/test_insights_patch.py`, `tests/test_rebuild_templates.py` |
| Front page | `integrations/website/site/index.html`, `nginx-default.conf`, `deployment/stacks/website.compose.json`, `deployment/production/website.traefik.yaml`; test `tests/test_website.py` |
| Upstream register | INSIGHTS-1 to INSIGHTS-3 |

**Front-page settings** (private profile):

| Key | Default |
|:--|:--|
| `website_tagline` | `Launching soon...` (empty hides it) |
| `website_zone_label` | `Employee Zone` |
| `website_zone_style` | `text` (or `badge`) |
| `website_zone_url` | the ERP host |
| `website_art` | `pencil` (or `flower`) |

## 6. SOPs and related guides

- SOPs: [website-front-page.md](../sop/website-front-page.md), [replace-branding.md](../sop/replace-branding.md),
  [upgrade-checklist.md](../sop/upgrade-checklist.md) (Insights' patched files at an upgrade).
- Branding: `branding/README.md`.
- Work items: P63, P85, P91.
