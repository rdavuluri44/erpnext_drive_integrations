package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.AppSettings
import com.example.erp.core.Approvals
import com.example.erp.core.Attendance
import com.example.erp.core.CheckInSite
import com.example.erp.core.Cockpit
import com.example.erp.core.Cue
import com.example.erp.core.CueAnswer
import com.example.erp.core.Fence
import com.example.erp.core.Lanes
import com.example.erp.core.OwnFacts
import com.example.erp.core.Palettes
import com.example.erp.core.Pending
import com.example.erp.core.PlaceRead
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.ServerCue
import com.example.erp.core.SiteShift
import com.example.erp.core.SlowDown
import com.example.erp.core.Tasks
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicInteger
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * b57, the call budget (peak design of 8 Dec, section 2): how many server calls one app open, each screen, one check-in
 * and coming back online with waiting marks make against a pretend server, and how many are on their way at once. A
 * change that adds a call fails here and names the call; a change that removes one updates the budget. The frame is
 * wired as MainActivity wires it (the reads through the offline copies), in a real build (no stand-ins). The sign-in's
 * own start answer at an unlock is counted in AccountTest (`cb0`).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class CallBudgetTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ME = "sup@example.com"

        /** An app open on Cockpit (CB1), which every test that opens the frame waits for before its first step. */
        val OPEN = mapOf(
            "bootstrap" to 1, "my_attendance" to 1, "team" to 1, "my_records" to 1, "waiting" to 1, "team_requests" to 1, "mine" to 1, "cockpit_cards" to 1, "get_result" to 1,
        )
    }

    @get:Rule
    val compose = createComposeRule()

    private val app: android.content.Context get() = RuntimeEnvironment.getApplication()
    private val today = LocalDate.now()
    private val shift = """[{"name": "DAY", "label": "Day", "start": "00:00", "end": "23:59", "attendance_date": "$today"}]"""

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = fields.toMap())

    private val task = """{"name": "TASK-2", "title": "Order safety helmets", "state": "Open", "due_date": "$today", "project": null, "department": "Civil",
         "responsible": "$ME", "responsible_name": "Supervisor B", "assigned_by": "$ME", "assigned_by_name": "Supervisor B", "needs_proof": "", "needs_check": false,
         "completed_by": null, "completed_by_name": null, "checked_by": null, "checked_by_name": null, "revision": 3, "kind": "Request",
         "priority": "Medium", "waiting_reason": null, "completion_note": null, "description": null, "proof_file": null,
         "days_late": 0, "due_soon": true, "waits_for_check": false, "can": ["start"]}"""

    private val card = """{"name": "Leave applications waiting", "label": "Leave applications waiting", "type": "Document Type", "function": "Count",
        "currency": "", "money": false, "color": "", "show_percentage_stats": false, "call": "${Cockpit.GET_RESULT}",
        "args": {"doc": {"name": "Leave applications waiting", "document_type": "Leave Application", "function": "Count", "aggregate_function_based_on": null, "parent_document_type": null},
        "filters": [["Leave Application", "status", "=", "Open", false]]}}"""

    /** A supervisor of one site with one shift now; one thing waits, one task, one Cockpit figure. */
    private val server = Transport { method, _, _ ->
        when (method.substringAfterLast('.')) {
            "bootstrap" -> ok(
                "user" to ME, "employee" to "EMP-A", "server_now" to "$today 10:00:00",
                "check_in_sites" to """[{"name": "S1", "label": "Pretend Site", "shifts": $shift, "shift_now": "DAY"}]""",
                "sites" to """[{"name": "S1", "label": "Pretend Site", "supervisor": true, "approver": false, "verifier": false, "shifts": $shift, "shift_now": "DAY", "assets": []}]""",
            )
            "my_attendance" -> ok("value" to "[]")
            "my_records" -> ok("value" to "[]")
            "team" -> ok("workers" to """[{"employee": "W1", "employee_name": "Pretend Worker", "state": "Not recorded", "can_capture": true}]""", "total" to "1", "missing" to "1", "attendance_date" to "$today")
            "mine" -> ok("ok" to "true", "level" to "supervisor", "today" to "$today", "counts" to "{}",
                "groups" to """{"overdue": [], "today": [$task], "this_week": [], "later": [], "to_confirm": []}""", "given_by_me" to "[]")
            "board" -> ok("ok" to "true", "today" to "$today", "tasks" to "[$task]", "scope" to """{"projects": [], "departments": []}""")
            "people" -> ok("ok" to "true", "people" to """[{"user": "$ME", "label": "Supervisor B", "department": "Civil"}]""")
            "waiting" -> ok("items" to """[{"mark": "${"2".repeat(32)}", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "FAE-2", "waiting_since": "2026-12-01 08:00:00", "deadline": null}]""", "count" to "1")
            "phone_pending" -> ok("items" to "[]")
            // P325: one closed day alone (its worked day is read: one detail call) and two of another day folded (none).
            "items" -> ok("inform" to listOf("N1" to "2026-12-02", "N2" to "2026-12-01", "N3" to "2026-12-01").joinToString(",", "[", "]") { (n, day) ->
                """{"key": "log/$n", "kind": "notice", "subject": "s", "doctype": "Field Attendance Exception", "name": "FAX-$n", "reason": "supervisor_mistake", "at": "${day}T09:00:00"}"""
            })
            "attendance_exception_detail" -> ok("name" to "FAX-N1", "attendance_date" to "2026-12-01")
            "pending" -> ok("items" to "[]")
            "cockpit_cards" -> ok("cards" to "[$card]", "skipped" to "[]")
            "get_result" -> ok("value" to "7")
            "check_in_cue" -> ok("cue_id" to "cue-1", "cue" to "blink", "expires_in_s" to "30")
            "request_status" -> ok("received" to "false", "state" to "not_received", "keep_days" to "90")
            "self_check_in" -> ok("name" to "FAE-1", "state" to "Submitted", "check_in_time" to "$today 08:57:03", "location_missing" to "false")
            // R8: no team request waits (a bare 404 would make Inbox's list unreadable, T9).
            "team_requests" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            else -> Reply.Answer(404)
        }
    }

    /** Every call by the last part of its method, and the most on their way at the same moment. */
    private class Meter(private val inner: Transport) : Transport {
        val calls = CopyOnWriteArrayList<String>()
        val bodies = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
        val onWay = AtomicInteger()
        val most = AtomicInteger()

        /** Set: the call of this name waits for the latch (counted as on its way), so the waves of an open are told apart. */
        @Volatile
        var hold: Pair<String, java.util.concurrent.CountDownLatch>? = null

        /**
         * P312, the pretend clock: set, each call off the main thread waits (counted as on its way) until the test lets
         * it go ([release]) once nothing more of the app's can start. So calls sent together are always seen on their
         * way together, whatever the machine's speed, and no real time passes for an answer.
         */
        @Volatile
        var gated = false
        private val gate = java.util.concurrent.LinkedBlockingQueue<java.util.concurrent.CountDownLatch>()

        override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
            calls += method.substringAfterLast('.')
            bodies += method.substringAfterLast('.') to args
            most.accumulateAndGet(onWay.incrementAndGet(), ::maxOf)
            try {
                hold?.let { (name, latch) -> if (name == method.substringAfterLast('.')) latch.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS) }
                // A call on the test's own (main) thread is answered at once: nothing else could let it go.
                if (gated && !android.os.Looper.getMainLooper().isCurrentThread) {
                    java.util.concurrent.CountDownLatch(1).also { gate += it }.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
                }
                return inner.call(method, args, trackingId)
            } finally {
                onWay.decrementAndGet()
            }
        }

        /** The calls since [from], counted by name. */
        fun since(from: Int): Map<String, Int> = calls.drop(from).groupingBy { it }.eachCount().toSortedMap()

        fun reset() {
            most.set(onWay.get())
        }

        /** Lets every call waiting at the gate go; how many. */
        fun release(): Int = generateSequence { gate.poll() }.onEach { it.countDown() }.count()
    }

    private val meter = Meter(server)
    private val copies by lazy { KeptCopies(app, { ME }, { 1 }, { true }, { false }, { System.currentTimeMillis() }) }

    @Before
    fun open() {
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
        forgetServerTasks()
        InboxIds.clear()
    }

    @After
    fun close() {
        APP_LANES.clear()
        Session.lock()
        Safe.wipe(app)
    }

    /**
     * A later change that adds (or removes) a call fails with the case, each call that changed, and what to do. The
     * budget is exact on purpose: a removed call is good news, and the number here is then lowered with it.
     */
    private fun budget(case: String, expected: Map<String, Int>, actual: Map<String, Int>) {
        val changed = (expected.keys + actual.keys).toSortedSet().filter { (expected[it] ?: 0) != (actual[it] ?: 0) }
        assertTrue(
            "Call budget for \"$case\" changed: " + changed.joinToString { "$it ${expected[it] ?: 0} -> ${actual[it] ?: 0}" } +
                ". Every call at an app open is paid by every phone at 8:00 (peak design 8 Dec). Remove the new call, or, if it is needed, " +
                "raise this budget in CallBudgetTest and say why in the commit.",
            changed.isEmpty(),
        )
    }

    /** At most [limit] calls on their way at the same moment; more fails with the case. */
    private fun atOnce(case: String, limit: Int) {
        assertTrue("Call budget for \"$case\": ${meter.most.get()} calls on their way at once, at most $limit allowed (b58 adds the lanes).", meter.most.get() <= limit)
    }

    /** Some of the app's own work runs off the main thread now (its code or a coroutine's, not parked or waiting). */
    private fun running(): Boolean = Thread.getAllStackTraces().any { (thread, stack) ->
        thread !== Thread.currentThread() && thread.state == Thread.State.RUNNABLE &&
            stack.any { it.className.startsWith("com.example.erp.") || it.className.startsWith("kotlinx.coroutines.") }
    }

    /**
     * P312: nothing of the app's runs off the main thread, a few looks apart, no call started meanwhile, and nothing
     * is left due on the main looper (review B1: a post made during the looks is not lost; the next round runs it).
     */
    private fun calm(): Boolean {
        val from = meter.calls.size
        repeat(3) {
            if (running()) return false
            Thread.sleep(5)
        }
        return !running() && meter.calls.size == from && org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).isIdle
    }

    /** Set by the tests that show a screen: Compose's own wait is slow (seconds) with nothing shown, the looper's then does. */
    private var shown = false

    /** The main thread's waiting work done: Compose's (its effects too) with a screen shown, else the main looper's. */
    private fun idle() = if (shown) compose.waitForIdle() else org.robolectric.Shadows.shadowOf(android.os.Looper.getMainLooper()).idle()

    /** Until [condition], letting the gated calls go each time the app is calm (the pretend server answers then). */
    private fun until(condition: () -> Boolean) {
        val end = System.nanoTime() + WAIT_MS * 1_000_000
        while (true) {
            idle()
            if (condition()) return
            if (System.nanoTime() > end) throw androidx.compose.ui.test.ComposeTimeoutException("Condition still not satisfied after $WAIT_MS ms")
            if (calm()) meter.release()
        }
    }

    /**
     * Until each call of [expected] was made since [from] and nothing is on its way. A call that follows another one (Inbox's
     * `phone_pending`, Cockpit's figures) starts only once the answer before it was written to the phone and handed to the
     * screen: on a busy computer longer than [settle]'s quiet time. A call that never comes: the budget names it.
     */
    private fun arrived(from: Int, expected: Map<String, Int>) {
        try {
            until { meter.onWay.get() == 0 && meter.since(from).let { made -> expected.all { (name, times) -> (made[name] ?: 0) >= times } } }
        } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
            println("b57 calls: not all of $expected came in $WAIT_MS ms (${e.message})")
        }
    }

    /** Until nothing is on its way and nothing new started for a while: a call too many is seen here. */
    private fun settle() {
        var seen = -1
        var quiet = 0
        // Four quiet rounds in a row (review B1): a reading that starts only after another answered (Cockpit's figures),
        // or after several hops between a worker and the main thread that make no call (Inbox's phone_pending), is seen too.
        // The limit: a coroutine resuming on Compose's own test dispatcher is not in the main looper, only the next
        // round's wait runs it. So settle() sees a call after at most three such silent hops in a row; anyone who adds a
        // hop to a screen's reading must raise the round count.
        // Not seen at all: a real-time pause (Thread.sleep, a coroutine delay on IO or Default, a main-looper postDelayed
        // in paused mode); a call made after one would be missed. The measured paths have none today (Inbox's burst
        // delay runs on the composition's dispatcher; the outbox tests pass pause = {}).
        until {
            if (calm()) {
                quiet = if (meter.release() == 0 && meter.onWay.get() == 0 && meter.calls.size == seen) quiet + 1 else 0
                seen = meter.calls.size
            } else {
                quiet = 0
            }
            quiet >= 4
        }
    }

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    /** The frame as MainActivity draws it for a signed-in person in a real build: the reads through the offline copies. */
    private fun showFrame(testBuild: Boolean = false) {
        meter.gated = true
        shown = true
        val reader = copies.around(meter)
        val tracer = Tracer()
        val attendance = ServerAttendance(reader, meter, tracer)
        val inbox = ServerInbox(reader, meter, tracer) { ME }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(
                        Palettes.LIGHT, testBuild, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                        attendance = attendance, inbox = inbox, hr = ServerHr(reader), cockpit = ServerCockpit(reader),
                        tasks = ServerTasks(reader, meter, tracer) to ME, sessions = ServerSessions(reader, meter, tracer),
                        numberCheck = ServerNumberCheck(meter, meter, tracer, openSms = { _, _ -> true }), person = "Supervisor B",
                        // b104 (R16): as MainActivity: a supervisor sees Access requests only while `pending` lists them one.
                        accessRequests = inbox.signups, accessAlways = false,
                    ),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
    }

    private fun waitFor(text: String) = until { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }

    private fun bar(place: Place) = compose.onNode(hasText(place.label) and isSelectable()).performClick()

    private fun row(title: String) {
        // b62: the row itself is waited for; a screen still reading has no button yet.
        until { compose.onAllNodes(hasText(title) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(hasText(title) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
    }

    /** The calls the steps so far have counted: one that comes only after its step ended counts in the next, never in none (except after the last step). */
    private var counted = 0

    /** One step and what it cost: the calls by name, and the most on their way at once during it; [expected] is waited for. */
    private fun step(expected: Map<String, Int> = emptyMap(), action: () -> Unit): Map<String, Int> {
        val from = counted
        meter.reset()
        action()
        arrived(from, expected)
        settle()
        val all = meter.calls.toList()
        counted = all.size
        return all.drop(from).groupingBy { it }.eachCount().toSortedMap().also { println("b57 calls: $it, at most ${meter.most.get()} at once") }
    }

    /** One step, exactly within its budget. */
    private fun budget(case: String, expected: Map<String, Int>, action: () -> Unit) {
        budget(case, expected, step(expected, action))
    }

    /** The frame opened on Cockpit, all its calls made. */
    private fun openFrame(testBuild: Boolean = false) = budget("app open", OPEN) { showFrame(testBuild); waitFor("Tasks Today") }

    /** CB1: the first screen of an open (Cockpit): the start answer once, not once for each half of the attendance cards. */
    @Test
    fun cb1_anAppOpenOnCockpit() {
        // Two waves: the bar's readings and Cockpit's start answer together, then what follows the start answer. The
        // start answer is held until the first wave is over, so each wave is measured on its own, whatever the timing.
        val held = java.util.concurrent.CountDownLatch(1)
        meter.hold = "bootstrap" to held
        meter.reset()
        showFrame()
        until { meter.calls.containsAll(listOf("bootstrap", "waiting", "mine")) && meter.onWay.get() == 1 }
        // b58 (core `Lanes` L3): the open's reads are background reads, at most two on their way.
        atOnce("app open, Cockpit, first wave", Lanes.READS)
        meter.reset()
        held.countDown()
        waitFor("Tasks Today")
        arrived(0, OPEN)
        settle()
        atOnce("app open, Cockpit, second wave", Lanes.READS)
        budget("app open, Cockpit", OPEN, meter.since(0))
    }

    /** CB2: each place from the bar, after the open: its own reads only. */
    @Test
    fun cb2_eachPlaceFromTheBar() {
        openFrame()
        budget("open Tasks", mapOf("mine" to 1, "board" to 1, "people" to 1)) { bar(Place.TASKS) }
        // Leaving Tasks reads the person's tasks again for the bar (a task may have been done there): one `mine`.
        // R8 (b114): every reading of Inbox's list asks `team_requests` beside `waiting` (the server lists none there).
        // P325: and its notices ("For my information", `items`), once, and the worked day of each closed day shown alone.
        budget("open Inbox (from Tasks)", mapOf("waiting" to 1, "team_requests" to 1, "phone_pending" to 1, "mine" to 1, "items" to 1, "attendance_exception_detail" to 1)) { bar(Place.INBOX) }
        // Cockpit reads all its parts again (seconds after the open; b58), and Inbox, just left, once for the bar.
        budget("back to Cockpit", mapOf("bootstrap" to 1, "my_attendance" to 1, "team" to 1, "my_records" to 1, "waiting" to 1, "team_requests" to 1, "cockpit_cards" to 1, "get_result" to 1)) { bar(Place.COCKPIT) }
        // b104 (R16): More asks `pending` once: a line manager told of a new phone sees Access requests only while it lists one.
        budget("open More", mapOf("pending" to 1)) { bar(Place.MORE) }
    }

    /** CB3: My attendance from More: the start answer and the person's days. */
    @Test
    fun cb3_myAttendance() {
        openFrame()
        budget("open More", mapOf("pending" to 1)) { bar(Place.MORE) }
        budget("open My attendance", mapOf("bootstrap" to 1, "my_attendance" to 1)) { row("My attendance"); waitFor("Pretend Site") }
    }

    /** CB4: Chat and Mail are stand-ins in test builds and absent in a real one; Drive has no screen: no server call. */
    @Test
    fun cb4_chatAndMailCallNothing() {
        openFrame(testBuild = true)
        budget("open Chat (stand-in)", emptyMap()) { bar(Place.CHAT) }
        budget("open More", mapOf("pending" to 1)) { bar(Place.MORE) }
        budget("open Mail (stand-in)", emptyMap()) { row("Mail") }
    }

    // ---- One check-in (signed, with a selfie: a stand-in string here; no camera is started).

    private val now = LocalDateTime.of(2026, 11, 30, 9, 0)
    private val day = SiteShift("SHIFT-DAY", "Day", "08:00", "20:00", now.toLocalDate())
    private val site = CheckInSite("SITE-A", "Site A", Fence(17.0, 78.0, 100.0, 50.0), listOf(day), "SHIFT-DAY", selfPhotoRequired = false, ownFaceRequired = true)

    /** CB5: one check-in: the step, the check-in, then the screen's fresh facts. Sizes of what is sent, never its content. */
    @Test
    fun cb5_oneCheckIn() {
        val attendance = ServerAttendance(meter, meter, Tracer())
        val refreshed = AtomicInteger()
        val main = android.os.Handler(android.os.Looper.getMainLooper())
        val actions = AttendanceActions(
            sign = { _, done -> done(true, null) },
            save = { id, action, method, args, done -> kotlin.concurrent.thread { val (result, code) = attendance.save(id, action, method, args); main.post { done(result, code) } } },
            place = { done -> done(PlaceRead.Fix(17.0, 78.0, 8.0, now)) },
            photo = object : PhotoTaker {
                override fun take(selfie: Boolean, done: (photo: String?) -> Unit) = done(STAND_IN)
                override fun face(selfie: Boolean, who: FaceWho?, candidates: List<FaceWho>, run: CaptureRun?, done: (FaceShot?) -> Unit) = done(FaceShot(STAND_IN, null))
                override fun cued(cue: Cue, who: FaceWho?, done: (FaceShot?) -> Unit) = done(FaceShot(STAND_IN, matched, cue))
            },
            refresh = { kotlin.concurrent.thread { attendance.own(); refreshed.incrementAndGet() } },
            phoneSettings = null,
            now = { now },
            key = CheckInKey(cue = { done -> kotlin.concurrent.thread { val cue = attendance.cue(); main.post { done(cue) } } }, sign = { _, done -> done(KeyOutcome.Done(byteArrayOf(1, 2, 3))) }, held = { true }),
        )
        val fingerprint = AppSettings.DEFAULTS.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!
        shown = true
        compose.setContent { ErpTheme(Palettes.LIGHT) { AttendanceScreen(OwnFacts("EMP-A", listOf(site), emptyList(), user = ME, online = true), actions, onLeave = {}, draft = AttendanceDraft(), settings = fingerprint) } }
        val calls = step {
            row("Take a selfie and check in, with your fingerprint")
            try {
                waitFor("Checked in at")
            } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
                val texts = compose.onAllNodes(androidx.compose.ui.test.SemanticsMatcher("any") { true }, useUnmergedTree = true).fetchSemanticsNodes()
                    .flatMap { it.config.getOrNull(androidx.compose.ui.semantics.SemanticsProperties.Text).orEmpty().map { t -> t.text } }
                throw AssertionError("b57 check-in did not finish; calls ${meter.calls}; screen: $texts", e)
            }
            until { refreshed.get() == 1 }
        }
        budget("one check-in", mapOf("check_in_cue" to 1, "self_check_in" to 1, "bootstrap" to 1, "my_attendance" to 1), calls)
        // Sizes only: the body as HttpTransport sends it (JSON), without the photo; the photo's own size is measured below
        // on made-up pictures (never a camera picture).
        val args = meter.bodies.single { it.first == "self_check_in" }.second
        val body = JSONObject().apply { for ((k, v) in args) put(k, v ?: JSONObject.NULL) }.toString().toByteArray().size
        val photoChars = args.values.sumOf { v -> if (v == null) 0 else Regex(Regex.escape(STAND_IN)).findAll(v).count() * STAND_IN.length }
        println("b57 check-in body: ${body - photoChars} bytes without the photo (fields: ${args.keys.sorted()})")
        assertTrue("b57: a check-in without its photo stays small (${body - photoChars} bytes)", body - photoChars < 4_096)
    }

    /** CB6: the photo's size as sent (`dataUrl`: longest side 1280, JPEG 85, base64), on made-up pictures only. */
    @Test
    fun cb6_thePhotosSizeOnMadeUpPictures() {
        val side = SettingsInUse.now.photoMaxSidePx
        val random = java.util.Random(57)
        val noise = android.graphics.Bitmap.createBitmap(side, side * 3 / 4, android.graphics.Bitmap.Config.ARGB_8888).apply {
            for (y in 0 until height) for (x in 0 until width) setPixel(x, y, random.nextInt() or (0xFF shl 24))
        }
        val flat = android.graphics.Bitmap.createBitmap(side, side * 3 / 4, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xFF808080.toInt()) }
        val worst = dataUrl(noise).length
        val least = dataUrl(flat).length
        println("b57 photo as sent: $least bytes (one grey) to $worst bytes (noise, the worst case) at ${side}px")
        assertTrue(least in 1..worst)
    }

    // ---- Back online with three marks waiting.

    /** CB7: three waiting check-ins: three sends, one at a time, nothing asked first (never tried); tried ones ask first. */
    @Test
    fun cb7_backOnlineWithThreeWaitingMarks() {
        meter.gated = true // a send moved off this thread is held, so sends that overlap are seen together
        OutboxStoreTest.newStore()
        val box = OutboxStore.of(app).apply { user = { ME }; phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) }; forget() }
        try {
            fun pending(n: Int, tried: Boolean) = Pending(
                "req-00000000000000$n$n", Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"req-00000000000000$n$n\",\"offline\":true}"), "Check in at Site $n, without signal",
                com.example.erp.core.Outbox.ownDoc("SITE-$n", LocalDate.of(2026, 12, 6)), "in|SITE-$n|2026-12-06", ME, T0 + n, com.example.erp.core.Outbox.ONE_DAY_MS, tried, "eyJ1Ijoi.AQID",
            )
            for (n in 1..3) assertTrue(box.keep(pending(n, tried = false)))
            val fresh = step { box.flush(meter, meter, Tracer(), now = { T0 }, pause = {}) }
            budget("back online, 3 marks never sent", mapOf("self_check_in" to 3), fresh)
            atOnce("back online, 3 marks never sent", 1)
            // Lost answers: each asks `request_status` first; the server never had them, so each is sent again.
            for (n in 4..6) assertTrue(box.keep(pending(n, tried = true)))
            val tried = step { box.flush(meter, meter, Tracer(), now = { T0 }, pause = {}) }
            budget("back online, 3 marks whose answers were lost", mapOf(Requests.STATUS.substringAfterLast('.') to 3, "self_check_in" to 3), tried)
            atOnce("back online, 3 marks whose answers were lost", 1)
        } finally {
            box.forget()
        }
    }

    /**
     * CB8: the start answer in one session (peak design: measured, not changed yet): the open, then My attendance, My
     * team and HR each read it again. Only a repeat within one screen's reading is cut (Cockpit's two halves, CB1).
     */
    @Test
    fun cb8_theStartAnswerInOneSession() {
        openFrame()
        var reads = meter.calls.count { it == "bootstrap" }
        val each = mutableMapOf<String, Int>()
        // Every call of each screen is waited for, so none of them comes only in the next step's exact budget.
        val screens = mapOf(
            "My attendance" to listOf("bootstrap", "my_attendance"),
            "My team" to listOf("bootstrap", "team", "my_records"),
            "HR" to listOf("bootstrap", "my_attendance", "get_leave_balance_map", "get_leave_applications", "get_holidays_for_employee"),
        )
        for ((screen, calls) in screens) {
            budget("open More", mapOf("pending" to 1)) { bar(Place.MORE) }
            step(calls.associateWith { 1 }) { row(screen) }
            val now = meter.calls.count { it == "bootstrap" }
            each[screen] = now - reads
            reads = now
        }
        println("b57 start answers in one session: open 1, then $each (and the sign-in's own at the unlock: AccountTest cb0)")
        budget("start answer reads, one session", mapOf("My attendance" to 1, "My team" to 1, "HR" to 1), each)
    }

    // ---- The two status questions that repeat while their screen is open (b57 addition, 8 Dec evening).

    private val numberServer = Transport { method, _, _ ->
        when (method) {
            com.example.erp.core.NumberCheck.START -> Reply.Answer(200, fields = mapOf("check" to "PNC-1", "state" to "waiting", "to" to "+919999999999", "code" to "7K3MP2QX", "text" to "erp 7K3M-p2qx", "expires_at" to "2026-12-05T06:10:00Z", "expires_in_s" to "300"))
            com.example.erp.core.NumberCheck.PENDING -> Reply.Answer(200, fields = mapOf("items" to "[]"))
            else -> Reply.Answer(200, fields = mapOf("state" to "waiting", "number_verified" to "false", "how" to null, "expires_at" to null, "tries_left" to "5", "in_person" to "false"))
        }
    }

    /**
     * CB9: Verify my number asks its status every 20 s +-20 % only while the screen is shown; nothing once it is left.
     *
     * The screen's loop reads the steady clock on each of its seconds and stands still while a question is out. The question
     * itself goes to a worker, so right after a second nobody can see here whether one is starting. A second therefore counts
     * only once the loop went round again; else a slow worker eats seconds, and the screen seems to ask too seldom.
     */
    @Test
    fun cb9_theNumberCheckAsksOnlyWhileShownAndSpread() {
        NumberCheckIds.clear()
        // Each status answer says another number of tries (2, 3, 4, 2, ...), so the last one is told from the one before it.
        val statusAnswers = AtomicInteger()
        fun tries(n: Int) = 2 + (n - 1) % 3
        val numberMeter = Meter({ method, args, id ->
            val reply = numberServer.call(method, args, id)
            if (method == com.example.erp.core.NumberCheck.START || method == com.example.erp.core.NumberCheck.PENDING) reply
            else (reply as Reply.Answer).copy(fields = reply.fields + ("tries_left" to "${tries(statusAnswers.incrementAndGet())}"))
        })
        var clockReads = 0
        fun asked() = numberMeter.calls.count { it == "number_check_status" }
        /** One more second of the screen's loop: the question of the second before, if any, was made and answered. */
        fun second() {
            val seen = clockReads
            compose.waitUntil(WAIT_MS) { compose.mainClock.advanceTimeBy(1_000); clockReads > seen }
        }
        /** Until one more question was made and answered: the next is at least 14 s away, so none is starting. */
        fun untilAsked() {
            val before = asked()
            repeat(60) { if (asked() == before) second() }
            second()
        }
        val server = ServerNumberCheck(numberMeter, numberMeter, Tracer()) { _, _ -> true }
        var onScreen by androidx.compose.runtime.mutableStateOf(true)
        try {
            shown = true
            compose.setContent { Owned { ErpTheme(Palettes.LIGHT) { if (onScreen) NumberCheckScreen(server, { _, done -> done(true, null) }, onLeave = {}, clock = { clockReads++; 1_000_000L }) } } }
            row("Verify my number")
            // The code is on the phone, and the start's own status answer and the waiting list are in.
            compose.waitUntil(WAIT_MS) {
                NumberCheckIds.live != null && compose.onAllNodesWithText("Getting a code.").fetchSemanticsNodes().isEmpty() &&
                    numberMeter.calls.contains("number_checks_pending") && numberMeter.onWay.get() == 0
            }
            untilAsked()
            val before = asked()
            repeat(120) { second() }
            val asked = asked() - before
            println("b57 number check: $asked status questions in 120 s")
            assertTrue("Call budget for the number check: $asked status questions in 120 s, 5 to 7 expected (every 16 to 24 s)", asked in 5..7)
            // In the background (CREATED): nothing is asked, and the loop that asks stands still (seen here at once, without a worker).
            untilAsked()
            // And the last answer is what the screen shows.
            assertEquals("the last status answer is on screen", 1, compose.onAllNodesWithText("${tries(statusAnswers.get())} tries left today").fetchSemanticsNodes().size)
            compose.runOnIdle { owner.registry.currentState = androidx.lifecycle.Lifecycle.State.CREATED }
            compose.waitForIdle()
            val hidden = numberMeter.calls.size to clockReads
            repeat(60) { compose.mainClock.advanceTimeBy(1_000); compose.waitForIdle() }
            assertEquals("Call budget for the number check: nothing asked while the app is not in front (calls, loop)", hidden, numberMeter.calls.size to clockReads)
            // In front again the loop goes on, so that it ends below is because the screen was left.
            compose.runOnIdle { owner.registry.currentState = androidx.lifecycle.Lifecycle.State.RESUMED }
            second()
            compose.runOnIdle { onScreen = false }
            compose.waitForIdle()
            val left = numberMeter.calls.size to clockReads
            compose.mainClock.advanceTimeBy(120_000)
            compose.waitForIdle()
            assertEquals("Call budget for the number check: nothing asked once the screen is left (calls, loop)", left, numberMeter.calls.size to clockReads)
        } finally {
            NumberCheckIds.clear()
        }
    }

    /** CB10: a sign-up's waiting screen asks every 20 s +-20 % only while it is shown; nothing once it is left. */
    @Test
    fun cb10_theSignUpAsksOnlyWhileShownAndSpread() {
        val checks = AtomicInteger()
        var onScreen by androidx.compose.runtime.mutableStateOf(true)
        val nothing = {}
        val actions = WelcomeActions(nothing, {}, nothing, {}, { checks.incrementAndGet() }, nothing, nothing, nothing, nothing, nothing, nothing, null, nothing, nothing, {}, {}, nothing, nothing, nothing)
        val record = com.example.erp.core.SignupRecord("SU-0000000001", "123456", com.example.erp.core.SignupState.PENDING_IDENTITY, java.time.Instant.now().plusSeconds(86_400))
        val facts = WelcomeFacts(account = "Person A", now = LocalDateTime.now(), pollMs = com.example.erp.core.Signup.POLL_MS)
        compose.setContent { Owned { ErpTheme(Palettes.LIGHT) { if (onScreen) WelcomeScreen(com.example.erp.core.Welcome.Asked(record, "Waiting."), facts, actions) } } }
        compose.waitForIdle()
        compose.mainClock.advanceTimeBy(120_000)
        compose.waitForIdle()
        println("b57 sign-up: ${checks.get()} status questions in 120 s")
        assertTrue("Call budget for the sign-up: ${checks.get()} questions in 120 s, 6 to 8 expected (one at once, then every 16 to 24 s)", checks.get() in 6..8)
        // In the background (CREATED): nothing is asked.
        compose.runOnIdle { owner.registry.currentState = androidx.lifecycle.Lifecycle.State.CREATED }
        compose.waitForIdle()
        val hidden = checks.get()
        compose.mainClock.advanceTimeBy(120_000)
        compose.waitForIdle()
        assertEquals("Call budget for the sign-up: nothing asked while the app is not in front", hidden, checks.get())
        // In front again it asks again, so that it ends below is because the screen was left.
        compose.runOnIdle { owner.registry.currentState = androidx.lifecycle.Lifecycle.State.RESUMED }
        compose.mainClock.advanceTimeBy(25_000)
        compose.waitForIdle()
        assertTrue("asked again in front", checks.get() > hidden)
        compose.runOnIdle { onScreen = false }
        compose.waitForIdle()
        val left = checks.get()
        compose.mainClock.advanceTimeBy(120_000)
        compose.waitForIdle()
        assertEquals("Call budget for the sign-up: nothing asked once the screen is left", left, checks.get())
    }

    // ---- b58: the lanes and the busy hold (core `Lanes`; the rules' own tests in LanesTest).

    private fun id() = "lane-" + java.util.UUID.randomUUID().toString().replace("-", "")

    /** A background read (lane 3), as Cockpit and the bar's numbers read; in a screen's read when [batch]. */
    private fun background(reader: Transport, method: String, batch: Boolean = false): KeptRead<Reply> = kotlinx.coroutines.runBlocking {
        OfflineReads.background { if (batch) OfflineReads.read({ true }) { reader.call(method, emptyMap(), id()) } else KeptRead(reader.call(method, emptyMap(), id()), null) }
    }

    /** LB1: busy, then free: during the hold a background read is not sent; Cockpit shows its kept copy with its line. */
    @Test
    fun lb1_busyThenFree() {
        var steady = 0L
        val slow = SlowDown { steady }
        val lanes = Lanes(slow) { steady }
        val reader = copies.around(meter, lanes)
        assertEquals(null, background(reader, Cockpit.CARDS, batch = true).asOf)
        slow.note(Cockpit.GET_RESULT, 429, "60", System.currentTimeMillis())
        lanes.tap() // else the answer just read is handed out again (L5)
        val before = meter.calls.size
        val held = background(reader, Cockpit.CARDS, batch = true)
        assertTrue("from the copy kept on the phone, with its time (the line 'Shown as of')", held.asOf != null && (held.value as Reply.Answer).status == 200)
        assertEquals("a held background read without a copy: Please try again later.", 429, (background(reader, Approvals.WAITING).value as Reply.Answer).status)
        assertEquals("nothing sent during the hold", before, meter.calls.size)
        steady += 60_000
        lanes.tap()
        assertEquals(null, background(reader, Cockpit.CARDS, batch = true).asOf)
        assertEquals(listOf("cockpit_cards"), meter.calls.drop(before))
    }

    /** LB2: busy during a send: the outbox (lane 1) sends as before; a background read waits. */
    @Test
    fun lb2_busyDuringASend() {
        OutboxStoreTest.newStore()
        val box = OutboxStore.of(app).apply { user = { ME }; phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) }; forget() }
        try {
            APP_HOLDS.note("lane.test_only", 503, "60", System.currentTimeMillis())
            assertTrue(box.keep(Pending(
                "req-0000000000000077", Attendance.CHECK_IN, mapOf("payload" to "{\"request_id\":\"req-0000000000000077\",\"offline\":true}"), "Check in at Site 7, without signal",
                com.example.erp.core.Outbox.ownDoc("SITE-7", LocalDate.of(2026, 12, 6)), "in|SITE-7|2026-12-06", ME, T0 + 7, com.example.erp.core.Outbox.ONE_DAY_MS, false, "eyJ1Ijoi.AQID",
            )))
            budget("a send during the busy hold", mapOf("self_check_in" to 1), step { box.flush(meter, meter, Tracer(), now = { T0 }, pause = {}) })
            assertTrue(box.waiting.isEmpty())
            budget("a background read during the busy hold", emptyMap(), step { background(copies.around(meter), Approvals.WAITING) })
        } finally {
            APP_LANES.clear()
            box.forget()
        }
    }

    /** LB3: sign-out during the hold: every wipe clears it (KeptCopies.wipe, called by each sign-out and ending). */
    @Test
    fun lb3_signOutDuringTheHoldClearsIt() {
        try {
            APP_HOLDS.note("lane.test_only", 429, "600", System.currentTimeMillis())
            val reader = copies.around(meter)
            assertEquals(429, (background(reader, Approvals.WAITING).value as Reply.Answer).status)
            KeptCopies.wipe(app)
            assertEquals(0L, APP_HOLDS.busyMs())
            assertEquals(200, (background(reader, Approvals.WAITING).value as Reply.Answer).status)
            assertEquals(listOf("waiting"), meter.calls.toList())
        } finally {
            APP_LANES.clear()
        }
    }

    /** LB5: the lock drops the background answers just read (b35: nothing opened stays in memory); the busy hold stays. */
    @Test
    fun lb5_theLockDropsTheAnswersJustReadButKeepsTheHold() {
        try {
            val reader = copies.around(meter)
            background(reader, Approvals.WAITING)
            background(reader, Approvals.WAITING)
            assertEquals("the repeat within seconds is not sent (L5)", 1, meter.calls.count { it == "waiting" })
            APP_HOLDS.note("lane.test_only", 429, "600", System.currentTimeMillis())
            Session.lock()
            Session.open(ByteArray(32) { 7 })
            assertTrue("the server's hold is not the person's: it stays", APP_HOLDS.busyMs() > 0)
            APP_HOLDS.clearBusy()
            background(reader, Approvals.WAITING)
            assertEquals("after the lock it is read anew", 2, meter.calls.count { it == "waiting" })
            // A read still on its way when the lock runs: its answer is not kept for after the lock (Opus, e28ce733).
            val gate = java.util.concurrent.CountDownLatch(1)
            meter.hold = "waiting" to gate
            APP_LANES.tap()
            val onWay = kotlin.concurrent.thread { background(reader, Approvals.WAITING) }
            compose.waitUntil(WAIT_MS) { meter.onWay.get() == 1 }
            Session.lock()
            gate.countDown()
            onWay.join(WAIT_MS)
            meter.hold = null
            Session.open(ByteArray(32) { 7 })
            background(reader, Approvals.WAITING)
            assertEquals("the answer that came after the lock is not handed out", 4, meter.calls.count { it == "waiting" })
        } finally {
            APP_LANES.clear()
        }
    }

    /** LB4: at most two background reads at once, and a tap is never held behind them. */
    @Test
    fun lb4_aTapIsNeverHeldBehindBackgroundReads() {
        val lanes = Lanes(SlowDown { System.nanoTime() / 1_000_000 })
        val reader = copies.around(meter, lanes)
        val gate = java.util.concurrent.CountDownLatch(1)
        meter.hold = "waiting" to gate
        val reads = List(3) { kotlin.concurrent.thread { background(reader, Approvals.WAITING) } }
        // Until nothing of the app's runs: the third read has had every chance to go out.
        until { meter.onWay.get() == 2 && calm() }
        assertEquals("the third background read waits for a place", 2, meter.onWay.get())
        val tap = kotlin.concurrent.thread { reader.call(Tasks.MINE, emptyMap(), id()) }
        tap.join(WAIT_MS)
        assertTrue("the tap answered while two background reads were on their way", !tap.isAlive && meter.calls.contains("mine"))
        assertEquals(3, meter.most.get())
        gate.countDown()
        reads.forEach { it.join(WAIT_MS) }
        assertEquals(3, meter.calls.count { it == "waiting" })
    }

    /** The screen's own lifecycle, so a test can send the app to the background (CREATED) without leaving the screen. */
    private class Owner : androidx.lifecycle.LifecycleOwner {
        val registry = androidx.lifecycle.LifecycleRegistry.createUnsafe(this).apply { currentState = androidx.lifecycle.Lifecycle.State.RESUMED }
        override val lifecycle: androidx.lifecycle.Lifecycle get() = registry
    }

    private val owner = Owner()

    @androidx.compose.runtime.Composable
    private fun Owned(content: @androidx.compose.runtime.Composable () -> Unit) =
        androidx.compose.runtime.CompositionLocalProvider(androidx.lifecycle.compose.LocalLifecycleOwner provides owner, content = content)

    private val matched = FaceVerdict(true, null, "Recognised. Accepted.", toPm = false, mark = com.example.erp.core.FaceMark(com.example.erp.core.FaceMark.MATCHED, attemptId = "attempt-000000000001"))
}

/** A made-up photo for the screens (no camera): never a picture. */
private const val STAND_IN = "data:image/jpeg;base64,AAAA"

private const val T0 = 1_800_000_000_000L
