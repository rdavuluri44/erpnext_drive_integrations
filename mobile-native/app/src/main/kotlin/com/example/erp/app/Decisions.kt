package com.example.erp.app

import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import com.example.erp.core.Outcome
import com.example.erp.core.Said
import com.example.erp.core.SaveResult
import com.example.erp.core.SheetReview
import com.example.erp.core.SignedDecision
import com.example.erp.core.Verdict
import java.time.ZoneId

/**
 * S10 (core `SignedDecision`): the one unlocked signature of the decision the person just confirmed (SD4), and the
 * header made for each request ID (SD5), so a Try again, a renewal's second try and the outbox's resend carry the same
 * signature and nothing is signed again. In memory only; the outbox keeps a decision's header in the safe (SD6).
 */
internal class Decisions(
    private val since: () -> Long = SystemClock::elapsedRealtime,
    private val wall: () -> Long = System::currentTimeMillis,
    private val zone: () -> ZoneId = ZoneId::systemDefault,
) {
    private var armed: AppKey.Armed? = null
    private var armedAt = 0L

    /** The question the person confirmed for the armed signature (its words, as shown). */
    private var armedWhat: String? = null

    /** One signed header (null: used up, [done]): the call and body digest it was signed for ([mark]), the question's words, and when ([since]). */
    private class Made(val mark: String, val header: String?, val what: String?, val at: Long)

    /** By request ID. */
    private val made = LinkedHashMap<String, Made>()

    /** SD22: the request IDs of which a send may have left the phone whole. IDs only, so they stay until the app stops. */
    private val left = HashSet<String>()

    /** SD4: the decision question's answer; the next decision call (within [ARMED_MS]) signs with it, once. */
    @Synchronized
    fun arm(signature: AppKey.Armed, what: String) {
        armed = signature
        armedAt = since()
        armedWhat = what
    }

    /** The question the armed signature was given for, while it may still sign; past [ARMED_MS] it is dropped. */
    @Synchronized
    fun armedFor(): String? = fresh()?.let { armedWhat }

    private fun fresh(): AppKey.Armed? {
        if (armed != null && since() - armedAt !in 0..ARMED_MS) drop()
        return armed
    }

    /** A new question: an armed signature not used yet is never kept for another decision. */
    @Synchronized
    fun disarm() = drop()

    private fun drop() {
        armed = null
        armedWhat = null
    }

    /**
     * SD5: the header for [requestId]'s decision with this exact [body]: the one already made (kept in the outbox, or
     * made in this run), else one signed now with the armed signature, used once; null when there is none (sent
     * without, the server refuses `signature_needed`). [NOT_SIGNED]: nothing may be sent: the same request ID was
     * signed for another call or body (never signed again), or the key could not sign.
     */
    @Synchronized
    fun header(method: String, requestId: String, body: String, user: String?, clockOffsetS: Long?, kept: String?): String? {
        if (kept != null) return kept
        val mark = method + "\n" + SignedDecision.digest(body)
        made[requestId]?.let { if (it.header != null) return if (it.mark == mark) it.header else NOT_SIGNED }
        val key = fresh()
        val what = armedWhat
        drop()
        if (key == null || user == null) return null
        val document = SignedDecision.document(user, method, requestId, body, SignedDecision.signedAt(wall(), zone()), clockOffsetS)
        val header = SignedDecision.header(document, key.sign(document) ?: return NOT_SIGNED)
        made[requestId] = Made(mark, header, what, since())
        while (made.size > MOST) made.remove(made.keys.first())
        return header
    }

    /** The header made in this run for [requestId], or null. */
    @Synchronized
    fun made(requestId: String): String? = made[requestId]?.header

    /** SD22: how long ago [requestId] was signed in this run (the server counts from the signature, not from the lost answer); 0 when not known. */
    @Synchronized
    fun ageMs(requestId: String): Long = made[requestId]?.let { maxOf(0L, since() - it.at) } ?: 0L

    /** SD22: the words of the question [requestId] was signed for, or null. */
    @Synchronized
    fun what(requestId: String): String? = made[requestId]?.what

    /** SD22: [reply] to a send of [requestId]: remembered when the request may have left the phone whole. */
    @Synchronized
    fun answered(requestId: String, reply: com.example.erp.core.Reply) {
        val whole = when (reply) {
            is com.example.erp.core.Reply.NoConnection -> reply.sent
            is com.example.erp.core.Reply.Unsafe -> false
            is com.example.erp.core.Reply.Answer -> true
        }
        if (whole) left += requestId
    }

    /** SD22: signed in this run, and surely no send of it left the phone whole. */
    @Synchronized
    fun neverLeft(requestId: String): Boolean = made(requestId) != null && requestId !in left

    /**
     * The outbox is done with [requestId]: done again under the same ID, it is signed again, never with the old signature.
     * SD22: its words and time stay, for a page whose own last try gets no answer after that ([OutboxStore.keepDecision]).
     */
    @Synchronized
    fun done(requestId: String) {
        made[requestId]?.let { made[requestId] = Made(it.mark, null, it.what, it.at) }
    }

    /** At the lock, the sign-out and another person: nothing of it stays in memory. */
    @Synchronized
    fun forget() {
        drop()
        made.clear()
    }

    companion object {
        /** From the fingerprint to the call: the screen sends at once; an armed signature older than this signs nothing. */
        const val ARMED_MS = 60_000L

        /** [header]'s answer when nothing may be sent (the transport answers [SignedDecision.NOT_SIGNED_CODE]). */
        const val NOT_SIGNED = "!"
        private const val MOST = 50
    }
}

