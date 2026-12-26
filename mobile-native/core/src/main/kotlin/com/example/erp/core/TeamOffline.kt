package com.example.erp.core

import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import kotlin.math.sqrt

/*
 * Team marking without signal ("Offline C"; plan of 6 Dec 2026; API.md `face_sync`, `face_capture_states`, "A time",
 * "Every write, once", "What every answer to a phone carries"). The phone recognises the worker itself from the faces
 * it downloaded (`FacePhone` P19), with the server's `limits`, never numbers of its own. A mark is frozen when it is
 * kept: the exact capture text (the photo matched on included) and the capture session's failed checks, so a resend
 * is byte for byte the same request (I3). It is sent by `face_sync` (`complete: false`), never by `save_capture`. The
 * server answers `Checking` and re-checks the photo in the background; `face_capture_states` then says `Matched`
 * (recorded in the supervisor's name) or `Needs review` (the project manager's face queue). When nothing waits, one
 * empty `face_sync` with `complete: true` closes the sync, and its answer is the new start of the sync limit.
 * The app's parts: `TeamMarks` (the sealed store, the empty sync, the states), `PhoneFaces` (the sync limit on the
 * proven clock, the true time of a capture), My team (the rows) and the face check (the phone's match).
 *
 * Path table (one test per row, named `x<N>_...`: core rows in TeamOfflineTest, the app's in PhoneFacesTest,
 * TeamCheckTest and AttendanceScreensTest):
 *
 * | #   | Way in                                                         | Expected                                                   |
 * |-----|----------------------------------------------------------------|------------------------------------------------------------|
 * | X1  | no signal, faces held, clock proven, synced within             | "Mark by face" offered on the kept list; the worker the    |
 * |     | `days_without_sync_stop`                                       | phone recognises is kept; the row says "Waiting to send"   |
 * | X2  | the phone recognises nobody                                    | a failed check of the session, with its time; take again   |
 * | X3  | `failed_checks_mark_by_hand` failed in this session            | pick / hand mark opens; the capture carries                |
 * |     |                                                                | `session_attempts` and the attempts; waits for the PM      |
 * | X4  | two workers too close (`match_margin`), under `match_line`, or | not recognised (X2), by the server's line and margin       |
 * |     | a stranger wins                                                |                                                            |
 * | X5  | not a live face                                                | nobody recognised; nothing kept                            |
 * | X6  | clock not proven (a restart, no network time)                  | faces locked (P5): no marking; the lock's sentence         |
 * | X7  | past `wipe_after_days` without an answer                       | faces and waiting marks hidden and locked, not deleted     |
 * | X8  | past `days_without_sync_stop` since the last complete sync     | nobody marked, by face or by hand; the stop's sentence     |
 * | X9  | no place / place too old / made-up place                       | not kept / read again / kept with `mock_location` (the     |
 * |     |                                                                | server refuses it)                                         |
 * | X10 | the same worker again, same site, shift and day, waiting or    | not kept twice: "already saved on this phone"              |
 * |     | checking                                                       |                                                            |
 * | X11 | absent without signal                                          | not offered: "Absent needs a connection."                  |
 * | X12 | the sync answers `Checking`                                    | the waiting mark (its photo) goes; the row says Checking   |
 * | X13 | the re-check ends `Matched`                                    | "Recorded for <name>."                                     |
 * | X14 | the re-check ends `Needs review` with a reason                 | "Waiting for the project manager: <reason>."               |
 * |     | (`server_check_failed`: not recorded, mark again)              |                                                            |
 * | X15 | another supervisor recorded the worker first (`already_marked`,| "Not recorded ... another supervisor" / the PM sees it;    |
 * |     | reason `not_recorded`)                                         | the server's entry is never touched                        |
 * | X16 | a capture refused alone (`phone_sync_too_old`,                 | its sentence; cleared; nothing resent                      |
 * |     | `face_not_registered`, `mark_by_hand_not_open`, ...)           |                                                            |
 * | X17 | older than the age limit on the phone (TM-S1: one setting,     | not sent; "saved on this phone too long ago"               |
 * |     | `days_without_sync_stop` + 1 days; the owner, 6 Dec)                 |                                                            |
 * | X18 | a resend after a lost answer                                   | the same request ID and the same bytes; `repeated` read as |
 * |     |                                                                | its state                                                  |
 * | X19 | an answer for some of the marks only                           | each mark settled by its own `capture_id`; the rest wait   |
 * | X20 | `limit_reached` for a capture inside the answer (TM-S2)        | kept; sent later with a new request ID, the same capture   |
 * | X21 | `in_progress`, a server failure, 401                           | kept; the run stops or waits                               |
 * | X22 | sign-out with marks not sent or still checking                 | the question says how many; then they are erased (rule 7)  |
 * | X23 | another person signs in on this phone                          | nothing of the first person is shown or sent               |
 * | X24 | the server says wipe (the role ended; G4)                      | an empty probe sync first: not `phone_revoked`, the        |
 * |     |                                                                | waiting marks go up, then the wipe                         |
 * | X25 | `phone_revoked`                                                | nothing uploaded; wiped; "ask HR" (P8)                     |
 * | X26 | key erase (5 misses, a new fingerprint)                        | the marks go with the faces; nothing sent                  |
 * | X27 | the app locked, or past the offline hours                      | nothing shown, nothing sent; kept                          |
 * | X28 | `face_capture_states` says `unknown`                           | "This mark was not found. Mark again."                       |
 * | X29 | nothing waits, signal back                                     | one empty `complete: true` sync; its answer starts the     |
 * |     |                                                                | sync limit anew                                            |
 * | X30 | a project manager (G1)                                         | no marking without signal either                           |
 * | X31 | a damaged stored mark                                          | not sent; "could not be read, mark again"; traced without  |
 * |     |                                                                | names                                                      |
 * | X32 | a refusal of the phone with `marks_final: true` (TM-W1, S7):   | not sent again: the outbox and My team say "<name>: this   |
 * |     | `phone_not_attested` (the wipe codes stay X25's)               | mark can't be sent. Mark the worker again."; the mark is   |
 * |     |                                                                | kept (a server mistake costs none): OK hides its row; it   |
 * |     |                                                                | goes at the age limit (X17's, on the true time), a sign-   |
 * |     |                                                                | out, key erase or `no_access`, and is hidden as X7; the    |
 * |     |                                                                | field beside any other code is not read                    |
 */

