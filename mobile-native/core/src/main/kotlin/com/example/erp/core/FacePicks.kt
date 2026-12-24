package com.example.erp.core

import java.util.Locale

/*
 * Face attendance: a name picked by the supervisor, and one's own check-in (the face SOP of 30 November 2026, step 8;
 * the MD's path table of 1 December 2026, session log entry 449). Plain rules, free of Android: the app's face rules
 * (`Rules.kt`) find whom the phone recognised and the score against the picked person; this page decides what then
 * happens. The scores, the floor (0.30) and the counts come in as numbers; the pick limit, the watch percent and the
 * time limits are the server's face settings (`AppSettings`, B23, B53, B54, B55, B57).
 *
 * "Recognised" means the app's rules said so: at or above the match line (0.45) and clear of the next person or
 * stranger by the margin. "Not sure: A or B" is not recognised. The score is the AuraFace cosine of the live capture
 * against the picked person's registered face; null when that person is not registered, or their record is mixed or
 * old. The sentence for the supervisor never names anyone: least of all the person the phone recognised instead.
 *
 * Team marking is always by face (P155, the owner, #225, 1 December 2026). An unregistered worker is never marked present;
 * a worker whose first registration the project manager has not approved yet (`awaiting_confirmation`, `kind: first`)
 * counts as unregistered. Absent stays as before: allowed, no photo, not a hand mark (MD, 1 Dec; reasons in Release 2). Marking by hand, which
 * includes picking a name, opens only after `failed_checks_mark_by_hand` (default 5) failed face checks in ONE capture
 * session: one supervisor capturing one person, ended by a recognition or by moving to the next person ([Capture]).
 * A recognition clears only that session's run of failed checks: never the pick block nor the weekly counts. A hand
 * mark always waits for the project manager and carries the session's failed attempt IDs.
 *
 * Path table (one test per row in FacePicksTest, named by its number).
 *
 * Team marking
 * | #   | Situation                                                     | Result                                  | Counts as          |
 * |-----|---------------------------------------------------------------|-----------------------------------------|--------------------|
 * | K1  | recognised as the worker the supervisor opened or picked      | accepted (by face); ends the session's  | not a pick         |
 * |     |                                                               | run of failed checks only               |                    |
 * | K2  | not recognised, the session open, score at or above the line  | a hand mark: waits for the PM           | a pick and a       |
 * |     |                                                               |                                         | failed attempt     |
 * | K3  | as K2, from the floor to below the line                       | a hand mark: waits for the PM           | a pick and a       |
 * |     |                                                               |                                         | failed attempt     |
 * | K4  | the session open, score below the floor                       | not accepted; to the PM                 | a pick; NOT a      |
 * |     |                                                               |                                         | failed attempt     |
 * | K5  | the phone recognised another registered worker                | not accepted; to the PM and HR          | a pick only when   |
 * |     |                                                               |                                         | the session is open|
 * | K6  | "Not sure: A or B", the supervisor picks A                    | K2 to K4 against A                      |                    |
 * | K7  | the session open and the worker at the pick limit since       | a hand mark with a photo, waits for the | nothing            |
 * |     | registration (default 5), the face resembling them            | PM; picking stays blocked until         |                    |
 * |     |                                                               | re-registered                           |                    |
 * | K8  | the worker is not registered (or the record is mixed or old)  | never marked present, by face or by hand| nothing            |
 * | K9  | not live, no face, a changed face or a failed session         | take again; not a failed check          | nothing            |
 * | K10 | a re-registration is approved                                 | the worker's picks start at 0           |                    |
 * |     |                                                               | (`picksSince`)                          |                    |
 * | K11 | a supervisor's hand marks pass `hand_mark_review_percent` of  | the server's review; the phone counts   |                    |
 * |     | a week's marks                                                | nothing (the older watch is gone)       |                    |
 * | K13 | not recognised before the session has `failed_checks_mark_by_ | a failed check: take again; no pick and | a failed check of  |
 * |     | hand` failed checks (this one included)                       | no hand marking yet                     | the session        |
 * | K14 | the hourly limit of face checks (the server's `limit_reached`)| only waits: never a failed check, never | nothing            |
 * |     |                                                               | opens hand marking                      |                    |
 * | K15 | `hand_marks_before_reregistration` (default 3) hand marks of  | the face must be registered again       |                    |
 * |     | one worker in a rolling 7 days                                | (`reregistrationDue`)                   |                    |
 * | K17 | the person is a project manager at any site, whatever else    | not offered My team at all (`Access`    | nothing            |
 * |     | they are (#218 c27242c1, G1)                                  | R12); the server refuses `not_allowed`  |                    |
 * | K16 | the worker's first registration waits for the PM's approval   | never marked present: "Not approved yet:| nothing            |
 * |     |                                                               | waiting for the project manager."       |                    |
 *
 * One's own check-in (the signed-in person is the "pick"; the same bands; never a pick; no session)
 * | #   | Situation                                                     | Result                                                       |
 * |-----|---------------------------------------------------------------|--------------------------------------------------------------|
 * | M1  | recognised as oneself                                         | sent with the photo                                          |
 * | M2  | not recognised, score against oneself at or above the floor   | sent, counted as a failed attempt                            |
 * | M3  | score below the floor                                         | not sent as oneself; to the PM                               |
 * | M4  | recognised as another registered person                       | not sent; to the PM and HR; the other name never shown       |
 * | M5  | oneself not registered on this phone                          | live check only, the photo sent; the server checks it        |
 * | M6  | not live                                                      | not sent; take again                                         |
 *
 * The sync limit (`synced`; every site)
 * | #   | Situation                                                     | Result                                                       |
 * |-----|---------------------------------------------------------------|--------------------------------------------------------------|
 * | T1  | synced within `days_without_sync_stop` (default 2)            | team marking as usual                                        |
 * | T2  | no sync for that long, or never synced                        | the phone marks NOBODY, by face or by hand                   |
 * | T3  | a sync time after now (a broken or changed clock)             | not synced: marks nobody. Both times are true times: the      |
 * |     |                                                               | server's time of the last complete `face_sync` and the proven |
 * |     |                                                               | now (`PhoneFaces.syncFresh`), never the phone's clock; with    |
 * |     |                                                               | signal the server decides (nothing is stopped online)          |
 *
 * Wiping the face data is the server's word (`phone_state.wipe`); past `wipe_after_days` without an answer the phone
 * only hides and locks it (FacePhone P4).
 */

