package com.example.erp.app

import android.app.ActivityManager
import android.app.Application
import android.content.Context
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.Process
import android.os.SystemClock
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import com.example.erp.core.CrashReport
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.time.Instant
import java.util.UUID
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import kotlin.concurrent.thread

/**
 * P331, phone reports, the log part (owner and MD, #225, 21 Dec 2026: in the production app; the screen part is
 * [ScreenCapture], kept apart so it can go on its own after the first 3 months). One fixed, read-only action, nothing
 * else: a report of this app's own process log (scrubbed, [scrub]), how the app's last runs ended (the phone's exit
 * record, with their times) and the screen part's picture. Taken:
 * - on request: a data-only push whose kind is [KIND] (nothing else in it is read; sent at normal priority by the
 *   server), at once; sent at once when the app is open and unlocked, else at the next start;
 * - after a crash, a freeze or a native crash: at the next start of a signed-in person, with the log of the run that ended;
 * - in a test version only, by itself when a red error sentence shows ([onError], P388): the same report as on request,
 *   of the kind `error`, which the server keeps and counts apart.
 *
 * Kept in the app's private no-backup folder, at most [KEEP] reports of at most [MAX_BYTES] each (the oldest go first);
 * sent with the phone's normal sign-in only, and only under the person who was signed in when it was taken. A sign-out
 * tries once more to send them ([sendLast]), then deletes what is left ([forget]).
 */
object PhoneReports {
    /** The server's receiving call (the server plan of 21 Dec 2026, section 2: this name, a thin wrapper in phone_app/api.py). */
    const val METHOD = "erpnext_drive_integrations.phone_app.api.upload_test_report"

    /** The push's kind that asks for a report (the server's `QUIET_KINDS`, sent at normal priority). */
    const val KIND = "test_report"

    /**
     * The agreed size (owner's review of PR #485): a report of at most 2 MB in all, its log at most 1.5 MB (UTF-8) and its
     * JPEG at most 0.5 MB as base64 text; under the server's own caps (test_report_rules.py: 2.5 MB, 2 MB, 1.5 MB).
     */
    const val MAX_BYTES = 2_097_152
    const val LOG_BYTES = 1_572_864
    const val PICTURE_BYTES = 524_288
    const val KEEP = 5
    private const val DIR = "phone-reports"
    private const val AUTO = "-auto.bin"
    private const val SEEN = "phone-report-exits-seen.txt"
    private const val LAST_PUSH = "phone-report-last-push.txt"
    private const val LAST_ERRORS = "phone-report-last-errors.txt"
    private const val REST = "phone-report-rest.txt"
    private const val REST_ERRORS = "phone-report-rest-errors.txt"
    private const val NAME_KEY = "phone-report-name-key.bin"

    /** After a 5xx, no sending for an hour (a server in trouble gets no upload at every start). */
    const val REST_MS = 60L * 60 * 1000

    /** After a 429 or no answer, no sending for 15 minutes (a weak site connection is not sent 2.5 MB at every opening). */
    const val REST_SHORT_MS = 15L * 60 * 1000

    /** A report dated later than now plus this (a clock set back) is deleted unsent, as one too old. */
    const val FUTURE_MS = 5L * 60 * 1000

    /** A kept report older than this is deleted unsent (the server keeps none longer either). */
    const val MAX_AGE_MS = 14L * 24 * 60 * 60 * 1000

    /** At most one report by push in this time. */
    const val PUSH_GAP_MS = 10L * 60 * 1000

    /** P388: at most one report by an error sentence in this time, not counted with the pushes. */
    const val ERROR_GAP_MS = 10L * 60 * 1000

    /** P388: a picture later than this after the sentence was drawn is no longer of that moment: then no report. */
    const val ERROR_FRESH_MS = 3_000L

    /** P388: the same sentence makes no second report in this time. */
    const val SAME_ERROR_MS = 60L * 60 * 1000
    private const val EXITS = 10

    /** Each exit's description is cut here, so the 10 stay within the server's 16,384 characters of `exits`. */
    private const val DESCRIPTION_CHARS = 1000

    /** Why the screen is not in a report (`screen_note`). */
    const val NOT_OPEN = "not_open"
    const val ENDED = "app_ended"
    const val BUSY = "busy"
    const val TOO_LARGE = "too_large"
    const val FAILED = "failed"
    const val PRIVATE = "private_screen"

    /**
     * The person signed in now, read once: a keyed hash of the account (never sent), the sign-in's number [made], how to
     * read the number again ([now]) and a connection bound to that sign-in.
     */
    internal class SignedIn(val who: String, val made: Int, val now: () -> Int, val transport: Transport)

    /**
     * Who is signed in: the sign-in's number and its person in one read ([Account.signedInAs]), the connection bound to
     * that number ([Account.transportFor]): after a sign-out or another person's sign-in every call of it answers 401 and
     * nothing goes under the next one's token. Null when nobody is signed in, and until the person has read the reports'
     * notice ([Account.reportsAllowed]: read first, then send): then nothing is taken, drawn, sent or deleted.
     * [e] is read before the person, so a [forget] that comes in between leaves no name key behind.
     */
    internal fun signedIn(context: Context, account: Account, e: Int = epoch.get()): SignedIn? =
        account.signedInAs()?.takeIf { account.reportsAllowed() }?.let { (made, who) -> SignedIn(hashOf(context, who, e), made, { account.signInNumber }, account.transportFor(made)) }

