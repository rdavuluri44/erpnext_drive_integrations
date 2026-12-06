# Guide: site boundaries (P177)

## Workflow
1. **Day one:** a site starts with a centre point and a radius (today's rule).
2. The admin walks the site's edge, or invites the site engineer to (one invitation per site, single use).
3. Once a boundary is saved, check-ins are checked against it instead of the radius.
4. The project manager is told, and can review it on the map.
5. **Changes:** anyone invited again may re-record after the lock period; within it only the admin may.

## Logic
| Rule | Decided by | When | Why |
|---|---|---|---|
| A boundary is a walked polygon; the radius stays for sites without one | owner | 2 Dec 2026 | Sites are large and irregular |
| Inside = in the polygon or within the GPS margin of its edge | owner, defaults by agent | 2 Dec 2026 | GPS error at the edge |
| Admin or a single-use invitation for one site | owner | 2 Dec 2026 | The person who knows the site records it, without admin rights |
| One signature per recording at close, by the phone key; the server checks it and every point | owner, agreed with the developer (N16) | 2 Dec 2026 | A fingerprint per point would be unusable |
| Recording refused when points are inaccurate, too few, crossing, or the area is out of limits | agent, settings | 2 Dec 2026 | A wrong fence locks people out |

## Code
- Rules: `custom_hr/site_boundary.py`. Calls: `custom_hr/site_boundary_service.py` (`issue_token`, `cancel_token`,
  `start`, `add_points`, `close`, `cancel`, `boundary`). Fence: `custom_hr/domain.py` `validate_location`.
- Refusal codes: `point_invalid`, `point_inaccurate`, `too_few_points`, `too_many_points`, `boundary_crosses`,
  `area_too_small`, `area_too_large`, `not_allowed`, `token_invalid`, `token_not_yours`, `token_used`,
  `token_cancelled`, `token_expired`, `token_not_open`, `boundary_locked`, `session_open`, `session_closed`,
  `site_unknown`, `outside_fence`, `signature_needed`, `signature_invalid`, `signature_mismatch`,
  `signature_unavailable`.
- Settings (site config `custom_hr_boundary`; default, range): `point_accuracy_m` 20 (3–50), `margin_m` 25
  (0–200), `min_area_m2` 100 (10–1,000,000), `max_area_m2` 50,000,000 (10,000–500,000,000), `max_points` 500
  (3–2000), `token_hours` 24 (1–72), `lock_hours` 24 (0–168).

## Setup checklist
1. Give each site's project manager the Approver role on the site.
2. Walk each site's edge (SOP: [recording a site's boundary](../sop/site-boundary.md)).
3. Review each boundary on the map.
