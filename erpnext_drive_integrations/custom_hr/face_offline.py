"""Framework-independent rules of face attendance on the phone, offline (P135; MD's decisions, confirmed by the owner
on 30 November 2026). The services (`face_phone.py`, `face_sync.py`) apply them; the tests run them on plain values.

* **Failed attempts and re-registration:** re-registration opens after `reregistration_attempts` failed attendance
  attempts within `reregistration_days`, the last at least `reregistration_min_hours` after the first; tries within
  `attempt_window_minutes` of an attempt's first try are that one attempt. A recognition the server confirms clears
  the count; a confirmed re-registration starts the worker afresh.
* **Picked names** (the supervisor picks the worker when the face was not recognised): the photo against the picked
  worker decides, by the SOP's table: a match is accepted; "resembles" (from `resembles_floor` up to the match line)
  is accepted and counted as a failed attempt; below the floor it goes to the project manager; when the phone or the
  server recognised another registered worker, it goes to the project manager and HR. After `picks_before_block`
  picks for one worker without re-registration, picking that worker is blocked.
* **Mark by hand** (P155, owner 1 December 2026: field attendance fully by face, marking by hand only as a small,
  watched allowance): a mark by hand or by a picked name needs
  `failed_checks_mark_by_hand` failed face checks **in a row of its own capture session** (one supervisor capturing
  one person, within `attempt_window_minutes`, each check recorded once by its ID: `session_counted`). Each such mark
  is a `HAND` row; `hand_marks_before_reregistration` of them in the rolling `face_count_window_days` (7 by default) open
  re-registration, and `hand_mark_review_percent` of a supervisor's team marks in the same window put the supervisor on review. The
  worker's standing also counts their failed checks in a row since their last recognition, hand mark or confirmed
  registration (what "mark by hand" means where the rules do not apply).
* **A phone that has not synced** for `days_without_sync_stop` days marks nobody: the server refuses a capture taken
  later than that after the phone's previous complete sync (`sync_fresh`).
* **The server's re-check of a synced capture:** "agrees" (recorded) or "disagrees" (to the project manager's face
  queue). A picked name never changes a face; a strong, live match the server confirms is added as a self-update
  template, up to `adaptive_templates`, the oldest replaced first; the registration's templates are never touched.
* **Supervisor review** (P155, replacing the older picks watch): `review_reached`.
"""
import math
from datetime import timedelta

from erpnext_drive_integrations.custom_hr import face_settings
from erpnext_drive_integrations.custom_hr.domain import CLOCK_TOLERANCE, GPS_FRESHNESS, OFFLINE_LIMIT, RuleError

# The codes every face refusal carries (P135, like attendance's `service.stop` codes), so the app can tell them apart
# without reading the sentence. `face_api.CODES` lists them for the app; API.md says what each one means.
CODES = (
    'face_off', 'engine_off', 'engine_failed', 'no_clear_face', 'not_live', 'live_step_missing', 'live_step_failed',
    'live_step_invalid', 'angles_missing', 'not_same_person', 'duplicate_face', 'face_blocked', 'photos_invalid',
    'agreement_not_accepted', 'agreement_outdated', 'identity_not_checked', 'not_allowed', 'not_active_employee', 'limit_reached',
    'phone_not_attested', 'phone_not_registered', 'phone_revoked', 'face_part_not_granted', 'attestation_not_configured',
    'challenge_expired', 'phone_key_unsupported', 'reregistration_not_open', 'reregistration_reason',
    'hr_identity_check_needed', 'pick_blocked', 'mark_by_hand', 'not_your_worker', 'deletion_reason',
    'not_registered', 'sync_too_large', 'capture_invalid', 'file_not_found', 'override_reason', 'decision_invalid',
    'settings_invalid', 'clock_invalid', 'time_needed', 'time_future', 'offline_too_old', 'location_needed',
    'location_old', 'mock_location', 'reregistration_needs_photo', 'attestation_list_stale', 'attempt_too_old',
    'employment_not_ended', 'unblock_reason', 'lift_reason', 'changed', 'request_id_used', 'in_progress', 'refused',
    # P155 (owner, 1 December 2026): field attendance by face, marking by hand only as a small, watched allowance.
    'face_not_registered', 'face_needed', 'mark_by_hand_not_open', 'phone_sync_too_old', 'own_face_not_matched',
    'photo_needed', 'match_not_confirmed',
    # Owner, 1 December 2026: a face registration is confirmed only by the project manager of the worker's site.
    'worker_has_no_site',
    # Owner, 1 December 2026: the project manager approves the face queue's suggestion or rejects the capture.
    'no_suggestion', 'not_suggested',
    # MDD-3b: while the admin setting `face_approve_on_phone` is no, a face capture can only be rejected.
    'approve_off',
    # P159 (owner, 1 December 2026): nobody removes a face by hand; it goes when the employee leaves.
    'no_manual_removal',
    # Owner, 2 December 2026 (5.9 on #225): a re-registration is asked for within the worker's department only.
    'other_department',
    # P290 (owner, 17 December 2026): HR's list of new face registrations asks for a page of 1 to 50 rows.
    'paging_invalid',
)
DELETION_REASONS = {'employment_ended': 'Employment ended', 'wrong_face': 'Wrong face found'}

