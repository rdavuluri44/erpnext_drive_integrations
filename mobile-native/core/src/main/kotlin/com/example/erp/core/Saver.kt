package com.example.erp.core

/**
 * The one place every save passes through. It sends, sorts the answer to the point where it failed, reads the
 * record back and compares it, and writes each step into the trace, so no feature can save "silently".
 * The network itself (addresses, sign-in token, reading the server's answer) is a [Transport], added in Phase 1;
 * here it is an interface, so every path is tested without a server.
 */
sealed interface Reply {
    /** SD6 (core `SignedDecision`): a signed decision with this answer was kept on the phone and sends by itself. */
    val kept: Boolean get() = false

    /** The server (or the gateway in front of it) answered. [message] is the server's own sentence, when it sent one. */
    /** [frappe]: a refusal in Frappe's own JSON frame (`exc_type` or `_server_messages`), not a gateway's page. */
    /** [serverMs]: the answer's `Date` header, the server's own time (UTC); null when it sent none (P321). */
    /** [access]: the number of what the person may do, when this call asked for it (P396, [AccessWatch]). */
    data class Answer(val status: Int, val message: String? = null, val fields: Map<String, String?> = emptyMap(), val tookMs: Long = 0, override val kept: Boolean = false, val frappe: Boolean = false, val serverMs: Long? = null, val access: String? = null) : Reply

    /**
     * Nothing answered: no signal, a timeout, an address that does not resolve. [sent]: the request had left the
     * phone whole before the answer was lost (a read timeout, a dropped connection), so it may have been done.
     */
    data class NoConnection(val reason: String, val tookMs: Long = 0, val sent: Boolean = false, override val kept: Boolean = false) : Reply

    /**
     * The connection was refused as not safe: the other end showed a certificate this app does not trust, or one made
     * out to another name (a server moved to another authority, or someone in between). Nothing was sent, since the
     * check comes before the request. Never "no signal": the offline rules and the offline copies never see it.
     */
    data class Unsafe(val reason: String, val tookMs: Long = 0, val clock: Boolean = false) : Reply {
        /** [clock]: the certificate was refused only as expired or not yet valid, so most likely the phone's date is wrong. */
        val sentence: String get() = if (clock) CLOCK_WRONG else UNSAFE
    }
}

fun interface Transport {
    fun call(method: String, args: Map<String, String?>, trackingId: String): Reply
}

enum class Outcome { SAVED, STORED_DIFFERENTLY, REFUSED, NOT_ALLOWED, NOT_SIGNED_IN, NO_CONNECTION, SERVER_FAILED }

/** [sentence] is what the person reads: what happened and, where there is one, what to do. Never a code. */
/** [unsafe]: the connection was refused as not safe ([Reply.Unsafe]); nothing was sent. */
/** [slowDown]: a 429 (b56): nothing was done; try later; the outbox keeps the item, never clears it. */
/** [paused] (P216 `client_revoked`): the server does not take this app for now; nothing was done; kept, tried again. */
/** [kept] (S10, SD6): a signed decision kept on the phone that sends by itself; [sentence] says so, no Try again. */
/** [framed] (b110): a 403, 404, 409 or 417 refusal in Frappe's own JSON frame: its rules said no, never a gateway's page. */
/** [said] (P364): a refusal's sentence as the server wrote it, also where [sentence] is the app's own for its code. */
/** [coded]: a refusal with a `code`: this system's own rules said no, never a gateway or a sign-in page. */
data class SaveResult(val outcome: Outcome, val sentence: String, val trace: Trace, val fields: Map<String, String?> = emptyMap(), val unsafe: Boolean = false, val slowDown: Boolean = false, val paused: Boolean = false, val kept: Boolean = false, val framed: Boolean = false, val said: String? = null, val coded: Boolean = false)

class Saver(private val tracer: Tracer, private val transport: Transport) {
    /**
     * @param id the action's unique request ID; it is also the tracking number and goes to the server with the call.
     * @param kinds the fields to compare after the save, each with its kind. Empty: nothing is compared.
     * @param readBack fetches the saved record again, given the server's answer (which holds the record's name).
     *   Null when the action has nothing to read back.
     */
    fun save(
        id: String,
        action: String,
        method: String,
        args: Map<String, String?>,
        kinds: Map<String, ReadBack.Kind> = emptyMap(),
        readBack: ((Map<String, String?>) -> Reply)? = null,
    ): SaveResult {
        var got: Reply? = null
        val result = answer(id, action, method, args, kinds, readBack) { got = it }
        // SD6: a signed decision kept on the phone says so, whatever the answer was (it sends by itself); SD21: one the
        // server refuses late says that it may not go through.
        return if (got?.kept == true) result.copy(sentence = SignedDecision.keptWords(method), kept = true) else result
    }