/** X1, X2, X4: whom the phone recognised ([recognised]), and the best worker and their [score] even when not. */
data class PhoneMatch(val employee: String?, val score: Double?, val recognised: Boolean)

/**
 * The faces held on this phone for one site's markable workers, matched with the server's numbers ([limits]), never
 * looser than before P310 (core [FaceNumbers]: the match line and margin only higher, the floor only higher): each
 * worker's score is the best of their templates (API.md "The photo preparation"); a recognition needs the match line
 * and the margin over the next worker and over the closest stranger ([strangers]), and never a stranger on top.
 * [standing]: where each worker stands (the pick block), as the download gave it.
 */
class HeldMatch(
    workers: Map<String, List<FloatArray>>, strangers: List<FloatArray>, val limits: FaceLimits, val modelId: String,
    private val standing: Map<String, Standing> = emptyMap(),
) {
    private val workers = workers.mapValues { (_, t) -> t.filter(TeamOffline::usable).map(TeamOffline::unit) }.filterValues { it.isNotEmpty() }
    private val strangers = strangers.filter(TeamOffline::usable).map(TeamOffline::unit)

    /** The phone's score of [face] against [employee]; null when this phone holds no face of theirs. */
    fun score(face: FloatArray, employee: String): Double? = workers[employee]?.let { best(TeamOffline.unit(face), it) }

    /** X1, X2, X4, X5. */
    fun match(face: FloatArray, live: Boolean): PhoneMatch {
        if (!TeamOffline.usable(face)) return PhoneMatch(null, null, false)
        val a = TeamOffline.unit(face)
        val scores = workers.map { (e, t) -> e to best(a, t) }.sortedByDescending { it.second }
        val top = scores.firstOrNull() ?: return PhoneMatch(null, null, false)
        val next = scores.getOrNull(1)?.second ?: -1.0
        val stranger = strangers.maxOfOrNull { TeamOffline.cosine(a, it) } ?: -1.0
        // Without strangers nothing is recognised: the margin over the crowd cannot be measured (Rules C6).
        val recognised = live && strangers.isNotEmpty() && top.second >= FaceNumbers.matchLine(limits) && stranger < top.second &&
            top.second - maxOf(next, stranger) >= FaceNumbers.matchMargin(limits)
        return PhoneMatch(top.first, top.second, recognised)
    }

    /**
     * A name picked after the session opened (as `face_identify` with `employee`, I5-I8): blocked when the worker's
     * picks are blocked; another worker recognised: not accepted; else accepted from `resembles_floor` up.
     */
    fun pick(face: FloatArray, employee: String): Identified {
        if (standing[employee]?.pickBlocked == true) return Identified.Refused("pick_blocked", "")
        val m = match(face, live = true)
        if (m.recognised && m.employee != employee) return Identified.Pick(accepted = false, otherWorker = true)
        val s = score(face, employee) ?: return Identified.Pick(accepted = false, otherWorker = false)
        return Identified.Pick(accepted = s >= FaceNumbers.resemblesFloor(limits), otherWorker = false)
    }

    private fun best(a: FloatArray, templates: List<FloatArray>) = templates.maxOf { TeamOffline.cosine(a, it) }
}

