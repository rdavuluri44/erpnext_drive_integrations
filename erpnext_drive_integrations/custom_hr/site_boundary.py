"""A site's boundary as a polygon walked on site (P177, owner, 2 December 2026).

"A geofence is not just a point. It's the peripheral coordinates of a very large area. The person has to travel and
record multiple points." So a site may carry a boundary: the points of its edge in the order they were walked, the
closing side implied. A check-in is inside when it falls in the polygon or within a GPS-error margin of its edge.
Sites without a boundary keep the point and radius rule (domain.validate_location).

Framework-independent: no Frappe here, so the rules are tested without a site. Plain geometry on a local flat
projection around the polygon (equirectangular), which is accurate to well under a metre across a site-sized area;
nothing new to install.
"""
import functools
import json
import logging
import math
from decimal import ROUND_DOWN, Decimal

from erpnext_drive_integrations.custom_hr.domain import RuleError

# Admin settings (our rule: a default kept here, its range checked when it is read). The site config key
# `custom_hr_boundary` overrides any of them, e.g. {"margin_m": 40}.
DEFAULTS = {
    'point_accuracy_m': 20.0,   # a walked point less accurate than this is refused
    'margin_m': 25.0,           # a check-in this close to the edge, outside it, still counts as inside
    'min_area_m2': 100.0,       # a smaller polygon is a mistake (points taken in one spot)
    'max_area_m2': 50_000_000.0,  # 50 km²: larger is not one site
    'max_points': 500,          # per boundary; also bounds the edge-crossing check
    'token_hours': 24,          # how long a delegation token lasts
    'lock_hours': 24,           # after a boundary is set, only the admin may change it within this time
    'idle_hours': 24,           # an open recording with no new point this long ends by itself (NP-2)
    'tries_per_invitation': 5,  # recordings one invitation may start: a refused walk is walked again, not without end
    'max_zones': 20,            # P215: zones of one site, proposed and approved (bounds the check-in's search)
}
LIMITS = {
    'point_accuracy_m': (3.0, 50.0),
    'margin_m': (0.0, 200.0),
    'min_area_m2': (10.0, 1_000_000.0),
    'max_area_m2': (10_000.0, 500_000_000.0),
    'max_points': (3, 2000),
    'token_hours': (1, 72),
    'lock_hours': (0, 168),
    'idle_hours': (6, 168),
    'tries_per_invitation': (1, 20),
    'max_zones': (1, 100),
}
EARTH_M = 6371000.0


MOVED = ('drawn_max_area_m2',)  # P298: in Phone App Settings; left over in the site config it is ignored, never an error


@functools.lru_cache(maxsize=None)  # said once per server process, not at every check-in
def _said_moved(key):
    logging.getLogger(__name__).warning('custom_hr_boundary: %s is ignored, set it in Phone App Settings', key)


def settings(overrides=None):
    """The boundary settings with a site's overrides; a value outside its range is refused, never clamped."""
    values = dict(DEFAULTS)
    for key, value in (overrides or {}).items():
        if key in MOVED:
            _said_moved(key)
            continue
        if key not in DEFAULTS:
            raise RuleError(f'Unknown site boundary setting: {key}.', 'setting_unknown')
        low, high = LIMITS[key]
        try:
            number = int(value) if isinstance(DEFAULTS[key], int) else float(value)
        except (TypeError, ValueError):
            raise RuleError(f'The site boundary setting {key} must be a number.', 'setting_invalid')
        if not math.isfinite(number) or not low <= number <= high:
            raise RuleError(f'The site boundary setting {key} must lie between {low} and {high}.', 'setting_invalid')
        values[key] = number
    if values['min_area_m2'] >= values['max_area_m2']:
        raise RuleError('The smallest site area must be below the largest.', 'setting_invalid')
    return values


