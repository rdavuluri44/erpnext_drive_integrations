package com.example.erp.core

/*
 * P396 (the owner and the MD, 24 and 25 December 2026): a new role shows while the app is open. The server names what a person
 * may do by one number (`access_number` of the start answer; the header `X-Unformat-Access` of any other answer, only
 * when the call asked for it). It names no role and no site and gives nothing: another number, or the alert
 * `access_changed`, only makes the app read the start answer again, and that answer alone decides what is shown. No call
 * of its own: the question goes with a call the app makes anyway.
 *
 * Path table (one test per row in AccessWatchTest; times on the phone's steady clock):
 *
 * | #   | What happens                                              | What the app does                                      |
 * |-----|-----------------------------------------------------------|--------------------------------------------------------|
 * | AW1 | no start answer yet, or a server that sends no number     | nothing is asked and nothing compared                  |
 * | AW2 | the app came to the front                                 | the next call asks                                     |
 * | AW3 | 5 minutes since the last number (start answer or header)  | the next call asks; one call, not each of several      |
 * | AW4 | a question without an answer (no signal)                  | a call asks again after 30 s                           |
 * | AW5 | the same number                                           | nothing; the 5 minutes begin again                     |
 * | AW6 | another number                                            | the start answer is owed                               |
 * | AW7 | the alert `access_changed`                                | the start answer is owed, whatever the number says     |
 * | AW8 | a start answer with another number than the one before    | said once: "Your access has changed. ..."              |
 * | AW9 | a start answer with the same number, or the first one     | nothing is said                                        |
 * | AW10| an alert while a start answer is on its way               | that one may be older: another is still owed           |
 * | AW11| a start answer kept on the phone                          | its number is the one compared with; nothing is said   |
 * | AW12| signed out, or another person                             | everything is forgotten                                |
 */
class AccessWatch {
    private var held: Long? = null
    private var front = false
    private var asked: Long? = null
    private var heard = 0L

    /** How often the start answer was asked for (an alert, another number), and up to which of them one came. */
    private var wanted = 0
    private var done = 0

    /** The start answer must be read again. */
    val owed: Boolean @Synchronized get() = wanted > done

    /** AW2. */
    @Synchronized
    fun front() {
        front = true
        asked = null
    }

    /** Whether the call that leaves [now] asks for the number (AW1 to AW4). */
    @Synchronized
    fun asks(now: Long): Boolean {
        if (held == null || (!front && now - heard < EVERY_MS)) return false
        asked?.let { if (now - it < AGAIN_MS) return false }
        asked = now
        return true
    }

    /** A number came with an answer (null: none did). True: the start answer is owed. */
    @Synchronized
    fun heard(text: String?, now: Long): Boolean {
        val number = number(text) ?: return owed
        val mine = held ?: return owed
        front = false
        heard = now
        if (number != mine) wanted++
        return owed
    }

    /** AW7. */
    @Synchronized
    fun alert() {
        wanted++
    }

    /** A start answer is asked for now: what [started] is given back, so an alert that comes meanwhile stays owed (AW10). */
    @Synchronized
    fun begin(): Int = wanted

    /** AW8, AW9: the server's start answer, asked for at [begun], with its number. True: the person is told. */
    @Synchronized
    fun started(text: String?, begun: Int, now: Long): Boolean {
        val before = held
        held = number(text)
        done = maxOf(done, begun)
        front = false
        heard = now
        return before != null && held != null && held != before
    }

    /** AW11. */
    @Synchronized
    fun kept(text: String?) {
        if (held == null) held = number(text)
    }

    /** AW12. */
    @Synchronized
    fun forget() {
        held = null
        front = false
        asked = null
        done = wanted
    }

    companion object {
        /** The header of the question and of its answer. */
        const val HEADER = "X-Unformat-Access"

        /** The start answer's field. */
        const val FIELD = "access_number"

        /** AW3: "every few minutes". */
        const val EVERY_MS = 5 * 60_000L

        /** AW4. */
        const val AGAIN_MS = 30_000L

        /** Agreed with the owner, 25 December 2026: the line when the pages follow a new start answer. */
        const val UP_TO_DATE = "Your access has changed. The app is up to date."

        /** The page on screen was closed. Always true: what waits to be sent was sent by a tap and is said on its own line. */
        const val PAGE_CLOSED = "You can no longer use this page, so it was closed. If you typed something or took a photo and did not send it, it was not sent."

        private fun number(text: String?): Long? = text?.trim()?.takeIf { it.length in 1..18 && it.all { c -> c in '0'..'9' } }?.toLong()
    }
}

/**
 * P396: what is finished before the pages follow a changed access: an open fingerprint question, a running face capture,
 * a decision or another save on its way. Also [SETTLE_MS] after the last of them ended, so the step that follows (the
 * question after the photo, the save after the question, its answer on the page) is not cut off.
 */
class OpenWork(private val clock: () -> Long) {
    private var open = 0
    private var ended: Long? = null

    @Synchronized
    fun begin() {
        open++
    }

    @Synchronized
    fun end() {
        open = (open - 1).coerceAtLeast(0)
        ended = clock()
    }

    val busy: Boolean @Synchronized get() = open > 0 || ended?.let { clock() - it in 0 until SETTLE_MS } == true

    companion object {
        const val SETTLE_MS = 2_000L
    }
}
