package com.example.erp.app

import android.app.ActivityManager
import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.Build
import android.util.Base64
import com.example.erp.core.CallTimes
import com.example.erp.core.ClockMark
import com.example.erp.core.CrashReport
import com.example.erp.core.Pending
import com.example.erp.core.SpeedRecord
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.time.Instant
import java.time.LocalDate
import java.util.UUID
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.ThreadPoolExecutor
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import java.util.zip.GZIPOutputStream

/**
 * P336, step 1 (owner and MD, 22 Dec 2026): how fast the app works, kept on the phone and sent once a day through the
 * phone reports' upload (kind `speed`). What a row may hold is core [SpeedRecord]'s: times, sizes, counts, fixed words.
 *
 * - **Never in the way:** the caller only hands a row to a queue of [QUEUE] ([post]); everything else runs on this
 *   object's own thread; a full queue drops the row (counted); nothing thrown here reaches a caller.
 * - **Only for a person who tapped OK on a notice that names this record** ([Account.speedAllowed]; the
 *   reports' notice since 23 Dec 2026), while the server's `speed_record` is yes for them ([startNow]). From the tap on "Sign out" on
 *   nothing is recorded, written or sent ([ending]). Bound to them as a report is: [PhoneReports.forget] (a sign-out, another person, a wipe) takes the folder with the
 *   reports', and its epoch stops what is still in memory or on its way.
 * - **Kept** as the reports are (their key, in their folder): at most [WAITING_BYTES] of rows waiting and one batch made of
 *   as much (base64: a third more), under 1 MB in all; older than 7 days: never sent, gone when the app next starts or writes
 *   ([trim]); the oldest go first and are counted. Not sealed: [STATE], a keyed hash of the person, a day, a
 *   count and when the recording began.
 * - **Nothing from before it began:** a call on its way then, or an item tapped before, gives no row (the person's OK, or
 *   the setting's yes, may have come in between).
 * - No timer and no wake-up: rows are written at [BUFFER] of them, at the first one after [FLUSH_MS], when the app is left
 *   and at the end of a send job.
 */
@android.annotation.SuppressLint("StaticFieldLeak") // the application's context only
internal object Speed {
    private const val STATE = "state"
    private const val PAUSE = "pause"
    private const val BATCH = "batch-"
    const val QUEUE = 1_000
    const val BUFFER = 200
    const val FLUSH_MS = 60_000L
    const val WAITING_BYTES = 432L * 1024 // 7/3 of it, with the batch's own header and seal, is under 1 MB

    /** As the server's `ROWS_MOST`. */
    const val ROWS_MOST = 30_000
    const val MAX_AGE_MS = 7L * 24 * 60 * 60 * 1000

    /**
     * Whose rows, since which epoch, the day the last batch was made, rows dropped since, when the recording [began] (its
     * wall time by the server's clock; [Long.MAX_VALUE]: not known). [from]: the same as [System.nanoTime]; null: before
     * this process. Only [line] touches it.
     */
    private class On(val who: String, val e: Int, var day: Long, var dropped: Long, val began: ClockMark, val from: Long? = null)

    private var on: On? = null
    private val buffer = ArrayList<String>()
    private var firstMs = 0L
    private var firstAt = 0L
    private val lost = AtomicLong()

    @Volatile
    private var app: Context? = null

    /** Today, as a day number; a test sets its own. */
    internal var today: () -> Long = { LocalDate.now().toEpochDay() }

    private val line = ThreadPoolExecutor(1, 1, 30, TimeUnit.SECONDS, LinkedBlockingQueue(QUEUE), { Thread(it, "speed").apply { isDaemon = true; priority = Thread.MIN_PRIORITY } }, { _, _ -> lost.incrementAndGet() })
        .apply { allowCoreThreadTimeOut(true) }

    /** From the tap on "Sign out" until its wipe is done, also one a closed app left unfinished ([Account.signOutDue]). */
    private fun ending() = app?.let { Account.signOutDue(it) } == true

    /** [work] on this object's thread, recording ended first once a sign-out is asked for. Never throws. */
    private fun post(work: () -> Unit) {
        try {
            line.execute {
                try {
                    if (ending()) { on = null; buffer.clear() }
                    work()
                } catch (t: Throwable) {
                    // A row less, never a fault of the app.
                }
            }
        } catch (t: Throwable) {
            // As above.
        }
    }

    /** [post], waited for at most [ms]; null when it did not come in time. Never on the main thread. */
    private fun <T> ask(ms: Long, work: () -> T): T? {
        val done = java.util.concurrent.CompletableFuture<T?>()
        post { try { done.complete(work()) } finally { done.complete(null) } }
        return runCatching { done.get(ms, TimeUnit.MILLISECONDS) }.getOrNull()
    }

