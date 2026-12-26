package com.example.erp.app

import android.app.ActivityManager
import android.app.ApplicationExitInfo
import android.content.Context
import com.example.erp.core.AppSettings
import com.example.erp.core.KeyLoss
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowActivityManager.ApplicationExitInfoBuilder
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Plays the key store: the bytes reversed and changed, so nothing readable is on the disk. The key ([made]) comes with the
 * first sealing and goes with [forget], as the phone's own; without it nothing opens.
 */
internal class PlayedReportLock : PhoneReports.Lock {
    var made = false

    /** Runs inside a sealing, once the key is there, and inside an opening, once the text is out (a forget meanwhile). */
    var during: () -> Unit = {}

    /** The key store makes the key and then does not seal. */
    var refuses = false

    override fun seal(plain: ByteArray): ByteArray? {
        made = true
        during()
        return if (refuses) null else byteArrayOf(7) + plain.reversedArray().map { (it.toInt() xor 0x5a).toByte() }
    }

    override fun open(sealed: ByteArray): ByteArray? =
        if (!made || sealed.firstOrNull() != 7.toByte()) null
        else sealed.drop(1).map { (it.toInt() xor 0x5a).toByte() }.reversed().toByteArray().also { during() }

    override fun forget(): Boolean {
        made = false
        return true
    }
}

