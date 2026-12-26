package com.example.erp.core

/*
 * Sending finished entries while the phone is locked or the app is closed (BG-1; owner, 6 December 2026, #225; the owner's
 * contract 4aec240c266b, API.md "Sending while
 * the phone is locked"). A platform job sends the outbox's own items with a send-only token, sealed with a second
 * hardware key that needs no fingerprint (app `SendSafe`, `SendJob`). It shows, reads, downloads and decides nothing.
 * This file holds the rules; the app carries them out.
 *
 * Path table (one test per row in BackgroundSendTest; the app's side in SendSafeTest and SendJobTest):
 *
 * | #   | Rule                                        | What the app does                                                    |
 * |-----|---------------------------------------------|----------------------------------------------------------------------|
 * | J0  | what is copied (MD, 11 Dec 2026)            | every item the outbox keeps, exactly as it sends it (photos too),    |
 * |     |                                             | only while it waits; gone the moment it is settled or too old        |
 * | J2  | only the calls the token takes              | `self_check_in` and `self_check_out` with `offline: true`,           |
 * |     |                                             | `self_correct`, task `add` for the person themselves without a chat  |
 * |     |                                             | message, task `act` `start` / `wait` / `done` on the person's own    |
 * |     |                                             | task, the team's `face_sync`; anything else (an online check-in,     |
 * |     |                                             | `save_capture`) is copied but waits for the open app                 |
 * | J20 | a team mark (`face_sync`)                   | sent under its request ID; taken: the open app sends it again under  |
 * |     |                                             | the same ID at its next opening to read the first answer (TM-S3);    |
 * |     |                                             | refused: left to the open app; too old: its copy goes                |
 * | J3  | another person's item                       | never sent by the job                                                |
 * | J18 | an own check-in or check-out made online    | waits for the open app (the token takes only offline ones)           |
 * | L3  | a late save without its late signature      | waits for the open app (the session needs none)                      |
 * | L7  | the late signature's fingerprint (b97)      | the save's one fingerprint signs the late document                   |
 * |     |                                             | (app `askSigned`, through MainActivity's one guard):                 |
 * |     |                                             | an offline check-out, a task `add` or own step; a                    |
 * |     |                                             | key that cannot sign: the plain question, no late                    |
 * |     |                                             | signature (L3); never two questions. No screen makes                 |
 * |     |                                             | a correction (C3)                                                    |
 * | L2  | the late signature's document (BG-S6)       | every field sent but `signed`, `signature`, the two late fields and  |
 * |     |                                             | `photo`; plus `photo_sha256` (null without a photo), `user`,         |
 * |     |                                             | `request_id` and the save time; base64url of its UTF-8 JSON; the key |
 * |     |                                             | signs `<prefix>\n` + those bytes; no `request_id` or time: none      |
 * | J5  | an item sent once (`tried`)                 | `request_status` first: done: told; in progress: waits; not          |
 * |     |                                             | received: sent unchanged                                             |
 * | J6  | saved, a repeat                             | answered "sent" for the next unlock, removed                         |
 * | J7  | refused by a rule                           | answered with its code (never the server's words), removed           |
 * | J8  | in progress, a server failure, no answer    | kept; asked again later (the job is planned again)                   |
 * | J9  | `send_token_invalid`, `phone_only`,         | the token and every copy are deleted; nothing more in the background;|
 * |     | `key_suspended`, 401, a redirect            | the sealed items wait for the open app, which asks for a new token   |
 * | B1  | no token held for the person                | nothing is copied (copies exist only while a token is held)          |
 * | L6  | `signature_needed`, `_invalid`, `_mismatch`,| its copy goes; the open app sends its sealed item (with the session) |
 * |     | `send_only`                                 |                                                                      |
 * | J19 | `key_check_unavailable`                     | kept; asked again later                                              |
 * | J10 | too old (Outbox I8), judged first, by the   | not sent; its copy goes for good, the open app decides (never        |
 * |     | copy's time plus the time since boot        | answered "too old" by the job)                                       |
 * | J11 | a copy made before a restart (another or an | its copy goes, not for good: the open app copies it again with its   |
 * |     | unknown boot count), or without its clocks  | clocks then                                                          |
 * | R1  | a copy the job dropped for good             | never copied again until its item is settled (recheck of 04e0ff7d)   |
 * | N1  | the token: issued to the open app           | kept only a readable answer: the token (16 to 200 of base64url), the |
 * |     |                                             | header named as ours; issued again after a day or for another person |
 * | U1  | the next unlock                             | each answer becomes the told line the open app would have shown      |
 */