    /**
     * [signedIn] of the app's account, with the epoch its caller began in; a test sets its own. P323: nobody while a wipe is
     * due, asked before the account, which a wipe that hangs still holds.
     */
    internal var signIn: (Context, Int) -> SignedIn? = { context, e -> if (Account.wipeDue(context)) null else signedIn(context, Account.of(context), e) }

    /** The phone's own log of process [pid] since [since] (ms); a test sets its own (the computer has no `logcat`). */
    internal var logOf: (pid: Int, since: Long) -> String = ::log

    /** Seals each kept report ([KeyStoreLock]); a test sets its own (the computer has no key store). */
    internal var lock: Lock = KeyStoreLock

    /** Writes one file of P331; a test sets its own (a full storage, a [forget] in the middle of it). */
    internal var writeFile: (File, ByteArray) -> Unit = { file, bytes -> file.writeBytes(bytes) }

    /** How long a sign-out waits for its one sending ([sendLast]), in all. */
    const val LAST_SEND_MS = 5_000L

    /** [LAST_SEND_MS], asked once the sending has begun; a test sets its own, to end the wait at a moment it knows. */
    internal var lastSendMs: () -> Long = { LAST_SEND_MS }

    /** One sending of reports at a time; not this object's own lock, so a slow upload holds up no new report. */
    private val sending = Any()

    /** The same for the reports by an error sentence (P388), so one of them on its way holds no other report up. */
    private val sendingErrors = Any()

    /** One error sentence at a time ([errorShot]). */
    private val errors = Any()

    /** P388: how many parts on the screen now show pay, bank details or amounts, or may do so ([NoErrorPicture]). */
    internal val payShown = java.util.concurrent.atomic.AtomicInteger()

    /** The screen part, its only two uses (P331: removed after the first 3 months, with ScreenCapture.kt). */
    private fun installScreens(app: Application) = ScreenCapture.install(app) // screen part
    internal var screenNow: () -> Shot = ScreenCapture::capture // screen part

    /** Once per process (`ErpApp`): the screen part, and a report past its 14 days goes, also with nobody signed in. */
    fun install(app: Application) {
        installScreens(app)
        runCatching { kept(app) }
        runCatching { Speed.install(app) } // P336
    }

    /**
     * A push: true when it asked for a report (and is done with here). Only its kind is read; whatever else it carries
     * is ignored, so it can never be a command or a setting. Off the push's own thread, so alerts are never held up.
     * Nobody signed in: nothing (kept reports stay). At most one report by push in [PUSH_GAP_MS].
     */
    fun onPush(context: Context, data: Map<String, String>): Boolean {
        if (data["kind"] != KIND) return false
        report(context, auto = false) { app, e -> if (pushAllowed(app, System.currentTimeMillis(), e)) screenNow() else null }
        return true
    }

    /**
     * P388 (the owner and the MD, #225, 24 Dec 2026): a red error [sentence] is on the screen: the report a push asks for,
     * by itself. Only in a test version; the sentence goes nowhere but into the picture ([errorShot] keeps a keyed hash).
     * [here]: the sentence is still on the screen (asked on the main thread). Called on the main thread.
     */
    internal fun onError(context: Context, sentence: String, version: String = BuildConfig.VERSION_NAME, here: () -> Boolean) {
        if ("-test" !in version || Account.reportsContact.isEmpty()) return // no contact: this build sends no reports
        val seen = SystemClock.elapsedRealtime()
        val page = Crashes.screenNow
        report(context, auto = true) { app, e -> errorShot(app, sentence, e) { shotSoon(seen, page, here) } }
    }

    /**
     * The screen for a report the app takes by itself; null (no report) later than [ERROR_FRESH_MS] after [seen]. Without
     * its picture (the owner's review of #562): where pay may show ([payShown]) or the [page] is not known, and when the
     * sentence or its page is no longer the one on the screen. All asked in the one main-thread step that draws.
     */
    private fun shotSoon(seen: Long, page: String?, here: () -> Boolean): Shot? {
        val drawing = FutureTask<Shot?> {
            when {
                SystemClock.elapsedRealtime() - seen > ERROR_FRESH_MS -> null
                page == null || payShown.get() > 0 -> Shot(page, null, PRIVATE)
                !here() || Crashes.screenNow != page -> Shot(page, null, NOT_OPEN)
                else -> screenNow()
            }
        }
        Handler(Looper.getMainLooper()).post(drawing)
        return try {
            drawing.get(ERROR_FRESH_MS, TimeUnit.MILLISECONDS)
        } catch (e: TimeoutException) {
            drawing.cancel(false)
            null
        }
    }

