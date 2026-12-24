package com.example.erp.app

import android.content.Context
import android.util.Base64
import com.example.erp.core.CallTimes
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.ByteArrayInputStream
import java.io.File
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.zip.GZIPInputStream

/** Recording on for one made-up person, and what a day's upload of it holds; used by the tests of the calls and the outbox too. */
internal class SpeedCatcher(private val app: Context, who: String = "a") : AutoCloseable {
    private val lockBefore = PhoneReports.lock
    private val todayBefore = Speed.today
    private val contactBefore = Account.reportsContact
    private val ok = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
    val lock = PlayedReportLock()
    val uploads = mutableListOf<Map<String, String?>>()
    var reply: Reply = Reply.Answer(200)
    var day = 100L
    val me = signedIn(who)

    fun signedIn(who: String) = PhoneReports.SignedIn(who, 1, { 1 }, Transport { method, args, id -> uploads += args + ("method" to method) + ("tracking" to id); reply })

    init {
        clean()
        PhoneReports.lock = lock
        Speed.today = { day }
        Account.reportsContact = "A Person, 00000 00000"
        noticed(true)
        start()
    }

    /** The person's OK on a notice that names the speed records ([Account.reportsNoticeRead]). */
    fun noticed(yes: Boolean) { ok.edit().putBoolean(Account.SPEED_NOTICE, yes).commit() }

    private fun clean() {
        Speed.stopped()
        File(app.noBackupFilesDir, "phone-reports").deleteRecursively()
        File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
    }

    fun start(who: PhoneReports.SignedIn = me, record: Boolean = true) = Speed.afterStart(app, who, PhoneReports.epochNow(), record)

    val folder get() = PhoneReports.speedDir(app)
    fun files(): List<File> = folder.listFiles().orEmpty().filter { it.name !in setOf("state", "pause") }.sortedBy { it.name }

    /** The next day's start: the one batch, its rows. */
    fun rows(): List<JSONObject> {
        Speed.drain()
        day++
        val before = uploads.size
        start()
        return uploads.drop(before).flatMap { rowsOf(it) }
    }

    fun rowsOf(upload: Map<String, String?>): List<JSONObject> =
        GZIPInputStream(ByteArrayInputStream(Base64.decode(upload["speed"], Base64.NO_WRAP))).bufferedReader().readLines().map(::JSONObject)

    override fun close() {
        clean()
        PhoneReports.lock = lockBefore
        Speed.today = todayBefore
        Account.reportsContact = contactBefore
        ok.edit().remove(Account.SPEED_NOTICE).commit()
    }
}

