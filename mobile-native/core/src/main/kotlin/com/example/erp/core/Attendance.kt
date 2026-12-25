package com.example.erp.core

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.time.format.DateTimeParseException
import java.util.Locale

/*
 * Own attendance and team attendance by hand (plan of 30 November 2026, parts 3.1, 3.2 without the face parts, 4
 * and 5; launch review part 2, flows 1 to 5). The server is the contract: `custom_hr/API.md` and, for what the owner
 * built on 30 November, pull request #197 (`Rejected`, `return_for_correction`, `engineer_verification`,
 * `shift_now` and `face_on` on `sites[]`, `chosen_by`). The app shows what the server's fields allow and sends what
 * the person did; the server decides every time. Nothing operational is fixed here: the selfie, the fence, approval,
 * the engineer's check and a rejection all come from the server's answers. There is no return for correction (P155,
 * 1 December): a rejection is final and the site's project manager reviews it (P159).
 *
 * Path table (rule R1, written before the code; one test per row, named by its number: `AttendanceTest` for the
 * rules, `AttendanceScreensTest` for the screens).
 *
 * Own attendance
 * | #   | Way in                                   | Expected                                                              |
 * |-----|------------------------------------------|-----------------------------------------------------------------------|
 * | O1  | inside the fence                         | "Inside the site."; sent with place and its time; the server's answer |
 * | O2  | outside the fence                        | "About N m outside"; still sent: the server refuses (`outside_fence`) |
 * | O3  | no location: permission refused,         | said by its reason; sent with `no_location` and no coordinates; the   |
 * |     | location off, no fix in time             | answer says it goes to the approver; ONLY at a Poor GPS site (O24)    |
 * | O24 | no location at a site that is not a Poor | never offered: "Turn on location to check in." (or out), no button;   |
 * |     | GPS site (`no_location_allowed` false;   | `location_needed` says the same (ead47fb, owner 2 Dec 2026)           |
 * |     | ead47fb)                                 | b101: location on but no fix yet: only the no-fix line, never "Turn   |
 * |     |                                          | on location" (also O39); the app keeps looking by itself              |
 * | O25 | no location at a Poor GPS site           | offered; a check-in takes the selfie with the live face check of      |
 * |     | (`no_location_face_required`)            | oneself, whatever the site's selfie settings say; a check-out none    |
 * | O27 | sent without a location, refused         | "Turn on location to check in." (or out), no "without a location",   |
 * |     | `location_needed` (the Poor GPS flag the  | and the site data is read again (second review of 04187cb)            |
 * |     | phone had is out of date)                 |                                                                       |
 * | O28 | a place older than `location_max_age_   | not sent: "The place is too old. Read the place again." and it is     |
 * |     | minutes` (S1, 5 by default), or `location_| read again; `location_old` says the same (own check-in, check-out and |
 * |     | old` from the server                      | team marks)                                                           |
 * | O26 | `hr_confirmation_required` on check-out  | only when this check-out waits for HR (4.6): "Waiting for HR to       |
 * |     |                                          | confirm."; false after a confirmed away check-in: no line             |
 * | O4  | a made-up (mock) location                | said plainly; sent with `mock_location`; the server refuses           |
 * | O5  | selfie wanted / not wanted by the site   | a photo step and `photo` only where `self_photo_required`; a selfie   |
 * |     |                                          | given up sends nothing                                                |
 * | O6  | already checked in                       | the button is "Check out"; `already_checked_in` leads to a refresh    |
 * | O7  | check-out without a check-in             | no "Check out" without an open entry; `no_open_check_in` -> my days   |
 * | O8  | a shift over midnight                    | at 01:00 the entry of the server's `attendance_date` (yesterday) is   |
 * |     |                                          | today's: "Check out", never a second check-in                         |
 * | O9  | every refusal code                       | its sentence and where it leads; an unknown code: the server's words  |
 * | O10 | a lost answer, then a retry              | locked to "Try again" / "Discard"; the same request ID, the same      |
 * |     |                                          | payload                                                               |
 * | O11 | no connection                            | "No connection: this cannot be recorded now."; no button              |
 * | O12 | a location less exact than the site      | "Location not exact enough (about N m)"; only when the site says its  |
 * |     | allows                                   | limit                                                                 |
 * | O13 | a site without a fence                   | "Location found"; no inside or outside is claimed                     |
 * | O14 | the entry's state                        | Submitted or Approved and not out: check out; out: nothing; Rejected  |
 * |     |                                          | (and an older Returned, P155): final, nothing; unknown word: nothing  |
 * | O15 | a check-in not approved yet (B30)        | "Waiting for approval" or "Present", as the setting says              |
 * | O16 | correcting a returned check-in           | removed by P155: there is no return for correction                    |
 * | O17 | the result                               | as the server answered: with the approver, approved at once, without  |
 * |     |                                          | a location, a repeated answer                                         |
 * | O18 | the fingerprint                          | follows `own_request_fingerprint` (B33, off by default)               |
 * | O19 | nowhere to check in                      | no employee record; no site (or a supervisor records the person)      |
 * | O20 | someone else's entry (R2)                | another site's or shift's entry is never taken for today's; a missing |
 * |     |                                          | field makes the whole list unreadable, never an empty list            |
 * | O21 | the server refuses, fails or signs out   | a refusal unlocks the form; a failure without an answer locks it      |
 * | O22 | the site's `own_face_required` (P155)    | true: a selfie always, checked against one's own face; false: a photo |
 * |     |                                          | where the site wants one, with no face check                          |
 *
 * The signed check-in (P172, P173; the owner's round 2, contract 62148e689e35, API.md "The person's own attendance"):
 * | O29 | `check_in_cue` answers                   | read strictly (`cue_id` text, `cue` one of blink, turn_left,           |
 * |     |                                          | turn_right, `expires_in_s` a whole number); damaged or no answer: no  |
 * |     |                                          | step, nothing sent; a refusal: its sentence                           |
 * | O30 | the step on the phone (`CueJudge`)       | passed only when seen after a straight-on start: a blink (eyes closed |
 * |     |                                          | then open), or the nose's move of 0.12 of the face's width that way;  |
 * |     |                                          | a second face, or the face gone for more than 5 frames, starts again; |
 * |     |                                          | an unfinished step gives no photo and no send                         |
 * | O31 | `signed` and the signature input         | base64url (no padding) of the UTF-8 JSON of the listed fields, each   |
 * |     |                                          | as in `payload` (an absent one left out; CI-7, round 8: also          |
 * |     |                                          | `mock_location`, `gps_captured_at`, `clock_offset_s`); the key signs  |
 * |     |                                          | `unformat-check-in-v1\n` + the JSON bytes `signed` decodes to (CI-2,  |
 * |     |                                          | the owner 6 Dec), never the ASCII of `signed`                               |
 * | O32 | `photo_sha256`                           | SHA-256, hex, of the photo's bytes exactly as sent (the data URL's    |
 * |     |                                          | base64 decoded); a photo that is no base64 data URL: nothing signed   |
 * | O33 | offline (no signal at the photo)         | no `cue_id`, the app's own random step with `passed` or `failed`,     |
 * |     |                                          | `offline`, the phone's times, `clock_offset_s` of the last answer;    |
 * |     |                                          | signed, then kept in the outbox (core `Outbox`, b35); a check-out     |
 * |     |                                          | without signal the same, without a photo, step or signature           |
 * | O34 | the cue, key and face refusals           | each code its sentence (`phone_only`, `signature_*`,                  |
 * |     |                                          | `key_check_unavailable`, `cue_*`, `offline_check_in_off`, the face's) |
 * | O35 | the key: none here, cancelled, a fault   | nothing sent: its sentence; the fingerprint of the signature is the   |
 * |     |                                          | only one asked (never a second for `own_request_fingerprint`)         |
 * | O36 | check-out                                | as before: no photo, no signature, no step (API.md `self_check_out`)  |
 * | O37 | a lost answer, then Try again            | exactly the signed request again: no new step, no new fingerprint     |
 *
 * A day of approved work from home (P174; round 8, `check_in_sites[].work_from_home_today`, API.md `self_check_in`):
 * | O38 | the place on such a day                  | "Work from home today (approved)." instead of inside or outside; no   |
 * |     |                                          | fence warning, never blocked by the fence; a made-up or inexact place |
 * |     |                                          | is still said as such (`mock_location`, `location_inaccurate`)        |
 * | O39 | no location on such a day                | never offered, a Poor GPS site too: "Turn on location to check in."   |
 * |     |                                          | (`location_needed`)                                                   |
 * | O40 | the selfie on such a day                 | always, checked against one's own face with the live check; the page |
 * |     |                                          | says "Work from home: a selfie with your own face check is needed."   |
 * | O41 | `wfh_not_for_supervisors`                | "Work from home is not for supervisors. Check in at your site."       |
 * | O42 | the answer's `work_from_home` true       | the result line says "Work from home."                                |
 * | O43 | `my_attendance`'s `auto_checkout_at`     | My days says "Checks out by itself at 20:00." while open, "Checked    |
 * |     | (S3, AT-1; absent on older servers)      | out by itself at 20:00." once it did; nothing when absent or when the |
 * |     |                                          | person checked out themselves (another day: date and time), or on a   |
 * |     |                                          | cancelled, rejected or older returned day                             |
 * | O44 | an online signed check-in (S7, OUT-2)    | `device_captured_at` (the selfie's phone time) and `clock_offset_s`,  |
 * |     |                                          | signed; a resend after a lost answer sends the same, so it keeps the  |
 * |     |                                          | first time (the server holds it inside the cue's window)              |
 *
 * The smooth signed check-in (b136, MD 18 Dec: no burden, fast, the same checks; `HeldStep`, `StepRenewals`, `SteadyFace`):
 * | O45 | when the step is asked                   | only once one steady, well-lit single face was in view for 0.5 s     |
 * |     |                                          | (`SteadyFace`); the camera is open first, the step's time is not     |
 * |     |                                          | spent on finding the face                                            |
 * | O46 | the step's time on the phone             | counted from the ask (never longer than the server gives); usable    |
 * |     |                                          | while more than 2 s (a fifth of a shorter window) are left           |
 * | O47 | the step runs out before the send        | a new step and a new photo by itself, the camera still open, "One    |
 * |     |                                          | moment..."; the server's `cue_expired` the same; at most 2 new steps |
 * |     |                                          | per tap, then the `cue_expired` sentence                             |
 * | O48 | a photo and its step                     | sent only when taken after that step's answer came; an older photo is |
 * |     |                                          | never sent                                                           |
 * | O49 | little time left                         | under 10 s left: a slim line under the camera, no number, no alarm   |
 *
 * Team attendance. Every site is face-only (P155; the MD, 1 December: no switch turns face off for team marking): a
 * present worker is marked by face, by hand only after the failed face checks of one capture session (`FacePicks`
 * K1-K16), and a phone past `days_without_sync_stop` marks nobody. Absent stays as before (MD, 1 Dec). The site's
 * `face_on` is not read at all: since #218 c27242c1 the server has no face switch and sends it always true. A project
 * manager at any site marks nobody (G1): they are not offered My team (core `Access` R4, R12), and the server refuses
 * them with `not_allowed`.
 * | #   | Way in                                   | Expected                                                              |
 * |-----|------------------------------------------|-----------------------------------------------------------------------|
 * | T1  | a worker of my team, not recorded        | `can_capture`: may be marked                                          |
 * | T2  | a worker NOT of my team                  | no `can_capture`: no button; a send is refused by the server (403)    |
 * | T3  | my own record                            | never marked here: "Use your own check-in"                            |
 * | T4  | recorded by another supervisor           | no entry name and no `can_edit`: shown, not opened, not changed       |
 * | T5  | present                                  | the face photo the server's check accepted, the place, `chosen_by`:   |
 * |     |                                          | `matched` with its `attempt_id`, or a hand mark (`picked`, `by_hand`) |
 * |     |                                          | with `session_attempts`; an absence sends no `chosen_by`              |
 * | T6  | present without an accepted face photo   | never sent, at any site, a change too                                 |
 * | T7  | absent                                   | a reason is needed; no photo, no machine                              |
 * | T8  | the work mode                            | only for a worker who needs a machine: Operating with one of the      |
 * |     |                                          | site's machines, or Standby                                           |
 * | T9  | counts                                   | marked of total, sent, to send; over 500 said plainly                 |
 * | T10 | sending the sheet                        | each of my drafts with its own request ID; one fingerprint; where     |
 * |     |                                          | each went is the server's state (engineer, approver, approved)        |
 * | T11 | part sent, part refused                  | each with its reason; a refused one stays a draft                     |
 * | T12 | an older returned entry (P155)           | shown as rejected and only opened, even with `can_edit`; no correcting|
 * | T13 | a rejected entry                         | final: nothing to do                                                  |
 * | T14 | an unknown state word                    | nothing can be done with it                                           |
 * | T15 | no place, or a made-up one               | not sent without a place (the call has no "no location"); a made-up   |
 * |     |                                          | one goes with its mark and the server refuses it (P136)               |
 * | T16 | a lost answer on a mark                  | locked; the same request ID, capture ID and payload                   |
 * | T17 | no connection                            | nothing is marked or sent                                             |
 * | T18 | no shift running at the site             | said plainly; nothing to mark                                         |
 * | T19 | the record changed (older revision)      | the server's sentence and "Refresh"                                   |
 * | T20 | an entry's page                          | its fields, the photo on request, nothing the `can` fields do not     |
 * |     |                                          | allow                                                                 |
 * | T21 | my sent records                          | as `my_records` answers; a rejection shows no reason (P155)           |
 * | T22 | the next worker                          | after a save the next one still to mark                               |
 * | T23 | finding a worker                         | by part of the name or the Employee ID, on the list already loaded    |
 * | T24 | a worker not registered, or              | never marked present, by face or by hand: the row says why; Absent    |
 * |     | whose first registration waits for the PM| stays as before (MD, 1 Dec) (`presentBlocked`; `face_not_registered`) |
 * | T30 | a project manager at any site (G1)       | no My team (`Access`); the admin who is a PM: My team, nobody marked  |
 * |     |                                          | (`TeamFacts.marks`); `not_allowed`: the server's own sentence;        |
 * |     |                                          | `face_part_not_granted`: no face work, and the phone's faces go       |
 * | T31 | a hand mark saved (also by "Try again")  | counted once for K15 (`handMarkedEmployee`); a correction (`name`)    |
 * |     |                                          | is never counted again                                                |
 * | T25 | no face check on this phone              | nobody is marked present: "Face marking needs the face part on this   |
 * |     | (no face files, or no face work)         | phone. Ask your admin."; Absent stays                                 |
 * | T26 | past `days_without_sync_stop`            | nobody is marked, by face or by hand; My team says to sync            |
 * | T27 | the hourly limit of face checks          | only "wait" (`limit_reached`); hand marking never opens               |
 * | T28 | the server's P155 refusals               | `mark_by_hand_not_open`, `match_not_confirmed`, `phone_sync_too_old`, |
 * |     |                                          | `face_needed`: each its sentence                                      |
 * | T29 | any site, whatever its `face_on`         | face-only: T24-T26 apply everywhere (MD, 1 Dec)                       |
 * | T32 | the server's face check is not running   | `engine_off`: said plainly; nothing counted, nothing marked here      |
 * |     | (`engine_off`, `engine_failed`)          |                                                                       |
 * | T33 | over 500 workers, a server with paging   | R6 (owner PR #359): `next_offset` a number: "Show next 500" reads the |
 * |     | (`offset`, `next_offset`)                | page there and adds it (each worker once); null: the last page        |
 * | T34 | over 500, an older server (no            | as before: the first 500 and the count, nothing more to read; a       |
 * |     | `next_offset`); a damaged `next_offset`  | `next_offset` that is not a number past the offset: unreadable        |
 * | O23 | a PM's own check-out away from the site  | accepted: "Checked out. Waiting for HR to confirm (you were outside   |
 * |     | (`hr_confirmation_required`)             | the site)."; without a location: "No location was recorded."          |
 */