/** BG-6 (the owner, 6 Dec): a late save's kind, its signature's first line, and the field that says when it was saved. */
enum class LateSave(val prefix: String, val time: String) {
    SELF_CORRECT("unformat-late-self-correct-v1\n", "made_at"),
    SELF_CHECK_OUT("unformat-late-self-check-out-v1\n", "device_captured_at"),
    TASK_ADD("unformat-late-task-add-v1\n", "made_at"),
    TASK_ACT("unformat-late-task-act-v1\n", "made_at"),
}

/** N1: the send-only token as kept, for [user], issued at [issuedAtMs] (the phone's clock). */
data class SendToken(val token: String, val user: String, val issuedAtMs: Long)

/** U1: what the job learnt about one item, kept (sealed) until the next unlock. */
data class JobAnswer(val id: String, val kind: Kind, val outcome: Outcome? = null, val code: String? = null) {
    enum class Kind { ANSWERED, HAD_IT, SENT }
}

/** How one pass of the job ended. */
enum class PassEnd {
    /** Nothing more it may send now. */
    DONE,

    /** Something waits for an answer or a connection: the job is planned again. */
    AGAIN,

    /** J9: the token is no longer taken. */
    TOKEN_ENDED,

    /** The store could not be written: nothing more is sent this time. */
    STOPPED,
}

object BackgroundSend {
    private const val HR = "erpnext_drive_integrations.custom_hr.api."

    /** The header that carries the token, alone (no `Authorization`, no cookie). */
    const val HEADER = "X-Unformat-Send-Token"
    const val ISSUE = HR + "send_token_issue"
    const val REVOKE = HR + "send_token_revoke"
    const val SELF_CORRECT = HR + "self_correct"
    const val LATE_SIGNED = "late_signed"
    const val LATE_SIGNATURE = "late_signature"

    /** N1: a token is asked for again after this long, at an unlocked start (it lives `late_save_max_days`). */
    const val REISSUE_MS = 86_400_000L

    /** API.md: `late_signed` is at most this many bytes. */
    private const val MOST_LATE_BYTES = 8192

    private val OWN_STEPS = setOf("start", "wait", "done")
    private val TOKEN_ENDED = setOf("send_token_invalid", "phone_only", "key_suspended")
    private val OPEN_APP_ONLY = setOf("send_only", "signature_needed", "signature_invalid", "signature_mismatch")
    private const val KEY_CHECK_LATER = "key_check_unavailable"

    /** L2: the late save of [method] (with a task's [action]); null: not a late save. */
    fun late(method: String, action: String? = null): LateSave? = when {
        method == SELF_CORRECT -> LateSave.SELF_CORRECT
        method == Attendance.CHECK_OUT -> LateSave.SELF_CHECK_OUT
        method == Tasks.ADD -> LateSave.TASK_ADD
        method == Tasks.ACT && action in OWN_STEPS -> LateSave.TASK_ACT
        else -> null
    }

    /**
     * L2: `late_signed` for the call about to be kept ([sent]: exactly the fields it sends, typed as sent), of [user].
     * Null without a `request_id` or a save time, with a photo whose hash cannot be made, or past the size limit:
     * nothing is signed, and the item waits for the open app.
     */
    fun lateSigned(kind: LateSave, sent: Map<String, Any?>, user: String): String? {
        if ((sent["request_id"] as? String).isNullOrEmpty() || sent[kind.time] == null || user.isEmpty()) return null
        val photo = sent["photo"]
        val hash = if (photo == null) null else (photo as? String)?.let(Attendance::photoSha256) ?: return null
        val document = sent.filterKeys { it !in UNSIGNED } + mapOf("photo_sha256" to hash, "user" to user)
        val bytes = Attendance.json(document).toByteArray(Charsets.UTF_8)
        if (bytes.size > MOST_LATE_BYTES) return null
        return B64URL.encodeToString(bytes)
    }

