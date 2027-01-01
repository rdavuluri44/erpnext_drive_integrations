package com.example.erp.app

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.Attendance
import com.example.erp.core.CheckInSite
import com.example.erp.core.Cockpit
import com.example.erp.core.Fence
import com.example.erp.core.NoPlace
import com.example.erp.core.OwnFacts
import com.example.erp.core.Palettes
import com.example.erp.core.PlaceRead
import com.example.erp.core.Recovery
import com.example.erp.core.Reply
import com.example.erp.core.RequestProgress
import com.example.erp.core.RequestStatus
import com.example.erp.core.SaveResult
import com.example.erp.core.SiteShift
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDateTime
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** One recovery pass now, as the app's watcher gives it after the app came to the front (tests of other screens too). */
internal fun passNow() {
    val at = Recover.clock() + 10_000
    Recover.clock = { at }
    Recover.arrived()
    Recover.tick(open = true)
    // The pass was written from the test's thread: hand it to Compose at once, as the app's main thread does.
    androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
}

/** Something on the screen fails for a minute: the app's own tries slowed down, so the quiet "Try again" shows (R12). Locked meanwhile: nothing is read by it. */
internal fun slowNow() {
    val from = Recover.clock()
    for (after in listOf(0L, 30_000L, 60_000L)) {
        Recover.clock = { from + after }
        Recover.tick(open = false)
    }
    androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
    org.junit.Assert.assertTrue("nothing on the screen fails", Recover.slow)
}