# Kinds of failure on the server's attempt log.
FAILED_CHECK = 'failed_check'   # a face check of a worker that did not reach the match line
MATCH = 'match'                 # an online face check the server matched to a worker (P155): what backs `matched`
PICK = 'pick'                   # a picked name (each one is also counted for the pick block)
HAND = 'hand'                   # a team mark by hand, or by a picked name (P155)
PICK_OUTCOMES = ('match', 'resembles', 'no_match', 'other_worker')
WEEK_DAYS = face_settings.DEFAULTS['face_count_window_days']  # P310: the one setting's default; a rolling window, never a calendar week


def deletion_reason(value):
    """The code of the only two reasons a face is deleted for (owner, 30 November 2026); the label is accepted too."""
    text = str(value or '').strip()
    for code, label in DELETION_REASONS.items():
        if text in (code, label):
            return code
    raise RuleError('A face is deleted only because the employment ended or a wrong face was found: send '
                    '"employment_ended" or "wrong_face".', 'deletion_reason')


def deletion_allowed(code, hr_or_admin, status, relieving_date, today):
    """Who may remove a face, and when (owner, 1 December 2026: "face will be removed only on certain conditions, not
    at will ... HR and Admin only can do that. Project Manager as an approving authority can never do transactional
    operations such as enrolling and removing"): only HR or the admin (`hr_or_admin`), for either reason; "Employment
    ended" only when it has: the employee is no longer Active, or their relieving date has come. Supervisors,
    engineers and project managers never remove a face. Re-registration removes nothing: a confirmed one replaces the
    earlier face by itself."""
    if not hr_or_admin:
        raise RuleError('Only HR or the admin can remove a face. Tell HR.', 'not_allowed')
    if code == 'employment_ended' and status == 'Active' and not (relieving_date and relieving_date <= today):
        raise RuleError('The employment has not ended: the employee is still active and has no relieving date that '
                        'has come.', 'employment_not_ended')


# ---------- which registration an enrolment is ----------

PM_ONLY_KINDS = ('reregistration', 'after_deletion')


def registration_kind(existing_model, current_model, awaiting, pending_kind, open_request, pending_request,
                      deleted_before):
    """(kind, request) of a new face enrolment, or RuleError.

    kind: None (a first registration, or again after the face model changed: used at once), 'reregistration' (only
    with a request; the project manager confirms), 'after_deletion' (a rehire or after a wrong face; HR registers,
    the project manager confirms), 'look_alike' (a twin waiting). A registration that is still waiting keeps its
    kind when it is registered again: a re-registration stays a re-registration with its request and its checks,
    never a plain second registration (review of #218)."""
    if existing_model is None:
        return ('after_deletion' if deleted_before else None), None
    if str(existing_model) != str(current_model):
        return None, None
    if awaiting and pending_kind == 'reregistration':
        if not pending_request:
            raise RuleError('This re-registration has lost its request. Ask for it again.', 'reregistration_not_open')
        return 'reregistration', pending_request
    if awaiting and pending_kind in ('after_deletion', 'look_alike'):
        return pending_kind, None
    if not open_request:
        raise RuleError('This worker’s face is registered. It can be registered again only after three failed '
                        'attendance attempts, when the supervisor or engineer has asked for it.',
                        'reregistration_not_open')
    return 'reregistration', open_request