/** A shift of a site, as `bootstrap` gives it. [attendanceDate] is the date an entry made now belongs to. */
data class SiteShift(val name: String, val label: String?, val start: String?, val end: String?, val attendanceDate: LocalDate?)

/** The site's fence, for the warning before sending only: the server decides inside or outside. */
data class Fence(val latitude: Double?, val longitude: Double?, val radiusM: Double?, val maximumAccuracyM: Double?)

/** One of `bootstrap` `check_in_sites[]`. */
data class CheckInSite(
    val name: String,
    val label: String,
    val fence: Fence,
    val shifts: List<SiteShift>,
    /** The shift the server takes for a check-in now; null: none. */
    val shiftNow: String?,
    val selfPhotoRequired: Boolean,
    /** P155: the selfie is checked against one's own registered face (then always asked); false: a photo only (O22). */
    val ownFaceRequired: Boolean = false,
    /** O24 (ead47fb): a "Poor GPS site": only here may a check-in or check-out go without a location. */
    val noLocationAllowed: Boolean = false,
    /** O25 (ead47fb): a check-in without a location here takes the selfie with the live face check of oneself. */
    val noLocationFaceRequired: Boolean = false,
    /** O38-O40 (P174): today is an approved day of work from home: no fence, a location and the own-face selfie. */
    val workFromHomeToday: Boolean = false,
) {
    /** O24, O39: whether a check-in or check-out may go without a location now: a Poor GPS site, not on a work-from-home day. */
    val withoutLocation: Boolean get() = noLocationAllowed && !workFromHomeToday
}

data class SiteAsset(val name: String, val label: String)

/** P172: the step of one own check-in: the server's from `check_in_cue` online, the app's own offline (O29-O33). */
enum class Cue(val server: String, val say: String) {
    BLINK("blink", "Blink once."),
    TURN_LEFT("turn_left", "Turn your head to your left."),
    TURN_RIGHT("turn_right", "Turn your head to your right."),
    ;

    companion object {
        fun of(word: String?): Cue? = entries.firstOrNull { it.server == word }

        /** O33: offline, the app's own step. [random]: the phone's secure source. */
        fun random(random: java.util.Random): Cue = entries[random.nextInt(entries.size)]
    }
}

/** O29: `check_in_cue`'s answer: the step, its ID, and how many seconds it may be used. */
data class ServerCue(val id: String, val cue: Cue, val expiresInS: Int)

/** O29: a step, or why there is none (nothing is sent then). */
data class CueAnswer(val cue: ServerCue?, val refusal: AttendanceRefusal?)

/**
 * O30-O33: a step on the phone; [id] null offline (no `cue_id`). Online only a seen step is ever sent; offline the
 * step's result goes as it was ([passed] false: `failed`, recorded for the approver; API.md `self_check_in`).
 */
data class CueSeen(val cue: Cue, val id: String?, val passed: Boolean = true)

/** O30: where the one face is in a frame, as fractions of the frame's width and height: its box's centre and width, and the eyes' gap. */
data class FaceBox(val centreX: Double, val centreY: Double, val width: Double, val eyeGap: Double)

/**
 * O30: judges the check-in's step frame by frame from MediaPipe's numbers: `blink` is the larger of the two eyes'
 * blink scores (0 open, 1 closed), `turn` the nose tip's place between the face's sides (0.5 straight; above: the
 * person turns to their own left), as the face trial measures them. A straight-on start with open eyes comes first, so
 * a head already turned or eyes already closed prove nothing. The numbers are the trial's (blink above 0.5 closed,
 * below 0.2 open; a turn of 0.12).
 *
 * The pass holds only while the same face stays in view without a break (security review S1: no step done, then a
 * printout raised): any frame after it with no face or with two, [HOLD_MS] without a photo, the face's width or eye
 * gap more than [CHANGE] away from the straight-on start's, or one frame's jump of more than [CHANGE] in the box's
 * centre (in face widths) or size cancels it, and the step starts again. Without a box nothing counts (review SF3):
 * a straight start needs one on every frame, and a frame after the pass with one face but no box ends the pass. The
 * camera asks the pass by its [passedAt] token, so the photo belongs to that pass and no later one (SF2), and the
 * photo itself must show the same face ([still], SF1). Used on one thread; [passedAt] and [holds] may be read from
 * another.
 */
/**
 * [centre]: the straight-on turn and [goal]: the turn asked, on the measure fed to [frame]. The check-in's defaults (0.5,
 * [TURN_GOAL]) are the nose between the face's sides; the re-key passes the server's own measure ([PairShot.judge]).
 * [absolute]: the start is taken only within it of [centre], and a turn passes at [goal] from [centre] itself, not
 * from the start position (the re-key, RK-S8).
 */
class CueJudge(val cue: Cue, private val centre: Double = 0.5, private val goal: Double = TURN_GOAL, private val absolute: Double? = null) {
    /** When the step was seen (the frames' clock); null while no pass holds. The camera keeps it as the pass's token. */
    @Volatile
    var passedAt: Long? = null
        private set
    private val start = mutableListOf<Double>()
    private val startBoxes = mutableListOf<FaceBox>()
    @Volatile
    private var turn0: Double? = null
    private var width0: Double? = null
    private var gap0: Double? = null
    private var last: FaceBox? = null
    private var closed = false
    private var lost = 0

    /**
     * A straight-on start was taken (the step is judged from here on). Read on the judge's own thread and, by the
     * camera's photo tap, on the main thread: safe, as [turn0] is @Volatile.
     */
    val started: Boolean get() = turn0 != null

    /**
     * For the camera's picture only, never judged on: how far [turn] is from the straight-on start (before it: from
     * [centre]), in steps of the turn asked; above 0: to the person's own left.
     */
    fun lean(turn: Double): Double = (turn - (turn0 ?: centre)) / goal

    /**
     * The step was seen, and the same face is still in view within [HOLD_MS] of it, at [nowMs] (the frames' clock).
     * With [since] (SF2): and it is still that pass, not a later one.
     */
    fun holds(nowMs: Long, since: Long? = null): Boolean = passedAt?.let { (since == null || it == since) && nowMs - it <= HOLD_MS } == true

    /**
     * One frame at [nowMs] with [faces] faces and the one face's [box] (null when there is not exactly one, or it
     * could not be measured); true while the step's pass holds. A frame that could not be read at all is
     * `frame(0, ...)`: after the pass, a break.
     */
    fun frame(faces: Int, blink: Double, turn: Double, nowMs: Long, box: FaceBox?): Boolean {
        val at = passedAt
        if (at != null) {
            val previous = last
            last = box
            return if (faces != 1 || box == null || nowMs - at > HOLD_MS || changed(box) || jumped(previous, box)) reset() else true
        }
        if (faces > 1) return reset()
        // No face, or one that could not be measured: a lost frame (SF3: never judged without its box).
        if (faces == 0 || box == null) return if (++lost > LOST_MAX) reset() else false
        lost = 0
        last = box
        val straight = turn0
        if (straight == null) {
            if (blink < OPEN && kotlin.math.abs(turn - centre) < (absolute ?: goal)) {
                start += turn
                startBoxes += box
            } else {
                start.clear()
                startBoxes.clear()
            }
            if (start.size >= START_FRAMES) {
                turn0 = start.sorted()[start.size / 2]
                width0 = startBoxes.map { it.width }.sorted()[startBoxes.size / 2]
                gap0 = startBoxes.map { it.eyeGap }.sorted()[startBoxes.size / 2]
            }
            return false
        }
        val seen = when (cue) {
            Cue.BLINK -> {
                if (blink > CLOSED) closed = true
                closed && blink < OPEN
            }
            // [absolute]: the turn itself, as the photo is judged (RK-S8); otherwise from the start position.
            Cue.TURN_LEFT -> turn - (if (absolute != null) centre else straight) >= goal
            Cue.TURN_RIGHT -> (if (absolute != null) centre else straight) - turn >= goal
        }
        if (seen) passedAt = nowMs
        return seen
    }

    /**
     * SF1: the photo itself, [box] its one face (null: none, two, or not measured). True when it is the same face as
     * the last judged frame (within [CHANGE] in centre, in face widths, size and eye gap) and, as every frame, as
     * the straight-on start's. Otherwise the pass ends and the step starts again.
     */
    fun still(box: FaceBox?): Boolean {
        val before = last
        val same = passedAt != null && box != null && before != null && !jumped(before, box) && !changed(box) &&
            kotlin.math.abs(box.eyeGap / before.eyeGap - 1) <= CHANGE
        return same || reset()
    }

    /**
     * The camera's last word on a photo taken for the pass [token]: handed on only when the photo itself showed the
     * same face ([stillSeen], from [still]) and that same pass still holds at [nowMs] (SF1, SF2).
     */
    fun photoFits(stillSeen: Boolean, token: Long?, nowMs: Long): Boolean = stillSeen && token != null && holds(nowMs, token)

    /** The face's width or eye gap more than [CHANGE] away from the straight-on start's. */
    private fun changed(box: FaceBox): Boolean {
        val w = width0
        val g = gap0
        return (w != null && kotlin.math.abs(box.width / w - 1) > CHANGE) || (g != null && kotlin.math.abs(box.eyeGap / g - 1) > CHANGE)
    }

