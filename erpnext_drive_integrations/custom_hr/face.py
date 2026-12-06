"""Framework-independent face matching rules for field team attendance (P95).

The server holds one encrypted set of face templates per enrolled worker (one template per enrolment angle). A
supervisor's photograph is turned into one template by the face engine (`face_engine.py`) and compared with the
workers deployed on that site's project. These rules decide between a confident match, a short list of candidates
for the supervisor (online) or the project manager (offline queue), and no match. No photograph is kept here.

The default thresholds suit AuraFace's cosine similarity, from the phone trial of 29 November 2026 (docs/face-trial.md):
the right person scored mostly 0.42 to 0.86 with an uncovered face, other real people at most 0.19, the closest of 3,336
synthetic strangers 0.39, so a match needed 0.40; since P135 the line is 0.45 for phone and server (the owner, 1 December
2026; face_settings.py), because the phone
searches every registered worker. `live_ok` and `live_floor` are MiniFASNet's chance of a live face:
at or above `live_ok` a match may be decided automatically; between the two a person decides; below `live_floor` the
photograph is taken for a print or a screen. A site can override them in site config `custom_hr_face` (README).
"""
import math

from erpnext_drive_integrations.custom_hr.domain import RuleError
from erpnext_drive_integrations.custom_hr import face_settings

# `same_face` is the line for "this face is already enrolled as another employee". It is stricter than `match`
# because it is checked against everyone in the company, best angle against best angle: the trial's duplicate scored
# 0.98, different real people at most 0.19 and synthetic strangers at most 0.39.
# `match` and `margin` are admin settings since P135 (face_settings.py, one default for phone and server); the rest
# stay in site config `custom_hr_face` -> `thresholds`.
DEFAULTS = {'match': face_settings.DEFAULTS['match_line'], 'margin': face_settings.DEFAULTS['match_margin'], 'floor': 0.25, 'candidates': 3, 'minimum_angles': 3, 'same_person': 0.30,
            'live_ok': 0.80, 'live_floor': 0.30, 'same_face': 0.55}
LIMITS = {'match': (0.2, 0.95), 'margin': (0.0, 0.5), 'floor': (0.0, 0.9), 'candidates': (1, 5),
          'minimum_angles': (1, 10), 'same_person': (0.0, 0.95), 'live_ok': (0.0, 1.0), 'live_floor': (0.0, 1.0),
          'same_face': (0.3, 0.99)}
PHOTO_OF_A_PHOTO = 'This looks like a photograph of a photo or a screen. Photograph the person directly.'
NOT_SURE_LIVE = 'Not sure this is a live face; a person decides.'
MAXIMUM_ANGLES = 10


def settings(overrides=None):
    """Thresholds with a site's overrides, refusing values outside safe bounds rather than silently clamping."""
    values = dict(DEFAULTS)
    for key, value in (overrides or {}).items():
        if key not in DEFAULTS:
            raise RuleError(f'Unknown face matching setting: {key}.', 'settings_invalid')
        low, high = LIMITS[key]
        number = int(value) if isinstance(DEFAULTS[key], int) else float(value)
        if not (low <= number <= high) or (isinstance(number, float) and not math.isfinite(number)):
            raise RuleError(f'The face matching setting {key} must lie between {low} and {high}.', 'settings_invalid')
        values[key] = number
    if values['floor'] > values['match']:
        raise RuleError('The candidate floor must not be above the match threshold.', 'settings_invalid')
    if values['live_floor'] > values['live_ok']:
        raise RuleError('The live-face floor must not be above the live-face threshold.', 'settings_invalid')
    return values


def normalise(vector, dimension=None):
    """A unit-length list of floats; refuses empty, non-finite, zero or wrongly sized vectors."""
    try:
        values = [float(x) for x in vector]
    except (TypeError, ValueError):
        raise RuleError('The face template is invalid.', 'capture_invalid')
    if not values or (dimension and len(values) != dimension) or not all(math.isfinite(x) for x in values):
        raise RuleError('The face template is invalid.', 'capture_invalid')
    length = math.sqrt(sum(x * x for x in values))
    if length == 0:
        raise RuleError('The face template is invalid.', 'capture_invalid')
    return [x / length for x in values]


def cosine(a, b):
    if len(a) != len(b):
        raise RuleError('Face templates from different models cannot be compared.', 'engine_off')
    return sum(x * y for x, y in zip(a, b))