    /** One report of this moment, kept and sent, on its own thread: when somebody is signed in and [shot] gives the screen. */
    private fun report(context: Context, auto: Boolean, shot: (Context, Int) -> Shot?) {
        val app = context.applicationContext
        thread(name = "phone-report") {
            try {
                val e = epoch.get()
                val me = signIn(app, e) ?: return@thread
                val screen = shot(app, e) ?: return@thread
                val mark = claim(app, me.who, e = e)
                take(app, me.who, if (auto) "error" else "request", Process.myPid(), Instant.now(), screen, mark.start, e, auto) { epoch.get() == e && me.now() == me.made }
                send(app, me, e)
            } catch (e: Exception) {
                // A report never ends the app; what was kept goes at the next start.
            }
        }
    }

    /**
     * After a start answer of a signed-in person (Account.start): on its own thread, so the start is never held: an end
     * of the app since this person's cut, then the sending.
     */
    fun afterStart(context: Context) {
        val app = context.applicationContext
        thread(name = "phone-report-start") {
            val e = epoch.get()
            val me = try {
                signIn(app, e)
            } catch (x: Exception) {
                null
            } ?: return@thread
            try {
                readExits(app, me.who, e = e) { epoch.get() == e && me.now() == me.made }
            } catch (x: Exception) {
                // The phone's exit record failed to read: what is kept still goes; read again at the next start.
            }
            try {
                send(app, me, e)
            } catch (x: Exception) {
                // Tried again at the next start.
            }
            try {
                Speed.afterStart(app, me, e) // P336: after the reports, by the same rules
            } catch (x: Exception) {
                // As the reports.
            }
        }
    }

    /**
     * A sign-out's one attempt (the owner, 22 Dec 2026: "at sign-out the phone first tries to send the unsent reports,
     * then deletes whatever is left"; the MD the same day: "ok"): what is kept is sent under [account]'s sign-in, which
     * is still good, on its own thread. Returns when that is done or given up, after [LAST_SEND_MS] at the latest, and at
     * once when nothing is kept; the caller then wipes ([forget]). P331's own pause after a failed send is not kept to:
     * there is no later try. The server's own Retry-After is (HttpTransport answers 429 by itself until then), and with
     * the app locked or its start not through (`Account.signedInAs`) nothing goes: the reports are then only deleted. A
     * call still on its way then writes nothing back ([send], [forget]'s epoch). Nothing is shown and nothing is thrown.
     * Never on the main thread, nor under the account's lock (the sending takes it).
     */
    internal fun sendLast(context: Context, account: Account) {
        if (dir(context).listFiles().orEmpty().none { it.isFile }) return // P336: speed records go unsent
        val e = epoch.get()
        val sending = thread(name = "phone-report-last") {
            try {
                signedIn(context, account, e)?.let { send(context, it, e, last = true) }
            } catch (x: Exception) {
                // What did not go is deleted with the rest.
            }
        }
        runCatching { sending.join(lastSendMs()) }
    }

    /**
     * Everything P331 keeps on the phone goes: the unsent reports, the speed records in their folder (P336), the mark, the name key, the push, error (P388) and pause times and
     * the reports' own key. Called at every sign-out, after its one attempt to send ([sendLast]), and when another person
     * signs in (`PhoneLock.forget`), when the server ended the sign-in (`Account.ended`: no session is left to send
     * with), at a key erase (5 misses, a new fingerprint), a deactivation (`account_disabled`, `no_access`) and the
     * server's order to remove face work. The sign-out is the owner's and the MD's decision of 22 Dec 2026; until then a
     * plain sign-out kept them (the MD, 21 Dec 2026, 18:22 IST: "i said no for this").
     * Not under this object's lock: Account calls it under its own, and [readExits] holds this one while it calls Account.
     * The [epoch] moves first: every write here checks it before writing and deletes what it wrote when it moved
     * meanwhile, so a report, mark, time or key being made while this runs does not survive it. Except when the app is killed
     * between that late write and its own clean-up: then a file nobody can open, or a mark or time without a name, is left.
     * P323: false when a file or the key stayed; each is tried all the same, and a sign-out's wipe then runs again.
     * A file is tried twice: one still being written meanwhile (a speed record, a report) keeps its folder from going the first time.
     */
    fun forget(context: Context): Boolean {
        epoch.incrementAndGet()
        val dir = context.noBackupFilesDir
        val files = listOf(DIR, SEEN, NAME_KEY, LAST_PUSH, LAST_ERRORS, REST, REST_ERRORS).map { File(dir, it) }.map { it.deleteRecursively() || it.deleteRecursively() }
        return lock.forget() && files.all { it }
    }

    /** Moved by every [forget]; a write begun before it keeps nothing. */
    private val epoch = java.util.concurrent.atomic.AtomicInteger()

    internal fun moved(e: Int) = epoch.get() != e

    internal fun epochNow() = epoch.get()

    /** [file] written unless a [forget] came since [e]; one that came meanwhile has it deleted again. False: not written. */
    internal fun write(file: File, e: Int, bytes: ByteArray): Boolean {
        if (moved(e)) return false
        val written = runCatching { writeFile(file, bytes) }.isSuccess
        if (moved(e)) file.delete()
        return written && !moved(e)
    }

