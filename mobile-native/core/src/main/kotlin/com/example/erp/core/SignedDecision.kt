package com.example.erp.core

/*
 * A signed decision (P217, S10; owner, 11 December 2026; API.md "a signed decision" in the refusals of every verify,
 * approve and pay): from the key phone's app every verify, approve and pay carries the header
 * `X-Signed-Decision: <signed>.<signature>`, signed by the phone's own key (kind `decision`, the check-in's scheme) over
 * `{user, method, request_id, body_sha256, signed_at, clock_offset_s}`, with the one fingerprint the person gives for
 * that decision. A decision whose answer was lost, or that met no signal or a busy server, is kept in the outbox with
 * its signature and sent again by itself, unchanged, under the same request ID (MD, "automatic, no human retry"; MD,
 * 11 December 2026: an approved payment too) until it is carried out, refused for good, or `decision_resend_hours`
 * passed. This file holds the rules; the signing is the app's (`AppKey.arm`, `Decisions`), the keeping `OutboxStore`.
 *
 * Path table (one test per row in SignedDecisionTest; the app's side in DecisionsTest and OutboxStoreTest):
 *
 * | #    | Rule                                         | What the app does                                                  |
 * |------|----------------------------------------------|--------------------------------------------------------------------|
 * | SD1  | which calls are signed                       | [METHODS]: every verify, approve and pay the app makes; nothing else |
 * | SD2  | what is signed                               | [document]: base64url (no padding) of the JSON of the six fields, in |
 * |      |                                              | this order; `body_sha256` the SHA-256 hex of the exact body sent;  |
 * |      |                                              | `signed_at` the phone's clock, ISO 8601 with its zone              |
 * | SD3  | the body                                     | [body]: the arguments' JSON, keys sorted, so the same arguments are |
 * |      |                                              | always the same bytes (a resend is the same body as signed)        |
 * | SD4  | one fingerprint                              | the decision's own fingerprint question signs it; no second touch  |
 * | SD5  | a retry, a renewal, a resend                 | the same request ID and the same signature; never signed again     |
 * | SD6  | lost answer, no signal, 5xx, 429, in progress| kept ([keeps]); "Approval saved on the phone. It will send by      |
 * |      |                                              | itself." ([KEPT]); sent by itself; told [SENT] once carried out    |
 * | SD7  | past `decision_resend_hours` (default 24) or | not sent again; told [EXPIRED] (the only case a person acts again) |
 * |      | `signature_expired` on a resend              |                                                                    |
 * | SD11 | `decision_too_old` / `stale_decision` on a   | not sent again, not signed again; told [STALE]                     |
 * |      | late resend (every signed body carries the   |                                                                    |
 * |      | document's `revision` / `version` it showed) |                                                                    |
 * | SD8  | the refusals `signature_*`                   | [sentence]: plain words                                            |
 * | SD9  | `signature_used` after a carried-out request | `request_status` asked; done: the same call once more gives the    |
 * |      |                                              | first answer                                                       |
 * | SD10 | the send-only job (no session of the person) | never sends a decision ([sendOnlyMay])                             |
 * | SD12 | `signature_used` and `request_status` says   | within [USED_LOST_AFTER_MS] of the first send: kept like           |
 * |      | `not_received` (a slow first call answers the| `in_progress` (asked again later); past it ([usedLost]): closed    |
 * |      | same while it runs)                          | once, never sent again: [USED_LOST] ([USED_LOST_CODE])             |
 * | SD13 | a decision page opened again while the       | [holds]: [KEPT] and no button (every decision screen, as the       |
 * |      | outbox still keeps its signed decision       | approval page)                                                     |
 */
object SignedDecision {
    const val HEADER = "X-Signed-Decision"

    /** SD2: what the phone's key signs before the document's bytes (AppKey `Purpose.DECISION`; the server's `message`). */
    const val PREFIX = "unformat-decision-v1\n"

    private const val HR = "erpnext_drive_integrations.custom_hr.api."