def validate_enrolment(templates, rules=None):
    """Templates of one worker from several angles: enough of them, one size, and all of the same person."""
    rules = rules or settings()
    if not isinstance(templates, (list, tuple)) or not templates:
        raise RuleError('Capture the worker’s face from every angle asked for.', 'angles_missing')
    if len(templates) < rules['minimum_angles']:
        raise RuleError(f'Capture at least {rules["minimum_angles"]} angles of the worker’s face.', 'angles_missing')
    if len(templates) > MAXIMUM_ANGLES:
        raise RuleError(f'Capture at most {MAXIMUM_ANGLES} angles.', 'photos_invalid')
    first = normalise(templates[0])
    unit = [first] + [normalise(t, len(first)) for t in templates[1:]]
    for i in range(len(unit)):
        for j in range(i + 1, len(unit)):
            if cosine(unit[i], unit[j]) < rules['same_person']:
                raise RuleError('The angles do not look like the same person. Start the enrolment again.', 'not_same_person')
    return unit


def mean_template(templates):
    """One registration from straight-on frames, as the phone makes it (P135): the unit-length mean of the frames'
    unit templates."""
    unit = [normalise(t) for t in templates]
    return normalise([sum(values) / len(unit) for values in zip(*unit)])


def worker_score(probe, templates):
    return max(cosine(probe, t) for t in templates)


def scores(probe, roster):
    """[(best score, employee)] of one unit probe against every worker's templates. With numpy (in the ERP image) one
    matrix product, since the phone's download and the server's re-check cover every registered worker (P135);
    without it, the same in plain Python."""
    rows = [(employee, t) for employee, templates in roster.items() for t in (templates or [])]
    if not rows:
        return []
    if any(len(t) != len(probe) for _, t in rows):
        raise RuleError('Face templates from different models cannot be compared.', 'engine_off')
    try:
        import numpy
    except ImportError:
        numpy = None
    if numpy is None:
        return [(worker_score(probe, templates), employee) for employee, templates in roster.items() if templates]
    values = numpy.asarray([t for _, t in rows], dtype=numpy.float64) @ numpy.asarray(probe, dtype=numpy.float64)
    best = {}
    for (employee, _), value in zip(rows, values.tolist()):
        if employee not in best or value > best[employee]:
            best[employee] = value
    return [(value, employee) for employee, value in best.items()]


def identify(probe, roster, rules=None, live=None, crowd=None, strangers=None):
    """Compare one face with the deployed workers' templates.

    `roster` maps employee -> list of unit templates. Returns a dict with `decision` ('match', 'uncertain' or 'none'),
    `employee` (only for a match) and `candidates` (best first, as (employee, score) pairs, at most
    `rules['candidates']`, never below the floor). A match needs the best score at or above the threshold and a clear
    margin over the second best, so two similar-looking workers are never decided automatically.

    `live` is the engine's chance of a live face (None when the engine does not measure it): below `live_floor` nobody
    is offered; below `live_ok` a match becomes 'uncertain'. `crowd` is (best score, index, size) against the test
    site's synthetic strangers (test sites only): a stranger competes like another worker, and `crowd.wins` says when
    one came out on top at or above the threshold, which in a real company would have been the wrong person.

    `strangers` (P135, everywhere, as the phone does): the best score of the probe against the 3,336 synthetic
    strangers. The margin is measured over the next worker **and** over the strangers, so a face is never matched
    only because few people are registered; the strangers are never offered or named.
    """
    rules = rules or settings()
    extra = {}
    if live is not None:
        live = float(live) if math.isfinite(float(live)) else 0.0  # a failed reading never counts as live
        extra['live'] = round(live, 4)
    if crowd is not None:
        extra['crowd'] = {'size': int(crowd[2]), 'closest': round(float(crowd[0]), 4), 'index': int(crowd[1]),
                          'wins': False}
    if live is not None and live < rules['live_floor']:
        return {'decision': 'none', 'employee': None, 'candidates': [], 'note': PHOTO_OF_A_PHOTO, **extra}
    if not roster:
        if crowd is not None:
            extra['crowd']['wins'] = crowd[0] >= rules['match']
        return {'decision': 'none', 'employee': None, 'candidates': [], **extra}
    first = next(iter(roster.values()))
    if not first:
        raise RuleError('A rostered worker has no face templates.', 'not_registered')
    probe = normalise(probe, len(first[0]))
    scored = sorted(scores(probe, roster), reverse=True)
    candidates = [(employee, round(score, 4)) for score, employee in scored if score >= rules['floor']][:rules['candidates']]
    best = scored[0][0] if scored else -1
    second = scored[1][0] if len(scored) > 1 else -1
    if strangers is not None:
        second = max(second, float(strangers))
    if crowd is not None:
        second = max(second, crowd[0])
        extra['crowd']['wins'] = crowd[0] >= rules['match'] and crowd[0] > best
    if best >= rules['match'] and best - second >= rules['margin']:
        if live is not None and live < rules['live_ok']:
            return {'decision': 'uncertain', 'employee': None, 'candidates': candidates, 'note': NOT_SURE_LIVE, **extra}
        return {'decision': 'match', 'employee': scored[0][1], 'candidates': candidates, **extra}
    return {'decision': 'uncertain' if candidates else 'none', 'employee': None, 'candidates': candidates, **extra}


