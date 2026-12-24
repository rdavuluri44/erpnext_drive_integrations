# Site map maker (P298)

Makes one small map file per site for the fence drawing screen of the phone app, and sends it to the ERP. The app
downloads it once and shows it offline with MapLibre.

What is in the file (one PMTiles v3 file, a few MB for a box of 2 km x 2 km, zoom 10 to 16):

- the newest **Sentinel-2** picture of the box with little cloud (10 m per dot; read from the public Earth Search
  catalogue, `sentinel-2-c1-l2a`, no account), as JPEG tiles. No AI sharpening: a 10 m picture stays one;
- the ground's **relief** from the **Copernicus DEM GLO-30** (30 m), shaded into the picture (`--hillshade`, 0 = off);
- the **building outlines** of the box from **Microsoft Global ML Building Footprints** (heights where measured), in
  the file's metadata (`buildings`, GeoJSON) for grey 3D blocks in the app. They end with the pictures they were made
  from (2018 to 2023 for most of India): a new site is not in them, and a few places have none at all;
- with `--basemap`, **roads, water and green areas** from **OpenStreetMap**, out of our own copy of a part of Protomaps' file
  ("The roads copy" below), so the app can draw a sharp map: `roads` (lines, `class` major, minor or path; roads in tunnels
  and railways left out), `water` and `green` (polygons), cut to the box. A road that crosses the edge of a source tile
  (about 1 km) comes as two lines that meet. Without `--basemap` the map has none, and the tool says so;
- with `--google-heights <address of the test site>`, **building heights** (`height_m`) where Microsoft has none, from **Google Open Buildings 2.5D
  Temporal**, the newest year (2023). **For the test site only** (owner, 24 December 2026, #225): production only on his
  separate word. Off by default; without it nothing is asked of Google. It takes the address of the test site, and the tool
  stops before any download when `--server` is another address (scheme, host and port are compared). See "Heights".

A run takes three to four minutes, most of it the Sentinel-2 download.

When the source of the building outlines, of the heights, or our roads copy cannot be read, the tool stops and says which:
the server keeps the map it has, which may have them. With `--allow-missing` it makes the map without that part (for a first
map, or when the source is gone for good), and with `--state-dir` it does not count the scene as done, so the next run makes
the map again. To add roads to a map the server already has before a newer scene comes, run once without `--state-dir`.

## Heights (`--google-heights`, test site only)

These are **estimates** by Google's model from satellite pictures, not survey heights. Each outline gets the **median** of Google's heights (points of 1 m) inside it, counting only points Google too sees as
building (confidence 0.3 or more); less than half of the outline seen, or under 2 m: no height. The median, because the
edge of an outline takes in the street or a taller neighbour, which moves a mean or a highest value.

Google's picture and Microsoft's outlines lie some 5 to 10 m apart. So the tool first finds the one move (up to 18 m each
way, in steps of 2 m) that puts all outlines best on Google's buildings, and prints it. Only the reading of heights uses it:
the outlines in the file stay where Microsoft has them. **No outline gets a height** when there are fewer than 30, when the
best place is more than 18 m away, or when another place 6 m or more away fits nearly as well: in many rows of equal houses
each house also fits on its neighbour, and would get its height. The tool says so.

One move serves all outlines of a Google file. When 10 to 35 % of them lie 6 to 16 m differently from the rest, it cannot
fit both groups: in a simulation about 8 % of the heights were then wrong and still given (605 of 7,832). Whether real
outlines do this was not checked.

What to expect: the heights are Google's model estimates for 2023, not measured on site. Google states a mean error of
1.5 m, but checked it only in North America, Europe and Japan; for India the error is not known. The real sharpness is about
4 m, and heights end at 100 m: a taller tower shows as about 100 m at most. Where Microsoft drew a tower and its low
neighbours as one outline, the whole outline gets the height most of it has, so the tower looks too low.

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
  cut off or cannot be read: no map is made, the server keeps its map (unless `--allow-missing`).
- The roads copy is a local file: it is refused when it is not basemap version 4 with the layers the tool reads, does not
  cover the whole box, is empty or cut off, has none of the box's tiles, or holds a part over 4 MB (32 MB unpacked). It is
  read before any download, so a wrong path fails at once. When only some tiles of the box are not in it, the map is made
  without roads there and the tool says how many; copies made as below have them all, also of desert, forest and open sea
  (24 December 2026: none of 3,451 missing). Nothing is asked of Protomaps.
- With `--google-heights`, Google's lists of height files are checked against the size and MD5 the bucket publishes. Of the height files (hundreds
  of MB each) only the parts under the outlines are read, by HTTPS range requests through GDAL, as for the relief.
