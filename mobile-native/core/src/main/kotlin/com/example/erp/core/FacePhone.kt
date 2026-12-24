package com.example.erp.core

import java.security.GeneralSecurityException
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/*
 * The phone's own part of on-phone face attendance (P135; API.md "On-phone (offline) face attendance"): the phone is
 * registered with a key in its secure hardware (`face_phone_challenge`, `face_phone_register`), learns at every
 * contact whether it keeps the face part (`face_phone_status`: `phone_state`, `limits`), and receives the faces of
 * its person's own sites, sealed to that key (`face_download`, P159). `face_standing` tells where one worker stands.
 * `face_phone_revoke` is HR's or the admin's call, never this phone's: a removed phone learns it from `phone_state`
 * (`wipe`) or `phone_revoked`, and wipes. Nothing here decides who gets faces: the server does, by role and site.
 *
 * Path table (one test per row in FacePhoneTest):
 *
 * | #   | What comes                                                    | What the app does                                          |
 * |-----|---------------------------------------------------------------|------------------------------------------------------------|
 * | P1  | `phone_state` and `limits` with every field right             | kept; the limits are the server's, never the app's own     |
 * | P2  | either one missing a field or with a wrong type or range      | unreadable: nothing is kept, nothing is wiped              |
 * | P3  | `wipe: true`, or `face_part: false`                           | the faces, the key and the registration go now             |
 * | P4  | no answer for `wipe_after_days` days: by the time since start | hidden and locked, nothing deleted: no face matching       |
 * |     | within one start of the phone (never less than the time      | and nothing shown until the server's next good answer,     |
 * |     | already seen); after a restart by the time proven (seen      | which unlocks (owner, 6 Dec 2026); unsent work stays.      |
 * |     | before plus the running time since), or by the network's     | Only these delete: P3 (`wipe`, `face_part: false`), P8     |
 * |     | time against the server's time of the answer                 | (`phone_revoked`, `face_part_not_granted`), registering    |
 * |     |                                                               | again (`phone_not_registered`, a lost key: the faces,      |
 * |     |                                                               | key and registration only), sign-out or another person,    |
 * |     |                                                               | deactivation, a key erase (5 misses, a new fingerprint)    |
 * | P5  | after a restart with no network time (or no server time of   | locked, nothing deleted: no face matching until the        |
 * |     | the answer), with the start count unknown, or with a start   | network's time or the server's next answer (which always   |
 * |     | count that does not fit the time last seen (set back): the   | unlocks, while the app keeps running); the clock is never  |
 * |     | phone's clock proves nothing, behind or ahead                | asked                                                      |
 * | P2a | a state whose `wipe` is true or `face_part` false, the rest   | wiped all the same: a damaged rest never keeps faces       |
 * |     | damaged                                                       |                                                            |
 * | P6  | a challenge that is not 32 bytes of Base64                    | unreadable: no key is made                                 |
 * | P7  | `face_phone_register`'s answer with the phone's record        | registered; the record's name is kept                      |
 * | P8  | `phone_revoked` (from any call)                               | the faces, the key and the registration go; "ask HR"       |
 * | P9  | `phone_not_attested` with its `attestation_code`              | its sentence; the code only for the admin's trace          |
 * | P10 | every other refusal code of these calls                      | its own plain sentence                                     |
 * | P11 | a download page with every field right                        | opened with the phone's key; its sealed data must name      |
 * |     |                                                               | this phone, version and page (`aad`)                       |
 * | P12 | an envelope or content that is damaged, of another format, or | the whole download is dropped; what the phone held stays   |
 * |     | does not fit the answer or the pages before it                |                                                            |
 * | P13 | `envelope: null` (the server's short answer: the phone state  | the phone state decides first (it must wipe); the short    |
 * |     | and limits only)                                              | answer is never read as a page                             |
 * | P14 | a template that is not 2,048 bytes of finite numbers          | unreadable (P12)                                           |
 * | P15 | a `full` download                                             | exactly its workers: every face not in it goes             |
 * | P16 | a download since the held version                             | its deletions first, then its workers replace theirs       |
 * | P17 | a download of another model than the held faces, not `full`   | dropped; the next download asks for everything             |
 * | P18 | `standing` of a worker, or `face_standing`'s answer           | kept by the worker; damaged: unreadable                    |
 * | P19 | a held set of faces (after the last page only)                | the offline marking reads it ([FaceSet])                   |
 */

