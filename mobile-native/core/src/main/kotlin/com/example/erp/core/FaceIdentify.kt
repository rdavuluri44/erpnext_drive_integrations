package com.example.erp.core

/*
 * Team marking by face is the server's word (P155; API.md "A capture session", `face_identify`). At a site with face
 * attendance every live capture goes to `face_identify` with the phone's own `attempt_id` (one per capture): a server
 * `match` is the mark by face (`chosen_by: matched` with that `attempt_id`); a check that recognises nobody is kept by
 * the server as a failed check of the capture session, so its ID may go in `session_attempts`. A pick goes to
 * `face_identify` with `employee` and the session's failed checks. Plain rules, free of Android: the app sends the call
 * and hands the answer to [TeamCapture].
 *
 * Path table (one test per row in FaceIdentifyTest, named by its number).
 *
 * | #   | Way in                                                    | Result                                                    |
 * |-----|-----------------------------------------------------------|-----------------------------------------------------------|
 * | I1  | a capture: the server's `match` of the worker opened, or  | by face: `matched` with this capture's `attempt_id`; the  |
 * |     | (marking by face) of anyone the person records            | session's run of failed checks ends                       |
 * | I2  | the server matched another worker than the one opened     | not accepted; to the PM and HR; not a failed check        |
 * | I3  | the server recognised nobody (`uncertain`, `none`)        | a failed check of the session, counted once by its ID     |
 * | I4  | the failed check that reaches `failed_checks_mark_by_hand`| opens hand marking with its own photo: the worker opened  |
 * |     |                                                           | by the phone's bands (`by_hand`), or the names to pick    |
 * | I5  | a pick the server accepts                                 | a hand mark: `picked`, with the session's failed checks   |
 * | I6  | a pick the server refuses: `pick_blocked`                 | a hand mark with the photo: `by_hand`, never `picked`     |
 * | I7  | a pick the server does not accept (`no_match`, `other_    | not accepted; to the PM (and HR for another worker)       |
 * |     | worker`)                                                  |                                                           |
 * | I8  | any refusal (`limit_reached`, `mark_by_hand_not_open`, …) | its sentence; nothing counted, nothing opened             |
 * | I9  | no connection, or an answer that cannot be read           | nothing counted; take it again when there is signal       |
 * | I10 | the server path is not wired here (no `face_identify`)    | "Face marking is not set up on this phone yet. Ask         |
 * |     |                                                           | your admin." Nothing is marked present by face            |
 * | I11 | `session_attempts`                                        | the last 50 IDs, as the server takes at most 50           |
 */

/** The server's answer to `face_identify`, as far as team marking needs it. */
sealed interface Identified {
    /** `decision: match`: the server recognised [employee]. */
    data class Match(val employee: String) : Identified

    /** `uncertain` or `none`: nobody the person records. */
    data object NoMatch : Identified

    /** The answer to a pick (`pick`): [accepted] for `match` and `resembles`; [otherWorker] for `other_worker`. */
    data class Pick(val accepted: Boolean, val otherWorker: Boolean) : Identified

    /** A refusal with the server's [code] and sentence. */
    data class Refused(val code: String?, val sentence: String) : Identified

    /** No answer, or one that cannot be read. */
    data object NoConnection : Identified
}

/** One capture's step: what it means, the session after it, and how a present worker was chosen when accepted. */
class CaptureStep(val decision: FaceDecision, val session: Capture, val mark: FaceMark? = null)

object FaceIdentify {
    const val METHOD = "erpnext_drive_integrations.custom_hr.api.face_identify"

    /** The server takes at most this many `session_attempts` (I11). */
    const val MOST_ATTEMPTS = 50

    const val NOT_CONNECTED = "Face marking is not set up on this phone yet. Ask your admin."

    /** `face_identify`'s arguments: plain form fields; the list as JSON. */
    fun args(site: String, photo: String, attemptId: String, employee: String? = null, sessionAttempts: List<String> = emptyList()): Map<String, String?> = mapOf(
        "site" to site, "photo" to photo, "attempt_id" to attemptId, "employee" to employee,
        "session_attempts" to sessionAttempts.takeLast(MOST_ATTEMPTS).takeIf { employee != null && it.isNotEmpty() }?.let { list ->
            list.joinToString(",", "[", "]") { "\"" + it + "\"" }
        },
    ).filterValues { it != null }

