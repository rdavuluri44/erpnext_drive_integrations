package com.example.erp.core

import java.net.URI
import java.net.URISyntaxException
import java.net.URLDecoder
import java.time.Instant
import java.time.format.DateTimeParseException
import java.util.Base64

/*
 * The phone's own sign-up (P82, the owner's contract of 2 Dec 2026: `custom_hr/API.md` "Phone sign-up" at 06100d2,
 * `phone_app.mobile_signup`). The person asks in the app ("Request access"), shows the check code to their project
 * manager, an admin approves, and the app's first `status` answer after that carries the invitation once. The app
 * then makes its key through the sign-in service's enrolment flow (`AuthFlow`). These are the rules, free of Android:
 * the install ID, what is sent, how every answer is read, the states and refusals in plain words, how often to ask,
 * and reading the invitation link.
 *
 * Path table (one test per row in SignupTest; the app's side, through the real connection, in SignUpTest):
 *
 * | #    | Way in                                                    | What happens                                                    |
 * |------|-----------------------------------------------------------|-----------------------------------------------------------------|
 * | SU1  | the install ID                                            | 32 random bytes as 43 base64url letters; only 32-128 of         |
 * |      |                                                           | A-Z a-z 0-9 _ - is one                                          |
 * | SU2  | the form: mail, mobile (10-15 digits; + space - ( ) ok),   | each field checked as the server checks it; a problem is said   |
 * |      | first name (N20, the owner 6 Dec: an English letter, a-z or A-Z,|                                                                 |
 * |      | first, then letters, spaces and . ' -, up to 60; as sent: | beside its field and nothing is sent                            |
 * |      | trimmed, each run of spaces made one),                    |                                                                 |
 * |      | optional surname, the photo                               |                                                                 |
 * | SU3  | the photo                                                 | a jpeg data URL under 3 MB, at least 100 px a side, else "take  |
 * |      |                                                           | it again"                                                       |
 * | SU4  | `request`'s fields                                        | exactly API.md's: email, mobile, first_name, surname, photo,    |
 * |      |                                                           | install_id, confirmation_version, request_id                    |
 * | SU5  | `request` answered `{signup_id, check_code, state,        | kept: the ID (48), the code (6 digits), the state, the end      |
 * |      | expires_at}` (also `repeated: true`)                      | (UTC); anything else in them: unreadable, nothing kept          |
 * | SU6  | `request` without an answer (lost or no connection)       | the same request ID and content for Try again                   |
 * | SU7  | every refusal code of `request` and `status`              | its own sentence; `request_id_mismatch` spends the ID;          |
 * |      |                                                           | `not_found` forgets the request; `rate_limited` asks slower     |
 * | SU8  | `status`'s fields                                         | signup_id and install_id                                        |
 * | SU9  | `status` answered for another sign-up ID                  | unreadable, nothing changed                                     |
 * | SU10 | each state                                                | its plain words; pending_identity shows the code                |
 * | SU11 | `approved` with `invitation_url`                          | the token taken from the link's fragment, never kept; the flow  |
 * |      |                                                           | is always the app's own (`erp-mobile-enrollment`)               |
 * | SU12 | an invitation link for another host, path, flow, with a   | refused: no token                                               |
 * |      | query, a token in the query, two tokens, a damaged token  |                                                                 |
 * | SU13 | `approved` without a link                                 | waiting: the next poll tries again ("ask the admin to approve   |
 * |      |                                                           | again" when it stays)                                           |
 * | SU14 | `approved` with a link that cannot be read                | the link is lost: "ask your admin to approve again"             |
 * | SU15 | when to ask again                                         | every 20 s while the screen is open; 60 s after no connection   |
 * |      |                                                           | or `rate_limited`; never after enrolled, refused, expired       |
 * | SU16 | the record kept on the phone                              | ID, code, state and end only (never the link); a damaged one is |
 * |      |                                                           | none                                                            |
 * | SU17 | a `status` answer lost (no connection, a gateway's 5xx)   | asked again after [Signup.POLL_SLOW_MS], well inside the 10     |
 * |      |                                                           | minutes in which the server hands a lost link to this install   |
 * |      |                                                           | once more (the owner's P1, 4b916c8); after that the admin approves    |
 * |      |                                                           | again                                                           |
 * | SU18 | a new start (a link opened again, a second approval) while| the key stays: the service may hold it. It is deleted when the  |
 * |      | the phone holds a key nobody confirmed (P395)             | service asks for a new one, names other keys at the sign-in, or |
 * |      |                                                           | refuses it; the person's own "Request access", "I had the app   |
 * |      |                                                           | before", "Ask again" and "Start again" delete it too            |
 * | SU19 | "Invalid invite" while the phone holds such a key (P395)  | `status` for an own request; the sign-in with that key is       |
 * |      |                                                           | offered by its account's name: the person's tap, then the       |
 * |      |                                                           | fingerprint, never by itself; not over another person's data    |
 *
 * The re-key (P172, round 8 "The re-key"): a person who had a key proves it is them with a live face check the server
 * issues and checks itself, then their project manager confirms, and the invitation comes as after an approval. Rows
 * RK1-RK24, one test each (core here in SignupTest and WelcomeTest, the app's side in SignUpTest):
 *
 * | #    | Case                                                      | What happens                                                    |
 * |------|-----------------------------------------------------------|-----------------------------------------------------------------|
 * | RK1  | the fingerprint confirmation cancelled                    | nothing sent; the form stays                                    |
 * | RK2  | `rekey_request`'s answer lost                             | the same request ID and content on Try again (counted once)     |
 * | RK3  | a person the server does not know, without a face or key  | the same `face_needed` answer; every face check ends            |
 * |      |                                                           | `face_not_matched` (the server's own design)                    |
 * | RK4  | `rekey_cue` lost or `rate_limited`                        | its sentence; no camera, nothing taken                          |
 * | RK5  | the cue runs out (its `expires_at`) before the photos go  | the camera closes, photos dropped; a new cue on Take the face   |
 * |      |                                                           | check                                                           |
 * | RK6  | the head turned the wrong way or not enough               | no turned photo is taken (`CueJudge`); the server's             |
 * |      |                                                           | `cue_not_followed` behind it                                    |
 * | RK7  | a second face, a swap, a jump after the turn              | `CueJudge` starts again; no automatic photo without a pass      |
 * | RK8  | `rekey_face`'s answer lost                                | the same photos with the same request ID while the cue is       |
 * |      |                                                           | valid; after it, dropped                                        |
 * | RK9  | `face_not_matched`                                        | its sentence; a new cue on Take the face check                  |
 * | RK10 | `not_live`, `no_clear_face`, `photo_invalid`,             | their sentences; a new cue                                      |
 * |      | `cue_not_followed`, `cue_expired`, `cue_invalid`          |                                                                 |
 * | RK11 | `rekey_tries_exceeded`                                    | the face check is not offered again on the phone's same date    |
 * | RK12 | the app closed while the camera was open                  | the photos were in memory only; `face_needed` kept; a new cue   |
 * | RK13 | the app closed after the photos were sent                 | on open, `status` says `face_matched` (or `face_needed`)        |
 * | RK14 | waiting for the confirmation (`face_matched`)             | `status` every 20 s while open (60 s after no connection);      |
 * |      |                                                           | `face_needed` asks once and then waits for the person           |
 * | RK15 | the project manager or the admin refused                  | "refused" in the re-key's own words                             |
 * | RK16 | the project manager does not decide in 24 hours           | nothing changes for the person; the words name HR as well       |
 * | RK17 | two phones re-key at once; the other one was confirmed    | this one's `status` says `expired`: closed, ask again           |
 * | RK18 | the invitation's answer lost                              | as SU17: the next `status` hands the same link once more        |
 * | RK19 | the invitation ran out (`expired`)                        | Ask again opens the re-key's form, not the full sign-up         |
 * | RK20 | the key making cancelled or refused                       | the sign-up's own paths, unchanged                              |
 * | RK21 | the face does not match twice                             | "Ask HR to register your face again in person." added           |
 * | RK22 | a cue of `blink`, an unknown one, a damaged nonce or end  | unreadable: no camera, nothing taken                            |
 * | RK23 | a re-key's `status` with a check code, or a sign-up's     | unreadable, nothing changed; a kept line of either with the     |
 * |      | without one                                               | other's states is no record                                     |
 * | RK24 | sign-out, another person, the key lost during a re-key    | the form, the cue and the photos go at once                     |
 * | RK25 | the camera's frame is good (cleanup 2.47: no button)      | the photo is taken by itself: with a step once per pass, never  |
 * |      |                                                           | while one is taken; without a step only when the frame turns    |
 * |      |                                                           | from not good to good, and not within 2 s of a failed photo     |
 * | RK26 | S10 (P217): `rekey_face` answers `approved` (the new phone| `approved` at once, [REKEY_READY]; the next `status` brings the |
 * |      | accepted at once)                                         | key's link as for any approval                                  |
 * | RK27 | S10: `rekey_face` answers `face_mismatch_review`          | `face_matched` (the request waits for `confirm_rekey`),         |
 * |      |                                                           | [REKEY_REVIEW]                                                  |
 */