    /** At most one report by push in [PUSH_GAP_MS] (by the phone's clock; a clock set back opens it). */
    @Synchronized
    internal fun pushAllowed(context: Context, now: Long, e: Int = epoch.get()): Boolean {
        val file = File(context.noBackupFilesDir, LAST_PUSH)
        val last = runCatching { file.readText().trim().toLong() }.getOrNull()
        if (last != null && now in last until last + PUSH_GAP_MS) return false
        write(file, e, now.toString().toByteArray())
        return !moved(e)
    }

    /**
     * P388: the screen ([draw]) for a report by an error sentence: at most one in [ERROR_GAP_MS], and none for the same
     * sentence in [SAME_ERROR_MS] (by the phone's clock, as [pushAllowed], read once it is this one's turn); else null. No
     * picture in time: the limits are not spent. Kept for that hour: each report's time and its sentence's keyed hash.
     * The file of the limits cannot be read or written: null too, so nothing goes without a limit.
     */
    internal fun errorShot(context: Context, sentence: String, e: Int = epoch.get(), clock: () -> Long = System::currentTimeMillis, draw: () -> Shot?): Shot? = synchronized(errors) {
        val now = clock()
        val file = File(context.noBackupFilesDir, LAST_ERRORS)
        val lines = if (file.exists()) runCatching { file.readLines() }.getOrNull() ?: return null else emptyList()
        val recent = lines.filter { line ->
            line.substringBefore(' ').toLongOrNull()?.let { now in it until it + SAME_ERROR_MS } == true
        }
        val hash = hashOf(context, sentence, e)
        if (recent.any { now < it.substringBefore(' ').toLong() + ERROR_GAP_MS || it.substringAfter(' ') == hash }) return null
        val shot = draw() ?: return null
        shot.takeIf { write(file, e, (recent + "$now $hash").joinToString("\n").toByteArray()) }
    }

    /** Whose ends the phone's exit record may report: [cut] the newest end read, [owner] the person, [start] their first cut. */
    internal data class Mark(val cut: Long, val owner: String, val start: Long)

    private fun markFile(context: Context) = File(context.noBackupFilesDir, SEEN)

    internal fun mark(context: Context): Mark? = runCatching {
        markFile(context).readText().split("\n").let { Mark(it[0].trim().toLong(), it[1].trim(), it[2].trim().toLong()) }
    }.getOrNull()

    private fun save(context: Context, mark: Mark, e: Int) = write(markFile(context), e, "${mark.cut}\n${mark.owner}\n${mark.start}".toByteArray())

    /**
     * [who]'s mark: a person not yet seen here (the first read, or another person than before) starts after every end
     * the phone already holds, so the first start of a new person never reports an earlier person's run.
     */
    @Synchronized
    internal fun claim(context: Context, who: String, now: Long = System.currentTimeMillis(), e: Int = epoch.get()): Mark {
        mark(context)?.takeIf { it.owner == who }?.let { return it }
        val newest = if (Build.VERSION.SDK_INT >= 30) ends(context, 0).maxOfOrNull { it.timestamp } else null
        val cut = maxOf(now, newest ?: now)
        return Mark(cut, who, cut).also { save(context, it, e) }
    }

    /** The phone's record of how the app's runs ended, newest first (Android 11 and later; empty below). */
    private fun ends(context: Context, most: Int): List<android.app.ApplicationExitInfo> = if (Build.VERSION.SDK_INT < 30) emptyList()
    else runCatching { context.getSystemService(ActivityManager::class.java).getHistoricalProcessExitReasons(context.packageName, 0, most) }.getOrNull().orEmpty()

    /** The newest crash, freeze or native crash after [who]'s cut becomes a report with its own run's log. */
    @Synchronized
    internal fun readExits(context: Context, who: String, now: Long = System.currentTimeMillis(), e: Int = epoch.get(), still: () -> Boolean) {
        // Claimed on every Android, so a later request's log starts at this start (Android 10 and older keep no exit record).
        val mark = claim(context, who, now, e)
        if (Build.VERSION.SDK_INT < 30) return
        val fresh = ends(context, 0).filter { it.timestamp > mark.cut }
        fresh.maxOfOrNull { it.timestamp }?.let { save(context, mark.copy(cut = it), e) }
        val end = fresh.filter { it.reason in ENDS }.maxByOrNull { it.timestamp } ?: return
        val screen = end.processStateSummary?.let { CrashReport.screen(String(it)) }
        take(context, who, ENDS.getValue(end.reason), end.pid, Instant.ofEpochMilli(end.timestamp), Shot(screen, null, ENDED), mark.start, e, still = still)
    }

    // The REASON_ constants are ints the compiler copies in; ENDS is only read under SDK_INT >= 30.
    @android.annotation.SuppressLint("InlinedApi")
    private val ENDS = mapOf(
        android.app.ApplicationExitInfo.REASON_CRASH to "crash", android.app.ApplicationExitInfo.REASON_ANR to "anr",
        android.app.ApplicationExitInfo.REASON_CRASH_NATIVE to "native",
    )