/**
 * One mark made without signal, frozen when it was kept (I3): [captures] and [attempts] are the exact JSON texts the
 * sync sends, the photo inside [captures]. [takenAtMs] is the capture's true time (the proven clock, never the
 * phone's own), [day] the server's date then. [handMark]: picked or by hand, so it waits for the project manager.
 */
data class TeamMark(
    val captureId: String,
    val requestId: String,
    val user: String,
    val employee: String,
    val name: String,
    val site: String,
    val shift: String,
    val day: LocalDate,
    val takenAtMs: Long,
    val handMark: Boolean,
    val captures: String,
    val attempts: String,
) {
    /** X10: one mark per worker, site, shift and day. */
    val key: String get() = TeamOffline.key(site, shift, day, employee)
}

/** Where a mark kept on this phone stands, and the tone it is shown in. */
enum class MarkState { WAITING, CHECKING, RECORDED, WITH_PM, NOT_RECORDED }

/** One line of My team's marks saved on this phone; the waiting marks too (from their files). */
data class MarkRow(
    val captureId: String,
    val user: String,
    val employee: String,
    val name: String,
    val site: String,
    val shift: String,
    val day: LocalDate,
    val takenAtMs: Long,
    val state: MarkState,
    val words: String,
) {
    val key: String get() = TeamOffline.key(site, shift, day, employee)

    /** X10: still on its way: the worker is not marked again. */
    val open: Boolean get() = state == MarkState.WAITING || state == MarkState.CHECKING
}

/** One capture of the server's answer (`face_sync` `captures[]`, `face_capture_states` `captures[]`). */
data class CaptureAnswer(
    val captureId: String?,
    val name: String?,
    val result: String?,
    val state: String?,
    val entry: String?,
    val reason: String?,
    val code: String?,
    val message: String?,
)

/** One attempt of `face_sync`'s answer: `counted`, `already counted` or `refused` with a [code]. */
data class AttemptAnswer(val attemptId: String?, val result: String, val code: String?)

/** `face_sync`'s answer, read strictly. [version]: the face data version now (download when above the held one). */
data class SyncAnswer(val captures: List<CaptureAnswer>, val attempts: List<AttemptAnswer>, val phone: PhoneAnswer, val version: Long?)

/** What one capture's answer means for the mark (X12 to X16, X20, X28). */
sealed interface Settle {
    /** X12: accepted; the server checks the photo. */
    data object Checking : Settle

    /** X20: `limit_reached`: kept, sent again later in a new sync. */
    data object Later : Settle

    /** X13 to X16, X28: told once, then dropped. */
    data class Told(val state: MarkState, val words: String) : Settle
}

/** What a whole `face_sync` refused means (X21, X25). */
enum class WholeSync {
    /** P8: the phone keeps no face data (`phone_revoked`, `face_part_not_granted`). */
    WIPE,

    /** Kept; tried again later (`in_progress`, `limit_reached`, a server failure). */
    KEEP,

    /** Kept; nothing more this run (signed out). */
    STOP,

    /** The request ID is spent (a bug): the mark goes again with a new one; traced. */
    NEW_ID,

    /** Refused for good (`not_your_worker`, `capture_invalid`, ...): told, cleared. */
    DROP,

    /** X32 (TM-W1): the phone itself is refused with `marks_final`: no mark of it will ever go; told on the outbox at once. */
    FINAL,
}

object TeamOffline {
    private const val API = "erpnext_drive_integrations.custom_hr.face_api."
    const val SYNC = API + "face_sync"

