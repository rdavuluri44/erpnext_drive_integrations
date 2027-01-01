# SOP: Recording a site's boundary (P177)

**Purpose:** give a site an accurate attendance area by walking its edge, so check-ins are accepted anywhere on the
site and refused outside it.

**Who:** the admin, or a person the admin invites (usually the site engineer). The project manager is told when a
boundary changes.

**When:** a new site; a site whose area changed (new land, a road closed off); a boundary that turned out wrong
(people inside refused, or the road outside accepted).

## Inviting someone (the admin)
1. In the admin screen, choose the site and the person, and issue an invitation. The invitation covers one recording
   and lasts 24 hours by default (the admin may set 1–72 hours).
2. Give it to the person in the app, never pasted in a chat. Cancel it if plans change.

## Walking the edge (the admin or the invited person)
1. Stand at a corner of the site, outdoors, with a clear sky. Start the recording.
2. Walk the site's edge in one direction (do not cross back). Record a point at every corner and bend, or let the
   app record as you walk. Wait for a good GPS fix at each point: the app refuses a point that is not accurate
   enough (20 m by default).
3. Finish back at the start. Close the recording. The server checks it: at least three points, no crossing sides, an
   area that fits one site. If it is refused, the app says why; walk it again.

## Tapping the corners instead (P302)
1. Open the walk page and choose "Tap the corners" (offered while the admin has it switched on).
2. Walk to the first corner, outdoors where possible. Tap "This is a corner". If the app says the place is not exact
   enough, wait a moment or step into the open away from walls and trees, then tap again.
3. Go round the site in one direction and tap at every corner and bend.
4. **A corner you cannot reach** (inside a neighbour's fence, on a slope, in water, by a busy road or a viaduct): go to
   the nearest spot you can stand on, tap "This corner cannot be reached", type the distance to the corner in metres
   (50 m at most by default), hold the phone flat with its top pointing at the corner and tap "Record this corner".
   If the compass is not steady, or the phone has none, pick the direction yourself: then the corner may be at most
   15 m away by default, so go nearer first.
5. If the app says a corner is now too far or could not be read, record that corner again; the others are kept.
6. When every corner is in, tap "All corners are done" and save with your fingerprint, as for a walk. Stand on at
   least 3 corners (the admin may ask for more); typed corners do not count towards that.
7. If the app says "The corners cross over each other. Tap them in order around the site.", the corners were not
   tapped in order round the edge. That walk is not kept: start "Tap the corners" again and go round the site one way.

## Drawing a zone on the map instead (P298)
1. The admin opens the site's zones and taps "Draw a new zone on the map"; an invited person opens Walk a site and
   taps "Draw a new zone of <site> on the map". The site's map must have been made first (below).
2. Tap the map at each corner, all the way round, with extra room: the picture can be 10 to 20 m off. For one building, move
   the map until the cross is on it (it gets a thick edge), tap "Use this building", then check and move its corners. Close the
   shape, give the zone a name, tap "Sign and save" and give your fingerprint. It goes to the zone approver as any new zone. The
   admin's setting "Largest zone drawn on the map (m²)" in Phone App Settings limits a drawing: it may be at most the
   limit in that setting (20 hectares by default). Draw a larger place as several zones, or walk its edge.
3. The approver checks the area shown on the approve step against the place of work, then approves or refuses.
4. If you may approve the site's zones yourself, type a reason of at least 5 letters before you save a new zone, drawn
   or walked. The fingerprint question then shows the name, the site, the area, the time and your reason; check them,
   because that one fingerprint also approves the zone. When the app says "Saved. The zone is not in use yet. Approve
   it in the list of zones.", do that.

## Confirming a drawn zone on site (P298)
- A drawn zone does not count for attendance until it is confirmed on site (unless the admin switched that off for
  the site). The person who drew it, or the site's project manager, checks in inside it once with a good GPS fix
  (as accurate as a walked point, 20 m by default): the zone is then marked "Fence confirmed on site" by itself.
- Only those two people's own check-ins confirm it; check-ins by others inside it do not.
- If that check-in is rejected later, the zone is always "not confirmed on site" again, also when one of them has checked
  in there since: one of them checks in inside it once more.
- The admin acts on an Error Log entry "Drawn zone still confirmed by a rejected check-in": that step failed and is not
  tried again by itself, so the zone still counts. Stop using that zone and have it drawn or walked again.
- A corner walk can also confirm it (the walked corners replace the drawn ones and go back to the approver); the
  server takes it, the app does not offer it yet.

## Making the site maps (the admin, P298)
1. Choose the Linux machine that runs the map-maker and install it as `tools/site_map/README.md` says (with
   `--require-hashes`).
2. Make the upload token, keep only its SHA-256 in the site config, and keep the token in a file only the tool's user
   may read.
3. Make our own copy of the roads once for all sites, as `tools/site_map/README.md` ("The roads copy") says, and again about
   every three months. Then run `tools/site_map/make_site_map.py` once for each site with its centre (or box), the copy
   (`--basemap`) and the ERP's private address. `--google-heights` takes the address of the test site, and the tool stops
   when the map goes to another one: never give production's address there (owner, 24 December 2026).
   Then add one cron line per site, every five days, with `--basemap` too: a line without it replaces a map that has roads by one
   without them. When there is no newer clear picture (the monsoon) it says so
   and the server keeps the last map.
4. Open the draw page for the site in the app and check that the map shows the right place. If the tool refuses a
   picture (its checksum does not match), run it again later; the old map stays meanwhile. If it stops with "no
   building outlines" or "no roads", their source did not answer or our copy cannot be used (does it cover the site?): the
   old map stays, the next run tries again. For a first map, `--allow-missing` makes one without them.
- The map-maker sends each site's area (a box around it) to Earth Search on AWS and fetches the pictures from AWS S3
  and Microsoft Azure. The roads come from our own copy; Protomaps (Cloudflare) sees only the large area it was made for,
  when it is made. On the test site only, with `--google-heights`, Google Cloud also sees the site's area. No person's
  location is sent.

## Checking it (the project manager)
- Look at the boundary on the map in the app or the website. If it is wrong, tell the admin.

## Zones of a large site (P215)
- A site spread over kilometres gets one zone per place (plant, camp, each tunnel portal): walk each one with its zone
  name, or add a circle (centre and radius) in the app; the project manager (or the admin, as the site is set)
  approves each new zone in the app. Check-ins outside every zone are refused at a site from before zones, and go to
  the approver for review at a new site or one the admin switched to review; the approver opens and approves each
  such check-in on its own. A new zone must lie within 30 km of the site unless the admin changes it. The admin sends walk invitations from the phone: pick the person in the search, see the
  open invitations, cancel one if plans change.

## Records kept
- Every recording (who, when, the points, the result), the previous boundary, and every invitation (issued, used,
  cancelled, expired). Nothing is deleted.

## When it goes wrong
- **People inside are refused:** check the boundary on the map; record it again, or ask the admin to raise the GPS
  margin for the site.
- **A boundary was changed by mistake:** within 24 hours only the admin can change it again; the admin re-records it.
  The previous boundary is in the recording's history.
- **An invitation was given to the wrong person:** the admin cancels it before it is used.

AI-assisted by Claude Code.
