package com.example.erp.app

import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.content.SharedPreferences
import android.content.pm.PackageInstaller
import com.example.erp.core.ApkFacts
import com.example.erp.core.SelfUpdate
import com.example.erp.core.UpdateOffer
import com.example.erp.core.UpdateStep
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.URI
import java.security.MessageDigest
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.concurrent.thread
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** P384: the self-update's paths (core SelfUpdate, U rows) against a pretend server on this computer and a pretend phone. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class AppUpdateTest {
    private val app: Context = RuntimeEnvironment.getApplication()

    // Longer than two of the transport's progress steps (1 MB each), so a stop in the middle can be tried.
    private val apk = ByteArray(2_500_000) { (it * 31 + it / 251).toByte() }
    private val size = apk.size.toLong()
    private val offer = UpdateOffer("1.0.2", sha(apk))
    private val ours = ApkFacts("com.example.erp.next", 1, setOf("c".repeat(64)))
    private val newer = ours.copy(versionCode = 2)
    private val file get() = AppUpdate.file(app, offer)

    private fun sha(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }

    /** Answers one request per entry: its head, its body, and how many bytes of it are sent before the line is cut. */
    private class Pretend(vararg answers: Triple<String, ByteArray, Int?>) : AutoCloseable {
        private val socket = ServerSocket(0, 8, InetAddress.getByName("127.0.0.1"))
        val requests = CopyOnWriteArrayList<String>()
        private val worker = thread {
            runCatching {
                for ((head, body, cut) in answers) socket.accept().use { client ->
                    val input = client.getInputStream().bufferedReader(Charsets.ISO_8859_1)
                    requests += generateSequence { input.readLine()?.takeIf { it.isNotEmpty() } }.joinToString("\n")
                    runCatching {
                        client.getOutputStream().run {
                            write("HTTP/1.1 $head\r\nContent-Length: ${body.size}\r\nConnection: close\r\n\r\n".toByteArray())
                            write(body, 0, cut ?: body.size)
                            flush()
                        }
                    }
                }
            }
        }
        val base = URI("http", null, "127.0.0.1", socket.localPort, null, null, null).toString()
        val http by lazy { HttpTransport(base) { "token-abc" } }

        override fun close() {
            socket.close()
            worker.join(3000)
        }
    }

    private fun whole(bytes: ByteArray = apk, cut: Int? = null) = Triple("200 OK", bytes, cut)

    private fun rest(from: Int, cut: Int? = null) = Triple("206 Partial Content\r\nContent-Range: bytes $from-${size - 1}/$size", apk.copyOfRange(from, apk.size), cut)

    private fun refusal(head: String) = Triple(head, ByteArray(0), null)

    private inner class Phone(
        var read: ApkFacts? = newer, var may: Boolean = true, var free: Long = Long.MAX_VALUE, var metered: Boolean = false,
        val changes: Boolean = false,
    ) : UpdatePhone {
        val did = CopyOnWriteArrayList<String>()
        var given: ByteArray? = null

        override fun free(dir: File) = free
        override fun online(context: Context) = true
        override fun metered(context: Context) = metered
        override fun mayInstall(app: Context) = may
        override fun read(app: Context, file: File) = read
        override fun installed(app: Context) = ours
        override fun stage(app: Context, file: File): Pair<Int, String> {
            did += "stage"
            given = file.readBytes().also { if (changes) it[0]++ }
            return 7 to sha(given!!)
        }
        override fun commit(app: Context, session: Int) { did += "commit $session" }
        override fun abandon(app: Context) { did += "abandon" }

        val installed get() = did.any { it.startsWith("commit") }
    }

    private val none = UnsentWork({ 0 }, {}, { false })
    private val waits = CopyOnWriteArrayList<Long>()

    private fun run(server: Pretend?, phone: Phone, work: UnsentWork = none, mobileData: Boolean = false, anyway: Boolean = false, pause: (Long) -> Unit = { waits += it }) =
        AppUpdate.run(app, server?.http ?: nowhere(), offer, work, mobileData, anyway, phone, pause)

    /** Nobody listens there: no signal; and a run that must not ask the server at all ends as LOST if it does. */
    private fun nowhere() = HttpTransport(URI("http", null, "127.0.0.1", ServerSocket(0, 1, InetAddress.getByName("127.0.0.1")).use { it.localPort }, null, null, null).toString())

    private fun part(have: Int, from: ByteArray = apk) = file.apply { parentFile!!.mkdirs(); writeBytes(from.copyOf(have)) }

    /**
     * Before too: [AppUpdate] is one for the whole test process, and another class's sign-out leaves it stopped, as a wipe
     * must. The app takes that back in [AppUpdate.start] only; most tests here call [AppUpdate.run] itself.
     */
    @Before
    @After
    fun clean() {
        AppUpdate.stopped = false
        AppUpdate.forget(app)
    }

    @Test
    fun u5_theFileIsAskedFromTheFixedPathWithNothingAboutThePerson() {
        val phone = Phone()
        Pretend(whole()).use { s ->
            s.http.asksAccess = { true } // P396: the number of what the person may do is due with the next call; not with this one
            assertNull(run(s, phone))
            val asked = s.requests.single()
            assertTrue(asked, asked.startsWith("GET /app-download/app.apk HTTP/1.1"))
            for (never in listOf("Authorization", "token-abc", "X-Unformat-Access", "X-App-Version", "X-Request-ID", "Cookie", "Range")) assertFalse(never, asked.contains(never, ignoreCase = true))
        }
        assertArrayEquals(apk, phone.given)
        assertEquals(listOf("abandon", "stage", "commit 7"), phone.did)
        assertEquals(UpdateStep.HANDED, AppUpdate.now.value.step)
    }

    /** U39: on a phone that has not joined the private network: the file comes, without a token, and every check of it counts as always. */
    @Test
    fun u39_aPhoneThatHasNotJoinedLoadsTheFileAndEveryCheckStays() {
        fun held(s: Pretend) = HttpTransport(s.base, route = { null }, held = { true }) { "token-abc" }
        val phone = Phone()
        Pretend(whole()).use { s ->
            val http = held(s)
            assertTrue("every call is held", http.call("frappe.ping", emptyMap(), java.util.UUID.randomUUID().toString()) is com.example.erp.core.Reply.NoConnection)
            assertEquals(0, s.requests.size)
            assertNull(AppUpdate.run(app, http, offer, none, phone = phone, pause = { waits += it }))
            val asked = s.requests.single()
            assertTrue(asked, asked.startsWith("GET /app-download/app.apk HTTP/1.1"))
            for (never in listOf("Authorization", "token-abc", "Cookie", "X-App-Version", "X-Request-ID")) assertFalse(never, asked.contains(never, ignoreCase = true))
        }
        assertArrayEquals(apk, phone.given)
        assertTrue(phone.installed)
        // Not the owner's file: refused and deleted, as on every phone.
        AppUpdate.forget(app)
        val other = Phone()
        val end = Pretend(whole(apk.copyOf().also { it[0]++ })).use { s -> AppUpdate.run(app, held(s), offer, none, phone = other, pause = {}) }
        assertEquals(UpdateNow(UpdateStep.NOT_THE_RELEASE), end)
        assertFalse(other.installed)
        assertFalse(file.exists())
    }

    @Test
    fun u6_aPhoneThatDoesNotLetTheAppInstallIsAskedBeforeTheDownload() {
        Pretend(whole()).use { s ->
            assertEquals(UpdateNow(UpdateStep.ALLOW), run(s, Phone(may = false)))
            assertEquals(0, s.requests.size)
        }
        // Switched off again while the file came down: not handed over, the file stays.
        val phone = Phone()
        val work = UnsentWork({ phone.may = false; 0 }, {}, { false })
        Pretend(whole()).use { s -> assertEquals(UpdateNow(UpdateStep.ALLOW), run(s, phone, work)) }
        assertFalse(phone.installed)
        assertArrayEquals(apk, file.readBytes())
    }

    @Test
    fun u7_mobileDataIsAskedFirstAndNothingIsKeptOfIt() {
        val phone = Phone(metered = true)
        Pretend(whole()).use { s -> assertEquals(UpdateNow(UpdateStep.ASK_DATA, 0, size), run(s, phone)) }
        assertEquals(0L, file.length())
        // The phone goes from Wi-Fi to mobile data in the middle: it stops, what came stays.
        val moving = object : UpdatePhone by Phone() {
            var asked = 0
            override fun metered(context: Context) = asked++ > 0
        }
        val end = Pretend(whole()).use { s -> AppUpdate.run(app, s.http, offer, none, phone = moving, pause = {}) }
        assertEquals(UpdateNow(UpdateStep.ASK_DATA, file.length(), size), end)
        assertTrue("${file.length()}", file.length() in 1_000_000 until size)
        // Agreed to: it goes on, on mobile data.
        val agreed = Phone(metered = true)
        Pretend(rest(file.length().toInt())).use { s -> assertNull(run(s, agreed, mobileData = true)) }
        assertArrayEquals(apk, agreed.given)
    }

    @Test
    fun u8_withoutSpaceNothingIsDownloadedAndTheNeedIsSaid() {
        val need = SelfUpdate.spaceNeeded(size, size)
        Pretend(whole()).use { s -> assertEquals(UpdateNow(UpdateStep.NO_ROOM, total = need), run(s, Phone(free = need - 1))) }
        assertEquals(0L, file.length())
        // The file is here, but Android's own copy has no room: said, the file stays.
        part(apk.size)
        val phone = Phone(free = 10)
        assertEquals(UpdateNow(UpdateStep.NO_ROOM, total = SelfUpdate.spaceNeeded(0, size)), run(null, phone))
        assertFalse(phone.installed)
        assertTrue(file.exists())
    }

    @Test
    fun u9_aFileLargerThanAnyReleaseIsRefusedBeforeItsFirstByte() {
        val big = SelfUpdate.MAX_BYTES + 1
        part(4)
        Pretend(Triple("206 Partial Content\r\nContent-Range: bytes 4-${big - 1}/$big", apk, null)).use { s -> assertEquals(UpdateNow(UpdateStep.TOO_BIG), run(s, Phone())) }
        assertFalse(file.exists())
    }

    @Test
    fun u10_aCutDownloadGoesOnByItselfFromWhereItStopped() {
        val phone = Phone()
        Pretend(whole(cut = 1_500_000), rest(1_500_000, cut = 400_000), rest(1_900_000)).use { s ->
            assertNull(run(s, phone))
            assertTrue(s.requests[1].contains("Range: bytes=1500000-"))
            assertTrue(s.requests[2].contains("Range: bytes=1900000-"))
        }
        assertArrayEquals(apk, phone.given)
        assertEquals("1 MB and more starts the waits again, less does not", 6_000L, waits.sum())
    }

    @Test
    fun u10_aBadLinkThatBringsALittleEachTimeStopsAfterItsTries() {
        Pretend(*Array(8) { n -> if (n == 0) whole(cut = 300_000) else rest(n * 300_000, cut = 300_000) }).use { s ->
            assertEquals(UpdateNow(UpdateStep.LOST, 1_800_000, size), run(s, Phone()))
            assertEquals("not one request for each arrived byte", 1 + SelfUpdate.RETRY_MS.size, s.requests.size)
        }
    }

    /** The server's file in steps of 1 MB, without a network; [at] is told before each. */
    private inner class Steps(val at: (Long) -> Unit = {}) : HttpTransport("https" + "://erp.example.com") {
        val from = CopyOnWriteArrayList<Long>()
        override fun release(part: File, more: (done: Long, total: Long) -> Boolean): Fetched {
            from += part.length()
            while (true) {
                val have = part.length()
                at(have)
                if (have == size) return Fetched.Whole
                if (!more(have, size)) return Fetched.Lost("stopped")
                part.appendBytes(apk.copyOfRange(have.toInt(), minOf(have + 1_000_000, size).toInt()))
            }
        }
    }

    @Test
    fun u35_anotherFileThatWaitsGetsThePlaceAndTheUpdateGoesOnFromThere() {
        var other: Thread? = null
        var seen = -1L
        val http = Steps { have ->
            if (have == 1_000_000L && other == null) {
                other = thread { APP_LANES.big({ false }) { seen = file.length() } }
                until { APP_LANES.bigWanted }
            }
        }
        val phone = Phone()
        assertNull(AppUpdate.run(app, http, offer, none, phone = phone, pause = { waits += it }))
        other!!.join(10_000)
        assertEquals("served in the middle of the update", 1_000_000L, seen)
        assertEquals("not from the start again", listOf(0L, 1_000_000L), http.from)
        assertTrue("no lost signal: no wait", waits.isEmpty())
        assertArrayEquals(apk, phone.given)
    }

    @Test
    fun u35_whileAnotherFileHasThePlaceTheDownloadsOwnRowIsShownAndStopEndsIt() {
        val gate = CountDownLatch(1)
        val other = thread { APP_LANES.big({ false }) { gate.await(30, TimeUnit.SECONDS) } }
        try {
            until { APP_LANES.bigTaken }
            val http = Steps()
            var end: UpdateNow? = null
            val update = thread { end = AppUpdate.run(app, http, offer, none, phone = Phone(), pause = {}) }
            until { AppUpdate.now.value == UpdateNow(UpdateStep.DOWNLOADING, 0, size) && http.from.size == 1 }
            assertEquals("only the size was asked", 0L, file.length())
            AppUpdate.stop(app)
            update.join(10_000)
            assertEquals(UpdateNow(UpdateStep.OFFER), end)
            assertEquals("nothing more was asked", 1, http.from.size)
        } finally {
            gate.countDown()
            other.join(10_000)
        }
    }

    @Test
    fun u10_withoutSignalItStopsAfterItsTriesAndKeepsWhatCame() {
        part(1000)
        assertEquals(UpdateNow(UpdateStep.LOST, 1000), run(null, Phone()))
        assertEquals(SelfUpdate.RETRY_MS.sum(), waits.sum())
        assertArrayEquals(apk.copyOf(1000), file.readBytes())
        // Cut in the middle and then no signal: said meanwhile, and at the end what is here of what there is.
        val steps = mutableListOf<UpdateNow>()
        AppUpdate.forget(app)
        val end = Pretend(whole(cut = 1_500_000)).use { s -> run(s, Phone()) { s.close(); steps += AppUpdate.now.value } }
        assertEquals(UpdateNow(UpdateStep.LOST, 1_500_000, size), end)
        assertEquals(setOf(UpdateNow(UpdateStep.WAITING, 1_500_000, size)), steps.toSet())
    }

    private fun until(what: () -> Boolean) {
        repeat(500) { if (what()) return; Thread.sleep(10) }
        error("it did not come")
    }

    @Test
    fun u11_whatThePersonBeganGoesOnByItselfUntilTheyStopIt() {
        AppUpdate.wipe(app) // an earlier person's sign-out never stops what the next one begins
        assertFalse(AppUpdate.wanted(app, offer))
        AppUpdate.start(app, nowhere(), offer, none) // this pretend phone does not let the app install
        until { AppUpdate.now.value.step == UpdateStep.ALLOW && !AppUpdate.busy }
        assertTrue(AppUpdate.wanted(app, offer))
        assertFalse("another release was not asked for", AppUpdate.wanted(app, offer.copy(sha256 = "e".repeat(64))))
        // Closed in the middle, opened again without signal.
        part(1000)
        AppUpdate.now.value = UpdateNow(UpdateStep.OFFER)
        AppUpdate.unfinished(app, offer)
        assertEquals(UpdateNow(UpdateStep.LOST, 1000), AppUpdate.now.value)
        AppUpdate.stop(app)
        assertFalse(AppUpdate.wanted(app, offer))
        assertEquals(UpdateNow(UpdateStep.OFFER), AppUpdate.now.value)
        AppUpdate.unfinished(app, offer)
        assertEquals("stopped: nothing is unfinished", UpdateNow(UpdateStep.OFFER), AppUpdate.now.value)
        assertTrue("what came stays", file.exists())
    }

    @Test
    fun u11_afterBeingKilledItGoesOnAndAWholeFileIsNotDownloadedAgain() {
        // Killed in the middle: only the rest is asked for.
        part(2_000_000)
        val first = Phone()
        Pretend(rest(2_000_000)).use { s -> assertNull(run(s, first)) }
        assertArrayEquals(apk, first.given)
        // Killed after the last byte, or while Android was asking: checked again, no request, the old session abandoned first.
        val second = Phone()
        assertNull(run(null, second))
        assertEquals(listOf("abandon", "stage", "commit 7"), second.did)
        assertArrayEquals(apk, second.given)
        // A part of an older release never goes into this one, and goes.
        val old = File(file.parentFile, "${"e".repeat(64)}.apk").apply { writeText("old") }
        assertNull(run(null, Phone()))
        assertFalse(old.exists())
    }

    @Test
    fun u12_aRefusalSaysWhichAndOnlyAWithdrawnReleaseDeletesThePart() {
        for ((head, step) in listOf(
            "302 Found\r\nLocation: https" + "://other.example.com/app.apk" to UpdateStep.REDIRECTED,
            "429 Too Many Requests" to UpdateStep.TOO_MANY, "503 Service Unavailable" to UpdateStep.SERVER, "404 Not Found" to UpdateStep.GONE,
        )) {
            part(4)
            Pretend(refusal(head)).use { s ->
                assertEquals(head, UpdateNow(step), run(s, Phone()))
                assertEquals("no second request, no other host", 1, s.requests.size)
            }
            assertEquals(head, step != UpdateStep.GONE, file.exists())
        }
    }

    @Test
    fun u13_anotherRangeOrMoreThanSaidIsDamagedAndDeleted() {
        part(4)
        Pretend(Triple("206 Partial Content\r\nContent-Range: bytes 5-${size - 1}/$size", apk.copyOfRange(5, apk.size), null)).use { s -> assertEquals(UpdateNow(UpdateStep.DAMAGED), run(s, Phone())) }
        assertFalse(file.exists())
        part(4)
        Pretend(Triple("206 Partial Content\r\nContent-Range: bytes 4-9/10", apk, null)).use { s -> assertEquals(UpdateNow(UpdateStep.DAMAGED), run(s, Phone())) }
        assertFalse(file.exists())
    }

    @Test
    fun u13_aPartThatIsNotTheServersFileIsAskedOnceFromTheStart() {
        val wrong = ByteArray(apk.size + 5)
        part(wrong.size, wrong)
        val phone = Phone()
        Pretend(refusal("416 Range Not Satisfiable\r\nContent-Range: bytes */$size"), whole()).use { s ->
            assertNull(run(s, phone))
            assertFalse(s.requests[1].contains("Range"))
        }
        assertArrayEquals(apk, phone.given)
        AppUpdate.forget(app)
        part(4)
        Pretend(refusal("416 Range Not Satisfiable"), refusal("416 Range Not Satisfiable")).use { s -> assertEquals(UpdateNow(UpdateStep.DAMAGED), run(s, Phone())) }
    }

    @Test
    fun u15_anotherFileThanTheOwnersIsDeletedAndNeverGivenToAndroid() {
        val phone = object : UpdatePhone by Phone() {
            val did = CopyOnWriteArrayList<String>()
            override fun abandon(app: Context) { did += "abandon" }
            override fun read(app: Context, file: File) = error("Android's reader got another file")
        }
        Pretend(whole(apk.copyOf().also { it[100]++ })).use { s -> assertEquals(UpdateNow(UpdateStep.NOT_THE_RELEASE), AppUpdate.run(app, s.http, offer, none, phone = phone, pause = {})) }
        assertFalse(file.exists())
        assertEquals(listOf("abandon"), phone.did)
    }

    @Test
    fun u16_to_u19_everyFailedCheckDeletesTheFileAndNothingIsGivenToAndroid() {
        for ((read, step) in listOf(
            null to UpdateStep.UNREADABLE, newer.copy(packageName = "com.example.other") to UpdateStep.OTHER_APP,
            newer.copy(signers = setOf("d".repeat(64))) to UpdateStep.OTHER_KEY, ours to UpdateStep.NOT_NEWER,
        )) {
            val phone = Phone(read = read)
            part(apk.size)
            assertEquals(UpdateNow(step), run(null, phone))
            assertFalse("$step", file.exists())
            assertEquals("$step", listOf("abandon"), phone.did)
            // U41: refused for good: the next day nothing is asked, loaded or given to Android, whatever the phone says now.
            val later = Phone()
            Pretend(whole()).use { s ->
                assertEquals(UpdateNow(step), run(s, later))
                assertEquals("$step", 0, s.requests.size)
            }
            assertEquals("$step", emptyList<String>(), later.did)
            assertTrue(AppUpdate.wipe(app))
            assertNull("$step: a wipe forgets it", AppUpdate.refused(app, offer))
            AppUpdate.stopped = false
        }
    }

    @Test
    fun u41_aRefusedReleaseNeverHoldsUpAnotherOneNorANewerAndroid() {
        part(apk.size)
        assertEquals(UpdateNow(UpdateStep.OTHER_KEY), run(null, Phone(read = newer.copy(signers = setOf("d".repeat(64))))))
        assertEquals(UpdateStep.OTHER_KEY, AppUpdate.refused(app, offer))
        // Another release, also one of the same version: loaded.
        val other = apk.copyOf().also { it[0]++ }
        val phone = Phone()
        Pretend(whole(other)).use { s -> assertNull(AppUpdate.run(app, s.http, offer.copy(sha256 = sha(other)), none, phone = phone, pause = {})) }
        assertArrayEquals(other, phone.given)
        // Refused under an older Android than the phone has now: tried again.
        val kept = displaySettings(app).getString("update-refused", null)!!
        displaySettings(app).edit().putString("update-refused", kept.replace(Regex(" \\d+$"), " 28")).commit()
        assertNull(AppUpdate.refused(app, offer))
        // Not readable as one: as nothing.
        displaySettings(app).edit().putString("update-refused", "${offer.sha256} LOST").commit()
        assertNull(AppUpdate.refused(app, offer))
    }

    /** On a required release a reason that may have been a passing problem is no end; every check counts again. */
    @Test
    fun u41_aRequiredReleaseIsLoadedAgainAfterAReasonThatMayPass() {
        val required = offer.copy(required = true)
        fun run(server: Pretend?, phone: Phone) = AppUpdate.run(app, server?.http ?: nowhere(), required, none, phone = phone, pause = {})
        part(apk.size)
        assertEquals(UpdateNow(UpdateStep.UNREADABLE), run(null, Phone(read = null)))
        assertFalse(file.exists())
        assertNull(AppUpdate.refused(app, required))
        assertEquals("not required: as before", UpdateStep.UNREADABLE, AppUpdate.refused(app, offer))
        val phone = Phone()
        Pretend(whole()).use { s -> assertNull(run(s, phone)) }
        assertArrayEquals(apk, phone.given)
        AppUpdate.answered(app, 7, PackageInstaller.STATUS_FAILURE_INVALID, null)
        assertEquals(UpdateNow(UpdateStep.NOT_FOR_PHONE), AppUpdate.now.value)
        assertNull(AppUpdate.refused(app, required))
        assertEquals("not required: as before", UpdateStep.NOT_FOR_PHONE, AppUpdate.refused(app, offer))
        // Loaded again, and refused for what follows from the file: that stays.
        for ((read, step) in listOf(
            newer.copy(packageName = "com.example.other") to UpdateStep.OTHER_APP, newer.copy(signers = setOf("d".repeat(64))) to UpdateStep.OTHER_KEY, ours to UpdateStep.NOT_NEWER,
        )) {
            displaySettings(app).edit().remove("update-refused").commit()
            Pretend(whole()).use { s -> assertEquals(UpdateNow(step), run(s, Phone(read = read))) }
            val later = Phone()
            Pretend(whole()).use { s ->
                assertEquals(UpdateNow(step), run(s, later))
                assertEquals("$step", 0, s.requests.size)
            }
            assertEquals("$step", emptyList<String>(), later.did)
        }
    }

    /** Refused once while required, then every check passed and the person said no: once no longer required, it is offered as ever. */
    @Test
    fun u41_aReleaseThatPassesEveryCheckAfterAllIsNotCalledRefusedAnyMore() {
        val required = offer.copy(required = true)
        part(apk.size)
        assertEquals(UpdateNow(UpdateStep.UNREADABLE), AppUpdate.run(app, nowhere(), required, none, phone = Phone(read = null), pause = {}))
        assertEquals(UpdateStep.UNREADABLE, AppUpdate.refused(app, offer))
        part(apk.size)
        assertNull(AppUpdate.run(app, nowhere(), required, none, phone = Phone(), pause = {}))
        AppUpdate.answered(app, 7, PackageInstaller.STATUS_FAILURE_ABORTED, null)
        assertEquals(UpdateNow(UpdateStep.CANCELLED), AppUpdate.now.value)
        assertNull(AppUpdate.refused(app, offer))
    }

    /** Android's "it does not work on this phone" ends what the person asked for: nothing goes on by itself after it. */
    @Test
    fun u41_afterAndroidsRefusalNothingGoesOnByItself() {
        part(apk.size)
        assertNull(run(null, Phone()))
        displaySettings(app).edit().putString("update-wanted", offer.sha256).commit()
        assertTrue(AppUpdate.wanted(app, offer))
        AppUpdate.answered(app, 7, PackageInstaller.STATUS_FAILURE_INVALID, null)
        assertEquals(UpdateNow(UpdateStep.NOT_FOR_PHONE), AppUpdate.now.value)
        assertFalse(AppUpdate.wanted(app, offer))
    }

    @Test
    fun u41_aFileThatWasNotTheOwnersSaysNothingAboutTheRelease() {
        Pretend(whole(apk.copyOf().also { it[100]++ })).use { s -> assertEquals(UpdateNow(UpdateStep.NOT_THE_RELEASE), run(s, Phone())) }
        assertNull(AppUpdate.refused(app, offer))
        val phone = Phone()
        Pretend(whole()).use { s -> assertNull(run(s, phone)) }
        assertTrue(phone.installed)
    }

    /** The app replaced by hand meanwhile: what the older one refused is asked anew. */
    @Test
    fun u41_aReplacedAppForgetsWhatTheOlderOneRefused() {
        part(apk.size)
        run(null, Phone(read = null))
        UpdateReceiver().onReceive(app, Intent(Intent.ACTION_MY_PACKAGE_REPLACED))
        assertNull(AppUpdate.refused(app, offer))
    }

    @Test
    fun u20_workNotSentYetGoesFirst() {
        part(apk.size)
        // Sent within the wait: it goes on by itself.
        var left = 2
        var sent = 0
        val phone = Phone()
        assertNull(run(null, phone, UnsentWork({ left }, { sent++ }, { false })) { left-- })
        assertEquals(1, sent)
        assertTrue(phone.installed)
        // Still waiting after a minute: said, nothing installed, the file stays.
        val stuck = Phone()
        assertEquals(UpdateNow(UpdateStep.UNSENT, waiting = 3), run(null, stuck, UnsentWork({ 3 }, {}, { false })))
        assertEquals(SelfUpdate.SEND_WAIT_MS, waits.sum())
        assertFalse(stuck.installed)
        assertTrue(file.exists())
        // "Update now" all the same: the person's choice.
        assertNull(run(null, stuck, UnsentWork({ 3 }, {}, { false }), anyway = true))
        assertTrue(stuck.installed)
    }

    /** A locked app sends nothing: the question comes at once, not after a minute of "First sending your saved work". */
    @Test
    fun u20_aLockedAppAsksAtOnce() {
        part(apk.size)
        var sent = 0
        val steps = mutableListOf<UpdateStep>()
        val locked = UnsentWork({ 2.also { steps += AppUpdate.now.value.step } }, { sent++ }, { false }, open = { false })
        assertEquals(UpdateNow(UpdateStep.UNSENT, waiting = 2), run(null, Phone(), locked))
        assertTrue("no wait: $waits", waits.isEmpty())
        assertEquals(0, sent)
        assertFalse("never said to be sending", UpdateStep.SENDING in steps)
        // Locked in the middle of the minute: the same.
        var open = true
        assertEquals(UpdateNow(UpdateStep.UNSENT, waiting = 2), run(null, Phone(), UnsentWork({ 2 }, { sent++ }, { false }, open = { open })) { waits += it; open = false })
        assertEquals(listOf(SelfUpdate.SEND_LOOK_MS), waits)
        assertEquals(1, sent)
    }

    /** Nothing unsent, no question; and the last of it sent while the app looks never makes it "At least 0 things". */
    @Test
    fun u20_noneIsNeverAskedAbout() {
        part(apk.size)
        val phone = Phone()
        assertNull(run(null, phone, UnsentWork({ 0 }, {}, { false }, open = { false })))
        assertTrue(phone.installed)
        var left = 1
        val asked = run(null, Phone(), UnsentWork({ left.also { left = 0 } }, {}, { false }, open = { false }))
        assertEquals(UpdateNow(UpdateStep.UNSENT, waiting = 1), asked)
    }

    @Test
    fun u21_onlyTheCheckedBytesAreInstalled() {
        part(apk.size)
        val phone = Phone(changes = true)
        assertEquals(UpdateNow(UpdateStep.NOT_THE_RELEASE), run(null, phone))
        assertEquals(listOf("abandon", "stage", "abandon"), phone.did)
        assertFalse(file.exists())
    }

    @Test
    fun u22_to_u26_androidsAnswers() {
        val window = Intent("android.content.pm.action.CONFIRM_INSTALL")
        part(apk.size)
        assertNull(run(null, Phone()))
        AppUpdate.answered(app, 7, PackageInstaller.STATUS_PENDING_USER_ACTION, window)
        assertEquals(UpdateNow(UpdateStep.ASKED, confirm = window), AppUpdate.now.value)
        // An answer of an earlier, abandoned session changes nothing.
        AppUpdate.answered(app, 6, PackageInstaller.STATUS_FAILURE_ABORTED, null)
        assertEquals(UpdateStep.ASKED, AppUpdate.now.value.step)
        for ((status, step) in listOf(
            PackageInstaller.STATUS_FAILURE_ABORTED to UpdateStep.CANCELLED, PackageInstaller.STATUS_FAILURE_BLOCKED to UpdateStep.BLOCKED,
            PackageInstaller.STATUS_FAILURE_STORAGE to UpdateStep.NO_ROOM, PackageInstaller.STATUS_FAILURE_TIMEOUT to UpdateStep.FAILED,
            PackageInstaller.STATUS_FAILURE to UpdateStep.FAILED, PackageInstaller.STATUS_PENDING_USER_ACTION to UpdateStep.FAILED,
            PackageInstaller.STATUS_FAILURE_CONFLICT to UpdateStep.NOT_FOR_PHONE, PackageInstaller.STATUS_FAILURE_INCOMPATIBLE to UpdateStep.NOT_FOR_PHONE,
            PackageInstaller.STATUS_FAILURE_INVALID to UpdateStep.NOT_FOR_PHONE,
        )) {
            part(10)
            AppUpdate.answered(app, 7, status, null)
            val need = if (step == UpdateStep.NO_ROOM) SelfUpdate.spaceNeeded(0, 10) else 0
            assertEquals("$status", UpdateNow(step, total = need), AppUpdate.now.value)
            assertEquals("$status", step != UpdateStep.NOT_FOR_PHONE, file.exists())
            assertEquals("$status: U41", step.takeIf { it == UpdateStep.NOT_FOR_PHONE }, AppUpdate.refused(app, offer))
        }
    }

    @Test
    fun u24_anInstallerThatRefusesTheSessionIsAFailureNotACrash() {
        part(apk.size)
        val phone = object : UpdatePhone by Phone() {
            override fun stage(app: Context, file: File): Pair<Int, String> = throw SecurityException("not allowed")
        }
        assertEquals(UpdateNow(UpdateStep.FAILED), AppUpdate.run(app, nowhere(), offer, none, phone = phone, pause = {}))
        assertTrue(file.exists())
    }

    @Test
    fun u27_theReplacedAppDeletesOnlyTheDownloadedFile() {
        val kept = File(app.noBackupFilesDir, "kept-work").apply { writeText("not sent yet") }
        val settings = app.getSharedPreferences("p384-test", Context.MODE_PRIVATE).apply { edit().putString("a", "b").commit() }
        part(10)
        UpdateReceiver().onReceive(app, Intent(Intent.ACTION_MY_PACKAGE_REPLACED))
        assertFalse(file.parentFile!!.exists())
        assertTrue("said at the next opening", displaySettings(app).getBoolean(AppUpdate.DONE, false))
        displaySettings(app).edit().clear().commit()
        UpdateReceiver().onReceive(app, Intent(Intent.ACTION_MY_PACKAGE_REPLACED))
        assertFalse("updated by hand: nothing to say", displaySettings(app).getBoolean(AppUpdate.DONE, false))
        assertEquals("not sent yet", kept.readText())
        assertEquals("b", settings.getString("a", null))
        kept.delete()
    }

    @Test
    fun u28_thePersonStopsItAndWhatCameStays() {
        val phone = object : UpdatePhone by Phone() {
            var asked = 0
            override fun free(dir: File) = Long.MAX_VALUE.also { if (asked++ == 1) AppUpdate.stop(app) } // at the first megabyte
            override fun commit(app: Context, session: Int) = error("nothing may be installed")
        }
        Pretend(whole()).use { s -> assertEquals(UpdateNow(UpdateStep.OFFER), AppUpdate.run(app, s.http, offer, none, phone = phone, pause = {})) }
        assertTrue("${file.length()}", file.length() in 1_000_000 until size)
    }

    private val entries = listOf("update-wanted", "update-size", AppUpdate.DONE, UpdateDesk.LATER, "update-refused")

    private fun leave() = displaySettings(app).edit().putString("update-refused", "${offer.sha256} OTHER_KEY 35").putString("update-wanted", offer.sha256).putLong("update-size", 9).putBoolean(AppUpdate.DONE, true).putLong(UpdateDesk.LATER, 5).commit()

    @Test
    fun u36_aWipeStopsTheDownloadAndLeavesNothingOfIt() {
        leave()
        part(1000)
        displaySettings(app).edit().putBoolean("outdoor-test", true).commit()
        val neighbour = File(app.noBackupFilesDir, "update-not-ours").apply { writeText("not sent yet") }
        assertTrue(AppUpdate.wipe(app))
        assertFalse(file.parentFile!!.exists())
        for (entry in entries) assertFalse(entry, displaySettings(app).contains(entry))
        assertTrue("the phone's own settings stay", displaySettings(app).contains("outdoor-test"))
        displaySettings(app).edit().clear().commit()
        // In the middle of a download: it ends, and what it still wrote goes too.
        shadowOf(app.packageManager).setCanRequestPackageInstalls(true)
        val began = CountDownLatch(1)
        val wiped = CountDownLatch(1)
        val wentOn = CopyOnWriteArrayList<Boolean>() // looked at below: an error thrown in the run is caught there
        val http = object : HttpTransport("https" + "://erp.example.com") {
            override fun release(part: File, more: (done: Long, total: Long) -> Boolean): Fetched {
                // Written again and again until the wipe is over: it meets a folder that is there.
                do {
                    runCatching { part.parentFile!!.mkdirs(); part.writeBytes(ByteArray(10)) }
                    began.countDown()
                } while (wiped.count > 0)
                wentOn += more(10, size)
                return Fetched.Lost("stopped")
            }
        }
        AppUpdate.start(app, http, offer, none, mobileData = true)
        assertTrue(began.await(10, TimeUnit.SECONDS))
        val done = List(50) { AppUpdate.wipe(app) }
        wiped.countDown()
        assertFalse("a run on its way does not make the wipe fail: it cleans up itself", false in done)
        until { !AppUpdate.busy }
        assertEquals("asked once after the wipe, and told to stop", listOf(false), wentOn)
        assertEquals(UpdateNow(UpdateStep.OFFER), AppUpdate.now.value)
        assertFalse(file.parentFile!!.exists())
        for (entry in entries) assertFalse(entry, displaySettings(app).contains(entry))
        assertEquals("what stands beside the update's folder stays", "not sent yet", neighbour.readText())
        neighbour.delete()
    }

    /** The account's wipe is then not called done, and runs again at the next start (P323). */
    @Test
    fun u36_aWipeThatCouldNotFinishSaysSo() {
        // The folder cannot be emptied (Linux, not as root: the build machines).
        part(1000)
        val folder = file.parentFile!!
        assertTrue(folder.setWritable(false))
        try {
            assertFalse(AppUpdate.wipe(app))
            assertTrue(file.exists())
        } finally {
            folder.setWritable(true)
        }
        assertTrue("it can again", AppUpdate.wipe(app))
        assertFalse(folder.exists())
        // The entries could not be written away.
        val full = object : ContextWrapper(app) {
            override fun getApplicationContext(): Context = this
            override fun getSharedPreferences(name: String, mode: Int): SharedPreferences {
                val real = super.getSharedPreferences(name, mode)
                return object : SharedPreferences by real {
                    override fun edit() = object : SharedPreferences.Editor by real.edit() {
                        override fun remove(key: String) = this
                        override fun commit() = false
                    }
                }
            }
        }
        leave()
        assertFalse(AppUpdate.wipe(full))
        assertTrue(AppUpdate.wipe(app))
        for (entry in entries) assertFalse(entry, displaySettings(app).contains(entry))
    }

    /** The run refuses the release just as the wipe comes: that word goes too. */
    @Test
    fun u36_aRefusalWrittenAfterTheWipeGoesWhenTheRunEnds() {
        shadowOf(app.packageManager).setCanRequestPackageInstalls(true)
        val http = object : HttpTransport("https" + "://erp.example.com") {
            override fun release(part: File, more: (done: Long, total: Long) -> Boolean): Fetched {
                AppUpdate.wipe(app)
                part.parentFile!!.mkdirs()
                part.writeBytes(apk)
                return Fetched.Whole // the file is no app: Android's own reader refuses it (U16)
            }
        }
        AppUpdate.start(app, http, offer, none, mobileData = true)
        until { !AppUpdate.busy }
        for (entry in entries) assertFalse(entry, displaySettings(app).contains(entry))
        assertFalse(file.parentFile!!.exists())
    }

    @Test
    fun u36_aRunThatIsJustStartingMakesNoFolderAfterAWipe() {
        val phone = object : UpdatePhone by Phone() {
            override fun abandon(app: Context) { AppUpdate.wipe(app) }
        }
        assertEquals(UpdateNow(UpdateStep.OFFER), AppUpdate.run(app, nowhere(), offer, none, phone = phone, pause = {}))
        assertFalse(file.parentFile!!.exists())
    }

    @Test
    fun u36_aWipeWhileAndroidGetsTheFileAsksNobody() {
        part(apk.size)
        val phone = object : UpdatePhone by Phone() {
            override fun stage(app: Context, file: File) = (7 to sha(file.readBytes())).also { AppUpdate.wipe(app) }
            override fun commit(app: Context, session: Int) = error("nothing may be installed")
        }
        assertEquals(UpdateNow(UpdateStep.OFFER), AppUpdate.run(app, nowhere(), offer, none, phone = phone, pause = {}))
    }

    @Test
    fun u37_aLeftOverGoesButNotWhileAndroidHasTheFile() {
        for (step in listOf(UpdateStep.HANDED, UpdateStep.ASKED)) {
            part(1000)
            AppUpdate.now.value = UpdateNow(step)
            AppUpdate.tidy(app)
            assertTrue("$step", file.exists())
        }
        AppUpdate.now.value = UpdateNow(UpdateStep.LOST)
        AppUpdate.tidy(app)
        assertFalse(file.parentFile!!.exists())
        assertEquals(UpdateNow(UpdateStep.OFFER), AppUpdate.now.value)
    }

    @Test
    fun theRealInstallerGetsTheFileInASessionOfThisAppAndOldSessionsGo() {
        part(apk.size)
        val installer = app.packageManager.packageInstaller
        val old = installer.createSession(PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL))
        RealPhone.abandon(app)
        assertNull(installer.getSessionInfo(old))
        val (id, given) = RealPhone.stage(app, file)
        assertEquals(offer.sha256, given)
        assertEquals(app.packageName, installer.getSessionInfo(id)?.appPackageName)
    }
}