def same_face_elsewhere(templates, others, rules=None):
    """The enrolled employee (other than the one being enrolled) whose face this is, as (employee, score), or None.

    One person must not be enrolled as two employees (a "ghost" worker). `others` maps employee -> unit templates of
    the same model; the best angle against the best angle counts, at the `same_face` line. With numpy (in the ERP
    image) the whole company is compared in one matrix product; without it, the same rule in plain Python.
    """
    rules = rules or settings()
    rows = [(employee, t) for employee, theirs in others.items() for t in theirs if len(t) == len(templates[0])]
    if not rows:
        return None
    try:
        import numpy
    except ImportError:
        numpy = None
    if numpy is not None:
        scores = (numpy.asarray([t for _, t in rows], dtype=numpy.float64)
                  @ numpy.asarray(templates, dtype=numpy.float64).T).max(axis=1)
        best = int(numpy.argmax(scores))
        score = float(scores[best])
    else:
        per_row = [max(cosine(a, t) for a in templates) for _, t in rows]
        best = max(range(len(rows)), key=per_row.__getitem__)
        score = per_row[best]
    return (rows[best][0], round(score, 4)) if score >= rules['same_face'] else None


def validate_consent(consent):
    """The signed agreement shown at enrolment (owner, 26 November 2026): a separate, explicit acceptance."""
    if not isinstance(consent, dict):
        raise RuleError('Record the worker’s acceptance of the agreement before registering their face.', 'agreement_not_accepted')
    if consent.get('accepted') is not True:
        raise RuleError('The worker has not accepted the face attendance agreement.', 'agreement_not_accepted')
    version = str(consent.get('agreement_version') or '').strip()
    language = str(consent.get('language') or '').strip()
    if not version or len(version) > 40:
        raise RuleError('Name the version of the agreement the worker accepted.', 'agreement_not_accepted')
    if not language or len(language) > 40:
        raise RuleError('Name the language the agreement was shown in.', 'agreement_not_accepted')
    if consent.get('identity_checked') is not True:
        raise RuleError('Check the worker’s identity document before enrolling their face.', 'identity_not_checked')
    return {'agreement_version': version, 'language': language}


def current_agreement_accepted(accepted, current):
    """The worker accepted the agreement now in force (P172: version 4 replaced version 3 on 2 December 2026). An
    acceptance of an older version is refused; the worker reads and accepts the current one first."""
    if str(accepted.get('agreement_version') or '').strip() != str(current or '').strip():
        raise RuleError('The worker accepted an older version of the face attendance agreement. Show the current '
                        'version and record their acceptance again.', 'agreement_outdated')


# P125: the live-person step the phone app runs before it sends a face (a random blink or head turn, checked on the
# phone). The server cannot see the step; it records what the app reports and, where a site requires it, refuses
# a face sent without a passed step. No video is sent or kept.
LIVE_ACTIONS = ('blink', 'turn_left', 'turn_right')
LIVE_STEP_MISSING = 'This site asks for the live-person step (blink or turn the head) before a face is sent. Update the app and try again.'
LIVE_STEP_FAILED = 'The live-person step was not passed. Ask the person to follow the prompt on the screen and try again.'