    /** X32 (TM-W1): the field beside a refusal of the phone after which its kept marks can never go. */
    const val MARKS_FINAL = "marks_final"
    const val DAY = 86_400_000L

    const val WAITING = "Waiting to send"
    const val CHECKING = "Checking the face again."

    /** How long a told row stays on the phone (it carries a worker's name). */
    const val TOLD_DAYS = 7

    /** The site of a row whose mark could not be read: shown on every site. */
    const val ANY_SITE = "?"
    const val UNKNOWN = "This mark was not found. Mark again."
    const val DAMAGED = "A mark saved on this phone could not be read, so it was not sent. Mark the worker again."
    /** P370: a kept result (of a mark the server has, or one that was not recorded) cannot be read. */
    const val RESULT_DAMAGED = "The result of a team mark saved on this phone cannot be read. Check the team's marks, and mark a worker again only if the mark is missing."
    const val ABSENT_NEEDS_SIGNAL = "Absent needs a connection."
    /** TM-S7 (the owner, 6 Dec): a capture's photo is at most this many characters. */
    const val MOST_PHOTO = 4_000_000

    const val NOT_KEPT = "This mark could not be saved on this phone, so nothing was kept. Try again."

    // ---------- the phone's match ----------

    /** A face reading the phone may compare: 512 finite numbers, not all zero. */
    fun usable(v: FloatArray): Boolean = v.size == 512 && v.all { it.isFinite() } && v.any { it != 0f }

    fun unit(v: FloatArray): FloatArray {
        val n = sqrt(v.sumOf { (it * it).toDouble() }).toFloat()
        return FloatArray(v.size) { v[it] / n }
    }

    fun cosine(a: FloatArray, b: FloatArray): Double = a.indices.sumOf { (a[it] * b[it]).toDouble() }

    // ---------- the limits ----------

    /**
     * X17, TM-S1 (the owner, 6 Dec: a capture up to `days_without_sync_stop` + 1 days old; the `days_without_contact_wipe` + 1
     * limit is the attempts' only): how many days after it was taken a mark is still sent. One place to change.
     */
    fun ageLimitDays(limits: FaceLimits): Int = limits.daysWithoutSyncStop + 1

    /** X17: taken at [takenAtMs], at [nowMs] (both true times) it is too old to send. */
    fun tooOld(takenAtMs: Long, nowMs: Long, limits: FaceLimits): Boolean = tooOld(takenAtMs, nowMs, ageLimitDays(limits) * DAY)

    /** X17: as above with the limit its outbox item keeps ([limitMs], null: none), never past [Requests.KEEP_DAYS]. */
    fun tooOld(takenAtMs: Long, nowMs: Long, limitMs: Long?): Boolean = nowMs - takenAtMs >= minOf(limitMs ?: Long.MAX_VALUE, Requests.KEEP_DAYS * DAY)

    /** A mark this phone can no longer send: the server refused it with a wipe code (face marking removed from the phone). */
    fun removedWords(name: String): String = "$name: not sent, because face marking was removed from this phone. Ask your project manager to record the day."

    /** The outbox bar while team marks wait and the phone is offline. */
    const val MARKS_WAITING = "Marks waiting: they go when this phone is online again."

    /** The outbox bar while team marks wait and the phone is online (an answer held them: sent again later). */
    const val MARKS_AGAIN = "Marks waiting: they will be sent again soon."

    /** X32: the row in ROWS that says OK was pressed on a final mark's row (never shown; the mark itself stays). */
    const val SEEN_FINAL = "final-seen"

    /** X32: the MD's words for a mark that can never go (TM-W1). */
    fun finalWords(name: String): String = "$name: this mark can't be sent. Mark the worker again."

    fun tooOldWords(name: String): String = "$name: saved on this phone too long ago, so it was not sent. Ask your project manager to record the day."

    // ---------- keeping a mark (X9, X10, X11) ----------

    fun key(site: String, shift: String, day: LocalDate, employee: String): String = "team|$site|$shift|$day|$employee"

    fun alreadyWords(name: String): String = "$name is already saved on this phone for this shift."

    fun keptWords(name: String, handMark: Boolean): String =
        "Saved on this phone: $name. It is sent by itself when there is signal and counts once it is accepted." +
            if (handMark) " Marked by hand: it waits for the project manager." else ""