/** The app's one record (the screens' question arms it, the connection signs with it). */
internal val DECISIONS = Decisions()

/**
 * S10 (core `SignedDecision` SD4): a decision's one question is the app key's ([arm], shown by [question]); its match
 * unlocks one signature, kept in [decisions] with the question's words, which signs the decision's call right after.
 * b109: when this phone holds no enrolled app key ([KeyOutcome.Gone] before anything was asked) it stops here with
 * [NO_KEY_DECISION]: no question opens and nothing is sent (the server refuses an unsigned decision, `signature_needed`). The key's
 * trouble before the question is said in its own words (never a second question); closed: cancelled; the misses
 * erased the keys inside the question: erased (the lock's rule). One question per decision, whatever happens.
 */
internal fun askDecision(
    what: String,
    arm: (ask: AskFingerprint, done: (KeyOutcome<AppKey.Armed>) -> Unit) -> Unit,
    question: (title: String, signature: java.security.Signature, done: (LockResult) -> Unit, onMatch: (java.security.Signature) -> LockResult) -> () -> Unit,
    decisions: Decisions,
    answer: (LockResult) -> Unit,
    /** b109: what a phone without an enrolled key says: [NO_KEY_DECISION] for an approval screen, else [NO_KEY_ACTION]. */
    noKey: String = NO_KEY_DECISION,
): () -> Unit {
    var close: () -> Unit = {}
    var opened = false
    decisions.disarm()
    arm({ title, signature, done, onMatch -> opened = true; close = question(title, signature, done, onMatch) }) { outcome ->
        when {
            outcome is KeyOutcome.Done -> {
                decisions.arm(outcome.value, what)
                answer(LockResult.Confirmed)
            }
            outcome is KeyOutcome.Gone && !opened -> answer(LockResult.Trouble(noKey))
            outcome is KeyOutcome.Cancelled -> answer(LockResult.Cancelled)
            outcome is KeyOutcome.Trouble -> answer(LockResult.Trouble(outcome.sentence))
            else -> answer(LockResult.Erased)
        }
    }
    return { close() }
}

/** b109: a decision on a phone without the person's enrolled sign-in key: refused at the phone, nothing sent. */
internal const val NO_KEY_DECISION = "This phone does not hold your sign-in key, so it cannot approve. Nothing was sent. $NO_KEY_WAY"