    /** The screen's code name, its picture (JPEG, base64) or why there is none. */
    data class Shot(val screen: String?, val picture: String?, val note: String?)

    /**
     * This app's own log of process [pid] only (the phone shows an app no other app's lines), from [since] (ms: the
     * person's own start, so no earlier person's lines), newest lines last.
     */
    private fun log(pid: Int, since: Long): String = try {
        val from = "%d.%03d".format(java.util.Locale.ROOT, since / 1000, since % 1000)
        val process = ProcessBuilder("logcat", "-d", "-v", "threadtime", "-t", from, "--pid=$pid").redirectErrorStream(true).start()
        try {
            process.inputStream.bufferedReader().use { it.readText() }
        } finally {
            process.waitFor(5, TimeUnit.SECONDS)
            process.destroy()
        }
    } catch (e: IOException) {
        ""
    }

    /** How the app's runs ended since [since] (this person's start; Android 11 and later), newest first; descriptions scrubbed. */
    internal fun exits(context: Context, since: Long): JSONArray {
        val list = JSONArray()
        if (Build.VERSION.SDK_INT < 30) return list
        ends(context, 0).filter { it.timestamp > since }.take(EXITS).forEach {
            list.put(JSONObject().put("at", Instant.ofEpochMilli(it.timestamp).toString()).put("reason", it.reason).put("status", it.status)
                .put("importance", it.importance).put("pid", it.pid).put("pss_kb", it.pss).put("rss_kb", it.rss).put("description", it.description?.let(::scrub)?.take(DESCRIPTION_CHARS) ?: JSONObject.NULL))
        }
        return list
    }

    /** [still]: the sign-in it was taken under is still the one in use; a report of a sign-in that changed meanwhile is dropped. */
    internal fun take(context: Context, who: String, kind: String, pid: Int, at: Instant, shot: Shot, since: Long, e: Int = epoch.get(), auto: Boolean = false, still: () -> Boolean) {
        val id = UUID.randomUUID().toString()
        val fields = JSONObject()
            .put("report_id", id).put("kind", kind).put("occurred_at", at.toString()).put("taken_at", Instant.now().toString())
            .put("app_version", BuildConfig.VERSION_NAME).put("app_build", BuildConfig.VERSION_CODE.toString())
            .put("android_sdk", Build.VERSION.SDK_INT.toString()).put("device", CrashReport.device(Build.MANUFACTURER, Build.MODEL) ?: JSONObject.NULL)
            .put("screen", shot.screen ?: JSONObject.NULL).put("screen_note", shot.note ?: JSONObject.NULL)
            // Timings: how long this process had run when asked (a request only; an ended run's own is not known).
            .put("process_started_ms", if (pid == Process.myPid()) runCatching { (android.os.SystemClock.uptimeMillis() - Process.getStartUptimeMillis()).toString() }.getOrNull() else null)
            .put("exits", exits(context, since).toString())
        val report = fit(fields, scrub(logOf(pid, since)), shot.picture)
        keep(context, who, report, e = e, auto = auto, still = still)
    }

    /** P331: the visible line that says reporting is on (More). */
    @Composable
    fun ReportingNote() = Text(reportingOn(androidx.compose.ui.platform.LocalContext.current), style = MaterialTheme.typography.bodyMedium, color = Look.Muted)

    /** P336: the line names the speed records only to a person whose speed is recorded: their OK ([Account.speedAllowed]) and the server's yes. */
    internal fun reportingOn(context: Context) = if (SettingsInUse.now.speedRecord && Account.speedAllowed(context)) REPORTING_ON_SPEED else REPORTING_ON

    const val REPORTING_ON = "Reporting on: after a problem, or when asked, this app sends its own log and screen to the app team. Never other apps."
    const val REPORTING_ON_SPEED = "Reporting on: after a problem, or when asked, this app sends its own log and screen to the app team, and once a day how fast it worked. Never other apps."

    /**
     * The report within the server's caps: a picture over [PICTURE_BYTES] goes (`screen_note` [TOO_LARGE]); the log
     * keeps its newest [LOG_BYTES] (`log_cut`); then, over [max] in all, the log loses more of its oldest lines and
     * last the picture goes. Every value is text, as it is sent; no `screenshot` key without a picture.
     */
    internal fun fit(fields: JSONObject, log: String, picture: String?, max: Int = MAX_BYTES, logMax: Int = LOG_BYTES, pictureMax: Int = PICTURE_BYTES): String {
        var shot = picture?.takeIf { it.length <= pictureMax }
        var text = log
        var cut = false
        // Each character is at least one byte, so dropping the excess in characters is enough.
        text.toByteArray().size.minus(logMax).takeIf { it > 0 }?.let { over ->
            text = text.drop(over).let { rest -> rest.substring(rest.indexOf('\n') + 1) }
            cut = true
        }
        while (true) {
            val report = JSONObject(fields.toString()).put("log", text).put("log_cut", if (cut) "1" else "0")
                .put("screen_captured", if (shot != null) "1" else "0")
            if (shot != null) report.put("screenshot", shot)
            if (shot == null && picture != null) report.put("screen_note", TOO_LARGE)
            val over = report.toString().toByteArray().size - max
            if (over <= 0 || (text.isEmpty() && shot == null)) return report.toString()
            // Each character is at least one byte of the report, so dropping [over] of them is enough.
            if (text.isNotEmpty()) {
                text = text.drop(over).let { rest -> rest.substring(rest.indexOf('\n') + 1) }
                cut = true
            } else {
                shot = null
            }
        }
    }