    /** One frame's jump of the box: its centre by more than [CHANGE] of the face's width, or its size by more than [CHANGE]. */
    private fun jumped(before: FaceBox?, now: FaceBox): Boolean {
        if (before == null) return false
        val moved = kotlin.math.hypot(now.centreX - before.centreX, now.centreY - before.centreY)
        return moved > CHANGE * before.width || kotlin.math.abs(now.width / before.width - 1) > CHANGE
    }

    /** The pass cancelled, a second face, or the face gone too long before the pass: the step starts again from a straight-on start. */
    private fun reset(): Boolean {
        passedAt = null
        start.clear()
        startBoxes.clear()
        turn0 = null
        width0 = null
        gap0 = null
        last = null
        closed = false
        lost = 0
        return false
    }

    companion object {
        const val CLOSED = 0.5
        const val OPEN = 0.2
        const val TURN_GOAL = 0.12
        const val START_FRAMES = 5
        /** Frames without a face tolerated before the pass (a turn can lose the face for a moment); after it, none. */
        const val LOST_MAX = 5

        // ponytail: the 3 s and 20 % below are first guesses from the security review (S1), not measured; they need the
        // MD's phone test (cleanup row of the signed check-in, part c) and become settings if sites need other values.
        /** After the pass, the photo must be taken within this time (the frames' clock, milliseconds). */
        const val HOLD_MS = 3_000L
        /** The largest change of the face's size, eye gap or place (in face widths) still taken as the same face. */
        const val CHANGE = 0.2
    }
}

/**
 * b136 (O46-O48): one server step as this phone holds it: [askedAtMs] when `check_in_cue` was asked and [gotAtMs] when
 * its answer came, both on the phone's steady clock (ms). Its time runs from the ask, so the phone never counts more
 * time than the server gives.
 */
class HeldStep(val step: ServerCue, val askedAtMs: Long, val gotAtMs: Long) {
    /** The step's time left at [nowMs], in ms (below 0 once run out). */
    fun leftMs(nowMs: Long): Long = step.expiresInS * 1_000L - (nowMs - askedAtMs)

    /** O46: the least time left for a photo and a send: [SEND_MARGIN_MS], or a fifth of a shorter window, so it is never run out at once. */
    val marginMs: Long get() = minOf(SEND_MARGIN_MS, step.expiresInS * 1_000L / 5)

    /** O46: still worth a photo and a send: more than [marginMs] left. */
    fun usable(nowMs: Long): Boolean = leftMs(nowMs) > marginMs

    /** O49: under [SLOW_MS] left, how full the slim line is (1 at [SLOW_MS] left, 0 at none); null while there is more time. */
    fun slowShare(nowMs: Long): Float? = leftMs(nowMs).takeIf { it < SLOW_MS }?.let { (it.coerceAtLeast(0).toFloat() / SLOW_MS).coerceIn(0f, 1f) }

    /** O48: a photo taken at [photoAtMs] belongs to this step only when it was taken after the step's answer came. */
    fun fits(photoAtMs: Long): Boolean = photoAtMs >= gotAtMs

    companion object {
        /** The least time left for a photo and a send to still reach the server in time (the steady clock, ms). */
        const val SEND_MARGIN_MS = 2_000L
        /** Under this time left the slim line shows (O49). */
        const val SLOW_MS = 10_000L
    }
}

/** b136 (O47): the steps of one check-in tap: the first, then at most [MOST] new ones when a step runs out. */
class StepRenewals {
    /** How many steps were asked so far for this tap. */
    var asked = 0
        private set

    /** True (and counted) when one more step may be asked: the first, or a new one while fewer than [MOST] were used. */
    fun ask(): Boolean = (asked <= MOST).also { if (it) asked++ }

    companion object {
        /** New steps asked by themselves per tap, after the first (MD 18 Dec: at most 2). */
        const val MOST = 2
    }
}

/**
 * b136 (O45): the step is asked only once one steady, well-lit single face has been in view for [HOLD_MS] without a
 * break. [frame] gets each frame's verdict (exactly one face, no photo problem, looking straight) on its clock.
 */
class SteadyFace {
    private var since: Long? = null

    /** True once the good frames have lasted [HOLD_MS]; any frame that is not good starts the count again. */
    fun frame(good: Boolean, nowMs: Long): Boolean {
        if (!good) {
            since = null
            return false
        }
        val start = since ?: nowMs.also { since = it }
        return nowMs - start >= HOLD_MS
    }

    companion object {
        const val HOLD_MS = 500L
    }
}

/**
 * b136 (O45-O48): the camera's side of the step. [frame] says when the step must be asked: the first once [SteadyFace]
 * holds, a new one at once when the held step is no longer [HeldStep.usable] (the old one is dropped then, so no photo
 * is handed on with it). [hands] gives the step a photo taken at [photoAtMs] may go with, or null. How many steps one tap
 * may ask is the screen's ([StepRenewals]). Frames and answers may come on different threads.
 */
class StepWatch {
    private val steady = SteadyFace()

    /** The step in use; null before the first answer and while a new one is asked. */
    @Volatile
    var held: HeldStep? = null
        private set

    /** True while an answer is awaited. */
    @Volatile
    var asking = false
        private set

    /** One frame ([good]: see [SteadyFace]) at [nowMs]: true when the step must be asked now (and it counts as asked). */
    @Synchronized
    fun frame(good: Boolean, nowMs: Long): Boolean {
        if (asking) return false
        val step = held
        val ask = if (step == null) steady.frame(good, nowMs) else !step.usable(nowMs)
        if (ask) {
            held = null
            asking = true
        }
        return ask
    }

    /** The answer came: [step] is used from now on (null: none came; the camera ends with the screen's words). */
    @Synchronized
    fun got(step: HeldStep?) {
        held = step
        asking = false
    }

    /** O48: the step a photo taken at [photoAtMs] may be sent with at [nowMs]: only one answered before it and still usable. */
    fun hands(photoAtMs: Long, nowMs: Long): HeldStep? = held?.takeIf { it.fits(photoAtMs) && it.usable(nowMs) }
}

/** O24, O27: what the place is needed for, in "Turn on location to ...". */
enum class Doing(val words: String) { CHECK_IN("check in"), CHECK_OUT("check out"), MARK("mark") }

/** One of `bootstrap` `sites[]`: a site where the person has a team role. */
data class TeamSite(
    val name: String,
    val label: String,
    val supervisor: Boolean,
    val approver: Boolean,
    val verifier: Boolean,
    val shifts: List<SiteShift>,
    val shiftNow: String?,
    val assets: List<SiteAsset>,
    /** `supervisors[]`: each supervisor's user and the name to show for them. */
    val supervisors: Map<String, String> = emptyMap(),
    /** `sites[]` has no fence today; kept for when it has. */
    val fence: Fence? = null,
    /** P159: the person registers faces at this site (`may_register`: its HR Exec, the HR Head or the admin). */
    val mayRegister: Boolean = false,
    /** P159: the departments the person marks for here (`departments[]`); empty for a project manager. */
    val departments: List<String> = emptyList(),
    /**
     * P159 `may_request_team`: the site's HR Exec, the HR Head or the admin, who (like a project manager) see every
     * worker of the site in `team` (API.md), so a row there says nothing about whose team it is.
     */
    val mayRequestTeam: Boolean = false,
    /**
     * A present worker needs a photo. The server's call needs one at every site today and names no setting for it;
     * `team_photo_required` is read when the server starts sending it.
     */
    val photoForPresent: Boolean = true,
)

/** One of the person's own check-ins, as `my_attendance` answers it. */
data class OwnEntry(
    val name: String,
    val site: String,
    val shift: String?,
    val attendanceDate: LocalDate,
    val state: String,
    val checkInTime: LocalDateTime? = null,
    val checkOutTime: LocalDateTime? = null,
    val checkoutMethod: String? = null,
    val capturedOffline: Boolean = false,
    val locationMissing: Boolean = false,
    val revision: Int? = null,
    val reviewRemarks: String? = null,
    /** S3, AT-1: when the automatic check-out is due (fixed at check-in); null from servers without it. */
    val autoCheckOutAt: LocalDateTime? = null,
    /** P24: a cancelled day is now a Half Day (true) or not counted (false); null: any other state, not sent, or another attendance of that date decides. */
    val halfDay: Boolean? = null,
)

/** One worker of `team`. The `can` fields are the server's; the app offers nothing they do not allow. */
data class TeamWorker(
    val employee: String,
    val employeeName: String,
    val designation: String? = null,
    val machineRequired: Boolean = false,
    /** The entry's name; null when there is none or the person may not open it. */
    val entry: String? = null,
    val state: String = Attendance.NOT_RECORDED,
    val revision: Int? = null,
    val canCapture: Boolean = false,
    val canEdit: Boolean = false,
    /** P159: the worker's department. */
    val department: String? = null,
    /** P159: another team's worker of a department the person marks for: marked as usual, flagged for the PM. */
    val otherTeam: Boolean = false,
    /** P159: a team request for the worker waits for approval. */
    val teamRequestPending: Boolean = false,
    /** The worker's own supervisor (`supervisor`, a user ID). */
    val supervisor: String? = null,
    /** S3 (3da0443): the server's own word on whether this person may ask to re-register this worker; null: not sent. */
    val mayAskReregistration: Boolean? = null,
    /** P24: as [OwnEntry.halfDay]; also null where the person may not open the entry. */
    val halfDay: Boolean? = null,
)

/** The answer of `team` for one site and shift. [nextOffset] (T33): where the next page starts; null: none, or an older server (T34). */
data class TeamSheet(val workers: List<TeamWorker>, val total: Int, val truncated: Boolean, val attendanceDate: LocalDate?, val missing: Int, val nextOffset: Int? = null)

/** One of `my_records`: an entry the person captured. */
data class SentRecord(val name: String, val employee: String, val employeeName: String, val site: String, val shift: String?, val attendanceDate: LocalDate, val state: String, val reviewRemarks: String? = null)

/** One entry, as `entry` answers it. */
data class EntryPage(
    val name: String,
    val employeeName: String,
    val site: String,
    val shift: String?,
    val attendanceDate: LocalDate,
    val status: String?,
    val state: String,
    val workMode: String? = null,
    val asset: String? = null,
    val remarks: String? = null,
    val reviewRemarks: String? = null,
    val hasPhoto: Boolean = false,
    val capturedAt: LocalDateTime? = null,
    val checkInTime: LocalDateTime? = null,
    val checkOutTime: LocalDateTime? = null,
    val verifiedBy: String? = null,
    val locationMissing: Boolean = false,
    val revision: Int? = null,
    /** What this person may do with it now, as the server says (`can_review`, `can_verify`). Nothing else is offered. */
    val canReview: Boolean = false,
    val canVerify: Boolean = false,
    /** The engineer flagged it, with this remark (`verification_flagged`, `verification_remarks`). */
    val flagged: Boolean = false,
    val flagRemarks: String? = null,
    /** How the worker was chosen (`face_chosen_by`: matched, picked, by_hand) and the server's photo check. */
    val chosenBy: String? = null,
    val photoCheck: String? = null,
    /** Who made the entry (`captured_by`, the server's user ID). */
    val capturedBy: String? = null,
    /**
     * 3.5 (ead47fb): the full name of `captured_by`, or null; never a user ID or a mail address. S4 (NM-1): with the
     * role word when the server sends one, "Meena (Supervisor)" ([Format.person]).
     */
    val capturedByName: String? = null,
    /** G4: marked offline by someone who has since left this site; the PM decided it (`captured_by_removed`). */
    val capturedByRemoved: Boolean = false,
    /** P159: another team's worker of the marker's department (`other_team_mark`): it waits for the project manager. */
    val otherTeamMark: Boolean = false,
    /** P159: the worker's own supervisor (`responsible_supervisor`, a user ID; shown only by the site's name for it). */
    val responsibleSupervisor: String? = null,
    /** A PM's own check-in was outside the site's fence (`outside_fence`). */
    val outsideFence: Boolean = false,
    /** Q5: the own check-out was outside the site's fence (`checkout_outside_fence`). */
    val checkoutOutsideFence: Boolean = false,
    /** P215 (S8): outside every zone of the site, kept for the approver (`outside_zones`); approved only on its own. */
    val outsideZones: Boolean = false,
    /** P24: as [OwnEntry.halfDay]. */
    val halfDay: Boolean? = null,
)

/** Why the phone has no place. */
enum class NoPlace(val line: String) {
    PERMISSION_REFUSED("No location: the app is not allowed to read it."),
    LOCATION_OFF("No location: the phone's location is switched off."),
    /** Allowed and switched on, but no fix in time (indoors, at night): nothing is wrong in the settings (walk R7). */
    NO_FIX("No location yet. Go outside or near a window, then try again."),