/** `phone_state` in every answer to a phone. */
data class PhoneState(
    val facePart: Boolean,
    val wipe: Boolean,
    val stopMarkingAfterDays: Int,
    val wipeAfterDays: Int,
    val serverNow: String?,
    val lastContact: String?,
    val serverNowUtc: String?,
    val timeZone: String?,
    val dataEpoch: String?,
    val settingsVersion: String?,
) {
    /** P3: the phone deletes its faces now. */
    val mustWipe: Boolean get() = wipe || !facePart
}

/** `limits` in every answer to a phone: the server's numbers, used instead of anything built into the app. */
data class FaceLimits(
    val matchLine: Double,
    val matchMargin: Double,
    val resemblesFloor: Double,
    val liveOk: Double,
    val liveFloor: Double,
    val reregistrationAttempts: Int,
    val reregistrationDays: Int,
    val reregistrationMinHours: Int,
    val attemptWindowMinutes: Int,
    val picksBeforeBlock: Int,
    val failedChecksMarkByHand: Int,
    val handMarksBeforeReregistration: Int,
    val daysWithoutSyncStop: Int,
    val daysWithoutContactWipe: Int,
    val capturePerHour: Int,
    val identifyPerHour: Int,
)

/**
 * P310: the numbers the phone's own face engine uses (the app's `face/Rules.kt`, `Trial.kt`, `FaceCheck.kt`): the
 * stored face download's [FaceLimits] ([stored], set by the app's PhoneFaces whenever it keeps or reads its answer), so
 * a cold start without signal uses them too; the values fixed before P310 when none is stored. The phone follows a
 * stricter server value but never a looser one than before P310; loosening on the phone needs the MD and the owner.
 */
object FaceNumbers {
    const val MATCH_LINE = 0.45
    const val MATCH_MARGIN = 0.05
    const val RESEMBLES_FLOOR = 0.30
    const val REREGISTRATION_ATTEMPTS = 3
    const val REREGISTRATION_DAYS = 7
    const val REREGISTRATION_MIN_HOURS = 1
    const val ATTEMPT_WINDOW_MINUTES = 10

    @Volatile
    var stored: FaceLimits? = null

    /** The rules' own self-test ([asBefore]) checks the fixed values, whatever is stored. */
    private val pinned = ThreadLocal<Boolean>()
    private val limits: FaceLimits? get() = if (pinned.get() == true) null else stored

    /** [block] on this thread with the values fixed before P310 (the app's RulesCheck, whose cases are written for them). */
    fun <T> asBefore(block: () -> T): T {
        pinned.set(true)
        try {
            return block()
        } finally {
            pinned.remove()
        }
    }

    /** Recognition: a higher line is stricter (fewer faces pass), so only a higher one is followed. */
    fun matchLine(l: FaceLimits?): Double = maxOf(MATCH_LINE, l?.matchLine ?: MATCH_LINE)

    /**
     * "This face is someone else's" refusals (already registered, the wrong face again, the approval problem): there a
     * lower line is stricter (more faces refused), so only a lower one is followed.
     */
    fun sameFaceLine(l: FaceLimits?): Double = minOf(MATCH_LINE, l?.matchLine ?: MATCH_LINE)
    fun matchMargin(l: FaceLimits?): Double = maxOf(MATCH_MARGIN, l?.matchMargin ?: MATCH_MARGIN)

    /** Lowering the floor loosens (weaker scores are accepted without the PM), so only a higher one is followed, never capped below it. */
    fun resemblesFloor(l: FaceLimits?): Double = maxOf(RESEMBLES_FLOOR, l?.resemblesFloor ?: RESEMBLES_FLOOR)

    val matchLine: Double get() = matchLine(limits)
    val sameFaceLine: Double get() = sameFaceLine(limits)
    val matchMargin: Double get() = matchMargin(limits)
    val resemblesFloor: Double get() = resemblesFloor(limits)
    val reregistrationAttempts: Int get() = maxOf(REREGISTRATION_ATTEMPTS, limits?.reregistrationAttempts ?: REREGISTRATION_ATTEMPTS)

