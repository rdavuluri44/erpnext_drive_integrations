# The Windows client's own pages (P198)

Plain HTML, CSS and JS in the thin client's look, served by the app as `https://wc.invalid/<page>.html`. No outside
files, light and dark, for keyboard and screen reader. The texts are the agreed ones, word for word: a change goes to the
owner first. Written with AI assistance (Claude).

The app gives `window.wcPage` before any page script ([CONTRACT.md](../../CONTRACT.md), section 4). What each page reads
from `wcPage.state()`, and says with `wcPage.act()`:

| Page | Reads | Says |
|:--|:--|:--|
| `start` | nothing; after 8 seconds it says that it waits for the network | |
| `approval` | `code`: the approval code | |
| `signin-failed` | | `sign_in` |
| `phone` | `code`: `rest`, `type` (the field), `busy`, `wrong`, `failed`; `hears`: the line shows; `quiet`: the line is a button, else plain text; `id` and `left`: which start, and its seconds | `press` (the line), `qr`; `typed` with the two characters |
| `no-bluetooth` | `code`: `off` (Bluetooth is off), or `none` (this PC has none; also for any other value) | `bluetooth_settings` |
| `offline` | `items`: `{inbox: [...], tasks: [...]}`, each entry a text or `{title, detail}`; left out or empty: "Trying again" only | |
| `too-old` | `code`: empty, `working` (the button is off while the update runs) or `failed` | `update_now`, after a failure `retry` |
| `not-set-up` | | `close` |
| `paused` | `product`: the program's name (`name` in config.json) | `close` |
| `support-ask` | `name`: who asks | `allow`, `decline` |
| `support-bar` | `name`: who helps; `code`: `covered` while they see nothing; a strip, 44 pixels high | `end_support` |
| `rights` | `left`: the time left (`29:05`), shown with `code` `time`; `code` `working`: the end is asked for, the button is off; a strip | `end_rights` |
| `download` | `code`: `failed` or `blocked`; a strip | `close` |
| `web` | `tabs`: `[{id, name, back, forward, loading, reload}]` (the last four left out: our own page is in it), `active`, `sites`: `[{id, name}]`: the outside websites' tabs (44 pixels) and, with no site in front, their tiles; `page`: our own page in the tab in front, `{n, kind: 'new', address, wrong}` (the box) or `{n, kind: 'ask', url, state}` (the question; `form`, `sending`, `opening`, `sent`, `never`, `too_many`, `failed`) | `open_site`, `show_site` (`-`: the tiles), `close_site`, `back`, `forward`, `reload`, each with the tab's `id`; `new_tab`; `go` with what was typed; `ask` with the reason; `ask_cancel` |
| `mark` | `name`: the line over the outside websites, `strength`: 1 to 3; in a see-through window of its own | |
| `find` | `code`: `2/5`; a strip | `find`, `find_next`, `find_before`, each with the text; `close` |
| `pick` | `items`: `[{id, title, picture}]`, what can be shared in a call | `pick` with the `id`, `close` |
| `silent` | nothing; in a small window of its own, which drops every key for its first second; "Load again" takes no click in that second either | `wait` (also Escape), `load_again` |
| `unsaved` | `items`: a list of the apps' names; before a pause also `until`: its time (`14:30`), and `product` | `keep_working` (also Escape), `close_anyway` |

- Everything the app gives is shown as text, never as HTML, with control characters taken out and cut to a length.
- `paused` and the question before a pause begin with the program's name. They have no text for a missing one, so always give `product`.
- Only a real click or key counts, and one press speaks once until the app gives a new state (or 3 seconds pass).
  Nobody allows support by an Enter meant for another window: no button there has the focus. Allow waits a second after
  the question appears or changes; Decline works at once.
- Serve only the files directly in this folder that end in `.html`, `.css`, `.js` or `.svg`, each with its own content
  type, and `X-Content-Type-Options: nosniff`. The content policy is in each page.
- `logo.svg` is a copy of `branding/unformat/logo.svg`; a deployment's package may carry its own (see `../../update/`).

Test (a browser without a window, about 25 seconds; Chrome or Edge is needed): `node --test tests/pages.test.mjs`