def validate_live_step(value):
    """The app's report `{"challenge": [...], "passed": bool}` as (challenge tuple, passed), or None when absent.
    Strict: known actions only, 1 to 3 of them, `passed` a real boolean, no other keys."""
    if value is None or value == '':
        return None
    if isinstance(value, str):
        import json
        try:
            value = json.loads(value)
        except ValueError:
            raise RuleError('The live-person step report is invalid.', 'live_step_invalid')
    if not isinstance(value, dict) or set(value) - {'challenge', 'passed'}:
        raise RuleError('The live-person step report is invalid.', 'live_step_invalid')
    challenge, passed = value.get('challenge'), value.get('passed')
    if (not isinstance(challenge, list) or not 1 <= len(challenge) <= 3
            or not all(isinstance(a, str) and a in LIVE_ACTIONS for a in challenge) or not isinstance(passed, bool)):
        raise RuleError('The live-person step report is invalid.', 'live_step_invalid')
    return tuple(challenge), passed


def live_step_outcome(value, required):
    """1 when the app reports a passed step, 0 otherwise; refuses (RuleError) when the site requires a passed step."""
    step = validate_live_step(value)
    if required and step is None:
        raise RuleError(LIVE_STEP_MISSING, 'live_step_missing')
    if required and not step[1]:
        raise RuleError(LIVE_STEP_FAILED, 'live_step_failed')
    return 1 if step and step[1] else 0


OVERRIDE_ROLES_ONLY = 'Only HR or the admin can enrol a look-alike.'


def validate_override_reason(reason):
    """The reason HR gives to enrol a genuine look-alike (a twin): 10 to 300 characters, or None when not given."""
    if reason is None:
        return None
    text = str(reason).strip()
    if not text:
        return None
    if not 10 <= len(text) <= 300:
        raise RuleError('Give the reason for enrolling a look-alike in 10 to 300 characters.', 'override_reason')
    return text


# The agreement the app shows at registration (owner, 30 November 2026, on the developer's request): its current
# version and its text per language come from the server, so a phone never shows an old one. The text is the
# deployment's (site config `custom_hr_face` -> `agreement`), because it names the company; the version below is the
# draft in docs/sop/face-attendance-agreement.md, used until the site config names one.
AGREEMENT_VERSION = '2026-12-4'  # version 4, approved by the owner on 2 December 2026 (P172); version 3 was 2026-11-3
AGREEMENT_LANGUAGE = 'English'  # the English text governs where a translation differs (owner, 27 November 2026)


def agreement(conf=None):
    """{version, default_language, languages, texts} from the site config's `agreement`
    (`{"version": "...", "texts": {"English": "...", ...}}`); anything malformed is left out, never guessed."""
    conf = conf if isinstance(conf, dict) else {}
    version = str(conf.get('version') or '').strip()
    if not version or len(version) > 40:
        version = AGREEMENT_VERSION
    texts = {}
    for language, text in (conf.get('texts') if isinstance(conf.get('texts'), dict) else {}).items():
        if isinstance(language, str) and isinstance(text, str) and 0 < len(language.strip()) <= 40 and text.strip():
            texts[language.strip()] = text
    return {'version': version, 'default_language': AGREEMENT_LANGUAGE, 'languages': sorted(texts), 'texts': texts}


# A second registration of an existing person (owner, 30 November 2026): confirmed by the site's project manager or
# an HR manager before its templates are used.
def second_registration(existing_model, current_model, look_alike):
    """True for an enrolment of an employee whose face is already enrolled with the current model, or one that goes
    through the look-alike override. An enrolment with an older model (to enrol again) is not a second one."""
    return bool(look_alike) or (existing_model is not None and str(existing_model) == str(current_model))


CONFIRM_DECISIONS = ('Confirm', 'Reject')


def validate_confirmation(decision, reason):
    """(decision, reason): Confirm, or Reject with a reason (at most 500 characters)."""
    if decision not in CONFIRM_DECISIONS:
        raise RuleError('Choose Confirm or Reject.', 'decision_invalid')
    text = str(reason or '').strip()
    if len(text) > 500:
        raise RuleError('Keep the reason under 500 characters.', 'decision_invalid')
    if decision == 'Reject' and not text:
        raise RuleError('Say why this registration is rejected.', 'decision_invalid')
    return decision, text
