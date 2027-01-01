# Guide: site boundaries (P177)

## Workflow
1. **Day one:** a site starts with a centre point and a radius (today's rule).
2. The admin walks the site's edge, or invites the site engineer to (one invitation per site, single use).
3. Once a boundary is saved, check-ins are checked against it instead of the radius.
4. The project manager is told, and can review it on the map.
5. **Changes:** anyone invited again may re-record after the lock period; within it only the admin may.
6. **Zones (P215):** a site spread over kilometres gets several zones (a plant, a camp, tunnel portals): walk one with a
   zone name, or add a circle (centre and radius). A check-in inside any approved zone is inside; the walked boundary
   counts as one zone. A new zone waits for the site's zone approver (the project manager by default, or the admin),
   unless that person proposed it.
7. **Outside every zone (P215):** kept for the approver's review or refused, as the admin sets per site; the same for
   own check-ins and team marks. Sites from before P215 keep refusing until the admin switches them; new sites start
   at review. Such entries are approved one by one, never in a batch.
8. **From the phone:** the admin sees the open invitations, searches people to invite, and changes the zone settings.
9. **Corner points (P302):** instead of walking the whole edge, the person may tap the corners: stand at each corner
   and tap "This is a corner"; only those taps become points. For a corner nobody can reach (inside a neighbour's
   fence, on a slope, in water, by a busy road or a viaduct), stand at the nearest spot one can reach, type the
   distance in metres and point the phone at the corner (its compass gives the direction; or pick one of eight
   directions, then only up to 15 m). If the admin's limit changed meanwhile, only the corners the server names are
   recorded again; the rest stay. The server computes the corner, and keeps the spot stood on, the distance and the direction. The same
   checks, margin, approval and one fingerprint at the end apply as for a walk. The admin may switch this way off
   (`boundary_corner_points`).
10. **Draw on the map (P298):** whoever may walk the edge (the admin, or a person with an invitation) may instead draw
   the zone's corners on the site's map, with a generous margin (the picture is 10 m per dot and may sit up to 20 m
   off). The drawing is signed by the phone key and goes to the zone approver as any proposal.
   **"Use this building" (P379):** with the cross on a building of the drawn map (or at most 10 m from it) one tap makes the
   building's outer edge the corners; they are then checked, moved and signed as corners tapped by hand. The outline comes from older
   satellite pictures and can lie 10 to 20 m off, so the extra room and the check on site stay.
11. **Confirm on site (P298):** a drawn zone starts "not confirmed on site". Someone walks its corners (a walk that
   confirms it; the walked corners replace the drawn ones and the approver approves the new shape), or its drawer or
   the project manager checks in inside it with a good GPS fix. Until then, by default, it does not count for
   attendance (site setting `drawn_needs_site_confirm`). When the check-in that confirmed it is rejected later, it
   always goes back to "not confirmed on site", until a check-in or a corner walk confirms it again.
12. **Site maps (P298):** a map-maker job (any Linux machine; the owner decides where) builds each site's small map
   file from the newest clear Sentinel-2 picture, open building outlines, the ground's relief, and roads, water and green
   areas from our own copy of OpenStreetMap (on the test site also Google's estimated building heights), and sends it to the
   server; in the monsoon the last clear map stays. Only the admin and the site's people can open it.
   The app opens on the buildings' outlines, seen from above; tilted they are blocks (where the height is not
   known: 4, 6.5 or 9.5 m, guessed from the size), and corners are drawn on the flat view only. The picture is one tap away, and shown first at a site without buildings.
   **Privacy:** to build a site's map the map-maker sends that site's area (a box around it) to Earth Search (run
   on AWS) to find the pictures, and fetches the picture, relief and building tiles of the area from public storage on
   AWS S3 and Microsoft Azure. The roads come from our own copy: Protomaps (Cloudflare) sees only the large area the copy
   was made for, when it is made. Google Cloud sees a site's area only on the test site, with `--google-heights`. No person's location goes anywhere new: check-ins and walks stay on the company system.

## Logic
| Rule | Decided by | When | Why |
|---|---|---|---|
| A boundary is a walked polygon; the radius stays for sites without one | owner | 2 Dec 2026 | Sites are large and irregular |
| Inside = in the polygon or within the GPS margin of its edge | owner, defaults by agent | 2 Dec 2026 | GPS error at the edge |
| Admin or a single-use invitation for one site | owner | 2 Dec 2026 | The person who knows the site records it, without admin rights |
| One signature per recording at close, by the phone key; the server checks it and every point | owner, agreed with the developer (N16) | 2 Dec 2026 | A fingerprint per point would be unusable |
| Recording refused when points are inaccurate, too few, crossing, or the area is out of limits | agent, settings | 2 Dec 2026 | A wrong fence locks people out |
| Points sent again with their `seq` are kept once; `start` names the person's own open session to resume | developer (NP-1, NP-2), for the owner's review | 10 Dec 2026 | A lost answer or a stopped app must neither double points nor strand a walk |
| Nothing stays stuck: an idle recording ends by itself after `idle_hours`; the admin and the HR Head learn and cancel anyone's; an invitation is used up only by an accepted recording, at most `tries_per_invitation` (5) recordings per invitation | developer (NP-2), for the owner's review | 10 Dec 2026 | Automatic, no human retry; a refused walk can be walked again |
| An invitation that expires while its walk goes on still closes | developer, for the owner's review | 10 Dec 2026 | Offline first: the walker may be in a tunnel when it expires |
| Several zones per site, polygon or circle; inside any approved zone is inside | MD (GZ on #225) | 10 Dec 2026 | Sites spread over kilometres |
| Who approves a new zone (default the PM) and outside every zone review or refuse: admin settings per site | MD (GZ on #225) | 10 Dec 2026 | Each site works differently |
| Outside every zone: new sites start at `review`, existing sites keep `refuse`; a check-in outside every zone is never approved by itself or in a batch | owner (answer on #225) | 11 Dec 2026 | Nothing loosens on migrate; a far check-in always gets a person's look |
| The zone, invitation and people lists each read a person's role word once per list (one `role_word` cache per list) | agent (P215 follow-up) | 12 Dec 2026 | Same answers, fewer reads on long lists |
| A zone walk refused `zone_too_far` leaves its invitation Issued (no `used_session`) and its Inbox item open; a test holds it | agent (P215 follow-up) | 12 Dec 2026 | A refused walk can be walked again, as above |
| A new zone lies within 30 km of the site (a setting, 1–200 km) | agent, setting | 10 Dec 2026 | A mistyped centre opens no far fence |
| Open invitations list and people search for the admin's phone | MD (NP-5 on #225) | 10 Dec 2026 | Every admin action on the phone |
| One open invitation per person and site (`token_already_open`); people rows carry the department | agent (app review) | 11 Dec 2026 | A resend makes no second invitation; same names told apart |
| Corner points: a point only on a "This is a corner" tap, a typed distance and direction for a corner nobody can reach, through the same calls, checks, margin, approval and signature; an admin switch, on by default | owner and MD (#225, P302) | 19 Dec 2026 | Accurate to a few metres in about ten minutes, no map; drawing on a map (P298) is the other choice |
| A typed corner is computed by the server, which keeps the spot stood on, the distance and the direction in the recording, and marks the corner in the boundary or zone | agent (P302) | 19 Dec 2026 | So every typed corner can be checked later |
| The direction comes from the phone's compass corrected to true north, or one of eight directions picked by hand; at most 50 m typed (a setting, 5–100 m) | agent (P302), setting | 19 Dec 2026 | No new library; compass error grows with distance |
| A direction picked by hand only up to 15 m (a setting, 5–30 m), checked on the server too; the source (`compass`, `hand`) is kept and signed | owner's agent (P302 texts review) | 19 Dec 2026 | Eight directions are about ±22°: beyond 15 m the compass is needed |
| A refused typed corner never throws the walk away: the server names the corners (`bad`), the app asks only for those again, in their places | owner's agent (P302 texts review) | 19 Dec 2026 | One changed limit must not cost the whole walk |
| A zone may be drawn on the map by those who may walk the edge; the zone approver approves | MD, owner (yes on #225) | 19 Dec 2026 | Drawing is faster than walking a large site; the same people and approval as a walk |
| The outline of the building at the cross may be used as the corners; it is never simplified, and one that breaks a limit is refused in words (P379) | owner (#225, 8030625296) | 24 Dec 2026 | Faster than tapping each corner, and the fence is exactly what the person saw |
| A drawn zone counts only once confirmed on site (corner walk, or a check-in inside it by its drawer or the PM); per-site setting `drawn_needs_site_confirm`, default on | MD (recommendation adopted), owner | 19 Dec 2026 | A line drawn on a 10 m picture can be 10 to 20 m off; it must not decide pay before someone stood there. **Changed on 24 December 2026:** until then this said 20-40 m (owner, #225, 8032500598) |
| A drawing is signed once by the phone key (context `unformat-drawn-zone-v1`) and kept once per request ID | agent | 19 Dec 2026 | Same proof as a walk; a resend after a lost answer makes no second zone |
| A person who may approve zones gives one fingerprint for a new zone and its approval: the signed drawing or walk also names the zone, the reason and the time, under a first line of its own; too late, the zone waits | owner (#225) | 24 Dec 2026 | One touch instead of two, and nothing is approved that the person did not see and sign |
| A confirming walk's new shape goes back to the approver unless the walker may approve it | agent | 19 Dec 2026 | The approver approves the shape that counts |
| A drawn zone is at most 200,000 m² (20 hectares), an admin setting `drawn_max_area_m2`; walked zones keep `max_area_m2` | owner, MD (#225) | 22 Dec 2026 | A line 10 to 20 m off takes in much more on a large drawing (until 24 December 2026: 20-40 m) |
| When the check-in that confirmed a drawn zone is rejected, the zone goes back to "not confirmed on site" | owner, MD (#225) | 22 Dec 2026 | A rejected check-in no longer shows that someone stood there |
| Site maps from free open data only (Sentinel-2, Copernicus DEM, Microsoft building outlines), no Google, no AI sharpening; private per site; uploaded with a token that opens nothing else | MD, owner | 19 Dec 2026 | Free, offline, our own; Google's terms forbid tracing; sharpening invents detail. **Changed on 24 December 2026:** "no Google" no longer holds for the test site's building heights (next lines) |
| Site maps also have roads, water and green areas from OpenStreetMap, read from our own regional copy of the Protomaps file, never from Protomaps' servers on each run | owner, MD (#225, 8029228636) | 24 Dec 2026 | A 10 m picture is a blur when drawing |
| Building heights from Google's open dataset (Open Buildings 2.5D, CC BY 4.0; not Google Maps), estimates for 2023: **test site only** (`--google-heights <address of the test site>`, off by default; the tool stops when the map goes to another address); production only on the owner's separate word. Changes "no Google" of 19 December for the test site | owner, MD (#225, 8029228636) | 24 Dec 2026 | So the MD can judge them by eye |
| When a source the map-maker was told to use fails, the server keeps its map (`--allow-missing` makes one without that part) | agent | 24 Dec 2026 | A fuller map is not replaced by a poorer one |

## Code
- Rules: `custom_hr/site_boundary.py`. Calls: `custom_hr/site_boundary_service.py` (`issue_token`, `cancel_token`,
  `start`, `add_points`, `close`, `cancel`, `boundary`). Fence: `custom_hr/domain.py` `validate_location`.
- Refusal codes: `point_invalid`, `point_inaccurate`, `too_few_points`, `too_many_points`, `boundary_crosses`,
  `area_too_small`, `area_too_large`, `not_allowed`, `token_already_open` (`issue_token` while the person has an
  open invitation for the site; its name and expiry, never its token), `token_invalid`, `token_not_yours`, `token_used`,
  `token_cancelled`, `token_expired`, `token_not_open`, `boundary_locked`, `session_open`, `session_closed`,
  `site_unknown`, `outside_fence`, `signature_needed`, `signature_invalid`, `signature_mismatch`,
  `signature_unavailable`, `seq_invalid`, `seq_gap`, `seq_mismatch`, `too_many_tries`, `corner_points_off`,
  `way_invalid`, `offset_invalid`, `offset_too_far`, `way_mismatch`, `too_few_stood` (P302), `token_used`, `busy` (a row lock could not be had: nothing kept, sent again); zones (P215, `custom_hr/site_zones.py`): `zone_label_invalid`, `zone_label_taken`,
  `zone_limit_reached`, `circle_invalid`, `zone_not_open`, `zone_unknown`, `decision_invalid`, `reason_needed`,
  `phone_only` (and the guard's other codes: `key_suspended`, `away_today`, `no_check_in`, `send_only`),
  `setting_invalid`, `query_too_short`, `zone_too_far`, `site_point_missing`, `not_allowed`
  (403); P298: `drawing_off`, `drawn_too_large` (approving a drawing over a limit lowered since), `request_id_needed`, `request_id_mismatch` (a request ID already used with other corners, or a
  tracking header that is not the drawing's request ID), `points_invalid`, `zone_invalid`, and for site maps `map_invalid`,
  `map_credit_missing`, `map_wrong_place`, `map_too_large`, `map_missing`; at `close` a taken name or a full site answers
  `walk_open: true` (the walk is kept); a batch approval skips an entry outside every zone (and, P313, one
  checked out away from the site; P332, one with any warning the app shows) with `review_one_by_one`, naming the
  warnings in `warnings`.
- Settings (site config `custom_hr_boundary`; default, range): `point_accuracy_m` 20 (3–50), `margin_m` 25
  (0–200), `min_area_m2` 100 (10–1,000,000), `max_area_m2` 50,000,000 (10,000–500,000,000), `max_points` 500
  (3–2000), `token_hours` 24 (1–72), `lock_hours` 24 (0–168), `idle_hours` 24 (6–168),
  `tries_per_invitation` 5 (1–20), `max_zones` 20 (1–100). Per site (Field Site,
  `zone_settings`): `zone_approver` `project_manager` (or `admin`), `outside_zones` `review` or `refuse` (empty, a
  site from before P215: `refuse`; a new site: `review`), `zone_max_distance_km` 30 (1–200). The phone app's settings
  (Phone App Settings, the admin; P302): `boundary_corner_points` yes (yes or no), `boundary_corner_offset_max_m` 50
  (5–100), `boundary_corner_offset_manual_max_m` 15 (5–30), `boundary_corner_min_stood` 3 (3–20: the fewest corners stood on in a
  corner walk; typed corners do not count, and a corner stood on counts only 5 m or more from every one counted
  before it, so standing on one spot again and again counts once; fewer are refused at finish, `too_few_stood`).
  Switching off stops new corner walks; one already open may finish. A direction picked by hand is one of the eight
  (north, north-east, ... north-west); any other is `offset_invalid`.
- Corner points (P302): `start` takes `way` (`walk` or `corners`; the session's `way`); `add_points` takes
  `offset_m`, `offset_bearing` and `offset_by` on a point of a `corners` recording (a refusal names the corners in
  `bad`); the point table (Field Site Boundary Point)
  keeps them, in the recording beside the spot stood on and in the boundary or zone beside the computed corner;
  `site_boundary.offset` and `site_boundary.corner` hold the rules and the maths; the app's rules are core
  `BoundaryWalk` (W27-W32).
- Drawn zones (P298): per site (Field Site, `zone_settings`) `drawn_needs_site_confirm` on (`1`/`0`). Phone App Settings
  (the admin) `drawn_max_area_m2` 200,000 (10,000–500,000,000: the largest zone drawn on the map, never above
  `max_area_m2`, which walks and circles keep; a limit that cannot be used switches off drawing only; the same key left in the site config `custom_hr_boundary` is ignored). Site maps (site config `custom_hr_site_map`): `upload_token_sha256`
  (none: no upload), `max_mb` 25 (1–256; Frappe's own `max_file_size` is 25 MB too and stays as it is).
- Drawn zones and site maps (P298): `custom_hr/site_zones.py` (`propose_drawn`, `confirm_by_check_in`,
  `confirm_by_walk`), `custom_hr/site_boundary_service.py` (`start` with `confirm`), `custom_hr/service.py`
  (`confirm_drawn_zones` after an own check-in), `custom_hr/site_map.py` (`upload`, `site_map`, `site_map_file`),
  `tools/site_map/make_site_map.py`.
- Zone decisions follow the key-phone rule (P172; owner review on #319): `decide_zone`, `retire_zone` and
  `zone_settings` are approvals under `presence.guard` (its codes above), only from the person's key phone
  (`phone_only`), each with a reason of 5 to 1,000 characters (`reason`; `reason_needed`), and each is recorded in the
  Activity Log (subject `site-zone`). A zone proposed by someone who may decide it is approved at once only when the
  proposal meets the same rule (`propose_circle` and a zone walk's `close` take an optional `reason`); otherwise it
  waits as `Proposed`, so proposing from a computer still works (the guard's `no_check_in`, `send_only` and
  `signature_needed` leave it waiting; `away_today`, `key_suspended` and a signed decision that does not hold refuse the
  proposal). While signed decisions are on, a zone drawn or walked in the phone app is in use at once only when it was
  signed as an approval too: one fingerprint, with a reason, within `decision_signature_seconds`
  (`site_zones.statement`, API.md "One fingerprint"). Otherwise it waits; the app tells a person who may approve it:
  "Saved. The zone is not in use yet. Approve it in the list of zones."

## Setup checklist
1. Give each site's project manager the Approver role on the site.
2. Walk each site's edge (SOP: [recording a site's boundary](../sop/site-boundary.md)).
3. Review each boundary on the map.
4. Site maps (P298): choose the machine that runs `tools/site_map/make_site_map.py` (README there), make an upload
   token, keep only its SHA-256 in the site config `custom_hr_site_map` (`upload_token_sha256`), and run it for each
   site every few days (cron).