    /** L2: the two fields that go with the call (in the payload for the attendance calls, as arguments for the task calls). */
    fun lateFields(signed: String, signature: ByteArray): Map<String, String> = mapOf(LATE_SIGNED to signed, LATE_SIGNATURE to B64URL.encodeToString(signature))

    private val UNSIGNED = setOf("signed", "signature", LATE_SIGNED, LATE_SIGNATURE, "photo")
    private val B64URL = java.util.Base64.getUrlEncoder().withoutPadding()

    /** J2, J3, J18, L3: the job may send [item] with [user]'s token. */
    fun may(item: Pending, user: String): Boolean {
        // A kept proof photo is only its file's name here (app `ProofPhotos`, sealed with the fingerprint): never sendable.
        if (item.user != user || item.online || "photo_file" in item.args) return false
        // SD10 (b95): a signed decision goes only with the person's own session, never with the send-only token.
        if (!SignedDecision.sendOnlyMay(item)) return false
        val payload = item.args["payload"].orEmpty()
        val offline = "\"offline\":true" in payload
        val lateInPayload = "\"$LATE_SIGNED\":\"" in payload && "\"$LATE_SIGNATURE\":\"" in payload
        val lateInArgs = !item.args[LATE_SIGNED].isNullOrEmpty() && !item.args[LATE_SIGNATURE].isNullOrEmpty()
        return when (item.method) {
            Attendance.CHECK_IN -> offline
            Attendance.CHECK_OUT -> offline && lateInPayload
            SELF_CORRECT -> lateInPayload
            Tasks.ADD -> lateInArgs && item.args["responsible"] == user && item.args["chat_room"].isNullOrEmpty() && item.args["chat_event"].isNullOrEmpty()
            Tasks.ACT -> lateInArgs && item.own && item.args["action"] in OWN_STEPS
            // J20: its sync as kept (`captures`), never only a capture's ID.
            TeamOffline.SYNC -> !item.args["captures"].isNullOrEmpty()
            else -> false
        }
    }

    /** J9, L6, J19: what a refusal under the token means beside the outbox's own reading; null: [Outbox.settle] decides. */
    enum class Step { TOKEN_ENDED, OPEN_APP_ONLY, LATER }

    fun step(outcome: Outcome?, code: String?): Step? = when {
        code in TOKEN_ENDED || outcome == Outcome.NOT_SIGNED_IN -> Step.TOKEN_ENDED
        code in OPEN_APP_ONLY -> Step.OPEN_APP_ONLY
        code == KEY_CHECK_LATER -> Step.LATER
        else -> null
    }

    /**
     * J10, J11: the time to judge [item]'s age by: its copy's wall time plus the time since boot since then, so a phone
     * clock moved meanwhile does not keep it young. Null after a restart, an unknown boot or without its clocks: the job
     * cannot judge it (the open app can).
     */
    fun ageNow(item: Pending, clock: ClockMark): Long? {
        val m = item.mark ?: return null
        return if (m.boot >= 0 && m.boot == clock.boot && clock.sinceBootMs >= m.sinceBootMs) m.wallMs + (clock.sinceBootMs - m.sinceBootMs) else null
    }