def point(raw, maximum_accuracy):
    """(latitude, longitude, accuracy) of one walked point, or a refusal."""
    try:
        lat, lon, acc = float(raw['latitude']), float(raw['longitude']), float(raw['accuracy_m'])
    except (KeyError, TypeError, ValueError):
        raise RuleError('Each point needs a latitude, a longitude and its accuracy.', 'point_invalid')
    if not all(math.isfinite(x) for x in (lat, lon, acc)) or not -90 <= lat <= 90 or not -180 <= lon <= 180 or acc <= 0:
        raise RuleError('A point has an invalid location.', 'point_invalid')
    if acc > maximum_accuracy:
        raise RuleError(f'A point is not accurate enough ({acc:.0f} m; at most {maximum_accuracy:.0f} m). '
                        'Wait for a better GPS fix and record it again.', 'point_inaccurate')
    return lat, lon, acc


DIRECTION_BY = ('compass', 'hand')  # P302: where a typed corner's direction came from


def offset(raw):
    """P302: a corner nobody can reach, as (offset_m, bearing, by) typed at the nearest reachable spot, or None for a
    point stood on. All three or none: the distance at least 1 m, the bearing in degrees from true north, 0 to below 360,
    and `by` the phone's `compass` or a direction picked by `hand`. The limits are `too_far`'s."""
    distance, bearing, by = raw.get('offset_m'), raw.get('offset_bearing'), raw.get('offset_by')
    if all(value in (None, '') for value in (distance, bearing, by)):
        return None
    try:
        distance, bearing = float(distance), float(bearing)
    except (TypeError, ValueError):
        raise RuleError('A corner needs its distance, its direction and where the direction came from.',
                        'offset_invalid')
    if not math.isfinite(distance) or not math.isfinite(bearing):
        raise RuleError('A corner needs its distance, its direction and where the direction came from.',
                        'offset_invalid')
    # Checked as kept (Opus review): 359.96 degrees would be kept as 360.0; at least 1 m, as the app takes.
    distance, bearing = round(distance, 2), round(bearing, 1)
    if distance < 1 or not 0 <= bearing < 360 or by not in DIRECTION_BY:
        raise RuleError('A corner needs a distance of at least 1 m, a direction from 0 to below 360 degrees, and '
                        'where the direction came from (compass or hand).', 'offset_invalid')
    # #430 (the owner's agent): a direction picked by hand is one of the phone's eight (north, north-east, ...).
    if by == 'hand' and bearing % 45:
        raise RuleError('A direction picked by hand is one of the eight directions.', 'offset_invalid')
    return distance, bearing, by


def too_far(typed, maximum_m, hand_maximum_m):
    """P302: why a typed corner is too long, or None. A direction picked by hand (eight directions, about 22 degrees
    either way) is taken only up to `hand_maximum_m` (never above `maximum_m`)."""
    distance, _, by = typed
    if by == 'hand' and distance > min(hand_maximum_m, maximum_m):
        return f'Without the compass, a corner may be at most {min(hand_maximum_m, maximum_m):.0f} m away.'
    if distance > maximum_m:
        return f'A corner may be at most {maximum_m:.0f} m from where one stands.'
    return None


CORNER_APART_M = 5.0  # #430: corners stood on count only this far from each other (the app's own tap rule)


def metres(a, b):
    """Metres between two (latitude, longitude) points, the great circle on the mean earth."""
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[1] - a[1]) / 2) ** 2
    return 2 * EARTH_M * math.asin(math.sqrt(min(1.0, max(0.0, h))))


def stood_corners(points):
    """#430: the corners stood on that count, in walking order: `points` are (latitude, longitude, typed); a stood
    corner counts only when it is at least CORNER_APART_M from every one counted before it, so standing on one spot
    again and again (typing corners from it) counts once."""
    counted = []
    for latitude, longitude, typed in points:
        if not typed and all(metres((latitude, longitude), c) >= CORNER_APART_M for c in counted):
            counted.append((latitude, longitude))
    return len(counted)


