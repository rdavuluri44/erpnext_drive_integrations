package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.AppSettings
import com.example.erp.core.Cockpit
import com.example.erp.core.Outbox
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import java.time.LocalDate
import java.util.concurrent.CopyOnWriteArrayList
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
 * Every screen with offline copies (b34; core OfflineCopies): read once with a connection, then without one it shows the
 * kept copy with "No connection. Shown as of ...", and every button that changes something says it needs a connection;
 * past the offline hours nothing kept is shown.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class OfflineCopiesScreensTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ME = "sup@example.com"
        const val AS_OF_LINE = "No connection. Shown as of"
    }

    @get:Rule
    val compose = createComposeRule()

    @Volatile
    private var connected = true

    @Volatile
    private var hidden = false

    /** What a task's page offers, as the server says it now (review fix 1: the copy's offer is never used live). */
    @Volatile
    private var can = """["start", "wait", "done"]"""

    private val taskReads = java.util.concurrent.atomic.AtomicInteger()

    /** Whose task TASK-2 is (b35 follow-up 5: only a step on one's own task is kept to send later). */
    @Volatile
    private var responsible = ME

    /** Review fix 4: a day waits for HR's confirmation, and whether this person may confirm it now. */
    @Volatile
    private var hrDay = false

    @Volatile
    private var canConfirm = true

    /** Re-check of 4e26dd2c: Worker Two's day still waits; HR's part answers; what was read of entries and HR. */
    @Volatile
    private var twoWaits = true

    @Volatile
    private var hrAnswers = true

    private val entryReads = java.util.concurrent.atomic.AtomicInteger()
    private val hrReads = java.util.concurrent.atomic.AtomicInteger()

    /** The server's day in its task answers, and the task's due day (review fix 2). */
    @Volatile
    private var serverDay = LocalDate.now()

    @Volatile
    private var due = LocalDate.now()

    /** b55: the server never answers (until the test ends), or answers every call as signed out. */
    @Volatile
    private var hang = false

    @Volatile
    private var signedOut = false

    private val never = java.util.concurrent.CountDownLatch(1)

    private val writes = CopyOnWriteArrayList<String>()
    private val today = LocalDate.now()
    private val shift = """[{"name": "DAY", "label": "Day", "start": "00:00", "end": "23:59", "attendance_date": "$today"}]"""

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = fields.toMap())

    private fun task(name: String, title: String) = """
        {"name": "$name", "title": "$title", "state": "Open", "due_date": "$due", "project": null, "department": "Civil",
         "responsible": "$responsible", "responsible_name": "Supervisor B", "assigned_by": "$ME", "assigned_by_name": "Supervisor B", "needs_proof": "", "needs_check": false,
         "completed_by": null, "completed_by_name": null, "checked_by": null, "checked_by_name": null, "revision": 3, "kind": "Request",
         "priority": "Medium", "waiting_reason": null, "completion_note": null, "description": null, "proof_file": null,
         "days_late": 0, "due_soon": true, "waits_for_check": false, "can": $can"""

    private val card = """{"name": "Leave applications waiting", "label": "Leave applications waiting", "type": "Document Type", "function": "Count",
        "currency": "", "money": false, "color": "", "show_percentage_stats": false, "call": "${Cockpit.GET_RESULT}",
        "args": {"doc": {"name": "Leave applications waiting", "document_type": "Leave Application", "function": "Count", "aggregate_function_based_on": null, "parent_document_type": null},
        "filters": [["Leave Application", "status", "=", "Open", false]]}}"""

    /** P141: a card whose figure is an amount. */
    private val moneyCard = """{"name": "Paid this month", "label": "Paid this month", "type": "Document Type", "function": "Sum",
        "currency": "INR", "money": true, "color": "", "show_percentage_stats": false, "call": "${Cockpit.GET_RESULT}",
        "args": {"doc": {"name": "Paid this month", "document_type": "Payment Entry", "function": "Sum", "aggregate_function_based_on": "base_paid_amount", "parent_document_type": null},
        "filters": [["Payment Entry", "docstatus", "=", 1, false]]}}"""

    /** One pretend server for every covered screen, by the call's last name; without a connection, nothing answers. */
    private val server = Transport { method, args, _ ->
        if (hang) never.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
        if (signedOut) return@Transport Reply.Answer(401)
        if (!connected) return@Transport Reply.NoConnection("no route")
        when (method.substringAfterLast('.')) {
            "bootstrap" -> ok(
                "user" to ME, "employee" to "EMP-A", "server_now" to "$today 10:00:00",
                "check_in_sites" to """[{"name": "S1", "label": "Pretend Site", "shifts": $shift, "shift_now": "DAY"}]""",
                "sites" to """[{"name": "S1", "label": "Pretend Site", "supervisor": true, "approver": false, "verifier": false, "shifts": $shift, "shift_now": "DAY", "assets": []}]""",
            )
            "my_attendance" -> ok("value" to """[{"name": "FAE-1", "site": "S1", "shift": "DAY", "attendance_date": "${today.minusDays(1)}", "state": "Approved", "check_in_time": "${today.minusDays(1)} 08:55:00", "check_out_time": "${today.minusDays(1)} 18:02:00"}]""")
            "my_records" -> ok("value" to "[]")
            "team" -> ok("workers" to """[{"employee": "W1", "employee_name": "Kept Worker", "state": "Not recorded", "can_capture": true}]""", "total" to "1", "missing" to "1", "attendance_date" to "$today")
            "mine" -> ok("ok" to "true", "level" to "supervisor", "today" to "$serverDay", "counts" to "{}",
                "groups" to """{"overdue": [], "today": [${task("TASK-2", "Order safety helmets")}}], "this_week": [], "later": [], "to_confirm": []}""", "given_by_me" to "[]")
            "board" -> ok("ok" to "true", "today" to "$serverDay", "tasks" to "[${task("TASK-2", "Order safety helmets")}}]", "scope" to """{"projects": [], "departments": []}""")
            "people" -> ok("ok" to "true", "people" to """[{"user": "$ME", "label": "Supervisor B", "department": "Civil"}]""")
            "task" -> taskReads.incrementAndGet().let { _ -> ok("ok" to "true", "task" to task("TASK-2", "Order safety helmets") + """, "trail_hidden": true, "trail": []}""") }
            "waiting" -> ok("items" to "[" + listOfNotNull(
                """{"mark": "${"2".repeat(32)}", "reason": "approval", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "FAE-2", "waiting_since": "2026-12-01 08:00:00", "deadline": null}""".takeIf { twoWaits },
                """{"mark": "${"9".repeat(32)}", "reason": "hr_confirm", "about": "attendance", "doctype": "Field Attendance Entry", "docname": "FAE-9", "waiting_since": "2026-12-01 08:00:00", "deadline": null}""".takeIf { hrDay },
            ).joinToString(", ") + "]", "count" to "1")
            "hr_confirmations" -> if (hrReads.incrementAndGet() > 0 && !hrAnswers) Reply.Answer(500) else ok("value" to """[{"name": "FAE-9", "employee": "E9", "employee_name": "PM Nine", "site": "S1", "state": "Submitted", "check_in_time": "2026-12-01 07:00:00",
                "outside_fence": 1, "checkout_only": false, "can_confirm": $canConfirm, "revision": 2}]""")
            "entry" -> if (entryReads.incrementAndGet() > 0 && args["name"] == "FAE-9") ok("name" to "FAE-9", "employee_name" to "PM Nine", "site" to "S1", "attendance_date" to "2026-12-01", "shift" to "DAY",
                "attendance_status" to "Present", "state" to "Submitted", "revision" to "2", "can_review" to "false", "can_verify" to "false", "check_in_time" to "2026-12-01 07:00:00", "outside_fence" to "1")
            else ok("name" to "FAE-2", "employee_name" to "Worker Two", "site" to "S1", "attendance_date" to "2026-12-01", "shift" to "DAY",
                "attendance_status" to "Present", "state" to "Submitted", "revision" to "3", "can_review" to "true", "can_verify" to "false", "check_in_time" to "2026-12-01 08:52:00")
            "my_sessions" -> ok("sessions" to """[{"id": "abcdefghijkl", "device": "qr", "started": "2026-12-05T06:10:00Z", "last_used": null}]""", "count" to "1")
            "get_leave_balance_map" -> ok("Casual Leave" to """{"allocated_leaves": 12.0, "balance_leaves": 4.5}""")
            "get_leave_applications" -> ok("value" to "[]")
            "get_holidays_for_employee" -> ok("value" to """[{"name": "h1", "holiday_date": "${today.plusDays(20)}", "description": "Kept Holiday"}]""")
            "get_list" -> ok("value" to """[{"name": "SS-1", "employee": "EMP-A", "docstatus": 1, "start_date": "2026-11-01", "end_date": "2026-11-30", "net_pay": 45000.5, "currency": "INR"}]""")
            // R8 (b114): Inbox's list reads team requests beside `waiting` (kept with it, b34).
            "team_requests" -> ok("value" to teamValue)
            "cockpit_cards" -> ok("cards" to "[$card, $moneyCard]", "skipped" to "[]")
            "get_result" -> ok("value" to if ("\"Sum\"" in args["doc"]!!) "1234567.89" else "7")
            else -> Reply.Answer(404)
        }
    }
    private val writer = Transport { method, _, _ -> writes += method; Reply.NoConnection("no route") }

    /** R8: `team_requests`' rows. */
    @Volatile
    private var teamValue = "[]"

    private val app: android.content.Context get() = RuntimeEnvironment.getApplication()
    private val copies by lazy { KeptCopies(app, { ME }, { 1 }, { true }, { hidden }, { System.currentTimeMillis() - 3_600_000L }) }
    private val reader by lazy { copies.around(server) }

    private var round by androidx.compose.runtime.mutableStateOf(0)

    @Before
    fun open() {
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
        OfflineReads.hiddenRule = { hidden }
        forgetServerTasks()
        InboxIds.clear()
    }

    @After
    fun close() {
        never.countDown()
        OfflineReads.limitMs = OfflineReads.LIMIT_MS
        Session.lock()
        Safe.wipe(app)
        OfflineReads.hiddenRule = { false }
        APP_LANES.clear()
    }

    private fun show(screen: @androidx.compose.runtime.Composable () -> Unit) = compose.setContent { ErpTheme(Palettes.LIGHT) { key(round) { screen() } } }

    /** The same screen again, as when the person comes back to it: read anew. */
    private fun again() {
        compose.runOnIdle { round++ }
        compose.waitForIdle()
    }

    private fun offline() {
        connected = false
        // b58 (core `Lanes` L5): Cockpit's background reads are not sent again within seconds; the connection lost is
        // what this test reads anew.
        APP_LANES.tap()
        again()
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    }

    /** Past the offline hours: nothing kept, only the screen's own no-connection words ([says]). */
    private fun pastTheHours(kept: String, says: String) {
        hidden = true
        again()
        shown(says)
        absent(AS_OF_LINE)
        absent(kept)
    }

    @Test
    fun tasksAndATaskPageAlreadyOpened() {
        val tasks = ServerTasks(reader, writer, Tracer())
        show { ServerTasksScreen(tasks, ME, { _, done -> done(true, null) }, AppSettings.DEFAULTS) {} }
        tap("Order safety helmets")
        shown("Start")
        offline()
        shown(AS_OF_LINE)
        shown("Changing a task needs a connection.")
        absent("New task")
        tap("Order safety helmets")
        shown("Needs a connection. Nothing can be changed now.")
        absent("Start with your fingerprint")
        pastTheHours("Order safety helmets", "No connection. Nothing could be read.")
        assertTrue(writes.isEmpty())
    }

    /** b35 follow-up 5: the screen's own-task decision reaches the outbox: a step on one's own task is kept. */
    @Test
    fun aStepWithoutAnAnswerOnOnesOwnTaskIsKept() = stepKept(ME, 1, Outbox.KEPT)

    /** b35 follow-up 5: a step on another person's task is never kept to send later. */
    @Test
    fun aStepWithoutAnAnswerOnAnotherPersonsTaskIsNotKept() = stepKept("other@example.com", 0, "No connection, so it was not sent.")

    /** [says]: the screen's result, waited for before counting (the keep runs off the main thread). */
    private fun stepKept(whose: String, expected: Int, says: String) {
        OutboxStoreTest.newStore()
        val box = OutboxStore.of(app).apply { forget(); user = { ME }; phoneClock = { com.example.erp.core.ClockMark(1_000_000, 50_000, 3) }; keepClock(0) }
        try {
            responsible = whose
            val tasks = ServerTasks(reader, writer, Tracer(), box, lateDays = { 7 })
            show { ServerTasksScreen(tasks, ME, { _, done -> done(true, null) }, AppSettings.DEFAULTS) {} }
            tap("Order safety helmets")
            tap("Start")
            // The step's own page, then its button: plain on one's own task (small steps unsigned by default), with the
            // fingerprint on another person's (A7).
            val startButton = (hasText("Start") or hasText("Start with your fingerprint")) and hasClickAction()
            compose.waitUntil(WAIT_MS) { writes.isNotEmpty() || compose.onAllNodes(startButton).fetchSemanticsNodes().isNotEmpty() }
            if (writes.isEmpty()) compose.onNode(startButton).performClick()
            shown(says)
            assertEquals(expected, box.waiting.size)
        } finally {
            box.forget()
        }
    }

    /** Review fix 1: a task's page opened from the copy is read again before any button works once the list is live. */
    @Test
    fun aTaskPageFromTheCopyIsReadAgainWhenTheConnectionReturns() {
        val tasks = ServerTasks(reader, writer, Tracer())
        show { ServerTasksScreen(tasks, ME, { _, done -> done(true, null) }, AppSettings.DEFAULTS) {} }
        tap("Order safety helmets")
        shown("Start")
        offline()
        tap("Order safety helmets")
        shown("Needs a connection. Nothing can be changed now.")
        val before = taskReads.get()
        // Back online, and the task can no longer be started: only the live page may say what is offered.
        can = "[]"
        connected = true
        tap("Try again")
        compose.waitUntil(WAIT_MS) { taskReads.get() > before }
        compose.waitForIdle()
        absent(AS_OF_LINE)
        absent("Needs a connection. Nothing can be changed now.")
        assertEquals(0, compose.onAllNodes(hasText("Start") and hasClickAction()).fetchSemanticsNodes().size)
        assertTrue(writes.isEmpty())
    }

    /**
     * b120 (Opus review): a live read whose book equals the kept copy still turns the bar's number live; the book
     * compares equal, so only the copy's time going away can say it. The bar's two states as AppFrame keeps them.
     */
    @Test
    fun aLiveReadEqualToTheKeptCopyTurnsTheBarLive() {
        val tasks = ServerTasks(reader, writer, Tracer())
        var count: Int? = null
        var asLastRead = false
        show {
            ServerTasksScreen(tasks, ME, { _, done -> done(true, null) }, AppSettings.DEFAULTS,
                onCountLost = { last -> if (!last) { count = null; asLastRead = false } else if (count != null) asLastRead = true },
            ) { count = it; asLastRead = false }
        }
        shown("Order safety helmets")
        compose.waitUntil(WAIT_MS) { count == 1 }
        offline()
        shown(AS_OF_LINE)
        compose.waitUntil(WAIT_MS) { asLastRead }
        // Back online, and the server's answer is the very book that was kept.
        connected = true
        tap("Try again")
        compose.waitUntil(WAIT_MS) { !asLastRead }
        absent(AS_OF_LINE)
        assertEquals(1, count)
    }

    /** Review fix 2: a copy kept late on day 1 and shown on day 2 never moves the phone's day back: day 1's task is late. */
    @Test
    fun aCopyFromYesterdayNeverSetsTheDay() {
        serverDay = today.minusDays(1)
        due = today.minusDays(1)
        val tasks = ServerTasks(reader, writer, Tracer())
        show { ServerTasksScreen(tasks, ME, { _, done -> done(true, null) }, AppSettings.DEFAULTS) {} }
        shown("Order safety helmets")
        offline()
        shown(AS_OF_LINE)
        shown("1 day late")
        absent("Due today")
    }

    @Test
    fun inboxAndAnItemPageAlreadyOpened() {
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        tap("Attendance to approve")
        shown("Worker Two")
        shown("I have looked at everything above")
        offline()
        shown(AS_OF_LINE)
        tap("Attendance to approve")
        shown("Worker Two")
        shown(NEEDS_CONNECTION_DECIDE)
        absent("I have looked at everything above")
        pastTheHours("Attendance to approve", "No connection, or no answer came. Nothing could be read.")
        assertTrue(writes.isEmpty())
    }

    /**
     * b120 (Samsung, 15 Dec): without a connection Inbox adds no line about what the computer sent (the top line says
     * it already), and the bar keeps the last number read (drawn "as last read" by the frame).
     */
    @Test
    fun b120_offlineInboxKeepsTheBarsNumberAndAddsNoComputerLine() {
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        var count: Int? = null
        var reading: Reading<List<WaitingItem>>? = null
        val order = ReadOrder<List<WaitingItem>>(offline = { reading = Reading(true, null) }) { list -> reading = Reading(true, list); count = list?.size }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }, count = order) }
        shown("Attendance to approve")
        compose.waitUntil(WAIT_MS) { count == 1 }
        offline()
        shown(AS_OF_LINE)
        shown("Attendance to approve")
        // The copy's reading has answered the frame: done, nothing live, the number kept.
        compose.waitUntil(WAIT_MS) { reading?.done == true && reading?.value == null }
        compose.waitForIdle()
        absent("sent from your computer could not be read")
        assertEquals(1, count)
    }

    /** Review fix 4: a former HR Head with HR's day in the kept list is offered no HR decision until the live list says so. */
    @Test
    fun aRowFromTheCopyDecidesNothingUntilTheLiveListSaysSo() {
        hrDay = true
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        tap("Check-in to confirm")
        shown("PM Nine")
        offline()
        shown(AS_OF_LINE)
        tap("Check-in to confirm")
        shown("PM Nine")
        shown(NEEDS_CONNECTION_DECIDE)
        // Back online, and no longer the one who confirms: the live list says so, and the page offers nothing.
        canConfirm = false
        connected = true
        tap("Try again")
        shown(com.example.erp.core.Approvals.NOTHING_FOR_YOU)
        absent(NEEDS_CONNECTION_DECIDE)
        absent("with your fingerprint")
        absent("I have looked at everything above")
        assertTrue(writes.isEmpty())
    }

    /** R8 (b114 follow-up): a team request from the kept copy is shown read-only: no Approve or Reject. */
    @Test
    fun aTeamRequestFromTheCopyOffersNoDecision() {
        teamValue = """[{"name": "FTR-1", "site": "S1", "employee": "EMP-12", "employee_name": "Worker Twelve", "kind": "Setup", "machine_required": 0,
            "state": "Pending", "requested_at": "2026-12-01 07:00:00", "version": 3, "can_decide": true}]"""
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        offline()
        shown(AS_OF_LINE)
        tap(com.example.erp.core.TeamDecisions.HEADING)
        shown("Worker Twelve")
        shown(NEEDS_CONNECTION_DECIDE)
        absent("with your fingerprint")
        absent("I have looked at everything above")
        assertTrue(writes.isEmpty())
    }

    /** OC5: the offline hours pass while a team request from the kept copy is open: the worker goes, also when it is read again. */
    @Test
    fun aTeamRequestIsHiddenPastTheHours() {
        teamValue = """[{"name": "FTR-1", "site": "S1", "employee": "EMP-12", "employee_name": "Worker Twelve", "kind": "Setup", "machine_required": 0,
            "state": "Pending", "requested_at": "2026-12-01 07:00:00", "version": 3, "can_decide": true}]"""
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        waitFor(com.example.erp.core.TeamDecisions.HEADING)
        offline()
        shown(AS_OF_LINE)
        tap(com.example.erp.core.TeamDecisions.HEADING)
        shown("Worker Twelve")
        shown("No team yet.")
        shown(AS_OF_LINE)
        hidden = true
        compose.mainClock.advanceTimeBy(31_000)
        shown(com.example.erp.core.OfflineCopies.HIDDEN)
        absent("Worker Twelve")
        absent("No team yet.")
        absent(AS_OF_LINE)
        // Read again past the hours, still without a connection: the kept copy is not handed back.
        tap("Try again")
        shown(com.example.erp.core.TeamDecisions.NOT_READ)
        absent("Worker Twelve")
        absent("No team yet.")
        absent(AS_OF_LINE)
        assertTrue(writes.isEmpty())
    }

    /** Re-check of 4e26dd2c: a row from the kept list decides nothing, also when its entry and sites are read live. */
    @Test
    fun aRowFromTheCopyAloneBlocksTheDecision() {
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        shown("Attendance to approve")
        offline()
        shown(AS_OF_LINE)
        // The connection is back, but the list on screen is still the copy: the page's own reads are live.
        connected = true
        val before = entryReads.get()
        tap("Attendance to approve")
        shown("Worker Two")
        assertTrue(entryReads.get() > before)
        shown(NEEDS_CONNECTION_DECIDE)
        absent("I have looked at everything above")
        assertTrue(writes.isEmpty())
    }

    /** Re-check of 4e26dd2c: a live list without HR's part never closes a row opened from the copy as "already decided". */
    @Test
    fun aListWithoutHrsPartKeepsTheRowFromTheCopyOpenAndBlocked() {
        hrDay = true
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        tap("Attendance to approve")
        shown("Worker Two")
        offline()
        tap("Attendance to approve")
        shown(NEEDS_CONNECTION_DECIDE)
        twoWaits = false
        hrAnswers = false
        connected = true
        val before = hrReads.get()
        compose.waitForIdle()
        tap("Try again")
        // Waits for the end state itself (the live list read, without HR's part), not for a count and a pause.
        // The connection is there: the row's line says what could not be read, never "No connection".
        shown("Check-ins waiting for HR could not be read. Shown as of")
        assertTrue(hrReads.get() > before)
        absent("already decided")
        shown("Worker Two")
        absent(AS_OF_LINE)
        shown(HR_NOT_READ_DECIDE)
        absent(NEEDS_CONNECTION_DECIDE)
        assertTrue(writes.isEmpty())
    }

    @Test
    fun myAttendanceThisMonth() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerAttendanceScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, AppSettings.DEFAULTS) }
        // The site is named twice (the page's top line and its panel): there, not once.
        waitFor("Pretend Site")
        offline()
        shown(AS_OF_LINE)
        waitFor("Pretend Site")
        // b35: without signal the own check-in is kept on this phone and sent later (`check_in_offline_allowed`).
        shown(NO_CONNECTION_KEPT)
        pastTheHours("Pretend Site", "Your check-in sites could not be loaded.")
    }

    @Test
    fun myTeamLists() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerTeamScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, faces = null) }
        shown("Kept Worker")
        offline()
        shown(AS_OF_LINE)
        shown("Kept Worker")
        shown(NO_CONNECTION_NOW)
        pastTheHours("Kept Worker", NO_CONNECTION_NOW)
    }

    @Test
    fun hrBalancesRequestsAndHolidaysButNeverPayslips() {
        val hr = ServerHr(reader)
        show { ServerHrScreen(hr, onLeave = {}, settings = AppSettings.DEFAULTS) }
        shown("Casual Leave")
        tap("Payslips")
        shown("Net pay hidden")
        offline()
        shown(AS_OF_LINE)
        shown("Casual Leave")
        shown("Kept Holiday")
        // Payslips stay live only: without a connection nothing of them is shown.
        tap("Payslips")
        shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
        absent("45,000.50")
        again()
        pastTheHours("Casual Leave", com.example.erp.core.Why.NO_CONNECTION.sentence)
    }

    @Test
    fun sessionsList() {
        val sessions = ServerSessions(reader, writer, Tracer())
        show { SessionsScreen(sessions, { _, done -> done(true, null) }, admin = true, onLeave = {}) }
        shown("A computer signed in by this phone's QR code")
        shown("End other sessions with your fingerprint")
        offline()
        shown(AS_OF_LINE)
        shown("A computer signed in by this phone's QR code")
        shown(NEEDS_CONNECTION_END)
        shown(NEEDS_CONNECTION_SEND)
        absent("End other sessions with your fingerprint")
        absent("Allow the tablet with your fingerprint")
        pastTheHours("A computer signed in by this phone's QR code", com.example.erp.core.Why.NO_CONNECTION.sentence)
        assertTrue(writes.isEmpty())
    }

    @Test
    fun cockpitCards() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        val figures = ServerCockpit(reader)
        show { ServerCockpitScreen(attendance, onOpen = {}, open = emptySet(), figures = figures) }
        shown("Leave applications waiting")
        shown("\u20b912,34,567.89")
        offline()
        shown(AS_OF_LINE)
        shown("Offline")
        shown("Leave applications waiting")
        // P141 (OC13): the count is shown from its copy; the amount is not kept, and its row says so.
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasContentDescription("7. Leave applications waiting. Opens its list.")).fetchSemanticsNodes().size == 1 }
        shown("Paid this month. ${com.example.erp.core.Why.NO_CONNECTION.sentence}")
        absent("\u20b9")
        absent("Nothing is waiting")
        pastTheHours("Leave applications waiting", com.example.erp.core.Why.NO_CONNECTION.sentence)
    }

    /** b55 (Samsung, 8 Dec): the answer never comes: My attendance ends in bounded time with why, never "Reading" for ever. */
    @Test
    fun myAttendanceEndsWhenTheAnswerNeverComes() {
        hang = true
        OfflineReads.limitMs = 1_000
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerAttendanceScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, AppSettings.DEFAULTS) }
        shown("Reading your attendance.")
        shown("Your check-in sites could not be loaded.")
        absent("Reading your attendance.")
        // b55 follow-up (OC12): why, in words that fit a phone with signal.
        shown(com.example.erp.core.OfflineCopies.LATE)
        absent(AS_OF_LINE)
    }

    /** b55 follow-up (OC12): a late read with a kept copy: "No answer in time. Shown as of ...". */
    @Test
    fun myAttendanceLateWithAKeptCopySaysNoAnswerInTimeWithItsTime() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerAttendanceScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, AppSettings.DEFAULTS) }
        waitFor("Pretend Site")
        hang = true
        OfflineReads.limitMs = 1_000
        again()
        shown("No answer in time. Shown as of")
        absent(AS_OF_LINE)
        waitFor("Pretend Site")
    }

    @Test
    fun myAttendanceNotSignedInSaysWhy() {
        signedOut = true
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerAttendanceScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, AppSettings.DEFAULTS) }
        shown("Your check-in sites could not be loaded.")
        absent("Reading your attendance.")
    }

    @Test
    fun aRealNoConnectionStillSaysNoConnection() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerAttendanceScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, AppSettings.DEFAULTS) }
        waitFor("Pretend Site")
        offline()
        shown(AS_OF_LINE)
        absent(com.example.erp.core.OfflineCopies.LATE)
    }

    /** b109: My attendance's key as the real screen wires it: held only while `SignupStore` says enrolled, read at each tap. */
    @Test
    fun b109_theCheckInKeyIsHeldOnlyWhileTheSignUpSaysEnrolled() {
        val store = SignupStore(app)
        store.forget()
        var wired: CheckInKey? = null
        val attendance = ServerAttendance(reader, writer, Tracer())
        try {
            show { wired = rememberCheckInKey(attendance, null) }
            compose.waitForIdle()
            val key = wired!!
            org.junit.Assert.assertFalse("no key here", key.held())
            store.making("a@example.com", ByteArray(32) { 1 })
            org.junit.Assert.assertFalse("made, not taken by the service", key.held())
            store.taken()
            assertTrue("enrolled", key.held())
            store.forgetKey()
            org.junit.Assert.assertFalse("given up", key.held())
        } finally {
            store.forget()
        }
    }

    @Test
    fun myAttendanceNormal() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerAttendanceScreen(attendance, { _, done -> done(true, null) }, onLeave = {}, AppSettings.DEFAULTS) }
        waitFor("Pretend Site")
        absent("Reading your attendance.")
        absent("Your check-in sites could not be loaded.")
    }

    /** b55: Cockpit's own read never answers: it ends in bounded time as offline, with the figures saying why. */
    @Test
    fun cockpitEndsWhenTheAnswerNeverComes() {
        hang = true
        OfflineReads.limitMs = 1_000
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerCockpitScreen(attendance, onOpen = {}, open = emptySet(), figures = ServerCockpit(reader)) }
        shown("Reading your day.")
        shown("Offline")
        shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
        shown(com.example.erp.core.OfflineCopies.LATE)
    }

    @Test
    fun cockpitNotSignedInSaysWhy() {
        signedOut = true
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerCockpitScreen(attendance, onOpen = {}, open = emptySet(), figures = ServerCockpit(reader)) }
        shown("Offline")
    }

    @Test
    fun cockpitNormal() {
        val attendance = ServerAttendance(reader, writer, Tracer())
        show { ServerCockpitScreen(attendance, onOpen = {}, open = emptySet(), figures = ServerCockpit(reader)) }
        shown("Leave applications waiting")
        shown("Online")
        absent("Reading your day.")
    }

    /** OC5: the offline hours pass while a kept copy is on screen: it goes, and only why is said. */
    @Test
    fun aCopyOnScreenIsHiddenWhenTheHoursPass() {
        val sessions = ServerSessions(reader, writer, Tracer())
        show { SessionsScreen(sessions, { _, done -> done(true, null) }, admin = false, onLeave = {}) }
        shown("A computer signed in by this phone's QR code")
        offline()
        shown(AS_OF_LINE)
        hidden = true
        compose.mainClock.advanceTimeBy(31_000)
        shown(com.example.erp.core.OfflineCopies.HIDDEN)
        absent("A computer signed in by this phone's QR code")
        absent(AS_OF_LINE)
    }

    @Test
    fun withoutAKeptCopyTheScreenSaysNoConnectionAsBefore() {
        connected = false
        val sessions = ServerSessions(reader, writer, Tracer())
        show { SessionsScreen(sessions, { _, done -> done(true, null) }, admin = false, onLeave = {}) }
        shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
        absent(AS_OF_LINE)
    }

    /** b132 (recheck of 9a0758ac): an empty Inbox shown from the kept copy names the copy's time, never "right now". */
    @Test
    fun anEmptyKeptInboxNamesTheCopysTime() {
        twoWaits = false
        val inbox = ServerInbox(reader, writer, Tracer()) { null }
        show { ServerInboxScreen(inbox, { _, done -> done(true, null) }) }
        shown("Nothing is waiting for you.")
        offline()
        shown(AS_OF_LINE)
        shown("Nothing was waiting as of")
        absent("right now")
        absent("Nothing is waiting for you.")
    }
}