    /** The server could not use the place it got, and the person chose to go on without one. */
    CHOSEN("No location: you chose to go on without one."),
}

/** What the phone's location service answered. [Fix.at] is the phone's clock when the place was fetched. */
sealed interface PlaceRead {
    data class Fix(val latitude: Double, val longitude: Double, val accuracyM: Double, val at: LocalDateTime, val mock: Boolean = false) : PlaceRead

    data class Missing(val why: NoPlace) : PlaceRead
}

enum class PlaceKind { INSIDE, OUTSIDE, INEXACT, NO_FENCE, MISSING, MADE_UP, WORK_FROM_HOME }

/** The place in words, before sending. [metresOutside] only for [PlaceKind.OUTSIDE]. */
data class PlaceLine(val kind: PlaceKind, val words: String, val metresOutside: Int? = null)

/** The server's state words, each with what it is called here. An unknown word is never guessed: it allows nothing. */
enum class EntryState(val server: String?, val word: String, val tone: Tone) {
    NOT_RECORDED("Not recorded", "Not marked", Tone.CARE),
    DRAFT("Draft", "Not sent", Tone.CARE),
    WITH_ENGINEER("Pending Verification", "With the engineer", Tone.WAITING),
    // One word per state across the app (walk R10): the same as My attendance says.
    SUBMITTED("Submitted", "Waiting for approval", Tone.WAITING),
    VERIFIED("Verified", "Waiting for approval", Tone.WAITING),
    APPROVED("Approved", "Approved", Tone.GOOD),
    // No return for correction (P155): an older returned entry reads as rejected.
    RETURNED("Returned", "Rejected", Tone.WRONG),
    REJECTED("Rejected", "Rejected", Tone.WRONG),
    /** P24: HR cancelled the approved day. Neither approved nor rejected: a month counts it as another state. */
    CANCELLED("Cancelled", "Cancelled", Tone.PLAIN),
    UNKNOWN(null, "Unknown", Tone.CARE);

    companion object {
        fun of(state: String?): EntryState = entries.firstOrNull { it.server != null && it.server == state?.trim() } ?: UNKNOWN
    }
}

enum class OwnAction { CHECK_IN, CHECK_OUT }

/** What the person's own attendance at a site is now, and the one thing they may do. [action] null: nothing. */
data class OwnNow(val action: OwnAction?, val entry: OwnEntry?, val line: String, val tone: Tone)

/** Where a refusal leads, so none is a dead end. */
enum class After { READ_PLACE, WITHOUT_LOCATION, PHONE_SETTINGS, SELFIE, REFRESH, REASON, BACK }

data class AttendanceRefusal(val sentence: String, val after: After)

enum class WorkerAction { MARK, CHANGE, OPEN }

/** What the supervisor filled in for one worker. [present] null: not chosen yet. */
data class MarkForm(val present: Boolean? = null, val operating: Boolean? = null, val asset: String? = null, val remarks: String = "")

data class TeamCounts(val total: Int, val marked: Int, val sent: Int, val toSend: Int)

/** What the server says about the person's own attendance. A part that could not be loaded is null and says so. */
data class OwnFacts(
    /** `bootstrap` `employee`; null: no active employee record is linked. */
    val employee: String?,
    val sites: List<CheckInSite>?,
    val days: List<OwnEntry>?,
    /** Server clock minus phone clock, in seconds, from `bootstrap` `server_now`. */
    val clockOffsetS: Long = 0,
    val online: Boolean = true,
    /** `bootstrap` `user`: the sign-in ID, signed with the check-in (O31). */
    val user: String? = null,
)

/** What the server says about the person's team. [teams]: the answer of `team` per site, for that site's `shift_now`. */
data class TeamFacts(
    val employee: String?,
    val sites: List<TeamSite>?,
    val teams: Map<String, TeamSheet?>,
    val records: List<SentRecord>?,
    val clockOffsetS: Long = 0,
    val online: Boolean = true,
    /** T30: false for a project manager at any site (`sites[].approver`), who marks nobody (G1). */
    val marks: Boolean = true,
    /** `bootstrap` `user`: the person's sign-in ID, to compare with a team row's `supervisor`. */
    val user: String? = null,
)

/**
 * How a present worker was chosen (`save_capture` `chosen_by`: `matched`, `picked`,
 * `by_hand`; P155, API.md "A capture session"). [attemptId]: for `matched`, the face check that recognised the worker;
 * [sessionAttempts]: for a hand mark, the attempt IDs of its capture session's failed checks. A hand mark always waits
 * for the PM.
 */
data class FaceMark(
    val chosenBy: String, val attemptId: String? = null, val sessionAttempts: List<String> = emptyList(),
    /** Without signal only (`face_sync` `phone`): the phone's own score of the photo against the chosen worker. */
    val score: Double? = null,
    /** Without signal only: the phone's live-face reading of the photo, 0 to 1 (`phone.live`). */
    val live: Double? = null,
    /** Without signal only: the five points the photo was lined up on, in its pixels (`points`). */
    val points: List<Pair<Double, Double>>? = null,
) {
    val handMark: Boolean get() = chosenBy != MATCHED

    companion object {
        const val MATCHED = "matched"
        const val PICKED = "picked"
        const val BY_HAND = "by_hand"
    }
}

/**
 * A refusal's `code` stands at the top of the server's answer, beside the sentence; [Saver] hands on the sentence
 * only. This keeps each refusal's code by its tracking number until the screen takes it. The real connection must
 * put the answer's top-level `code` into the reply's fields (for the lead to wire). A phone's clock that is ahead (P311)
 * hands on no code, so every page shows the server's own sentence about the clock and none calls it "too late".
 */
class RefusalCodes(private val inner: Transport) : Transport {
    private val codes = HashMap<String, String>()

    @Synchronized
    private fun keep(id: String, code: String?) {
        if (code == null) codes.remove(id) else codes[id] = code
    }

    override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
        keep(trackingId, null)
        val reply = inner.call(method, args, trackingId)
        if (reply is Reply.Answer && reply.status >= 400) keep(trackingId, reply.fields["code"].takeUnless { SignedDecision.clockAhead(reply.fields) })
        return reply
    }

    /** The code of the last refusal under this tracking number, once. */
    @Synchronized
    fun take(id: String): String? = codes.remove(id)
}

object Attendance {
    private const val API = "erpnext_drive_integrations.custom_hr.api."
    const val CHECK_IN = API + "self_check_in"
    const val CHECK_OUT = API + "self_check_out"
    const val SAVE_CAPTURE = API + "save_capture"
    const val SUBMIT = API + "submit"

    const val NOT_RECORDED = "Not recorded"
    const val PRESENT = "Present"
    const val ABSENT = "Absent"
    const val OPERATING = "Operating"
    const val STANDBY = "Standby"
    const val NOT_APPLICABLE = "Not applicable"

    /** T32: `engine_off`. A capture the server already holds waits for the project manager (API.md). */
    const val ENGINE_OFF = "The face check of the company system is not running right now, so no face can be checked. Nothing was counted. Tell your admin."

    /** T30: the server's own words for a project manager (G1). */
    const val PM_WORDS = "A project manager approves and does not mark attendance or register faces, at any site."

    /** T30: `face_part_not_granted`. */
    const val NO_FACE_PART = "This phone no longer does face work: your role does not use it. Nothing was counted."

    /** The server's own limit on remarks; longer ones are refused (`remarks_too_long`). */
    const val MAX_REMARKS = 2000

    private val SERVER_TIME: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss", Locale.ENGLISH)

    // ---- Reading the server's answers. A row without what it must have makes the whole list unreadable (null):
    // ---- a damaged answer never turns into "no entries" or "nobody on the team".

    private fun Map<String, Any?>.text(key: String): String? = (this[key] as? String)?.trim()?.takeIf { it.isNotEmpty() }

    private fun Map<String, Any?>.number(key: String): Double? = when (val value = this[key]) {
        is Number -> value.toDouble()
        is String -> value.trim().toDoubleOrNull()
        else -> null
    }

    private fun Map<String, Any?>.whole(key: String): Int? = number(key)?.toInt()

    /** The server writes a yes as true or 1 (a check box). Anything else, also a missing value, is a no. */
    private fun Map<String, Any?>.yes(key: String): Boolean = when (val value = this[key]) {
        is Boolean -> value
        is Number -> value.toInt() == 1
        is String -> value.trim() == "1" || value.trim().lowercase() == "true"
        else -> false
    }

    /** P24: `half_day`, never "no" when the server sent nothing (or nothing readable): then the app says only that HR changed the day. */
    private fun Map<String, Any?>.halfDay(): Boolean? = this["half_day"]?.let(::yesNo)

    private fun rows(value: Any?): List<Map<String, Any?>>? {
        val list = value as? List<*> ?: return null
        val out = ArrayList<Map<String, Any?>>(list.size)
        for (item in list) {
            val row = item as? Map<*, *> ?: return null
            out += row.entries.associate { it.key.toString() to it.value }
        }
        return out
    }

    /** A server time ("2026-11-30 08:57:03", also with fractions of a second), or null when it is not one. */
    fun time(text: String?): LocalDateTime? = try {
        text?.trim()?.takeIf { it.isNotEmpty() }?.let { LocalDateTime.parse(it.substringBefore('.'), SERVER_TIME) }
    } catch (e: DateTimeParseException) {
        null
    }

    fun day(text: String?): LocalDate? = try {
        text?.trim()?.takeIf { it.isNotEmpty() }?.let(LocalDate::parse)
    } catch (e: DateTimeParseException) {
        null
    }

    private fun shifts(value: Any?): List<SiteShift>? = rows(value)?.map {
        SiteShift(it.text("name") ?: return null, it.text("label"), it.text("start"), it.text("end"), day(it.text("attendance_date")))
    }

    private fun fence(row: Map<String, Any?>) = Fence(row.number("latitude"), row.number("longitude"), row.number("radius_m"), row.number("maximum_accuracy_m"))

    /** `bootstrap` `check_in_sites[]`. */
    fun checkInSites(bootstrap: Map<String, Any?>): List<CheckInSite>? = rows(bootstrap["check_in_sites"])?.map {
        val name = it.text("name") ?: return null
        val home = it.yes("work_from_home_today")
        CheckInSite(
            name, it.text("label") ?: name, fence(it), shifts(it["shifts"]) ?: return null, it.text("shift_now"), it.yes("self_photo_required"), it.yes("own_face_required"),
            it.yes("no_location_allowed"), it.yes("no_location_face_required"), home,
        )
    }

    /** `bootstrap` `sites[]`. */
    fun teamSites(bootstrap: Map<String, Any?>): List<TeamSite>? = rows(bootstrap["sites"])?.map {
        val name = it.text("name") ?: return null
        val assets = rows(it["assets"])?.map { asset -> (asset.text("name") ?: return null).let { id -> SiteAsset(id, asset.text("label") ?: id) } } ?: return null
        TeamSite(
            name, it.text("label") ?: name, it.yes("supervisor"), it.yes("approver"), it.yes("verifier"), shifts(it["shifts"]) ?: return null, it.text("shift_now"), assets,
            supervisors = rows(it["supervisors"])?.mapNotNull { s -> s.text("user")?.let { u -> u to (s.text("label") ?: u) } }?.toMap().orEmpty(),
            fence = if (it["latitude"] != null) fence(it) else null,
            photoForPresent = if (it["team_photo_required"] == null) true else it.yes("team_photo_required"),
            mayRegister = it.yes("may_register"), departments = (it["departments"] as? List<*>).orEmpty().filterIsInstance<String>(),
            mayRequestTeam = it.yes("may_request_team"),
        )
    }

    /** Server clock minus phone clock in seconds, from `bootstrap` `server_now`; null when the server sent no time. */
    fun clockOffset(bootstrap: Map<String, Any?>, phoneNow: LocalDateTime): Long? =
        time(bootstrap.text("server_now"))?.let { java.time.Duration.between(phoneNow, it).seconds }

    /** `my_attendance`. */
    fun ownDays(answer: Any?): List<OwnEntry>? = rows(answer)?.map {
        OwnEntry(
            it.text("name") ?: return null, it.text("site") ?: return null, it.text("shift"), day(it.text("attendance_date")) ?: return null, it.text("state") ?: return null,
            time(it.text("check_in_time")), time(it.text("check_out_time")), it.text("checkout_method"), it.yes("captured_offline"), it.yes("location_missing"),
            it.whole("revision"), it.text("review_remarks"), time(it.text("auto_checkout_at")), it.halfDay(),
        )
    }

