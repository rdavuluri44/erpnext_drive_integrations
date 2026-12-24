package com.example.erp.core

/**
 * P336, step 1 (owner and MD, 22 Dec 2026): how fast the app works, as rows of **times, sizes, counts and fixed code
 * words only**. One row per server call ([CallTimes]) and one per wait of the offline send queue ([wait]). A word that is
 * not on its list here becomes "other"; nothing free (a value, a name, a place, an address) has a way in. The server
 * checks each row by the same lists (`phone_app/speed_rules.py`; `tests/test_phone_speed.py` compares the two).
 */
object SpeedRecord {
    const val MAIL = "mail"
    const val MAIL_FILE = "mail_file"
    const val SIGNIN_TOKEN = "signin:token"
    const val SIGNIN_REVOKE = "signin:revoke"
    const val OTHER = "other"
    val FIXED_CALLS = listOf(MAIL, MAIL_FILE, SIGNIN_TOKEN, SIGNIN_REVOKE, OTHER)
    val CALL_ENDS = listOf("no_answer", "unsafe", "past_limit", "held")
    val WAIT_ENDS = listOf("done", "refused", "past_limit", "dropped")
    val NETS = listOf("wifi", "mobile", "other", "none")
    val BANDS = listOf("unknown", "under_1", "1_to_5", "5_to_20", "20_to_100", "over_100")
    val ERRORS = listOf(
        "SocketTimeoutException", "UnknownHostException", "ConnectException", "NoRouteToHostException",
        "PortUnreachableException", "SocketException", "InterruptedIOException", "EOFException", "ProtocolException",
        "SSLException", "SSLHandshakeException", "SSLProtocolException", "SSLPeerUnverifiedException", "IOException",
        "SecurityException", "NotJoined", OTHER,
    )
    private val METHOD = Regex("(erpnext_drive_integrations|frappe|hrms)\\.[a-z0-9_.]{1,110}")
    private val REQUEST_ID = Regex("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
    const val LONGEST_MS = 40L * 24 * 3600 * 1000
    const val LARGEST = 10_000_000_000L

    /** The phone's network as a row holds it: [kind] of [NETS], [band] of [BANDS], [signal] 0 to 4 (Wi-Fi only) or null. */
    data class Net(val kind: String, val metered: Boolean, val band: String, val signal: Int?)

    fun call(name: String): String = if (name in FIXED_CALLS || METHOD.matches(name)) name else OTHER

    fun error(e: Throwable): String = e.javaClass.simpleName.takeIf { it in ERRORS } ?: OTHER

    /** Android's own estimate of the downlink, in bands: six words tell nobody which network it was. */
    fun band(kbps: Int): String = when {
        kbps <= 0 -> BANDS[0]
        kbps < 1_000 -> BANDS[1]
        kbps < 5_000 -> BANDS[2]
        kbps < 20_000 -> BANDS[3]
        kbps < 100_000 -> BANDS[4]
        else -> BANDS[5]
    }

    /** Wi-Fi strength in bars, 0 (-100 dBm and weaker) to 4 (-55 dBm and stronger); not a dBm value: null. */
    fun signal(dbm: Int): Int? = if (dbm !in -130..0) null else ((dbm + 100) * 4 / 45).coerceIn(0, 4)

    internal fun id(text: String?): String? = text?.takeIf { REQUEST_ID.matches(it) }

    /** One JSON line. Every text in it is from a list or a pattern above, so nothing needs escaping. */
    internal fun line(fields: List<Pair<String, Any?>>): String =
        fields.filter { it.second != null }.joinToString(",", "{", "}") { (key, value) ->
            "\"$key\":" + when (value) {
                is Boolean -> if (value) "1" else "0"
                is String -> "\"$value\""
                else -> value.toString()
            }
        }

    /**
     * One wait of the offline send queue: [item] left it at [now] ([end] of [WAIT_ENDS]) after waiting since the tap. Null
     * when its request ID is not one of the app's own (nothing could be matched with it).
     */
    fun wait(item: Pending, end: String, now: ClockMark, offsetNowS: Long?, open: Boolean): String? {
        val id = id(item.id) ?: return null
        if (end !in WAIT_ENDS) return null
        return line(listOf(
            "k" to "wait", "call" to call(item.method), "id" to id, "at" to now.wallMs.coerceAtLeast(1), "waited" to waitedMs(item, now, offsetNowS),
            "end" to end, "offline" to !item.online, "open" to open,
        ))
    }

    /**
     * From the tap to [now]: since its clocks were noted (a send copy's: later than the tap) on the time since boot, while
     * the phone has not restarted ([BackgroundSend.ageNow]); else on the wall clocks, each put right by the server-time
     * offset known then (one known offset stands for both). Never negative.
     */
    internal fun waitedMs(item: Pending, now: ClockMark, offsetNowS: Long?): Long {
        val ms = BackgroundSend.ageNow(item, now)?.let { it - item.madeAt }
            ?: (now.wallMs - item.madeAt + ((offsetNowS ?: item.offsetS ?: 0) - (item.offsetS ?: offsetNowS ?: 0)) * 1000)
        return ms.coerceIn(0, LONGEST_MS)
    }

    /**
     * Whether [item] was tapped after the recording [began] (its wall time by the server's clock): only then is its wait
     * recorded. By the server-time offset each kept at its own moment, so a phone clock changed later moves neither; and,
     * where the item's clocks were noted in the same run of the phone, by the time since boot too. Not to be told: no.
     */
    fun madeSince(item: Pending, began: ClockMark): Boolean {
        val tap = item.offsetS?.let { item.madeAt + it * 1000 }
        if (tap != null && tap <= began.wallMs) return false
        val mark = item.mark?.takeIf { it.boot >= 0 && it.boot == began.boot } ?: return tap != null
        return mark.sinceBootMs - (mark.wallMs - item.madeAt) > began.sinceBootMs
    }
}

/**
 * The marks of one server call, set where it happens (`HttpTransport`) and read once at its end. Two threads touch it (the
 * call's own and the one waiting for it, which may give up first): the first [stop] wins, later marks are dropped.
 * [startedIn]: the phone reports' epoch it began in, so a call that outlives a sign-out is never kept.
 */
class CallTimes(
    name: String, requestId: String?, val startedIn: Int,
    private val at: Long = System.currentTimeMillis(), private val nano: () -> Long = System::nanoTime,
) {
    private val call = SpeedRecord.call(name)
    private val id = SpeedRecord.id(requestId)
    /** When it began, on the phone's steady clock ([nano]). */
    val began = nano()
    private var tunnel = false
    private var turn: Long? = null
    private var connect: Long? = null
    private var out: Long? = null
    private var first: Long? = null
    private var up = 0L
    private var down = 0L
    private var sent = false
    private var status: Int? = null
    private var end: String? = null
    private var err: String? = null
    private var ms: Long? = null

    private fun now() = ((nano() - began) / 1_000_000).coerceIn(0, SpeedRecord.LONGEST_MS)

    private inline fun mark(set: () -> Unit) = synchronized(this) { if (ms == null) set() }

    /** Its connection is opened through the private network; never told (held, refused before that): not. */
    fun tunnelled() = mark { tunnel = true }

    /** Its turn among the app's own calls came (P333: at most 4 at once). */
    fun turned() = mark { turn = now() }

    /** Connected (name lookup and TLS done); a request without a [body] is on its way with it. */
    fun connected(body: Boolean) = mark { if (connect == null) connect = now(); if (!body) sent = true }

    /** The whole body was written. */
    fun written(bytes: Int) = mark { out = now(); up = bytes.toLong(); sent = true }

    /** The answer's first byte: its status, handed on. */
    fun answered(code: Int): Int = code.also { mark { first = now(); if (code in 100..599) status = code } }

    /** Bytes of the answer read. */
    fun read(bytes: Int) = mark { down = (down + bytes).coerceAtMost(SpeedRecord.LARGEST) }

    /** The call's own network fault. */
    fun failed(e: Throwable, unsafe: Boolean) = mark { if (end == null) { end = if (unsafe) "unsafe" else "no_answer"; err = SpeedRecord.error(e) } }

    /** It is over ([why]: `past_limit` or `held`, when it did not end by itself). */
    fun stop(why: String? = null) = mark {
        ms = now()
        if (end == null) end = why
        if (end == null && status == null) end = "no_answer"
    }

    /** The row, once [stop]ped. */
    fun row(net: SpeedRecord.Net, open: Boolean): String = synchronized(this) {
        SpeedRecord.line(listOf(
            "k" to "call", "call" to call, "id" to id, "at" to at.coerceAtLeast(1), "ms" to (ms ?: now()), "turn" to turn, "connect" to connect, "out" to out, "first" to first,
            "up" to up, "down" to down, "sent" to sent, "status" to status, "end" to end, "err" to err, "net" to net.kind, "metered" to net.metered,
            "band" to net.band, "signal" to net.signal, "private" to tunnel, "open" to open,
        ))
    }
}