    /**
     * One pass over [items] for [user], through [transport] (the token's, header alone). Every copy is aged first (J10),
     * whatever else holds it. [markTried] notes an item before it leaves (false: it could not be noted, the pass stops);
     * [answer] removes an answered item and keeps its answer (its code, never the server's words); [drop] removes a copy
     * the job will not send, `forGood` (refused for good, too old, not one it may send: never copied again until its
     * item is settled) or not (J11: copied again by the open app): the open app's sealed item stays and it sends it.
     * Blocks.
     */
    fun pass(
        user: String,
        items: List<Pending>,
        transport: Transport,
        clock: ClockMark,
        offsetNowS: Long?,
        markTried: (Pending) -> Boolean,
        answer: (JobAnswer) -> Unit,
        drop: (String, Boolean) -> Unit,
    ): PassEnd {
        val held = mutableSetOf<String>()
        val keepDays = Requests.KEEP_DAYS
        var again = false
        var teamStopped = false
        for (item in Outbox.order(items, user)) {
            val now = ageNow(item, clock)
            if (now == null) {
                drop(item.id, false)
                continue
            }
            if (Outbox.tooOld(item, now, keepDays, offsetNowS)) {
                // The open app decides (its own ageing, or `request_status` first for a tried one, OB11).
                drop(item.id, true)
                continue
            }
            // Outbox I7: a document's later items wait for the one before them.
            if (item.doc in held) continue
            if (!may(item, user) || (item.method == TeamOffline.SYNC && teamStopped)) {
                drop(item.id, true)
                held += item.doc
                continue
            }
            if (item.method == TeamOffline.SYNC) {
                when (team(item, transport, markTried, answer, drop)) {
                    Team.TOKEN_ENDED -> return PassEnd.TOKEN_ENDED
                    Team.STOPPED -> return PassEnd.STOPPED
                    Team.AGAIN -> { held += item.doc; again = true }
                    // No upload from a phone the server revoked: the other team marks are not sent either.
                    Team.REVOKED -> teamStopped = true
                    Team.DONE -> Unit
                }
                continue
            }
            val codes = RefusalCodes(if (item.method == Tasks.ADD || item.method == Tasks.ACT) Tasks.okFirst(transport) else transport)
            if (item.tried) {
                // A read: never through a task's `ok` reading (its answer has no `ok`).
                val statusCodes = RefusalCodes(transport)
                val asked = java.util.UUID.randomUUID().toString()
                val reply = statusCodes.call(Requests.STATUS, Requests.statusArgs(item.id), asked)
                if (reply is Reply.NoConnection || reply is Reply.Unsafe) return PassEnd.AGAIN
                if (reply is Reply.Answer && (reply.status == 401 || reply.status in 300..399)) return PassEnd.TOKEN_ENDED
                when (step(null, statusCodes.take(asked))) {
                    Step.TOKEN_ENDED -> return PassEnd.TOKEN_ENDED
                    Step.OPEN_APP_ONLY -> { drop(item.id, true); held += item.doc; continue }
                    Step.LATER -> { held += item.doc; again = true; continue }
                    null -> Unit
                }
                // Outbox Q14: nothing is decided from an answer that cannot be read; J8: the item waits, so the job comes back.
                val status = Requests.status(reply)
                if (status == null) {
                    held += item.doc
                    again = true
                    continue
                }
                when (status.next) {
                    NextStep.TAKE_THE_FIRST_ANSWER -> { answer(JobAnswer(item.id, JobAnswer.Kind.HAD_IT)); continue }
                    NextStep.ASK_AGAIN_LATER -> { held += item.doc; again = true; continue }
                    NextStep.SEND_AGAIN_UNCHANGED -> Unit
                }
            }
            if (!markTried(item)) return PassEnd.STOPPED
            // The trace stays in this pass: the job keeps nothing a person could read.
            val result = Saver(Tracer(), codes).save(item.id, "", item.method, item.args)
            val code = codes.take(item.id)
            when (step(result.outcome, code)) {
                Step.TOKEN_ENDED -> return PassEnd.TOKEN_ENDED
                // Refused for good under the token (L6): the copy goes; the open app sends its sealed item.
                Step.OPEN_APP_ONLY -> { drop(item.id, true); held += item.doc; continue }
                Step.LATER -> { held += item.doc; again = true; continue }
                null -> Unit
            }
            when (val settled = Outbox.settle(item, result, code)) {
                // Only the code is kept under the key without a fingerprint, never the server's words.
                is Settled.Done -> answer(JobAnswer(item.id, JobAnswer.Kind.ANSWERED, result.outcome, code))
                is Settled.Keep -> {
                    if (settled.stop) return PassEnd.AGAIN
                    held += item.doc
                    // OB10: a refusal without a lasting code waits for the open app's next start answer, not the job's.
                    if (settled.soon) again = true
                }
                // Only a sender's answer (the team's); never one of these calls: left for the open app.
                is Settled.Replaced -> { drop(item.id, true); held += item.doc }
            }
        }
        return if (again) PassEnd.AGAIN else PassEnd.DONE
    }