    /** O43: the automatic check-out of an own day, in words; null when the server gave none, the person checked out, or the day was rejected or cancelled. */
    fun autoCheckOut(entry: OwnEntry): String? {
        if (EntryState.of(entry.state) in setOf(EntryState.CANCELLED, EntryState.REJECTED, EntryState.RETURNED)) return null
        val due = entry.autoCheckOutAt ?: return null
        val at = if (due.toLocalDate() == entry.attendanceDate) clock(due) else Format.dayTime(due)
        return when (entry.checkOutTime) {
            null -> "Checks out by itself at $at."
            due -> "Checked out by itself at $at."
            else -> null
        }
    }

    /** `team`. */
    fun teamSheet(answer: Map<String, Any?>): TeamSheet? {
        val workers = rows(answer["workers"])?.map {
            TeamWorker(
                it.text("employee") ?: return null, it.text("employee_name") ?: return null, it.text("designation"), it.yes("machine_required"),
                it.text("entry"), it.text("state") ?: return null, it.whole("revision"), it.yes("can_capture"), it.yes("can_edit"),
                it.text("department"), it.yes("other_team"), it.yes("team_request_pending"), it.text("supervisor"),
                mayAskReregistration = if ("may_ask_reregistration" in it) it.yes("may_ask_reregistration") else null, halfDay = it.halfDay(),
            )
        } ?: return null
        // T33, T34: a page past this one only where the server says where it starts (null or absent: none).
        val next = if (answer["next_offset"] == null) null else answer.number("next_offset")?.takeIf { it % 1.0 == 0.0 && it > (answer.number("offset") ?: 0.0) }?.toInt() ?: return null
        return TeamSheet(byName(workers), answer.whole("total") ?: return null, answer.yes("truncated"), day(answer.text("attendance_date")), answer.whole("missing") ?: return null, next)
    }

    // Natural order (walk R13): fake-staff2 before fake-staff10; the server sends text order.
    private fun byName(workers: List<TeamWorker>) = workers.sortedWith { a, b -> natural(a.employeeName, b.employeeName).takeIf { it != 0 } ?: a.employee.compareTo(b.employee) }

    /** T33: `team`'s arguments; [offset] only past the first page (an older server takes it and ignores it). */
    fun teamArgs(site: String, shift: String, offset: Int = 0): Map<String, String?> =
        mapOf("site" to site, "shift" to shift) + (if (offset > 0) mapOf("offset" to offset.toString()) else emptyMap())

    /**
     * T33: the next page added to what is shown, each worker once; the counts and where the page after starts are the
     * newest page's. A page of another day (the shift moved on between the two reads) is not added: [shown] stays.
     */
    fun morePages(shown: TeamSheet, next: TeamSheet): TeamSheet {
        if (next.attendanceDate != shown.attendanceDate) return shown
        val have = shown.workers.mapTo(HashSet()) { it.employee }
        return next.copy(workers = byName(shown.workers + next.workers.filter { it.employee !in have }))
    }

    /** `my_records`. */
    fun records(answer: Any?): List<SentRecord>? = rows(answer)?.map {
        SentRecord(
            it.text("name") ?: return null, it.text("employee") ?: return null, it.text("employee_name") ?: return null, it.text("site") ?: return null,
            it.text("shift"), day(it.text("attendance_date")) ?: return null, it.text("state") ?: return null, it.text("review_remarks"),
        )
    }

    /**
     * Two names in natural order: a run of digits counts as one number ("staff2" before "staff10"), letters without
     * case. Digits are only 0 to 9, by hand, so the phone's regex and locale play no part (E20).
     */
    fun natural(a: String, b: String): Int {
        var i = 0
        var j = 0
        while (i < a.length && j < b.length) {
            if (a[i] in '0'..'9' && b[j] in '0'..'9') {
                val startA = i
                val startB = j
                while (i < a.length && a[i] in '0'..'9') i++
                while (j < b.length && b[j] in '0'..'9') j++
                val x = a.substring(startA, i).trimStart('0')
                val y = b.substring(startB, j).trimStart('0')
                val order = if (x.length != y.length) x.length - y.length else x.compareTo(y)
                if (order != 0) return order
            } else {
                val order = a[i].lowercaseChar().compareTo(b[j].lowercaseChar())
                if (order != 0) return order
                i++
                j++
            }
        }
        return (a.length - i) - (b.length - j)
    }

    /**
     * T21, walk R9: My sent records holds the team's entries only (the person's own check-ins are in My attendance),
     * the newest day first; within a day the server's order (last changed first) stays. Null stays null: unreadable.
     */
    fun sentRecords(records: List<SentRecord>?, me: String?): List<SentRecord>? =
        records?.filter { me == null || it.employee != me }?.sortedByDescending { it.attendanceDate }

    /** `entry`. */
    fun entryPage(answer: Map<String, Any?>): EntryPage? {
        val name = answer.text("name") ?: return null
        val worker = answer.text("employee_name") ?: return null
        val site = answer.text("site") ?: return null
        val date = day(answer.text("attendance_date")) ?: return null
        val state = answer.text("state") ?: return null
        return EntryPage(
            name, worker, site, answer.text("shift"), date, answer.text("attendance_status"), state,
            answer.text("work_mode"), answer.text("asset"), answer.text("remarks"), answer.text("review_remarks"), answer.text("photo") != null,
            time(answer.text("captured_at")), time(answer.text("check_in_time")), time(answer.text("check_out_time")), answer.text("verified_by"),
            answer.yes("location_missing"), answer.whole("revision"),
            canReview = answer.yes("can_review"), canVerify = answer.yes("can_verify"),
            flagged = answer.yes("verification_flagged"), flagRemarks = answer.text("verification_remarks"),
            chosenBy = answer.text("face_chosen_by"), photoCheck = answer.text("hand_photo_check"),
            capturedBy = answer.text("captured_by"), capturedByName = Format.person(answer, "captured_by") { return null }, capturedByRemoved = answer.yes("captured_by_removed"),
            otherTeamMark = answer.yes("other_team_mark"), responsibleSupervisor = answer.text("responsible_supervisor"), outsideFence = answer.yes("outside_fence"), checkoutOutsideFence = answer.yes("checkout_outside_fence"),
            outsideZones = answer.yes("outside_zones"), halfDay = answer.halfDay(),
        )
    }

    // ---- The place, in words. For display only: the server decides.

    /** Metres between two places (the server's own formula). */
    fun distanceM(lat1: Double, lon1: Double, lat2: Double, lon2: Double): Double {
        val a = Math.toRadians(lat1)
        val b = Math.toRadians(lat2)
        val h = Math.pow(Math.sin((b - a) / 2), 2.0) + Math.cos(a) * Math.cos(b) * Math.pow(Math.sin(Math.toRadians(lon2 - lon1) / 2), 2.0)
        return 6371000 * 2 * Math.asin(Math.min(1.0, Math.sqrt(h)))
    }

    private fun metres(value: Double): Int = Math.round(value).toInt()

    /**
     * The place as the person reads it before sending. "Inside" and "outside" are said only for a site that has a
     * fence, and "not exact enough" only when the site says its limit: the app keeps no limit of its own.
     */
    fun placeLine(fence: Fence?, siteLabel: String, place: PlaceRead, workFromHome: Boolean = false): PlaceLine = when (place) {
        is PlaceRead.Missing -> PlaceLine(PlaceKind.MISSING, place.why.line)
        is PlaceRead.Fix -> {
            val limit = fence?.maximumAccuracyM
            val radius = fence?.radiusM ?: 0.0
            when {
                place.mock -> PlaceLine(PlaceKind.MADE_UP, "Your phone says this location is made up. It is sent with that mark, and the company system refuses it.")
                limit != null && limit > 0 && place.accuracyM > limit -> PlaceLine(PlaceKind.INEXACT, "Location not exact enough (about ${metres(place.accuracyM)} m).")
                // O38: no fence on an approved day of work from home; the place is still sent and recorded.
                workFromHome -> PlaceLine(PlaceKind.WORK_FROM_HOME, WORK_FROM_HOME_TODAY)
                fence?.latitude == null || fence.longitude == null || radius <= 0 ->
                    PlaceLine(PlaceKind.NO_FENCE, "Location found, exact to about ${metres(place.accuracyM)} m.")
                else -> {
                    val outside = distanceM(place.latitude, place.longitude, fence.latitude, fence.longitude) - radius
                    if (outside <= 0) PlaceLine(PlaceKind.INSIDE, "Inside the site.")
                    else metres(Math.ceil(outside)).let { PlaceLine(PlaceKind.OUTSIDE, "About $it m outside $siteLabel.", it) }
                }
            }
        }
    }

    // ---- The person's own attendance.

    fun clock(moment: LocalDateTime): String = Format.time(moment)

    private fun shiftOf(shifts: List<SiteShift>, name: String?): SiteShift? = shifts.firstOrNull { it.name == name }

    /** The shift as a fact: "Day shift, 08:00 to 20:00". The person never chooses it. */
    fun shiftLine(shifts: List<SiteShift>, shiftNow: String?): String? {
        val name = shiftNow ?: return null
        val shift = shiftOf(shifts, name)
        val hours = if (shift?.start != null && shift.end != null) ", ${shift.start} to ${shift.end}" else ""
        return "${shift?.label ?: name} shift$hours"
    }

    /** The date an entry made now belongs to, as the server says (a night shift: the date it starts). */
    fun attendanceDate(shifts: List<SiteShift>, shiftNow: String?): LocalDate? = shiftOf(shifts, shiftNow)?.attendanceDate

    /** The word for an own check-in's state. Not approved yet: "Waiting for approval" or "Present", as B30 says. */
    fun ownWord(state: String, unapprovedWaiting: Boolean): Pair<Tone, String> = when (val known = EntryState.of(state)) {
        EntryState.SUBMITTED, EntryState.VERIFIED, EntryState.WITH_ENGINEER -> if (unapprovedWaiting) Tone.WAITING to "Waiting for approval" else Tone.GOOD to "Present"
        // The same word as My sent records (walk R10).
        EntryState.APPROVED -> Tone.GOOD to "Approved"
        else -> known.tone to known.word
    }

    /**
     * What the person may do at [site] now, from the server's fields only: today's entry is the one of this site,
     * the server's `shift_now` and that shift's `attendance_date`. Nothing is offered for a state the app does not know.
     */
    fun ownNow(site: CheckInSite, days: List<OwnEntry>, unapprovedWaiting: Boolean = AppSettings.DEFAULTS.attendanceUnapprovedWaiting): OwnNow {
        val shift = site.shiftNow ?: return OwnNow(null, null, "This site has no shift running now. Ask the admin.", Tone.CARE)
        // Without the shift's date the app cannot tell which entry is today's: "Check in" is offered and the server decides.
        val date = attendanceDate(site.shifts, shift)
        val entry = date?.let { day -> days.firstOrNull { it.site == site.name && it.shift == shift && it.attendanceDate == day } }
            ?: return OwnNow(OwnAction.CHECK_IN, null, "Not checked in yet.", Tone.CARE)
        val checkedIn = entry.checkInTime?.let { " at ${clock(it)}" }.orEmpty()
        return when (val state = EntryState.of(entry.state)) {
            // No return for correction (P155): an older returned entry is shown as rejected, and nothing is corrected here.
            EntryState.REJECTED, EntryState.RETURNED -> OwnNow(null, entry, "Your check-in was rejected. A rejection is final: the day is not counted. The project manager reviews it.", Tone.WRONG)
            EntryState.SUBMITTED, EntryState.APPROVED -> {
                val (tone, word) = ownWord(entry.state, unapprovedWaiting)
                val out = entry.checkOutTime
                if (out != null) OwnNow(null, entry, "Checked in$checkedIn, checked out at ${clock(out)}${method(entry.checkoutMethod)}. $word.", Tone.PLAIN)
                else OwnNow(OwnAction.CHECK_OUT, entry, "Checked in$checkedIn. $word.", tone)
            }
            EntryState.CANCELLED -> OwnNow(null, entry, ApprovedDays.workerLine(entry.halfDay), Tone.PLAIN)
            EntryState.UNKNOWN -> OwnNow(null, entry, "The answer has a state this app does not know. Nothing can be done with it here.", Tone.CARE)
            // The server's own check-in makes none of these; shown as they are, with nothing to do.
            else -> OwnNow(null, entry, "Checked in$checkedIn. ${state.word}.", Tone.WAITING)
        }
    }

    /** A check-out the person did not make themselves says how it was made (for example by the system). */
    private fun method(method: String?): String = when {
        method == null || method.startsWith("Self check-out") -> ""
        method.startsWith("Automatic") -> " by the system"
        else -> " (${method.lowercase()})"
    }

