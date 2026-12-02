# Our changes to upstream apps, our posts on other projects, and the open-source list

How we keep track of everything we change in software we did not write, walk it on every upgrade, follow every
post we make on other projects, and credit every project we use.

## 1. What it is for, and who uses it

- **Developer or operator:** updates the register with every change that alters or relies on an upstream app,
  walks it on upgrades, posts upstream and follows the replies.
- **Owner:** reviews each upstream post (the link is shared after posting) and decides what is posted privately.

## 2. Setting it up from scratch

1. **The register** `docs/upstream-customizations.md`: one entry per change, with an ID per app (for example
   `BUILD-1`, `OFFICE-1`, `PROXY-6`), and its private companion in the operations repository with the same IDs.
2. **The open-source list** `docs/open-source.json`, rendered with `python3 tools/open_source.py render` into the
   README acknowledgements and `docs/open-source.md`.
3. **The upstream posts list** `docs/upstream-posts.json`, rendered with `python3 tools/upstream_posts.py render`;
   private reports in the private companion.
4. **Check at the end:** the tests pass (`tests/test_open_source.py`, `tests/test_upstream_posts.py`).

## 3. The workflow

**A change that alters or starts relying on an upstream app's behaviour** updates the register in the same pull
request: what and why; how it is applied (patch, override, overlay, proxy rule, admin-screen setting, workaround);
the files; the upstream version; the upgrade action (**re-apply**, **re-check** or **none**); loud or silent; how
to test it; the upstream issue; whether it is a workaround to retire. Settings made by hand go in too.

**An upgrade** follows the register's checklist: read the release notes and advisories and the app's entries; re-apply
every re-apply entry in the same pull request (a patch whose anchor no longer matches must fail the build); deploy to
test; re-check every re-check entry, the silent ones first; record one line per entry in the pull request; retire
workarounds upstream has fixed; after promotion, name the entries checked in the release record.

**A need or a bug upstream:** search for an existing request or bug first and add to it; post on the project's
official channel without private details; share the link with the owner; add it to the posts list in the same
session.

**At every session start:** `python3 tools/upstream_posts.py check --gh --record` reports replies, state changes and
threads we posted on that the list lacks; act on them (answer, test a fix, remove a workaround) and log it. The daily
watch also reports new replies.

**Adopting or evaluating a project:** add it to `docs/open-source.json` when it is evaluated (status `evaluating`);
credit and track it in the pull request that adopts or copies it (`adopted` or `borrowed`, its watch key, licence,
notice).

**Exceptions:**
- **Upstream fixed something we worked around:** remove the workaround, update the entry and the `workaround` note
  in `deployment/upstream-watch.json`, and say so on the upstream issue.
- **We stop using a project:** its posts are marked `stopped` with the reason; never earlier.

## 4. The rules (logic)

- **One register of our changes, walked on every upgrade.** Decision log, "One register of our changes to upstream
  apps, walked on every upgrade (P89)" (owner, 26 November 2026): changes were spread over many records, so an upgrade
  could silently undo one, above all a hand-made setting. A CI check of the register is deferred until it settles.
- **Upgrade checks fail loudly.** Decision log, "Upgrade checks fail loudly on a changed upstream file, image or commit
  (P91)": an upstream rewording once silently dropped our pins.
- **Post what we need upstream, and share our fixes.** Owner, 25 November 2026 (working agreements, "Upstream posts");
  project principle 3 (owner, 17 November 2026).
- **Follow every post until we stop using the project.** Decision log, "Every upstream post is listed and checked for
  replies until we stop using that project (P35)" (owner, 26 November 2026): a maintainer's reply went unseen for two
  days.
- **One list of the open-source projects we use, credited and tracked in step.** Decision log, "One list of the
  open-source projects we use, credited and tracked in step (P35)" (owner, 26 November 2026): the README thanks had
  fallen behind the watch.
- **Respect licences; keep notices; disclose AI assistance.** Owner, 17 November 2026 (project principles).

## 5. In the code

| Part | Where |
|:--|:--|
| Register | `docs/upstream-customizations.md` (checklist at the top, lessons at the end) |
| Replaced-file records | `integrations/onlyoffice/upstream.json`, `integrations/mail/upstream.json` (`overlay_base`); refresh with `tools/refresh_editor_original.py`, `tools/refresh_webmail_overlay_base.py` |
| Patches that must match once | `tools/prepare_erp_image.py`, `integrations/insights/patch_session.py`, `tools/prepare_mail.py` |
| Posts | `tools/upstream_posts.py` (`render`, `check --gh --record`; read-only), `docs/upstream-posts.json` and `.md` |
| Open source | `tools/open_source.py` (`render`, `check`), `docs/open-source.json` and `.md` |

**Settings:** none; these are records kept by pull request.

## 6. SOPs and related guides

- SOPs: [the upgrade checklist](../sop/upgrade-checklist.md) (G3), [re-checking live settings](../sop/live-settings-recheck.md)
  (G4), [upstream posts](../sop/upstream-posts.md) (I4).
- Guides: [upstream watch and copies](operations-upstream-watch-and-copies.md), [release and promotion](operations-release-and-promotion.md).
- Work items: P35, P89, P91.