    private enum class Team { DONE, AGAIN, TOKEN_ENDED, STOPPED, REVOKED }

    /**
     * J20: one team mark. Sent again under the same ID whether tried or not (the server answers a repeated ID with its
     * first answer, TM-S3); its answer per capture is read by the open app, which sends it again at its next opening.
     * Refused for good: its copy goes (the open app's sealed mark stays and is sent by it).
     */
    private fun team(item: Pending, transport: Transport, markTried: (Pending) -> Boolean, answer: (JobAnswer) -> Unit, drop: (String, Boolean) -> Unit): Team {
        if (!markTried(item)) return Team.STOPPED
        val reply = transport.call(TeamOffline.SYNC, item.args, item.id)
        if (reply !is Reply.Answer) return Team.AGAIN
        val code = reply.fields["code"]
        if (reply.status == 401 || reply.status in 300..399 || code in TOKEN_ENDED) return Team.TOKEN_ENDED
        return when {
            reply.status in 200..299 -> Team.DONE.also { answer(JobAnswer(item.id, JobAnswer.Kind.SENT)) }
            reply.status == 409 || reply.status == 429 || reply.status >= 500 || code == KEY_CHECK_LATER -> Team.AGAIN
            FacePhone.wipeCode(code) -> Team.REVOKED.also { drop(item.id, true) }
            else -> Team.DONE.also { drop(item.id, true) }
        }
    }

    /** U1: the told line for [answer] about [item] (with its words from the safe), exactly as the open app tells it. */
    fun told(answer: JobAnswer, item: Pending): Told = when (answer.kind) {
        JobAnswer.Kind.HAD_IT -> Told(item.id, Outbox.doneWords(item), ok = true)
        // Never told as such: the open app sends a team mark again to read its answer (OutboxStore.adoptAnswers).
        JobAnswer.Kind.SENT -> Told(item.id, "Sent: ${item.what}.", ok = true)
        JobAnswer.Kind.ANSWERED -> when (val settled = Outbox.settle(item, SaveResult(answer.outcome ?: Outcome.SERVER_FAILED, "", Trace(item.id, "", 0, emptyList())), answer.code)) {
            is Settled.Done -> settled.told
            // Never: only a final answer is kept. Said as the server's own words, never as "sent".
            is Settled.Keep, is Settled.Replaced -> Told(item.id, "Not accepted: ${item.what}.", ok = false)
        }
    }

    /**
     * N1: the token from `send_token_issue`'s answer, read strictly: 16 to 200 of base64url, and the header named as
     * this app's. Null: nothing is kept (the next unlocked start asks again).
     */
    fun issued(fields: Map<String, String?>, user: String, nowMs: Long): SendToken? {
        val token = fields["token"] ?: return null
        if (token.length !in 16..200 || !token.all { it in 'A'..'Z' || it in 'a'..'z' || it in '0'..'9' || it == '-' || it == '_' }) return null
        if (fields["header"] != HEADER || user.isEmpty()) return null
        return SendToken(token, user, nowMs)
    }

    /** N1: an unlocked start asks for a token when none is kept, it is another person's, or it is a day old (or the clock went back). */
    fun issueDue(kept: SendToken?, user: String, nowMs: Long): Boolean =
        kept == null || kept.user != user || nowMs < kept.issuedAtMs || nowMs - kept.issuedAtMs >= REISSUE_MS
}