    /** Every code the server gives with a refusal of own attendance (API.md, and `rejected_final` of #197). */
    val CODES: List<String> = listOf(
        "outside_fence", "location_inaccurate", "location_old", "location_needed", "location_invalid", "mock_location", "photo_needed",
        "already_checked_in", "not_a_site_shift", "no_shift", "offline_too_old", "time_future", "time_needed", "clock_invalid",
        "checkout_before_check_in", "closed_automatically", "no_open_check_in", "not_yours", "not_returned", "reason_needed", "rejected_final",
        "no_employee", "supervisor_records", "not_your_site", "company_mismatch", "request_id_needed", "request_id_used", "remarks_too_long", "refused",
        // P157: every write once (API.md "Every write, once").
        "request_id_mismatch", "request_id_invalid", "attempt_id_needed", "in_progress", "payload_invalid",
        // P159: teams by department, and team requests.
        "no_team", "other_department", "not_your_team", "already_marked",
        "no_department", "same_team", "supervisor_needed", "request_pending", "other_site", "site_disabled", "already_assigned", "own_request", "approver_unknown",
        // 6fb435cb: a decision names the request's version; nobody adds themselves to a site; a worker who left.
        "version_needed", "self_added", "employee_inactive",
        // P172 (O34): the key phone, the signature, the step, offline, and the own face at the server.
        "phone_only", "signature_needed", "signature_invalid", "signature_mismatch", "key_check_unavailable",
        "cue_invalid", "cue_expired", "cue_failed", "cue_needed", "offline_check_in_off",
        "own_face_not_matched", "not_live", "no_clear_face",
        // P174 (O41): work from home.
        "wfh_not_for_supervisors",
    )

    /**
     * What a refusal says and where it leads (plan 4.2). [server] is the server's own sentence, as [Saver] made it
     * readable; it is shown for `refused`, for a code this app does not know and when the server sent no code.
     */
    fun refusal(
        code: String?, server: String, siteLabel: String? = null, place: PlaceLine? = null, noLocation: Boolean = false, doing: Doing = Doing.CHECK_IN,
        sentWithout: Boolean = false,
    ): AttendanceRefusal = when (code) {
        // O24 (ead47fb): without a location only at a Poor GPS site; anywhere else the location must be on. O27: sent
        // without one and refused all the same, the site is no longer a Poor GPS site: never offered again.
        "location_needed", "location_invalid" -> if (noLocation && !sentWithout) {
            AttendanceRefusal("No usable location arrived. Read the place again, or go on without a location: then the approver decides.", After.WITHOUT_LOCATION)
        } else {
            AttendanceRefusal(turnOnLocation(doing), After.PHONE_SETTINGS)
        }
        "outside_fence" -> AttendanceRefusal(
            (place?.metresOutside?.let { "You are about $it m outside ${siteLabel ?: "the site"}." } ?: "You are outside ${siteLabel ?: "the site"}'s attendance area.") +
                " Go to the site and read the place again.",
            After.READ_PLACE,
        )
        "location_inaccurate" -> AttendanceRefusal("The location is not exact enough. Step outside or wait a moment, then read the place again.", After.READ_PLACE)
        "location_old" -> AttendanceRefusal(PLACE_TOO_OLD, After.READ_PLACE)
        "mock_location" -> AttendanceRefusal("Your phone says the location is made up. Switch off any app that changes the location, then read the place again. The attempt was recorded.", After.PHONE_SETTINGS)
        "photo_needed" -> AttendanceRefusal("This site needs a selfie.", After.SELFIE)
        "already_checked_in" -> AttendanceRefusal("You are already checked in for this shift.", After.REFRESH)
        "not_a_site_shift", "no_shift" -> AttendanceRefusal("This site has no shift running now. Ask the admin.", After.BACK)
        "offline_too_old" -> AttendanceRefusal("This was saved too long ago and is no longer accepted. Ask your approver to record the day.", After.REFRESH)
        "time_future", "time_needed", "clock_invalid" -> AttendanceRefusal("The phone's clock is wrong. Set it to automatic time, connect once and try again.", After.PHONE_SETTINGS)
        "checkout_before_check_in" -> AttendanceRefusal("A check-out cannot be before the check-in. Check the phone's clock.", After.REFRESH)
        // S2: the automatic check-out was fixed at the check-in (`auto_checkout_at`); a later check-out is refused.
        "closed_automatically" -> AttendanceRefusal("This shift was already checked out automatically at its set time. Nothing more is needed.", After.REFRESH)
        "no_open_check_in" -> AttendanceRefusal("There is no open check-in to close.", After.REFRESH)
        "not_yours" -> AttendanceRefusal("This is not your check-in.", After.REFRESH)
        "not_returned" -> AttendanceRefusal("This check-in can no longer be changed here.", After.REFRESH)
        "rejected_final" -> AttendanceRefusal("This was rejected. A rejection is final: the day is not counted.", After.REFRESH)
        "reason_needed" -> AttendanceRefusal("Say what you changed.", After.REASON)
        "remarks_too_long" -> AttendanceRefusal("The text is too long: at most $MAX_REMARKS characters.", After.REASON)
        "no_employee" -> AttendanceRefusal("Your sign-in is not linked to an employee record. Ask HR.", After.BACK)
        "supervisor_records" -> AttendanceRefusal("Your supervisor records your attendance. Nothing is needed here.", After.BACK)
        "not_your_site", "company_mismatch" -> AttendanceRefusal("You cannot check in at this site. Ask HR.", After.REFRESH)
        // P157: the request ID itself (Requests, Q2 to Q6); the screens make a new ID for a mismatch or a used one.
        "request_id_needed", "request_id_used", "request_id_mismatch", "request_id_invalid", "attempt_id_needed", "in_progress" ->
            AttendanceRefusal(Requests.sentence(code)!!, After.BACK)
        "payload_invalid" -> AttendanceRefusal("The company system could not read this request. Nothing was changed. Update the app.", After.BACK)
        // A plain 417 with `code` (#218 API.md): at one's own check-in with `own_face_required`, and a team capture.
        "face_not_registered" -> AttendanceRefusal("The face is not registered, or the project manager has not approved it yet. Nobody is marked present by face until then.", After.REFRESH)
        // P155 (API.md on p155/field-face-rules). The hourly limit only means wait: it never opens marking by hand.
        "limit_reached" -> AttendanceRefusal("The face checks of this hour are used up. Wait, then take the face again. A limit never opens marking by hand.", After.BACK)
        "mark_by_hand_not_open" -> AttendanceRefusal("Marking by hand is not open yet: the company system did not count enough failed face checks in this capture session. Take the face check again.", After.BACK)
        "match_not_confirmed" -> AttendanceRefusal("The company system has not recognised this worker in this capture. Take the face check again.", After.BACK)
        "phone_sync_too_old" -> AttendanceRefusal("This phone had not been online for too long when the photo was taken. Go where there is signal, open the app, then mark again.", After.REFRESH)
        "face_needed" -> AttendanceRefusal("At this site a present worker is marked by face. Take the face check.", After.BACK)
        // T32 (#218 c27242c1): no face engine on the server. Nothing is counted or marked here; tell the admin.
        "engine_off" -> AttendanceRefusal(ENGINE_OFF, After.BACK)
        "engine_failed" -> AttendanceRefusal("The company system could not read the face in this photo. Take it again.", After.BACK)
        // T30 (G1): a phone whose face part was withdrawn, for example of a person who is now a project manager.
        "face_part_not_granted" -> AttendanceRefusal(NO_FACE_PART, After.BACK)
        // P159 (API.md at 39177a27): teams by department.
        "no_team" -> AttendanceRefusal("This worker has no approved team yet, so nobody can mark them. HR asks for the team first.", After.REFRESH)
        "other_department" -> AttendanceRefusal("This worker belongs to another department. You mark only the workers of your own departments.", After.REFRESH)
        "not_your_team" -> AttendanceRefusal("This worker is not on your team.", After.REFRESH)
        "already_marked" -> AttendanceRefusal("Another supervisor already marked this worker for this shift.", After.REFRESH)
        // P159: team requests (asked and decided on the web for now).
        "no_department" -> AttendanceRefusal("The worker's employee record names no department. Ask HR.", After.BACK)
        "same_team" -> AttendanceRefusal("The worker is already in this team.", After.BACK)
        "supervisor_needed" -> AttendanceRefusal("Choose the supervisor of the new team.", After.BACK)
        "request_pending" -> AttendanceRefusal("A team request for this worker already waits for approval.", After.REFRESH)
        "other_site" -> AttendanceRefusal("The worker is in a team at another project.", After.BACK)
        "site_disabled" -> AttendanceRefusal("This site is switched off. Ask the admin.", After.BACK)
        "already_assigned" -> AttendanceRefusal("The worker already has a team.", After.REFRESH)
        "own_request" -> AttendanceRefusal("You asked for this, so someone else decides it.", After.BACK)
        "approver_unknown" -> AttendanceRefusal("Nobody is named to approve this. Ask the admin.", After.BACK)
        "version_needed" -> AttendanceRefusal("Open the request again before you decide it.", After.REFRESH)
        "self_added" -> AttendanceRefusal("You cannot add yourself to a site. Another admin does it.", After.BACK)
        // A worker set to Left: their team ended; a rehire is a new onboarding (6fb435cb).
        "employee_inactive" -> AttendanceRefusal("This worker is no longer active. A worker who comes back is set up again by HR.", After.REFRESH)
        // P172 (O34): the key phone, its signature and the step. Nothing was recorded; a new tap asks a new step.
        // b109: a check-out in its own words (a kept one refused when sent, told by the outbox).
        "phone_only" -> AttendanceRefusal("Check ${if (doing == Doing.CHECK_OUT) "out" else "in"} only from the phone that holds your sign-in key. Nothing was recorded.", After.BACK)
        // CI-2: also a check-in signed the old way (before the decoded bytes were signed) and tried again: the unanswered
        // request is let go, so a new check-in (a new step, a new signature) is the next tap.
        "signature_needed", "signature_invalid" -> AttendanceRefusal("The company system did not accept this phone's signature. Nothing was recorded. Check in again; if it happens again, tell your admin.", After.BACK)
        "signature_mismatch" -> AttendanceRefusal("What was signed is not what arrived. Nothing was recorded. Check in again.", After.BACK)
        "key_check_unavailable" -> AttendanceRefusal("The company system could not check your sign-in key just now. Nothing was recorded. Try again in a moment.", After.BACK)
        "cue_invalid" -> AttendanceRefusal("The step was not accepted. Nothing was recorded. Check in again: you get a new step.", After.BACK)
        "cue_expired" -> AttendanceRefusal("The step took too long. Nothing was recorded. Check in again: you get a new step.", After.BACK)
        "cue_failed", "cue_needed" -> AttendanceRefusal("The step was not done. Nothing was recorded. Check in again and do the step shown.", After.BACK)
        "offline_check_in_off" -> AttendanceRefusal("Check-ins saved without signal are switched off. Check in where there is signal.", After.BACK)
        // P172: the selfie against one's own registered face, at the server.
        "own_face_not_matched" -> AttendanceRefusal("The selfie does not match your registered face. Nothing was recorded. Take it again in good light; if it happens again, tell HR.", After.BACK)
        "not_live" -> AttendanceRefusal("The company system could not see a live face in the selfie. Nothing was recorded. Take it again, facing the camera.", After.BACK)
        "no_clear_face" -> AttendanceRefusal("The selfie shows no clear face. Nothing was recorded. Take it again in good light.", After.BACK)
        // O41 (P174): a supervisor has no work from home, also one who became a supervisor after it was approved.
        "wfh_not_for_supervisors" -> AttendanceRefusal("Work from home is not for supervisors. Check in at your site.", After.BACK)
        // "not_allowed" and every other code: the server's own sentence (G1's is "A project manager approves and does
        // not mark attendance or register faces, at any site.").
        else -> AttendanceRefusal(server, After.BACK)
    }

    // ---- What is sent. The server's calls take one `payload`; every save carries its request ID.

    /** The server's clock for a moment on the phone's clock. */
    fun serverTime(phone: LocalDateTime, clockOffsetS: Long): String = SERVER_TIME.format(phone.plusSeconds(clockOffsetS))

    /** The place as it is sent: its numbers and when it was fetched, or the "no location" mark with no numbers at all. */
    fun placeFields(place: PlaceRead, clockOffsetS: Long): Map<String, Any?> = when (place) {
        is PlaceRead.Missing -> mapOf("no_location" to true)
        is PlaceRead.Fix -> mapOf("latitude" to place.latitude, "longitude" to place.longitude, "accuracy_m" to place.accuracyM, "gps_captured_at" to serverTime(place.at, clockOffsetS)) +
            if (place.mock) mapOf("mock_location" to true) else emptyMap()
    }