    /** Fewer days count fewer failed attempts: only a shorter window is followed. */
    val reregistrationDays: Int get() = minOf(REREGISTRATION_DAYS, limits?.reregistrationDays ?: REREGISTRATION_DAYS)
    val reregistrationMinHours: Int get() = maxOf(REREGISTRATION_MIN_HOURS, limits?.reregistrationMinHours ?: REREGISTRATION_MIN_HOURS)
    val attemptWindowMinutes: Int get() = maxOf(ATTEMPT_WINDOW_MINUTES, limits?.attemptWindowMinutes ?: ATTEMPT_WINDOW_MINUTES)
}

/** `phone_state` and `limits` together, as every answer to a phone carries them. */
data class PhoneAnswer(val state: PhoneState, val limits: FaceLimits)

/** Where one worker stands (API.md "Standing"). */
data class Standing(
    val employee: String,
    val attempts: Int,
    val attemptsNeeded: Int,
    val reregistrationOpen: Boolean,
    val nextCountsAt: String?,
    val nextCountsInMinutes: Int?,
    val reregistrationEarliestAt: String?,
    val firstAttemptAt: String?,
    val picks: Int,
    val picksLimit: Int,
    val pickBlocked: Boolean,
    val failedChecksRecent: Int,
    val failedChecksLimit: Int,
    val markByHand: Boolean,
    val handMarks: Int,
    val handMarksLimit: Int,
    val reregistrationByHandMarks: Boolean,
    val reregistrationRequested: Boolean,
)

/** One worker's face numbers: each template 512 numbers. Match against [registration] and [adaptive] together. */
class FaceWorker(val employee: String, val name: String?, val registration: List<FloatArray>, val adaptive: List<FloatArray>) {
    val templates: List<FloatArray> get() = registration + adaptive
}

/** One page of `face_download`, as the answer says it (the sealed part not opened yet). */
data class DownloadPage(
    val answer: PhoneAnswer,
    val version: Long,
    val full: Boolean,
    val next: String?,
    val modelId: String,
    val workers: Int,
    val deletions: Int,
    /** P13: null when the phone gets nothing (it must wipe, or is not allowed). */
    val envelope: Envelope?,
)

/** The sealed part of a download page (format `custom_hr.face-download.v1`), Base64 already decoded. */
class Envelope(val alg: String, val ephemeralPublicKey: ByteArray?, val wrappedKey: ByteArray?, val nonce: ByteArray, val aad: ByteArray, val ciphertext: ByteArray)

/** The opened content of one page. */
class FacePage(
    val version: Long,
    val since: Long?,
    val full: Boolean,
    val modelId: String,
    val deletions: List<String>,
    val workers: List<FaceWorker>,
    /** Null on every page but the first. */
    val standing: List<Standing>?,
    val after: String?,
    val next: String?,
)

/** P19: the faces this phone holds, after a whole download: the offline marking matches against these. */
class FaceSet(val version: Long, val modelId: String, val workers: Map<String, FaceWorker>, val standing: Map<String, Standing>)

object FacePhone {
    private const val API = "erpnext_drive_integrations.custom_hr.face_api."
    const val CHALLENGE = API + "face_phone_challenge"
    const val REGISTER = API + "face_phone_register"
    const val STATUS = API + "face_phone_status"
    const val DOWNLOAD = API + "face_download"
    const val STANDING = API + "face_standing"

    const val FORMAT = "custom_hr.face-download.v1"
    const val EC = "ECDH-ES-P256+HKDF-SHA256+A256GCM"
    const val RSA = "RSA-OAEP-256+A256GCM"
    private val HKDF_INFO = "custom_hr face download v1".toByteArray(Charsets.US_ASCII)
    const val TEMPLATE_BYTES = 2048

    /** The longest employee ID and name a held face may carry (ERPNext's own field length). */
    const val NAME_MOST = 140
    const val MOST_CERTIFICATES = 10

    // ---------- phone_state and limits (P1, P2) ----------

    private fun int(v: Any?, min: Int = 0): Int? = FaceAddon.whole(v)?.takeIf { it in min..Int.MAX_VALUE }?.toInt()
    private fun share(v: Any?): Double? = (v as? Number)?.toDouble()?.takeIf { it.isFinite() && it in 0.0..1.0 }
    private fun text(map: Map<*, *>, key: String): String? = map[key] as? String

