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
| `no-bluetooth` | `code`: `off` (Bluetooth is off), or `none` (this PC has none; also for any other value) | `bluetooth_settings` |
| `offline` | `items`: `{inbox: [...], tasks: [...]}`, each entry a text or `{title, detail}`; left out or empty: "Trying again" only | |
| `too-old` | `code`: empty, `working` (the button is off while the update runs) or `failed` | `update_now`, after a failure `retry` |
| `not-set-up` | | `close` |
| `paused` | `product`: the program's name (`name` in config.json) | `close` |
| `support-ask` | `name`: who asks | `allow`, `decline` |
| `support-bar` | `name`: who is viewing; a strip, about 44 pixels high | `end_support` |
| `download` | `code`: `saved`, `failed`, or `blocked` (no buttons); a strip | `open_file`, `show_file` |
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