/** `status`'s `state` (API.md), with what it means for the person. */
enum class SignupState(val wire: String, val words: String) {
    PENDING_IDENTITY("pending_identity", "Waiting for your project manager. Meet them with this phone and your ID, and show them this code."),
    IDENTITY_CONFIRMED("identity_confirmed", "Your project manager confirmed who you are. Now an admin approves."),
    /** A re-key waiting for its face check. */
    FACE_NEEDED("face_needed", "Prove it's you with the face check: look straight at the camera, then turn your head as asked."),
    /** RK16: a re-key whose face matched, waiting for the project manager (or, after 24 hours, the line manager or HR). */
    FACE_MATCHED("face_matched", "Your face matched. Your manager must confirm this. Then this phone makes your new key."),
    APPROVED("approved", "Approved. The app makes your sign-in key now."),
    ENROLLED("enrolled", "Your key is made. Sign in with your fingerprint."),
    REFUSED("refused", "Your request was refused after the identity check. Speak to your admin before you ask again."),
    EXPIRED("expired", "This request ran out: it was not decided in time, the key was not made in time, or another request of yours was approved. Ask again."),
    ;

    /** No answer of the server changes these any more: nothing is asked again. */
    val closed: Boolean get() = this == ENROLLED || this == REFUSED || this == EXPIRED