    /** True when [key] is absent, null or text: an optional text field. */
    private fun textOrNull(map: Map<*, *>, key: String) = map[key] == null || map[key] is String

    fun state(value: Any?): PhoneState? {
        val m = value as? Map<*, *> ?: return null
        // As the owner's `answer_state` sends them (ead47fb): `server_now` and `last_contact` as str(datetime) (the latter null
        // before a first contact), `server_now_utc` ISO 8601, `time_zone` text or null, `data_epoch` and
        // `settings_version` whole numbers (handshake.data_epoch, app_settings.settings_version). Kept as text.
        val optional = listOf("server_now", "last_contact", "server_now_utc", "time_zone")
        if (!optional.all { textOrNull(m, it) }) return null
        fun number(key: String): String? = m[key]?.let { v -> if (v is String) v else FaceAddon.whole(v)?.toString() }
        if ((m["settings_version"] != null && number("settings_version") == null) || (m["data_epoch"] != null && number("data_epoch") == null)) return null
        val settings = number("settings_version")
        return PhoneState(
            facePart = m["face_part"] as? Boolean ?: return null,
            wipe = m["wipe"] as? Boolean ?: return null,
            stopMarkingAfterDays = int(m["stop_marking_after_days"], 1) ?: return null,
            wipeAfterDays = int(m["wipe_after_days"], 1) ?: return null,
            serverNow = text(m, "server_now"), lastContact = text(m, "last_contact"), serverNowUtc = text(m, "server_now_utc"),
            timeZone = text(m, "time_zone"), dataEpoch = number("data_epoch"), settingsVersion = settings,
        )
    }

    fun limits(value: Any?): FaceLimits? {
        val m = value as? Map<*, *> ?: return null
        return FaceLimits(
            matchLine = share(m["match_line"]) ?: return null,
            matchMargin = share(m["match_margin"]) ?: return null,
            resemblesFloor = share(m["resembles_floor"]) ?: return null,
            liveOk = share(m["live_ok"]) ?: return null,
            liveFloor = share(m["live_floor"]) ?: return null,
            reregistrationAttempts = int(m["reregistration_attempts"], 1) ?: return null,
            reregistrationDays = int(m["reregistration_days"], 1) ?: return null,
            reregistrationMinHours = int(m["reregistration_min_hours"]) ?: return null,
            attemptWindowMinutes = int(m["attempt_window_minutes"], 1) ?: return null,
            picksBeforeBlock = int(m["picks_before_block"], 1) ?: return null,
            failedChecksMarkByHand = int(m["failed_checks_mark_by_hand"], 1) ?: return null,
            handMarksBeforeReregistration = int(m["hand_marks_before_reregistration"], 1) ?: return null,
            daysWithoutSyncStop = int(m["days_without_sync_stop"], 1) ?: return null,
            daysWithoutContactWipe = int(m["days_without_contact_wipe"], 1) ?: return null,
            capturePerHour = int(m["capture_per_hour"], 1) ?: return null,
            identifyPerHour = int(m["identify_per_hour"], 1) ?: return null,
        )
    }

    /**
     * P1, P2: `phone_state` and `limits` of an answer as the connection hands it on (every top-level field as text;
     * [json] turns a JSON object's text into plain values, see [FaceAddon.manifest]); null when either is damaged.
     */
    fun answer(fields: Map<String, String?>, json: (String) -> Any?): PhoneAnswer? {
        val state = state(fields["phone_state"]?.let(json)) ?: return null
        val limits = limits(fields["limits"]?.let(json)) ?: return null
        return PhoneAnswer(state, limits)
    }

    /** P4: the last answer is as old as the limit (locked, not deleted). Only a proven or trusted time comes here. */
    fun contactTooOld(sinceMs: Long, days: Int): Boolean = sinceMs >= days * 86_400_000L

    /**
     * [ms]: the time since the last answer, proven or trusted. [locked]: only the proven part; no trusted "now" (P5).
     * [oneStart]: counted within the answer's own start of the phone; false once that start is over (or not known).
     */
    class Since(val ms: Long, val locked: Boolean, val oneStart: Boolean = false)