    /**
     * SD1: every verify, approve and pay the app calls (API.md "Refusals of every verify, approve and pay"; the zone
     * decisions of S8; the admin's changes from the phone, AdminPhone.CHANGES, and the receiver changes, which the
     * server guards as approvals, b113). `team_request_decide`: the team request page (R8, core `TeamDecisions`).
     */
    val METHODS: Set<String> = setOf(
        Approvals.VERIFY, Approvals.REVIEW, Approvals.HR_CONFIRM, SheetReview.METHOD, Exceptions.REVIEW, Exceptions.RECORD_DAY, HR + "team_request_decide",
        OtherApprovals.DECIDE, ApprovalDocument.AMEND, FaceRegistration.DECIDE, FaceQueue.RESOLVE, FaceQueue.REJECT, Presence.DECIDE,
        AdminLists.LIFT, AdminLists.BLOCK, AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE, Sessions.TABLET_ALLOW, NumberCheck.IN_PERSON,
        SignupChecks.CONFIRM, SignupChecks.APPROVE, SignupChecks.REFUSE, SignupChecks.CONFIRM_REKEY, SignupChecks.REKEY_UNDO,
        Zones.SETTINGS, Zones.DECIDE, Zones.RETIRE, Zones.CIRCLE,
        // b108: joining the company network is signed too; a signature counts once, so it is never sent again (a new
        // request ID and a new fingerprint instead, core PrivateNetwork.asks).
        PrivateNetwork.JOIN_CALL,
    ) + AdminPhone.CHANGES + HrWrites.CHANGES + HrRequests.CHANGES

    /**
     * SD6: the zone calls keep no request ID on the server (a resend could do them twice): signed, never kept to send
     * again; their own screen says what to do.
     */
    private val NOT_RESENT = setOf(Zones.SETTINGS, Zones.DECIDE, Zones.RETIRE, Zones.CIRCLE, PrivateNetwork.JOIN_CALL)

    fun signs(method: String): Boolean = method in METHODS

    fun resends(method: String): Boolean = method in METHODS && method !in NOT_RESENT

    /** SD7: how long a kept decision is sent again: the start answer's `decision_resend_hours` (B72, default 24). */
    const val RESEND_HOURS = 24
    const val RESEND_MS = RESEND_HOURS * 3_600_000L

    fun resendMs(settings: AppSettings): Long = settings.decisionResendHours * 3_600_000L

    /** SD3: the exact body: the arguments' JSON with sorted keys (core [Attendance.json]). */
    fun body(args: Map<String, String?>): String = Attendance.json(args.toSortedMap())