    /** X10: the open row of the same worker, site, shift and day, if any. */
    fun open(rows: List<MarkRow>, key: String): MarkRow? = rows.firstOrNull { it.open && it.key == key }

    /**
     * Freezes one mark (I3), or null when it cannot be sent as the contract asks: an ID that is no ID, a hand mark
     * without the failed checks of its session (or one of them without its time), a score that is no number.
     * [deviceNow] is the phone's clock at the capture, [serverNow] the server's clock then by the proven time
     * (`PhoneFaces`), so `clock_offset_s` comes from the proven time and a wrong phone clock never moves the capture's
     * time. The place goes on the phone's clock too, as API.md "A time" asks ([Attendance.offlineCheckInFields]).
     * [attemptTimes]: each failed check of the session, on the phone's clock.
     */
    fun freeze(
        captureId: String, requestId: String, user: String, employee: String, name: String, site: String, shift: String,
        photo: String, place: PlaceRead.Fix, deviceNow: LocalDateTime, serverNow: LocalDateTime, takenAtMs: Long,
        mark: FaceMark, attemptTimes: Map<String, LocalDateTime>, modelId: String,
    ): TeamMark? {
        if (!Requests.valid(captureId) || !Requests.valid(requestId) || employee.isBlank() || photo.isBlank() || photo.length > MOST_PHOTO) return null
        if (mark.score != null && !(mark.score.isFinite() && mark.score in -1.0..1.0)) return null
        if (mark.live != null && !(mark.live.isFinite() && mark.live in 0.0..1.0)) return null
        val points = mark.points?.takeIf { p -> p.size == 5 && p.all { it.first.isFinite() && it.second.isFinite() } }
        val offset = Duration.between(deviceNow, serverNow).seconds
        val session = mark.sessionAttempts.takeLast(FaceIdentify.MOST_ATTEMPTS)
        if (mark.handMark && (session.isEmpty() || session.any { it !in attemptTimes || !Requests.valid(it) })) return null
        val phone = when (mark.chosenBy) {
            FaceMark.MATCHED -> mapOf("recognised" to employee, "score" to mark.score)
            FaceMark.PICKED -> mapOf("picked" to employee, "picked_score" to mark.score)
            FaceMark.BY_HAND -> mapOf("by_hand" to employee, "score" to mark.score)
            else -> return null
        }.filterValues { it != null } + mapOf("live" to mark.live).filterValues { it != null } + ("model_id" to modelId)
        val capture = mapOf("capture_id" to captureId, "site" to site, "shift" to shift, "photo" to photo) +
            (if (points != null) mapOf("points" to points.map { listOf(it.first, it.second) }) else emptyMap()) +
            Attendance.placeFields(place, 0) +
            mapOf("offline" to true, "device_captured_at" to Attendance.serverTime(deviceNow, 0), "clock_offset_s" to offset, "phone" to phone) +
            (if (mark.handMark) mapOf("session_attempts" to session) else emptyMap())
        val attempts = if (!mark.handMark) emptyList() else session.map { id ->
            mapOf("attempt_id" to id, "employee" to employee, "device_at" to Attendance.serverTime(attemptTimes.getValue(id), 0), "clock_offset_s" to offset, "site" to site)
        }
        return TeamMark(
            captureId, requestId, user, employee, name, site, shift, serverNow.toLocalDate(), takenAtMs, mark.handMark,
            "[" + Attendance.json(capture) + "]", attempts.joinToString(",", "[", "]") { Attendance.json(it) },
        )
    }

    // ---------- what is sent (X18, X20, X29) ----------

    /** The outbox's line for one waiting mark (b35 `Pending.what`; the sign-out question lists it). */
    fun what(name: String): String = "Mark $name present, without signal"

    /** One mark's sync (`complete: false`): its kept texts, unchanged (I3). */
    fun syncArgs(deviceId: String, mark: TeamMark): Map<String, String?> =
        mapOf("device_id" to deviceId, "request_id" to mark.requestId, "complete" to "false", "captures" to mark.captures, "attempts" to mark.attempts)

    /** X29: the empty sync that closes a sync when nothing waits; its answer starts the sync limit anew. */
    fun emptySync(deviceId: String, requestId: String): Map<String, String?> =
        mapOf("device_id" to deviceId, "request_id" to requestId, "complete" to "true", "captures" to "[]", "attempts" to "[]")