/** P336, step 1: who is recorded and when, kept sealed within the caps, one batch a day, and never in a caller's way. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class SpeedTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private lateinit var speed: SpeedCatcher

    @Before
    fun open() { speed = SpeedCatcher(app) }

    @After
    fun close() = speed.close()

    private fun call(name: String = "frappe.ping"): CallTimes = Speed.begin(name, UUID.randomUUID().toString())
    private fun record(n: Int) = repeat(n) { Speed.ended(call()) }

    @Test
    fun oneBatchADayWithItsHeaderAndTheSameBatchAgainUntilTaken() {
        record(3)
        Speed.drain()
        speed.start()
        assertTrue("not the same day", speed.uploads.isEmpty())
        speed.reply = Reply.NoConnection("no signal")
        assertEquals(3, speed.rows().size)
        val sent = speed.uploads.single()
        assertEquals(PhoneReports.METHOD, sent["method"])
        assertEquals("the request ID is the batch's own", sent["report_id"], sent["tracking"])
        // The server's own list (speed_rules.FIELDS); anything else is refused there.
        assertEquals(
            setOf("report_id", "kind", "occurred_at", "taken_at", "app_version", "app_build", "android_sdk", "device", "clock_offset_s", "rows_dropped", "speed"),
            sent.keys - "method" - "tracking",
        )
        assertEquals(listOf("speed", "0"), listOf(sent["kind"], sent["rows_dropped"]))
        assertFalse("its own pause, not the reports'", PhoneReports.rests(app, System.currentTimeMillis()))
        // It waits as it is, over its pause; what comes meanwhile waits for the next one.
        record(2)
        speed.day++
        speed.start()
        assertEquals("within the pause nothing goes", 1, speed.uploads.size)
        File(speed.folder, "pause").delete()
        speed.reply = Reply.Answer(200)
        speed.start()
        assertEquals(sent, speed.uploads.last())
        assertEquals(2, speed.rows().size)
        assertNotEquals(sent["report_id"], speed.uploads.last()["report_id"])
        assertTrue("all taken", speed.files().isEmpty())
        // Refused for good (speed_off): deleted, not sent again.
        record(1)
        speed.reply = Reply.Answer(417, null, mapOf("code" to "speed_off"))
        speed.rows()
        assertTrue(speed.files().isEmpty())
    }

    @Test
    fun keptSealedAndAnotherPersonsGoesUnsent() {
        record(Speed.BUFFER)
        Speed.drain()
        val kept = speed.files().single()
        val raw = String(kept.readBytes(), Charsets.ISO_8859_1)
        assertFalse(raw, "frappe" in raw || raw.startsWith("a\n"))
        assertTrue("the reports' own files are looked at alone", PhoneReports.kept(app).isEmpty() && kept.exists())
        speed.day++
        speed.start(speed.signedIn("b"))
        assertTrue("never sent under another person", speed.uploads.isEmpty())
        assertTrue(speed.files().isEmpty())
        // A file that names another person is never put into a batch either.
        File(speed.folder, "${System.currentTimeMillis()}-5-x.bin").writeBytes(speed.lock.seal("a\nrows".toByteArray())!!)
        speed.day++
        speed.start(speed.signedIn("b"))
        assertTrue(speed.uploads.isEmpty())
    }

    @Test
    fun nothingWithoutASignInWithItsNoticeReadNorWhileOff() {
        Speed.stopped()
        PhoneReports.forget(app)
        Speed.install(app)
        record(Speed.BUFFER)
        Speed.drain()
        assertFalse("nobody yet: nothing is kept", speed.folder.exists())
        // The reports' own start: no sign-in for it (nobody, or the notice not read) begins nothing.
        val before = PhoneReports.signIn
        try {
            PhoneReports.signIn = { _, _ -> null }
            PhoneReports.afterStart(app)
            Thread.sleep(300)
            record(Speed.BUFFER)
            Speed.drain()
            assertFalse(speed.folder.exists())
        } finally {
            PhoneReports.signIn = before
        }
        speed.start()
        record(Speed.BUFFER)
        Speed.drain()
        assertEquals(1, speed.files().size)
        speed.start(record = false)
        assertFalse("switched off: what was kept goes", speed.folder.exists())
        record(Speed.BUFFER)
        Speed.drain()
        assertFalse(speed.folder.exists())
        assertFalse("a server that does not send the setting takes none", com.example.erp.core.AppSettings.DEFAULTS.speedRecord)
    }

    /** The notice's text before 23 Dec 2026 did not name this record: an OK on it (P331's, all [PhoneReports.signIn] asks) allows none. */
    @Test
    fun anOkOnTheOldNoticeRecordsNobody() {
        PhoneReports.forget(app)
        val before = PhoneReports.signIn
        val settings = SettingsInUse.now
        val ok = app.getSharedPreferences(Account.FILE, Context.MODE_PRIVATE)
        val folder = speed.folder
        fun started() {
            PhoneReports.afterStart(app)
            while (Thread.getAllStackTraces().keys.any { it.name == "phone-report-start" }) Thread.sleep(10)
            record(Speed.BUFFER)
            Speed.drain()
        }
        try {
            SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS.with(com.example.erp.core.AppSettings.SPEED_RECORD, true)!!
            PhoneReports.signIn = { _, _ -> speed.me }
            speed.noticed(false)
            ok.edit().putBoolean(Account.REPORTS_NOTICE, true).commit()
            started()
            assertFalse("the old text", folder.exists())
            speed.noticed(true)
            SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS // the setting is no, or an older server sends none
            started()
            assertFalse("the OK alone", folder.exists())
            SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS.with(com.example.erp.core.AppSettings.SPEED_RECORD, true)!!
            started()
            assertEquals("a text that names it", 1, speed.files().size)
        } finally {
            PhoneReports.signIn = before
            SettingsInUse.now = settings
            ok.edit().clear().commit()
        }
    }

    /** Nothing measured before the recording began (the OK, or the setting's yes) is a row, also not after a restart of the app. */
    @Test
    fun whatBeganBeforeTheRecordingGivesNoRow() {
        val clock = SendJob.clock
        fun item(tapped: Long) = com.example.erp.core.Pending(UUID.randomUUID().toString(), "frappe.ping", emptyMap(), "a", "d", "k", "u", tapped, mark = com.example.erp.core.ClockMark(tapped, tapped, 3))
        fun at(ms: Long) = { com.example.erp.core.ClockMark(ms, ms, 3) }
        try {
            SendJob.clock = { com.example.erp.core.ClockMark(50_000, 50_000, 3) }
            speed.start(record = false)
            val early = call()
            speed.start()
            val late = call()
            Speed.ended(early)
            Speed.ended(late)
            assertEquals("the call begun after it alone", 1, speed.rows().size)
            val before = item(49_000)
            val after = item(51_000)
            for (one in listOf(before, after)) Speed.waited(one, "done", at(60_000), null)
            assertEquals(listOf(after.id), speed.rows().map { it["id"] })
            // The app starts again with the OK given: the same line between them; a call needs none.
            Speed.stopped()
            Speed.install(app)
            Speed.ended(call())
            for (one in listOf(before, after)) Speed.waited(one, "done", at(70_000), null)
            assertEquals(listOf("call", "wait"), speed.rows().map { it["k"] })
        } finally {
            SendJob.clock = clock
        }
    }

    /** The app locked while the reports went, before the recording began: the outbox says no server time then, the send job's copy does. */
    @Test
    fun aRecordingThatBeginsWhileLockedKnowsTheServersTime() {
        val clock = SendJob.clock
        val chip = SendSafe.chip
        fun item(tapped: Long) = com.example.erp.core.Pending(UUID.randomUUID().toString(), "frappe.ping", emptyMap(), "a", "d", "k", "u", tapped, offsetS = 3_600)
        try {
            SendSafe.chip = PlayedChip()
            Session.lock()
            assertTrue(SendSafe.ready(app) && SendBox.keepOffset(app, 3_600))
            assertEquals("the outbox cannot say it", null, OutboxStore.of(app).clockOffsetS)
            SendJob.clock = { com.example.erp.core.ClockMark(50_000, 50_000, 3) }
            speed.start(record = false)
            speed.start()
            val before = item(49_000)
            val after = item(51_000)
            for (one in listOf(before, after)) Speed.waited(one, "done", { com.example.erp.core.ClockMark(60_000, 60_000, 3) }, 3_600)
            assertEquals("the one tapped after it, never the one before", listOf(after.id), speed.rows().map { it["id"] })
        } finally {
            SendJob.clock = clock
            try { SendSafe.wipe(app) } finally { SendSafe.chip = chip }
        }
    }

    /** A sending of the speed batch that takes long never holds up a report's own (a sign-out's last try waits 5 s only). */
    @Test
    fun theBatchOnItsWayHoldsNoReportBack() {
        record(1)
        Speed.drain()
        PhoneReports.keep(app, "a", JSONObject().put("report_id", UUID.randomUUID().toString()).put("kind", "crash").toString(), System.currentTimeMillis())
        val hold = CountDownLatch(1)
        val asked = CountDownLatch(1)
        val slow = PhoneReports.SignedIn("a", 1, { 1 }, Transport { _, _, _ -> asked.countDown(); hold.await(); Reply.Answer(200) })
        speed.day++
        val batch = kotlin.concurrent.thread { speed.start(slow) }
        try {
            assertTrue(asked.await(10, java.util.concurrent.TimeUnit.SECONDS))
            val report = kotlin.concurrent.thread { PhoneReports.send(app, speed.me) }
            report.join(5_000)
            assertFalse("the report went meanwhile", report.isAlive)
            assertEquals("crash", speed.uploads.single()["kind"])
        } finally {
            hold.countDown()
            batch.join(10_000)
        }
    }

    @Test
    fun aNewProcessGoesOnForTheSamePerson() {
        record(1)
        Speed.flush(waitMs = 5_000)
        Speed.stopped()
        Speed.install(app)
        record(1)
        assertEquals(2, speed.rows().size)
    }

    /** A new process (a send job's too, before any start answer) goes on only while the OK and the contact still stand. */
    @Test
    fun aNewProcessRecordsNobodyWithoutTheOkOrTheContact() {
        fun rows(): Int {
            Speed.stopped()
            Speed.install(app)
            record(Speed.BUFFER)
            Speed.drain()
            return speed.files().size
        }
        speed.noticed(false)
        assertEquals("no OK", 0, rows())
        speed.noticed(true)
        val contact = Account.reportsContact
        Account.reportsContact = ""
        assertEquals("a build that names nobody to ask", 0, rows())
        Account.reportsContact = contact
        assertEquals("both", 1, rows())
    }

    /** Older than 7 days: gone at the next start of the process, not only when something is written or sent. */
    @Test
    fun aNewProcessDeletesWhatIsTooOld() {
        record(Speed.BUFFER)
        Speed.drain()
        val kept = speed.files().single()
        assertTrue(kept.renameTo(File(kept.parentFile, "${System.currentTimeMillis() - Speed.MAX_AGE_MS - 1}-${Speed.BUFFER}-old.bin")))
        Speed.stopped()
        Speed.install(app)
        Speed.drain()
        assertTrue(speed.files().isEmpty())
        record(1)
        assertEquals(1, speed.rows().size)
        assertEquals("counted", Speed.BUFFER.toString(), speed.uploads.last()["rows_dropped"])
    }

    /** The server refuses a time more than 10 minutes ahead: a phone whose clock is an hour ahead says the server's time. */
    @Test
    fun aClockThatIsAheadLosesNoBatch() {
        OutboxStoreTest.newStore()
        val box = OutboxStore.of(app)
        Session.open(ByteArray(32) { 7 })
        try {
            box.keepClock(-3_600)
            record(1)
            assertEquals(1, speed.rows().size)
            val sent = speed.uploads.single()
            assertEquals("-3600", sent["clock_offset_s"])
            for (name in listOf("occurred_at", "taken_at")) {
                val ahead = java.time.Instant.parse(sent[name]).toEpochMilli() - (System.currentTimeMillis() - 3_600_000)
                assertTrue("$name is $ahead ms from the server's time", ahead in -60_000..0)
            }
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun aForgetTakesWhatIsKeptInMemoryAndOnItsWay() {
        record(Speed.BUFFER + 1)
        val late = call()
        Speed.drain()
        PhoneReports.forget(app)
        assertFalse(speed.folder.exists())
        Speed.flush(waitMs = 5_000)
        assertFalse("the row in memory was not written afterwards", speed.folder.exists())
        speed.start()
        Speed.ended(late)
        assertTrue("a call begun before it is nobody's row", speed.rows().isEmpty())
        // In the middle of a write: neither the file nor its key stays.
        speed.start()
        record(1)
        speed.lock.during = { speed.lock.during = {}; PhoneReports.forget(app) }
        val write = PhoneReports.writeFile
        val written = mutableListOf<String>()
        PhoneReports.writeFile = { file, bytes -> written += file.name; write(file, bytes) }
        try { Speed.flush(waitMs = 5_000) } finally { PhoneReports.writeFile = write }
        assertTrue("a forget during the seal: never written at all: $written", written.none { it.endsWith(".bin") })
        assertTrue(speed.files().isEmpty())
        assertFalse(speed.lock.made)
    }

    @Test
    fun theOldestGoFirstWithinTheCapsAndAreCounted() {
        // Random IDs hardly shrink: 20,000 rows are well over the cap, and under ROWS_MOST.
        val times = 100
        val all = times * Speed.BUFFER
        fun fill() = repeat(times) { record(Speed.BUFFER); Speed.drain() }
        fun bytes() = speed.files().sumOf { it.length() }
        fun dropped() = speed.uploads.last()["rows_dropped"]!!.toInt()
        fill()
        val kept = speed.files()
        assertTrue("at the cap: ${bytes()}", bytes() in Speed.WAITING_BYTES * 9 / 10..Speed.WAITING_BYTES)
        val rows = kept.size * Speed.BUFFER
        assertTrue("some went: $rows", rows < all)
        val old = kept.first()
        assertTrue(old.renameTo(File(old.parentFile, "${System.currentTimeMillis() - Speed.MAX_AGE_MS - 1}-${Speed.BUFFER}-old.bin")))
        speed.reply = Reply.NoConnection("no signal")
        val held = rows - Speed.BUFFER
        assertEquals("older than 7 days: gone too", held, speed.rows().size)
        assertEquals(all - held, dropped())
        // A full batch waits and as many new rows as may: the most this ever holds.
        val batch = speed.files().single()
        fill()
        assertTrue("both full, under 1 MB: ${bytes()}", bytes() in 2 * Speed.WAITING_BYTES until 1_048_576)
        // The waiting batch grew too old: counted by its rows too. Every row was sent or counted.
        assertTrue(batch.renameTo(File(batch.parentFile, "batch-${System.currentTimeMillis() - Speed.MAX_AGE_MS - 1}-$held.bin")))
        File(speed.folder, "pause").delete()
        val sent = speed.rows().size
        assertTrue(sent in 1 until all)
        assertEquals(held + all, sent + dropped())
    }

    @Test
    fun aFaultOfTheRecordingNeverReachesACallNorHoldsItUp() {
        val hold = CountDownLatch(1)
        speed.lock.during = { hold.await() }
        record(Speed.BUFFER) // its write hangs
        val started = System.nanoTime()
        record(Speed.QUEUE + 500)
        assertTrue("the caller never waits", (System.nanoTime() - started) / 1_000_000 < 5_000)
        hold.countDown()
        Speed.drain()
        speed.lock.during = { throw IllegalStateException("the key store fell over") }
        record(Speed.BUFFER)
        Speed.drain()
        speed.lock.during = {}
        speed.lock.refuses = true
        record(Speed.BUFFER)
        Speed.drain()
        speed.lock.refuses = false
        assertTrue(speed.rows().size >= Speed.BUFFER)
        assertTrue("what the full queue dropped is counted", speed.uploads.last()["rows_dropped"]!!.toInt() >= 500)
    }

    /** The agreed line names the speed records only to a person who is recorded; everyone else reads P331's line. */
    @Test
    fun theVisibleLineNamesItOnlyWhereItIsRecorded() {
        val plain = "Reporting on: after a problem, or when asked, this app sends its own log and screen to the app team. Never other apps."
        val settings = SettingsInUse.now
        try {
            SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS
            assertEquals("their OK, but the server's setting is not yes", plain, PhoneReports.reportingOn(app))
            SettingsInUse.now = com.example.erp.core.AppSettings.DEFAULTS.with(com.example.erp.core.AppSettings.SPEED_RECORD, true)!!
            assertEquals(
                "Reporting on: after a problem, or when asked, this app sends its own log and screen to the app team, and once a day how fast it worked. Never other apps.",
                PhoneReports.reportingOn(app),
            )
            speed.noticed(false)
            assertEquals(plain, PhoneReports.reportingOn(app))
            speed.noticed(true)
            Account.reportsContact = ""
            assertEquals("a build that sends none", plain, PhoneReports.reportingOn(app))
        } finally {
            SettingsInUse.now = settings
        }
    }

    /** A row still being written while a wipe empties the folder: the wipe is still whole, never "not finished" for it. */
    @Test
    fun aRowWrittenWhileAWipeEmptiesTheFolderNeverFailsTheWipe() {
        val many = 3_000
        val write = PhoneReports.writeFile
        // A round only counts when the row reached the folder before it was gone; on a busy machine it may come too late, and
        // the round is played again. Never asserted, so a slow machine does not fail the test.
        for (round in 1..5) {
            speed.start()
            record(1)
            Speed.drain()
            repeat(many) { File(speed.folder, "1-1-$it.bin").createNewFile() }
            val writing = CountDownLatch(1)
            val wiped = CountDownLatch(1)
            val written = java.util.concurrent.atomic.AtomicBoolean()
            PhoneReports.writeFile = { file, bytes ->
                writing.countDown()
                val until = System.currentTimeMillis() + 10_000
                while ((speed.folder.list()?.size ?: 0) >= many && System.currentTimeMillis() < until) Unit // until the wipe is at the folder's files
                write(file, bytes) // throws when the folder is gone already
                written.set(true)
                wiped.await(10, java.util.concurrent.TimeUnit.SECONDS) // a slow phone is still writing: the writer's own clean-up comes later
            }
            try {
                Speed.flush()
                assertTrue(writing.await(5, java.util.concurrent.TimeUnit.SECONDS))
                assertTrue("the wipe is done", PhoneReports.forget(app))
            } finally {
                wiped.countDown()
                Speed.drain()
                PhoneReports.writeFile = write
            }
            assertFalse("and nothing came back", speed.folder.parentFile!!.exists())
            println("the race, round $round: the row was written: ${written.get()}")
            if (written.get()) break
        }
    }

    /** The second try hides nothing: what cannot be deleted still leaves the wipe unfinished, and a later one finishes it. */
    @Test
    fun aRowThatCannotBeDeletedStillLeavesTheWipeUnfinished() {
        record(1)
        Speed.flush(waitMs = 5_000)
        assertEquals(1, speed.files().size)
        assertTrue(speed.folder.setWritable(false)) // Linux, not as root: the build machines
        try {
            assertFalse(PhoneReports.forget(app))
            assertEquals(1, speed.files().size)
        } finally {
            speed.folder.setWritable(true)
        }
        assertTrue(PhoneReports.forget(app))
        assertFalse(speed.folder.exists())
    }
}
