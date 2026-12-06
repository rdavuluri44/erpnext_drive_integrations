# Open-source projects

> Generated from `docs/open-source.json` by `tools/open_source.py render`; edit the JSON. Every project we
> use, borrow code from or evaluate, with its licence, where we use it and how we track it (P35). Licences
> as read from each repository on the date of the entry; "to verify" where the repository states none.

## In use

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Frappe Framework](https://github.com/frappe/frappe) | MIT | erp-addon-shell, portal-sso, drive-store | daily watch: `frappe` |  |
| [ERPNext](https://github.com/frappe/erpnext) | GPL-3.0 | erp-addon-shell, custom-hr, onboarding | daily watch: `erpnext` |  |
| [Frappe HR](https://github.com/frappe/hrms) | GPL-3.0 | erp-addon-shell, custom-hr | daily watch: `hrms` |  |
| [India Compliance](https://github.com/resilient-tech/india-compliance) | GPL-3.0 | onboarding | daily watch: `india_compliance` |  |
| [India Payroll](https://github.com/frappe/india-payroll) | GPL-3.0 | erp image | daily watch: `india_payroll` |  |
| [Frappe Insights](https://github.com/frappe/insights) | AGPL-3.0 | insights-adapter | daily watch: `insights` |  |
| [Frappe Builder](https://github.com/frappe/builder) | MIT | P171 (ERP core image; visual page builder) | daily watch: `builder` |  |
| [Payment Integration Utils](https://github.com/resilient-tech/payment_integration_utils) | GPL-3.0 | erp image | daily watch: `payment_integration_utils` |  |
| [RazorpayX Integration](https://github.com/resilient-tech/razorpayx-integration) | GPL-3.0 | erp image | daily watch: `razorpayx_integration` |  |
| [Frappe Bench](https://github.com/frappe/bench) | GPL-3.0 | deployment (build) | daily watch: `frappe-bench` |  |
| [frappe_docker (official build recipe)](https://github.com/frappe/frappe_docker) | MIT | deployment | daily watch: `frappe_docker` |  |
| [Frappe Suite app logos](https://github.com/frappe/suite) | AGPL-3.0 | erp-addon-shell | artwork copied once (LICENSES.md); no code runs |  |
| [authentik](https://github.com/goauthentik/authentik) | MIT (core; enterprise features under their own licence) | authentik-identity, portal-sso | daily watch: `ghcr.io/goauthentik/server` |  |
| [ownCloud Infinite Scale](https://github.com/owncloud/ocis) | Apache-2.0 | drive, drive-store | daily watch: `owncloud/ocis` |  |
| [ownCloud Web](https://github.com/owncloud/web) | AGPL-3.0 | drive | shipped inside ownCloud Infinite Scale releases, which are watched | upstream repository archived on 23 November 2026; the web client lives on in ocis (services/web); to verify where development continues |
| [ocis-konnectd](https://github.com/owncloud/ocis-konnectd) | Apache-2.0 | deployment (native clients) | daily watch: `ocis-konnectd` | upstream repository archived since 2020; we pin it for the native sign-in clients |
| [ONLYOFFICE Docs](https://github.com/ONLYOFFICE/DocumentServer) | AGPL-3.0-only with additional terms | onlyoffice-editor | daily watch: `onlyoffice/documentserver` |  |
| [Stalwart Mail Server](https://github.com/stalwartlabs/stalwart) | AGPL-3.0 (or the commercial SEL) | mail | daily watch: `stalwartlabs/stalwart` |  |
| [Bulwark Webmail](https://github.com/bulwarkmail/webmail) | AGPL-3.0-only (integrations/mail/LICENSE.upstream) | mail | daily watch: `bulwark-webmail` |  |
| [Paperless-ngx](https://github.com/paperless-ngx/paperless-ngx) | GPL-3.0 | dms | daily watch: `ghcr.io/paperless-ngx/paperless-ngx` |  |
| [Apache Tika](https://github.com/apache/tika) | Apache-2.0 | document-worker | daily watch: `apache/tika` |  |
| [Gotenberg](https://github.com/gotenberg/gotenberg) | MIT | document-worker | daily watch: `gotenberg/gotenberg` |  |
| [Coolify](https://github.com/coollabsio/coolify) | Apache-2.0 | deployment | daily watch: `coolify` |  |
| [Traefik](https://github.com/traefik/traefik) | MIT | deployment | daily watch: `traefik` |  |
| [nginx](https://nginx.org) | BSD-2-Clause | deployment, website | daily watch: `nginx` |  |
| [Docker Engine (Moby)](https://github.com/moby/moby) | Apache-2.0 | hosts | daily watch: `docker` |  |
| [MariaDB](https://github.com/MariaDB/server) | GPL-2.0 | erp | daily watch: `mariadb` |  |
| [PostgreSQL](https://www.postgresql.org) | PostgreSQL License | dms, identity | daily watch: `postgres` |  |
| [Redis](https://github.com/redis/redis) | AGPL-3.0, RSALv2 or SSPLv1 (Redis 8; we run 8.x) | erp, dms, identity | daily watch: `redis` |  |
| [Python](https://github.com/python/cpython) | PSF-2.0 | erp image, tools | daily watch: `python` |  |
| [Node.js](https://github.com/nodejs/node) | MIT | erp image (build), mail overlay (build) | daily watch: `node`, `node-build` |  |
| [CoreDNS](https://github.com/coredns/coredns) | Apache-2.0 | private DNS | daily watch: `coredns/coredns` |  |
| [Tailscale](https://github.com/tailscale/tailscale) | BSD-3-Clause | hosts (mesh) | daily watch: `tailscale` |  |
| [Linux kernel](https://kernel.org) | GPL-2.0 | hosts | daily watch: `linux` |  |
| [Ubuntu](https://ubuntu.com) | various free licences (Canonical) | hosts | daily watch: `ubuntu` |  |
| [TrueNAS](https://www.truenas.com) | GPL-3.0 (to verify) | backup host, test host | daily watch: `truenas` |  |
| [Frigate](https://github.com/blakeblackshear/frigate) | MIT | frigate (P46 trial) | daily watch: `frigate` | one-camera trial on the TrueNAS trial host, private network only (P46) |
| [hls.js](https://github.com/video-dev/hls.js) | Apache-2.0 | cameras (P87): recordings in browsers without native HLS | a copied browser file, not an image or a lock entry: compare with the latest release at every Frigate upgrade (register FRIGATE-1) | 1.7.4 light build copied into erpnext_drive_integrations/public/cameras/ with its licence; npm integrity checked; no advisories (OSV and GitHub, 29 November 2026); the player Frigate's own interface uses |
| [OpenVINO Open Model Zoo (SSDLite MobileNet v2)](https://github.com/openvinotoolkit/open_model_zoo) | Apache-2.0 | frigate (P46 trial) | detection model bundled inside the Frigate image; it changes only with Frigate, which is watched |  |
| [restic](https://github.com/restic/restic) | BSD-2-Clause | backup | daily watch: `restic` |  |
| [RustFS](https://github.com/rustfs/rustfs) | Apache-2.0 | backup | daily watch: `rustfs` |  |
| [Grafana](https://github.com/grafana/grafana) | AGPL-3.0 | monitoring | daily watch: `grafana/grafana` |  |
| [Loki](https://github.com/grafana/loki) | AGPL-3.0 | monitoring | daily watch: `grafana/loki` |  |
| [Alloy](https://github.com/grafana/alloy) | Apache-2.0 | monitoring | daily watch: `grafana/alloy` |  |
| [Prometheus](https://github.com/prometheus/prometheus) | Apache-2.0 | monitoring | daily watch: `prom/prometheus` |  |
| [node_exporter](https://github.com/prometheus/node_exporter) | Apache-2.0 | monitoring | daily watch: `prom/node-exporter` |  |
| [cAdvisor](https://github.com/google/cadvisor) | Apache-2.0 | monitoring | daily watch: `ghcr.io/google/cadvisor` |  |
| [Expo and Expo Router](https://github.com/expo/expo) | MIT | mobile-app | app dependencies follow the app lock file; not yet in the daily watch (gap, P35) |  |
| [React Native](https://github.com/react/react-native) | MIT | mobile-app | app dependencies follow the app lock file; not yet in the daily watch (gap, P35) |  |
| [React](https://github.com/react/react) | MIT | mobile-app | app dependencies follow the app lock file; not yet in the daily watch (gap, P35) |  |
| [MediaPipe (Face Landmarker)](https://github.com/google-ai-edge/mediapipe) | Apache-2.0 (code and model) | P95, custom-hr (P135), mobile-app | the model is fetched from Google's versioned model URL and pinned by SHA-256; a new version only through a pull request | the phone finds the face and its points with face_landmarker.task (model float16/1, SHA-256 64184e22), pinned by commit and SHA-256 in deployment/face-models.json (phone_sources) and served read-only to field attendance phones (tools/fetch_face_addon.py, P135); licence file from the repository at release v1.2.3 (1b9800ed) |
| [OpenCV (opencv-python-headless)](https://github.com/opencv/opencv) | Apache-2.0 | custom-hr (P95), erp image | already in the ERP image through an upstream app, pinned at 5.0.0.93 in deployment/python-constraints.txt (no advisories, OSV, 26 November 2026); Python packages are not in the daily watch yet (gap) | runs the face models on the server |
| [YuNet (OpenCV Zoo)](https://github.com/opencv/opencv_zoo) | MIT | custom-hr (P95) | daily watch: `opencv_zoo` | face detector, pinned by commit and SHA-256 (deployment/face-models.json); its SFace recogniser was used from 26 to 29 November 2026 and replaced by AuraFace (training data unverified, asked upstream in opencv/opencv_zoo#313) |
| [AuraFace v1](https://huggingface.co/fal/AuraFace-v1) | Apache-2.0 | custom-hr (P95) | Hugging Face model repository without releases or a feed the daily watch reads; pinned by commit, a new version only through a pull request | face recogniser glintr100.onnx only, pinned by commit af6d057 and SHA-256 (deployment/face-models.json); trained on a commercial dataset it does not name; not a copy of InsightFace's non-commercial file of the same name (checksums differ); the repository's other files are InsightFace's and are not used |
| [MiniFASNet ONNX weights (face-anti-spoofing)](https://github.com/yakhyo/face-anti-spoofing) | Apache-2.0 | custom-hr (P95) | daily watch: `face_anti_spoofing` | live-face check: Silent-Face's MiniFASNet V2 and V1SE weights (Minivision, Apache-2.0) as ONNX, release 'weights' of 20 December 2025, pinned by SHA-256; training data not published; the phone app's float32 LiteRT copies are built by us from these ONNX files in deployment/face-models/minifasnet-litert/ (convert.py, SHA256SUMS, rebuild steps) |
| [onnx2tf](https://github.com/PINTO0309/onnx2tf) | MIT | P95 (build): MiniFASNet ONNX to LiteRT for the phone app | daily watch: `onnx2tf` | 1.28.8, the ONNX to LiteRT converter, pinned with hashes in deployment/face-models/minifasnet-litert/requirements.txt (build exposure: advisories and licence watched); run with the network blocked (it would download sample images); includes onnx-tensorflow code (Apache-2.0, IBM and LeapMind); licences read from the installed package, 1 December 2026 |
| [TensorFlow](https://github.com/tensorflow/tensorflow) | Apache-2.0 | P95 (build): MiniFASNet ONNX to LiteRT for the phone app | daily watch: `tensorflow` | 2.19.0, the LiteRT converter onnx2tf calls, pinned with hashes in deployment/face-models/minifasnet-litert/requirements.txt (build exposure: advisories and licence watched); licence read from the installed package |
| [LiteRT (ai-edge-litert)](https://github.com/google-ai-edge/LiteRT) | Apache-2.0 | P95 (build): MiniFASNet ONNX to LiteRT for the phone app | daily watch: `ai-edge-litert` | 2.4.1, the Python interpreter onnx2tf imports and the runtime of the equivalence check, pinned with hashes in deployment/face-models/minifasnet-litert/requirements.txt (build exposure: advisories and licence watched); licence read from the installed package |
| [ONNX](https://github.com/onnx/onnx) | Apache-2.0 | P95 (build): MiniFASNet ONNX to LiteRT for the phone app | daily watch: `onnx` | 1.17.0, reads the model for onnx2tf, pinned with hashes in deployment/face-models/minifasnet-litert/requirements.txt (build exposure: advisories and licence watched); licence read from the installed package; 13 GitHub advisories at 1.17.0 (4 high) about loading untrusted models, external data, symlinks and the model hub, accepted for this offline build on trusted pinned input (docs/decisions.md, 1 December 2026) |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | MIT | P95 (build): MiniFASNet ONNX to LiteRT for the phone app | daily watch: `onnxruntime` | 1.18.1, the reference in onnx2tf's ONNX-against-TensorFlow check, pinned with hashes in deployment/face-models/minifasnet-litert/requirements.txt (build exposure: advisories and licence watched); licence read from the installed package; its GitHub repository did not answer on 1 December 2026, releases continue on PyPI and it is watched through OSV |
| [ControlFace10K](https://huggingface.co/datasets/HuMInGameLab/ControlFace10K) | CC BY 4.0 | custom-hr (P95) | a fixed dataset, used once to make the test crowd (tools/make_face_test_crowd.py) | 3,336 synthetic people, kept as AuraFace numbers only (no picture) in the test-site crowd (custom_hr/test_crowd/); credit: ControlFace10K by HuMInGameLab; also on the phone as strangers.bin (the same 3,336 people with the phone's alignment, built by the developer, pinned by SHA-256, P135), and on every site for the margin over strangers |
| [Synapse](https://github.com/element-hq/synapse) | AGPL-3.0 | chat | daily watch: `ghcr.io/element-hq/synapse` |  |
| [Matrix Authentication Service](https://github.com/element-hq/matrix-authentication-service) | AGPL-3.0 | chat | daily watch: `ghcr.io/element-hq/matrix-authentication-service` | its page templates are copied, with their headers, into integrations/chat/mas-templates; one page changed (register CHAT-10) |
| [Sygnal](https://github.com/element-hq/sygnal) | AGPL-3.0 | chat | daily watch: `matrixdotorg/sygnal` |  |
| [Firebase Cloud Messaging (Google service)](https://firebase.google.com/docs/cloud-messaging) | Google APIs Terms of Service (a service, not open source) | mobile-push, chat | an outside service with no version we pin; the server only calls its HTTP v1 interface with the project's service-account key | carries phone alerts to the app (approvals through mobile-push, chat through the chat stack's gateway); no Google code is included in this repository |
| [Element Web](https://github.com/element-hq/element-web) | AGPL-3.0 | chat | daily watch: `ghcr.io/element-hq/element-web` |  |
| [LiveKit server](https://github.com/livekit/livekit) | Apache-2.0 | chat | daily watch: `livekit/livekit-server` | the call server for chat calls (P140) |
| [lk-jwt-service](https://github.com/element-hq/lk-jwt-service) | AGPL-3.0 | chat | daily watch: `ghcr.io/element-hq/lk-jwt-service` | gives people of our chat server a ticket into a call (P140); Element also offers it under a commercial licence |
| [Element Call](https://github.com/element-hq/element-call) | AGPL-3.0 | chat | shipped inside Element Web (0.28.2 in 1.12.36), so it changes only with the pinned Element Web image, whose watch covers it | the call screen, as Element Web 1.12.36 ships it (0.28.2); not pinned on its own |
| [Kokoro-82M (ONNX, onnx-community)](https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX) | Apache-2.0 | custom-hr (P135), mobile-app | Hugging Face model repository without releases or a feed the daily watch reads; pinned by commit | the phone's optional guidance voice: model_quantized.onnx (int8, as kokoro_q8.onnx), the voices af_heart and af_bella and tokenizer.json, pinned by commit and SHA-256 in deployment/face-models.json (phone_sources) and served read-only to field attendance phones (tools/fetch_face_addon.py, P135) at 1939ad2a; the licence is stated in the model cards (this one and hexgrad/Kokoro-82M at f3ff357: "Apache-licensed weights"), which are served as its notice; neither repository has a separate licence file |
| [misaki](https://github.com/hexgrad/misaki) | Apache-2.0 | custom-hr (P135), mobile-app | data files pinned by commit and SHA-256; a new version only through a pull request | the voice's word sounds us_gold.json and us_silver.json, pinned by commit and SHA-256 in deployment/face-models.json (phone_sources) and served read-only to field attendance phones (tools/fetch_face_addon.py, P135) at fba12365, with its LICENSE |

## Code borrowed into this repository

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Android key attestation sample library](https://github.com/google/android-key-attestation) | Apache-2.0 | custom-hr (P135) | archived by Google; a fixed test sample, used only by tests/test_attestation.py | one real attestation certificate chain from its test resources (commit f9846cd, algorithm_EC_SecurityLevel_TEE), copied unchanged with its licence note into tests/attestation/ as a test fixture; no code copied |
| [ICT FaceKit](https://github.com/USC-ICT/ICT-FaceKit) | MIT | custom-hr (P135), mobile-app | last change 2020; used once to derive one file | the source of ict468.bin, a face shape model on MediaPipe's 468 points made by the developer from the light model (no file of the repository is it); guidance only, it decides nothing; built by us, pinned by SHA-256, with ICT FaceKit's LICENSE (da5f95a) served as its notice |

## Being evaluated or chosen, not in the code yet

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| eKYC India | to verify | P03 | — | official source staged, app not installed (P03); record its repository and licence when adopted |
| [frappe_whatsapp](https://github.com/shridarpatil/frappe_whatsapp) | to verify (GitHub reports no standard licence) | P04 | — | planned under P04, not installed |
| [OpenCloud](https://github.com/opencloud-eu/opencloud) | Apache-2.0 (server, reva); AGPL-3.0 (web, web-extensions); GPL-2.0 (desktop, Android); GPL-3.0 (iOS); no CLA | P126 | — | fork of ownCloud Infinite Scale (January 2025), considered for the Drive and set aside for now (owner, 30 November 2026): the Drive stays on oCIS and moves to 9.0 (P126). A short trial on the test VM (removed the same day) opened our oCIS data in place with versions, deleted items, tags and members kept; editor saving and browser sign-in were not tested. Not installed. OpenCloud logos need written consent for commercial use |
| [Headscale](https://github.com/juanfont/headscale) | BSD-3-Clause | P29, P82 | — | planned own mesh server (P29); also the later complement for computer binding (P82) |
| [Eigen (inside LiteRT and MediaPipe, phone app)](https://gitlab.com/libeigen/eigen) | MPL-2.0 | P50, mobile-app (#212): compiled into LiteRT 1.4.2 and MediaPipe 1.2.3, which run the face part on the phone | — | the phone app (#212, not merged) ships Eigen inside the LiteRT and MediaPipe libraries; no file of LiteRT 1.4.2 or MediaPipe 1.2.3 names the Eigen commit they were built with (MediaPipe's notice says only "Eigen 3.3.90"). The owner, 2 December 2026 (10.1 on #225, "go, all as recommended"): the app's notices name Eigen, its licence MPL-2.0 and point to the Eigen project, without naming a commit; enough for the notice. Status becomes adopted, watched through LiteRT and MediaPipe, when the app joins main |
| [Silent-Face-Anti-Spoofing](https://github.com/minivision-ai/Silent-Face-Anti-Spoofing) | Apache-2.0 | P95 | — | unmaintained since 2020; one liveness signal only |
| [UniFace](https://github.com/yakhyo/uniface) | MIT (some weights under their own licence) | P95 | — | maintained packaging of the anti-spoofing weights |
| [smallstep step-ca](https://github.com/smallstep/certificates) | Apache-2.0 | P82 | — | chosen for computer certificates (owner, 26 November 2026); advisories to check before adoption |
| [Android identity-samples (MyVault)](https://github.com/android/identity-samples) | Apache-2.0 | P82 | — | structure to borrow for the passkey provider; credit and notice when code is copied |
| [KeePassDX](https://github.com/Kunzisoft/KeePassDX) | GPL-3.0 | P82 | — | reference passkey provider; GPL code only in the public mobile module |
| [Password Store, Passkey Edition](https://github.com/pando85/Android-Password-Store) | GPL-3.0 | P82 | — | reference passkey provider (fork of the archived Android-Password-Store) |
| [React Native VisionCamera](https://github.com/margelo/react-native-vision-camera) | MIT | P95 | — | camera frames for our own MediaPipe plugin |
| [microG (GmsCore)](https://github.com/microg/GmsCore) | Apache-2.0 | P82 | — | reference for the message layouts of the own QR route in the P82 trial app (mobile/trials/passkey-android; written from the public standard, no file copied); its adoption check as a component is still to be recorded in P82 |
| [DB-IP Lite (IP to city database)](https://db-ip.com/db/lite.php) | CC BY 4.0 | P82 | — | one of two free IP location databases for unusual-sign-in alerts; attribution required |
| [MaxMind GeoLite2](https://dev.maxmind.com/geoip/geolite2-free-geolocation-data) | GeoLite2 End User Licence Agreement (free, not an open-source licence) | P82 | — | the other candidate; the format authentik reads natively; needs a free account |
| [AndroidX Credentials and Biometric](https://github.com/androidx/androidx) | Apache-2.0 | P82 | — | P82 trial app (mobile/trials/passkey-android), never shipped; credentials 1.6.0 and biometric 1.1.0, no open advisories (OSV, 26 November 2026) |
| [OkHttp](https://github.com/square/okhttp) | Apache-2.0 | P82 | — | P82 trial app (mobile/trials/passkey-android), never shipped; 4.12.0 for the relay connection, no open advisories (OSV, 26 November 2026) |
| [JUnit 4](https://github.com/junit-team/junit4) | EPL-1.0 | P82 | — | P82 trial app (mobile/trials/passkey-android), never shipped; 4.13.2, tests only |
| [Google code scanner (play-services-code-scanner)](https://developers.google.com/ml-kit/vision/barcode-scanning/code-scanner) | Android Software Development Kit licence (not open source) | P82 | — | P82 trial app (mobile/trials/passkey-android), never shipped; 16.1.0 reads the QR code; needs Google Play services, so the real app needs another reader for phones without them |
| [Jetpack Compose and AndroidX (native app)](https://github.com/androidx/androidx) | Apache-2.0 | P50 | — | mobile-native (in progress, not shipped): Compose BOM 2026.09.00, Activity 1.12.4, Biometric 1.1.0 (which brings Fragment 1.2.5, used for the fingerprint question); no open advisories (OSV, 26 November 2026) |
| [Firebase Cloud Messaging for Android](https://github.com/firebase/firebase-android-sdk) | Apache-2.0 | P50 | — | mobile-native (in progress, not shipped): firebase-messaging 26.0.2 (published 11 November 2026) for alerts while the app is closed; the messaging part only, no analytics, no settings file and no build plug-in. It brings Google Play services base, tasks and cloud-messaging, Firebase common, installations and datatransport, AndroidX DataStore 1.1.7 and Okio 3.4.0. All 63 resolved versions asked in OSV on 28 November 2026: no open advisory in any version the app uses (play-services-basement 17.0.0 appears only as metadata and is replaced by 18.9.0, which has the fix for GHSA-cm6r-892j-jv2g) |
| [Kotlin](https://github.com/JetBrains/kotlin) | Apache-2.0 | P50 | — | mobile-native (in progress, not shipped): 2.2.10 with the Android Gradle plugin 9.2.1; the two old standard-library advisories in OSV were fixed before 1.6 |
| [Robolectric](https://github.com/robolectric/robolectric) | MIT | P50 | — | mobile-native tests only (screen tests on the computer): 4.18, no open advisories (OSV, 26 November 2026) |
| [Gradle](https://github.com/gradle/gradle) | Apache-2.0 | P50 | — | mobile-native build tool (developers and the CI job): 9.9.2 or newer; 9.9.2 fixes the critical and high advisories published up to 19 November 2026 (GitHub Security Advisories, 27 November 2026) |
| [Pebble](https://github.com/letsencrypt/pebble) | MPL-2.0 | P11 | — | Let's Encrypt's ACME test server, for a local rehearsal of the certificate switch (P11) only; not shipped. v2.10.3 (11 Nov 2026), release checksums verified. |
| [matrix-rust-sdk](https://github.com/matrix-org/matrix-rust-sdk) | Apache-2.0 | P73, P50 | — | Matrix client library for the phone app, through its Kotlin bindings; adoption check passed 27 November 2026 (use 0.20.0 or later) |
| [Ltt.rs](https://codeberg.org/iNPUTmice/lttrs-android) | Apache-2.0 | P109 | — | Android JMAP client; its JMAP library code may be borrowed for the light mail client. Little upkeep (library last changed April 2025), so we maintain our copy |
| [Vikunja](https://github.com/go-vikunja/vikunja) | AGPL-3.0 | P121 | — | considered for team tasks and set aside for now (owner, 28 November 2026): tasks are built inside ERPNext. The alternative on record: sign-in through authentik in the free edition, v2.8.0 of 5 November 2026; one main developer and 131 advisories in 12 months. Not installed |
| [Frappe Gameplan](https://github.com/frappe/gameplan) | AGPL-3.0 | P121 | — | considered for team tasks and set aside for now (owner, 28 November 2026): young (v0.1.38), mostly one developer, built around discussions. Not installed |
| [Debian](https://www.debian.org) | free software (Debian Free Software Guidelines), per package | P166 | — | thin clients (P166): chosen by the owner, 2 December 2026, as the thin-client system: Debian 13, minimal, built by a script in this repository, run in memory. Not built yet |
| [Chromium](https://chromium.googlesource.com/chromium/src) | BSD-3-Clause (and bundled third-party licences) | P166 | — | thin clients (P166): the kiosk browser, from Debian's packages; chosen over Firefox, which cannot use a phone as the passkey on Linux (Mozilla bug 1543674) |
| [cage](https://github.com/cage-kiosk/cage) | MIT (to verify from the licence file at the pinned version) | P166 | — | thin clients (P166): the Wayland kiosk compositor that shows one full-screen browser |
| [iPXE](https://github.com/ipxe/ipxe) | GPL-2.0-or-later, parts UBDL (to verify) | P166, P48 | — | thin clients (P166): the network boot loader served over TFTP by the branch router; also a candidate to carry in coreboot firmware |
| [Alpine Linux](https://alpinelinux.org) | free software, per package | P166 | — | thin clients (P166): the alternative on record (lighter, about 200 MB), set aside 2 December 2026: Chromium sits in its community repository with fixes for about six months per release |
| [LTSP](https://github.com/ltsp/ltsp) | GPL-3.0-or-later (to verify) | P166 | — | thin clients (P166): considered and set aside 2 December 2026: last release 23.02, and it needs a Linux server at each branch |
| [ThinStation](https://github.com/Thinstation/thinstation) | to verify | P166 | — | thin clients (P166): considered and set aside 2 December 2026: one maintainer, last tagged release 6.3.0 (late 2024), old browser |
| [Porteus Kiosk](https://porteus-kiosk.org) | to verify (licence file not fully read) | P166 | — | thin clients (P166): considered and set aside 2 December 2026: security updates are a paid service |
| [FusionPBX](https://github.com/fusionpbx/fusionpbx) | MPL-1.1 | pbx (P167 trial) | daily watch: `fusionpbx` | office phone system's admin screen, on trial on its own VM (P167): pinned 5.6 branch commit, sign-in through authentik being tried; installed by its official installer (fusionpbx/fusionpbx-install.sh, pinned commit, run not copied) |
| [FreeSWITCH](https://github.com/signalwire/freeswitch) | MPL-1.1 | pbx (P167 trial) | daily watch: `freeswitch` | the office phone system's telephone engine under FusionPBX (P167 trial), 1.11.4 built from source |
| [sofia-sip](https://github.com/freeswitch/sofia-sip) | LGPL-2.1 | pbx (P167 trial) | daily watch: `sofia-sip` | FreeSWITCH's SIP library (P167 trial), pinned commit after 1.13.19 |
| [spandsp](https://github.com/freeswitch/spandsp) | LGPL-2.1 | pbx (P167 trial) | — | FreeSWITCH's fax and tone library (P167 trial), pinned commit |
| [libks](https://github.com/signalwire/libks) | MIT | pbx (P167 trial) | — | FreeSWITCH's support library (P167 trial), pinned commit |
| [Asterisk](https://github.com/asterisk/asterisk) | GPL-2.0 | P167 | — | alternative on record for the office phone system (P167, decision log 2 December 2026); not installed |
| [FusionPBX OpenID Connect app](https://github.com/fusionpbx/fusionpbx-app-open_id) | MPL-1.1 | pbx (P167 trial) | — | sign-in to the phone system's admin page through authentik, with its generic plugin (P167 trial); pinned commit, no licence file (MPL 1.1 file headers) |

## Used before

| Project | Licence | Used in | Tracked | Note |
|---|---|---|---|---|
| [Raven](https://github.com/frappe/raven) | AGPL-3.0 | erp image | — | removed from the ERP image in P108 (owner, 27 November 2026); Matrix replaces it as the internal chat (P73) |
| [Collabora Online](https://github.com/CollaboraOnline/online) | MPL-2.0 (to verify; GitHub reports no standard licence) | editor | — | used until November 2026, replaced by ONLYOFFICE Docs, P42 |