/** b109: the same for a signed step that is not an approval (sign out other devices, a phone's or a zone's step). */
internal const val NO_KEY_ACTION = "This phone does not hold your sign-in key, so it cannot do this. Nothing was sent. $NO_KEY_WAY"

/** SD6: the outbox still keeps the signed decision of request ID [id] (read only: it sends by itself). */
internal fun keptDecision(context: android.content.Context, id: String): Boolean = OutboxStore.of(context).decisionHeader(id) != null

/**
 * SD13 (b99, cleanup 3.62 a): the outbox still keeps a signed decision by one of [methods] on the document [value] (its
 * argument [arg]): the page says [SignedDecision.KEPT] and offers no decision. Read as the page is drawn, so it follows
 * the outbox (empty while locked).
 */
@androidx.compose.runtime.Composable
internal fun heldDecision(methods: Set<String>, value: String?, arg: String = "name"): Boolean =
    SignedDecision.holds(OutboxStore.of(androidx.compose.ui.platform.LocalContext.current).waiting, methods, value, arg)

/**
 * SD13 (b113): the outbox still keeps a signed decision by one of [methods] that [matches] (its arguments): for a
 * change named by more than one argument (a setting by page and key), or by none (site setup).
 */
@androidx.compose.runtime.Composable
internal fun heldWhere(methods: Set<String>, matches: (Map<String, String?>) -> Boolean = { true }): Boolean =
    OutboxStore.of(androidx.compose.ui.platform.LocalContext.current).waiting.any { it.decision != null && it.method in methods && matches(it.args) }

/** SD13: the names of the documents whose signed decision by one of [methods] the outbox still keeps (P315, S21). */
@androidx.compose.runtime.Composable
internal fun heldEntries(methods: Set<String>): Set<String> =
    OutboxStore.of(androidx.compose.ui.platform.LocalContext.current).waiting.filter { it.decision != null && it.method in methods }.mapNotNull { it.args["name"] }.toSet()

/** SD13: the entries rejected in a whole site's step (`review_many`) the outbox still keeps (P315, S21). */
@androidx.compose.runtime.Composable
internal fun heldRejects(): Set<String> =
    OutboxStore.of(androidx.compose.ui.platform.LocalContext.current).waiting.filter { it.decision != null && it.method == SheetReview.METHOD }
        .flatMap { (ServerAttendance.nested(it.args["names"]) as? List<*>).orEmpty() }.filterIsInstance<Map<*, *>>()
        .filter { it["decision"] == Verdict.REJECT.server }.mapNotNull { it["name"] as? String }.toSet()

/**
 * S20 (P315): whether an attendance decision was done or may have been: kept on the phone (it goes by itself), or no
 * clear answer. A refusal, an unsafe connection (nothing was sent) and a sign-in that ended (nothing was saved) decided
 * nothing. The phone's own `phone_not_kept` (0 hours) and `signature_used` read as refusals, but it may be done too.
 */
internal fun perhapsDone(answer: Said, result: SaveResult, code: String?): Boolean =
    answer.done || code == SignedDecision.NOT_KEPT_CODE || code == SignedDecision.USED ||
        (answer.keepId && !result.unsafe && result.outcome != Outcome.NOT_SIGNED_IN)

/** When the held decision of [heldWhere] was made (its `madeAt`), or null: none held (core HrWrites HW17). */
@androidx.compose.runtime.Composable
internal fun heldMadeAt(methods: Set<String>, matches: (Map<String, String?>) -> Boolean = { true }): Long? =
    OutboxStore.of(androidx.compose.ui.platform.LocalContext.current).waiting.firstOrNull { it.decision != null && it.method in methods && matches(it.args) }?.madeAt

/**
 * SD13 (Opus review 4): the outbox finished the page's held decision (sent, or closed) while the page is open: [then]
 * leads back to the list or reads the page again, so the old page never offers its buttons once more.
 */
@androidx.compose.runtime.Composable
internal fun WhenHeldEnds(held: Boolean, then: () -> Unit) = WhenHeldEnds(held, sending = false, kept = false, then)