    companion object {
        fun of(wire: String?): SignupState? = entries.firstOrNull { it.wire == wire }
    }
}

/** What the person typed, and the photo as a data URL (in memory only). */
data class SignupForm(val email: String, val mobile: String, val firstName: String, val surname: String, val photo: String?) {
    override fun toString(): String = "SignupForm(…)" // never in a log: it is a person's details
}

/**
 * One sign-up as this phone keeps it: never the invitation link. [checkCode] null: a re-key (its answers carry no
 * check code, round 8).
 */
data class SignupRecord(val signupId: String, val checkCode: String?, val state: SignupState, val expiresAt: Instant) {
    val rekey: Boolean get() = checkCode == null

    /** SU16: one line for the phone's private file; "-" for a re-key's missing code. */
    fun kept(): String = "$signupId ${checkCode ?: NO_CODE} ${state.wire} $expiresAt"

    companion object {
        private const val NO_CODE = "-"

        /** SU16, RK23: a damaged line is no record. */
        fun parse(text: String?): SignupRecord? {
            val parts = text?.split(' ') ?: return null
            if (parts.size != 4) return null
            val state = SignupState.of(parts[2]) ?: return null
            val end = Signup.instant(parts[3]) ?: return null
            val code = parts[1].takeIf { it != NO_CODE }
            return if (Signup.signupIdOk(parts[0]) && Signup.fits(code, state)) SignupRecord(parts[0], code, state, end) else null
        }
    }
}

/** The re-key's reason (`rekey_request`'s `reason`), with the words the person picks. */
enum class RekeyReason(val wire: String, val words: String) {
    FINGERPRINT_ADDED("fingerprint_added", "A fingerprint was added to this phone"),
    NEW_PHONE("new_phone", "I have a new phone"),
    LOST_KEY("lost_key", "My key was erased or stopped working"),
    ;

    companion object {
        /** What the phone knows of a lost key. The owner (RK-S6, 6 Dec): erased after wrong fingerprints and removed after 7 unused days are both `lost_key`. */
        fun of(loss: KeyLoss?): RekeyReason? = when (loss) {
            KeyLoss.NEW_FINGERPRINT -> FINGERPRINT_ADDED
            KeyLoss.MISSES, KeyLoss.REMOVED, KeyLoss.SET_UP_AGAIN -> LOST_KEY
            null -> null
        }
    }
}

/** The re-key's form: what the person typed and the reason picked. In memory only. */
data class RekeyForm(val email: String, val mobile: String, val reason: RekeyReason?) {
    override fun toString(): String = "RekeyForm(…)" // never in a log: it is a person's details
}

/** `rekey_cue`'s answer: the nonce (in memory only, never shown or written), the turn asked, and its end. */
class RekeyCue(val nonce: String, val cue: Cue, val expiresAt: Instant) {
    override fun toString(): String = "RekeyCue(${cue.server})"
}

/** `rekey_cue` read: the cue, or why there is none ([failed]: a refusal, no answer, or one that cannot be read). */
data class RekeyCueAnswer(val cue: RekeyCue?, val failed: SignupAnswer?)

/** What the app does after a re-key's refusal, beyond its sentence (null: the face check may be taken again). */
enum class RekeyNext {
    /** `decided`: the face check already passed; ask `status`. */
    POLL,

    /** RK11: no face check again on the phone's same date. */
    TOMORROW,
}

/**
 * The camera's own shots (RK6, RK7, RK25): no photo is ever tapped. The re-key's straight photo, and every photo
 * without a step, by itself when the frame turns good; the turned one, and a check-in's after its step, once for each
 * of `CueJudge`'s passes (its `passedAt` token), so a pass that was refused is never taken twice and a new pass is a
 * new try. Used on the main thread only.
 */
class PairShot {
    private var shotFor: Long? = null

    // RK25: without a step, a shot waits for a frame that was not good first; after a failed photo also for the pause.
    private var armed = true
    private var restUntil = Long.MIN_VALUE

    /**
     * RK25: whether the camera takes a photo now. [ready]: the frame is good (and the step seen, where there is one);
     * [taking]: a photo is on its way; [step]: a step is judged, [passedAt] its pass; [nowMs]: the running time.
     */
    fun auto(ready: Boolean, taking: Boolean, step: Boolean, passedAt: Long?, nowMs: Long): Boolean {
        if (!ready) {
            armed = true
            return false
        }
        if (taking) return false
        if (step) return shoot(passedAt)
        if (!armed || nowMs < restUntil) return false
        armed = false
        return true
    }

    /** RK25: a photo failed: the next one comes with the next good frame after [RETRY_MS], never in a tight loop. */
    fun failed(nowMs: Long) {
        armed = true
        restUntil = nowMs + RETRY_MS
    }

    /** True once for each new pass [token]; false without a pass. */
    fun shoot(token: Long?): Boolean {
        if (token == null || token == shotFor) return false
        shotFor = token
        return true
    }