def reregistration_photos_check(probes, best_score, match_line):
    """A re-registration needs at least one photo of a failed attempt the server checked, and the new face must reach
    the match line against those photos, so the person who failed is the person registered again."""
    if not probes:
        raise RuleError('A re-registration needs a photo of a failed attempt that the server checked. Take the '
                        'worker’s photo at attendance and send it (it goes to the project manager), then ask again.',
                        'reregistration_needs_photo')
    if best_score < match_line:
        raise RuleError('The new face does not look like the photos that failed. Register the worker who failed, '
                        'in person.', 'not_same_person')


# ---------- failed attempts ----------

def after_last_sync(at, floor):
    """An offline attempt must lie after the phone's last complete sync (or its registration): what the phone held
    then it has sent, so it cannot add failures dated before (review of #218)."""
    if floor is not None and at < floor - CLOCK_TOLERANCE:
        raise RuleError('This attempt is dated before the phone’s last complete sync.', 'attempt_too_old')


def list_fresh(fetched_at, now, max_days):
    """Google's revocation list may be used only when it exists and is no older than `max_days` (never fail open)."""
    return fetched_at is not None and now - fetched_at <= timedelta(days=max_days)


def later(moment, current):
    """True when `moment` moves a "cleared at" forward (never back)."""
    return current is None or moment > current


def attempt_starts(times, window_minutes):
    """The start of each attempt: tries within `window_minutes` of an attempt's first try belong to that attempt."""
    window = timedelta(minutes=window_minutes)
    starts = []
    for moment in sorted(times):
        if not starts or moment - starts[-1] >= window:
            starts.append(moment)
    return starts


def in_a_row_since(now, *moments):
    """The moment the failed checks in a row are counted from (P155): the latest of the worker's last recorded
    recognition, last hand mark and last confirmed registration that is not after `now`; None when there is none."""
    known = [m for m in moments if m and m <= now + CLOCK_TOLERANCE]
    return max(known) if known else None