    /** `self_check_in`: no shift (the server chooses it); a photo only when one was taken; P172: the step seen. */
    fun checkInFields(site: String, place: PlaceRead, photo: String?, requestId: String, clockOffsetS: Long, cue: CueSeen? = null): Map<String, Any?> =
        mapOf("site" to site, "request_id" to requestId) + placeFields(place, clockOffsetS) + (if (photo != null) mapOf("photo" to photo) else emptyMap()) +
            (cue?.let(::cueFields) ?: emptyMap())

    /** O29, O33: the step as sent: online with the server's `cue_id`, offline without; only a seen step is sent. */
    fun cueFields(cue: CueSeen): Map<String, Any?> = (if (cue.id != null) mapOf("cue_id" to cue.id) else emptyMap()) + mapOf("cue" to cue.cue.server, "cue_result" to if (cue.passed) PASSED else FAILED)

    /**
     * O33: a check-in taken without signal (API.md "A time"): the place's time and the capture's on the phone's clock
     * (the server adds [clockOffsetS], measured at the last connection), the app's own step without `cue_id` and its
     * result. Kept in the outbox until sent (core `Outbox`).
     */
    fun offlineCheckInFields(site: String, place: PlaceRead, photo: String, requestId: String, clockOffsetS: Long, cue: Cue, capturedAt: LocalDateTime, passed: Boolean = true): Map<String, Any?> =
        checkInFields(site, place, photo, requestId, 0, CueSeen(cue, null, passed)) + offlineFields(capturedAt, clockOffsetS)

    /** O33: a check-out taken without signal: as [checkOutFields], with the phone's times and the last offset. */
    fun offlineCheckOutFields(entry: String, place: PlaceRead, requestId: String, clockOffsetS: Long, capturedAt: LocalDateTime): Map<String, Any?> =
        checkOutFields(entry, place, requestId, 0) + offlineFields(capturedAt, clockOffsetS)

    /**
     * O44 (S7, OUT-2): an online signed check-in carries the time its selfie was taken on the phone's clock and the last
     * offset, signed with it, so a resend after a lost answer keeps that time. The server takes it only inside the cue's
     * window (never before arrival minus `check_in_cue_seconds`, never after arrival); an older server ignores it online.
     */
    fun onlineTimeFields(capturedAt: LocalDateTime, clockOffsetS: Long): Map<String, Any?> =
        mapOf("device_captured_at" to SERVER_TIME.format(capturedAt), "clock_offset_s" to clockOffsetS)

    private fun offlineFields(capturedAt: LocalDateTime, clockOffsetS: Long) =
        mapOf("offline" to true, "device_captured_at" to SERVER_TIME.format(capturedAt), "clock_offset_s" to clockOffsetS)

    // ---- P172 (O29-O32): the step and the signature.

    const val CHECK_IN_CUE = API + "check_in_cue"
    const val PASSED = "passed"
    const val FAILED = "failed"

    /** O31: what the phone's key signs before the bytes `signed` decodes to (AppKey's `Purpose.CHECK_IN`; checked in AppKeyTest). */
    const val CHECK_IN_PREFIX = "unformat-check-in-v1\n"

    /**
     * O31: the fields in `signed`, in this order, each as sent in `payload`. CI-7 (owner, 6 Dec; round 8): also
     * `mock_location`, `gps_captured_at` and `clock_offset_s`; the server ignores them in `signed` until a later contract.
     */
    val SIGNED_KEYS = listOf(
        "user", "site", "request_id", "latitude", "longitude", "accuracy_m", "no_location", "offline", "device_captured_at", "photo_sha256",
        "cue_id", "cue", "cue_result", "mock_location", "gps_captured_at", "clock_offset_s",
    )

    const val NO_STEP = "The company system did not give the check-in step. Nothing was sent. Try again."
    const val STEP_NOT_SEEN = "The step was not seen. Nothing was sent. Check in again and do the step shown."

    /** b136 (O47): while a new step is asked by itself, the camera still open. */
    const val ONE_MOMENT = "One moment…"

    /** b136, P381 (the owner's words, 24 Dec 2026): shown when the check starts at media volume 0; it blocks nothing. */
    const val SOUND_OFF = "Sound is off. Turn up the media volume to hear the steps."
    const val NOT_SIGNABLE = "This check-in could not be signed. Nothing was sent. Refresh, then check in again."

    /** O29: `check_in_cue`'s reply: the step read strictly, or the sentence of why there is none. */
    fun cueAnswer(reply: Reply): CueAnswer {
        if (reply is Reply.Unsafe) return CueAnswer(null, AttendanceRefusal(reply.sentence, After.BACK))
        if (reply !is Reply.Answer) return CueAnswer(null, AttendanceRefusal(NO_STEP, After.BACK))
        // Signed out (401, or the sign-in service's redirect to its login page): sign in again, as everywhere.
        if (reply.status == 401 || reply.status in 300..399) return CueAnswer(null, AttendanceRefusal(Why.SIGNED_OUT.sentence, After.BACK))
        // Never the server's raw text: only a sentence a person can read (Saver's `readable`), else the app's own.
        if (reply.status !in 200..299) return CueAnswer(null, refusal(reply.fields["code"], readable(reply.message) ?: NO_STEP))
        val id = reply.fields["cue_id"]?.takeIf { it.isNotBlank() && it.length <= 200 && it.trim() == it }
        val cue = Cue.of(reply.fields["cue"])
        val seconds = reply.fields["expires_in_s"]?.takeIf { it.all(Char::isDigit) }?.toIntOrNull()?.takeIf { it > 0 }
        return if (id == null || cue == null || seconds == null) CueAnswer(null, AttendanceRefusal(NO_STEP, After.BACK)) else CueAnswer(ServerCue(id, cue, seconds), null)
    }

    /** O32: SHA-256, hex, of the photo's bytes exactly as sent: the base64 of a `data:image/...;base64,` URL decoded. */
    fun photoSha256(photo: String): String? {
        val comma = photo.indexOf(',')
        if (comma < 0 || !photo.startsWith("data:image/") || !photo.substring(0, comma).endsWith(";base64")) return null
        val bytes = try {
            java.util.Base64.getDecoder().decode(photo.substring(comma + 1))
        } catch (e: IllegalArgumentException) {
            return null
        }
        return java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
    }

    /**
     * O31: `signed`: base64url without padding of the UTF-8 JSON of [SIGNED_KEYS], each exactly as in [fields] (the
     * payload about to be sent, written by the same [json]), the sign-in ID [user] and the photo's hash; a field the
     * payload leaves out is left out here too. Null when there is no photo to hash: nothing is signed or sent.
     */
    fun signed(user: String, fields: Map<String, Any?>): String? {
        val hash = (fields["photo"] as? String)?.let(::photoSha256) ?: return null
        val all = fields + ("user" to user) + ("photo_sha256" to hash)
        val json = json(SIGNED_KEYS.filter { all[it] != null }.associateWith { all[it] })
        return B64URL.encodeToString(json.toByteArray(Charsets.UTF_8))
    }

    /**
     * O31, CI-2 (the owner, 6 Dec): the bytes the key signs for any signed document: [prefix] (it names the kind), then the
     * exact UTF-8 JSON bytes that [signed] encodes, decoded back, never the ASCII of [signed] itself. Null when [signed]
     * is not base64url without padding as [signed] writes it: nothing is signed.
     */
    fun signatureInput(signed: String, prefix: String = CHECK_IN_PREFIX): ByteArray? {
        val json = try {
            java.util.Base64.getUrlDecoder().decode(signed)
        } catch (e: IllegalArgumentException) {
            return null
        }
        // Only the one way of writing those bytes (no padding, no stray bits): anything else was not made here.
        if (B64URL.encodeToString(json) != signed) return null
        return prefix.toByteArray(Charsets.UTF_8) + json
    }

    /** O31: the payload as sent: [fields] with `signed` and the key's [signature] (DER, base64url without padding). */
    fun signedFields(fields: Map<String, Any?>, signed: String, signature: ByteArray): Map<String, Any?> =
        fields + mapOf("signed" to signed, "signature" to B64URL.encodeToString(signature))

    private val B64URL = java.util.Base64.getUrlEncoder().withoutPadding()

    /** `self_check_out`. */
    fun checkOutFields(entry: String, place: PlaceRead, requestId: String, clockOffsetS: Long): Map<String, Any?> =
        mapOf("name" to entry, "request_id" to requestId) + placeFields(place, clockOffsetS)

    /**
     * `save_capture` for one worker marked by hand. [requestId] names the entry, [captureId] this attempt. A
     * change of a draft carries the entry and the revision last seen. The call has no "no location": [place] is a fix.
     */
    fun markFields(site: String, shift: String, worker: TeamWorker, form: MarkForm, place: PlaceRead.Fix, photo: String?, requestId: String, captureId: String, clockOffsetS: Long, face: FaceMark? = null): Map<String, Any?> {
        val present = form.present == true
        val machine = present && worker.machineRequired
        return mapOf(
            "site" to site, "shift" to shift, "employee" to worker.employee, "request_id" to requestId, "capture_id" to captureId,
            "attendance_status" to if (present) PRESENT else ABSENT,
            "work_mode" to if (machine) (if (form.operating == true) OPERATING else STANDBY) else NOT_APPLICABLE,
            "asset" to if (machine && form.operating == true) form.asset else null,
            "remarks" to form.remarks.trim().ifEmpty { null },
            "photo" to if (present) photo else null,
            "name" to worker.entry, "revision" to if (worker.entry != null) worker.revision else null,
            // T5: only a present worker marked by face says how it was chosen; an absence sends no `chosen_by`.
            "chosen_by" to face?.chosenBy?.takeIf { present },
            // The `attempt_id` of the `face_identify` whose answer was the server's match (FaceIdentify, I1).
            "attempt_id" to face?.attemptId?.takeIf { present && face.chosenBy == FaceMark.MATCHED },
            "session_attempts" to face?.sessionAttempts?.takeLast(FaceIdentify.MOST_ATTEMPTS)?.takeIf { present && face.handMark && it.isNotEmpty() },
        ).filterValues { it != null } + placeFields(place, clockOffsetS)
    }

    /** `submit`: plain arguments, not a payload. */
    fun submitArgs(entry: String, requestId: String): Map<String, String?> = mapOf("name" to entry, "request_id" to requestId)

    /** The one argument of a payload call. */
    fun payload(fields: Map<String, Any?>): Map<String, String?> = mapOf("payload" to json(fields))

    /**
     * A JSON object of texts, numbers, yes/no, lists and objects inside it (a team capture without signal nests its
     * `phone` and its lists). Written here because the rules module has no JSON library.
     */
    fun json(fields: Map<String, Any?>): String = fields.entries.joinToString(",", "{", "}") { (key, value) -> quote(key) + ":" + value(value) }

    private fun value(value: Any?): String = when (value) {
        null -> "null"
        is Boolean, is Int, is Long -> value.toString()
        is Double -> BigDecimal.valueOf(value).toPlainString()
        is List<*> -> value.joinToString(",", "[", "]", transform = ::value)
        is Map<*, *> -> json(value.entries.associate { it.key.toString() to it.value })
        else -> quote(value.toString())
    }

    private fun quote(text: String): String = buildString(text.length + 2) {
        append('"')
        for (c in text) {
            when {
                c == '"' -> append("\\\"")
                c == '\\' -> append("\\\\")
                c == '\n' -> append("\\n")
                c < ' ' -> append("\\u").append(c.code.toString(16).padStart(4, '0'))
                else -> append(c)
            }
        }
        append('"')
    }

    // ---- The server's answer, in words. Nothing here is said before the answer came.

    private fun where(state: String?, unapprovedWaiting: Boolean): String = when (EntryState.of(state)) {
        EntryState.APPROVED -> "Approved."
        EntryState.SUBMITTED, EntryState.VERIFIED -> if (unapprovedWaiting) "Waiting for approval." else "Present."
        EntryState.WITH_ENGINEER -> "With the engineer."
        EntryState.RETURNED, EntryState.REJECTED -> Approvals.REJECTED
        EntryState.CANCELLED -> ApprovedDays.WORKER_LINE
        else -> "The answer has a state this app does not know."
    }