    /**
     * P4, P5: how long since the last answer. The phone's own clock is never asked: behind or ahead, it proves nothing.
     * - Within one start of the phone the time since start decides, and never less than the time already seen. It is
     *   one start only when [bootThen] equals [bootNow] (both known) AND the last check was in it too ([seenBoot] equals
     *   [bootNow], [upNow] not before [seenUp]): the start count alone can be set back (adb), so it is never believed
     *   against a check that saw another start (SF-1).
     * - Otherwise (a restart, or a start count unknown, -1): the time proven is [seenMs] (kept at every check, at the
     *   start [seenBoot] and the running time [seenUp]; when nothing was seen yet, the answer's own) plus the running
     *   time since: `upNow - seenUp` in the same start, [upNow] after another restart. It only ever counts too little.
     * - A trusted "now" is the network's time ([netNow], asked only here) against the server's own time of the answer
     *   ([anchorMs]); with both, the larger of that and the time proven decides. Without either: [Since.locked], and
     *   only the time proven counts towards the limit, so nothing is locked early by a clock.
     */
    fun sinceAnswer(upThen: Long, bootThen: Int, upNow: Long, bootNow: Int, seenMs: Long, seenBoot: Int, seenUp: Long, anchorMs: Long?, netNow: () -> Long?): Since {
        if (bootThen >= 0 && bootThen == bootNow && upNow >= upThen && seenBoot == bootNow && upNow >= seenUp) {
            return Since(maxOf(upNow - upThen, seenMs + (upNow - seenUp)), false, oneStart = true)
        }
        val ran = if ((seenBoot == bootNow || seenBoot < 0 || bootNow < 0) && upNow >= seenUp) upNow - seenUp else upNow
        val proven = seenMs + ran
        val net = anchorMs?.let { netNow() } ?: return Since(proven, true)
        return Since(maxOf(net - anchorMs, proven), false)
    }

    /**
     * `server_now_utc` (ISO 8601 with its offset) in milliseconds; null when absent, not such a time, or implausible:
     * one rule for the server's time in the whole app ([SignIn.serverTimeMs], 2020 to 2200).
     */
    fun utcMs(text: String?): Long? = SignIn.serverTimeMs(text)

    /** P2a: the state says wipe, whatever else of the answer is damaged. */
    fun saysWipe(fields: Map<String, String?>, json: (String) -> Any?): Boolean {
        val m = fields["phone_state"]?.let(json) as? Map<*, *> ?: return false
        return m["wipe"] == true || m["face_part"] == false
    }

    // ---------- registration (P6 to P10) ----------

    fun deviceArgs(deviceId: String): Map<String, String?> = mapOf("device_id" to deviceId)

    /** P6: the challenge's 32 bytes, or null. */
    fun challenge(fields: Map<String, String?>): ByteArray? {
        val text = fields["challenge"] ?: return null
        if ((FaceAddon.count(fields["expires_in_s"]) ?: 0) < 1) return null
        return bytes(text)?.takeIf { it.size == 32 }
    }

    /** `face_phone_register`'s arguments: the chain leaf first, each certificate Base64 DER; null for a chain out of range. */
    fun registerArgs(deviceId: String, chain: List<ByteArray>, requestId: String): Map<String, String?>? {
        if (chain.isEmpty() || chain.size > MOST_CERTIFICATES || chain.any { it.isEmpty() } || !Requests.valid(requestId) || !Requests.valid(deviceId)) return null
        val list = chain.joinToString(",", "[", "]") { "\"" + Base64.getEncoder().encodeToString(it) + "\"" }
        return mapOf("device_id" to deviceId, "chain" to list, "request_id" to requestId)
    }

    /** P7: the phone's record name and its state, or null. */
    fun registered(fields: Map<String, String?>, json: (String) -> Any?): Pair<String, PhoneAnswer>? {
        val phone = fields["phone"]?.takeIf { it.isNotBlank() } ?: return null
        return phone to (answer(fields, json) ?: return null)
    }

    /** P8: refusals after which the phone keeps no face data. */
    fun wipeCode(code: String?): Boolean = code == "phone_revoked" || code == "face_part_not_granted"

    const val REVOKED = "HR or the admin removed face work from this phone. Its faces were deleted. Ask HR if this is wrong."
    const val ROLE_GONE = "Your role no longer uses face work. The faces on this phone were deleted."
    const val UNREADABLE = "The answer about this phone could not be read. Nothing was changed. Try again later."
    const val NO_CONNECTION = "No connection. The phone check runs again at the next start with signal."

