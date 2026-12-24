package com.example.erp.app

import android.app.ActivityManager
import android.annotation.SuppressLint
import android.app.ApplicationExitInfo
import android.content.Context
import android.os.Build
import com.example.erp.core.CrashReport
import com.example.erp.core.RefusalCodes
import com.example.erp.core.Saver
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.io.File
import java.io.IOException
import java.time.Instant
import java.util.UUID
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Crash reports on the phone (P150; rules and path table in `core` CrashReport): an uncaught exception is written down
 * as one report, in the app's private no-backup folder, before the phone's own handler ends the app; the next start
 * answer of a signed-in person sends it (`report_crash`), once, under its own report ID. The report holds nothing
 * personal (no message, only this app's frames); it waits for the next start answer of a signed-in person (C10), and
 * goes with everything else at sign-out (`Account.wipe`, second review of 04187cb).
 *
 * Android 11 and later also keep how the app's last runs ended (`getHistoricalProcessExitReasons`): a freeze (ANR) or
 * a native crash since the last one read becomes the same one report ([readExits], C12 to C17), with the screen that was
 * on show, which the phone kept with that run ([at], `setProcessStateSummary`).
 */
object Crashes {
    private const val FILE = "crash-report.txt"

    /** The time of the newest end of the app already read (milliseconds); set to now at every sign-out. */
    private const val SEEN = "crash-exits-seen.txt"

    /** The screen on show: a fixed code name (C11), never data. */
    @Volatile private var screen: String? = null
    private val installed = AtomicBoolean(false)
    private val caught = AtomicBoolean(false)

    private fun file(context: Context) = File(context.noBackupFilesDir, FILE)

    /** Once per process (`ErpApp`): the phone's own handler still runs afterwards, so the app ends as before. */
    fun install(context: Context) {
        if (!installed.compareAndSet(false, true)) return
        val app = context.applicationContext
        Thread.setDefaultUncaughtExceptionHandler(handler(Thread.getDefaultUncaughtExceptionHandler()) { keep(app, it) })
    }

    /**
     * The handler: one report per crash ([write]: a second exception while the app ends writes nothing more), and
     * then always the phone's own handler [before], whatever writing the report did (second review of 04187cb).
     */
    internal fun handler(before: Thread.UncaughtExceptionHandler?, write: (Throwable) -> Unit) = Thread.UncaughtExceptionHandler { thread, error ->
        try {
            if (caught.compareAndSet(false, true)) write(error)
        } catch (e: Throwable) {
            // Writing the report failed (no space, an error in the report itself): the app is ending, nobody is left to
            // tell, and the crash must still reach the phone's own handler below.
        } finally {
            before?.uncaughtException(thread, error)
        }
    }

    /**
     * The screen on show now ([code]: a fixed code name such as `COCKPIT` or `MORE.ATTENDANCE`, null when none): kept in
     * memory for a crash, and, Android 11 and later, with this run at the phone, for a freeze or a native crash.
     */
    fun at(context: Context, code: String?) {
        screen = CrashReport.screen(code)
        if (Build.VERSION.SDK_INT >= 30) {
            runCatching { context.getSystemService(ActivityManager::class.java).setProcessStateSummary((screen ?: "").toByteArray()) }
        }
    }

    /** The screen on show now, by its code name (null: none, such as the sign-in or the lock). Read by phone reports (P331). */
    val screenNow: String? get() = screen

    /** For a test of [handler]: the next crash is written again. */
    internal fun armAgain() = caught.set(false)

    /**
     * Sign-out and a different person (`Account.wipe`): a kept report goes too, and an earlier end of the app is never
     * read for the next person (C16): the cut is now, or the newest end the phone recorded when that is later (a
     * clock set back).
     */
    @Synchronized
    fun forget(context: Context, now: Long = System.currentTimeMillis()): Boolean {
        val report = file(context)
        val gone = report.delete() || !report.exists() // P323: false when a kept report could not be deleted
        val newest = if (Build.VERSION.SDK_INT >= 30) ends(context)?.maxOfOrNull { it.timestamp } else null
        seen(context, maxOf(now, newest ?: now))
        return gone
    }

    /** The phone's record of how the app's runs ended (Android 11 and later), or null. */
    private fun ends(context: Context): List<ApplicationExitInfo>? = if (Build.VERSION.SDK_INT < 30) {
        null
    } else {
        runCatching { context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(context.packageName, 0, 0) }.getOrNull()
    }

    private fun seen(context: Context, at: Long) = try {
        File(context.noBackupFilesDir, SEEN).writeText(at.toString())
    } catch (e: IOException) {
        // ponytail: not written (no space): the next read takes the same end again and may send it a second time under
        // a new report ID; the server only counts it twice. A flag inside the report file if that ever matters.
    }

    /**
     * C14 to C17 (Android 11 and later; nothing below): the phone's record of how the app's runs ended since the last
     * read. Only the newest of a freeze, a native crash and a crash counts (one report, the newest, C9): a freeze or a
     * native crash becomes the kept report; a crash is already kept by [handler]; any other end (low memory, the person
     * closing the app, an update) has no kind the server takes and is passed over. The first read ever only marks the
     * time, so ends from before this version are not sent.
     */
    @Synchronized
    internal fun readExits(context: Context, now: Long = System.currentTimeMillis()) {
        if (Build.VERSION.SDK_INT < 30) return
        val before = try {
            File(context.noBackupFilesDir, SEEN).takeIf { it.isFile }?.readText()?.trim()?.toLongOrNull()
        } catch (e: IOException) {
            return // unreadable now: tried again at the next start
        }
        val ends = ends(context) ?: return
        if (before == null) return seen(context, now)
        val fresh = ends.filter { it.timestamp > before }
        // ponytail: by the phone's clock; a clock set back can hide an end until it passes the kept time again.
        val newest = fresh.filter { it.reason in KINDS }.maxByOrNull { it.timestamp }
        fresh.maxOfOrNull { it.timestamp }?.let { seen(context, it) }
        if (newest == null || newest.reason == ApplicationExitInfo.REASON_CRASH) return
        val stack = if (newest.reason == ApplicationExitInfo.REASON_ANR) {
            try {
                newest.traceInputStream?.use { CrashReport.anrStack(String(head(it, CrashReport.TRACE_BYTES)).lineSequence()) }
            } catch (e: Exception) {
                null // any fault of the phone's trace file: the freeze is still reported, by its first line
            } ?: CrashReport.ANR
        } else {
            CrashReport.NATIVE
        }
        val id = UUID.randomUUID().toString()
        val summary = newest.processStateSummary?.let { String(it) }
        write(context, id, CrashReport.report(id, KINDS.getValue(newest.reason), stack, BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE, Build.VERSION.SDK_INT, CrashReport.device(Build.MANUFACTURER, Build.MODEL), Instant.ofEpochMilli(newest.timestamp), summary))
    }

    /** At most the first [most] bytes of [stream] (C12: the main thread is near the start of the trace file). */
    private fun head(stream: java.io.InputStream, most: Int): ByteArray {
        val bytes = ByteArray(most)
        var read = 0
        while (read < most) {
            val n = stream.read(bytes, read, most - read)
            if (n < 0) break
            read += n
        }
        return bytes.copyOf(read)
    }

    // The REASON_ constants are ints the compiler copies in, and KINDS is only read under SDK_INT >= 30.
    @SuppressLint("InlinedApi")
    private val KINDS = mapOf(ApplicationExitInfo.REASON_ANR to "anr", ApplicationExitInfo.REASON_CRASH_NATIVE to "native", ApplicationExitInfo.REASON_CRASH to "crash")

    /** C9: the report of [error], replacing any kept one: one report at a time, the newest. */
    @Synchronized
    internal fun keep(context: Context, error: Throwable, at: Instant = Instant.now()) {
        val id = UUID.randomUUID().toString()
        write(context, id, CrashReport.report(id, error, BuildConfig.VERSION_NAME, BuildConfig.VERSION_CODE, Build.VERSION.SDK_INT, CrashReport.device(Build.MANUFACTURER, Build.MODEL), at, screen))
    }

    private fun write(context: Context, id: String, report: String) = try {
        file(context).writeText(id + "\n" + report)
    } catch (e: IOException) {
        // The app is ending and the folder took nothing: there is no one left to tell. The crash itself still
        // reaches the phone's own handler, which ends the app as before.
    }

    /** The kept report's ID and text, or null. A damaged file is removed: nothing in it could be sent. */
    @Synchronized
    internal fun kept(context: Context): Pair<String, String>? {
        val file = file(context)
        if (!file.isFile) return null
        val lines = try {
            file.readText().split("\n", limit = 2)
        } catch (e: IOException) {
            return null // unreadable now: tried again at the next start
        }
        if (lines.size != 2 || !com.example.erp.core.Requests.valid(lines[0]) || !lines[1].startsWith("{")) {
            file.delete()
            return null
        }
        return lines[0] to lines[1]
    }

    /**
     * After a start answer of a signed-in person ([transport] is the signed connection): the kept report goes through
     * the one Saver, its report ID also the request's tracking number, so a resend after a lost answer is a repeat
     * (C6). Kept for the next start when it could not be sent (C7). First the app's last ends are read ([readExits]).
     * Blocks: off the main thread.
     */
    fun send(context: Context, transport: Transport, tracer: Tracer) {
        try {
            readExits(context)
        } catch (e: Exception) {
            // The phone's exit record failed to read: a kept report still goes; the record is read again next start.
        }
        val (id, report) = kept(context) ?: return
        val codes = RefusalCodes(transport)
        val result = Saver(tracer, codes).save(id, "Crash report", CrashReport.METHOD, CrashReport.args(report))
        if (!CrashReport.keepAfter(result.outcome, codes.take(id))) synchronized(this) {
            // Only this report: a newer crash written meanwhile stays.
            if (kept(context)?.first == id) file(context).delete()
        }
    }
}