def standing(now, failures, picks, checks, rules, cleared_at=None, reset_at=None, requested=False, hand_marks=(),
             last_hand_at=None, recognised_at=None):
    """Where one worker stands, for the supervisor's screen and the server's rules.

    `failures`: times of failed attempts (failed checks and picks that did not match); `picks`: times of picked
    names; `checks`: times of failed face checks (for "mark by hand"); `cleared_at`: the last recognition the server
    confirmed; `reset_at`: the last confirmed (re-)registration; `hand_marks`: times of marks by hand (or by a picked
    name, P155); `last_hand_at`: the latest of them at any time (default: the latest
    given); `recognised_at`: the last team mark recorded as matched. Times are on the server's clock.

    "Mark by hand" (P155): `failed_checks_mark_by_hand` failed checks **in a row**, since the latest of the last
    recognition (`cleared_at`, `recognised_at`), the last hand mark and the last confirmed registration; no time
    window. It tells the worker's count;, a mark by hand or by a picked name is opened
    by its own capture session's failed checks (`session_counted`). `hand_marks_before_reregistration` hand marks
    within the rolling `face_count_window_days` (since the last confirmed registration) open re-registration too."""
    since = now - timedelta(days=rules['reregistration_days'])
    for moment in (cleared_at, reset_at):
        if moment and moment > since:
            since = moment
    counted = [t for t in failures if since < t <= now + CLOCK_TOLERANCE]
    starts = attempt_starts(counted, rules['attempt_window_minutes'])
    window = timedelta(minutes=rules['attempt_window_minutes'])
    span = timedelta(hours=rules['reregistration_min_hours'])
    needed = rules['reregistration_attempts']
    window_start = now - timedelta(days=rules.get('face_count_window_days', WEEK_DAYS))
    hands = [t for t in hand_marks if t > window_start and (not reset_at or t > reset_at)
             and t <= now + CLOCK_TOLERANCE]
    hands_needed = rules['hand_marks_before_reregistration']
    by_hands = len(hands) >= hands_needed
    opened = (len(starts) >= needed and starts[-1] - starts[0] >= span) or by_hands
    next_counts_at = starts[-1] + window if starts and now < starts[-1] + window else None
    earliest = None
    if not opened and starts:
        # The attempt that could open it: it must count as a new attempt and come late enough after the first.
        earliest = max(next_counts_at or now, starts[0] + span)
    picked = [t for t in picks if not reset_at or t > reset_at]
    if last_hand_at is None:
        given = [t for t in hand_marks if t <= now + CLOCK_TOLERANCE]
        last_hand_at = max(given) if given else None
    floor = in_a_row_since(now, cleared_at, recognised_at, reset_at, last_hand_at)
    recent = [t for t in checks if (floor is None or t > floor) and t <= now + CLOCK_TOLERANCE]
    return {
        'attempts': len(starts), 'attempts_needed': needed, 'reregistration_open': opened,
        'next_counts_at': next_counts_at, 'next_counts_in_minutes': minutes_until(now, next_counts_at),
        'reregistration_earliest_at': None if opened else earliest,
        'first_attempt_at': starts[0] if starts else None,
        'picks': len(picked), 'picks_limit': rules['picks_before_block'],
        'pick_blocked': len(picked) >= rules['picks_before_block'],
        'failed_checks_recent': len(recent), 'failed_checks_limit': rules['failed_checks_mark_by_hand'],
        'mark_by_hand': len(recent) >= rules['failed_checks_mark_by_hand'],
        'hand_marks': len(hands), 'hand_marks_limit': hands_needed, 'reregistration_by_hand_marks': by_hands,
        'reregistration_requested': bool(requested),
    }


def team_mark(chosen_by, registered, by_hand_open, has_photo, limit, picks_too=True):
    """Whether a team mark may be made this way (P155; owner, 1 December 2026:
    "fully automate field attendance so manual errors or lapses can be minimized. at the same time a small allowance
    is given to supervisor to avoid workers suffering from a genuine issues").

    No mark at all for a worker without a registered face; the mark says how the worker was chosen; by hand (and,
    with `picks_too`, by a picked name) only when the failed face checks in a row have reached `limit`; a hand mark
    needs a photograph. Returns True when the mark uses the allowance (a hand mark or a picked name)."""
    if not registered:
        raise RuleError('This worker’s face is not registered, so they cannot be marked. Register their face first; '
                        'marking by hand is only for registered workers.', 'face_not_registered')
    if chosen_by in (None, ''):
        raise RuleError('Mark this worker by face: take the face check first.', 'face_needed')
    allowance = chosen_by == 'by_hand' or (picks_too and chosen_by == 'picked')
    if allowance and not by_hand_open:
        raise RuleError(f'Marking by hand{" or by picking a name" if picks_too else ""} opens only after {limit} failed '
                        'face checks in a row of this capture. Try the face check again.', 'mark_by_hand_not_open')
    if chosen_by == 'by_hand' and not has_photo:
        raise RuleError('A worker marked by hand needs a photograph.', 'photo_needed')
    return allowance


MAX_SESSION = 50  # attempt IDs one mark may name


def session_ids(value):
    """The attempt IDs of a capture session as sent (`session_attempts`): a list of distinct IDs (16 to 80 of
    A-Z a-z 0-9 _ -), at most MAX_SESSION; None or empty is no session. Anything else is refused."""
    if value in (None, '', []):
        return []
    if isinstance(value, str):
        import json
        try:
            value = json.loads(value)
        except ValueError:
            raise RuleError('The failed checks of this capture are not valid.', 'capture_invalid')
    import re
    if not isinstance(value, list) or len(value) > MAX_SESSION or not all(
            isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_-]{16,80}', v) for v in value):
        raise RuleError('The failed checks of this capture are not valid.', 'capture_invalid')
    return list(dict.fromkeys(value))


