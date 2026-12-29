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
 * | SD6  | lost answer, no signal, 5xx, 429, in progress| kept ([keeps]); told [KEPT]; sent by itself while the app is open; |
 * |      |                                              | told [SENT] once carried out; a whole sheet by its result per      |
 * |      |                                              | entry ([SheetReview.told], S16)                                    |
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
 * | SD14 | P311: how long a decision is kept            | its kind's hours from the start answer ([DecisionWindows]); a call |
 * |      |                                              | or document type of no kind, or no table: the fewest hours         |
 * | SD15 | P311: a kind with 0 hours meets no signal, a | never kept: told [NOT_KEPT] ([onlyWithSignal]); `signature_expired`|
 * |      | lost answer, a 5xx or a 429; or is refused   | told [SIGNAL_ONLY]; still `busy` after the tries (P319): told      |
 * |      | `signature_expired`; or is still `busy`      | [BUSY_NOT_KEPT]: the app's own codes, never the server's words     |
 * | SD16 | P311: before the fingerprint                 | the page says [NEEDS_SIGNAL] or [keptFor] ([beforeDeciding])       |
 * | SD17 | `busy` (another approver at the same moment) | sent again by itself, same ID and header ([BUSY_TRIES]); then kept |
 * |      |                                              | (SD6); in the outbox kept and resent, never closed ([busy])        |
 * | SD18 | decided first by someone else, in the outbox | [decidedFirst]: the line names the document from its arguments     |
 * | SD19 | decisions kept while the app is not in front | [waitingWords]: one plain reminder, the count only; again when the |
 * |      |                                              | network returns and once before each window ends ([nextReminder]); |
 * |      |                                              | a sound only from 07:00 to 21:00 ([daytime]); a window that ended  |
 * |      |                                              | leaves the count; when all ended: [endedWords]; never of SD20's    |
 * | SD20 | a call the server refuses when it arrives    | [NO_LATE], the server's own list (API.md "No late resend"); kept   |
 * |      | late (it names no document to compare)       | only `signal_seconds` from the signature ([resendMs])              |
 * | SD21 | such a change without an answer              | [noAnswer] instead of [KEPT] ([keptWords])                         |
 * | SD22 | its time is over                             | never sent again; only `request_status` is asked ([lateOver]):     |
 * |      |                                              | done: [lateMade], and "only a part" when the first answer says so  |
 * |      |                                              | ([partly]); surely never arrived ([surelyNotMade]): [lateNotMade]; |
 * |      |                                              | the phone's clock ahead: [lateClock]; anything else: [lateUnknown]. |
 * |      |                                              | Each names the change, on the screen only, as [lateLine] does      |
 * | SD23 | such a change refused `stale_decision`       | [lateStale]: it changed meanwhile; nothing is said about "in time" |
 * | SD24 | a settings change started on a computer      | never kept, whatever its answer ([resends]; core ComputerChange)   |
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
        Approvals.VERIFY, Approvals.REVIEW, Approvals.HR_CONFIRM, SheetReview.METHOD, Exceptions.REVIEW, Exceptions.RECORD_DAY, ApprovedDays.CANCEL, HR + "team_request_decide",
        OtherApprovals.DECIDE, ApprovalDocument.AMEND, FaceRegistration.DECIDE, FaceQueue.RESOLVE, FaceQueue.REJECT, Presence.DECIDE,
        AdminLists.LIFT, AdminLists.BLOCK, AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE, Sessions.TABLET_ALLOW, NumberCheck.IN_PERSON,
        SignupChecks.CONFIRM, SignupChecks.APPROVE, SignupChecks.REFUSE, SignupChecks.CONFIRM_REKEY, SignupChecks.REKEY_UNDO,
        Zones.SETTINGS, Zones.DECIDE, Zones.RETIRE, Zones.CIRCLE,
        // b108: joining the company network is signed too; a signature counts once, so it is never sent again (a new
        // request ID and a new fingerprint instead, core PrivateNetwork.asks).
        PrivateNetwork.JOIN_CALL,
        PersonalRecords.DECIDE,
        // By name, not as a set of Mailboxes or Installed: those objects read this one while they are made.
        Mailboxes.OPEN, Mailboxes.CLOSE, Mailboxes.EXTEND, Mailboxes.SUCCESSOR,
        Installed.GIVE, Installed.TAKE, Installed.CONFIRM,
    ) + AdminPhone.CHANGES + HrWrites.CHANGES + HrRequests.CHANGES

    /**
     * SD6: the zone calls keep no request ID on the server (a resend could do them twice): signed, never kept to send
     * again; their own screen says what to do. The answer about one personal record is for that moment: only its open page
     * sends it again (core PersonalRecords OR10). So is what is decided about a mailbox (core Mailboxes MA10), and who is
     * HR Head, administrator or head of a department (core Installed IN10).
     */
    private val NOT_RESENT = setOf(
        Zones.SETTINGS, Zones.DECIDE, Zones.RETIRE, Zones.CIRCLE, PrivateNetwork.JOIN_CALL,
        PersonalRecords.DECIDE, Mailboxes.OPEN, Mailboxes.CLOSE, Mailboxes.EXTEND, Mailboxes.SUCCESSOR,
        Installed.GIVE, Installed.TAKE, Installed.CONFIRM,
    )

    /** The calls whose page shows no sentence of the server without a code (it may hold a name): the phone's clock ahead has the phone's own code there ([ApprovedDays.clockAhead]). */
    val CLOCK_APART: Set<String> = setOf(ApprovedDays.CANCEL, Installed.GIVE, Installed.TAKE, Installed.CONFIRM)

    /**
     * SD20: the calls the server refuses (`decision_too_old`) once `signal_seconds` passed since the signature, since they
     * name no document whose revision it could compare. The same list as API.md "No late resend" (test_decision_windows
     * compares them). A call the server takes late one day: take it out here, nothing else.
     */
    val NO_LATE: Set<String> = setOf(
        AdminPhone.ROLE_SET, AdminPhone.USER_ENABLE, AdminPhone.SETTING_SET, AdminPhone.SAVE_SITE, AdminPhone.CREATE_SHIFTS,
        AdminLists.BLOCK, AdminLists.LIFT, AdminLists.RECEIVER_ADD, AdminLists.RECEIVER_REMOVE,
        Sessions.TABLET_ALLOW, NumberCheck.IN_PERSON, SheetReview.METHOD,
    )

    /** SD20: [item] is a kept change the server takes only within its first minutes. */
    fun late(item: Pending): Boolean = item.decision != null && item.method in NO_LATE

    fun signs(method: String): Boolean = method in METHODS

    /** SD24 (P364): a change started on a computer lives a few minutes only: its page asks again while open, nothing keeps it. */
    fun resends(method: String, args: Map<String, String?> = emptyMap()): Boolean = method in METHODS && method !in NOT_RESENT && args[ComputerChanges.REQUEST] == null

    /** SD7: the hours of a call of no kind by default (`decision_resend_hours`); SD14 decides by kind. */
    const val RESEND_HOURS = 24
    const val RESEND_MS = RESEND_HOURS * 3_600_000L

    /** SD14 (P311): how long a kept decision [method] with [args] is sent again: its kind's hours in [windows]; SD20: at most the signature's seconds. */
    fun resendMs(windows: DecisionWindows, method: String, args: Map<String, String?>): Long =
        (windows.hours(method, args) * 3_600_000L).let { if (method in NO_LATE) minOf(it, windows.signalSeconds * 1000L) else it }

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
        is Reply.Answer -> reply.status in 500..599 || reply.status == 429 || reply.fields["code"] == "in_progress" || busy(reply)
    }

    /**
     * SD17 (b137): `busy`, someone else is deciding the same document this moment (the server's `_lock`, 409). Never
     * final: the server rolled it back and kept nothing under the request ID, so the same request with the same header
     * is sent again by itself ([BUSY_TRIES] times online, [BUSY_WAIT_MS] apart and growing), then kept (SD6).
     */
    const val BUSY = "busy"
    const val BUSY_TRIES = 2
    const val BUSY_WAIT_MS = 2_000L

    fun busy(reply: Reply): Boolean = reply is Reply.Answer && reply.fields["code"] == BUSY

    /**
     * SD17 (owner's review of P319): `busy` on a decision page that could not keep it: the page sends the same request
     * again by itself at the app's passes (same ID and header, no new fingerprint), never a "Try again" first. Nothing is
     * kept, so it goes only while that page is open, and the sentence says so.
     */
    const val BUSY_AGAIN = "Someone else is deciding this right now. Nothing was decided by you yet. Keep this page open: the app sends it again by itself. It is the same request, so it happens once."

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

    /** SD11, SD22: a late resend the server cannot compare (no revision in the body). */
    const val TOO_OLD_CODE = "decision_too_old"

    /** SD11: that, or one whose document changed since. */
    val STALE_CODES = setOf(TOO_OLD_CODE, "stale_decision")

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
        NOT_KEPT_CODE -> NOT_KEPT
        SIGNAL_ONLY_CODE -> SIGNAL_ONLY
        BUSY_NOT_KEPT_CODE -> BUSY_NOT_KEPT
        else -> null
    }

    /** SD16 (P311): before the fingerprint, how a decision of a kind with [hours] behaves without signal. */
    const val NEEDS_SIGNAL = "Needs signal: this is sent only while the phone has signal."

    fun keptFor(hours: Int): String =
        "Without signal, your decision is kept on the phone and sent by itself for up to $hours ${if (hours == 1) "hour" else "hours"}."

    fun beforeDeciding(hours: Int): String = if (hours <= 0) NEEDS_SIGNAL else keptFor(hours)

    /** SD15 (P311): the phone's own codes for a kind with 0 hours (never a server code). */
    const val NOT_KEPT_CODE = "phone_not_kept"
    const val NOT_KEPT = "This needs signal, so it was not saved on the phone, and no answer came. Open the list again in a few minutes: if it is still there, decide again."
    const val SIGNAL_ONLY_CODE = "phone_signal_only"
    const val SIGNAL_ONLY = "This needs signal. Nothing was decided. Do it again where there is signal."

    /**
     * SD17 with SD15 (owner's review of P319): a kind with 0 hours still `busy` after the tries: nothing was decided
     * (the server kept nothing), and signal is not the problem, so not [NOT_KEPT]'s words. The phone's own code.
     */
    const val BUSY_NOT_KEPT_CODE = "phone_busy_not_kept"
    const val BUSY_NOT_KEPT = "Someone else is deciding this right now. Try again in a minute."

    /**
     * SD15 (P311): [reply] of a decision whose kind has [hours]. With 0: an answer the outbox would keep is [NOT_KEPT]
     * (it may have been carried out, so the list is read again), `signature_expired` is [SIGNAL_ONLY], except when the
     * server's `reason` says the phone's clock is ahead ([CLOCK_AHEAD]: its own sentence stays); else unchanged.
     */
    fun onlyWithSignal(reply: Reply, hours: Int): Reply = when {
        hours > 0 -> reply
        busy(reply) -> Reply.Answer(NOT_SIGNED_STATUS, BUSY_NOT_KEPT, mapOf("code" to BUSY_NOT_KEPT_CODE))
        keeps(reply) -> Reply.Answer(NOT_SIGNED_STATUS, NOT_KEPT, mapOf("code" to NOT_KEPT_CODE))
        reply is Reply.Answer && reply.fields["code"] == EXPIRED_CODE && !clockAhead(reply.fields) ->
            Reply.Answer(reply.status, SIGNAL_ONLY, mapOf("code" to SIGNAL_ONLY_CODE))
        else -> reply
    }

    /** P311: the server's `reason` beside `signature_expired` when the phone signed ahead of the server's clock (S3). */
    const val CLOCK_AHEAD = "clock_ahead"

    /** P311: refused because the phone's clock is ahead: the code and its `reason` together, so the reason alone never hides another refusal. */
    fun clockAhead(fields: Map<String, String?>): Boolean = fields["code"] == EXPIRED_CODE && fields["reason"] == CLOCK_AHEAD

    /** SD4: the phone's own answer when its key did not sign; nothing was sent (never a server code). */
    const val NOT_SIGNED_CODE = "phone_not_signed"
    const val NOT_SIGNED_STATUS = 409
    const val NOT_SIGNED = "This phone could not sign it. Nothing was sent. Do it again; if this comes again, restart the phone."

    /** SD6. */
    const val KEPT = "Approval saved on the phone. It sends by itself while the app is open."

    /** SD6: told once the outbox sent it and the server carried it out. */
    const val SENT = "Approval sent."

    /** SD7. */
    const val EXPIRED = "This approval could not be sent in time. Please approve again."

    /** SD11: never signed again by itself; the person opens it and decides again. */
    const val STALE = "This approval could not be sent in time. Open it again and decide again."

    /** SD21: `signal_seconds` of the last start answer, for the words (set with the windows in use). */
    @Volatile
    private var signalSeconds = DecisionWindows.SIGNAL_SECONDS

    fun use(windows: DecisionWindows) {
        signalSeconds = windows.signalSeconds
    }

    /** SD21: whole minutes as minutes, anything else as seconds. */
    private fun within(s: Int = signalSeconds): String = if (s % 60 != 0) "$s seconds" else if (s == 60) "1 minute" else "${s / 60} minutes"

    /** SD21: true whether the send left the phone or not, so it says nothing about what was changed (the owner's words, 22 December 2026). */
    fun noAnswer(): String = "No answer yet. This must reach the company system within ${within()}. When there is a connection, open this again and look before you do it again."

    /** SD6, SD21: what is said of a change by [method] kept without an answer. */
    fun keptWords(method: String): String = if (method in NO_LATE) noAnswer() else KEPT

    /**
     * SD22: the change by [method] as the fingerprint question named it, without its reason; kept for the screen only, never
     * for a log or an alert. A whole sheet (P315): the site and both counts, never the rejected workers' names; not
     * shortened again, which could cut a count to a wrong number ([SheetReview.question] has shortened the site already).
     */
    fun about(method: String, question: String): String =
        if (method == SheetReview.METHOD) question.replace(REJECTED_NAMES, "$1") else Inbox.short(question.substringBefore(". Reason: ")).trimEnd('.')

    /** The names after the counts in [SheetReview.question]; from the first such count to the end, so a name with brackets goes too. */
    private val REJECTED_NAMES = Regex("""(: (?:approve \d+, )?reject \d+) \([\s\S]*""")

    private fun named(item: Pending) = item.about ?: "a change made on this phone"

    /** SD22: the time of [item] is over at [now] on the time since boot (a restart: over): it is never sent again. */
    fun lateOver(item: Pending, now: ClockMark): Boolean = late(item) && Outbox.onlinePast(item, now)

    /**
     * SD22: `request_status` says [item] never arrived, and it cannot still be on its way: no send of it ever left the
     * phone whole, or [usedLost]'s time has passed since the last send its limit allowed (a slow call answers
     * `not_received` too while it runs) and the server still keeps the ID ([keepDays]).
     */
    fun surelyNotMade(item: Pending, now: ClockMark, offsetNowS: Long?, offsetAt: ClockMark?, keepDays: Int): Boolean =
        item.unsent || (lastSendOver(item, now, offsetNowS, offsetAt) && !Outbox.tooOld(item.copy(limitMs = null), now.wallMs, keepDays))

    private fun lastSendOver(item: Pending, now: ClockMark, offsetNowS: Long?, offsetAt: ClockMark?): Boolean {
        val more = item.limitMs ?: 0
        return usedLost(item.copy(madeAt = item.madeAt + more, mark = item.mark?.let { it.copy(sinceBootMs = it.sinceBootMs + more) }), now, offsetNowS, offsetAt)
    }

    /**
     * SD22: a new site is not told "Open it and look" while its send may still run: the server takes a second site of the
     * same name. Every other change of [NO_LATE] done twice ends the same, or the server refuses the second.
     */
    fun mayMakeTwo(item: Pending, now: ClockMark, offsetNowS: Long?, offsetAt: ClockMark?): Boolean =
        item.method == AdminPhone.SAVE_SITE && site(item.args) == null && !item.unsent && !lastSendOver(item, now, offsetNowS, offsetAt)

    /** SD22: what the person is told; the button beside it opens the person or the setting ([Told.method], [Told.about]). */
    private fun told(item: Pending, sentence: String, ok: Boolean) = Told(item.id, sentence, ok, item.method, opens(item))

    /** N2: whether the first [answer] says that only a part was done (`person_block`'s `partly`, the only one that does; a sheet is told by its results, core SheetReview S16); null: it does not say. */
    fun partly(answer: Any?): Boolean? = (answer as? Map<*, *>)?.get("code")?.let { it == "partly" }

    /** N1: no screen shows whether a person is blocked, so a block says that doing it again is safe (each step answers `nothing_to_do` or does the same again). */
    private const val BLOCK_AGAIN = "blocking twice does no harm."

    fun lateMade(item: Pending, partly: Boolean? = null) = when {
        item.method != AdminLists.BLOCK -> told(item, "The company system has your change: ${named(item)}. Open it to see how it is now.", ok = true)
        partly == true -> told(item, "Only a part of this was done: ${named(item)}. Do it again: $BLOCK_AGAIN", ok = false)
        partly == false -> told(item, "This was done: ${named(item)}.", ok = true)
        else -> told(item, "The company system has your change: ${named(item)}. If you are not sure that it worked, do it again: $BLOCK_AGAIN", ok = true)
    }

    fun lateNotMade(item: Pending): Told {
        val s = (item.limitMs ?: (signalSeconds * 1000L)).div(1000).toInt()
        // Kept for hours by an older app: that was never the server's limit, so no time is named.
        val limit = if (s < 3600) "It must reach the company system within ${within(s)}. " else ""
        return told(item, "Your change was not made: ${named(item)}. ${limit}Do it again when there is a connection.", ok = false)
    }

    /**
     * SD22: refused because the phone's clock is ahead ([CLOCK_AHEAD]), so not "too late"; [why] is the server's sentence.
     * Surely not made, whatever left before: an earlier send was further ahead, and a request done is answered before this check.
     */
    fun lateClock(item: Pending, why: String) = told(item, "Your change was not made: ${named(item)}. $why", ok = false)
    fun lateUnknown(item: Pending) = told(item, "It could not be checked whether this was done: ${named(item)}. ${if (item.method == AdminLists.BLOCK) "Do it again to be sure: $BLOCK_AGAIN" else "Open it and look. If it is not done, do it again."}", ok = false)

    /** SD23: true also when the first send was the change that made it "changed". The server says so of a role, an account on or off, a setting and a site only. */
    fun lateStale(item: Pending): Told {
        val thing = when (item.method) { AdminPhone.SAVE_SITE -> "site"; AdminPhone.SETTING_SET -> "setting"; else -> "account" }
        return told(item, "The $thing has changed meanwhile, so this was stopped: ${named(item)}. Open it and look at it again.", ok = false)
    }

    /** SD21, SD22: the line over the bottom while [item] still waits, short for the largest text; [noAnswer] is on its page. */
    fun lateLine(item: Pending): String = "${named(item).replaceFirstChar { it.uppercase() }}. No answer yet."

    /** SD22: which person, setting or phone the button opens (its own name on the server, never shown); null: the list only. */
    private fun opens(item: Pending): String? = when (item.method) {
        AdminPhone.SETTING_SET -> "${item.args["page"]}\n${item.args["key"]}"
        AdminPhone.ROLE_SET, AdminPhone.USER_ENABLE -> item.args["user"]
        AdminLists.LIFT -> item.args["name"]
        AdminPhone.SAVE_SITE -> site(item.args)
        else -> null
    }

    /** The site a `save_site` with [args] changes: the payload's first field (AdminPhone.payload); null: a new site, which has no name yet. */
    fun site(args: Map<String, String?>): String? = Regex("""^\{"name":"([^"\\]+)"""").find(args["payload"].orEmpty())?.groupValues?.get(1)

    /** What a kept decision is called in the outbox's lines. */
    const val WHAT = "Approval"

    /** b137 (G14): the refusals that mean another approver decided the document first. */
    val DECIDED_CODES = setOf("decided", "already_decided")

    /**
     * b137 (G14): the document a kept decision was sent for, from its own arguments (`doctype` and `name`, the server's
     * fields; never a label): "Leave Application HR-LAP-0042", or the name alone; null when neither was sent.
     */
    fun document(args: Map<String, String?>): String? =
        listOfNotNull(args["doctype"], args["name"]).map(Inbox::short).filter { it.isNotEmpty() }.joinToString(" ").ifEmpty { null }

    /** b137 (G14): "Not accepted: Leave Application HR-LAP-0042 was already decided by someone else." */
    fun decidedFirst(args: Map<String, String?>): String = "Not accepted: ${document(args) ?: "this approval"} was already decided by someone else."

    /**
     * SD19 (b137, G2): the reminder while kept decisions wait to send and the app is not in front (rule 6: the count
     * only, never a document, name or amount); null when none waits.
     */
    fun waitingWords(count: Int): String? = when {
        count <= 0 -> null
        count == 1 -> "1 decision is waiting to send. Open the app to send it."
        else -> "$count decisions are waiting to send. Open the app to send them."
    }

    /** SD19: the reminder comes once more this long before a kept decision's resend window ends (SD7). */
    const val REMIND_BEFORE_MS = 2 * 3_600_000L

    /**
     * SD19: the reminder sounds only in these hours of the phone's day (the server's own day window for reminders).
     * ponytail: fixed here, as the 2 hours are; they become admin settings together.
     */
    const val REMIND_FROM_HOUR = 7
    const val REMIND_TO_HOUR = 21

    /** SD19: two readings of one window's end this close are the same window (the server offset is measured again). */
    private const val SAME_END_MS = 60_000L

    /**
     * SD19: how many kept decisions still wait, and every kept one's own window end ([ends], 0: none; an ended one too,
     * until the open app told the person about it), so a later count leaves out those whose window ended
     * ([stillWaiting]) and each window gets its own reminder ([nextReminder]).
     */
    data class Waiting(val count: Int, val ends: List<Long> = emptyList())

    /**
     * SD19: the kept decisions among [items] (the outbox's, one person's) whose own window is still open at [nowMs] (the
     * owner's review of P319: an ended one is never counted), their windows on the server offset [offsetNowS]. Never a
     * change of [NO_LATE] ([late]): opening the app after its minutes sends nothing, and SD22 tells what became of it.
     */
    fun waiting(items: List<Pending>, offsetNowS: Long?, nowMs: Long = Long.MIN_VALUE): Waiting {
        val ends = items.filter { it.decision != null && !late(it) }.map { Outbox.deadline(it, offsetNowS) ?: 0L }
        return Waiting(stillWaiting(ends, nowMs), ends)
    }

    /** SD19: how many of [ends] (0: no end) are still open at [nowMs]. */
    fun stillWaiting(ends: List<Long>, nowMs: Long): Int = ends.count { it == 0L || it > nowMs }

    /** SD19: when the next of the windows [ends] ends after [nowMs]: the count shown changes then; null: none does. */
    fun nextEnd(ends: List<Long>, nowMs: Long): Long? = ends.filter { it > nowMs }.minOrNull()

    /**
     * SD19: what the entry says while the kept decisions with the windows [ends] are on the phone: how many still wait;
     * when none does, how many ran out ([endedWords]); null: nothing is kept.
     */
    fun awayWords(ends: List<Long>, nowMs: Long): String? = waitingWords(stillWaiting(ends, nowMs)) ?: endedWords(ends.count { it in 1..nowMs })

    /**
     * SD19: every window ended. The first send's answer may have been lost, so a locked phone cannot tell whether the
     * decision was carried out: only the opened app can (`request_status`), and it then says [SENT] or [EXPIRED].
     */
    fun endedWords(count: Int): String? = when {
        count <= 0 -> null
        count == 1 -> "1 decision ran out of time. Open the app to see if you must decide again."
        else -> "$count decisions ran out of time. Open the app to see if you must decide again."
    }

    /** SD19: whether the reminder may sound at [atMs]. */
    fun daytime(atMs: Long, zone: java.time.ZoneId): Boolean = java.time.Instant.ofEpochMilli(atMs).atZone(zone).hour in REMIND_FROM_HOUR until REMIND_TO_HOUR

    /**
     * SD19: a reminder comes at the earliest this long after it is planned (the person leaving the app plans it, and is
     * never met by a sound).
     */
    const val REMIND_QUIET_MS = 15 * 60_000L

    /** SD19: the hour of an evening's last reminder: an hour before [REMIND_TO_HOUR], since an idle phone may run it late. */
    const val REMIND_EVENING_HOUR = 20

    /**
     * SD19: when the window ending at [end] is reminded of: [REMIND_BEFORE_MS] before it; where that is at night, at
     * [REMIND_EVENING_HOUR] the evening before.
     */
    private fun remindAt(end: Long, zone: java.time.ZoneId): Long {
        val at = end - REMIND_BEFORE_MS
        if (daytime(at, zone)) return at
        val local = java.time.Instant.ofEpochMilli(at).atZone(zone)
        val day = if (local.hour < REMIND_FROM_HOUR) local.toLocalDate().minusDays(1) else local.toLocalDate()
        return day.atTime(REMIND_EVENING_HOUR, 0).atZone(zone).toInstant().toEpochMilli()
    }

    /**
     * SD19: when the next reminder comes: the earliest of the windows ([ends]) still open at [nowMs] and not yet reminded
     * of ([reminded]). One already due (a window of 2 hours or less, one kept late in the evening) comes
     * [REMIND_QUIET_MS] from now, never as the person leaves; at night at 07:00. None when its window has ended by then.
     */
    fun nextReminder(ends: List<Long>, reminded: List<Long>, nowMs: Long, zone: java.time.ZoneId): Long? =
        notReminded(ends, reminded, nowMs).mapNotNull { end ->
            val at = maxOf(remindAt(end, zone), nowMs + REMIND_QUIET_MS)
            if (daytime(at, zone)) return@mapNotNull at.takeIf { it < end }
            val local = java.time.Instant.ofEpochMilli(at).atZone(zone)
            val day = if (local.hour < REMIND_FROM_HOUR) local.toLocalDate() else local.toLocalDate().plusDays(1)
            day.atTime(REMIND_FROM_HOUR, 0).atZone(zone).toInstant().toEpochMilli().takeIf { it < end }
        }.minOrNull()

    /** SD19: the windows among [ends] still open at [nowMs] and not yet reminded of ([reminded]). */
    private fun notReminded(ends: List<Long>, reminded: List<Long>, nowMs: Long): List<Long> =
        ends.filter { end -> end > nowMs && reminded.none { kotlin.math.abs(it - end) < SAME_END_MS } }

    /**
     * SD19: the windows among [ends] that a reminder sounding at [nowMs] is the one reminder of, those already reminded of
     * ([reminded]) left out. [late]: the job of a window's own reminder ran; it counts as the first one's also when the
     * phone's clock was set back since and says none is due yet, so that window never gets a second.
     */
    fun remindedNow(ends: List<Long>, reminded: List<Long>, nowMs: Long, zone: java.time.ZoneId, late: Boolean = false): List<Long> {
        val left = notReminded(ends, reminded, nowMs)
        return left.filter { remindAt(it, zone) <= nowMs }.ifEmpty { if (late) listOfNotNull(left.minOrNull()) else emptyList() }
    }

    /** SD10: the send-only job (no session of the person) never sends a decision. */
    fun sendOnlyMay(item: Pending): Boolean = item.decision == null
}