- Every address of a picture or of buildings must be https; any other is refused.
- The file's details (credits and building outlines) are measured before the upload: the server takes at most 8 MB of
  them. Over that, the map goes without green areas, then without water, path roads, buildings and at last the other
  roads, until it fits, and the tool says so.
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

### The roads copy

Our own copy of a part of OpenStreetMap, made once for all sites by a person, on any computer (owner, 24 December 2026: never
Protomaps' servers on each run; Protomaps asks the same). `pmtiles` is one program, version 1.31.2 of
https://github.com/protomaps/go-pmtiles/releases/tag/v1.31.2 . For a Linux x86_64 server take
`go-pmtiles_1.31.2_Linux_x86_64.tar.gz`; the SHA-256 is the one GitHub publishes for that file (read 24 December 2026):

```
cd "$(mktemp -d)" &&
curl -fLO https://github.com/protomaps/go-pmtiles/releases/download/v1.31.2/go-pmtiles_1.31.2_Linux_x86_64.tar.gz &&
echo "3ed7dbf4ec2e6dfe5e25b6f70d1ffc932729f93c86db353bf514dd71010a312f  go-pmtiles_1.31.2_Linux_x86_64.tar.gz" | sha256sum -c - &&
tar -xzf go-pmtiles_1.31.2_Linux_x86_64.tar.gz pmtiles &&
install -D -m 755 pmtiles /opt/site-map/bin/pmtiles
```

Then the copy; the newest daily file is named on https://maps.protomaps.com/builds . The `&&` keeps the old copy when the new
one stops partway:

```
/opt/site-map/bin/pmtiles extract https://build.protomaps.com/<yyyymmdd>.pmtiles /opt/site-map/roads.new --bbox=<W,S,E,N around all sites> &&
mv /opt/site-map/roads.new /opt/site-map/roads.pmtiles
```

A city of 30 km x 33 km was 19 MB and took 17 seconds (24 December 2026). Take a large area rather than one box per site:
Protomaps then does not see where the sites are. Make it again about every three months, and when a new site lies outside it;
every map file says from which day its roads are (`streets_source`).

### A site's map

```
/opt/site-map/.venv/bin/python tools/site_map/make_site_map.py --site <Field Site name> --center 17.4000,78.4000 \
    --basemap /opt/site-map/roads.pmtiles \
    --server http://<the ERP's private address>:<port> --allow-http --token-file /opt/site-map/token --state-dir /opt/site-map/state
```

`--bbox W,S,E,N` instead of `--center` (and `--size-km`, default 2); `--max-cloud 20` (percent); `--days 120`;
`--min-zoom 10 --max-zoom 16` (16 at most); `--out file.pmtiles` to keep a copy; `--no-upload` to only write it;
`--no-buildings`; `--allow-missing` and `--google-heights <address of the test site>` (above). Every five days, by cron (one line
per site; a line without `--basemap` replaces a map that has roads by one without them):

```
17 3 */5 * * /opt/site-map/.venv/bin/python /opt/site-map/tools/site_map/make_site_map.py --site SITE-1 --center 17.4,78.4 --basemap /opt/site-map/roads.pmtiles --server http://<the ERP's private address>:<port> --allow-http --token-file /opt/site-map/token --state-dir /opt/site-map/state
```

## Credits (written into every file's `attribution`, shown by the app)

- "Contains modified Copernicus Sentinel data <year>" (the scene's year; Copernicus Sentinel data licence).
- "produced using Copernicus WorldDEM-30 © DLR e.V. 2010-2014 and © Airbus Defence and Space GmbH 2014-2018 provided
  under COPERNICUS by the European Union and ESA; all rights reserved", with the licence's sentence that the
  organisations in charge of the Copernicus programme do not incur any liability for any use of it (licence, article 6).
- "Building footprints: Microsoft Global ML Building Footprints (CDLA Permissive 2.0)".
- "Roads, water and green areas: © OpenStreetMap contributors (ODbL, https://www.openstreetmap.org/copyright)", as
  https://osmfoundation.org/wiki/Licence/Attribution_Guidelines asks: the name, the licence and the link.
- "Building heights: estimates adapted from Google Open Buildings 2.5D Temporal Dataset <year> (CC BY 4.0,
  https://creativecommons.org/licenses/by/4.0/)": the maker, the licence and that we changed it (CC BY 4.0, section
  3(a)); the licence is on https://sites.research.google/gr/open-buildings/temporal/ .

Only what is really in the file is credited; all together are about 720 characters (the server takes 2,000).

Tests: `python tests/test_site_map_maker.py` (offline, standard library and Pillow; one test of the heights
runs only where rasterio is installed).