def too_few_stood(points, least):
    """P302 (owner's agent and us, #430, 20 December 2026): why a corner walk may not finish yet, or None. `points`
    are (latitude, longitude, typed); fewer than `least` corners stood on ([stood_corners]) are refused, so typed
    corners always hang on corners someone stood on."""
    if stood_corners(points) < least:
        return f'Stand on at least {least} corners. Type a corner only when you cannot reach it.'
    return None


def corner(latitude, longitude, offset_m, bearing):
    """P302: the point `offset_m` metres from (latitude, longitude) towards `bearing` (degrees from true north), on the
    mean earth sphere (the forward great-circle formula); to 7 decimals, as the points are kept."""
    lat1, lon1, theta, delta = (math.radians(latitude), math.radians(longitude), math.radians(bearing),
                                offset_m / EARTH_M)
    lat2 = math.asin(math.sin(lat1) * math.cos(delta) + math.cos(lat1) * math.sin(delta) * math.cos(theta))
    lon2 = lon1 + math.atan2(math.sin(theta) * math.sin(delta) * math.cos(lat1),
                             math.cos(delta) - math.sin(lat1) * math.sin(lat2))
    return round(math.degrees(lat2), 7), round((math.degrees(lon2) + 540) % 360 - 180, 7)


def _projector(points):
    lat0 = sum(p[0] for p in points) / len(points)
    lon0 = sum(p[1] for p in points) / len(points)
    k = math.cos(math.radians(lat0))

    def project(lat, lon):
        dlon = (lon - lon0 + 540) % 360 - 180
        return math.radians(dlon) * EARTH_M * k, math.radians(lat - lat0) * EARTH_M
    return project


def area_m2(points):
    """The polygon's area in square metres (shoelace on the local projection)."""
    project = _projector(points)
    xy = [project(p[0], p[1]) for p in points]
    total = 0.0
    for (x1, y1), (x2, y2) in zip(xy, xy[1:] + xy[:1]):
        total += x1 * y2 - x2 * y1
    return abs(total) / 2


def _orient(a, b, c):
    v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return 0 if abs(v) < 1e-9 else (1 if v > 0 else -1)


def _on_segment(a, b, c):
    return min(a[0], b[0]) - 1e-9 <= c[0] <= max(a[0], b[0]) + 1e-9 and \
        min(a[1], b[1]) - 1e-9 <= c[1] <= max(a[1], b[1]) + 1e-9


def _cross(p1, p2, q1, q2):
    o1, o2, o3, o4 = _orient(p1, p2, q1), _orient(p1, p2, q2), _orient(q1, q2, p1), _orient(q1, q2, p2)
    if o1 != o2 and o3 != o4:
        return True
    return (o1 == 0 and _on_segment(p1, p2, q1)) or (o2 == 0 and _on_segment(p1, p2, q2)) or \
        (o3 == 0 and _on_segment(q1, q2, p1)) or (o4 == 0 and _on_segment(q1, q2, p2))


