# Cameras

## 1. What it is for, and who uses it

A **Cameras** application in the Desk menu: a still of every camera, one camera live, and a day's alerts or any
recorded hour, watched in an ordinary browser. The recorder (Frigate, a trial on the home server) is never
published; only the ERP server talks to it.

| Role | Uses it for |
|:--|:--|
| People with the camera role (administrators only for now) | watching live and recorded video, play only |
| Admin | the recorder, the ERP's recorder account, who may watch |

## 2. Setting it up from scratch

1. **Recorder** (`integrations/frigate/`):
   1. install the official TrueNAS catalogue app Frigate, at least 0.18.3, pinned by digest;
   2. give it its own dataset with a quota (the trial uses 100 GiB);
   3. publish only the web port with its login (8971), never 5000;
   4. put `config.yml` in place; the camera's address and login come from app environment variables.
2. **First sign-in:** read the first administrator password from the app log in the TrueNAS screen yourself,
   change it, and don't copy the log anywhere.
3. **No accounts for people** while the advisories for limited roles are open. The one exception is the ERP's own
   account, role `viewer` (SOP [cameras.md](../sop/cameras.md)).
4. **ERP site config** (private), `cloud_cameras`:
   - `recorder_url` (`https://<IPv4>:<port>`, a private or tailnet address only);
   - `recorder_user`, `recorder_password`;
   - `role` (default System Manager);
   - `cameras` (name → title and live stream).
5. The ERP's web server needs the `/cameras/stream/` and `/cameras-authorize` locations
   (`deployment/erp/frappe.conf.template`; nginx `auth_request`). On the test site, the test firewall allows
   exactly the recorder's address and port.
6. **Check at the end:**
   - a still, live view, an hour and an alert play;
   - a person without the role is refused (403) for every address;
   - there is no download control.

## 3. The workflow

1. A person with the role opens **Cameras** from the Desk menu. People without the role don't see the entry.
2. Before each video request (every recording piece, every still, the live socket) the ERP's web server asks the
   ERP. The ERP checks the person's role and the exact address against the allow list, and answers with the one
   recorder address that request may reach.
3. Video is streamed by the web server, not by the ERP's Python workers.
4. Live view uses the recorder's restream (go2rtc, the small stream). Recordings play as HLS, natively on Safari and
   iPad and through hls.js elsewhere.

**Exceptions:**
- **Any download, settings, user or notification address of the recorder, or another camera,** is refused.
- **The recorder account's password changes:** change it in Frigate and the password manager, write it into the
  site settings, and **clear the ERP's cached recorder token** (SOP step).
- **Space runs out:** Frigate deletes the oldest recordings, alerts included.

## 4. The rules

- **Cameras on the Desk, for administrators only for now; play only; nothing to download** (owner, 29 November
  2026; decision "Cameras on the Desk", P87). Why: people watch without the private network or an app ("user will
  not be using tailnet"), and the recorder stays unpublished. ~~Frigate's own page through a proxy~~ and ~~a
  Frigate account per person~~ were set aside (they would publish its whole interface, and a limited-role flaw is
  open).
- **Recordings are kept until the space runs out; snapshots 30 days** (owner, 29 November 2026: "as long as its
  allocated storage allows"; decision "Recordings are kept until the space runs out", P87, P46).
- **The trial runs with the open advisories, on the private network, with administrator accounts only** (owner, 27
  November 2026; decision "Camera recording trial with Frigate on TrueNAS", P46). Production is decided after the
  trial.
- **The ERP's `viewer` account is the one exception** (owner accepted, 29 November 2026): its token never reaches a
  browser, and the ERP forwards only allowed addresses.
- **Cameras stay separate from chat:** no camera events in chat (owner, 29 November 2026).
- **Accepted limit:** "play only" can't stop someone recording their screen.

## 5. In the code

| Part | Where |
|:--|:--|
| Rules: settings check, who may watch, the allow list | `erpnext_drive_integrations/cameras/rules.py` (`DEFAULT_ROLE`, `may_watch`) |
| Recorder calls | `cameras/recorder.py` |
| Calls | `cameras/api.py`: `authorize_stream` (the web server only), `day` |
| Page | `erpnext_drive_integrations/www/cameras.*`, `public/cameras/` (with hls.js 1.7.4) |
| Recorder settings | `integrations/frigate/config.yml` |
| Tests | `tests/test_cameras.py`, `tests/test_frigate.py` |
| Upstream register | FRIGATE-1 to FRIGATE-3, BUILD-2 |

**Settings:**

| Setting | Default | Who |
|:--|:--|:--|
| `cloud_cameras.role` | System Manager | admin, on the owner's word |
| `cloud_cameras.cameras` | none | admin |
| `cloud_features.cameras` | on | admin |
| Recording days | 3650 (a far ceiling; space decides) | `config.yml` |
| Snapshots | 30 days | `config.yml` |
| Recorder token cache | until ten minutes before it expires | fixed in code |

## 6. SOPs and related guides

- SOP: [cameras.md](../sop/cameras.md).
- Work items: P46, P87.
