# Our branding, replacing it, and keeping client identity out of the public repository

How the software ships with our own Unformat brand as the default, how a deployment replaces it with its own,
and how a client's identity (and our people's personal details) are kept out of everything public, checked
automatically.

## 1. What it is for, and who uses it

- **Operator:** supplies a deployment's branding through its private profile and renders it.
- **Every contributor and agent:** keeps client identity out of code, tests, commits and pull request text, and
  checks the diff and the commit authors before pushing.
- **Owner:** keeps the private list of client identifiers, decides whether history is rewritten after a leak, and
  sets the GitHub account's mail privacy.

## 2. Setting it up from scratch

**Branding for a new deployment** (`branding/README.md`):
1. Keep the brand files outside the repository, with the same names and sizes as `branding/unformat/`.
2. In the private runtime profile: `company_logo` (an SVG), `company_favicon_dir` (all seven files: `favicon.svg`,
   `favicon-16.png` … `favicon-512.png`; an incomplete set is refused), `website_title`, `website_name`.
3. The phone app: its name and app ID through its brand settings (default **UNformat ERP**, `in.unformat.erp`).
   The deployment's own name, `brand_name` (P206), goes in two private profiles: the thin-client build profile (the
   boot menu and the PC's boot entry) and the sign-in text profile (the browser tab; the sign-in screen itself shows
   only the logo and "Log in to continue"). See the thin-client README and `integrations/authentik/signin-text/`.
4. Render the runtime and deploy, test site first. Every file reference carries `?v=<release commit>`.
5. For the test site's own look, use its own settings (`erp_site_settings`), never shared code.

**The client-identity check for a new client:**
1. Add the client's identifiers (every form of the name, domains, mail addresses, people) to the private list in the
   operations repository.
2. Generate fingerprints with `python3 tools/check_client_identity.py --make` (terms on standard input) and commit
   only the printed lines to `.client-identity-fingerprints`.
3. **Check at the end:** "Offline checks" pass on a pull request; a test text with a listed name fails.

**For every person who pushes or merges:** on the GitHub account, "Keep my email addresses private" and "Block
command line pushes that expose my email"; on every computer, a brand or neutral git name and the account's
GitHub private address.

## 3. The workflow

1. **Before every push to a public repository:** search the diff for client identifiers, and check the author name
   and address of the new commits.
2. **On every push and pull request** (forks included): `tools/check_client_identity.py` checks the files, file
   names, the pull request title and description, and the commit messages.
3. **Client values in code and tests** are read from the private profile and work with neutral defaults without it.

**Exceptions:**
- **A client identifier or a personal name or address reached a public repository:** tell the owner at once, open a
  private work item, remove it from the current files, stop the cause; the owner decides whether history is
  rewritten (stopping the cause does not remove what is published).
- **A check of a short name finds a hash by chance:** names under 6 characters match only as whole words, so this
  should not happen; report it.

## 4. The rules (logic)

- **Unformat is the default brand, public and replaceable.** Decision log, 26 November 2026, "Unformat is the default
  brand, public and replaceable (P85)" (owner: about 95% of the work public, our brand included). The name and logo
  are trademarks of unformat.in, free to use to run, test and show the software, and replaced by anyone shipping it
  as their own product.
- **The phone app is named "UNformat ERP".** Decision log, 28 November 2026 (owner, P85, P50). ~~One universal,
  neutral app name~~ (22 November 2026), replaced by it.
- **A tenant's branding is private, supplied through the profile, with a version on every file reference.** Decision
  log, 20 November 2026, "Tenant branding is private": one repository serves several tenants.
- ~~**The portal page is named "Desk".**~~ Reverted the same day (decision log, 20 November 2026, "The portal page
  keeps its name; only the logo changed", owner).
- **Production and test have separate asset sets.** Decision log, owner, 21 November 2026.
- **Client identity stays out of the public repository, checked by fingerprints.** Decision log, 26 November 2026
  (P84; owner's norm for all projects): a plain list in a public check would publish the names, and a check needing a
  secret would not run on forks. Guessing short names from their hashes is accepted: the check guards against
  accidents. The history was left as it is (owner).
- **A real person's name or a business file's name found later is cleaned the same way.** Owner, 27 and 28 November
  2026 (public #145, #147; decision log under P84): replaced by invented ones in the current files; the git history
  is left as it is, each time by the owner's choice. SOP `client-identity-guard.md`, "When it goes wrong".
- **Private operational names are checked like client identity.** Decision log, "Retired Collabora material removed;
  private operational names checked like client identity (P92)".
- **Our own people's names and mail addresses stay out of public commits.** Owner, 28 November 2026 (working
  agreements).
- **The public repository is under AGPL-3.0-or-later; operations records are private.** Decision log, 19 November
  2026 (P35): fresh history, because the old history held personal addresses and infrastructure details.

## 5. In the code

| Part | Where |
|:--|:--|
| Brand files | `branding/unformat/` (`logo.svg`, favicons, `brand.json`: name, colours navy `#1F3A5F` and orange `#E8731A`, the app's name and ID); build copies in `erpnext_drive_integrations/public/company-*` |
| Rendering | `tools/prepare_runtime.py`, `tools/render_runtime.py` (also the plain text of mail templates; it stops when a rendered file still names the example domain, except those it lists with a reason) |
| Identity check | `tools/check_client_identity.py` (`--make`, `--text`, `--commits`), `.client-identity-fingerprints` (`<length>:<sha256>` of each lower-cased identifier with a fixed prefix), `.github/workflows/check.yml` |
| Tests | `tests/test_branding.py`, `tests/test_brand_assets.py`, `tests/test_client_identity.py`, `tests/test_portal_site_look.py` |

**Settings:**

| Setting | Default | Who changes it |
|:--|:--|:--|
| `company_logo`, `company_favicon_dir` | the Unformat files | operator, per deployment |
| `website_title`, `website_name` | from `brand.json` | operator |
| `brand_name` (P206): the thin client's boot menu and boot entry, the sign-in tab's title | `Unformat` (`brand.json` "name"); a letter or digit, then letters, digits, space, `. _ ( ) + -`, up to 32 | operator, in the thin-client build profile and the sign-in text profile (private) |
| App name and app ID | UNformat ERP, `in.unformat.erp` | per deployment's brand settings |
| Substring length for the identity check | 6 characters (`SUBSTRING_MIN`) | via pull request |

## 6. SOPs and related guides

- SOPs: [the client-identity guard](../sop/client-identity-guard.md) (J1), [replacing the
  branding](../sop/replace-branding.md) (J2).
- Guides: [building and deploying](operations-build-and-deploy.md), [work items and records](operations-work-list-and-records.md).
- Work items: P35, P84, P85, P92.
