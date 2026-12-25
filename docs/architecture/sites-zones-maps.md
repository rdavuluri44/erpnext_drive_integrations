# Sites, zones and maps

Guides: [site boundary](../guides/site-boundary.md), [site entry and exit times](../guides/fence-times.md),
[field attendance](../guides/field-attendance.md). SOPs: [site boundary](../sop/site-boundary.md),
[field project setup](../sop/field-project-setup.md), [missed check-in](../sop/missed-check-in-claim.md).

## What it does for a person

A check-in counts at the person's site. The admin, or someone they invite, walks the site's edge with the phone or draws
a zone on the site's own map; whoever approves the site's zones puts it in use.

## Entry files

- App, `core`: `BoundaryWalk.kt`, `Zones.kt`, `DrawnFence.kt`, `FenceTimes.kt`.
- App, Android: `WalkScreen.kt`, `ZonesScreen.kt`, `DrawFenceScreen.kt`, `MapLibreFenceMap.kt`, `SiteMaps.kt`,
  `SiteShapes.kt` (buildings, roads, water and green areas out of the map file), `FenceWatch.kt`, `FenceScreens.kt`.
- Server, `custom_hr`: `site_boundary.py` (the shape's rules and the signed texts), `site_boundary_service.py` (the walk),
  `site_zones.py` (zones, drawing, approval, invitations), `site_map.py` (the map file), `domain.py`
  (`validate_location`: inside or not), `fence_rules.py`, `fence_times.py`, `app_grants.py`.
- Making a map: `tools/site_map/make_site_map.py`.

## Server functions

- Walk: `custom_hr.site_boundary_service.start`, `custom_hr.site_boundary_service.add_points`,
  `custom_hr.site_boundary_service.close`, `custom_hr.site_boundary_service.cancel`,
  `custom_hr.site_boundary_service.boundary`, `custom_hr.site_boundary_service.issue_token`.
- Zones: `custom_hr.site_zones.zones`, `custom_hr.site_zones.propose_circle`, `custom_hr.site_zones.propose_drawn`,
  `custom_hr.site_zones.decide_zone`, `custom_hr.site_zones.retire_zone`, `custom_hr.site_zones.zone_settings`.
- Map: `custom_hr.site_map.site_map`, `custom_hr.site_map.site_map_file`.
- Entry and exit times: `custom_hr.api.fence_event`, `custom_hr.api.fence_claim`.

## Records

`Field Site` (point, radius and the zone settings), `Field Site Zone`, `Field Site Boundary`,
`Field Site Boundary Point`, `Field Site Boundary Session`, `Field Site Boundary Token`, `Field Fence Event`.

## Kept on the phone

An unfinished walk and a signed drawing not sent yet, in the sealed file; the site's map, sealed, in the app's own
folder (`SiteMaps.kt`); entry and exit times until they are sent, in the second sealed file. All of it goes with the wipe.

## Roles

The admin, or a person with a single-use invitation, walks or draws. The site's zone approver decides: the project
manager or the admin, set per site. The site's people read its map.

## Rules that must not be broken

- The server judges every shape and every location; the phone's drawing is only a proposal (P177, P298).
- A drawing, a walk and an approval are signed with the phone's key, each under its own first line
  (24 December 2026, "One fingerprint for a new zone and its approval").
- A zone is never in use without its approval, and a drawn zone counts once it is confirmed on site, unless the site's
  setting says otherwise (P298).
- A corner nobody can reach is computed by the server from the spot, the distance and the direction, and marked so (P302).
- Setting a site up is an admin change that is taken only within its first minutes. While one is without an answer, only the page
  it belongs to waits: that site's, or "Set up a new site" (22 December 2026).
- Entry and exit times are only "in" and "out" of the person's own check-in sites, in their shift, never a track (P288).

## Tests

`tests/test_site_boundary.py`, `tests/test_site_boundary_walk.py`, `tests/test_site_zones.py`, `tests/test_site_map.py`,
`tests/test_site_map_maker.py`, `tests/test_app_grants.py`, `tests/test_custom_hr_fence_times.py`; in the app
`BoundaryWalkTest.kt`, `ZonesTest.kt`, `DrawnFenceTest.kt`, `WalkScreenTest.kt`, `ZonesScreenTest.kt`,
`DrawFenceScreenTest.kt`, `MapLibreFenceMapTest.kt`, `SiteMapsTest.kt`, `SiteShapesTest.kt`, `FenceTimesTest.kt`, `FenceWatchTest.kt`.

## What breaks if you change it

- **`validate_location` or a margin:** every own check-in and team mark at every site is judged by it.
- **The signed text of a walk or a drawing:** `site_boundary.py` and `BoundaryWalk.kt` or `DrawnFence.kt` change together.
- **The map's file format:** the maker, the server's upload check, the app's map library and `SiteShapes.kt` all read it.
- **`Field Site`:** attendance, teams, chat rooms, photos and tasks hang on it, and the load test makes its made-up sites from it
  (`custom_hr/load_test.py`, with a made-up map from `custom_hr/load_test_map.py`).
- **A site without zones** keeps its point and radius; a change must leave that case as it is.