    /** Once per process: recording goes on for the person it was on for (a send job runs without a start answer). */
    fun install(context: Context) {
        app = context.applicationContext
        val e = PhoneReports.epochNow()
        post {
            val kept = runCatching { file(STATE).readText().split("\n") }.getOrNull()?.takeIf { it.size == 6 }
            if (kept == null || !Account.speedAllowed(app!!) || PhoneReports.moved(e) || ending()) return@post
            val began = ClockMark(kept[3].toLongOrNull() ?: return@post, kept[4].toLongOrNull() ?: return@post, kept[5].toIntOrNull() ?: return@post)
            val me = On(kept[0], e, kept[1].toLongOrNull() ?: 0L, kept[2].toLongOrNull() ?: 0L, began)
            on = me
            trim(me)
        }
    }

    /** A call begins: its marks. Never throws. */
    fun begin(name: String, requestId: String?): CallTimes = CallTimes(name, requestId, PhoneReports.epochNow())

    /** A call is over (once per call). */
    fun ended(times: CallTimes, why: String? = null) {
        times.stop(why)
        if (app != null) post { add(times.startedIn) { if (on?.from?.let { times.began - it < 0 } == true) null else times.row(net(), open()) } }
    }

    /** [item] left the offline send queue ([end]: core [SpeedRecord.WAIT_ENDS]). */
    fun waited(item: Pending, end: String, now: () -> ClockMark, offsetS: Long?) {
        if (app == null) return
        val e = PhoneReports.epochNow()
        val at = runCatching(now).getOrNull() ?: return
        post { add(e) { if (on?.let { SpeedRecord.madeSince(item, it.began) } == true) SpeedRecord.wait(item, end, at, offsetS, open()) else null } }
    }

    private fun add(e: Int, row: () -> String?) {
        if (on?.e != e) return // nobody's, or of a sign-in that ended
        val now = System.currentTimeMillis()
        val since = System.nanoTime() / 1_000_000
        val text = row() ?: return
        if (buffer.isEmpty()) { firstMs = now; firstAt = since }
        buffer += text
        if (buffer.size >= BUFFER || since - firstAt >= FLUSH_MS) write()
    }

    /** What is in memory goes to the disk; [waitMs]: waited for (a send job's process may stop right after). */
    fun flush(waitMs: Long = 0) {
        if (app == null) return
        if (waitMs > 0) ask(waitMs) { write() } else post { write() }
    }

    private fun write() {
        val me = on ?: return
        if (buffer.isEmpty()) return
        val rows = buffer.size
        val zipped = ByteArrayOutputStream().also { out -> GZIPOutputStream(out).use { gz -> for (row in buffer) gz.write((row + "\n").toByteArray()) } }.toByteArray()
        buffer.clear()
        if (!PhoneReports.sealed(app!!, file("$firstMs-$rows-${UUID.randomUUID()}.bin"), (me.who + "\n").toByteArray() + zipped, me.e)) me.dropped += rows
        trim(me)
    }

    /**
     * After a start answer of [me] (their notice read), off the main thread and after the reports: recording on or off
     * for them, and at most once a day what waits becomes one batch, which goes as a report does (the same rules, pauses
     * and sign-in checks; [PhoneReports.send]). A batch that did not go waits unchanged, and no new one is made meanwhile.
     */
    fun afterStart(context: Context, me: PhoneReports.SignedIn, e: Int, record: Boolean = SettingsInUse.now.speedRecord && Account.speedAllowed(context)) {
        app = context.applicationContext
        val waiting = ask(ASK_MS) { startNow(me.who, e, record); batch() }.orEmpty()
        // While the reports pause (a server in trouble, no signal) this waits too; its own pause never holds a report back.
        if (waiting.isEmpty() || PhoneReports.rests(context, System.currentTimeMillis())) return
        PhoneReports.send(context, me, e, files = waiting, pause = File(PhoneReports.speedDir(context), PAUSE), turn = this)
    }

    private const val ASK_MS = 20_000L

    private fun startNow(who: String, e: Int, record: Boolean) {
        if (PhoneReports.moved(e) || ending()) return
        val now = on
        if (record && now != null && now.who == who && now.e == e) return
        on = null
        buffer.clear()
        dir().deleteRecursively() // off, or another person's
        if (!record) return
        dir().mkdirs()
        val at = SendJob.clock(app!!)
        val offset = serverOffset()
        on = On(who, e, today(), 0, at.copy(wallMs = offset?.let { at.wallMs + it * 1000 } ?: Long.MAX_VALUE), System.nanoTime()).also(::save)
    }

    private fun save(me: On) = PhoneReports.write(file(STATE), me.e, with(me.began) { "${me.who}\n${me.day}\n${me.dropped}\n$wallMs\n$sinceBootMs\n$boot" }.toByteArray())

    /**
     * The server's clock minus the phone's. The outbox says it only while the app is open; locked, the send job's copy
     * does, kept by the same start answer.
     */
    private fun serverOffset(): Long? = runCatching { OutboxStore.of(app!!).clockOffsetS ?: SendBox.offset(app!!) }.getOrNull()

    private fun dir() = PhoneReports.speedDir(app!!)

    private fun file(name: String) = File(dir(), name)