    private fun dir(context: Context) = File(context.noBackupFilesDir, DIR)

    /** P336: the speed records' folder ([Speed]), inside the reports' own, so whatever takes the reports takes them too. */
    internal fun speedDir(context: Context) = File(dir(context), Speed.KIND)

    /** The reports kept, oldest first; one older than [MAX_AGE_MS] (by the time in its name) is deleted unsent. */
    @Synchronized
    internal fun kept(context: Context, now: Long = System.currentTimeMillis()): List<File> =
        dir(context).listFiles()?.filter { it.isFile }?.sortedBy { it.name }.orEmpty().filter { file ->
            val at = file.name.substringBefore('-').toLongOrNull()
            (at != null && now - at <= MAX_AGE_MS && at - now <= FUTURE_MS).also { if (!it) file.delete() }
        }

    /**
     * [report] sealed ([lock]) with its [owner]; nothing is kept when it cannot be sealed or written whole, when [still]
     * says its sign-in changed, or when a [forget] came since [e] (then the file just written and the key a seal may have
     * made go again, however this ends). Then at most [KEEP]: the oldest go, but one the app took by itself at an error
     * ([auto], P388) before any other, so it never pushes out a crash, a freeze or a requested one.
     */
    @Synchronized
    internal fun keep(context: Context, owner: String, report: String, now: Long = System.currentTimeMillis(), e: Int = epoch.get(), auto: Boolean = false, still: () -> Boolean = { true }) {
        if (report.toByteArray().size > MAX_BYTES || moved(e) || !still()) return
        if (!sealed(context, File(dir(context), "$now-${UUID.randomUUID()}${if (auto) AUTO else ".bin"}"), (owner + "\n" + report).toByteArray(), e)) return
        val all = kept(context, now)
        all.sortedBy { !it.name.endsWith(AUTO) }.take((all.size - KEEP).coerceAtLeast(0)).forEach { it.delete() }
    }

    /** [plain] sealed into [file], whole or not at all; false: nothing kept. As [keep] says for a [forget] since [e]. */
    @Synchronized
    internal fun sealed(context: Context, file: File, plain: ByteArray, e: Int): Boolean {
        if (moved(e)) return false
        var whole = false
        try {
            val sealed = lock.seal(plain) ?: return false
            if (moved(e)) return false // a [forget] came while it was sealed: not even written
            file.parentFile?.mkdirs()
            writeFile(file, sealed)
            whole = true
        } catch (x: IOException) {
            return false // no space: nothing kept
        } finally {
            if (!whole) file.delete() // a part of a report
            if (moved(e)) {
                dir(context).deleteRecursively()
                lock.forget()
            }
        }
        return !moved(e)
    }

    /** A kept report's owner and text, or null when it does not open (another key, damaged). */
    internal fun open(file: File): Pair<String, String>? = try {
        lock.open(file.readBytes())?.toString(Charsets.UTF_8)?.split("\n", limit = 2)?.takeIf { it.size == 2 }?.let { it[0] to it[1] }
    } catch (e: IOException) {
        null
    }

    /**
     * Each kept report, oldest first, under [me]'s own sign-in: gone once the server took it (2xx) or refused it for
     * good (400, 413, 417); on anything else (429, 401, 403, 5xx, no answer) it is kept and the rest wait for the next
     * start. A report of another person, or one that does not open, is deleted, never sent. [last]: a sign-out's attempt,
     * which no pause holds back. One sending at a time in each [turn]. P336: the speed batch goes by the same
     * rules with its own [pause] and [turn], so neither its refusal nor its time on the way holds a report back. P388: so do
     * the reports by an error sentence, after the others, and not while those pause.
     */
    internal fun send(context: Context, me: SignedIn, e: Int = epoch.get(), last: Boolean = false) {
        send(context, me, e, { all -> all.filterNot { it.name.endsWith(AUTO) } }, pauseFile(context), sending, last)
        if (!last && rests(context, System.currentTimeMillis())) return
        send(context, me, e, { all -> all.filter { it.name.endsWith(AUTO) } }, File(context.noBackupFilesDir, REST_ERRORS), sendingErrors, last)
    }