    private fun answer(
        id: String,
        action: String,
        method: String,
        args: Map<String, String?>,
        kinds: Map<String, ReadBack.Kind>,
        readBack: ((Map<String, String?>) -> Reply)?,
        seen: (Reply) -> Unit,
    ): SaveResult {
        // Kept so the result still has a trace if sign-out or a wipe clears the tracker while this save waits.
        val started = tracer.start(id, action)
        // Field names only: the trace's notes never hold a value.
        tracer.mark(id, Point.SCREEN, true, "fields: " + args.filterValues { it != null }.keys.sorted().joinToString())

        val reply = try {
            transport.call(method, args, id)
        } catch (e: RuntimeException) {
            Reply.NoConnection(e.javaClass.simpleName)
        }
        seen(reply)
        if (reply is Reply.Unsafe) {
            tracer.mark(id, Point.NETWORK, false, "not safe", reply.tookMs, detail = reply.reason)
            // Not NO_CONNECTION: no "try when you have signal". The outbox keeps the item (SERVER_FAILED).
            return SaveResult(Outcome.SERVER_FAILED, reply.sentence, tracer.find(started.id) ?: started, unsafe = true)
        }
        if (reply is Reply.NoConnection) {
            tracer.mark(id, Point.NETWORK, false, "no answer", reply.tookMs, detail = reply.reason)
            // "Nothing was sent" only when nothing left the phone; otherwise it may have been done (review, 1 Dec).
            return done(started, Outcome.NO_CONNECTION, if (reply.sent) NO_ANSWER else "No connection. Nothing was sent. Try again when you have signal.")
        }
        reply as Reply.Answer
        tracer.mark(id, Point.NETWORK, true, tookMs = reply.tookMs)

        if (reply.status in 300..399) {
            // An app call is never redirected on purpose: the sign-in service in front sends an expired session to its
            // login page. Treated as signed out, not as a server failure.
            tracer.mark(id, Point.GATEWAY, false, "redirected (${reply.status}), most likely to the sign-in page")
            return done(started, Outcome.NOT_SIGNED_IN, "You are signed out. Sign in again; nothing was saved.")
        }
        if (reply.status == 401) {
            tracer.mark(id, Point.GATEWAY, false, "not signed in (401)")
            return done(started, Outcome.NOT_SIGNED_IN, "You are signed out. Sign in again; nothing was saved.")
        }
        tracer.mark(id, Point.GATEWAY, true)

        when {
            // A repeat (P157) is the first answer again: done once, saved, and the trace says so.
            reply.status in 200..299 -> tracer.mark(id, Point.SERVER, true, if (Requests.repeated(reply.fields)) "accepted earlier: the first answer, sent again (${reply.status})" else "accepted (${reply.status})")
            reply.status == 403 -> {
                tracer.mark(id, Point.SERVER, false, "not allowed (403)", detail = reply.message)
                return done(started, Outcome.NOT_ALLOWED, readable(reply.message) ?: "You are not allowed to do this.").copy(framed = reply.frappe, coded = reply.fields["code"] != null)
            }
            // b56 S10: "slow down" without a code (a gateway's 429, or the phone's own hold): a refusal as before, but
            // marked [SaveResult.slowDown], so the outbox keeps unsent work instead of dropping it.
            reply.status == 429 && reply.fields["code"] == null -> {
                tracer.mark(id, Point.SERVER, false, "asked to slow down (429)", detail = reply.message)
                return SaveResult(Outcome.REFUSED, SlowDown.SLOW_DOWN, tracer.find(started.id) ?: started, slowDown = true)
            }
            reply.status in 400..499 -> {
                tracer.mark(id, Point.SERVER, false, "refused by a rule of the company system (${reply.status})", detail = reply.message)
                // A refusal about the request ID itself (P157) has the app's own plain words, never the server's.
                // b56: a 429 with a code (a limit the server names) keeps its sentence, and is still "slow down" for the outbox.
                // P311: a phone's clock that is ahead is no late decision: the server's own sentence, and its code and `reason` handed on.
                val ahead = SignedDecision.clockAhead(reply.fields)
                return done(started, Outcome.REFUSED, Requests.sentence(reply.fields["code"]) ?: SignedDecision.sentence(reply.fields["code"]).takeUnless { ahead } ?: readable(reply.message) ?: "The company system did not accept this, and gave no reason.")
                    .copy(coded = reply.fields["code"] != null, slowDown = reply.status == 429, framed = reply.frappe && reply.status in FRAMED, said = readable(reply.message), fields = if (ahead) mapOf("code" to SignedDecision.EXPIRED_CODE, "reason" to SignedDecision.CLOCK_AHEAD) else emptyMap())
            }
            // P216 (S9): the server does not take this app for now (`client_revoked` at the renewal): kept, tried again later.
            reply.fields["code"] == SignIn.CLIENT_REVOKED -> {
                tracer.mark(id, Point.SERVER, false, "this app is paused by the company system")
                return done(started, Outcome.SERVER_FAILED, SignIn.PAUSED).copy(paused = true)
            }
            else -> {
                tracer.mark(id, Point.SERVER, false, "the company system failed (${reply.status})", detail = reply.message)
                // A failure on the server may come after the work was done: the app cannot tell, and says so.
                return done(started, Outcome.SERVER_FAILED, NO_ANSWER)
            }
        }

        if (readBack == null || kinds.isEmpty()) return done(started, Outcome.SAVED, if (Requests.repeated(reply.fields)) SAVED_BEFORE else "Saved.", reply.fields)

        val again = try {
            readBack(reply.fields)
        } catch (e: RuntimeException) {
            Reply.NoConnection(e.javaClass.simpleName)
        }
        if (again !is Reply.Answer || again.status !in 200..299) {
            val why = if (again is Reply.Answer) "status ${again.status}" else "no answer"
            tracer.mark(id, Point.READ_BACK, false, "could not read the record back ($why)")
            // The save itself was accepted; only the check could not be made.
            return done(started, Outcome.SAVED, "Saved. It could not be checked again just now.", reply.fields)
        }
        val differences = ReadBack.differences(args, again.fields, kinds)
        tracer.mark(
            id, Point.READ_BACK, differences.isEmpty(), ReadBack.note(differences), again.tookMs,
            detail = differences.joinToString("; ") { "${it.field}: sent ${it.sent}, stored ${it.stored}" }.ifEmpty { null },
        )
        return if (differences.isEmpty()) done(started, Outcome.SAVED, "Saved.", again.fields)
        else done(started, Outcome.STORED_DIFFERENTLY, "Saved, but the company system stored something different from what you entered. Please check it.", again.fields)
    }