/** What becomes of one capture. [HAND_MARK] and [BLOCKED_BY_HAND] are hand marks: accepted, and they wait for the PM. */
enum class FaceOutcome {
    ACCEPTED, ACCEPTED_FAILED_ATTEMPT, HAND_MARK, FAILED_CHECK, TO_PM, TO_PM_AND_HR, BLOCKED_BY_HAND, NOT_REGISTERED, TAKE_AGAIN,
}

/**
 * One decision: the outcome, whether it counts as a pick, as a failed attempt (the re-registration rule, B8) and as a
 * failed check of the capture session ([failedCheck], P155), and the sentence on the screen.
 */
class FaceDecision(val outcome: FaceOutcome, val pick: Boolean, val failedAttempt: Boolean, val words: String, val failedCheck: Boolean = false) {
    /** A hand mark (a pick included): it always waits for the project manager. */
    val handMark: Boolean get() = outcome == FaceOutcome.HAND_MARK || outcome == FaceOutcome.BLOCKED_BY_HAND
}

/** A worker's face on this phone (K8, K16). */
enum class WorkerFace { REGISTERED, NOT_REGISTERED, WAITING_FOR_PM }

/**
 * One capture session (P155; owner, #225, 1 Dec 11:28 and 11:36): one supervisor capturing one person, [person] (null
 * while "Mark by face" finds out who), ended by a recognition or by moving to the next person. [failedAttempts]: the
 * session's failed face checks, each counted once by its attempt ID; a hand mark carries them to the server.
 */
data class Capture(val person: String? = null, val failedAttempts: List<String> = emptyList()) {
    fun failed(attemptId: String): Capture = if (attemptId in failedAttempts) this else copy(failedAttempts = failedAttempts + attemptId)

    /** A recognition ends only this session's run of failed checks: never the pick block nor the weekly counts. */
    fun recognised(): Capture = Capture(person)

    /** The session for [next]: this one for the same person, a new one for the next person. */
    fun next(next: String?): Capture = if (next == person) this else Capture(next)

    /** K13: hand marking (and picking a name) opens only after [after] failed checks. Nothing else opens it (K14). */
    fun handMarkOpen(after: Int): Boolean = failedAttempts.size >= after
}

object FacePicks {
    private const val DAY = 86_400_000L
    /** The default of the server's `face_count_window_days` (P310). */
    const val WATCH_DAYS = 7

    /** One spelling of a name for every comparison, as the app's face rules (`Rules.key`) have it. */
    private fun key(name: String) = name.trim().split(' ', '\t', '\n').filter { it.isNotEmpty() }.joinToString(" ").lowercase(Locale.ROOT)

