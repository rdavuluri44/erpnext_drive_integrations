# Cameras on the Desk (P87)

A **Cameras** application in the Desk menu: live view and recordings from the camera recorder (Frigate), watched
in an ordinary browser on the Desk, without the private network or any app. The recorder itself is never
published.

## Purpose

- People with camera access (administrators only for now: owner, 29 November 2026) open **Cameras** from the Desk
  menu, see a still of every camera, watch one live, pick a day and play its alerts or any recorded hour.
- **Play only:** no download button and no download address. (A browser can never stop someone recording their
  screen; this module only makes sure the ERP offers no file.)
- **One way in:** the browser talks only to the ERP's own address. Before every request to `/cameras/stream/...`
  (each recording piece, each still, the live socket) the ERP's web server asks the ERP; the ERP checks the
  person's role and the exact address and answers with the one recorder address that request may reach. Anything
  else, including all of Frigate's download, settings, user and notification addresses, is refused.
- Video is streamed by the web server, not by the ERP's Python workers, so watching does not hold a worker.

## Contents

- `rules.py`: the settings check, who may watch, and the allow list that turns a browser address into the one
  recorder address it may reach (no Frappe; unit-tested).
- `recorder.py`: the ERP's calls to Frigate: sign-in (Frigate has no API keys; it answers with the token in the
  cookie `frigate_token`, used here as `Authorization: Bearer`), recorded hours, alerts (no Frappe).
- `api.py`: `authorize_stream` (for the web server's `auth_request` only) and `day` (the page's list of one day's
  alerts and recorded hours). The token is kept in the cache until ten minutes before it expires.
- `desk.py`: the Desk menu entry, only for people who may watch.
- `../www/cameras.html`, `../www/cameras.py`: the page. `../public/cameras/`: its script and style, and hls.js
  1.7.4 (light build, with its licence) for recordings in browsers without built-in HLS.
- The web server part is in `deployment/erp/frappe.conf.template` (`/cameras/stream/` and `/cameras-authorize`).
- The recorder's own settings (restream for live view, retention) are in `integrations/frigate/`.

## Requirements

- Frigate 0.18.3 or newer, with its login on, its restream (go2rtc) streams named in `config.yml`, and an account
  for the ERP with the role `viewer` (`docs/sop/cameras.md`).
- The ERP server must reach the recorder's port on a private or tailnet IP address. On the test site the test
  firewall allows exactly that address and port (`tools/test_egress.py`, `test_cameras` in the test profile).
- The ERP's web server needs nginx's `auth_request` module (the frappe_docker nginx has it).
- Browsers: live view needs Media Source Extensions (current Chrome, Edge, Firefox, Safari, iPad); recordings play
  natively on Safari and iPad and through hls.js elsewhere.

## Reuse

The module is independent of the rest of the add-on apart from the Desk menu entry. Another Frappe app can use
`rules.py` and `recorder.py` as they are and copy the two nginx locations. Without `cloud_cameras` in the site
settings nothing appears and every `/cameras/stream/` request is refused.

## Configuration

Site settings (`site_config.json`), never in Git:

```json
"cloud_cameras": {
  "recorder_url": "https://100.64.0.20:8971",
  "recorder_user": "erp_gateway",
  "recorder_password": "<from the password manager>",
  "role": "System Manager",
  "cameras": {"cam1": {"title": "Camera 1", "live": "cam1_sub"}}
}
```

- `recorder_url`: `https://<IPv4>:<port>` only; a private or tailnet address (the recorder's certificate is its
  own and is not checked by name; the tailnet authenticates the machine).
- `role`: who may watch (default System Manager).
- `cameras`: the recorder's camera names, the title shown, and the go2rtc stream used for live view (the small
  stream saves data).
- `cloud_features.cameras: false` switches the module off on a site that has the settings.

## Tests

`tests/test_cameras.py`: settings, roles, the allow list (downloads, other cameras, path tricks and every other
recorder address refused), the sign-in and the lists against recorded answers, the web server locations (the
ERP's cookies and any sign-in header from the browser never reach the recorder, its cookies never come back), the
test firewall exception and the page having no download control. On the test site: a still, live view, an hour
and an alert play, and a person without the role is refused (403) for every address.

## Licenses

- Frigate — MIT — https://github.com/blakeblackshear/frigate (the recorder this module talks to; no code of it is
  included; the MSE message format follows its player)
- hls.js — Apache-2.0 — https://github.com/video-dev/hls.js (copied unchanged: `public/cameras/hls.light.min.js`,
  licence in `public/cameras/hls.js-LICENSE.txt`)

Upstream licenses are as published by each project; verify them at the pinned version before redistributing (LICENSES.md).

## AI-assisted development

Development of this module is assisted by AI agents (Anthropic's Claude); changes follow the repository → permanent test → production workflow and are accepted by the owner (see AGENTS.md).