    private fun done(started: Trace, outcome: Outcome, sentence: String, fields: Map<String, String?> = emptyMap()): SaveResult {
        // b58 (`Lanes` L2, L5): something changed on the server: no background answer read before is handed out again.
        if (outcome == Outcome.SAVED) Lanes.onSaved()
        return SaveResult(outcome, sentence, tracer.find(started.id) ?: started, fields)
    }
}

/** b110 (Opus): the refusals that, in Frappe's own frame, are its rules' final word (417; its own 404 and 409). */
private val FRAMED = setOf(404, 409, 417)

/** What a person reads when the server answered a repeat with its first answer (P157). */
const val SAVED_BEFORE = "Saved. The company system already had this request, so it was done only once."

/** What a person reads when the app refused a connection as not safe ([Reply.Unsafe]); nothing was sent. */
const val UNSAFE = "This app cannot connect safely. Update the app."

/** [UNSAFE] when the certificate was refused only for its dates: most likely the phone's clock (approved by the MD, 8 Dec). */
const val CLOCK_WRONG = "This phone's date or time is wrong, so it cannot connect safely. Set the date and time to automatic."

/** What a person reads when the request may have been done: an answer was lost, or the server failed. */
const val NO_ANSWER = "No answer came back, so the app cannot tell whether it was done. Tap Try again: it is the same request, so it is done only once."

private val TAG = Regex("<[^>]*>")
private val SPACE = Regex("\\s+")
private val SPACE_BEFORE_MARK = Regex("\\s+([.,;:!?])")

/** Signs that a server text is code or an error dump, not a sentence for a person. */
private val TECHNICAL = Regex("Traceback|\\bfrappe\\.|\\.py\\b|\\b[A-Z]\\w*(Error|Exception)\\b|[{}\\[\\]]")

/**
 * The server's own refusal sentence, when a person can read it: tags removed, short, and no code. ERPNext sometimes
 * sends an error dump, JSON or a page instead; then the result is null and a fixed sentence is shown. The original
 * text stays in the trace's detail (test builds only).
 */
internal fun readable(message: String?): String? {
    if (message == null) return null
    val text = message.replace(TAG, " ")
        .replace("&nbsp;", " ").replace("&lt;", "<").replace("&gt;", ">")
        .replace("&quot;", "\"").replace("&#39;", "'").replace("&amp;", "&")
        .replace(SPACE, " ").replace(SPACE_BEFORE_MARK, "$1").trim()
    if (text.isEmpty() || text.length > 300 || TECHNICAL.containsMatchIn(text)) return null
    return text
}
