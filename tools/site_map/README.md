# Site map maker (P298)

Makes one small map file per site for the fence drawing screen of the phone app, and sends it to the ERP. The app
downloads it once and shows it offline with MapLibre.

What is in the file (one PMTiles v3 file, a few MB for a box of 2 km x 2 km, zoom 10 to 16):

- the newest **Sentinel-2** picture of the box with little cloud (10 m per dot; read from the public Earth Search
  catalogue, `sentinel-2-c1-l2a`, no account), as JPEG tiles. No AI sharpening: a 10 m picture stays one;
- the ground's **relief** from the **Copernicus DEM GLO-30** (30 m), shaded into the picture (`--hillshade`, 0 = off);
- the **building outlines** of the box from **Microsoft Global ML Building Footprints** (heights where measured), in
  the file's metadata (`buildings`, GeoJSON) for grey 3D blocks in the app. They end with the pictures they were made
  from (2018 to 2023 for most of India): a new site is not in them.

When no scene is newer and clear enough (the monsoon), the tool stops and the server keeps the map it has.

## Where it runs

Any Linux machine with Python 3.12 or newer and internet access: the owner's server or a build machine; the owner
decides. It does not run inside the ERP. It needs about 200 MB for its packages, a few MB per site, and room in the
temporary folder for one whole Sentinel-2 picture while a site is made (up to a few hundred MB, removed after).

```
python3 -m venv /opt/site-map/.venv
/opt/site-map/.venv/bin/pip install --require-hashes -r tools/site_map/requirements.txt
```

Every package file is pinned by its SHA-256 (`--require-hashes`): pip refuses a file that is not the one pinned.

## What it checks in its downloads

- The Sentinel-2 picture: downloaded whole and checked against the SHA-256 and size that Earth Search publishes for
  it (`file:checksum`, `file:size`). No published checksum, or a mismatch: nothing is sent, the server keeps its map. It stops
  reading as soon as more than the published size arrives (2 GB at most when no size is published); a published size over 2 GB is refused before the download.
- The relief (Copernicus DEM on AWS) and the building outlines (Microsoft's index lists each part's size only): their
  sources publish no checksum, so they are fetched over HTTPS only. A relief cell that cannot be read is left out.
- A building part is read up to its listed size (the index rounds it to one decimal) and unpacked line by line, to at
  most 20 times that. More, a part over 512 MB, one without a listed size, or a part or index (64 MB at most) that arrives
  cut off or cannot be read: no map is made, the server keeps its map.
- Every address of a picture or of buildings must be https; any other is refused.
- The file's details (credits and building outlines) are measured before the upload: the server takes at most 8 MB of
  them (about 32,000 buildings). Over that, the map goes without buildings and the tool says so.
- The Earth Search answer itself is read over HTTPS; it carries the picture's checksum.

## The upload token

The tool sends the file with a token that can do only this. The ERP keeps only its SHA-256:

1. Make a token: `python3 -c "import secrets; print(secrets.token_urlsafe(32))"`. Keep it in the password manager.
2. On the ERP site, put its hash in the site config: `"custom_hr_site_map": {"upload_token_sha256": "<sha256 hex>"}`
   (`printf %s "$TOKEN" | sha256sum`).
3. Where the tool runs, keep the token in a file only its user may read (`chmod 600`), or in the environment
   variable `SITE_MAP_TOKEN`. Never on the command line: it would show in the process list and the shell history.

Send to the ERP's own address on the server or private network (`--allow-http` only there); the upload call is not
published through the sign-in gateway: on the public address it is stopped, and the tool says so (it never follows
the gateway's redirect, which would carry the token to the sign-in page).

## Use

```
/opt/site-map/.venv/bin/python tools/site_map/make_site_map.py --site <Field Site name> --center 17.4000,78.4000 \
    --server http://<the ERP's private address>:<port> --allow-http --token-file /opt/site-map/token --state-dir /opt/site-map/state
```

`--bbox W,S,E,N` instead of `--center` (and `--size-km`, default 2); `--max-cloud 20` (percent); `--days 120`;
`--min-zoom 10 --max-zoom 16` (16 at most); `--out file.pmtiles` to keep a copy; `--no-upload` to only write it;
`--no-buildings`. Every five days, by cron (one line per site):

```
17 3 */5 * * /opt/site-map/.venv/bin/python /opt/site-map/tools/site_map/make_site_map.py --site SITE-1 --center 17.4,78.4 --server http://<the ERP's private address>:<port> --allow-http --token-file /opt/site-map/token --state-dir /opt/site-map/state
```

## Credits (written into every file's `attribution`, shown by the app)

- "Contains modified Copernicus Sentinel data <year>" (the scene's year; Copernicus Sentinel data licence).
- "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided
  under COPERNICUS by the European Union and ESA; all rights reserved", with the licence's sentence that the
  organisations in charge of the Copernicus programme do not incur any liability for any use of it (licence, article 6).
- "Building footprints: Microsoft Global ML Building Footprints (CDLA Permissive 2.0)".

Tests: `python tests/test_site_map_maker.py` (offline, standard library and Pillow only).