    /** SD2: SHA-256 hex of the body's UTF-8 bytes, as the server hashes the raw body. */
    fun digest(body: String): String =
        java.security.MessageDigest.getInstance("SHA-256").digest(body.toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it) }

    /** SD2: the phone's clock at [atMs], ISO 8601 with [zone]'s offset, to the second. */
    fun signedAt(atMs: Long, zone: java.time.ZoneId): String = java.time.format.DateTimeFormatter.ISO_OFFSET_DATE_TIME.format(
        java.time.OffsetDateTime.ofInstant(java.time.Instant.ofEpochMilli(atMs), zone).truncatedTo(java.time.temporal.ChronoUnit.SECONDS),
    )

    /** SD2: the signed document (base64url without padding of the JSON), the six fields in this order; no offset known: left out. */
    fun document(user: String, method: String, requestId: String, body: String, signedAt: String, clockOffsetS: Long?): String {
        val fields = linkedMapOf<String, Any?>("user" to user, "method" to method, "request_id" to requestId, "body_sha256" to digest(body), "signed_at" to signedAt)
        if (clockOffsetS != null) fields["clock_offset_s"] = clockOffsetS
        return B64URL.encodeToString(Attendance.json(fields).toByteArray(Charsets.UTF_8))
    }

    /** SD2: the header's value, only base64url and the dot between them. */
    fun header(document: String, signature: ByteArray): String = "$document.${B64URL.encodeToString(signature)}"

    private val B64URL = java.util.Base64.getUrlEncoder().withoutPadding()

    /** SD6: an answer after which the decision is kept and sent again by itself. Not a refusal the server named, not "not safe". */
    fun keeps(reply: Reply): Boolean = when (reply) {
        is Reply.NoConnection -> true
        is Reply.Unsafe -> false
        is Reply.Answer -> reply.status in 500..599 || reply.status == 429 || reply.fields["code"] == "in_progress"
    }

    /** SD9. */
    const val USED = "signature_used"

    /**
     * SD12 (b99, cleanup 3.62 b): the phone's own code when `signature_used` came and `request_status` says the request
     * never arrived: its signature was spent elsewhere, so the same request can never pass. Closed once, never resent.
     */
    const val USED_LOST_CODE = "signature_used_lost"
    const val USED_LOST = "This approval was not carried out. Open it again and decide again."

    /**
     * SD12: how long after the first send `not_received` may still be a slow first call (the server's own
     * `ABANDONED_AFTER` is 10 minutes in request_log.py; 15 to be safe).
     */
    const val USED_LOST_AFTER_MS = 15 * 60_000L

    /**
     * SD12: the pair closes only when the kept decision [item]'s first send lies [USED_LOST_AFTER_MS] or more before
     * [now] on the wall clock corrected by the server offsets then and now ([offsetNowS], as [Outbox.deadline]), and:
     * within the same boot, on the time since boot from its [Pending.mark] too (a wall clock moved forward never closes it
     * early); after a restart (or with no mark) only when the offset now was measured in this boot and the clock not
     * changed since ([offsetAt], the rule of [Outbox.clockTrouble], cleanup 3.64 a). A boot count unknown on either side
     * (cleanup 3.64 b) or no item: never; the decision then ends at its resend window.
     */
    fun usedLost(item: Pending?, now: ClockMark, offsetNowS: Long?, offsetAt: ClockMark?): Boolean {
        item ?: return false
        val at = item.mark
        if (now.boot < 0 || (at != null && at.boot < 0)) return false
        val then = item.offsetS ?: offsetNowS ?: 0
        val made = item.madeAt + (then - (offsetNowS ?: then)) * 1000
        if (now.wallMs - made < USED_LOST_AFTER_MS) return false
        if (at != null && at.boot == now.boot) return now.sinceBootMs - at.sinceBootMs >= USED_LOST_AFTER_MS
        return offsetNowS != null && Outbox.clockTrouble(offsetAt, now) == null
    }

    /**
     * SD13 (b99, cleanup 3.62 a): the outbox still keeps a signed decision by one of [methods] on the document [value]
     * (its argument [arg]): the page says [KEPT] and offers no decision.
     */
    fun holds(items: List<Pending>, methods: Set<String>, value: String?, arg: String = "name"): Boolean =
        value != null && items.any { it.decision != null && it.method in methods && it.args[arg] == value }

    /** SD7: `signature_expired` on a resend (the server no longer takes the first signature). */
    const val EXPIRED_CODE = "signature_expired"

    /** SD11: a late resend the server cannot compare (no revision in the body) or whose document changed since. */
    val STALE_CODES = setOf("decision_too_old", "stale_decision")

    /** SD8: the refusals of the signature in plain words; null for any other code. */
    fun sentence(code: String?): String? = when (code) {
        "signature_needed" -> "This phone could not sign it with its own key. Nothing was decided. Do it again in this app on your key phone."
        NOT_SIGNED_CODE -> NOT_SIGNED
        "signature_invalid" -> "The phone's signature could not be checked. Nothing was decided. Sign in again on this phone, then do it again."
        "signature_mismatch" -> "What was sent differs from what you approved. Nothing was decided. Do it again."
        EXPIRED_CODE -> EXPIRED
        in STALE_CODES -> STALE
        USED -> "This approval is still being carried out. Wait a moment; the list is read again."
        USED_LOST_CODE -> USED_LOST
        else -> null
    }

    /** SD4: the phone's own answer when its key did not sign; nothing was sent (never a server code). */
    const val NOT_SIGNED_CODE = "phone_not_signed"
    const val NOT_SIGNED_STATUS = 409
    const val NOT_SIGNED = "This phone could not sign it. Nothing was sent. Do it again; if this comes again, restart the phone."

    /** SD6. */
    const val KEPT = "Approval saved on the phone. It will send by itself."

    /** SD6: told once the outbox sent it and the server carried it out. */
    const val SENT = "Approval sent."

    /** SD7. */
    const val EXPIRED = "This approval could not be sent in time. Please approve again."

    /** SD11: never signed again by itself; the person opens it and decides again. */
    const val STALE = "This approval could not be sent in time. Open it again and decide again."

    /** What a kept decision is called in the outbox's lines. */
    const val WHAT = "Approval"

    /** SD10: the send-only job (no session of the person) never sends a decision. */
    fun sendOnlyMay(item: Pending): Boolean = item.decision == null
}