def session_counted(rows, user, site, employee, mark_at, window_minutes, hand_key=None, recognised_at=None):
    """The failed face checks of one capture session that count for a mark by hand or by a picked name (P155, the
    developer's review settled by the coordinator, 1 December 2026: "in a row" is per capture session, one supervisor
    capturing one person, because before the pick or the hand mark the phone does not know who is in front of it).

    `rows`: the attempt-log rows found for the IDs the mark sent ({attempt_id, kind, recorded_by, site, employee, at,
    used_for}). A row counts when it is a failed face check recorded by the same person at the same site, of no worker
    yet or of this worker, not used by another mark, at or before the mark, and the session (the first counted check
    to the mark) lies within `window_minutes`. A recognition ends the run (owner, 1 December 2026: a recognition
    clears only the run of failed checks): checks at or before `recognised_at` do not count. Returns the IDs that
    count, in time order."""
    window = timedelta(minutes=window_minutes)
    fit = sorted((r for r in rows if r.get('kind') == FAILED_CHECK and r.get('recorded_by') == user
                  and r.get('site') == site and r.get('employee') in (None, '', employee)
                  and r.get('used_for') in (None, '', hand_key) and r.get('at') is not None
                  and r['at'] <= mark_at + CLOCK_TOLERANCE and (recognised_at is None or r['at'] > recognised_at)),
                 key=lambda r: r['at'])
    counted = [r for r in fit if mark_at - r['at'] <= window]  # the session: within the window before the mark
    return [r['attempt_id'] for r in counted]


def match_confirmed(row, user, site, employee, mark_at, window_minutes, key):
    """An online team mark `matched` is backed by the server's own recognition
    (P155, the coordinator, 1 December 2026: not the app's word): `row` is the attempt-log row of the `face_identify`
    the mark names ({kind, employee, recorded_by, site, at, used_for}). It must be the server's match of exactly this
    worker, by the same person, at the same site, at or before the mark and within `window_minutes` before it, and not
    used by another mark; the same mark sent again (`used_for` is its own `key`) passes."""
    if row and row.get('used_for') == key and row.get('employee') == employee:
        return True
    ok = bool(row) and row.get('kind') == MATCH and row.get('employee') == employee and \
        row.get('recorded_by') == user and row.get('site') == site and row.get('used_for') in (None, '') and \
        row.get('at') is not None and row['at'] <= mark_at + CLOCK_TOLERANCE and \
        mark_at - row['at'] <= timedelta(minutes=window_minutes)
    if not ok:
        raise RuleError('The server has not recognised this worker in this capture. Take the face check again.',
                        'match_not_confirmed')
    return True


def session_open(counted, needed):
    """True when the session's counted failed checks reach the setting."""
    return len(counted) >= needed


def sync_fresh(captured_at, last_sync, days):
    """A phone that has not synced for `days` marks nobody, by face or by hand (P155): a capture taken more than
    `days` after the phone's previous complete sync (or its registration) is refused. No sync and no registration
    time known: nothing to measure from."""
    if last_sync is not None and captured_at > last_sync + timedelta(days=days):
        raise RuleError(f'This phone had not synced for {days} day(s) when this was taken, so it marks nobody. Sync '
                        'the phone and mark the worker again.', 'phone_sync_too_old')


def review_reached(hand_marks, team_marks, percent):
    """True when a supervisor's hand marks (and picked names) in the last 7 days
    reach `percent` of their team marks in the same days (P155). A hand mark not yet in an entry (an offline one
    waiting for the project manager) still counts as a team mark."""
    team = max(team_marks, hand_marks)
    return team > 0 and hand_marks * 100 >= percent * team


def minutes_until(now, moment):
    if not moment or moment <= now:
        return 0
    return int(math.ceil((moment - now).total_seconds() / 60))


# ---------- picked names ----------

