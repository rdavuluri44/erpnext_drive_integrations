package com.example.erp.app

import android.os.SystemClock
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import com.example.erp.core.SignedDecision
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

    /** By request ID: the method and body digest it was signed for, and its header. */
    private val made = LinkedHashMap<String, Pair<String, String>>()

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
        made[requestId]?.let { (was, header) -> return if (was == mark) header else NOT_SIGNED }
        val key = fresh()
        drop()
        if (key == null || user == null) return null
        val document = SignedDecision.document(user, method, requestId, body, SignedDecision.signedAt(wall(), zone()), clockOffsetS)
        val header = SignedDecision.header(document, key.sign(document) ?: return NOT_SIGNED)
        made[requestId] = mark to header
        while (made.size > MOST) made.remove(made.keys.first())
        return header
    }

    /** The header made in this run for [requestId], or null. */
    @Synchronized
    fun made(requestId: String): String? = made[requestId]?.second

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
 * Only when this phone holds no app key ([KeyOutcome.Gone] before anything was asked) the lock's own question
 * ([lockQuestion]) as before; the decision then goes unsigned and the server says why (`signature_needed`). The key's
 * trouble before the question is said in its own words (never a second question); closed: cancelled; the misses
 * erased the keys inside the question: erased (the lock's rule). One question per decision, whatever happens.
 */
internal fun askDecision(
    what: String,
    arm: (ask: AskFingerprint, done: (KeyOutcome<AppKey.Armed>) -> Unit) -> Unit,
    question: (title: String, signature: java.security.Signature, done: (LockResult) -> Unit, onMatch: (java.security.Signature) -> LockResult) -> () -> Unit,
    lockQuestion: (done: (LockResult) -> Unit) -> () -> Unit,
    decisions: Decisions,
    answer: (LockResult) -> Unit,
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
            outcome is KeyOutcome.Gone && !opened -> close = lockQuestion(answer)
            outcome is KeyOutcome.Cancelled -> answer(LockResult.Cancelled)
            outcome is KeyOutcome.Trouble -> answer(LockResult.Trouble(outcome.sentence))
            else -> answer(LockResult.Erased)
        }
    }
    return { close() }
}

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
 * SD13 (Opus review 4): the outbox finished the page's held decision (sent, or closed) while the page is open: [then]
 * leads back to the list or reads the page again, so the old page never offers its buttons once more.
 */
@androidx.compose.runtime.Composable
internal fun WhenHeldEnds(held: Boolean, then: () -> Unit) {
    var was by androidx.compose.runtime.remember { androidx.compose.runtime.mutableStateOf(held) }
    val current = androidx.compose.runtime.rememberUpdatedState(then)
    androidx.compose.runtime.LaunchedEffect(held) {
        if (was && !held) current.value()
        was = held
    }
}