/**
 * The same for a page that sends decisions itself. While it is [sending] nothing is followed: the answer is its own.
 * [kept]: that answer is "kept on the phone". The outbox has the item before the page gets that answer
 * ([OutboxStore.keepDecision]), so with nothing [held] the outbox finished it before the page was drawn with the hold
 * (the phone was put away, or the outbox was quicker). [then] takes that answer off the page.
 */
@androidx.compose.runtime.Composable
internal fun WhenHeldEnds(held: Boolean, sending: Boolean, kept: Boolean, then: () -> Unit) {
    var was by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(held && !sending) }
    val current = androidx.compose.runtime.rememberUpdatedState(then)
    androidx.compose.runtime.LaunchedEffect(held, sending, kept) {
        if (!held && !sending && (was || kept)) current.value()
        was = held && !sending
    }
}

/**
 * b137 (G5): a decision whose result is not known (its answer could not be read, it was lost and not kept, or the check
 * of an earlier one failed): `request_status` of its request ID [id] is asked by itself ([resolveLost]: at once, then at
 * every recovery pass, 5 s, 15 s, 60 s, then every 5 minutes), never a button while the server may still have it.
 * Arrived: [arrived] reads its first answer (nothing is sent). The server never got it, or it arrived without a first
 * answer that can be read ([stuck]): the person's "Try again" ([tryAgain]), the same request, done once.
 */
@androidx.compose.runtime.Composable
internal fun UnknownResult(id: String, sending: Boolean, status: (String) -> com.example.erp.core.RequestStatus?, stuck: Boolean, arrived: () -> Unit, tryAgain: () -> Unit) {
    val next = resolveLost(id, sending, status, arrived)
    when {
        sending -> Unit
        next == com.example.erp.core.LostNext.PERSON -> {
            Notice(StatusKind.INFO, com.example.erp.core.Recovery.NOT_RECEIVED)
            MainButton("Try again", tryAgain)
        }
        stuck -> MainButton("Try again", tryAgain)
        next == com.example.erp.core.LostNext.ARRIVED -> Unit
        else -> Status(StatusKind.WAIT, com.example.erp.core.Recovery.ASKING)
    }
}

/** The answer to a decision, on its page: done, kept or arrived (P319: information, no buzz), else a refusal with its buzz. */
@androidx.compose.runtime.Composable
internal fun DecisionAnswer(words: com.example.erp.core.Said) = when {
    words.done -> Notice(StatusKind.OK, words.sentence)
    words.kept -> Notice(StatusKind.WAIT, words.sentence)
    words.arrived -> Notice(StatusKind.INFO, words.sentence)
    else -> RefusalNotice(words.sentence)
}

/** P319: a decision as a page sent it: its ID's [key], its request [id], and [again], the same request once more (SD5: same ID and header, no new fingerprint). */
internal class SentDecision(val key: String, val id: String, val again: () -> Unit)

/**
 * P319: what follows [words] of a decision [sent] that the phone could not keep, on the attendance, team request and
 * whole sheet pages. Busy: the same request again by itself at the app's passes, while the page is open. Not known: it
 * is checked by itself ([UnknownResult]); [arrived]: its ID is forgotten, so a later decision is a new request. Else, and
 * when the server never got it: the person's "Try again" ([tryAgain]). Nothing for an answer that is final or kept.
 */
@androidx.compose.runtime.Composable
internal fun NotSettled(words: com.example.erp.core.Said, sent: SentDecision?, sending: Boolean, status: (String) -> com.example.erp.core.RequestStatus?, arrived: () -> Unit, tryAgain: () -> Unit) {
    when {
        words.kept || !words.keepId -> Unit
        words.busy && sent != null -> AutoRecover(!sending) { sent.again() }
        words.unknown && sent != null -> UnknownResult(sent.id, sending, status, stuck = false, arrived = { InboxIds.forget(sent.key); arrived() }, tryAgain = tryAgain)
        else -> MainButton("Try again", tryAgain)
    }
}