def pick_outcome(score, rules, other_worker=False):
    """The SOP's table for a picked name: 'match', 'resembles', 'no_match' or 'other_worker'."""
    if other_worker:
        return 'other_worker'
    if score is not None and score >= rules['match_line']:
        return 'match'
    if score is not None and score >= rules['resembles_floor']:
        return 'resembles'
    return 'no_match'


# THE ONE PLACE for whether a pick that matches is a failed attempt. Settled 1 December 2026 (the owner, with the MD's
# rule): every picked name counts as a failed attempt, a match included (it is still accepted, and still counts
# towards the pick block, like every pick).
MATCHING_PICK_IS_A_FAILED_ATTEMPT = True


def pick_effect(outcome):
    """(accepted, to the project manager, HR told too, counted as a failed attempt)."""
    return {'match': (True, False, False, MATCHING_PICK_IS_A_FAILED_ATTEMPT), 'resembles': (True, False, False, True),
            'no_match': (False, True, False, True), 'other_worker': (False, True, True, False)}[outcome]


def score_number(value, what='score'):
    """A phone's score: None, or a finite number from -1 to 1."""
    if value is None or value == '':
        return None
    if isinstance(value, bool):
        raise RuleError(f'The phone\'s {what} is invalid.', 'capture_invalid')
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise RuleError(f'The phone\'s {what} is invalid.', 'capture_invalid')
    if not math.isfinite(number) or not -1.0 <= number <= 1.0:
        raise RuleError(f'The phone\'s {what} is invalid.', 'capture_invalid')
    return round(number, 4)


def face_state(face, waiting):
    """The phone's face state of a worker: 'registered' (a face in use), 'waiting' (a registration waits for its
    confirmation, whether or not an older face is still in use) or 'none'."""
    if waiting:
        return 'waiting'
    return 'registered' if face == 'enrolled' else 'none'


def phone_points(value):
    """The five points the phone aligned the face on (P135), as [[x, y] x 5] in the pixels of the photo as sent (after
    its EXIF orientation): the eye on the picture's left, the other eye, the nose tip, the mouth corners left and
    right. None when not sent; anything else malformed is refused. Whether they are used is the server's decision
    (face_auraface.phone_points_usable)."""
    if value in (None, ''):
        return None
    if isinstance(value, str):
        import json
        try:
            value = json.loads(value)
        except ValueError:
            raise RuleError('The face points are not valid.', 'capture_invalid')
    try:
        points = [[float(x), float(y)] for x, y in value]
    except (TypeError, ValueError):
        raise RuleError('The face points are not valid.', 'capture_invalid')
    if len(points) != 5 or not all(math.isfinite(v) and 0 <= v <= 20000 for p in points for v in p):
        raise RuleError('The face points are not valid.', 'capture_invalid')
    return points


def scale_points(points, sent_size, used_size):
    """The phone's points moved from the photo as sent to the photo the server reads (decode_photo makes it at most
    1280 pixels on the long side)."""
    if not points or not sent_size or not used_size or not sent_size[0] or not sent_size[1]:
        return None
    sx, sy = used_size[0] / sent_size[0], used_size[1] / sent_size[1]
    return [[x * sx, y * sy] for x, y in points]


def phone_claim(item):
    """What the phone says about one synced capture, checked: how the worker was chosen and who.

    `phone`: {"recognised": employee or null, "score": number, "picked": employee or null, "picked_score": number,
    "by_hand": employee or null, "live": number or null, "model_id": text}. Exactly one of recognised (without a
    pick), picked or by_hand names the worker the attendance is for."""
    phone = item.get('phone') if isinstance(item, dict) else None
    if not isinstance(phone, dict):
        raise RuleError('Each capture needs the phone\'s result.', 'capture_invalid')
    allowed = {'recognised', 'score', 'picked', 'picked_score', 'by_hand', 'live', 'model_id'}
    if set(phone) - allowed:
        raise RuleError('The phone\'s result has unknown fields.', 'capture_invalid')

    def employee(key):
        value = phone.get(key)
        if value in (None, ''):
            return None
        if not isinstance(value, str) or len(value) > 140:
            raise RuleError('The phone\'s result names an invalid employee.', 'capture_invalid')
        return value

    recognised, picked, by_hand = employee('recognised'), employee('picked'), employee('by_hand')
    if picked and by_hand:
        raise RuleError('A capture is either a picked name or marked by hand.', 'capture_invalid')
    if not (recognised or picked or by_hand):
        raise RuleError('Say which worker the capture is for.', 'capture_invalid')
    model_id = str(phone.get('model_id') or '')[:140]
    how = 'by_hand' if by_hand else 'picked' if picked else 'recognised'
    return {'how': how, 'employee': by_hand or picked or recognised, 'recognised': recognised,
            'score': score_number(phone.get('score')), 'picked_score': score_number(phone.get('picked_score'), 'pick score'),
            'live': score_number(phone.get('live'), 'live-face reading') if phone.get('live') is not None else None,
            'model_id': model_id}