    /** [send] for the kept reports that [which] picks, or the files it gives, with their own [pause] and [turn]. */
    internal fun send(context: Context, me: SignedIn, e: Int, which: (List<File>) -> List<File>, pause: File, turn: Any, last: Boolean = false): Unit = synchronized(turn) {
        if (!last && rests(context, System.currentTimeMillis(), pause)) return
        for (file in which(kept(context))) {
            // A late pass never touches what the next sign-in keeps: not even to delete it as another person's.
            if (me.now() != me.made || moved(e)) break
            val opened = open(file)
            val report = opened?.let { runCatching { JSONObject(it.second) }.getOrNull() }
            if (opened == null || opened.first != me.who || report == null) {
                file.delete()
                continue
            }
            val args = report.keys().asSequence().associateWith { key -> report.opt(key)?.takeIf { it != JSONObject.NULL }?.toString() }
            // The sign-in changed, or everything was forgotten, while it was read: it is not sent.
            if (me.now() != me.made || moved(e)) break
            val reply = me.transport.call(METHOD, args, report.optString("report_id"))
            // The sign-in changed, or everything was forgotten, while the call was on its way: its answer decides nothing.
            if (me.now() != me.made || moved(e)) break
            when {
                reply is Reply.Answer && reply.status in 500..599 -> rest(pause, System.currentTimeMillis(), REST_MS, e)
                reply is Reply.Answer && reply.status == 429 || reply is Reply.NoConnection -> rest(pause, System.currentTimeMillis(), REST_SHORT_MS, e)
            }
            if (reply is Reply.Answer && (reply.status in 200..299 || reply.status in FINAL)) file.delete() else break
        }
    }

    private fun pauseFile(context: Context) = File(context.noBackupFilesDir, REST)

    private fun rest(pause: File, now: Long, ms: Long, e: Int) = write(pause, e, "$now $ms".toByteArray())

    /** True within the rest after a 5xx ([REST_MS]) or a 429 or no answer ([REST_SHORT_MS]); a clock set back rests nothing. */
    internal fun rests(context: Context, now: Long, pause: File = pauseFile(context)): Boolean = runCatching {
        pause.readText().trim().split(' ').let { (at, ms) -> now in at.toLong() until at.toLong() + minOf(ms.toLong(), REST_MS) }
    }.getOrDefault(false)

    /** Refusals that would come again for the same report (invalid, too large, a rule of the server). */
    private val FINAL = setOf(400, 413, 417)

    /** Seals and opens a kept report. Only [seal] makes the key; [open] without one is null; [forget] takes it away. */
    internal interface Lock {
        fun seal(plain: ByteArray): ByteArray?
        fun open(sealed: ByteArray): ByteArray?

        /** False when the key may still be there. */
        fun forget(): Boolean
    }

    /**
     * P331's own key in Android's key store (AES-256-GCM): no fingerprint and usable while the screen is locked (a push
     * may ask then), as the second safe's (SendSafe); never in StrongBox (too slow for 2 MB). Made at its first use.
     */
    internal object KeyStoreLock : Lock {
        const val ALIAS = "phone-report-key"
        private const val STORE = "AndroidKeyStore"
        private const val AES_GCM = "AES/GCM/NoPadding"
        private const val IV_BYTES = 12

        /** The reports' key goes (nothing it sealed is kept any more); a key store that does not answer leaves it, and says so. */
        @Synchronized
        override fun forget(): Boolean = ChipKey.gone(ALIAS)

        /** The key kept, or null when there is none: a report being read while [forget] runs never makes a new one. */
        private fun key(): javax.crypto.SecretKey? =
            java.security.KeyStore.getInstance(STORE).apply { load(null) }.getKey(ALIAS, null) as? javax.crypto.SecretKey