def self_intersects(points):
    """True when two non-neighbouring sides of the closed polygon touch or cross."""
    project = _projector(points)
    xy = [project(p[0], p[1]) for p in points]
    n = len(xy)
    sides = [(xy[i], xy[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue  # neighbours share a corner
            if _cross(sides[i][0], sides[i][1], sides[j][0], sides[j][1]):
                return True
    return False


def drawn_point(raw):
    """P298: (latitude, longitude, None) of one corner drawn on the map: a drawn corner has no GPS accuracy."""
    try:
        lat, lon = float(raw['latitude']), float(raw['longitude'])
    except (KeyError, TypeError, ValueError):
        raise RuleError('Each corner needs a latitude and a longitude.', 'point_invalid')
    if not all(math.isfinite(x) for x in (lat, lon)) or not -90 <= lat <= 90 or not -180 <= lon <= 180:
        raise RuleError('A point has an invalid location.', 'point_invalid')
    return lat, lon, None


def check_count(raw_points, values):
    """P298 (owner's review of a815beaf): a drawn list over the corner cap is refused before any corner is read."""
    if isinstance(raw_points, list) and len(raw_points) > values['max_points']:
        raise RuleError(f'A site boundary may have at most {values["max_points"]} points.', 'too_many_points')


# P298 (owner, 22 December 2026, #476): a drawing over the largest drawn area; the phone says the same words (core
# FenceShape.drawnTooLarge), held together by tests/test_site_zones.py.
DRAWN_TOO_LARGE = ('This drawing is larger than {limit}, the most that may be drawn on the map. Draw a smaller one, or walk '
                   'the edge instead.')


def hectares(area):
    """An area in m² as whole hectares, else with at most two decimals, rounded down so a drawing of the size said is
    never refused: 200,000 is "20 hectares", 15,000 "1.5 hectares"."""
    text = f"{(Decimal(str(area)) / 10_000).quantize(Decimal('0.01'), ROUND_DOWN):,.2f}".rstrip('0').rstrip('.')
    return f"{text} hectare{'' if text == '1' else 's'}"


CORNERS_CROSS = 'The corners cross over each other. Tap them in order around the site.'  # owner, 21 December 2026 (#430)


def validate(raw_points, values, corners=False, drawn=False):
    """The walked points as a boundary: [(lat, lon, acc), ...] and its area, or a refusal with a code; [corners]: a
    corner walk (P302), told in its own words when its sides cross; `drawn` (P298): corners drawn on the map, the same
    shape checks without an accuracy (acc None)."""
    if not isinstance(raw_points, list):
        raise RuleError('Send the points as a list.', 'points_invalid')
    if drawn:
        check_count(raw_points, values)
    points = [drawn_point(p) if drawn else point(p, values['point_accuracy_m']) for p in raw_points]
    # A point taken twice in the same place (a tap repeated) adds nothing; drop consecutive repeats.
    kept = []
    for p in points:
        if not kept or (abs(p[0] - kept[-1][0]) > 1e-7 or abs(p[1] - kept[-1][1]) > 1e-7):
            kept.append(p)
    if len(kept) > 1 and abs(kept[0][0] - kept[-1][0]) <= 1e-7 and abs(kept[0][1] - kept[-1][1]) <= 1e-7:
        kept.pop()  # the walker closed the loop on the first point: the closing side is implied
    if len(kept) < 3:
        raise RuleError('A site boundary needs at least three points around its edge.', 'too_few_points')
    if len(kept) > values['max_points']:
        raise RuleError(f'A site boundary may have at most {values["max_points"]} points.', 'too_many_points')
    if self_intersects(kept):
        raise RuleError(CORNERS_CROSS if corners else
                        'The boundary crosses itself. Walk the edge in one direction and record it again.', 'boundary_crosses')
    area = area_m2(kept)
    if area < values['min_area_m2']:
        raise RuleError('The boundary is too small: the points look taken in one place.', 'area_too_small')
    if area > values['max_area_m2']:
        error = RuleError(DRAWN_TOO_LARGE.format(limit=hectares(values['max_area_m2'])) if drawn else
                          'The boundary is larger than one site may be.', 'area_too_large')
        if drawn:
            error.more = {'max_area_m2': values['max_area_m2']}  # the phone says the limit in its own words
        raise error
    return kept, area


SIGNATURE_CONTEXT = b'unformat-boundary-v1'
DRAWN_CONTEXT = b'unformat-drawn-zone-v1'  # P298: a zone drawn on the map; a walk's signature never passes for it
# One fingerprint for a new zone and its approval (owner, 24 December 2026, #225): the first line alone says that the
# signed drawing or walk is an approval too; a field under one of the two above never does.
DRAWN_APPROVE_CONTEXT = b'unformat-drawn-zone-approve-v1'
WALK_APPROVE_CONTEXT = b'unformat-boundary-approve-v1'


def _b64url(text):
    import base64
    value = str(text or '').strip()
    return base64.urlsafe_b64decode(value + '=' * (-len(value) % 4))


def verify_recording(spki_b64, signed, signature, context=SIGNATURE_CONTEXT):
    """N16: ONE signature per recording, made at close by the key phone's key (a fingerprint at every point would be
    unusable). `signed` is base64url of UTF-8 JSON {user, site, session, points: [[seq, latitude, longitude,
    accuracy_m, device_captured_at], ...], closed_at}; `signature` is ECDSA P-256/SHA-256, DER or r||s, base64url,
    over b'unformat-boundary-v1\\n' + the exact bytes of `signed`. Answers the decoded payload, or a refusal."""
    if not signed or not signature:
        raise RuleError('Sign the recording with your phone key to close it.', 'signature_needed')
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    import base64
    try:
        raw_signed, raw_sig = _b64url(signed), _b64url(signature)
        key = serialization.load_der_public_key(base64.b64decode(spki_b64, validate=True))
        if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != 'secp256r1':
            raise ValueError('not a P-256 key')
        # r||s is always 64 bytes and a DER signature on this curve never is, so the length alone tells them apart.
        # (Testing the first byte too refused one raw signature in 256: those whose r starts with 0x30.)
        if len(raw_sig) == 64:  # r||s
            raw_sig = encode_dss_signature(int.from_bytes(raw_sig[:32], 'big'), int.from_bytes(raw_sig[32:], 'big'))
        key.verify(raw_sig, context + b'\n' + raw_signed, ec.ECDSA(hashes.SHA256()))
        payload = json.loads(raw_signed.decode('utf-8'))
    except (InvalidSignature, ValueError, TypeError, UnicodeDecodeError, RecursionError):  # the last: nested too deep
        raise RuleError('The recording’s signature does not verify with your phone key.', 'signature_invalid')
    if not isinstance(payload, dict) or not isinstance(payload.get('points'), list):
        raise RuleError('The signed recording is not in the expected form.', 'signature_invalid')
    return payload


def verify_recording_or_approval(spki_b64, signed, signature, plain, approve):
    """`verify_recording` under the `plain` first line, else under the `approve` one: (payload, whether it is an approval
    statement). Only what the phone key signed decides; nothing the caller says, nothing read before it is verified."""
    try:
        return verify_recording(spki_b64, signed, signature, plain), False
    except RuleError as error:
        if error.code != 'signature_invalid':
            raise
    return verify_recording(spki_b64, signed, signature, approve), True


def matches_approval(payload, label, reason):
    """An approval statement also names the zone and carries the reason, both exactly as sent (the name with its spaces
    joined, as `matches_drawn`; the reason without the spaces around it)."""
    named, why = payload.get('label'), payload.get('reason')
    if not (isinstance(named, str) and isinstance(why, str) and named.split() == str(label or '').split()
            and why.strip() == str(reason or '').strip()):
        raise RuleError('The signed approval does not match the name or the reason the server received.',
                        'signature_mismatch')


def matches_signed(payload, user, site, session, stored):
    """The signed list is exactly the stored points, in order (seq 1..n), for this person, site and session.
    `stored`: [(latitude, longitude, accuracy_m, device_captured_at), ...], with (offset_m, bearing, by) after them for
    a P302 corner typed from where one stood: its signed row then carries those three too ([..., offset_m, bearing,
    by])."""
    ok = payload.get('user') == user and payload.get('site') == site and payload.get('session') == session
    rows = payload.get('points') or []
    ok = ok and len(rows) == len(stored)
    for i, (row, mine) in enumerate(zip(rows, stored), start=1):
        if not ok:
            break
        try:
            typed = len(mine) > 4 and mine[4] is not None
            if typed:
                seq, lat, lon, acc, at, distance, bearing, by = row
                ok = abs(float(distance) - mine[4]) < 1e-3 and abs(float(bearing) - mine[5]) < 1e-3 and by == mine[6]
            else:
                seq, lat, lon, acc, at = row
            ok = ok and int(seq) == i and abs(float(lat) - mine[0]) < 1e-7 and abs(float(lon) - mine[1]) < 1e-7 \
                and abs(float(acc) - mine[2]) < 1e-3 and str(at) == str(mine[3])
        except (TypeError, ValueError):
            ok = False
    if not ok:
        raise RuleError('The signed recording does not match the points the server received.', 'signature_mismatch')


def matches_drawn(payload, user, site, label, request_id, sent):
    """P298: the signed drawing is exactly what was sent: this person, site, zone name and request ID, and the corners
    in order (seq 1..n). `sent`: [{latitude, longitude}, ...] as received."""
    ok = (payload.get('user') == user and payload.get('site') == site and payload.get('request_id') == request_id
          and ' '.join(str(payload.get('label') or '').split()) == ' '.join(str(label or '').split()))
    rows = payload.get('points') or []
    ok = ok and isinstance(sent, list) and len(rows) == len(sent)
    for i, (row, mine) in enumerate(zip(rows, sent or []), start=1):
        if not ok:
            break
        try:
            seq, lat, lon = row
            ok = int(seq) == i and abs(float(lat) - float(mine['latitude'])) < 1e-7 and \
                abs(float(lon) - float(mine['longitude'])) < 1e-7
        except (TypeError, ValueError, KeyError):
            ok = False
    if not ok:
        raise RuleError('The signed drawing does not match the corners the server received.', 'signature_mismatch')


def _distance_to_segment(p, a, b):
    ax, ay, bx, by = a[0], a[1], b[0], b[1]
    dx, dy = bx - ax, by - ay
    if dx == 0 and dy == 0:
        return math.hypot(p[0] - ax, p[1] - ay)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def contains(boundary, latitude, longitude, margin_m=0.0):
    """(inside, metres outside the edge). Inside the polygon, or within margin_m of its edge, counts as inside."""
    pts = [(float(p[0]), float(p[1])) for p in boundary]
    project = _projector(pts)
    xy = [project(lat, lon) for lat, lon in pts]
    q = project(float(latitude), float(longitude))
    inside = False
    n = len(xy)
    for i in range(n):
        (x1, y1), (x2, y2) = xy[i], xy[(i + 1) % n]
        if (y1 > q[1]) != (y2 > q[1]):
            if q[0] < (x2 - x1) * (q[1] - y1) / (y2 - y1) + x1:
                inside = not inside
    if inside:
        return True, 0.0
    outside = min(_distance_to_segment(q, xy[i], xy[(i + 1) % n]) for i in range(n))
    return outside <= float(margin_m), outside


def circle(latitude, longitude, radius_m, values):
    """P215: a circle zone (centre and radius) as (latitude, longitude, radius_m, area_m2), or a refusal with a code.
    Its area must fit one site, as a walked boundary's."""
    try:
        lat, lon, radius = float(latitude), float(longitude), float(radius_m)
    except (TypeError, ValueError):
        raise RuleError('A circle zone needs a centre (latitude, longitude) and a radius in metres.', 'circle_invalid')
    if not all(math.isfinite(x) for x in (lat, lon, radius)) or not -90 <= lat <= 90 or not -180 <= lon <= 180 \
            or radius <= 0:
        raise RuleError('A circle zone needs a real centre and a radius above zero.', 'circle_invalid')
    area = math.pi * radius * radius
    if area < values['min_area_m2']:
        raise RuleError('The circle is too small for a zone.', 'area_too_small')
    if area > values['max_area_m2']:
        raise RuleError('The circle is larger than one zone may be.', 'area_too_large')
    return lat, lon, radius, area


def inside_any(zones, latitude, longitude, margin_m=0.0):
    """P215: True when the point is inside any of the zones, or within margin_m of one's edge. A zone is
    {'points': [(lat, lon), ...]} (a walked polygon) or {'center': (lat, lon), 'radius_m': r} (a circle)."""
    from erpnext_drive_integrations.custom_hr.domain import distance_metres
    for zone in zones:
        if zone.get('points'):
            if len(zone['points']) >= 3 and contains(zone['points'], latitude, longitude, margin_m)[0]:
                return True
        elif zone.get('center') and distance_metres(float(latitude), float(longitude), *map(float, zone['center'])) \
                <= float(zone['radius_m']) + float(margin_m):
            return True
    return False