/**
 * b42: the recovery pass against pretend servers: a screen that could not read reads again without a tap when the
 * connection returns; a refusal keeps its "Try again"; a locked app reads and sends nothing; a lost answer is settled by
 * `request_status` alone, never by a second send; the place is asked for again by itself.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AutoRecoverTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private var clock = 1_000_000L

    @Before
    fun start() {
        Recover.reset()
        Recover.clock = { clock }
        Recover.known(true)
    }

    @After
    fun end() {
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tick(open: Boolean = true) {
        Recover.tick(open)
        compose.waitForIdle()
    }

    // ---- A screen that could not read (Cockpit's figures, through the real ServerCockpit).

    @Volatile
    private var list: Reply = Reply.NoConnection("no signal")
    private val calls = CopyOnWriteArrayList<String>()
    private val cockpit = ServerCockpit(Transport { method, _, _ -> calls += method; if (method == Cockpit.CARDS) list else Reply.Answer(500) })

    private fun figures() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { Column { CockpitFigures(cockpit) } } }
        waitFor(Why.NO_CONNECTION.sentence)
    }

    private fun reads() = calls.count { it == Cockpit.CARDS }

    @Test
    fun theConnectionReturnsAndTheScreenReadsAgainWithoutATap() {
        figures()
        waitFor(Recovery.BY_ITSELF)
        absent("Try again")
        assertEquals(1, reads())
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        Recover.network(false)
        Recover.network(true)
        clock += 1_999
        tick()
        assertEquals("not before the network settled", 1, reads())
        clock += 1
        tick()
        waitFor("No figures are set up for you.")
        assertEquals(2, reads())
    }

    /** Not the connection: "Trying..." only while the app's own tries run, then "Didn't work." beside "Try again". */
    @Test
    fun aFailingServerSaysTryingThenDidntWork() {
        list = Reply.Answer(503)
        compose.setContent { ErpTheme(Palettes.LIGHT) { Column { CockpitFigures(cockpit) } } }
        waitFor(Recovery.BY_ITSELF_SOON)
        absent(Recovery.BY_ITSELF)
        fun buttons() = compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size
        assertEquals(0, buttons())
        compose.runOnIdle { slowNow() }
        compose.waitUntil(WAIT_MS) { buttons() == 1 }
        waitFor(Recovery.NOT_HELPED)
        absent("Trying...")
    }

    /** R7: without a network no pass goes, so "Trying..." would be untrue, also after a server that failed. */
    @Test
    fun aFailingServerThenNoNetworkSaysCheckYourConnection() {
        list = Reply.Answer(429)
        compose.setContent { ErpTheme(Palettes.LIGHT) { Column { CockpitFigures(cockpit) } } }
        waitFor(Recovery.BY_ITSELF_SOON)
        compose.runOnIdle { Recover.network(false) }
        waitFor(Recovery.BY_ITSELF)
        absent("Trying...")
        assertEquals("Check your connection.", byItselfNow())
        compose.runOnIdle { Recover.known(true) }
        waitFor(Recovery.BY_ITSELF_SOON)
        assertEquals("Didn't work. Trying...", byItselfNow())
    }

    /** P412: a server that failed says only the short text; beside something sent its own sentence stays. */
    @Test
    fun aServerThatFailedSaysOnlyTheShortText() {
        var sent by mutableStateOf(false)
        compose.setContent { ErpTheme(Palettes.LIGHT) { WaitingRead(Why.SERVER_FAILED, Why.SERVER_FAILED.sentence, sent = sent) {} } }
        waitFor(Recovery.BY_ITSELF_SOON)
        absent(Why.SERVER_FAILED.sentence)
        compose.runOnIdle { sent = true }
        waitFor(Why.SERVER_FAILED.sentence)
        waitFor(Recovery.AFTER_SEND)
        absent("Didn't work.")
    }

    /** Beside something sent, "shortly" is said only while the phone has a network. */
    @Test
    fun besideSomethingSentTheReadingSaysShortlyOnlyWithANetwork() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { WaitingRead(Why.SLOW_DOWN, Why.SLOW_DOWN.sentence, sent = true) {} } }
        waitFor("Please try again later.")
        waitFor(Recovery.AFTER_SEND)
        compose.runOnIdle { Recover.network(false) }
        waitFor(Recovery.BY_ITSELF)
        waitFor("Please try again later.")
        absent(Recovery.AFTER_SEND)
        absent("Didn't work.")
    }

    @Test
    fun aRefusalKeepsItsTryAgainAndIsNotReadByItself() {
        list = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { Column { CockpitFigures(cockpit) } } }
        waitFor(Why.NOT_ALLOWED.sentence)
        waitFor("Try again")
        repeat(3) { passNow(); compose.waitForIdle() }
        assertEquals(1, reads())
    }

    @Test
    fun stillFailingIsTriedAfterFiveFifteenAndSixtySecondsThenTheQuietTryAgainShows() {
        figures()
        Recover.arrived()
        tick()
        waitFor(Why.NO_CONNECTION.sentence)
        val counts = mutableListOf<Int>()
        for (wait in listOf(5_000L, 15_000L, 60_000L)) {
            tick()
            clock += wait - 1
            tick()
            counts += reads()
            clock += 1
            tick()
            waitFor(Why.NO_CONNECTION.sentence)
            counts += reads()
        }
        assertEquals(listOf(2, 3, 3, 4, 4, 5), counts)
        tick()
        waitFor("Try again")
        assertTrue(Recover.slow)
        // The quiet button reads too.
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        compose.onNode(hasText("Try again") and hasClickAction()).performClick()
        waitFor("No figures are set up for you.")
    }

    @Test
    fun aLockedAppReadsNothing() {
        figures()
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        Recover.network(false)
        Recover.network(true)
        Recover.arrived()
        for (step in 1..10) {
            clock += 60_000
            tick(open = false)
        }
        assertEquals(1, reads())
        // Unlocked: what was due goes.
        tick(open = true)
        waitFor("No figures are set up for you.")
    }

    // ---- A lost answer and the place, on My attendance.

    private val now = LocalDateTime.of(2026, 12, 6, 9, 0)
    private val site = CheckInSite("SITE-A", "Site A", Fence(17.0, 78.0, 100.0, 50.0), listOf(SiteShift("SHIFT-DAY", "Day", "08:00", "20:00", now.toLocalDate())), "SHIFT-DAY", selfPhotoRequired = false)
    private val inside = PlaceRead.Fix(17.0, 78.0, 8.0, now)
    private val rough = PlaceRead.Fix(17.0, 78.0, 80.0, now)
    private val saves = CopyOnWriteArrayList<String>()
    private val signs = CopyOnWriteArrayList<String>()
    private val places = ArrayDeque<PlaceRead>()
    private var placeReads = 0
    private var refreshed = 0

    @Volatile
    private var status: RequestStatus? = RequestStatus(true, RequestProgress.IN_PROGRESS, 90)
    private val asked = CopyOnWriteArrayList<String>()

    private fun actions() = AttendanceActions(
        sign = { what, done -> signs += what; done(true, null) },
        save = { id, _, _, _, done ->
            saves += id
            val answer = { done(SaveResult(com.example.erp.core.Outcome.NO_CONNECTION, "No connection.", com.example.erp.core.Trace("t", "x", 0, emptyList())), null) }
            if (holdSave) release = answer else answer()
        },
        place = { done -> placeReads++; done(places.removeFirstOrNull() ?: inside) },
        photo = { _, done -> done(null) },
        refresh = { refreshed++ },
        phoneSettings = null,
        now = { now },
        status = { key -> asked += key; status },
        outbox = box,
    )

    /** Set: the person's own send waits in [release] until the test lets it answer. */
    @Volatile
    private var holdSave = false

    @Volatile
    private var release: (() -> Unit)? = null
    private var box: OutboxStore? = null

    private val request = Unsent("check-in|SITE-A", "req-0000000000000001", "Check in", Attendance.CHECK_IN, mapOf("payload" to "{}"), "Check in at Site A")

    private fun lost() {
        val draft = AttendanceDraft().apply { id(request.key); noAnswer(request) }
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(OwnFacts("EMP-ME", listOf(site), emptyList(), online = true), actions(), onLeave = {}, draft = draft) } }
        waitFor("No answer yet")
    }

    /** b42 (Opus 7): the watcher registers its network callback once, and takes it away at stop (the activity's onStop). */
    @Test
    fun theWatchRegistersOnceAndUnregistersAtStop() {
        val app = RuntimeEnvironment.getApplication()
        val manager = shadowOf(app.getSystemService(android.net.ConnectivityManager::class.java))
        val before = manager.networkCallbacks.size
        val watch = ConnectionWatch(app) { true }
        watch.start()
        watch.start()
        assertEquals(before + 1, manager.networkCallbacks.size)
        watch.stop()
        watch.stop()
        assertEquals(before, manager.networkCallbacks.size)
    }

    /** P406: the watcher tells a network the phone does not call good from none at all; both are "not online" for the recovery. */
    @Test
    fun p406TheWatchTellsAnyNetworkFromNone() {
        val app = RuntimeEnvironment.getApplication()
        val system = app.getSystemService(android.net.ConnectivityManager::class.java)
        val manager = shadowOf(system)
        val network = system.activeNetwork!!
        fun can(validated: Boolean) = org.robolectric.shadows.ShadowNetworkCapabilities.newInstance().also {
            if (validated) shadowOf(it).addCapability(android.net.NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        }
        fun says(what: String, online: Boolean, any: Boolean) {
            shadowOf(android.os.Looper.getMainLooper()).idle()
            assertEquals(what, listOf(online, any), listOf(Recover.online, Recover.anyNetwork))
        }
        val before = manager.networkCallbacks.toSet()
        val watch = ConnectionWatch(app) { true }
        try {
            // What the phone has at the start: set by hand, the test phone's own network says nothing of itself.
            manager.setDefaultNetworkActive(false)
            watch.start()
            says("started without a network", online = false, any = false)
            watch.stop()
            manager.setDefaultNetworkActive(true)
            manager.setNetworkCapabilities(network, can(validated = false))
            watch.start()
            says("started on one not called good", online = false, any = true)
            // Then what it is told.
            val told = (manager.networkCallbacks - before).single()
            told.onLost(network)
            says("lost", online = false, any = false)
            told.onCapabilitiesChanged(network, can(validated = false))
            says("one not called good", online = false, any = true)
            told.onCapabilitiesChanged(network, can(validated = true))
            says("a good one", online = true, any = true)
            told.onLost(network)
            says("lost again", online = false, any = false)
        } finally {
            watch.stop()
            manager.setDefaultNetworkActive(true)
        }
    }

    @Test
    fun aLostAnswerIsSettledByRequestStatusWithoutATapAndNothingIsSentAgain() {
        lost()
        waitFor(Recovery.ASKING)
        assertEquals(listOf(request.id), asked.toList())
        status = RequestStatus(true, RequestProgress.DONE, 90)
        Recover.network(false)
        Recover.network(true)
        clock += 2_000
        tick()
        waitFor(Recovery.arrived("My days"))
        assertEquals(listOf(request.id, request.id), asked.toList())
        assertEquals("never a second write, never a fingerprint", listOf(0, 0), listOf(saves.size, signs.size))
        assertEquals(1, refreshed)
    }

    /** Opus M3: a lost own check-in that the outbox also holds leaves it once `request_status` says it arrived. */
    @Test
    fun anArrivedLostCheckInLeavesTheOutbox() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val store = OutboxStore.of(RuntimeEnvironment.getApplication()).also { it.forget() }
        store.user = { "a@example.com" }
        try {
            box = store
            assertTrue(store.keep(com.example.erp.core.Pending(request.id, request.method, request.args, request.what, "own|SITE-A|x", request.key, "a@example.com", System.currentTimeMillis(), com.example.erp.core.Outbox.ONE_DAY_MS)))
            assertEquals(1, store.waiting.size)
            status = RequestStatus(true, RequestProgress.DONE, 90)
            // Answered "done" at once: the page goes straight to the arrival.
            val draft = AttendanceDraft().apply { id(request.key); noAnswer(request) }
            compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(OwnFacts("EMP-ME", listOf(site), emptyList(), online = true), actions(), onLeave = {}, draft = draft) } }
            waitFor(Recovery.arrived("My days"))
            assertTrue("arrived: no longer in the outbox", store.waiting.none { it.id == request.id })
        } finally {
            store.forget()
            store.user = { null }
            Session.lock()
        }
    }

    /** Opus S2: while the person's own "Try again" sends, no earlier answer is shown; it is asked again once it ended. */
    @Test
    fun whileThePersonsTryAgainSendsNoEarlierAnswerIsShownAndItIsAskedAgainAfter() {
        status = RequestStatus(false, RequestProgress.NOT_RECEIVED, 90)
        holdSave = true
        lost()
        waitFor(Recovery.NOT_RECEIVED)
        assertEquals(1, asked.size)
        compose.onAllNodes(hasText("Try again", substring = true) and hasClickAction())[0].performScrollTo().performClick()
        compose.waitUntil(WAIT_MS) { release != null }
        compose.waitForIdle()
        absent(Recovery.NOT_RECEIVED)
        compose.runOnUiThread { release!!() } // the answer comes back on the main thread, as from the real save
        compose.waitForIdle()
        compose.waitUntil(WAIT_MS) { asked.size >= 2 }
        waitFor(Recovery.NOT_RECEIVED)
    }

    /** Opus S1: the start's "Try again", a pass and the unlock go through one guard: never two starts at once. */
    @Test
    fun aStartWhileOneRunsIsNotStartedTwice() {
        val waiting = mutableListOf<() -> Unit>()
        val starting = OneAtATime { waiting += it }
        var runs = 0
        assertTrue(starting { runs++ })
        assertFalse("a tap while the first runs", starting { runs++ })
        waiting.removeAt(0)()
        assertEquals(1, runs)
        assertTrue("after it ended, a new one", starting { runs++ })
        waiting.removeAt(0)()
        assertEquals(2, runs)
    }

    /** One that must not be lost (an unlock's) goes once, as soon as the running one ended; one that threw frees the place. */
    @Test
    fun aStartThatMustGoRunsOnceAfterTheRunningOne() {
        val waiting = mutableListOf<() -> Unit>()
        val starting = OneAtATime { waiting += it }
        val runs = mutableListOf<String>()
        assertTrue(starting { runs += "own" })
        assertFalse(starting(must = true) { runs += "unlock" })
        assertFalse(starting(must = true) { runs += "unlock again" })
        assertFalse(starting { runs += "pass" })
        waiting.removeAt(0)()
        assertEquals(listOf("own", "unlock again"), runs)
        assertTrue("the place is free", starting { error("broken") })
        assertTrue(runCatching { waiting.removeAt(0)() }.isFailure)
        assertTrue("also after one that threw", starting { runs += "last" })
    }

    /**
     * Opus M2: `face_people` refused (a code, not the connection): re-reads of My team at the passes do not ask it again,
     * so the face part is withdrawn once, not at every pass.
     */
    @Test
    fun aRefusedFacePartIsNotAskedAgainAtEveryPass() {
        val shift = """[{"name": "DAY", "label": "Day", "start": "07:00", "end": "19:00", "attendance_date": "${now.toLocalDate()}"}]"""
        val people = CopyOnWriteArrayList<String>()
        // Counted on the reading thread (just after the refused answer), read on the test's: an atomic, and waited for.
        val withdrawn = java.util.concurrent.atomic.AtomicInteger()
        val reader = Transport { method, _, _ ->
            when (method.substringAfterLast('.')) {
                "bootstrap" -> Reply.Answer(200, fields = mapOf(
                    "user" to "sup@example.com", "employee" to "EMP-SUP", "check_in_sites" to "[]",
                    "sites" to """[{"name": "S1", "label": "Pretend Site", "supervisor": true, "shifts": $shift, "shift_now": "DAY", "assets": []}]""",
                ))
                // The site's team cannot be read: every pass reads My team again.
                "team" -> Reply.NoConnection("test")
                "my_records" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
                else -> if (method == com.example.erp.core.FaceRegistration.PEOPLE) {
                    people += method
                    Reply.Answer(403, fields = mapOf("code" to "face_part_not_granted"))
                } else Reply.Answer(404)
            }
        }
        val server = ServerAttendance(reader, Transport { _, _, _ -> Reply.NoConnection("test") }, com.example.erp.core.Tracer(), withdrawFace = { { withdrawn.incrementAndGet() } })
        val faces = TeamFaces(face = { com.example.erp.core.WorkerFace.REGISTERED })
        compose.setContent { ErpTheme(Palettes.LIGHT) { ServerTeamScreen(server, { _, done -> done(true, null) }, onLeave = {}, faces = faces) } }
        // The withdrawal follows the refused answer on the reading thread: waited for, never assumed done with the read.
        compose.waitUntil(WAIT_MS) { people.size == 1 && withdrawn.get() == 1 }
        repeat(3) {
            clock += 10_000
            Recover.arrived()
            tick()
        }
        compose.waitForIdle()
        assertEquals("asked once", 1, people.size)
        assertEquals("withdrawn once", 1, withdrawn.get())
    }

    @Test
    fun notReceivedIsLeftToThePersonsTryAgainAndPassesSendNothing() {
        status = RequestStatus(false, RequestProgress.NOT_RECEIVED, 90)
        lost()
        waitFor(Recovery.NOT_RECEIVED)
        repeat(5) { passNow(); compose.waitForIdle() }
        assertEquals("asked once: the answer is known", 1, asked.size)
        assertEquals("no automatic send, decision or signature", listOf(0, 0), listOf(saves.size, signs.size))
        waitFor("Try again")
    }

    private fun home() {
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(OwnFacts("EMP-ME", listOf(site), emptyList(), online = true), actions(), onLeave = {}) } }
    }

    @Test
    fun aRoughPlaceIsAskedForAgainByItself() {
        places += listOf(rough, inside)
        home()
        waitFor("Location not exact enough")
        waitFor(Recovery.STILL_FINDING)
        compose.mainClock.advanceTimeBy(Recovery.PLACE_SOON_MS + 100)
        waitFor("Inside the site.")
        absent(Recovery.STILL_FINDING)
        assertEquals(2, placeReads)
    }

    @Test
    fun locationSwitchedOnIsReadByItself() {
        places += listOf(PlaceRead.Missing(NoPlace.LOCATION_OFF), PlaceRead.Missing(NoPlace.LOCATION_OFF), inside)
        home()
        waitFor(NoPlace.LOCATION_OFF.line)
        waitFor("It is read by itself once location is switched on.")
        compose.mainClock.advanceTimeBy(Recovery.PLACE_SOON_MS + 100)
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(Recovery.PLACE_SOON_MS + 100)
        waitFor("Inside the site.")
        assertEquals(3, placeReads)
    }

    @Test
    fun noFixInTimeIsLookedForAgainAtThePass() {
        places += PlaceRead.Missing(NoPlace.NO_FIX)
        home()
        waitFor("The app keeps looking by itself.")
        compose.mainClock.advanceTimeBy(60_000)
        assertEquals("nothing before a pass", 1, placeReads)
        passNow()
        waitFor("Inside the site.")
        assertEquals(2, placeReads)
    }

    @Test
    fun aRefusedPermissionIsThePersonsAndKeepsItsButton() {
        places += PlaceRead.Missing(NoPlace.PERMISSION_REFUSED)
        home()
        waitFor(NoPlace.PERMISSION_REFUSED.line)
        repeat(3) { passNow(); compose.mainClock.advanceTimeBy(10_000) }
        assertEquals(1, placeReads)
        waitFor("Read the place again")
    }
}