    /** P8 to P10: the plain sentence of a refusal of the phone calls. [attestation] is never shown, only traced. */
    fun refusal(code: String?): String = Requests.sentence(code) ?: when (code) {
        "phone_revoked" -> REVOKED
        "face_part_not_granted" -> ROLE_GONE
        "phone_not_attested" -> "This phone did not pass the hardware check (it needs to be a locked, unmodified phone). It cannot do face work. Ask your admin."
        "phone_key_unsupported" -> "This phone's secure chip cannot receive the faces. It cannot do face work. Ask your admin."
        "phone_not_registered" -> "This phone is not registered for face work yet. It registers again at the next start."
        "challenge_expired" -> "The phone check took too long. It runs again at the next start."
        "attestation_not_configured" -> "The company system is not set up to check phones yet. Ask your admin."
        "attestation_list_stale" -> "The company system cannot check phones right now. The admin is told. Try again later."
        "not_allowed" -> "You may not do this. Ask your admin."
        "limit_reached" -> "Too many tries in the last hour. Try again later."
        else -> "The company system could not take this now. Try again later."
    }

    // ---------- the download (P11 to P17) ----------

    /** The first page's arguments ([since] the version held, 0 for everything), then each next one's. */
    fun downloadArgs(deviceId: String, since: Long, after: String? = null, version: Long? = null): Map<String, String?> =
        mapOf("device_id" to deviceId, "since" to since.toString()) +
            (if (after != null) mapOf("after" to after, "version" to version.toString()) else emptyMap())

    /** Standard Base64 with padding; null for anything else. */
    fun bytes(text: String): ByteArray? = try {
        Base64.getDecoder().decode(text).takeIf { text.length % 4 == 0 }
    } catch (e: IllegalArgumentException) {
        null
    }

    /** P11 to P13: one page's answer as plain values; null when damaged. */
    fun page(fields: Map<String, String?>, json: (String) -> Any?): DownloadPage? {
        val answer = answer(fields, json) ?: return null
        if (!fields.containsKey("envelope") || !fields.containsKey("next")) return null
        val envelope = fields["envelope"]?.let { envelope(json(it)) ?: return null }
        val next = fields["next"]
        if (next != null && next.isEmpty()) return null
        return DownloadPage(
            answer = answer,
            version = FaceAddon.count(fields["version"]) ?: return null,
            full = FaceAddon.flag(fields["full"]) ?: return null,
            next = next,
            modelId = fields["model_id"]?.takeIf { it.isNotEmpty() } ?: return null,
            workers = FaceAddon.count(fields["workers"])?.takeIf { it <= Int.MAX_VALUE }?.toInt() ?: return null,
            deletions = FaceAddon.count(fields["deletions"])?.takeIf { it <= Int.MAX_VALUE }?.toInt() ?: return null,
            envelope = envelope,
        )
    }

    /** P12: the sealed part; null for a damaged one or another format. */
    fun envelope(value: Any?): Envelope? {
        val m = value as? Map<*, *> ?: return null
        if (m["format"] != FORMAT) return null
        fun b(key: String) = (m[key] as? String)?.let(::bytes)
        val alg = m["alg"] as? String ?: return null
        val nonce = b("nonce")?.takeIf { it.size == 12 } ?: return null
        val aad = b("aad") ?: return null
        val ciphertext = b("ciphertext")?.takeIf { it.size >= 16 } ?: return null
        return when (alg) {
            EC -> Envelope(alg, b("ephemeral_public_key")?.takeIf { it.isNotEmpty() } ?: return null, null, nonce, aad, ciphertext)
            RSA -> Envelope(alg, null, b("wrapped_key")?.takeIf { it.isNotEmpty() } ?: return null, nonce, aad, ciphertext)
            else -> null
        }
    }

    /** P11: what `aad` must say for this phone's page: the format, the phone's record, the version and the page. */
    fun aad(phone: String, version: Long, after: String?): ByteArray = "$FORMAT|$phone|$version|${after.orEmpty()}".toByteArray()