    /** X20 (TM-S2): `limit_reached` inside an answer: the same capture again later, in a new sync with a new ID. */
    fun again(mark: TeamMark, requestId: String): TeamMark = mark.copy(requestId = requestId)

    // ---------- the store's own text (X31) ----------

    /** What the sealed file of a waiting mark holds. */
    fun text(mark: TeamMark): String = Attendance.json(
        mapOf(
            "capture_id" to mark.captureId, "request_id" to mark.requestId, "user" to mark.user, "employee" to mark.employee, "name" to mark.name,
            "site" to mark.site, "shift" to mark.shift, "day" to mark.day.toString(), "taken_at_ms" to mark.takenAtMs, "hand_mark" to mark.handMark,
            "captures" to mark.captures, "attempts" to mark.attempts,
        ),
    )

    /** X31: a stored mark as plain values ([text] read back); null when anything is missing or damaged. */
    fun mark(value: Any?): TeamMark? {
        val m = value as? Map<*, *> ?: return null
        fun t(key: String) = (m[key] as? String)?.takeIf { it.isNotEmpty() }
        val mark = TeamMark(
            t("capture_id") ?: return null, t("request_id") ?: return null, t("user") ?: return null, t("employee") ?: return null,
            t("name") ?: return null, t("site") ?: return null, t("shift") ?: return null, Attendance.day(t("day")) ?: return null,
            FaceAddon.whole(m["taken_at_ms"]) ?: return null, m["hand_mark"] as? Boolean ?: return null,
            t("captures") ?: return null, t("attempts") ?: return null,
        )
        return mark.takeIf { Requests.valid(it.captureId) && Requests.valid(it.requestId) && it.captures.startsWith("[{") && it.attempts.startsWith("[") }
    }

    fun rowsText(rows: List<MarkRow>): String = rows.joinToString(",", "[", "]") { r ->
        Attendance.json(
            mapOf(
                "capture_id" to r.captureId, "user" to r.user, "employee" to r.employee, "name" to r.name, "site" to r.site, "shift" to r.shift,
                "day" to r.day.toString(), "taken_at_ms" to r.takenAtMs, "state" to r.state.name, "words" to r.words,
            ),
        )
    }

    /** X31: the rows as plain values, one that cannot be read left out (P370: it never takes the others with it); null when it is no list. */
    fun rows(value: Any?): List<MarkRow>? = (value as? List<*>)?.mapNotNull(::storedRow)

    private fun storedRow(value: Any?): MarkRow? {
        val m = value as? Map<*, *> ?: return null
        fun t(key: String) = (m[key] as? String)?.takeIf { it.isNotEmpty() }
        return MarkRow(
            t("capture_id") ?: return null, t("user") ?: return null, t("employee") ?: return null, t("name") ?: return null,
            t("site") ?: return null, t("shift") ?: return null, Attendance.day(t("day")) ?: return null,
            FaceAddon.whole(m["taken_at_ms"]) ?: return null, MarkState.entries.firstOrNull { it.name == t("state") } ?: return null,
            t("words") ?: return null,
        )
    }

    /** A waiting mark as a row of My team. */
    fun row(mark: TeamMark): MarkRow = MarkRow(mark.captureId, mark.user, mark.employee, mark.name, mark.site, mark.shift, mark.day, mark.takenAtMs, MarkState.WAITING, WAITING)

    // ---------- the answers (X12 to X16, X20, X28) ----------

    private fun textOrNull(m: Map<*, *>, key: String) = m[key] == null || m[key] is String

    /** One capture of an answer; null when damaged (the whole answer is then unreadable). */
    fun capture(value: Any?): CaptureAnswer? {
        val m = value as? Map<*, *> ?: return null
        val texts = listOf("capture_id", "name", "result", "state", "entry", "reason", "code", "message")
        if (!texts.all { textOrNull(m, it) }) return null
        if (m["repeated"] != null && m["repeated"] !is Boolean) return null
        fun t(key: String) = (m[key] as? String)?.takeIf { it.isNotEmpty() }
        return CaptureAnswer(t("capture_id"), t("name"), t("result"), t("state"), t("entry"), t("reason"), t("code"), t("message"))
    }