    /** After `self_check_in`. A repeated request answers the name and the state only. */
    fun checkedIn(answer: Map<String, String?>, unapprovedWaiting: Boolean): String {
        val at = time(answer["check_in_time"])?.let { " at ${clock(it)}" }.orEmpty()
        val missing = answer["location_missing"]?.lowercase().let { it == "true" || it == "1" }
        // O42 (P174): the answer's `work_from_home`.
        val home = if (answer["work_from_home"]?.lowercase().let { it == "true" || it == "1" }) "Work from home. " else ""
        // P215 (S8): kept although outside every zone of the site, at a site whose rule is "keep for review".
        val zones = if (answer["outside_zones"]?.lowercase().let { it == "true" || it == "1" }) " $OUTSIDE_ZONES_SAVED" else ""
        return "Checked in$at. $home" + where(answer["state"], unapprovedWaiting) + (if (missing) " No location was recorded, so the approver decides." else "") + zones
    }

    /** P215 (S8): an own check-in saved outside every zone of its site. */
    const val OUTSIDE_ZONES_SAVED = "Saved outside the site's zones, so your manager will check it."

    /** P215 (S8): an entry outside every zone of its site, on the approver's and the person's pages. */
    const val OUTSIDE_ZONES = "Outside every zone of the site."

    /**
     * After `self_check_out`. O23: a PM's check-out away from the site is accepted and waits for HR (Q5). O26 (4.6,
     * ead47fb): `hr_confirmation_required` only when this check-out itself waits; otherwise it is shown as sent.
     */
    fun checkedOut(answer: Map<String, String?>): String {
        val at = time(answer["check_out_time"])?.let { " at ${clock(it)}" }.orEmpty()
        fun yes(key: String) = answer[key]?.lowercase().let { it == "true" || it == "1" }
        val hr = when {
            !yes("hr_confirmation_required") -> ""
            yes("outside_fence") -> " Waiting for HR to confirm (you were outside the site)."
            else -> " Waiting for HR to confirm."
        }
        return "Checked out$at." + (if (answer["checkout_method"]?.contains("no location") == true) " No location was recorded." else "") + hr
    }

    /** After `submit`: where the entry went, by the server's state. */
    fun sent(state: String?): Pair<Tone, String> = when (val known = EntryState.of(state)) {
        EntryState.WITH_ENGINEER -> Tone.WAITING to "with the engineer, who checks it first"
        EntryState.SUBMITTED, EntryState.VERIFIED -> Tone.WAITING to "waiting for approval"
        EntryState.APPROVED -> Tone.GOOD to "approved"
        EntryState.UNKNOWN -> Tone.CARE to "sent; the answer has a state this app does not know"
        else -> known.tone to known.word.lowercase()
    }

    // ---- The team.

    /**
     * What the person may do with one worker, from the server's `can` fields only, and the line that says why not.
     * [me] is the person's own Employee ID: their own attendance is never marked here.
     */
    fun workerAction(worker: TeamWorker, me: String?): Pair<WorkerAction?, String?> {
        val state = EntryState.of(worker.state)
        return when {
            me != null && worker.employee == me -> null to "This is you. Use your own check-in."
            state == EntryState.UNKNOWN -> null to "The answer has a state this app does not know."
            state == EntryState.REJECTED || state == EntryState.RETURNED -> (if (worker.entry != null) WorkerAction.OPEN else null) to "Rejected: final. The day is not counted. The project manager reviews it."
            state == EntryState.CANCELLED -> (if (worker.entry != null) WorkerAction.OPEN else null) to ApprovedDays.teamLine(worker.halfDay)
            state == EntryState.NOT_RECORDED -> if (worker.canCapture) WorkerAction.MARK to OTHER_TEAM_ROW.takeIf { worker.otherTeam } else null to "Not on your team: another supervisor marks this worker."
            worker.entry != null && worker.canEdit -> WorkerAction.CHANGE to null
            worker.entry != null -> WorkerAction.OPEN to null
            else -> null to "Recorded by another supervisor."
        }
    }

    /**
     * [workerAction] under P155, at every site (T29): past the sync limit ([stopped]) nobody is marked and the row
     * opens at most the entry (T26); a worker who may not be marked present ([presentBlocked]) can still be opened for
     * Absent, and the row says why (T24, T25).
     */
    fun markAction(worker: TeamWorker, me: String?, face: WorkerFace?, stopped: Boolean, marks: Boolean = true): Pair<WorkerAction?, String?> {
        val (action, why) = workerAction(worker, me)
        if (action != WorkerAction.MARK && action != WorkerAction.CHANGE) return action to why
        if (!marks) return (if (worker.entry != null) WorkerAction.OPEN else null) to PM_WORDS
        if (stopped) return (if (worker.entry != null) WorkerAction.OPEN else null) to "Nobody can be marked until this phone is online again."
        return action to (presentBlocked(face) ?: why)
    }

    /** Why this worker cannot be marked PRESENT (P155: by face; [face] null: no face check on this phone), or null. */
    fun presentBlocked(face: WorkerFace?): String? = FacePicks.notMarkable(face)

    /**
     * T31: the worker of a new hand mark (`picked` or `by_hand`) in a `save_capture` as it was sent ([payload] its
     * arguments), or null: by face, absent, or a correction of an entry (`name`), which never counts again.
     */
    fun handMarkedEmployee(payload: Map<String, String?>): String? {
        val json = payload["payload"] ?: return null
        fun field(name: String) = Regex("\"" + name + "\":\"([^\"]*)\"").find(json)?.groupValues?.get(1)
        if (field("chosen_by") !in setOf(FaceMark.PICKED, FaceMark.BY_HAND) || "\"name\":" in json) return null
        return field("employee")
    }

    /**
     * M1, 5.9 (ead47fb, API.md `face_reregistration_request`): offered only where the team row and the site say the
     * server takes it: the worker's own supervisor or the engineer who leads the team (the row's `supervisor` is the
     * person), the engineer at the site (`sites[].verifier`: `team` lists that engineer's assigned supervisors'
     * workers), or another team of the worker's department at the site (`other_team` with the worker's department in
     * the person's `departments[]`; the server flags it for the project manager). Fail-closed: nobody known, a row
     * without a supervisor or department, a project manager, or no site: no.
     */
    fun mayAskReregistration(worker: TeamWorker, user: String?, site: TeamSite?): Boolean {
        // S3 (3da0443): the server's own flag on the row decides; the rule below only for a row without it.
        worker.mayAskReregistration?.let { return it }
        val me = user?.trim()?.takeIf { it.isNotEmpty() } ?: return false
        if (site == null || site.approver) return false
        // Another team's row names that team's supervisor: it is asked only as the department case, never as "own".
        val own = !worker.otherTeam && worker.supervisor?.trim()?.equals(me, ignoreCase = true) == true
        val sameDepartment = worker.otherTeam && worker.department?.let { it in site.departments } == true
        // Without the server's flag the engineer case cannot be told from the row (fail-closed: no button).
        return own || sameDepartment
    }

    /** P159: another team's worker of one's department: marked by face as usual, and the mark waits for the PM. */
    const val OTHER_TEAM = "Marked from another team: waits for the PM."

    /** O28 (S1, S2): what a place too old for `location_max_age_minutes` says, here and for `location_old`. */
    const val PLACE_TOO_OLD = "The place is too old. Read the place again."

    /** O38 (P174): the place line on an approved day of work from home. */
    const val WORK_FROM_HOME_TODAY = "Work from home today (approved)."

    /** O40 (P174): the selfie line on an approved day of work from home. */
    const val WORK_FROM_HOME_SELFIE = "Work from home: a selfie with your own face check is needed."

    /**
     * O28: a place read more than [maxMinutes] before [now] (both on the phone's clock), or in the future, is too old
     * for a capture: it is read again before anything is sent. No place at all is not "old".
     */
    fun placeTooOld(place: PlaceRead?, now: LocalDateTime, maxMinutes: Int): Boolean =
        place is PlaceRead.Fix && (place.at.isBefore(now.minusMinutes(maxMinutes.toLong())) || place.at.isAfter(now.plusMinutes(1)))

    /** O24: what a site that is not a Poor GPS site says without a location. */
    fun turnOnLocation(doing: Doing): String = "Turn on location to ${doing.words}."

    /**
     * O24, O39: what is said under a missing place where a location is needed. Location on but no fix yet ([NoPlace.NO_FIX]):
     * nothing more, the place line already says to go outside and the app keeps looking; "Turn on location" only when
     * something is to be switched on (b101: it was said with location on, indoors).
     */
    fun locationNeeded(why: NoPlace, doing: Doing): String? = if (why == NoPlace.NO_FIX) null else turnOnLocation(doing)

    /**
     * O25: a Poor GPS check-in without a location: either flag is enough (API.md: the face check wherever no location
     * is allowed), so one flag the server leaves out never drops the face check (second review of 04187cb).
     */
    private fun poorGpsWithout(site: CheckInSite, noLocation: Boolean) = noLocation && (site.withoutLocation || site.noLocationFaceRequired)

    /** O25: a check-in takes a selfie: the site's settings, the server's ask, or no location at a Poor GPS site. */
    fun needsSelfie(site: CheckInSite, noLocation: Boolean, asked: Boolean): Boolean =
        site.selfPhotoRequired || site.ownFaceRequired || site.workFromHomeToday || asked || poorGpsWithout(site, noLocation)

    /** O25, O40: the selfie is checked against one's own registered face with the live check. */
    fun ownFaceCheck(site: CheckInSite, noLocation: Boolean): Boolean = site.ownFaceRequired || site.workFromHomeToday || poorGpsWithout(site, noLocation)


    /** The same worker before the mark (second review). */
    const val OTHER_TEAM_ROW = "Another team's worker: a mark waits for the PM."

    /** The people whose faces the person may register: each worker once, never the person themselves (rule 5). */
    fun facePeople(workers: List<TeamWorker>, me: String?): List<TeamWorker> = workers.filter { it.employee != me }.distinctBy { it.employee }

    /** Faces of the team under More: the workers of the sites where the person supervises or checks, or of every site
     *  for HR and the admin ([everywhere]); never the person themselves. */
    fun facePeople(facts: TeamFacts, everywhere: Boolean): List<TeamWorker> =
        facePeople(facts.sites.orEmpty().filter { everywhere || it.supervisor || it.verifier }.mapNotNull { facts.teams[it.name] }.flatMap { it.workers }, facts.employee)

    /** A draft of mine that can be sent now. A rejected (or older returned) entry is never sent again (P155). */
    fun sendable(sheet: TeamSheet): List<TeamWorker> = sheet.workers.filter { it.entry != null && it.canEdit && EntryState.of(it.state) == EntryState.DRAFT }

    /** Marked: anything but "not recorded". Sent: what the server no longer counts as missing. */
    fun counts(sheet: TeamSheet): TeamCounts =
        TeamCounts(sheet.total, sheet.workers.count { EntryState.of(it.state) != EntryState.NOT_RECORDED }, (sheet.total - sheet.missing).coerceAtLeast(0), sendable(sheet).size)

    /** The workers whose name or Employee ID holds [text] (any case); all of them for an empty search. */
    fun find(workers: List<TeamWorker>, text: String): List<TeamWorker> =
        text.trim().let { q -> if (q.isEmpty()) workers else workers.filter { it.employeeName.contains(q, true) || it.employee.contains(q, true) } }

    /** The next worker still to mark, after [after] in the list's order (then from the top); null when none is left. */
    fun nextToMark(sheet: TeamSheet, after: String, me: String?): TeamWorker? {
        val open = sheet.workers.filter { it.employee != after && workerAction(it, me).first == WorkerAction.MARK }
        val at = sheet.workers.indexOfFirst { it.employee == after }
        return open.firstOrNull { sheet.workers.indexOf(it) > at } ?: open.firstOrNull()
    }

    /**
     * The first reason this mark cannot be sent, or null when it may be. Only what the call itself needs: the server
     * checks everything again. [place] null: still being read.
     */
    fun markProblem(form: MarkForm, worker: TeamWorker, site: TeamSite, place: PlaceRead?, hasPhoto: Boolean, presentOffered: Boolean = true): String? {
        // Where Present is not offered (no face check yet, not registered), the screen asks only for what it shows.
        val present = form.present ?: return if (presentOffered) "Choose Present or Absent." else "Only Absent can be chosen now."
        return when {
            form.remarks.trim().length > MAX_REMARKS -> "The text is too long: at most $MAX_REMARKS characters."
            !present && form.remarks.isBlank() -> "Add the reason for the absence."
            present && worker.machineRequired && form.operating == null -> "Choose Operating with a machine, or Standby."
            present && worker.machineRequired && form.operating == true && site.assets.none { it.name == form.asset } -> "Choose the machine this worker operates."
            // By face at every site (P155; MD, 1 Dec): a present worker needs the photo the face check accepted, a change too.
            present && !hasPhoto -> "Take the worker's photo."
            place == null -> "The place is still being read."
            place is PlaceRead.Missing -> "${place.why.line} A worker cannot be marked without a place: read it again."
            else -> null
        }
    }
}