def recheck(claim, server, rules, pick_blocked=False):
    """The server's verdict on one synced capture.

    `server`: {"decision": 'match'|'uncertain'|'none', "employee": the server's match or None, "score": the server's
    score of the photo against the capture's worker, "registration_score": the same against the registration's
    templates only, "live": the live-face chance or None}.

    Returns {result: 'agrees'|'disagrees'|'by_hand', record: bool, chosen_by, score, to_pm, hr, reason, failed_attempt,
    pick, clears, adaptive}. `record` means the attendance is recorded without the project manager."""
    worker, score = claim['employee'], server.get('score')
    out = {'result': 'disagrees', 'record': False, 'chosen_by': None, 'score': score, 'to_pm': True, 'hr': False,
           'reason': 'server_disagrees', 'failed_attempt': False, 'pick': False, 'clears': False, 'adaptive': False,
           'outcome': None}
    server_other = server.get('decision') == 'match' and server.get('employee') not in (None, worker)
    if claim['how'] == 'by_hand':
        out.update(result='by_hand', chosen_by='by_hand', reason='marked_by_hand', hr=server_other)
        return out
    if claim['how'] == 'recognised':
        if server.get('decision') == 'match' and server.get('employee') == worker:
            # Strong and live: above the match line plus the margin, a measured live face, and above the match line
            # against the registration's own templates too, so self-updates can never drift away from the person
            # who was registered.
            live = server.get('live')
            strong = (score is not None and score >= rules['match_line'] + rules['match_margin']
                      and live is not None and live >= rules['live_ok']
                      and (server.get('registration_score') or -1) >= rules['match_line'])
            out.update(result='agrees', record=True, chosen_by='matched', to_pm=False, reason=None, clears=True,
                       adaptive=bool(strong))
        else:
            out.update(hr=server_other, reason='other_worker_recognised' if server_other else 'server_disagrees')
        return out
    # A picked name.
    out.update(pick=True, chosen_by='picked')
    other = server_other or bool(claim['recognised'] and claim['recognised'] != worker)
    outcome = pick_outcome(score, rules, other)
    accepted, to_pm, hr, failed = pick_effect(outcome)
    phone_outcome = pick_outcome(claim['picked_score'], rules, bool(claim['recognised'] and claim['recognised'] != worker))
    phone_accepted = pick_effect(phone_outcome)[0]
    out.update(outcome=outcome, failed_attempt=failed, hr=hr)
    if pick_blocked:
        out.update(reason='pick_blocked', failed_attempt=False)
        return out
    if accepted and phone_accepted:
        out.update(result='agrees', record=True, to_pm=False, reason=None)
    elif not accepted and not phone_accepted:
        out.update(result='agrees', reason={'no_match': 'does_not_resemble', 'other_worker': 'other_worker_recognised'}
                   [outcome])
    else:
        out.update(reason='server_disagrees' if accepted else {'no_match': 'does_not_resemble',
                                                                'other_worker': 'other_worker_recognised'}[outcome])
    return out


# ---------- self-update templates ----------