    /** `face_sync`'s answer as the connection hands it on (every top-level field as text); null when damaged. */
    fun syncAnswer(fields: Map<String, String?>, json: (String) -> Any?): SyncAnswer? {
        val phone = FacePhone.answer(fields, json) ?: return null
        val captures = (fields["captures"]?.let(json) as? List<*>)?.map { capture(it) ?: return null } ?: return null
        val attempts = (fields["attempts"]?.let(json) as? List<*>)?.map { item ->
            val m = item as? Map<*, *> ?: return null
            if (!textOrNull(m, "attempt_id") || !textOrNull(m, "code")) return null
            AttemptAnswer(m["attempt_id"] as? String, m["result"] as? String ?: return null, m["code"] as? String)
        } ?: return null
        val version = fields["version"]?.let { FaceAddon.count(it) ?: return null }
        return SyncAnswer(captures, attempts, phone, version)
    }

    /** X13, X14, X28: `face_capture_states`' `captures[]`; null when damaged (nothing is cleared then). */
    fun states(fields: Map<String, String?>, json: (String) -> Any?): List<CaptureAnswer>? =
        (fields["captures"]?.let(json) as? List<*>)?.map { capture(it) ?: return null }

    /** X14: the plain words of a reason the project manager sees, or null for one this app does not know. */
    fun reasonWords(reason: String?): String? = when (reason) {
        "older_than_a_day" -> "it was sent more than a day after it was taken"
        "marked_by_hand" -> "it was marked by hand"
        "server_disagrees" -> "the second face check did not agree"
        "other_worker_recognised" -> "the face looks like another worker; HR is told"
        "does_not_resemble" -> "the photo does not resemble this worker"
        "pick_blocked" -> "picking this worker's name is blocked until the face is registered again"
        "no_clear_face" -> "the photo shows no clear face"
        "not_recorded" -> "the attendance rules did not take it, for example another supervisor recorded this worker first"
        "supervisor_removed" -> "you no longer mark at this site"
        else -> null
    }

    /** X15, X16: why the server did not take one capture, in plain words. */
    fun refusedWords(code: String?, name: String, message: String?): String = "Not recorded for $name: " + when (code) {
        "already_marked" -> "already recorded by another supervisor."
        "phone_sync_too_old" -> "this phone had not been online for too long when it was taken."
        "face_not_registered" -> "the worker's face is not registered."
        "mark_by_hand_not_open" -> "the failed face checks that allow marking by hand were not sent. Mark again."
        "capture_invalid" -> "this mark could not be read. Mark again."
        "offline_too_old" -> "it was taken too long ago."
        "outside_fence" -> "it was taken outside the site's attendance area."
        "location_old", "location_needed", "location_invalid", "location_inaccurate" -> "the location saved with it could not be used."
        "time_future", "time_needed", "clock_invalid" -> "the phone's time saved with it could not be used."
        "not_a_site_shift", "no_shift" -> "the shift is not one of the site's."
        "mock_location" -> "the phone reported a made-up location. The site's approvers are told."
        "not_your_worker", "not_your_team", "other_department" -> "this worker is not one you mark."
        "not_allowed" -> "you may not mark at this site now."
        "rejected_final" -> "the worker's entry for this shift was rejected, and a rejection is final."
        else -> readable(message) ?: "it was not accepted."
    }

    /** X12 to X16, X20, X28: what one capture's answer means for the mark of [name]. */
    fun settle(answer: CaptureAnswer, name: String): Settle = when {
        answer.result == "refused" && answer.code == "limit_reached" -> Settle.Later
        answer.result == "refused" -> Settle.Told(MarkState.NOT_RECORDED, refusedWords(answer.code, name, answer.message))
        answer.state == "Checking" -> Settle.Checking
        answer.state == "Matched" -> Settle.Told(MarkState.RECORDED, "Recorded for $name.")
        answer.state == "Needs review" && answer.reason == "server_check_failed" ->
            Settle.Told(MarkState.NOT_RECORDED, "Not recorded for $name: the photo could not be checked. Mark $name again.")
        answer.state == "Needs review" ->
            Settle.Told(MarkState.WITH_PM, "$name: waiting for the project manager" + (reasonWords(answer.reason)?.let { ": $it." } ?: "."))
        answer.state == "unknown" -> Settle.Told(MarkState.NOT_RECORDED, "$name: $UNKNOWN")
        // A state this app does not know: still checking; asked again (nothing is decided from it).
        else -> Settle.Checking
    }