    /*
     * RK-S8 (the owner, 8 Dec): the server's turn, the app's too for the re-key. The nose's distance from the middle of the
     * eyes, along the line of the eyes, in eye distances, on the photo as the camera took it (never mirrored): positive
     * is the nose towards the picture's right, which is the person turning to their own left. The server's default
     * `rekey_turn_percent` 15: `turn_left` at least +0.15, `turn_right` at most -0.15, the straight photo within half
     * of it, 0.075. No app margin: a pair that misses is answered `cue_not_followed`, which costs no daily try, and a
     * margin would only make honest turns harder. Both photos are judged absolutely, as the server judges them.
     */
    companion object {
        /** RK25: the pause after a failed photo before the next is taken by itself. */
        const val RETRY_MS = 2_000L

        const val TURN = 0.15
        const val STRAIGHT = TURN / 2

        /**
         * The re-key's judge of the frames, on [measure]'s scale, as the photos are judged: it starts only within
         * [STRAIGHT] and passes only where [turned] holds (never measured from the start position).
         */
        fun judge(cue: Cue): CueJudge = CueJudge(cue, centre = 0.0, goal = TURN, absolute = STRAIGHT)

        /**
         * RK-S8: the turn of a face from three points of the photo as taken: the centres of the two eyes and the nose
         * tip. NaN when the eyes are not apart (then nothing is straight or turned).
         */
        fun measure(eyeX1: Double, eyeY1: Double, eyeX2: Double, eyeY2: Double, noseX: Double, noseY: Double): Double {
            // The eye line, pointing to the picture's right.
            val (ax, ay, bx, by) = if (eyeX1 <= eyeX2) listOf(eyeX1, eyeY1, eyeX2, eyeY2) else listOf(eyeX2, eyeY2, eyeX1, eyeY1)
            val dx = bx - ax
            val dy = by - ay
            val gap2 = dx * dx + dy * dy
            if (gap2 < 1e-12) return Double.NaN
            return ((noseX - (ax + bx) / 2) * dx + (noseY - (ay + by) / 2) * dy) / gap2
        }

        /** One face, straight on: within [STRAIGHT] (RK-S8). */
        fun straight(faces: Int, turn: Double): Boolean = faces == 1 && kotlin.math.abs(turn) < STRAIGHT

        /** The turned photo itself: one face, turned at least [TURN] to the side [cue] asks (RK-S8). */
        fun turned(cue: Cue, faces: Int, turn: Double): Boolean = faces == 1 && when (cue) {
            Cue.TURN_LEFT -> turn >= TURN
            Cue.TURN_RIGHT -> turn <= -TURN
            Cue.BLINK -> false
        }

        // S8d (approved 8 Dec).
        const val LOOK_STRAIGHT_FIRST = "Look straight at the camera first."

        // Approved 8 Dec (the re-key's own "step not seen", never "Check in again").
        const val NOT_SEEN = "The turn was not seen. Nothing was sent."

        /**
         * The re-key camera's words while the turn is not seen: [NOT_SEEN] first after a pass that failed ([missed]);
         * then [say] (the turn asked) once the judge has its straight start ([started]), else [LOOK_STRAIGHT_FIRST].
         * Never the check-in's "Check in again".
         */
        fun notSeen(say: String, missed: Boolean, started: Boolean): String =
            listOfNotNull(NOT_SEEN.takeIf { missed }, if (started) say else LOOK_STRAIGHT_FIRST).joinToString("\n")
    }
}

/** The invitation's token, taken from the link's fragment. Held in memory only and never written out. */
class Invitation(val token: String) {
    override fun toString(): String = "Invitation(…)"
}

/** What a `request` or `status` answer means. */
sealed interface SignupAnswer {
    /** [linkLost]: `approved` carried a link that could not be read (SU14); it is spent. */
    data class Got(val record: SignupRecord, val invitation: Invitation?, val repeated: Boolean = false, val linkLost: Boolean = false, val said: String? = null) : SignupAnswer

    /**
     * [newId]: the next try is a new request (SU7); [forget]: the sign-up is gone, ask again; [next]: the re-key's step;
     * [code]: the server's code of a re-key's refusal, for behaviour (never the sentence's words).
     */
    data class Refused(val sentence: String, val newId: Boolean = false, val forget: Boolean = false, val next: RekeyNext? = null, val code: String? = null) : SignupAnswer

    /** SU6: nothing came back; [sent] the request had left the phone whole, so it may have been taken. */
    data class Lost(val sent: Boolean) : SignupAnswer

    /** SU5, SU9: an answer that is not one. */
    data object Unreadable : SignupAnswer
}

object Signup {
    const val REQUEST = "erpnext_drive_integrations.phone_app.mobile_signup.request"
    const val STATUS = "erpnext_drive_integrations.phone_app.mobile_signup.status"
    const val REKEY_REQUEST = "erpnext_drive_integrations.phone_app.mobile_signup.rekey_request"
    const val REKEY_CUE = "erpnext_drive_integrations.phone_app.mobile_signup.rekey_cue"
    const val REKEY_FACE = "erpnext_drive_integrations.phone_app.mobile_signup.rekey_face"

    /** The sign-in service's enrolment flow (the contract's; the app never takes one from a link). */
    const val FLOW = "erp-mobile-enrollment"
    const val INVITE_PATH = "/erp-mobile-invite"

    /** The SOP's confirmation text (`docs/sop/onboarding-identity-and-biometrics.md`, draft 1 of 26 Nov 2026) and its version. */
    const val CONFIRMATION_VERSION = "1"
    const val CONFIRMATION = "I confirm that the only fingerprints and face enrolled on this phone are my own, that I removed any others " +
        "before this onboarding, and that I will not let anyone else add theirs. I understand that adding another fingerprint or " +
        "face makes the app delete my sign-in key, and that I then have to be onboarded again."