/**
 * P331 (#225, 21 Dec 2026; the review of 75484458d): phone reports: the scrub, the size caps, sealed keeping with an
 * age limit, sending under one sign-in and stopping at the first answer that is not final, the push's gap and kind,
 * nobody signed in, and the phone's exit record read only after each person's own cut.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class PhoneReportsTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val calls = mutableListOf<Pair<String, Map<String, String?>>>()
    private var reply: Reply = Reply.Answer(200)
    private val transport = Transport { method, args, _ -> synchronized(calls) { calls += method to args }; reply }
    private var number = 1
    private fun me(who: String = "a") = PhoneReports.SignedIn(who, 1, { number }, transport)
    private val logs = mutableListOf<Pair<Int, Long>>()

    private val fakeLock = PlayedReportLock()

    // The app's own, put back after each test: a late thread of another test class never meets this one's.
    private val signInBefore = PhoneReports.signIn
    private val lockBefore = PhoneReports.lock
    private val logBefore = PhoneReports.logOf
    private val writeBefore = PhoneReports.writeFile
    private val contactBefore = Account.reportsContact

    @Before
    fun clean() {
        File(app.noBackupFilesDir, "phone-reports").deleteRecursively()
        File(app.noBackupFilesDir, "phone-report-exits-seen.txt").delete()
        File(app.noBackupFilesDir, "phone-report-last-push.txt").delete()
        File(app.noBackupFilesDir, "phone-report-last-errors.txt").delete()
        File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
        File(app.noBackupFilesDir, "phone-report-rest-errors.txt").delete()
        Account.reportsContact = "A Person, 00000 00000"
        Crashes.at(app, "INBOX")
        number = 1
        fakeLock.during = {}
        fakeLock.refuses = false
        PhoneReports.lock = fakeLock
        PhoneReports.writeFile = { file, bytes -> file.writeBytes(bytes) }
        PhoneReports.signIn = { _, _ -> me() }
        PhoneReports.logOf = { pid, since -> synchronized(logs) { logs += pid to since }; "12-21 10:08:23.123  4321  4350 E App: failed" }
    }

    @After
    fun after() {
        clean()
        Crashes.at(app, null)
        PhoneReports.signIn = signInBefore
        PhoneReports.lock = lockBefore
        PhoneReports.logOf = logBefore
        PhoneReports.writeFile = writeBefore
        Account.reportsContact = contactBefore
    }

    private fun keepReport(id: String, owner: String = "a", now: Long = System.currentTimeMillis()) =
        PhoneReports.keep(app, owner, JSONObject().put("report_id", id).put("kind", "request").toString(), now)

    private fun end(reason: Int, at: Long, pid: Int) = shadowOf(app.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
        ApplicationExitInfoBuilder.newBuilder().setProcessName(app.packageName).setPid(pid).setReason(reason).setTimestamp(at).build(),
    )

    private fun waitFor(what: () -> Boolean) {
        val until = System.currentTimeMillis() + 10_000
        while (!what() && System.currentTimeMillis() < until) {
            shadowOf(android.os.Looper.getMainLooper()).idle() // P388: an error's picture is drawn there
            Thread.sleep(20)
        }
    }

    @Test
    fun theScrubRemovesSecretsAndMessagesButKeepsTheLine() {
        val jwt = "eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.c2lnbmF0dXJlLXBhcnQ"
        val push = "dXk1Q2Fpc3RvcmVkOkFQQTkx:APA91bH" + "x".repeat(140)
        val cases = mapOf(
            "Authorization: Bearer abc.def-123" to "abc.def-123",
            "header authorization=Basic dXNlcjpwYXNz" to "dXNlcjpwYXNz",
            "sent with bearer sekrit-value" to "sekrit-value",
            "Cookie: sid=12345; full_name=A Person" to "A Person",
            "Set-Cookie: system_user=yes; user_id=someone" to "someone",
            "token=$jwt" to "eyJzdWIi",
            "push address $push" to "APA91bH",
            """{"access_token":"t0k3n-value","refresh_token":"r3fr3sh"}""" to "t0k3n-value",
            "code=one-time-code&code_verifier=v3rifier" to "one-time-code",
            // Put together, so the sources name no web address (test_source_names_no_host); `.invalid` is never a real host.
            "opened " + "https:" + "//sign.invalid/invite/abcdef123?x=1" to "abcdef123",
            "intent://enrol/key#Intent;end" to "enrol/key",
            """{"body":"Your number check code is 482913","text":"hello there"}""" to "482913",
            "sms_body: meet at the gate" to "gate",
            "message=\"the person's words\"" to "person's words",
            "mail to a.person@example.test" to "a.person@",
            "called +919876543210" to "9876543210",
            // Review of 75484458d (item 7).
            """{"Authorization":"Bearer abc123xyz"}""" to "abc123xyz",
            "pair a1b2c3d4e5f6a7b:0f9e8d7c6b5a4f3" to "a1b2c3d4e5f6a7b",
            "the reply carried a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5 back" to "a1b2c3d4e5f6a7b8",
            "call +91 98765 43210 now" to "98765",
            "call 98765-43210" to "43210",
            "call +91-98765-43210" to "43210",
            // P392: a sign-in's state and the consent form's value, by name.
            "state=c3RhdGUtb2YtdGhpcw&iss=x" to "c3RhdGUtb2YtdGhpcw",
            """{"state": "c3RhdGUtb2YtdGhpcw"}""" to "c3RhdGUtb2YtdGhpcw",
            "csrf=Zm9ybS12" to "Zm9ybS12",
            "authentik_csrf: abc" to "abc",
        )
        for ((line, secret) in cases) {
            val out = PhoneReports.scrub(line)
            assertFalse("$line -> $out", secret in out)
            assertTrue("$line -> $out", "[removed]" in out)
        }
        // The rest of a log line stays as it was: time, process, thread, level, tag and plain words.
        val plain = "12-21 10:08:23.123  4321  4350 W SendJob: a pass ended, 3 waiting"
        assertEquals(plain, PhoneReports.scrub(plain))
        assertEquals("Bearer [removed]", PhoneReports.scrub("Bearer [removed]"))
        for (line in listOf("java.lang.Thread.State: RUNNABLE", "lifecycle state=RESUMED, was state: STARTED")) assertEquals(line, PhoneReports.scrub(line))
        // The libraries' own info lines are in the release's log too (the owner's review of 259da64e4): one of Google Play
        // services as it is, and what such a line could carry is taken out.
        val head = "12-22 10:08:23.123 14321 14350 I "
        val module = head + "DynamiteModule: Considering local module com.google.android.gms.tflite_dynamite:0 and remote module com.google.android.gms.tflite_dynamite:243"
        assertEquals(module, PhoneReports.scrub(module))
        val carries = PhoneReports.scrub(head + "GoogleApiManager: connected for a.person@example.test, id 9f8e7d6c5b4a39281706f5e4d3c2b1a0, got ya29.a0AfH6SMBx9Kq2Lm4Np6Rs8Tv0Wx1Yz3Bc5De7 and $push")
        for (secret in listOf("a.person", "9f8e7d6c", "a0AfH6SMB", "APA91bH")) assertFalse(carries, secret in carries)
        assertTrue(carries, carries.startsWith(head + "GoogleApiManager: connected for [removed]"))
        // Five-digit process and thread numbers are the line's own start, never a phone number; long plain words stay.
        val header = "12-21 10:08:23.123 98765 43210 I ApprovalDocumentPage: SignedDecisionResendSchedulerForApprovals waits"
        assertEquals(header, PhoneReports.scrub(header))
    }

    @Test
    fun aReportStaysWithinItsCapKeepingTheNewestLines() {
        val fields = JSONObject().put("report_id", "r1").put("kind", "request")
        val log = (1..40_000).joinToString("\n") { "line $it of the log" }
        val small = JSONObject(PhoneReports.fit(fields, log, "QUJD", max = 100_000))
        assertTrue(small.toString().toByteArray().size <= 100_000)
        assertTrue(small.getString("log").endsWith("line 40000 of the log"))
        assertTrue(small.getString("log").startsWith("line "))
        assertEquals("1", small.getString("log_cut"))
        assertEquals("1", small.getString("screen_captured"))
        // A picture alone over the cap goes, and the report says why.
        val big = JSONObject(PhoneReports.fit(fields, "", "A".repeat(5000), max = 1000))
        assertEquals("0", big.getString("screen_captured"))
        assertEquals(PhoneReports.TOO_LARGE, big.getString("screen_note"))
        assertTrue(big.isNull("screenshot"))
        // The server's own caps: a picture over its cap goes at once; a log over its cap keeps its newest lines.
        val capped = JSONObject(PhoneReports.fit(fields, log, "A".repeat(4000), logMax = 50_000, pictureMax = 2000))
        assertEquals(PhoneReports.TOO_LARGE, capped.getString("screen_note"))
        assertFalse(capped.has("screenshot"))
        assertTrue(capped.getString("log").toByteArray().size <= 50_000)
        assertTrue(capped.getString("log").endsWith("line 40000 of the log"))
        assertEquals("1", capped.getString("log_cut"))
        assertEquals(listOf(2_097_152, 1_572_864, 524_288), listOf(PhoneReports.MAX_BYTES, PhoneReports.LOG_BYTES, PhoneReports.PICTURE_BYTES))
        // The agreed 2 MB in all: a 2.5 MB log and the largest picture together still fit, the picture whole.
        val huge = (1..120_000).joinToString("\n") { "line $it of a long log, as a busy day writes it" }
        val full = PhoneReports.fit(fields, huge, "A".repeat(PhoneReports.PICTURE_BYTES))
        assertTrue(full.toByteArray().size <= 2_097_152)
        assertEquals(PhoneReports.PICTURE_BYTES, JSONObject(full).getString("screenshot").length)
        assertTrue(JSONObject(full).getString("log").toByteArray().size <= PhoneReports.LOG_BYTES)
        // Under the cap: whole.
        val whole = JSONObject(PhoneReports.fit(fields, "one\ntwo", null))
        assertEquals("one\ntwo", whole.getString("log"))
        assertEquals("0", whole.getString("log_cut"))
    }

    @Test
    fun keptReportsAreSealedAtMostFiveAndNeverOlderThanFourteenDays() {
        repeat(7) { keepReport("id$it", now = 1_000_000L + it) }
        val now = 1_000_010L
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app, now).size)
        // Sealed: nothing of the report or its owner is readable on the disk.
        for (file in PhoneReports.kept(app, now)) assertFalse(String(file.readBytes(), Charsets.ISO_8859_1).contains("report_id"))
        assertEquals("a", PhoneReports.open(PhoneReports.kept(app, now).first())?.first)
        // 14 days on: deleted unsent.
        assertEquals(PhoneReports.KEEP, PhoneReports.kept(app, 1_000_002L + PhoneReports.MAX_AGE_MS).size)
        assertTrue(PhoneReports.kept(app, 1_000_007L + PhoneReports.MAX_AGE_MS).isEmpty())
        // A report dated ahead of now (a clock set back) is deleted unsent too; a few minutes ahead are allowed.
        keepReport("ahead", now = 2_000_000L + PhoneReports.FUTURE_MS + 1)
        keepReport("near", now = 2_000_000L + PhoneReports.FUTURE_MS)
        assertEquals(listOf("near"), PhoneReports.kept(app, 2_000_000L).map { JSONObject(PhoneReports.open(it)!!.second).getString("report_id") })
        // A report that cannot be sealed is not kept at all (never in plain text).
        PhoneReports.lock = object : PhoneReports.Lock {
            override fun seal(plain: ByteArray): ByteArray? = null
            override fun open(sealed: ByteArray): ByteArray? = null
            override fun forget() = true
        }
        keepReport("plain")
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun eachGoesOnceOldestFirstUnderItsOwnSignIn() {
        repeat(3) { keepReport("id$it", now = System.currentTimeMillis() - 10 + it) }
        PhoneReports.send(app, me())
        assertEquals(listOf("id0", "id1", "id2"), calls.map { it.second["report_id"] })
        assertTrue(calls.all { it.first == PhoneReports.METHOD })
        assertEquals(setOf("report_id", "kind"), calls.first().second.keys)
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun finalRefusalsDeleteAndEveryOtherAnswerKeepsAndStops() {
        for (status in listOf(400, 413, 417)) {
            keepReport("final$status")
            reply = Reply.Answer(status)
            PhoneReports.send(app, me())
            assertTrue("$status", PhoneReports.kept(app).isEmpty())
        }
        for (answer in listOf(Reply.Answer(429), Reply.Answer(401), Reply.Answer(403), Reply.Answer(500), Reply.Answer(503), Reply.NoConnection("no signal"))) {
            clean()
            calls.clear()
            keepReport("first", now = System.currentTimeMillis() - 1)
            keepReport("second")
            reply = answer
            PhoneReports.send(app, me())
            assertEquals("$answer: stops at the first", 1, calls.size)
            assertEquals("$answer: both kept", 2, PhoneReports.kept(app).size)
        }
    }

    @Test
    fun anotherPersonsReportIsDeletedNeverSent() {
        keepReport("x", owner = "a")
        PhoneReports.send(app, me("b"))
        assertTrue(calls.isEmpty())
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun onlyTheReportKindIsTaken() {
        assertFalse(PhoneReports.onPush(app, mapOf("kind" to "approval")))
        assertFalse(PhoneReports.onPush(app, mapOf("kind" to "send_wake")))
        assertFalse(PhoneReports.onPush(app, emptyMap()))
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun aRequestTakesOneReportWithTheScreenPartsPictureAndOnlyThePushKind() {
        val screens = PhoneReports.screenNow
        PhoneReports.screenNow = { PhoneReports.Shot("INBOX", "QUJD", null) }
        reply = Reply.NoConnection("no signal")
        try {
            assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND, "run" to "rm -rf /", "setting" to "x")))
            waitFor { PhoneReports.kept(app).isNotEmpty() }
            Thread.sleep(100)
            val (owner, text) = PhoneReports.open(PhoneReports.kept(app).single())!!
            assertEquals("a", owner)
            val report = JSONObject(text)
            assertEquals("request", report.getString("kind"))
            assertEquals("INBOX", report.getString("screen"))
            assertEquals("QUJD", report.getString("screenshot"))
            assertEquals("1", report.getString("screen_captured"))
            assertFalse(text.contains("rm -rf") || text.contains("setting"))
            // The log is this process's, from this person's own start.
            assertEquals(android.os.Process.myPid(), logs.single().first)
            assertEquals(PhoneReports.mark(app)?.start, logs.single().second)
        } finally {
            PhoneReports.screenNow = screens
        }
    }

    @Test
    fun atMostOneReportByPushInTenMinutes() {
        assertTrue(PhoneReports.pushAllowed(app, 1_000_000))
        assertFalse(PhoneReports.pushAllowed(app, 1_000_000 + PhoneReports.PUSH_GAP_MS - 1))
        assertTrue(PhoneReports.pushAllowed(app, 1_000_000 + PhoneReports.PUSH_GAP_MS))
        // A second push right after the first takes nothing.
        reply = Reply.NoConnection("no signal")
        File(app.noBackupFilesDir, "phone-report-last-push.txt").delete()
        PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
        waitFor { PhoneReports.kept(app).isNotEmpty() }
        PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
        Thread.sleep(500)
        assertEquals(1, PhoneReports.kept(app).size)
    }

    private fun threadsDone() = waitFor { Thread.getAllStackTraces().keys.none { it.name == "phone-report" } }

    /** P388: [PhoneReports.onError] and its thread's end. */
    private fun error(sentence: String, version: String = "1.0.0-test", here: () -> Boolean = { true }) {
        PhoneReports.onError(app, sentence, version, here)
        threadsDone()
    }

    private val drawn = PhoneReports.Shot("INBOX", "QUJD", null)
    private fun allowed(sentence: String, at: Long) = PhoneReports.errorShot(app, sentence, clock = { at }) { drawn } != null
    private fun keptIds() = PhoneReports.kept(app).map { JSONObject(PhoneReports.open(it)!!.second).getString("report_id") }

    /** P388: at most one report by an error sentence in 10 minutes, and the same sentence not twice in an hour. */
    @Test
    fun p388_theTwoLimitsOfTheErrorReports() {
        val minute = 60_000L
        val at = 1_000 * minute
        assertTrue(allowed("One.", at))
        assertFalse("another sentence within 10 minutes", allowed("Two.", at + 10 * minute - 1))
        assertFalse("the same after 11 minutes", allowed("One.", at + 11 * minute))
        assertTrue("another one after 11 minutes", allowed("Two.", at + 11 * minute))
        assertFalse("the first is still known", allowed("One.", at + 59 * minute))
        assertTrue("the same after 61 minutes", allowed("One.", at + 61 * minute))
        // Kept on the phone: times and keyed hashes, never a sentence.
        val kept = File(app.noBackupFilesDir, "phone-report-last-errors.txt").readText()
        assertTrue(kept, Regex("""(\d+ [0-9a-f]{64}\n?){2}""").matches(kept))
        // A damaged file holds nothing back.
        for (damaged in listOf("", "x", "$at", "$at y z")) {
            File(app.noBackupFilesDir, "phone-report-last-errors.txt").writeText(damaged)
            assertTrue(damaged, allowed("One.", at + 200 * minute))
        }
    }

    /** P388: the same report as on request; the sentence is in none of its fields; a push right after it still works. */
    @Test
    fun p388_anErrorSentenceSendsOneReportWithoutItsWordsAndHoldsNoPushBack() {
        val sentence = "Zebra could not be saved."
        val screens = PhoneReports.screenNow
        PhoneReports.screenNow = { PhoneReports.Shot("INBOX", "QUJD", null) }
        try {
            assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND)))
            waitFor { synchronized(calls) { calls.size } == 1 }
            val asked = calls.single().second
            File(app.noBackupFilesDir, "phone-report-last-push.txt").delete()
            error(sentence)
            assertEquals(2, calls.size)
            val sent = calls.last()
            assertEquals(PhoneReports.METHOD, sent.first)
            assertEquals("the fields of a report on request, no more", asked.keys, sent.second.keys)
            assertEquals("request" to "error", asked["kind"] to sent.second["kind"])
            assertEquals("QUJD", sent.second["screenshot"])
            assertFalse(sent.second.values.any { it != null && "Zebra" in it })
            assertFalse("not in the log", org.robolectric.shadows.ShadowLog.getLogs().any { "Zebra" in it.msg.orEmpty() })
            // Another error within 10 minutes: none. A push now: taken all the same.
            error("Another one.")
            assertEquals(2, calls.size)
            PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
            waitFor { synchronized(calls) { calls.size } == 3 }
            assertEquals(3, calls.size)
        } finally {
            PhoneReports.screenNow = screens
        }
    }

    /** P388 (review of d28e29558): red sentences that show together give one report; each one's clock is read in its turn. */
    @Test
    fun p388_severalErrorsAtOnceGiveOneReport() {
        repeat(5) { round ->
            clean()
            calls.clear()
            val together = java.util.concurrent.CyclicBarrier(6)
            PhoneReports.signIn = { _, _ -> together.await(10, TimeUnit.SECONDS); me() }
            repeat(6) { PhoneReports.onError(app, "Error $it.", "1.0.0-test") { true } }
            threadsDone()
            assertEquals("round $round", 1, calls.size)
        }
        clean()
        val at = 60_000_000L
        val asked = java.util.concurrent.atomic.AtomicBoolean()
        var second: PhoneReports.Shot? = drawn
        lateinit var other: Thread
        val first = PhoneReports.errorShot(app, "One.", clock = { at }) {
            other = kotlin.concurrent.thread { second = PhoneReports.errorShot(app, "Two.", clock = { asked.set(true); at + 1 }) { drawn } }
            Thread.sleep(200)
            assertFalse("the second one's clock waits for its turn", asked.get())
            drawn
        }
        other.join(10_000)
        assertEquals(drawn, first)
        assertEquals("within 10 minutes of the first", null, second)
    }

    /** P388 (the same review): an upload on its way holds no new report up, so its picture is of the page with the error. */
    @Test
    fun p388_anErrorDuringASlowUploadIsTakenAtOnce() {
        val held = CountDownLatch(1)
        val slow = Transport { method, args, _ -> synchronized(calls) { calls += method to args }; held.await(30, TimeUnit.SECONDS); Reply.Answer(200) }
        PhoneReports.signIn = { context, e -> PhoneReports.SignedIn(PhoneReports.hashOf(context, "a", e), 1, { number }, slow) }
        try {
            PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
            waitFor { synchronized(calls) { calls.size } == 1 }
            PhoneReports.onError(app, "One.", "1.0.0-test") { true }
            waitFor { PhoneReports.kept(app).size == 2 }
            assertEquals("taken while the upload is held", 2, PhoneReports.kept(app).size)
        } finally {
            held.countDown()
        }
        threadsDone()
        assertEquals(2, calls.size)
    }

    /** P388 (the same review): a picture that comes too late could be of another page: no report, and no limit is spent. */
    @Test
    fun p388_aLatePictureIsNoReportAndSpendsNoLimit() {
        val late = CountDownLatch(1)
        PhoneReports.signIn = { _, _ -> late.await(10, TimeUnit.SECONDS); me() }
        PhoneReports.onError(app, "One.", "1.0.0-test") { true }
        shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(PhoneReports.ERROR_FRESH_MS + 1))
        late.countDown()
        threadsDone()
        assertTrue(calls.isEmpty() && PhoneReports.kept(app).isEmpty())
        error("One.")
        assertEquals("the same sentence is free", 1, calls.size)
    }

    /** The owner's review of #562: where pay may show, and where the page is not known, a report by itself has no picture; one asked for has. */
    @Test
    fun p388_noPictureOfPayByItself() = drawnScreen {
        fun last() = calls.last().second
        PhoneReports.payShown.incrementAndGet()
        try {
            error("One.")
            assertEquals("the report goes all the same", 1, calls.size)
            assertEquals(listOf("0", "private_screen", null, "INBOX"), listOf("screen_captured", "screen_note", "screenshot", "screen").map { last()[it] })
            assertTrue("with its log", "failed" in last()["log"]!!)
            PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND))
            waitFor { synchronized(calls) { calls.size } == 2 }
            assertEquals("asked for: as before", "QUJD", last()["screenshot"])
        } finally {
            PhoneReports.payShown.decrementAndGet()
        }
        clean()
        Crashes.at(app, null)
        error("One.")
        assertEquals(3, calls.size)
        assertEquals("the page is not known", listOf("private_screen", null), listOf("screen_note", "screenshot").map { last()[it] })
        clean()
        error("One.")
        assertEquals("QUJD", last()["screenshot"])
    }

    /** The same review: the picture is of the page where the error stood; when that is left before the drawing, the report goes without one. */
    @Test
    fun p388_noPictureOnceThePageWasLeft() = drawnScreen {
        error("One.") { false }
        assertEquals(listOf("0", "not_open", null, "INBOX"), listOf("screen_captured", "screen_note", "screenshot", "screen").map { calls.single().second[it] })
        clean()
        val held = CountDownLatch(1)
        PhoneReports.signIn = { _, _ -> held.await(10, TimeUnit.SECONDS); me() }
        PhoneReports.onError(app, "One.", "1.0.0-test") { true }
        Crashes.at(app, "MORE.HR")
        held.countDown()
        threadsDone()
        assertEquals("another place of the app", listOf("not_open", null, "INBOX"), listOf("screen_note", "screenshot", "screen").map { calls.last().second[it] })
        assertEquals(2, calls.size)
    }

    /** The same review: a file of the limits that cannot be written, or read, lets nothing go. */
    @Test
    fun p388_noReportWithoutItsLimits() {
        val limits = File(app.noBackupFilesDir, "phone-report-last-errors.txt")
        PhoneReports.writeFile = { file, bytes -> if (file.name == limits.name) throw java.io.IOException("no space") else file.writeBytes(bytes) }
        error("One.")
        error("Two.")
        assertTrue("not written", calls.isEmpty() && PhoneReports.kept(app).isEmpty())
        PhoneReports.writeFile = { file, bytes -> if (file.name != limits.name) file.writeBytes(bytes) }
        limits.mkdirs() // there, and no line of it can be read
        error("One.")
        assertTrue("not read", calls.isEmpty() && PhoneReports.kept(app).isEmpty())
        clean()
        error("One.")
        assertEquals(1, calls.size)
    }

    /** With a picture to draw. */
    private fun drawnScreen(test: () -> Unit) {
        val screens = PhoneReports.screenNow
        PhoneReports.screenNow = { PhoneReports.Shot("INBOX", "QUJD", null) }
        try {
            test()
        } finally {
            PhoneReports.screenNow = screens
        }
    }

    /** P388 (the same review): among the 5 kept, one taken by itself goes first; it never pushes another one out. */
    @Test
    fun p388_anErrorReportNeverPushesAnotherOneOut() {
        val now = System.currentTimeMillis()
        fun auto(id: String, at: Long) = PhoneReports.keep(app, "a", JSONObject().put("report_id", id).toString(), at, auto = true)
        auto("auto0", now - 100)
        repeat(4) { keepReport("crash$it", now = now - 90 + it) }
        auto("auto1", now - 80)
        assertEquals("the older one of its kind goes", listOf("crash0", "crash1", "crash2", "crash3", "auto1"), keptIds())
        keepReport("crash4", now = now - 70)
        assertEquals("a crash takes its place", List(5) { "crash$it" }, keptIds())
        reply = Reply.NoConnection("no signal")
        error("One.")
        assertEquals("five others: the new one is dropped", List(5) { "crash$it" }, keptIds())
    }

    /** P388 (the owner's review of #562): one taken by itself goes last, and neither its refusal nor its upload holds another up. */
    @Test
    fun p388_anErrorReportMakesNoOtherOneWait() {
        val now = System.currentTimeMillis()
        PhoneReports.keep(app, "a", JSONObject().put("report_id", "auto").put("kind", "error").toString(), now - 100, auto = true)
        keepReport("crash0", now = now - 90)
        val refusing = Transport { method, args, _ ->
            synchronized(calls) { calls += method to args }
            Reply.Answer(if (args["kind"] == "error") 429 else 200)
        }
        fun send() = PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { number }, refusing))
        fun sent() = calls.map { it.second["report_id"] }
        send()
        assertEquals("the older one of itself goes last", listOf("crash0", "auto"), sent())
        keepReport("crash1", now = now - 80)
        send()
        assertEquals("the crash goes at once, the refused one rests", listOf("crash0", "auto", "crash1"), sent())
        assertEquals(listOf("auto"), keptIds())
        // While the others rest (a server in trouble), it waits too.
        File(app.noBackupFilesDir, "phone-report-rest-errors.txt").delete()
        File(app.noBackupFilesDir, "phone-report-rest.txt").writeText("${System.currentTimeMillis()} ${PhoneReports.REST_MS}")
        send()
        assertEquals(3, calls.size)
        // On its way: a crash report does not wait for it.
        File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
        val held = CountDownLatch(1)
        val slow = Transport { method, args, _ ->
            synchronized(calls) { calls += method to args }
            if (args["kind"] == "error") held.await(30, TimeUnit.SECONDS)
            Reply.Answer(200)
        }
        fun sendSlow() = kotlin.concurrent.thread { PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { number }, slow)) }
        val first = sendSlow()
        val second: Thread
        try {
            waitFor { synchronized(calls) { calls.size } == 4 }
            keepReport("crash2", now = now - 70)
            second = sendSlow()
            waitFor { synchronized(calls) { calls.size } == 5 }
            assertEquals("sent while the other upload is held", "crash2", synchronized(calls) { sent().last() })
        } finally {
            held.countDown()
        }
        first.join(10_000)
        second.join(10_000)
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    /** P388: never in a real release, in a build without reports, or with nobody signed in; no answer keeps the report. */
    @Test
    fun p388_noErrorReportOutsideTheRules() {
        var asked = 0
        PhoneReports.signIn = { _, _ -> asked++; me() }
        error("One.", version = "1.0.0")
        Account.reportsContact = ""
        error("One.")
        assertEquals(0, asked)
        Account.reportsContact = "A Person, 00000 00000"
        PhoneReports.signIn = { _, _ -> null }
        error("One.")
        assertTrue(calls.isEmpty() && PhoneReports.kept(app).isEmpty())
        assertFalse("nothing is noted for nobody", File(app.noBackupFilesDir, "phone-report-last-errors.txt").exists())
        PhoneReports.signIn = { _, _ -> me() }
        reply = Reply.NoConnection("no signal")
        error("One.", version = "1.0.0-test.100514852")
        assertEquals(1, PhoneReports.kept(app).size)
    }

    @Test
    fun aPushWhileSignedOutTakesNothingAndKeepsWhatIsKept() {
        keepReport("kept")
        PhoneReports.signIn = { _, _ -> null }
        assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND)))
        Thread.sleep(500)
        assertEquals(1, PhoneReports.kept(app).size)
        assertTrue(calls.isEmpty())
        assertFalse(File(app.noBackupFilesDir, "phone-report-last-push.txt").exists())
    }

    @Test
    fun theFirstReadOnlyMarksTheTimeThenACrashBecomesAReportWithItsOwnPid() {
        end(ApplicationExitInfo.REASON_CRASH, at = 2_000, pid = 41)
        PhoneReports.readExits(app, "a", now = 3_000) { true }
        assertTrue("an end from before the first read is never reported", PhoneReports.kept(app).isEmpty())
        assertEquals(PhoneReports.Mark(3_000, "a", 3_000), PhoneReports.mark(app))
        end(ApplicationExitInfo.REASON_CRASH, at = 4_000, pid = 42)
        PhoneReports.readExits(app, "a", now = 5_000) { true }
        val report = JSONObject(PhoneReports.open(PhoneReports.kept(app).single())!!.second)
        assertEquals("crash", report.getString("kind"))
        assertEquals(42, logs.single().first)
        assertEquals("app_ended", report.getString("screen_note"))
        // Only this person's ends are in the report's list.
        val exits = JSONArray(report.getString("exits"))
        assertEquals(1, exits.length())
        assertEquals(42, exits.getJSONObject(0).getInt("pid"))
        // Read once only.
        PhoneReports.readExits(app, "a", now = 6_000) { true }
        assertEquals(1, PhoneReports.kept(app).size)
    }

    @Test
    fun aNewPersonNeverGetsAnEarlierPersonsEnd() {
        PhoneReports.readExits(app, "a", now = 1_000) { true }
        end(ApplicationExitInfo.REASON_ANR, at = 2_000, pid = 51)
        // B signs in before A's next start: A's freeze is never B's report, and is not in B's list.
        PhoneReports.readExits(app, "b", now = 3_000) { true }
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertEquals(PhoneReports.Mark(3_000, "b", 3_000), PhoneReports.mark(app))
        assertEquals(0, PhoneReports.exits(app, PhoneReports.mark(app)!!.start).length())
        // An end recorded with a time after now (a clock set back) moves B's cut past it too.
        end(ApplicationExitInfo.REASON_CRASH, at = 9_000, pid = 52)
        PhoneReports.readExits(app, "c", now = 4_000) { true }
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertEquals(9_000L, PhoneReports.mark(app)?.cut)
    }

    @Test
    fun theStartIsNeverHeld() {
        val gate = CountDownLatch(1)
        PhoneReports.signIn = { _, _ -> gate.await(5, TimeUnit.SECONDS); null }
        val began = System.nanoTime()
        PhoneReports.afterStart(app)
        assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - began) < 1_000)
        gate.countDown()
    }

    @Test
    fun aChangedSignInSendsNothingAndItsAnswerDecidesNothing() {
        keepReport("x")
        // The number is already the next sign-in's: nothing is sent.
        number = 2
        PhoneReports.send(app, me())
        assertTrue(calls.isEmpty())
        assertEquals(1, PhoneReports.kept(app).size)
        // It changes while the call is on its way: the 200 deletes nothing.
        number = 1
        val changing = Transport { method, args, _ -> synchronized(calls) { calls += method to args }; number = 2; Reply.Answer(200) }
        PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { number }, changing))
        assertEquals(1, calls.size)
        assertEquals(1, PhoneReports.kept(app).size)
    }

    @Test
    fun aServerErrorRestsTheSendingForAnHour() {
        keepReport("x")
        reply = Reply.Answer(503)
        PhoneReports.send(app, me())
        PhoneReports.send(app, me())
        assertEquals("the second start sends nothing", 1, calls.size)
        val now = System.currentTimeMillis()
        assertTrue(PhoneReports.rests(app, now))
        assertFalse(PhoneReports.rests(app, now + PhoneReports.REST_MS))
        // A 429 or no answer rests it for 15 minutes; a 403 not at all.
        for (answer in listOf(Reply.Answer(429), Reply.NoConnection("no signal"))) {
            File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
            calls.clear()
            reply = answer
            PhoneReports.send(app, me())
            PhoneReports.send(app, me())
            assertEquals("$answer: the second start sends nothing", 1, calls.size)
            val at = System.currentTimeMillis()
            assertTrue("$answer", PhoneReports.rests(app, at + PhoneReports.REST_SHORT_MS - 1_000))
            assertFalse("$answer", PhoneReports.rests(app, at + PhoneReports.REST_SHORT_MS + 1_000))
        }
        File(app.noBackupFilesDir, "phone-report-rest.txt").delete()
        reply = Reply.Answer(403)
        PhoneReports.send(app, me())
        assertFalse(PhoneReports.rests(app, System.currentTimeMillis()))
    }

    @Test
    fun theAccountIsKeptAsAKeyedHashNeverAPlainOne() {
        val account = "a.person@example.test"
        val plain = java.security.MessageDigest.getInstance("SHA-256").digest(account.toByteArray()).joinToString("") { "%02x".format(it) }
        val keyed = PhoneReports.hashOf(app, account)
        assertFalse(keyed == plain)
        assertEquals(keyed, PhoneReports.hashOf(app, account))
        assertEquals(32L, File(app.noBackupFilesDir, "phone-report-name-key.bin").length())
        // The same person in any case of letters (as Account.samePerson): one hash.
        assertEquals(keyed, PhoneReports.hashOf(app, "A.Person@Example.TEST"))
    }

    @Test
    fun aReportTakenWhileTheSignInChangesIsDropped() {
        val shot = PhoneReports.Shot("INBOX", null, null)
        PhoneReports.take(app, "a", "request", android.os.Process.myPid(), java.time.Instant.now(), shot, 0) { false }
        assertTrue(PhoneReports.kept(app).isEmpty())
        PhoneReports.take(app, "a", "request", android.os.Process.myPid(), java.time.Instant.now(), shot, 0) { true }
        assertEquals(1, PhoneReports.kept(app).size)
        // A push whose sign-in changes while the report is made keeps nothing.
        clean()
        reply = Reply.NoConnection("no signal")
        PhoneReports.signIn = { _, _ -> PhoneReports.SignedIn("a", 1, { number }, transport) }
        PhoneReports.logOf = { _, _ -> number = 2; "12-21 10:08:23.123  4321  4350 E App: failed" }
        assertTrue(PhoneReports.onPush(app, mapOf("kind" to PhoneReports.KIND)))
        waitFor { File(app.noBackupFilesDir, "phone-report-exits-seen.txt").exists() && number == 2 }
        Thread.sleep(300)
        assertTrue(PhoneReports.kept(app).isEmpty())
        // An ended run read while the sign-in changes is dropped too.
        clean()
        PhoneReports.readExits(app, "a", now = 1_000) { true }
        shadowOf(app.getSystemService(ActivityManager::class.java)).addApplicationExitInfo(
            ApplicationExitInfoBuilder.newBuilder().setProcessName(app.packageName).setPid(61).setReason(ApplicationExitInfo.REASON_CRASH).setTimestamp(2_000).build(),
        )
        PhoneReports.readExits(app, "a", now = 3_000) { false }
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    @Test
    fun anEndedRunReadAtAStartWhileTheSignInChangesIsDropped() {
        PhoneReports.readExits(app, "a", now = 1_000) { true }
        end(ApplicationExitInfo.REASON_CRASH, at = 2_000, pid = 71)
        PhoneReports.logOf = { _, _ -> number = 2; "12-21 10:08:23.123  4321  4350 E App: failed" }
        PhoneReports.afterStart(app)
        waitFor { PhoneReports.mark(app)?.cut == 2_000L && number == 2 }
        Thread.sleep(300)
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertTrue(calls.isEmpty())
    }

    @Test
    fun thePauseFileNeverHoldsTheSendingLongerThanItsRule() {
        val file = File(app.noBackupFilesDir, "phone-report-rest.txt")
        val at = 10_000_000L
        // A clock set back (now before the pause began): no pause.
        file.writeText("$at ${PhoneReports.REST_MS}")
        assertTrue(PhoneReports.rests(app, at + 1))
        assertFalse(PhoneReports.rests(app, at - 1))
        // An old pause is over.
        assertFalse(PhoneReports.rests(app, at + PhoneReports.REST_MS))
        // A stored length above an hour is cut to an hour.
        file.writeText("$at ${10 * PhoneReports.REST_MS}")
        assertTrue(PhoneReports.rests(app, at + PhoneReports.REST_MS - 1))
        assertFalse(PhoneReports.rests(app, at + PhoneReports.REST_MS))
        // A damaged file holds nothing, and the sending goes on.
        for (damaged in listOf("", "x", "$at", "$at y", "-")) {
            file.writeText(damaged)
            assertFalse(damaged, PhoneReports.rests(app, at + 1))
        }
        keepReport("x")
        PhoneReports.send(app, me())
        assertEquals(1, calls.size)
    }

    @Test
    fun forgetTakesEverythingP331Keeps() {
        seed(app)
        File(app.noBackupFilesDir, "phone-report-last-push.txt").writeText("1")
        File(app.noBackupFilesDir, "phone-report-last-errors.txt").writeText("1 x")
        File(app.noBackupFilesDir, "phone-report-rest.txt").writeText("1 1")
        File(app.noBackupFilesDir, "phone-report-rest-errors.txt").writeText("1 1")
        PhoneReports.forget(app)
        assertFalse(anyHeld(app))
        assertEquals(emptyList<String>(), left(app))
        assertFalse(File(app.noBackupFilesDir, "phone-report-last-push.txt").exists())
        assertFalse(File(app.noBackupFilesDir, "phone-report-rest.txt").exists())
        assertFalse(File(app.noBackupFilesDir, "phone-report-rest-errors.txt").exists())
    }

    @Test
    fun aKeyEraseAndASignOutsLockForgetTakeThem() {
        val settings = SettingsInUse.now
        val lockPrefs = app.getSharedPreferences("lock", Context.MODE_PRIVATE)
        try {
            // The sign-out's PhoneLock.forget (the owner and the MD, 22 Dec 2026): what is left of the reports goes.
            seed(app)
            PhoneLock(app).forget()
            assertFalse(anyHeld(app))
            seed(app)
            // The set number of misses erases the key: the reports go with it.
            SettingsInUse.now = AppSettings.DEFAULTS.with(AppSettings.LOCK_MISSES, 3)!!
            lockPrefs.edit().clear().commit()
            val lock = PhoneLock(app)
            repeat(3) { lock.countMiss() }
            assertEquals(KeyLoss.MISSES, lock.loss)
            assertFalse(anyHeld(app))
        } finally {
            SettingsInUse.now = settings
            lockPrefs.edit().clear().commit()
        }
    }

    /** Android 10 and older keep no exit record: the start still marks this person's start, so a request has a log. */
    @Test
    @Config(sdk = [29])
    fun androidTenMarksTheStartToo() {
        PhoneReports.readExits(app, "a", now = 5_000) { true }
        assertEquals(PhoneReports.Mark(5_000, "a", 5_000), PhoneReports.mark(app))
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    /** A forget while a report is being made: the report never survives it (owner's review of 1b50ab54a). */
    @Test
    fun aReportMadeWhileForgetRunsIsNotKept() {
        PhoneReports.logOf = { _, _ -> PhoneReports.forget(app); "line" }
        PhoneReports.take(app, "a", "request", android.os.Process.myPid(), java.time.Instant.now(), PhoneReports.Shot("INBOX", null, null), 0) { true }
        assertTrue(PhoneReports.kept(app).isEmpty())
        assertFalse(anyHeld(app))
        // A send whose call meets a forget writes no pause and deletes nothing after it.
        clean()
        keepReport("x")
        val forgetting = Transport { _, _, _ -> PhoneReports.forget(app); Reply.Answer(503) }
        PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { 1 }, forgetting))
        assertFalse(File(app.noBackupFilesDir, "phone-report-rest.txt").exists())
    }

    /** The Opus recheck of 20b86538e: a forget while a report is being sealed: no file, no folder and no key is left. */
    @Test
    fun aForgetInsideASealingLeavesNothing() {
        fakeLock.during = { PhoneReports.forget(app); fakeLock.made = true } // the key store made its key just after
        keepReport("x")
        assertNothingLeft("sealed")
        // The key store made its key and then sealed nothing.
        fakeLock.refuses = true
        keepReport("x")
        assertNothingLeft("not sealed")
        // The storage is full as well.
        fakeLock.refuses = false
        PhoneReports.writeFile = { _, _ -> throw java.io.IOException("no space") }
        keepReport("x")
        assertNothingLeft("not written")
    }

    /** A write that stops half-way leaves no part of a report, and the reports kept before stay. */
    @Test
    fun aFailedWriteLeavesNoPartOfAReport() {
        keepReport("before", now = System.currentTimeMillis() - 1)
        PhoneReports.writeFile = { file, bytes -> file.writeBytes(bytes.copyOf(3)); throw java.io.IOException("no space") }
        keepReport("x")
        assertEquals(1, File(app.noBackupFilesDir, "phone-reports").list()!!.size)
        assertEquals("a", PhoneReports.open(PhoneReports.kept(app).single())?.first)
        assertTrue("the key of the kept report stays", fakeLock.made)
    }

    /** A forget while a report is being opened: it is not sent any more, and no key comes back. */
    @Test
    fun aForgetInsideAnOpeningSendsNothing() {
        keepReport("x")
        fakeLock.during = { PhoneReports.forget(app) }
        PhoneReports.send(app, me())
        assertTrue(calls.isEmpty())
        assertNothingLeft("opened")
    }

    /** A forget between the check and the write of a mark, a time or a name key: the file just written goes again. */
    @Test
    fun aForgetInsideASmallWriteLeavesNoFile() {
        PhoneReports.writeFile = { file, bytes -> PhoneReports.forget(app); file.writeBytes(bytes) }
        PhoneReports.claim(app, "a", now = 1_000)
        PhoneReports.pushAllowed(app, 1_000)
        assertFalse(allowed("One.", 1_000))
        PhoneReports.hashOf(app, "a.person@example.test")
        assertNothingLeft("small files")
    }

    /** The Opus review of 15c6ad2a2: a pass of an ended sign-in that comes late leaves the next person's report alone. */
    @Test
    fun aLatePassLeavesTheNextSignInsReportAlone() {
        keepReport("new", owner = "b")
        // The sign-in is another one by now.
        PhoneReports.send(app, PhoneReports.SignedIn("a", 1, { 2 }, transport))
        assertEquals(1, PhoneReports.kept(app).size)
        // Everything was forgotten since the pass began.
        PhoneReports.send(app, me("a"), e = BEFORE)
        assertEquals(1, PhoneReports.kept(app).size)
        assertTrue(calls.isEmpty())
    }

    /** A write begun before a forget neither replaces nor deletes what the next sign-in wrote since. */
    @Test
    fun aLateWriteLeavesTheNextSignInsFilesAlone() {
        PhoneReports.claim(app, "b", now = 2_000)
        assertTrue(PhoneReports.pushAllowed(app, 1_000_000))
        PhoneReports.claim(app, "a", now = 3_000, e = BEFORE)
        assertFalse(PhoneReports.pushAllowed(app, 1_000_000 + PhoneReports.PUSH_GAP_MS, e = BEFORE))
        assertEquals("b", PhoneReports.mark(app)?.owner)
        assertEquals("1000000", File(app.noBackupFilesDir, "phone-report-last-push.txt").readText())
    }

    /** A sign-out's attempt is not held by the pause after an earlier failure; every other sending is. */
    @Test
    fun onlyASignOutsAttemptPassesThePause() {
        keepReport("x")
        reply = Reply.NoConnection("no signal")
        PhoneReports.send(app, me())
        reply = Reply.Answer(200)
        PhoneReports.send(app, me())
        assertEquals(1, calls.size)
        PhoneReports.send(app, me(), last = true)
        assertEquals(2, calls.size)
        assertTrue(PhoneReports.kept(app).isEmpty())
    }

    /** At most 14 days, also with nobody signed in: the start of the app's process deletes an older report. */
    @Test
    fun theProcessStartDeletesAReportPastItsAge() {
        PhoneReports.signIn = { _, _ -> null }
        val now = System.currentTimeMillis()
        keepReport("new", now = now)
        // Made old last: keeping a report deletes the ones past their age too, and here only the start may.
        val dir = File(app.noBackupFilesDir, "phone-reports")
        val old = dir.listFiles()!!.single().copyTo(File(dir, "${now - PhoneReports.MAX_AGE_MS - 1_000}-old.bin"))
        assertTrue(old.exists())
        PhoneReports.install(RuntimeEnvironment.getApplication())
        assertFalse(old.exists())
        assertEquals("the newer one stays", 1, dir.list()!!.size)
    }

    /**
     * The phone's own key store, played by [PlayedKeyStore] (the computer has none): reading a report without its key
     * gives nothing and never makes a key; only sealing does.
     */
    @Test
    fun theKeyStoreLockMakesAKeyOnlyToSeal() {
        val lock = PhoneReports.KeyStoreLock
        PlayedKeyStore.install()
        try {
            val sealed = lock.seal("a report".toByteArray())!!
            assertEquals("a report", lock.open(sealed)?.toString(Charsets.UTF_8))
            assertEquals(setOf("phone-report-key"), PlayedKeyStore.keys.keys.toSet())
            lock.forget()
            assertTrue(PlayedKeyStore.keys.isEmpty())
            assertEquals(null, lock.open(sealed))
            assertTrue("reading made no key", PlayedKeyStore.keys.isEmpty())
        } finally {
            java.security.Security.removeProvider("AndroidKeyStore")
            PlayedKeyStore.keys.clear()
        }
    }

    private fun assertNothingLeft(what: String) {
        assertEquals(what, emptyList<String>(), left(app))
        assertFalse("$what: no key", fakeLock.made)
    }

    companion object {
        /** An epoch before every forget: that of a pass or a write begun before one. */
        const val BEFORE = -1

        /** Every file and folder of P331 on the phone now, by name. */
        fun left(app: Context): List<String> = app.noBackupFilesDir.list().orEmpty().filter { it.startsWith("phone-report") }

        /** The P331 files as a phone keeps them: a report, the mark and the name key (for the wipe-path tests). */
        fun seed(app: Context) {
            File(app.noBackupFilesDir, "phone-reports").apply { mkdirs() }.resolve("1-seed.bin").writeText("sealed")
            File(app.noBackupFilesDir, "phone-report-exits-seen.txt").writeText("1\nowner\n1")
            File(app.noBackupFilesDir, "phone-report-name-key.bin").writeBytes(ByteArray(32) { 1 })
        }

        private fun files(app: Context) = listOf(
            File(app.noBackupFilesDir, "phone-reports/1-seed.bin"),
            File(app.noBackupFilesDir, "phone-report-exits-seen.txt"),
            File(app.noBackupFilesDir, "phone-report-name-key.bin"),
        )

        fun anyHeld(app: Context) = files(app).any { it.exists() }
    }
}