    /** HKDF-SHA256 (RFC 5869) to [length] bytes; an empty [salt] is 32 zero bytes. */
    fun hkdf(secret: ByteArray, salt: ByteArray, info: ByteArray, length: Int): ByteArray {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(if (salt.isEmpty()) ByteArray(32) else salt, "HmacSHA256"))
        val prk = mac.doFinal(secret)
        mac.init(SecretKeySpec(prk, "HmacSHA256"))
        val out = java.io.ByteArrayOutputStream()
        var t = ByteArray(0)
        var i = 1
        while (out.size() < length) {
            mac.update(t)
            mac.update(info)
            mac.update(i.toByte())
            t = mac.doFinal()
            out.write(t)
            i++
        }
        return out.toByteArray().copyOf(length)
    }

    /**
     * P11, P12: the content of [envelope] for this phone's page ([aad] as [FacePhone.aad] says), opened with the phone's
     * key: [agree] gives ECDH's shared secret with the server's one-time key (EC), [unwrap] the content key (RSA). Null
     * when anything does not fit or the key cannot open it.
     */
    fun open(envelope: Envelope, aad: ByteArray, agree: (ByteArray) -> ByteArray, unwrap: (ByteArray) -> ByteArray): ByteArray? {
        if (!envelope.aad.contentEquals(aad)) return null
        return try {
            val key = when (envelope.alg) {
                EC -> hkdf(agree(envelope.ephemeralPublicKey ?: return null), ByteArray(0), HKDF_INFO, 32)
                RSA -> unwrap(envelope.wrappedKey ?: return null)
                else -> return null
            }
            if (key.size != 32) return null
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, envelope.nonce))
            cipher.updateAAD(envelope.aad)
            cipher.doFinal(envelope.ciphertext)
        } catch (e: GeneralSecurityException) {
            null
        }
    }

    /** P14: one template: Base64 of 512 little-endian float32 numbers, every one finite. */
    fun template(value: Any?): FloatArray? {
        val raw = (value as? String)?.let(::bytes)?.takeIf { it.size == TEMPLATE_BYTES } ?: return null
        val floats = FloatArray(TEMPLATE_BYTES / 4)
        java.nio.ByteBuffer.wrap(raw).order(java.nio.ByteOrder.LITTLE_ENDIAN).asFloatBuffer().get(floats)
        return floats.takeIf { f -> f.all { it.isFinite() } }
    }

    private fun templates(value: Any?): List<FloatArray>? = (value as? List<*>)?.map { template(it) ?: return null }

    /** P18: one worker's standing as plain values; null when damaged. */
    fun standing(value: Any?): Standing? {
        val m = value as? Map<*, *> ?: return null
        if (!listOf("next_counts_at", "reregistration_earliest_at", "first_attempt_at").all { textOrNull(m, it) }) return null
        val inMinutes = m["next_counts_in_minutes"]?.let { int(it) ?: return null }
        return Standing(
            employee = (m["employee"] as? String)?.takeIf { it.isNotEmpty() } ?: return null,
            attempts = int(m["attempts"]) ?: return null,
            attemptsNeeded = int(m["attempts_needed"]) ?: return null,
            reregistrationOpen = m["reregistration_open"] as? Boolean ?: return null,
            nextCountsAt = text(m, "next_counts_at"),
            nextCountsInMinutes = inMinutes,
            reregistrationEarliestAt = text(m, "reregistration_earliest_at"),
            firstAttemptAt = text(m, "first_attempt_at"),
            picks = int(m["picks"]) ?: return null,
            picksLimit = int(m["picks_limit"]) ?: return null,
            pickBlocked = m["pick_blocked"] as? Boolean ?: return null,
            failedChecksRecent = int(m["failed_checks_recent"]) ?: return null,
            failedChecksLimit = int(m["failed_checks_limit"]) ?: return null,
            markByHand = m["mark_by_hand"] as? Boolean ?: return null,
            handMarks = int(m["hand_marks"]) ?: return null,
            handMarksLimit = int(m["hand_marks_limit"]) ?: return null,
            reregistrationByHandMarks = m["reregistration_by_hand_marks"] as? Boolean ?: return null,
            reregistrationRequested = m["reregistration_requested"] as? Boolean ?: return null,
        )
    }

    /** P12, P14: the opened content of a page as plain values; null when damaged. */
    fun content(value: Map<String, Any?>): FacePage? {
        val workers = (value["workers"] as? List<*>)?.map { w ->
            val m = w as? Map<*, *> ?: return null
            if (!textOrNull(m, "employee_name")) return null
            // At most 140 each, as the server's fields: the phone keeps them (core HeldFaces), never a text of any length.
            FaceWorker(
                employee = (m["employee"] as? String)?.takeIf { it.isNotEmpty() && it.length <= NAME_MOST } ?: return null,
                name = text(m, "employee_name")?.also { if (it.length > NAME_MOST) return null },
                registration = templates(m["registration"]) ?: return null,
                adaptive = templates(m["adaptive"]) ?: return null,
            )
        } ?: return null
        val deletions = (value["deletions"] as? List<*>)?.map { (it as? String)?.takeIf { e -> e.isNotEmpty() } ?: return null } ?: return null
        val standing = value["standing"]?.let { s -> (s as? List<*>)?.map { standing(it) ?: return null } ?: return null }
        if (!textOrNull(value, "after") || !textOrNull(value, "next")) return null
        val since = value["since"]?.let { FaceAddon.whole(it) ?: return null }
        if (workers.map { it.employee }.toSet().size != workers.size) return null
        return FacePage(
            version = FaceAddon.whole(value["version"])?.takeIf { it >= 0 } ?: return null,
            since = since,
            full = value["full"] as? Boolean ?: return null,
            modelId = (value["model_id"] as? String)?.takeIf { it.isNotEmpty() } ?: return null,
            deletions = deletions,
            workers = workers,
            standing = standing,
            after = text(value, "after")?.takeIf { it.isNotEmpty() },
            next = text(value, "next")?.takeIf { it.isNotEmpty() },
        )
    }

    /**
     * P12: a next page is asked only after the one before (the server's order), so a `next` that does not move on
     * stops. Compared without case until the owner says how the database orders employee IDs (MariaDB's default order
     * ignores case; asked 2 Dec): two IDs that differ only in case stop the download, never loop it.
     */
    fun movesOn(after: String?, next: String): Boolean = after == null || next.compareTo(after, ignoreCase = true) > 0

    /**
     * P12: [page] (opened) fits its answer [answer], the page asked ([after]) and the first page of the download
     * ([first], null for the first page itself): the same version, kind and model; deletions and standing on the first
     * page only.
     */
    fun fits(page: FacePage, answer: DownloadPage, after: String?, first: FacePage?): Boolean =
        page.version == answer.version && page.full == answer.full && page.modelId == answer.modelId &&
            page.next == answer.next && page.after == after && page.workers.size == answer.workers &&
            page.deletions.size == answer.deletions &&
            (if (first == null) page.standing != null else page.version == first.version && page.full == first.full &&
                page.modelId == first.modelId && page.deletions.isEmpty() && page.standing == null)

    private val STANDING_COUNTS = setOf("attempts", "attempts_needed", "next_counts_in_minutes", "picks", "picks_limit", "failed_checks_recent", "failed_checks_limit", "hand_marks", "hand_marks_limit")
    private val STANDING_FLAGS = setOf("reregistration_open", "pick_blocked", "mark_by_hand", "reregistration_by_hand_marks", "reregistration_requested")

    /** P18: `face_standing`'s answer as the connection hands it on (every field as text); null when damaged. */
    fun standingAnswer(fields: Map<String, String?>): Standing? = standing(fields.mapValues { (key, v) ->
        when {
            v == null -> null
            key in STANDING_COUNTS -> FaceAddon.count(v) ?: return null
            key in STANDING_FLAGS -> FaceAddon.flag(v) ?: return null
            else -> v
        }
    })

    /**
     * P15 to P17: the faces after a whole download of [pages] (in order), given what the phone held. Null when the
     * download cannot be applied (P17: another model, not full): the caller drops it and asks for everything.
     */
    fun apply(held: FaceSet?, pages: List<FacePage>): FaceSet? {
        val first = pages.firstOrNull() ?: return held
        val workers = if (first.full) LinkedHashMap() else {
            if (held != null && held.modelId != first.modelId) return null
            LinkedHashMap(held?.workers.orEmpty())
        }
        for (e in first.deletions) workers.remove(e)
        for (p in pages) for (w in p.workers) workers[w.employee] = w
        // Only the standing of workers this phone holds (P159: the faces of the person's own sites, a second guard).
        val standing = (first.standing?.associateBy { it.employee } ?: held?.standing.orEmpty()).filterKeys { it in workers }
        return FaceSet(first.version, first.modelId, workers, standing)
    }
}