    /** X21, X25: a whole sync refused with [status] and [code]. */
    fun whole(status: Int, code: String?, marksFinal: Boolean = false): WholeSync = when {
        FacePhone.wipeCode(code) -> WholeSync.WIPE
        status == 401 -> WholeSync.STOP
        // P216 (S9): the app paused by the server (`client_revoked` at the renewal): kept, and nothing more this pass.
        code == SignIn.CLIENT_REVOKED -> WholeSync.STOP
        // X32: only the server's field beside `phone_not_attested` (the final hardware verdict); any other code with it
        // is read as without it.
        marksFinal && code == "phone_not_attested" -> WholeSync.FINAL
        Requests.newIdNeeded(code) -> WholeSync.NEW_ID
        // Only a refusal that names a lasting reason clears the mark; an answer without a code (a gateway's 403, 404, 413
        // or a page) and a code this app does not know keep it, until its age limit (opus review, 8 Dec).
        code in FOR_GOOD -> WholeSync.DROP
        else -> WholeSync.KEEP
    }

    /** The whole-sync refusals that never change by sending again. */
    private val FOR_GOOD = setOf("not_your_worker", "not_your_team", "other_department", "not_allowed", "capture_invalid", "sync_too_large", "rejected_final")

    /** What the marks and rows become after [answers]: each mark by its own `capture_id` (X19); [newId] for X20. */
    class Applied(val waiting: List<TeamMark>, val rows: List<MarkRow>)

    /**
     * X12 to X16, X19, X20, X28: [answers] applied to the [waiting] marks and the [rows]. A mark or row an answer does
     * not name stays as it was. Rows older than the server keeps requests ([Requests.KEEP_DAYS] at [nowMs], a true time)
     * go; while no true time is known ([nowMs] null) every row stays.
     */
    fun apply(waiting: List<TeamMark>, rows: List<MarkRow>, answers: List<CaptureAnswer>, nowMs: Long?, newId: () -> String): Applied {
        val byId = answers.filter { it.captureId != null }.associateBy { it.captureId!! }
        // A told row carries a worker's name: kept a week, then gone (opus review, 8 Dec); one on its way stays.
        // X32: a seen mark lives as long as its kept final mark (TeamMarks takes both together).
        val outRows = rows.filter { it.words == SEEN_FINAL || nowMs == null || nowMs - it.takenAtMs < (if (it.open) Requests.KEEP_DAYS else TOLD_DAYS) * DAY }.map { r ->
            val a = byId[r.captureId]?.takeIf { r.state == MarkState.CHECKING } ?: return@map r
            when (val s = settle(a, r.name)) {
                is Settle.Told -> r.copy(state = s.state, words = s.words)
                else -> r
            }
        }.toMutableList()
        val outWaiting = mutableListOf<TeamMark>()
        for (m in waiting) {
            val a = byId[m.captureId]
            if (a == null) { outWaiting += m; continue }
            val s = settle(a, m.name)
            if (s == Settle.Later) { outWaiting += again(m, newId()); continue }
            // A row of the same capture left by a stop half-way (its file not yet deleted) is replaced, never doubled.
            outRows.removeAll { it.captureId == m.captureId }
            outRows += if (s is Settle.Told) row(m).copy(state = s.state, words = s.words) else row(m).copy(state = MarkState.CHECKING, words = CHECKING)
        }
        return Applied(outWaiting, outRows)
    }

    /** A whole sync refused for good ([WholeSync.DROP]): the mark is told and cleared (X16). */
    fun dropped(mark: TeamMark, code: String?, message: String?): MarkRow = row(mark).copy(state = MarkState.NOT_RECORDED, words = refusedWords(code, mark.name, message))

    // ---------- what My team says (X8, X22) ----------

    /** My team's count of marks saved on this phone, or null when there are none. */
    fun countWords(rows: List<MarkRow>): String? {
        val waiting = rows.count { it.state == MarkState.WAITING }
        val checking = rows.count { it.state == MarkState.CHECKING }
        if (waiting + checking == 0) return null
        return "Saved on this phone: $waiting waiting to send, $checking checking."
    }

    /**
     * X24 (G4): the empty probe's answer before a wipe the server ordered: the waiting marks go up only when the phone
     * was not removed (`phone_revoked`), so a removed phone uploads nothing.
     */
    fun uploadBeforeWipe(probeCode: String?): Boolean = probeCode != "phone_revoked"
}