    /** The kept files of rows ([batch]: the batch), oldest first, each with its time and its number of rows (its name's). */
    private fun files(batch: Boolean): List<Triple<File, Long, Int>> = dir().listFiles().orEmpty().filter { it.name != STATE && it.name != PAUSE && it.name.startsWith(BATCH) == batch }
        .map { file -> file.name.removePrefix(BATCH).removeSuffix(".bin").split("-").let { Triple(file, it[0].toLongOrNull() ?: 0L, it.getOrNull(1)?.toIntOrNull() ?: 0) } }.sortedBy { it.second }

    /** The caps: too old (or ahead of a clock set back), then the oldest of what waits. Every row that goes is counted. */
    private fun trim(me: On) {
        val now = System.currentTimeMillis()
        fun drop(kept: Triple<File, Long, Int>) { if (kept.first.delete()) me.dropped += kept.third }
        for (old in files(batch = true) + files(batch = false)) if (now - old.second > MAX_AGE_MS || old.second - now > PhoneReports.FUTURE_MS) drop(old)
        val waiting = files(batch = false).toMutableList()
        while (waiting.isNotEmpty() && (waiting.sumOf { it.first.length() } > WAITING_BYTES || waiting.sumOf { it.third } > ROWS_MOST)) drop(waiting.removeAt(0))
        me.dropped += lost.getAndSet(0)
        save(me)
    }

    /** The batch that waits, or today's made now from every row kept; none: empty. */
    private fun batch(): List<File> {
        val me = on ?: return emptyList()
        trim(me)
        files(batch = true).takeIf { it.isNotEmpty() }?.let { return it.map { kept -> kept.first } }
        if (me.day == today()) return emptyList()
        write()
        val waiting = files(batch = false)
        val head = (me.who + "\n").toByteArray()
        val parts = waiting.mapNotNull { (file, _, _) -> PhoneReports.lock.open(file.readBytes())?.takeIf { it.size > head.size && it.copyOf(head.size).contentEquals(head) }?.let { it.copyOfRange(head.size, it.size) } }
        if (parts.isEmpty()) return emptyList()
        val rows = waiting.sumOf { it.third }
        val now = System.currentTimeMillis()
        // The header's times by the server's clock, where its offset is known: it refuses one more than 10 minutes ahead.
        val offset = serverOffset()
        fun at(ms: Long) = Instant.ofEpochMilli(ms + (offset ?: 0) * 1000).toString()
        val fields = JSONObject().put("report_id", UUID.randomUUID().toString()).put("kind", KIND)
            .put("occurred_at", at(minOf(waiting.first().second, now))).put("taken_at", at(now))
            .put("app_version", BuildConfig.VERSION_NAME).put("app_build", BuildConfig.VERSION_CODE.toString())
            .put("android_sdk", Build.VERSION.SDK_INT.toString()).put("device", CrashReport.device(Build.MANUFACTURER, Build.MODEL) ?: JSONObject.NULL)
            .put("clock_offset_s", offset?.toString() ?: JSONObject.NULL)
            .put("rows_dropped", me.dropped.toString())
            // Each kept file is a whole gzip; gzips one after another are one gzip of all their text.
            .put("speed", Base64.encodeToString(ByteArrayOutputStream().also { out -> parts.forEach { out.write(it) } }.toByteArray(), Base64.NO_WRAP))
        val made = file("$BATCH$now-$rows.bin")
        if (!PhoneReports.sealed(app!!, made, head + fields.toString().toByteArray(), me.e)) return emptyList()
        waiting.forEach { it.first.delete() }
        me.day = today()
        me.dropped = 0
        save(me)
        return listOf(made)
    }

    const val KIND = "speed"

    /** The network in use now, by its kind, never its name; "none" also when the phone does not say. */
    private fun net(): SpeedRecord.Net = runCatching {
        val connectivity = app!!.getSystemService(ConnectivityManager::class.java)
        connectivity.getNetworkCapabilities(connectivity.activeNetwork)?.let { can ->
            val wifi = can.hasTransport(NetworkCapabilities.TRANSPORT_WIFI)
            SpeedRecord.Net(
                if (wifi) "wifi" else if (can.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) "mobile" else "other",
                !can.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_METERED), SpeedRecord.band(can.linkDownstreamBandwidthKbps),
                if (wifi && Build.VERSION.SDK_INT >= 29) SpeedRecord.signal(can.signalStrength) else null,
            )
        }
    }.getOrNull() ?: SpeedRecord.Net("none", false, "unknown", null)

    /** The app was in front. */
    private fun open(): Boolean = runCatching {
        ActivityManager.RunningAppProcessInfo().also(ActivityManager::getMyMemoryState).importance == ActivityManager.RunningAppProcessInfo.IMPORTANCE_FOREGROUND
    }.getOrDefault(false)

    /** For a test: everything handed over so far is done. */
    internal fun drain() { ask(10_000) { } }

    /** For a test: as a new process. */
    internal fun stopped() { ask(10_000) { on = null; buffer.clear(); lost.set(0) }; app = null }
}