        @Synchronized
        private fun made(): javax.crypto.SecretKey {
            key()?.let { return it }
            val spec = android.security.keystore.KeyGenParameterSpec.Builder(
                ALIAS, android.security.keystore.KeyProperties.PURPOSE_ENCRYPT or android.security.keystore.KeyProperties.PURPOSE_DECRYPT,
            ).setBlockModes(android.security.keystore.KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(android.security.keystore.KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setUserAuthenticationRequired(false)
                .setUnlockedDeviceRequired(false)
                .build()
            return javax.crypto.KeyGenerator.getInstance(android.security.keystore.KeyProperties.KEY_ALGORITHM_AES, STORE).apply { init(spec) }.generateKey()
        }

        override fun seal(plain: ByteArray): ByteArray? = try {
            val cipher = javax.crypto.Cipher.getInstance(AES_GCM).apply { init(javax.crypto.Cipher.ENCRYPT_MODE, made()) }
            cipher.iv + cipher.doFinal(plain)
        } catch (e: Exception) { // the phone's own key store throws more kinds than it documents
            null
        }

        override fun open(sealed: ByteArray): ByteArray? = try {
            val key = if (sealed.size <= IV_BYTES) null else key()
            if (key == null) null
            else javax.crypto.Cipher.getInstance(AES_GCM).apply { init(javax.crypto.Cipher.DECRYPT_MODE, key, javax.crypto.spec.GCMParameterSpec(128, sealed, 0, IV_BYTES)) }
                .doFinal(sealed, IV_BYTES, sealed.size - IV_BYTES)
        } catch (e: Exception) {
            null
        }
    }

    /**
     * The account as an HMAC-SHA256 with this install's own random key (in the app's private storage, never backed up):
     * the kept mark and reports never hold a plain hash of the mail address.
     */
    @Synchronized
    internal fun hashOf(context: Context, text: String, e: Int = epoch.get()): String {
        val file = File(context.noBackupFilesDir, NAME_KEY)
        val key = file.takeIf { it.length() == 32L }?.readBytes() ?: ByteArray(32).also { java.security.SecureRandom().nextBytes(it); write(file, e, it) }
        val mac = javax.crypto.Mac.getInstance("HmacSHA256").apply { init(javax.crypto.spec.SecretKeySpec(key, "HmacSHA256")) }
        // The same person in any case of letters (as Account's comparison of persons): one hash.
        return mac.doFinal(text.lowercase(java.util.Locale.ROOT).toByteArray()).joinToString("") { "%02x".format(it) }
    }

    private val RULES: List<Pair<Regex, String>> = listOf(
        // Authorization headers and bearer tokens, also as JSON ("Authorization":"...").
        Regex("""(?i)"?\b(proxy-)?authorization"?\s*[:=]\s*("[^"]*"|(\w+\s+)?[^\s,;"}]+)""") to "authorization: [removed]",
        Regex("""(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+""") to "Bearer [removed]",
        // Cookies: the rest of the line.
        Regex("""(?i)\b(set-)?cookie\s*[:=][^\n]*""") to "cookie: [removed]",
        // An API key and its secret as the server makes them (15 + 15), with or without a name before them.
        Regex("""(?<![A-Za-z0-9])[A-Za-z0-9]{15}:[A-Za-z0-9]{15}(?![A-Za-z0-9])""") to "[removed]",
        // Signed tokens (three base64url parts).
        Regex("""eyJ[\w-]*\.[\w-]+\.[\w-]*""") to "[removed]",
        // A message's text by its name (name=..., name: ... or "name":"..."): quoted, or else the rest of the line.
        Regex("""(?i)("?)\b([\w-]*(body|text|message|msg|sms|subject|content)[\w-]*)\1(\s*[:=]\s*)(?!\[removed\])("(\\.|[^"\\])*"|[^\n]+)""") to "$1$2$1$4[removed]",
        // A secret, token, password or code by its name, as name=value, name: value or "name":"value".
        Regex("""(?i)("?)\b([\w-]*(token|secret|password|passwd|cookie|session|sid|otp|pin|code|verifier|assertion|signature|nonce|csrf|api_?key)[\w-]*)\1(\s*[:=]\s*)(?!\[removed\])("(\\.|[^"\\])*"|[^\s,;&}\]]+)""") to "$1$2$1$4[removed]",
        // P392: a sign-in's `state`, by that name alone and only with a value like one (16 or more of base64url): a thread's
        // or a view's own "state: RUNNING" stays readable.
        Regex("""(?i)("?)\b(state)\1(\s*[:=]\s*)"?[A-Za-z0-9_-]{16,}"?""") to "$1$2$1$3[removed]",
        // Links: the address's path and query (invitation links, sign-in codes in a link); the host stays.
        Regex("""(?i)\b([a-z][a-z0-9+.-]*://[^\s/?#"']+)[^\s"']*""") to "$1/[removed]",
        // Mail addresses and long numbers (phone numbers).
        Regex("""[\w.+-]+@[\w-]+(\.[\w-]+)+""") to "[removed]",
        Regex("""(?<![\w.:])\+?\d{10,13}(?![\w.])""") to "[removed]",
        // Phone numbers written with spaces or dashes: a mobile (98765 43210, +91-98765-43210) or any with a country code.
        Regex("""(?<![\w.:+])(\+?91[\s-]?)?[6-9]\d{4}[\s-]\d{5}(?![\w.])""") to "[removed]",
        Regex("""\+\d{1,3}([\s-]\d{2,5}){2,4}(?![\w.])""") to "[removed]",
        // Sign-in tokens and codes without a name (30 letters and digits, with at least one digit: never a plain word).
        Regex("""(?<![A-Za-z0-9])(?=[A-Za-z0-9]*\d)[A-Za-z0-9]{30,}(?![A-Za-z0-9])""") to "[removed]",
        // Any other long run that looks like a key or token (push tokens): 32 or more of base64url, with a digit.
        Regex("""(?<![A-Za-z0-9_\-:+/=])(?=[A-Za-z0-9_\-:+/=]*\d)[A-Za-z0-9_\-:+/=]{32,}""") to "[removed]",
    )

    /**
     * Before anything is kept: tokens, cookies, Authorization headers, push tokens, sign-in codes, invitation links,
     * message bodies, mail addresses and phone numbers are replaced by `[removed]`. More is removed than needed rather
     * than less (a long ID of a record goes too).
     */
    fun scrub(text: String): String = text.split('\n').joinToString("\n") { line ->
        HEADER.matchEntire(line)?.let { it.groupValues[1] + clean(it.groupValues[2]) } ?: clean(line)
    }

    /** A log line's own start (time, process, thread, level): never cleaned, so its numbers are never taken for a phone number. */
    private val HEADER = Regex("""(\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}\s+\d+\s+\d+\s+[VDIWEFA]\s)(.*)""")

    private fun clean(text: String): String = RULES.fold(text) { out, (rule, with) -> rule.replace(out, with) }
}