    /**
     * One capture. [live]: the capture was live and valid. [recognised]: whom the phone recognised (match line and
     * margin), or null. [picked]: the opened or picked worker, or the signed-in person's own label when [own]. [score]:
     * against the picked person, null when they are not registered or their record is mixed or old. [picks]: that
     * person's picks since registration ([picksSince]). [failedChecks]: the session's failed checks, this capture
     * included when it is one (`Capture.failed`), and [after] the setting `failed_checks_mark_by_hand`; both unused for
     * [own]. The match line is not needed here: it decided [recognised].
     */
    fun decide(live: Boolean, recognised: String?, picked: String, own: Boolean, score: Double?, picks: Int, limit: Int, floor: Double, failedChecks: Int, after: Int): FaceDecision {
        val open = !own && failedChecks >= after
        fun d(outcome: FaceOutcome, words: String, pick: Boolean = false, attempt: Boolean = false, check: Boolean = false) = FaceDecision(outcome, pick, attempt, words, check)
        return when {
            !live -> d(FaceOutcome.TAKE_AGAIN, "No good live face was seen. Take it again.")
            recognised != null && key(recognised) == key(picked) ->
                d(FaceOutcome.ACCEPTED, if (own) "Recognised. Sent with the photo." else "Recognised. Accepted.")
            recognised != null -> d(FaceOutcome.TO_PM_AND_HR,
                (if (own) "Not sent" else "Not accepted") + ": the phone recognised someone else. Tell your project manager and HR.", pick = open)
            score == null -> d(FaceOutcome.NOT_REGISTERED,
                if (own) "Your face is not registered on this phone. The photo is sent and the company system checks it." else NOT_REGISTERED_WORDS)
            !own && !open -> d(FaceOutcome.FAILED_CHECK,
                "Not recognised. Take it again. Marking by hand opens after $after failed checks of this person ($failedChecks so far).", check = true)
            // Below the floor, or a broken score (NaN): the face is not theirs, so it is no failed attempt of theirs.
            // Before the pick limit (second review, 1 Dec): a blocked name must never let a face through that the
            // floor refuses.
            !(score >= floor) -> d(FaceOutcome.TO_PM,
                if (own) "Not sent as you: the photo does not resemble your registered face. Tell your project manager."
                else "Not accepted: the photo does not resemble this worker. Tell your project manager.", pick = !own, check = !own)
            !own && picks >= limit -> d(FaceOutcome.BLOCKED_BY_HAND,
                "Marked by hand: waiting for the project manager. Picking this worker's name stays blocked ($picks picks since the last registration) until the face is registered again.", check = true)
            own -> d(FaceOutcome.ACCEPTED_FAILED_ATTEMPT, "Sent. It counts as a failed attempt.", attempt = true)
            else -> d(FaceOutcome.HAND_MARK, "Marked by hand: waiting for the project manager. The photo goes with it.", pick = true, attempt = true, check = true)
        }
    }

    /** Walk R6: plain words, no action that does not exist (HR registers faces, P159). */
    const val NOT_REGISTERED_WORDS = "Face not registered yet: cannot be marked present. HR registers it."
    const val WAITING_FOR_PM_WORDS = "Not approved yet: waiting for the project manager."

    /** K16: a worker's face as the server's `face_people` gives it (`face_state`): `waiting` is not registered yet. */
    fun workerFace(faceState: String?): WorkerFace = when (faceState?.trim()) {
        "registered" -> WorkerFace.REGISTERED
        "waiting" -> WorkerFace.WAITING_FOR_PM
        else -> WorkerFace.NOT_REGISTERED
    }

    /** Why a worker with this face cannot be marked (K8, K16), or null when they can. [face] null: no face check here. */
    fun notMarkable(face: WorkerFace?): String? = when (face) {
        null -> "Face marking needs the face files on this phone. Open More, then This phone, to download them."
        WorkerFace.NOT_REGISTERED -> NOT_REGISTERED_WORDS
        WorkerFace.WAITING_FOR_PM -> WAITING_FOR_PM_WORDS
        WorkerFace.REGISTERED -> null
    }

    /** A worker's picks since their registration [registeredAt] (K10: re-registration starts them at 0), whatever the
     *  phone's clock says now: a clock set back never makes picks disappear (second review, 1 Dec). The server
     *  decides whether picking is blocked (`pick_blocked`). */
    @Suppress("UNUSED_PARAMETER") // [now] is kept so a caller cannot mistake the count for one that depends on it
    fun picksSince(pickTimes: List<Long>, registeredAt: Long, now: Long): Int = pickTimes.count { it >= registeredAt }

    /** The times within a rolling [days] of [now]; a time after [now] (the clock set back) counts as recent. */
    private fun recent(times: List<Long>, now: Long, days: Int): Int = times.count { now - it < days * DAY }

    /** K15: one worker's [handMarks] in a rolling [days] (`face_count_window_days`, P310) reached `hand_marks_before_reregistration`. */
    fun reregistrationDue(handMarks: List<Long>, now: Long, limit: Int, days: Int = WATCH_DAYS): Boolean = recent(handMarks, now, days) >= limit

    /** T1-T3: the phone may mark, by its last complete sync (true times in milliseconds, as [now]; null: never). */
    fun synced(lastSync: Long?, now: Long, days: Int): Boolean = lastSync != null && lastSync <= now && now - lastSync < days * DAY

    /** What My team says while [syncState] is not OK, and what to do. */
    fun stopWords(syncLimitDays: Int): String =
        "This phone has not been online for ${if (syncLimitDays == 1) "1 day" else "$syncLimitDays days"}, so nobody can be marked, by face or by hand. Go where there is signal and open the app."
}