    /** SU15: within API.md's 15 to 60 seconds. SU17: the slow one stays far inside `link_refetch_minutes` (1 to 30, 10). */
    const val POLL_MS = 20_000L
    const val POLL_SLOW_MS = 60_000L

    /** The server's photo limits (`decode_photo`): the data URL at most 4,000,000 characters, the picture under 3 MB. */
    const val PHOTO_MAX_BYTES = 3_000_000
    const val PHOTO_MAX_TEXT = 4_000_000
    const val PHOTO_MIN_SIDE = 100
    private const val JPEG = "data:image/jpeg;base64,"

    private val encoder = Base64.getUrlEncoder().withoutPadding()

    private fun idChar(c: Char) = c in 'A'..'Z' || c in 'a'..'z' || c in '0'..'9' || c == '_' || c == '-'

    /** SU1: made once from 32 random bytes of the phone's secure source. */
    fun installId(random: ByteArray): String {
        require(random.size == 32) { "32 random bytes" }
        return encoder.encodeToString(random)
    }

    /** SU1. Plain steps, no regex (E20). */
    fun installIdOk(text: String?): Boolean = text != null && text.length in 32..128 && text.all(::idChar)

    internal fun signupIdOk(text: String?): Boolean = text != null && text.length == 48 && text.all(::idChar)

    internal fun codeOk(text: String?): Boolean = text != null && text.length == 6 && text.all { it in '0'..'9' }

    /**
     * RK23: a check code goes with the sign-up's states only, and no code with the re-key's only: the identity check's
     * two states never without one, the face check's two never with one.
     */
    internal fun fits(code: String?, state: SignupState): Boolean = when (state) {
        SignupState.PENDING_IDENTITY, SignupState.IDENTITY_CONFIRMED -> codeOk(code)
        SignupState.FACE_NEEDED, SignupState.FACE_MATCHED -> code == null
        else -> code == null || codeOk(code)
    }

    /** `2026-12-05T10:00:00Z`, the server's form; null for anything else. */
    internal fun instant(text: String?): Instant? = try {
        if (text == null || !text.endsWith("Z") || text.length > 30) null else Instant.parse(text)
    } catch (e: DateTimeParseException) {
        null
    }