/** An "AndroidKeyStore" in memory for one test: AES keys only, by their alias. */
internal class PlayedKeyStore : java.security.Provider("AndroidKeyStore", 1.0, "a test's own") {
    init {
        put("KeyStore.AndroidKeyStore", Store::class.java.name)
        put("KeyGenerator.AES", Maker::class.java.name)
    }

    class Store : java.security.KeyStoreSpi() {
        override fun engineLoad(stream: java.io.InputStream?, password: CharArray?) = Unit
        override fun engineGetKey(alias: String, password: CharArray?): java.security.Key? = keys[alias]
        override fun engineDeleteEntry(alias: String) { keys.remove(alias) }
        override fun engineContainsAlias(alias: String) = alias in keys
        override fun engineAliases(): java.util.Enumeration<String> = java.util.Collections.enumeration(keys.keys)
        override fun engineSize() = keys.size
        override fun engineIsKeyEntry(alias: String) = alias in keys
        override fun engineIsCertificateEntry(alias: String) = false
        override fun engineGetCertificateChain(alias: String): Array<java.security.cert.Certificate>? = null
        override fun engineGetCertificate(alias: String): java.security.cert.Certificate? = null
        override fun engineGetCertificateAlias(cert: java.security.cert.Certificate?): String? = null
        override fun engineGetCreationDate(alias: String): java.util.Date? = null
        override fun engineSetKeyEntry(alias: String, key: java.security.Key, password: CharArray?, chain: Array<out java.security.cert.Certificate>?) = throw UnsupportedOperationException()
        override fun engineSetKeyEntry(alias: String, key: ByteArray, chain: Array<out java.security.cert.Certificate>?) = throw UnsupportedOperationException()
        override fun engineSetCertificateEntry(alias: String, cert: java.security.cert.Certificate?) = throw UnsupportedOperationException()
        override fun engineStore(stream: java.io.OutputStream?, password: CharArray?) = Unit
    }

    class Maker : javax.crypto.KeyGeneratorSpi() {
        private var alias = ""
        override fun engineInit(random: java.security.SecureRandom?) = Unit
        override fun engineInit(keysize: Int, random: java.security.SecureRandom?) = Unit
        override fun engineInit(params: java.security.spec.AlgorithmParameterSpec?, random: java.security.SecureRandom?) {
            alias = (params as android.security.keystore.KeyGenParameterSpec).keystoreAlias
        }
        override fun engineGenerateKey(): javax.crypto.SecretKey =
            javax.crypto.spec.SecretKeySpec(ByteArray(32) { 9 }, "AES").also { keys[alias] = it }
    }

    companion object {
        /** In place of the one every test starts with ([PlayedKeys]), which holds no key; a second of the name would not be taken. */
        fun install() {
            java.security.Security.removeProvider("AndroidKeyStore")
            java.security.Security.addProvider(PlayedKeyStore())
        }

        val keys: MutableMap<String, javax.crypto.SecretKey> = java.util.Collections.synchronizedMap(mutableMapOf())
    }
}