    /** The answer, read. A pick's `pick` object comes as JSON text; it is read with plain string steps (no JSON here). */
    fun read(reply: Reply, picked: Boolean): Identified {
        // Refused as not safe: nothing was sent, and it is never "no signal".
        if (reply is Reply.Unsafe) return Identified.Refused(null, reply.sentence)
        if (reply !is Reply.Answer) return Identified.NoConnection
        if (reply.status >= 500) return Identified.Refused(reply.fields["code"], "The company system has a problem right now. Nothing was counted. Try again in a few minutes.")
        if (reply.status !in 200..299) return Identified.Refused(reply.fields["code"], readable(reply.message) ?: "The company system did not accept this face check.")
        if (picked) {
            val pick = reply.fields["pick"] ?: return Identified.NoConnection
            fun flag(name: String) = Regex("\"$name\"\\s*:\\s*true").containsMatchIn(pick)
            val outcome = Regex("\"outcome\"\\s*:\\s*\"(\\w+)\"").find(pick)?.groupValues?.get(1)
            return Identified.Pick(flag("accepted"), outcome == "other_worker")
        }
        return when (reply.fields["decision"]) {
            "match" -> reply.fields["employee"]?.takeIf { it.isNotBlank() }?.let { Identified.Match(it) } ?: Identified.NoConnection
            "uncertain", "none" -> Identified.NoMatch
            else -> Identified.NoConnection
        }
    }
}

object TeamCapture {
    private fun d(outcome: FaceOutcome, words: String, pick: Boolean = false, check: Boolean = false) = FaceDecision(outcome, pick, outcome == FaceOutcome.HAND_MARK, words, check)

    /** I8, I9: nothing counted. */
    private fun nothing(session: Capture, answer: Identified): CaptureStep? = when (answer) {
        is Identified.Refused -> CaptureStep(d(FaceOutcome.TAKE_AGAIN, Attendance.refusal(answer.code, answer.sentence).sentence), session)
        Identified.NoConnection -> CaptureStep(d(FaceOutcome.TAKE_AGAIN, "No connection: nothing was checked or counted. Take it again when there is signal."), session)
        else -> null
    }

    /**
     * One capture checked by the server (I1-I4). [who]: the worker opened; null while marking by face finds out who.
     * [bands]: the phone's own bands against [who] for a hand mark (`FacePicks.decide` with the session's failed
     * checks), used only once the session is open.
     */
    fun capture(session: Capture, attempt: String, who: String?, answer: Identified, after: Int, bands: (failedChecks: Int) -> FaceDecision): CaptureStep {
        nothing(session, answer)?.let { return it }
        return when (answer) {
            is Identified.Match ->
                if (who == null || answer.employee == who) CaptureStep(d(FaceOutcome.ACCEPTED, "Recognised. Accepted."), session.recognised(), FaceMark(FaceMark.MATCHED, attemptId = attempt))
                else CaptureStep(d(FaceOutcome.TO_PM_AND_HR, "Not accepted: the company system recognised someone else. Tell your project manager and HR."), session)
            else -> {
                val withThis = session.failed(attempt)
                val n = withThis.failedAttempts.size
                when {
                    !withThis.handMarkOpen(after) -> CaptureStep(d(FaceOutcome.FAILED_CHECK,
                        "Not recognised. Take it again. Marking by hand opens after $after failed checks of this person ($n so far).", check = true), withThis)
                    // I4, marking by face: the names to pick come next, with this capture's photo.
                    who == null -> CaptureStep(d(FaceOutcome.FAILED_CHECK, "Not recognised. Pick the worker's name.", check = true), withThis)
                    else -> {
                        val band = bands(n)
                        CaptureStep(band, withThis, if (band.handMark) handMark(FaceMark.BY_HAND, withThis) else null)
                    }
                }
            }
        }
    }

    /** A pick after the session opened, checked by the server (I5-I8). */
    fun pick(session: Capture, answer: Identified): CaptureStep {
        if (answer is Identified.Refused && answer.code == "pick_blocked")
            return CaptureStep(d(FaceOutcome.BLOCKED_BY_HAND, "Marked by hand: waiting for the project manager. Picking this worker's name is blocked until the face is registered again."),
                session, handMark(FaceMark.BY_HAND, session))
        nothing(session, answer)?.let { return it }
        return when {
            answer is Identified.Pick && answer.accepted ->
                CaptureStep(d(FaceOutcome.HAND_MARK, "Marked by hand: waiting for the project manager. The photo goes with it.", pick = true), session, handMark(FaceMark.PICKED, session))
            answer is Identified.Pick && answer.otherWorker ->
                CaptureStep(d(FaceOutcome.TO_PM_AND_HR, "Not accepted: the photo is of another worker. Tell your project manager and HR.", pick = true), session)
            else -> CaptureStep(d(FaceOutcome.TO_PM, "Not accepted: the photo does not resemble this worker. Tell your project manager.", pick = true), session)
        }
    }

    private fun handMark(by: String, session: Capture) = FaceMark(by, sessionAttempts = session.failedAttempts.takeLast(FaceIdentify.MOST_ATTEMPTS))
}