    /** SU2: as `signup_rules.email`: 1-64 of A-Z a-z 0-9 . _ % + - before the "@", two or more labels after, at most 140. */
    fun emailOk(text: String): Boolean {
        val mail = text.trim()
        val at = mail.indexOf('@')
        if (mail.length > 140 || at < 1 || at != mail.lastIndexOf('@') || at > 64) return false
        if (!mail.substring(0, at).all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it in "._%+-" }) return false
        val labels = mail.substring(at + 1).split('.')
        return labels.size >= 2 && labels.all { label -> label.length in 1..63 && label.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '-' } }
    }

    /** SU2: as `signup_rules.mobile`: 10 to 24 of digits, spaces, ( ) and -, one + in front, and 10 to 15 digits. */
    fun mobileOk(text: String): Boolean {
        val number = text.trim()
        val rest = number.removePrefix("+")
        val digits = rest.count { it in '0'..'9' }
        return rest.length in 10..24 && rest.all { it in '0'..'9' || it in " ()-" } && digits in 10..15
    }

    /** N20 (the owner's round 7, 6 Dec): the hint under every name field. */
    const val NAME_HINT = "As on your identity document, in English letters."

    private fun english(c: Char) = c in 'A'..'Z' || c in 'a'..'z'

    /** N20 (the owner, 6 Dec): a name as the server keeps it, and as it is sent: trimmed, each run of spaces made one. */
    fun name(text: String): String = text.trim().replace(SPACES, " ")

    private val SPACES = Regex(" {2,}")

    /**
     * SU2, N20 (the owner, 6 Dec: English letters only; lower case taken): the name as it is sent ([name]) starts with an
     * English letter, a-z or A-Z, then only those letters, spaces and . ' -, up to 60. Accents and other scripts are
     * refused (`name_invalid`). Empty: [required] says.
     */
    fun nameOk(text: String, required: Boolean): Boolean {
        val name = name(text)
        if (name.isEmpty()) return !required
        return name.length <= 60 && english(name.first()) && name.all { english(it) || it in " .'-" }
    }

    /** SU3: the in-app camera's jpeg, measured by the app ([width], [height] of the picture itself). */
    fun photoOk(photo: String?, width: Int, height: Int): Boolean {
        if (photo == null || !photo.startsWith(JPEG) || photo.length > PHOTO_MAX_TEXT) return false
        val bytes = (photo.length - JPEG.length) / 4 * 3 // base64 without line breaks: at most this many bytes
        return bytes < PHOTO_MAX_BYTES && minOf(width, height) >= PHOTO_MIN_SIDE
    }

    /** SU2, SU3: the problems of the form, one sentence per field, in the order of the screen. Empty: it may be sent. */
    fun problems(form: SignupForm, photoWidth: Int, photoHeight: Int): Map<String, String> = buildMap {
        if (!emailOk(form.email)) put("email", "Enter your work mail address, like name@example.com.")
        if (!mobileOk(form.mobile)) put("mobile", "Enter your mobile number: 10 to 15 digits.")
        if (!nameOk(form.firstName, required = true)) put("first_name", "Enter your first name as on your identity document, in English letters.")
        if (!nameOk(form.surname, required = false)) put("surname", "Enter your surname as on your identity document, in English letters, or leave it empty.")
        if (form.photo == null) put("photo", "Take a photo of your face.")
        else if (!photoOk(form.photo, photoWidth, photoHeight)) put("photo", "Take the photo of your face again.")
    }

    /** SU4: `request`'s fields, exactly as API.md names them. The request ID is also the call's tracking number. */
    fun requestArgs(form: SignupForm, installId: String, requestId: String): Map<String, String?> = linkedMapOf(
        "email" to form.email.trim(), "mobile" to form.mobile.trim(), "first_name" to name(form.firstName), "surname" to name(form.surname),
        "photo" to form.photo, "install_id" to installId, "confirmation_version" to CONFIRMATION_VERSION, "request_id" to requestId,
    )

    /** The re-key form's problems, one sentence per field, in the order of the screen. Empty: it may be sent. */
    fun rekeyProblems(form: RekeyForm): Map<String, String> = buildMap {
        if (!emailOk(form.email)) put("email", "Enter your work mail address, like name@example.com.")
        if (!mobileOk(form.mobile)) put("mobile", "Enter your mobile number: 10 to 15 digits.")
        if (form.reason == null) put("reason", REASON_NEEDED)
    }

    const val REASON_NEEDED = "Choose why you need a new key."

    /** `rekey_request`'s fields, exactly as the contract names them. */
    fun rekeyArgs(form: RekeyForm, installId: String, requestId: String): Map<String, String?> = linkedMapOf(
        "email" to form.email.trim(), "mobile" to form.mobile.trim(), "install_id" to installId, "reason" to form.reason?.wire,
        "confirmation_version" to CONFIRMATION_VERSION, "request_id" to requestId,
    )

    /** `rekey_cue`'s fields. */
    fun cueArgs(record: SignupRecord, installId: String): Map<String, String?> = statusArgs(record, installId)

    /** `rekey_face`'s fields: both photos as the camera took them (not mirrored), in memory only. */
    fun faceArgs(record: SignupRecord, installId: String, cue: RekeyCue, photo: String, cuePhoto: String, requestId: String): Map<String, String?> = linkedMapOf(
        "signup_id" to record.signupId, "install_id" to installId, "nonce" to cue.nonce, "photo" to photo, "cue_photo" to cuePhoto, "request_id" to requestId,
    )

    /**
     * RK-S1 (the owner, 6 Dec, confirmed): the server's word to the turn the camera judges. On the unmirrored front-camera
     * photo `turn_left` is the person's own left, the nose moving toward the picture's right (a higher `turn`), as
     * `CueJudge.TURN_LEFT` measures; `turn_right` the opposite. Kept in this one place. A blink, or any other word, is
     * no re-key cue (RK22).
     */
    fun rekeyCue(action: String?): Cue? = when (action) {
        "turn_left" -> Cue.TURN_LEFT
        "turn_right" -> Cue.TURN_RIGHT
        else -> null
    }

    /** RK22, RK-S2 (the owner, 6 Dec): the nonce is exactly 24 of A-Z a-z 0-9 - _ (`token_urlsafe(18)`, no padding). */
    internal fun nonceOk(text: String?): Boolean = text != null && text.length == 24 && text.all(::idChar)

    /** RK-S2 (the owner, 6 Dec): the cue's end is UTC in whole seconds, `YYYY-MM-DDTHH:MM:SSZ`, nothing else. */
    internal fun wholeSeconds(text: String?): Instant? = if (text?.length == 20) instant(text) else null

    /** The longest a cue lives by the contract's default (`rekey_cue_seconds`, 120). */
    const val CUE_DEFAULT_MS = 120_000L

    /**
     * RK5: how long the camera may stay open for a cue, from its UTC [expiresAt] by the phone's clock [now]: never
     * past that end and never past the contract's 120 s. A phone clock so wrong that the cue looks gone already takes
     * the 120 s; the server decides anyway (`cue_expired`).
     */
    fun cueLifeMs(expiresAt: Instant, now: Instant): Long {
        val left = java.time.Duration.between(now, expiresAt).toMillis()
        return if (left <= 0) CUE_DEFAULT_MS else minOf(left, CUE_DEFAULT_MS)
    }

    /** SU8. */
    fun statusArgs(record: SignupRecord, installId: String): Map<String, String?> = linkedMapOf("signup_id" to record.signupId, "install_id" to installId)

    /** SU7: every refusal code of `request` and `status` (API.md) to its sentence. */
    fun refusal(code: String?): SignupAnswer.Refused = when (code) {
        "not_available" -> SignupAnswer.Refused("Sign-up from the app is switched off in the company system. Ask your admin.")
        "install_id_invalid" -> SignupAnswer.Refused("This copy of the app could not identify itself. Update the app.")
        "request_id_needed", "request_id_invalid" -> SignupAnswer.Refused(Requests.sentence(code)!!, newId = true)
        "request_id_mismatch" -> SignupAnswer.Refused(Requests.sentence(code)!!, newId = true)
        "rate_limited" -> SignupAnswer.Refused("Too many requests from this phone or network just now. Wait a while, then try again.")
        "email_invalid" -> SignupAnswer.Refused("The company system could not use this mail address. Enter your work mail address.", newId = true)
        "mobile_invalid" -> SignupAnswer.Refused("The company system could not use this mobile number. Enter your mobile number.", newId = true)
        "name_invalid" -> SignupAnswer.Refused("The company system could not use this name. Enter it as on your identity document, in English letters (A to Z).", newId = true)
        "confirmation_needed" -> SignupAnswer.Refused("Confirm with your fingerprint that only your own fingerprints and face are on this phone.", newId = true)
        "photo_invalid" -> SignupAnswer.Refused("The company system could not use this photo. Take the photo of your face again.", newId = true)
        "not_found" -> SignupAnswer.Refused("The company system no longer knows this request. Ask for access again.", forget = true)
        else -> SignupAnswer.Refused("The company system did not take this. Ask your admin.")
    }

    /** RK2-RK11: every refusal code of `rekey_request`, `rekey_cue` and `rekey_face` (round 8) to its sentence. */
    fun rekeyRefusal(code: String?): SignupAnswer.Refused = rekeyWords(code).copy(code = code)

    private fun rekeyWords(code: String?): SignupAnswer.Refused = when (code) {
        "rekey_reason_needed" -> SignupAnswer.Refused(REASON_NEEDED, newId = true)
        "not_found" -> SignupAnswer.Refused("The company system no longer knows this request, or it ran out. Ask for a new key again.", forget = true)
        "decided" -> SignupAnswer.Refused("Your face check is already done. Waiting for your project manager.", next = RekeyNext.POLL)
        "cue_expired" -> SignupAnswer.Refused("Time is up. Tap Take the face check.")
        "cue_invalid" -> SignupAnswer.Refused("This check was already used. Tap Take the face check.")
        "photo_invalid" -> SignupAnswer.Refused("The company system could not use the photos. Take the face check again.")
        "no_clear_face" -> SignupAnswer.Refused("Your face was not clear in a photo. Face the light, hold still, and take the face check again.")
        "not_live" -> SignupAnswer.Refused("The photos did not look like a live person. Use this phone's own camera in good light, with no screen or print in front of it.")
        "cue_not_followed" -> SignupAnswer.Refused("We did not see your head turn. Turn your head as shown and try again.")
        "face_not_matched" -> SignupAnswer.Refused(FACE_NOT_MATCHED)
        "rekey_tries_exceeded" -> SignupAnswer.Refused("Too many face checks today. Try again tomorrow, or ask your project manager or HR.", next = RekeyNext.TOMORROW)
        "engine_off", "rekey_not_available" -> SignupAnswer.Refused("The face check is not working in the company system right now. Try again later or ask your admin.")
        else -> refusal(code)
    }

    const val FACE_NOT_MATCHED = "Your face did not match the face registered for you. Try again in good light."

    /** RK21: added after the second `face_not_matched` (the MD's default until they answer). */
    const val NEVER_MATCHES = "Ask HR to register your face again in person."

    /** RK15: a re-key refused, in its own words (the project manager confirms a re-key; the admin may refuse it). */
    const val REKEY_REFUSED = "Your request was refused. Speak to your project manager before you ask again."

    /** RK4, RK22: `rekey_cue`'s answer, read strictly. */
    fun cueAnswer(reply: Reply): RekeyCueAnswer {
        failure(reply, rekey = true)?.let { return RekeyCueAnswer(null, it) }
        val f = (reply as Reply.Answer).fields
        val cue = rekeyCue(f["action"])
        val end = wholeSeconds(f["expires_at"])
        val nonce = f["nonce"]
        if (cue == null || end == null || !nonceOk(nonce)) return RekeyCueAnswer(null, SignupAnswer.Unreadable)
        return RekeyCueAnswer(RekeyCue(nonce!!, cue, end), null)
    }

    /**
     * RK8-RK11, RK26, RK27: `rekey_face`'s answer `{signup_id, state}` for [asked] (its end stays the request's):
     * `face_matched`, `approved` (accepted at once) or `face_mismatch_review` (waits for the project manager).
     */
    fun faceAnswer(reply: Reply, asked: SignupRecord): SignupAnswer {
        failure(reply, rekey = true)?.let { return it }
        val f = (reply as Reply.Answer).fields
        if (!asked.rekey || f["signup_id"] != asked.signupId || f["check_code"] != null) return SignupAnswer.Unreadable
        val (state, said) = when (f["state"]) {
            SignupState.FACE_MATCHED.wire -> SignupState.FACE_MATCHED to null
            SignupState.APPROVED.wire -> SignupState.APPROVED to REKEY_READY
            FACE_MISMATCH_REVIEW -> SignupState.FACE_MATCHED to REKEY_REVIEW
            else -> return SignupAnswer.Unreadable
        }
        return SignupAnswer.Got(asked.copy(state = state), null, repeated = Requests.repeated(f), said = said)
    }

    /** RK27: `rekey_face`'s answer when the face matched below the automatic line (the request is `face_matched`). */
    const val FACE_MISMATCH_REVIEW = "face_mismatch_review"
    const val REKEY_READY = "Your new phone is ready. The app makes your sign-in key now."
    const val REKEY_REVIEW = "Your project manager will confirm your new phone."

    /** No answer, a gateway's failure, a refusal or a status that is no answer; null: a 2xx answer to read. */
    private fun failure(reply: Reply, rekey: Boolean): SignupAnswer? {
        if (reply is Reply.NoConnection) return SignupAnswer.Lost(reply.sent)
        if (reply is Reply.Unsafe) return SignupAnswer.Refused(reply.sentence)
        reply as Reply.Answer
        // A gateway's failure or limit without the server's code (502, 503, 429 from the proxy): no answer, try again.
        if (reply.fields["code"] == null && (reply.status >= 500 || reply.status == 429)) return SignupAnswer.Lost(sent = true)
        if (reply.status >= 400) return if (rekey) rekeyRefusal(reply.fields["code"]) else refusal(reply.fields["code"])
        if (reply.status !in 200..299) return SignupAnswer.Unreadable
        return null
    }

    /**
     * SU5, SU7, SU9, SU11, SU13, SU14, RK23: one answer of `request`, `rekey_request` or `status`, as the connection
     * hands it on (every field text). [asked]: the sign-up ID a `status` was for (null for the two requests). [rekey]:
     * a re-key's (no check code in any of its answers), else a sign-up's (always one). [erpHost]: the host the
     * invitation link must be on.
     */
    fun answer(reply: Reply, erpHost: String, asked: String? = null, rekey: Boolean = false): SignupAnswer {
        failure(reply, rekey)?.let { return it }
        val f = (reply as Reply.Answer).fields
        val state = SignupState.of(f["state"]) ?: return SignupAnswer.Unreadable
        val end = instant(f["expires_at"]) ?: return SignupAnswer.Unreadable
        val id = f["signup_id"]
        val code = f["check_code"]
        if (!signupIdOk(id) || (asked != null && id != asked)) return SignupAnswer.Unreadable
        // RK23: a re-key's answers never carry a code, a sign-up's always do, and each only with its own states.
        if ((code == null) != rekey || !fits(code, state)) return SignupAnswer.Unreadable
        // `request` always answers pending_identity, `rekey_request` face_needed: anything else is not their answer.
        if (asked == null && state != (if (rekey) SignupState.FACE_NEEDED else SignupState.PENDING_IDENTITY)) return SignupAnswer.Unreadable
        val record = SignupRecord(id!!, code, state, end)
        val link = f["invitation_url"]
        if (link == null || state != SignupState.APPROVED) return SignupAnswer.Got(record, null, repeated = Requests.repeated(f))
        val invitation = invitation(link, erpHost)
        return SignupAnswer.Got(record, invitation, linkLost = invitation == null)
    }

    /**
     * SU11, SU12: the token of `https://<ERP host>/erp-mobile-invite#itoken=<token>&flow=erp-mobile-enrollment`, taken
     * from the fragment only (a browser never sends it to a server). The flow named must be the app's own; the app runs
     * it at its own sign-in address, never at one from the link.
     */
    fun invitation(link: String, erpHost: String): Invitation? {
        val uri = try {
            URI(link)
        } catch (e: URISyntaxException) {
            return null
        }
        if (uri.scheme != "https" || uri.rawAuthority != erpHost || uri.rawPath != INVITE_PATH || uri.rawQuery != null || uri.rawUserInfo != null) return null
        val values = mutableMapOf<String, String>()
        for (part in uri.rawFragment.orEmpty().split('&')) {
            if (part.isEmpty()) continue
            val (name, value) = try {
                URLDecoder.decode(part.substringBefore('='), "UTF-8") to URLDecoder.decode(part.substringAfter('=', ""), "UTF-8")
            } catch (e: IllegalArgumentException) {
                return null
            }
            if (values.put(name, value) != null) return null // a name twice: refused
        }
        val token = values["itoken"] ?: return null
        if (values["flow"] != FLOW || values.keys != setOf("itoken", "flow")) return null
        // authentik's invitation key: a UUID, here any 16 to 128 of its letters.
        if (token.length !in 16..128 || !token.all { it in 'a'..'f' || it in 'A'..'F' || it in '0'..'9' || it == '-' }) return null
        return Invitation(token)
    }

    /** SU15: when to ask `status` again; null: never (a closed state, or nothing to ask). */
    fun nextPollMs(answer: SignupAnswer): Long? = when (answer) {
        // RK14: a re-key waiting for its face check waits for the person, not for the server.
        is SignupAnswer.Got -> if (answer.record.state.closed || answer.record.state == SignupState.FACE_NEEDED) null else POLL_MS
        is SignupAnswer.Refused -> if (answer.forget) null else POLL_SLOW_MS
        is SignupAnswer.Lost, SignupAnswer.Unreadable -> POLL_SLOW_MS
    }

    /** SU10, SU13, SU14: what the waiting screen says for a record. [linkLost], [waitedForLink]: see SU13 and SU14. */
    fun words(record: SignupRecord, linkLost: Boolean = false, waitedForLink: Boolean = false): String = when {
        record.rekey && record.state == SignupState.REFUSED -> REKEY_REFUSED
        record.state != SignupState.APPROVED -> record.state.words
        linkLost -> "Approved, but the key's link could not be read on this phone. Ask your admin to approve your request again."
        waitedForLink -> "Approved, but the key's link has not come. If this stays, ask your admin to approve your request again."
        else -> record.state.words
    }
}