def add_adaptive(adaptive, template, at, limit):
    """The self-update templates with one more: at most `limit`, the oldest replaced first. `adaptive` is a list of
    {"at": text, "template": [numbers]}; the registration's templates are not in it and never change here."""
    if limit <= 0:
        return []
    items = sorted(list(adaptive or []), key=lambda row: str(row.get('at')))
    items.append({'at': str(at), 'template': list(template)})
    return items[-limit:]


# ---------- weeks ----------

def week_key(moment):
    year, week, _ = moment.isocalendar()
    return f'{year}-w{week:02d}'


# ---------- time of an offline capture ----------

def offline_time(now, device_time, clock_offset_s, gps_time, max_days, freshness=None):
    """(captured_at, gps_time, older_than_a_day) on the server's clock, for a capture synced later.

    The same correction as an offline team capture (domain.corrected_time), but accepted up to `max_days` (the
    phone stops marking after `days_without_sync_stop` days without a sync; the
    server also refuses what it marked later, `sync_fresh`): a capture older than the usual one day is never
    recorded alone, it goes to the project manager."""
    if isinstance(clock_offset_s, bool) or not isinstance(clock_offset_s, (int, float)) or \
            not math.isfinite(clock_offset_s) or abs(clock_offset_s) > timedelta(days=max_days).total_seconds():
        raise RuleError('The phone clock difference is invalid. Connect once and try again.', 'clock_invalid')
    if device_time is None:
        raise RuleError('An offline capture needs the time it was taken.', 'time_needed')
    captured_at = device_time + timedelta(seconds=clock_offset_s)
    if captured_at > now + CLOCK_TOLERANCE:
        raise RuleError('The capture time is in the future. Check the phone clock and try again.', 'time_future')
    if captured_at < now - timedelta(days=max_days):
        raise RuleError(f'Offline captures older than {max_days} days are no longer accepted.', 'offline_too_old')
    if gps_time is None:
        raise RuleError('Capture a fresh GPS location.', 'location_needed')
    gps_time = gps_time + timedelta(seconds=clock_offset_s)
    # P141: how old the location may be is an admin setting, judged for the capture's time (a callable of it).
    if callable(freshness):
        freshness = freshness(captured_at)
    freshness = freshness or GPS_FRESHNESS
    if abs(captured_at - gps_time) > freshness:
        minutes = int(freshness.total_seconds() // 60)
        raise RuleError(f'The location is older than {minutes} minute{"s" if minutes != 1 else ""}. Fetch it again.',
                        'location_old')
    return captured_at, gps_time, captured_at < now - OFFLINE_LIMIT


# ---------- what the phone is told ----------

def phone_limits(rules):
    """The numbers the phone applies offline, from the settings (one match line for phone and server)."""
    keys = ('match_line', 'match_margin', 'resembles_floor', 'reregistration_attempts', 'reregistration_days',
            'reregistration_min_hours', 'attempt_window_minutes', 'picks_before_block', 'failed_checks_mark_by_hand',
            'hand_marks_before_reregistration', 'days_without_sync_stop', 'days_without_contact_wipe',
            'capture_per_hour', 'identify_per_hour', 'face_count_window_days')
    out = {key: rules[key] for key in keys}
    out.update(live_ok=rules['live_ok'], live_floor=rules['live_floor'])
    return out


WIPE_REMOVED, WIPE_ROLE_ENDED = 'phone_removed', 'role_ended'


def phone_state(granted, revoked, last_contact, now, rules):
    """{face_part, wipe, wipe_reason, ...} for every answer to a field attendance phone. A phone whose face part
    was taken away (the role ended, the phone revoked) wipes at this contact; `wipe_reason` (TM-S6, owner,
    6 December 2026) says which: `phone_removed` or `role_ended`, else None."""
    wipe = bool(revoked or not granted)
    reason = WIPE_REMOVED if revoked else WIPE_ROLE_ENDED if wipe else None
    return {'face_part': bool(granted and not revoked), 'wipe': wipe, 'wipe_reason': reason,
            'stop_marking_after_days': rules['days_without_sync_stop'],
            'wipe_after_days': rules['days_without_contact_wipe'], 'server_now': str(now),
            'last_contact': str(last_contact) if last_contact else None}
