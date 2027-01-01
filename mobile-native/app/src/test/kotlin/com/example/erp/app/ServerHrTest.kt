package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollToIndexAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollToNode
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Format
import com.example.erp.core.HrRead
import com.example.erp.core.LeaveSend
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.LocalDate
import java.util.concurrent.CancellationException
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The real HR (read only, Release 1) against a pretend server whose answers have the shape HttpTransport gives them:
 * every view in every look, damaged answers unreadable, pay hidden until "Show", bank details masked, refusals and no
 * connection; asking for leave and cancelling one's own request (R1), older requests (R5), and no web pointer (R2, R3).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerHrTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val T0 = 1_800_000_000_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private val today = LocalDate.of(2026, 12, 2)
    private val calls = CopyOnWriteArrayList<String>()

    /** What the pretend server answers, by method; anything not set answers as a healthy server would. */
    private val replies = ConcurrentHashMap<String, Reply>()

    private fun ok(vararg fields: Pair<String, String?>) = Reply.Answer(200, fields = fields.toMap())

    private val LEAVE_CONTRACT = "b0a2a89e096e"

    /** A server before P237: a known older contract. */
    private fun olderServer() {
        replies[ServerAttendance.BOOTSTRAP] = ok("employee" to "EMP-A", "user" to "a@example.com", "contract" to "2fcbbe845df8")
    }

    private val healthy: Map<String, Reply> = mapOf(
        ServerAttendance.BOOTSTRAP to ok("employee" to "EMP-A", "user" to "a@example.com", "contract" to LEAVE_CONTRACT),
        // The owner's `my_leave` (P237), the same requests as Frappe HR's list below, with `modified`.
        LeaveSend.MINE to ok(
            "requests" to """[{"name": "LA-1", "employee": "EMP-A", "leave_type": "Casual Leave", "from_date": "2026-12-10", "to_date": "2026-12-11",
                "status": "Open", "docstatus": 0, "total_leave_days": 2.0, "half_day": 0, "half_day_date": null, "description": "Family", "modified": "2026-12-01 10:00:00"},
                {"name": "LA-0", "employee": "EMP-A", "leave_type": "Sick Leave", "from_date": "2026-11-03", "to_date": "2026-11-03",
                "status": "Approved", "docstatus": 1, "total_leave_days": 0.5, "half_day": 1, "half_day_date": "2026-11-03", "description": null}]""",
            "start" to "0", "limit" to "50", "more" to "false",
        ),
        HrRead.BALANCES to ok("Casual Leave" to """{"allocated_leaves": 12.0, "balance_leaves": 4.5}""", "Sick Leave" to """{"allocated_leaves": 6.0, "balance_leaves": 6.0}"""),
        HrRead.REQUESTS to ok(
            "value" to """[{"name": "LA-1", "employee": "EMP-A", "leave_type": "Casual Leave", "from_date": "2026-12-10", "to_date": "2026-12-11",
                "status": "Open", "docstatus": 0, "total_leave_days": 2.0, "half_day": 0, "half_day_date": null, "description": "Family"},
                {"name": "LA-0", "employee": "EMP-A", "leave_type": "Sick Leave", "from_date": "2026-11-03", "to_date": "2026-11-03",
                "status": "Approved", "docstatus": 1, "total_leave_days": 0.5, "half_day": 1, "half_day_date": "2026-11-03", "description": null}]""",
        ),
        ServerAttendance.MY_ATTENDANCE to ok(
            "value" to """[{"name": "FAE-2", "site": "Site A", "shift": "Day", "attendance_date": "2026-12-02", "state": "Submitted", "check_in_time": "2026-12-02 09:01:00", "check_out_time": null},
                {"name": "FAE-1", "site": "Site A", "shift": "Day", "attendance_date": "2026-11-28", "state": "Approved", "check_in_time": "2026-11-28 08:55:00", "check_out_time": "2026-11-28 18:02:00"}]""",
        ),
        HrRead.HOLIDAYS to ok("value" to """[{"name": "h1", "holiday_date": "2026-12-25", "description": "Christmas"}, {"name": "h0", "holiday_date": "2026-10-02", "description": "Past"}]"""),
        HrRead.LIST to ok("value" to """[{"name": "SS-1", "employee": "EMP-A", "docstatus": 1, "start_date": "2026-11-01", "end_date": "2026-11-30", "net_pay": 45000.5, "currency": "INR"}]"""),
        HrRead.PAY to ok(
            "employees" to """[{"employee": "EMP-A", "employee_name": "A. Example", "salary_currency": "INR", "ctc": 600000.0, "salary_mode": "Bank",
                "bank_name": "Example Bank", "bank_ac_no": "001234567890", "iban": null}]""",
        ),
    )

    /** Every call with its arguments, in order. */
    private val sent = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    /**
     * B1 (second review): like Frappe's get_list, the pretend server answers only the fields asked for, so a field the
     * reader needs but the call does not ask for makes the page fail here, as it would on the real server.
     */
    private fun onlyAsked(reply: Reply, fields: String?): Reply {
        if (reply !is Reply.Answer || reply.status != 200) return reply
        val asked = org.json.JSONArray(fields ?: "[]").let { list -> (0 until list.length()).map { list.getString(it) }.toSet() }
        val rows = org.json.JSONArray(reply.fields["value"] ?: return reply)
        val kept = org.json.JSONArray()
        for (i in 0 until rows.length()) {
            val row = rows.getJSONObject(i)
            kept.put(org.json.JSONObject().also { out -> row.keys().forEach { key -> if (key in asked) out.put(key, row.get(key)) } })
        }
        return reply.copy(fields = reply.fields + ("value" to kept.toString()))
    }

    /** b80: set, the list's read waits until the test lets it go. */
    @Volatile
    private var hang: java.util.concurrent.CountDownLatch? = null
    /** The safe's leave draft (ServerHr.DRAFT), as the phone keeps it. */
    @Volatile
    private var stored: String? = null

    private val server = ServerHr(
        Transport { method, args, _ ->
            calls += method
            sent += method to args
            if (method == HrRead.PAY) hang?.await(20, java.util.concurrent.TimeUnit.SECONDS)
            val reply = replies[method] ?: healthy[method] ?: Reply.Answer(404)
            if (method == HrRead.LIST) onlyAsked(reply, args["fields"]) else reply
        },
        loadDraft = { stored },
        saveDraft = { text -> (text == null || !signingOut).also { if (it) stored = text } },
    )

    /** A sign-out was confirmed: no write is taken ([Account.whileIn]). */
    private var signingOut = false
    private var view: android.view.View? = null
    private var settingsNow by mutableStateOf(AppSettings.DEFAULTS)

    /** A new value: the screen starts anew, nothing kept in memory (an app started again). */
    private var generation by mutableIntStateOf(0)
    private var left = 0

    private fun show(palette: Palette = Palettes.LIGHT, settings: AppSettings = AppSettings.DEFAULTS) {
        settingsNow = settings
        compose.setContent { ErpTheme(palette) { view = LocalView.current; androidx.compose.runtime.key(generation) { ServerHrScreen(server, onLeave = { left++ }, settings = settingsNow, today = today) } } }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    }
    /**
     * P314: a month chip. The row scrolls sideways and makes only the chips in view; the chip is brought into the row,
     * then chosen through its own click action (the row may sit above or below the part of the page in view).
     */
    private fun month(label: String) {
        val chip = hasText(label) and hasClickAction()
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasScrollToIndexAction()).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(hasScrollToIndexAction()).performScrollToNode(chip)
        compose.onNode(chip).performSemanticsAction(SemanticsActions.OnClick)
    }
    /** P314: scrolls the month chips to their very end: the last chip is [oldest], and nothing [older] is offered. */
    private fun oldestMonth(oldest: String, older: String) {
        compose.onNode(hasScrollToIndexAction()).performSemanticsAction(SemanticsActions.ScrollBy) { it(100_000f, 0f) }
        compose.waitForIdle()
        compose.onNode(hasText(oldest) and hasClickAction()).assertExists()
        assertEquals(0, compose.onAllNodes(hasText(older) and hasClickAction()).fetchSemanticsNodes().size)
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun back() = reach(compose.onNodeWithContentDescription("Back")).performClick()

    private fun checkLayout(where: String) {
        val root = compose.onRoot().fetchSemanticsNode()
        val min = with(root.layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    private fun walk(palette: Palette) {
        show(palette)
        val name = palette.name
        shown("4.5 days left of 12 days.")
        shown("Casual Leave, 2 days")
        shown("Sick Leave, 0.5 days")
        shown("December 2026")
        shown("Waiting for approval: 1")
        shown("Christmas")
        absent("Past")
        checkLayout("$name / HR home")
        month("Nov")
        shown("November 2026")
        shown("Approved: 1")
        shown("In 08:55, out 18:02.")
        // P314: month chips; only the months that exist are offered.
        oldestMonth("Nov", "Oct")
        month("Dec")
        shown("December 2026")

        tap("Payslips")
        shown("Net pay hidden")
        checkLayout("$name / payslips")
        back()
        shown("4.5 days left of 12 days.")

        tap("Pay and bank details")
        shown("•••• 7890")
        checkLayout("$name / pay")
        back()
        shown("4.5 days left of 12 days.")
        // B32 off (the default): nothing is offered to send, and no other way is pointed to (R2).
        absent("Ask for leave")
        absent("web")
    }

    @Test fun everyViewLight() = walk(Palettes.LIGHT)

    @Test fun everyViewDark() = walk(Palettes.DARK)

    @Test fun everyViewOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun everyViewAtDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyViewOnATablet() = walk(Palettes.DARK)

    @Test
    fun payIsHiddenUntilShowAndReadAgainAfterLeaving() {
        show()
        tap("Payslips")
        shown("Net pay hidden")
        absent("45,000")
        tap("Show")
        shown("Net pay ₹45,000.50")
        back()
        tap("Payslips")
        // Left and opened again: hidden again, and read from the server again (nothing was kept).
        shown("Net pay hidden")
        absent("45,000")
        assertEquals(2, calls.count { it == HrRead.LIST })
    }

    /** S1: the window is secure while real pay is on screen, in a test build too, and only then. */
    private fun secure(): Boolean = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    @Test
    fun payPagesKeepTheScreenOffScreenshotsAndRecents() {
        show()
        shown("4.5 days left of 12 days.")
        assertEquals(false, secure())
        tap("Payslips")
        shown("Net pay hidden")
        assertEquals(true, secure())
        back()
        shown("4.5 days left of 12 days.")
        assertEquals(false, secure())
        tap("Pay and bank details")
        shown("•••• 7890")
        assertEquals(true, secure())
        back()
        shown("4.5 days left of 12 days.")
        assertEquals(false, secure())
    }

    /** P388 (the owner's review of #562): a report the app takes by itself has no picture of the two pay pages; HR's others may be in one. */
    @Test
    fun p388_thePayPagesAreInNoPictureTakenByItself() {
        show()
        for ((page, words) in listOf("Payslips" to "Net pay hidden", "Pay and bank details" to "•••• 7890")) {
            shown("4.5 days left of 12 days.")
            assertEquals(0, PhoneReports.payShown.get())
            tap(page)
            shown(words)
            assertEquals(page, 1, PhoneReports.payShown.get())
            back()
        }
        shown("4.5 days left of 12 days.")
        assertEquals(0, PhoneReports.payShown.get())
    }

    @Test
    fun aWindowSecureBeforeStaysSecureAfterThePayPages() {
        show()
        shown("4.5 days left of 12 days.")
        // A real build makes the whole window secure at start: leaving a pay page must not clear it (second review S1).
        compose.runOnUiThread { (view!!.context as android.app.Activity).window.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE) }
        tap("Payslips")
        shown("Net pay hidden")
        assertEquals(true, secure())
        back()
        shown("4.5 days left of 12 days.")
        assertEquals(true, secure())
        tap("Pay and bank details")
        shown("•••• 7890")
        back()
        shown("4.5 days left of 12 days.")
        assertEquals(true, secure())
    }

    @Test
    fun theSlipsCallAsksForEveryFieldItReads() {
        show()
        tap("Payslips")
        // The pretend server leaves out what was not asked for: the slip still reads, so every field was asked.
        shown("Net pay hidden")
        absent(Why.UNREADABLE.sentence)
    }

    private fun hundredDays(): String = (0 until HrRead.ATTENDANCE_MOST).joinToString(",", "[", "]") {
        val day = today.minusDays(it.toLong())
        """{"name": "FAE-$it", "site": "Site A", "shift": "Day", "attendance_date": "$day", "state": "Approved", "check_in_time": "$day 09:00:00", "check_out_time": null}"""
    }

    /** P24: a day HR cancelled, in the month view: not counted, or now a Half Day; from an older server only that HR changed it. */
    @Test
    fun aCancelledDaySaysWhatItIsNow() {
        fun day(n: Int, more: String) = """{"name": "FAE-$n", "site": "Site A", "shift": "Day", "attendance_date": "2026-12-0$n", "state": "Cancelled", "check_in_time": "2026-12-0$n 09:00:00"$more}"""
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to "[${day(2, ", \"half_day\": true")}, ${day(1, ", \"half_day\": false")}]")
        show()
        shown("HR changed this day to a Half Day. If this is wrong, tell HR.")
        shown("HR cancelled this approved day. It is not counted. If this is wrong, tell HR.")
        absent(com.example.erp.core.ApprovedDays.WORKER_LINE)
    }

    @Test
    fun aCancelledDayFromAnOlderServerIsNotGuessed() {
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to """[{"name": "FAE-1", "site": "Site A", "shift": "Day", "attendance_date": "2026-12-01", "state": "Cancelled"}]""")
        show()
        shown(com.example.erp.core.ApprovedDays.WORKER_LINE)
        absent("not counted")
        absent("to a Half Day")
    }

    /** R3: the newest 100 stop inside a month: that month and earlier ones are read month by month (`month`). */
    @Test
    fun olderMonthsAreReadMonthByMonth() {
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to hundredDays())
        show()
        shown("4.5 days left of 12 days.")
        // 100 days back from 2 Dec 2026 ends in August 2026: its chip (P314: month chips, newest first).
        month("Aug")
        shown("August 2026")
        compose.waitUntil(WAIT_MS) { sent.any { it.first == ServerAttendance.MY_ATTENDANCE && it.second["month"] == "2026-08" } }
        month("Jul")
        shown("July 2026")
        compose.waitUntil(WAIT_MS) { sent.any { it.first == ServerAttendance.MY_ATTENDANCE && it.second["month"] == "2026-07" } }
        absent(OLDER_NOT_SENT)
        absent("web")
    }

    /** A month is no part of the page's own reading again, so a failure there has its button. */
    @Test
    fun aMonthThatDidNotLoadHasItsButton() {
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to hundredDays())
        show()
        shown("4.5 days left of 12 days.")
        replies[ServerAttendance.MY_ATTENDANCE] = Reply.Answer(429)
        month("Aug")
        shown("Didn't work.")
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to hundredDays())
        tap("Try again")
        shown("August 2026")
        absent("Didn't work.")
    }

    /** R3 on a server before P237 (no `month`): the newest 100 only, said plainly, no web pointer. */
    @Test
    fun aServerWithoutMonthSaysOlderCheckInsAreNotSent() {
        olderServer()
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to hundredDays())
        show()
        shown("4.5 days left of 12 days.")
        month("Aug")
        shown(OLDER_NOT_SENT)
        oldestMonth("Aug", "Jul")
        assertTrue(sent.none { it.first == ServerAttendance.MY_ATTENDANCE && it.second["month"] != null })
        absent("web")
    }

    /** R2: with the admin's `leave_apply` off (the default) the page says so in plain words, and points nowhere else. */
    @Test
    fun leaveOffSaysSoWithoutAWebPointer() {
        show()
        shown(LEAVE_OFF)
        absent("Ask for leave")
        absent("web")
    }

    private val applyOn get() = AppSettings.DEFAULTS.with(AppSettings.LEAVE_APPLY, true)!!

    private val applied = ok("name" to "LA-2", "status" to "Open", "docstatus" to "0", "modified" to "m2", "request_id" to "x")

    private fun fillAndSend(name: String = "light") {
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        shown("This asks for 1 day of Casual Leave.")
        checkLayout("$name / leave form")
        tap("Send")
    }

    private fun payload(call: Int = 0) = org.json.JSONObject(sent.filter { it.first == LeaveSend.APPLY }[call].second["payload"]!!)

    private fun asksForLeaveOnce(palette: Palette) {
        replies[LeaveSend.APPLY] = applied
        show(palette, applyOn)
        fillAndSend(palette.name)
        shown(ServerHr.SENT)
        assertEquals(1, calls.count { it == LeaveSend.APPLY })
        val doc = payload()
        assertEquals("Casual Leave", doc.getString("leave_type"))
        assertEquals("2026-12-02", doc.getString("from_date"))
        assertEquals(0, doc.getInt("work_from_home"))
        assertTrue(doc.getString("request_id").isNotEmpty())
        assertTrue(!doc.has("employee") && !doc.has("made_at"))
        tap("Back to HR")
        shown("4.5 days left of 12 days.")
    }

    /** R1: the form, one request with its request ID, "Sent" only on the server's answer; every look. */
    @Test fun asksForLeaveLight() = asksForLeaveOnce(Palettes.LIGHT)

    @Test fun asksForLeaveOutdoor() = asksForLeaveOnce(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun asksForLeaveAtDoubleFontSize() = asksForLeaveOnce(Palettes.DARK)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun asksForLeaveOnATablet() = asksForLeaveOnce(Palettes.LIGHT)

    /** P370, the owner's C3 of 23 Dec 2026, point 1: a kept leave request that cannot be read is asked about on the form's page, as the kept site walk is, and never replaced by the next one. */
    @Test
    fun p370_c3_aKeptLeaveRequestThatCannotBeReadIsAskedAboutFirst() {
        replies[LeaveSend.APPLY] = applied
        stored = ""
        show(settings = applyOn)
        tap("Ask for leave")
        shown(ServerHr.DRAFT_UNREADABLE)
        absent("Send")
        assertEquals("left as it is", "", stored)
        tap("Remove the leave request from this phone")
        shown("Remove the leave request from this phone? It may have arrived, so look at My requests first.")
        checkLayout("unreadable leave request")
        assertEquals("asked first", "", stored)
        tap("No, keep it")
        assertEquals("", stored)
        tap("Remove the leave request from this phone")
        tap("Yes, remove it")
        // The form opens in its place.
        tap("Casual Leave, 4.5 days left")
        assertEquals(null, stored)
        assertTrue(LeaveSend.APPLY !in calls)
        tap("Send")
        shown(ServerHr.SENT)
    }

    /** A newer server without the leave calls: Frappe's "Failed to get method" is told as the off sentence, never raw. */
    @Test
    fun aServerWithoutTheCallSaysLeaveIsOff() {
        replies[LeaveSend.APPLY] = Reply.Answer(417, "Failed to get method for command erpnext_drive_integrations.custom_hr.api.leave_apply with No module", frappe = true)
        show(settings = applyOn)
        fillAndSend()
        shown(LEAVE_OFF)
        absent("Failed to get method")
    }

    @Test
    fun workFromHomeRefusalHasPlainWords() {
        replies[LeaveSend.APPLY] = Reply.Answer(417, "Not for supervisors.", mapOf("code" to "wfh_not_for_supervisors"), frappe = true)
        show(settings = applyOn)
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Work from home")
        tap("Send")
        shown("Work from home is not for supervisors. Ask for the leave without it.")
    }

    @Test
    fun workFromHomeIsSentWhenTicked() {
        replies[LeaveSend.APPLY] = applied
        show(settings = applyOn)
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Work from home")
        tap("Send")
        shown(ServerHr.SENT)
        assertEquals(1, payload().getInt("work_from_home"))
    }

    @Test
    fun frappeHrsOwnRefusalIsShownInItsWords() {
        replies[LeaveSend.APPLY] = Reply.Answer(417, "Not enough leave balance for Casual Leave.")
        show(settings = applyOn)
        fillAndSend()
        shown("Not enough leave balance for Casual Leave.")
        absent(ServerHr.SENT)
    }

    @Test
    fun aCodedRefusalHasPlainWordsAndTheNextSendANewId() {
        replies[LeaveSend.APPLY] = Reply.Answer(403, "leave_apply_off", mapOf("code" to "leave_apply_off"))
        show(settings = applyOn)
        fillAndSend()
        shown("Leave requests in the app are switched off by your company. Ask HR.")
        replies[LeaveSend.APPLY] = applied
        tap("Send")
        shown(ServerHr.SENT)
        assertTrue(payload(0).getString("request_id") != payload(1).getString("request_id"))
    }

    /** Without an outbox (or a server time) a lost answer is tried again under the same request ID: done once. */
    @Test
    fun aLostAnswerIsTriedAgainUnderTheSameId() {
        replies[LeaveSend.APPLY] = Reply.NoConnection("timeout", sent = true)
        show(settings = applyOn)
        fillAndSend()
        shown("No answer came back")
        replies[LeaveSend.APPLY] = applied.copy(fields = applied.fields + ("repeated" to "true"))
        tap("Try again")
        shown(ServerHr.SENT)
        assertEquals(payload(0).getString("request_id"), payload(1).getString("request_id"))
        assertEquals(null, stored)
    }

    /** `in_progress`: still being done under this ID: Try again sends the same request, never a new ID. */
    @Test
    fun inProgressKeepsTheSameId() {
        replies[LeaveSend.APPLY] = Reply.Answer(409, "busy", mapOf("code" to "in_progress"), frappe = true)
        show(settings = applyOn)
        fillAndSend()
        // The first send runs off the main thread: its busy answer is on screen before the server's answer changes
        // (changed earlier, the first send could already be applied and no Try again would come: the CI timeout).
        shown("This is still being carried out.")
        assertEquals(1, calls.count { it == LeaveSend.APPLY })
        // b120 (slower build machine): the send goes off the main thread; the reply changes only once the first answer
        // is on screen, or the first send could already get the second reply.
        waitFor("Try again")
        replies[LeaveSend.APPLY] = applied
        tap("Try again")
        shown(ServerHr.SENT)
        assertEquals(payload(0).getString("request_id"), payload(1).getString("request_id"))
    }

    /** Without signal the leave form keeps its Send button: the request is kept and sent later (Outbox C51), so the form never says to wait for signal. */
    @Test
    fun aLeaveFormKeepsItsSendButtonWithoutSignal() {
        show(settings = applyOn)
        shown("4.5 days left of 12 days.")
        // HR is read; now the signal goes, for every call.
        for (method in healthy.keys + LeaveSend.APPLY) replies[method] = Reply.NoConnection("no signal")
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        shown("This asks for 1 day of Casual Leave.")
        reach(compose.onNode(hasText("Send") and hasClickAction())).assertIsDisplayed()
        absent("No connection: you can send it when you have signal.")
    }

    /** An app stopped mid-send: the request and its ID are sealed in the safe and offered again, the same request. */
    @Test
    fun anAppStoppedMidSendKeepsTheSameId() {
        replies[LeaveSend.APPLY] = Reply.NoConnection("timeout", sent = true)
        show(settings = applyOn)
        fillAndSend()
        shown("No answer came back")
        val first = payload(0).getString("request_id")
        assertTrue(stored!!.contains(first))
        // The app starts again: a new screen, nothing in memory but the safe.
        replies[LeaveSend.APPLY] = applied
        compose.runOnIdle { generation++ }
        shown(UNSENT)
        tap("Open the request")
        tap("Try again")
        shown(ServerHr.SENT)
        assertEquals(first, payload(1).getString("request_id"))
        assertEquals(null, stored)
    }

    /** After "Sign out" a new request is refused before any call: only then "nothing was sent" is said. */
    @Test
    fun onceASignOutIsConfirmedNoLeaveRequestIsTaken() {
        signingOut = true
        show(settings = applyOn)
        fillAndSend()
        shown(ServerHr.NOT_SEALED)
        assertEquals(0, calls.count { it == LeaveSend.APPLY })
        assertEquals(null, stored)
    }

    /** The try has ended on the page of the kept request: that page says it may not have been sent, and [UNSENT] is not said a second time. */
    private fun keptPageOnly() {
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Sending. It counts as sent only", substring = true).fetchSemanticsNodes().isEmpty() }
        shown("It may not have been sent, or it may already have arrived")
        absent(UNSENT)
        absent("No answer came back")
    }

    /** The first try may have arrived: neither the refused write, nor a missing connection, says "nothing was sent" of it. */
    @Test
    fun aLeaveRequestThatMayHaveArrivedIsNotCalledUnsent() {
        replies[LeaveSend.APPLY] = Reply.NoConnection("timeout", sent = true)
        show(settings = applyOn)
        fillAndSend()
        shown("No answer came back")
        replies[LeaveSend.APPLY] = Reply.NoConnection("no signal")
        tap("Try again")
        compose.waitUntil(WAIT_MS) { calls.count { it == LeaveSend.APPLY } == 2 }
        keptPageOnly()
        absent("othing was sent")
        assertEquals("the same request", payload(0).getString("request_id"), payload(1).getString("request_id"))
        signingOut = true
        tap("Try again")
        keptPageOnly()
        absent("othing was sent")
        assertEquals("no call once the sign-out is confirmed", 2, calls.count { it == LeaveSend.APPLY })
        assertTrue("its sealed copy stays for the wipe", stored!!.contains(payload(0).getString("request_id")))
    }

    /** The fingerprint question that did not open: its own words for a new request, not for one whose first try may have arrived. */
    @Test
    fun aQuestionThatDidNotOpenIsSaidAsItIs() {
        var opens = false
        val asks = applyOn.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                ServerHrScreen(server, onLeave = {}, settings = asks, today = today, sign = { _, done -> if (opens) done(true, null) else done(false, FINGERPRINT_NOT_OPENED) })
            }
        }
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        val send = compose.onNode(hasText("Send", substring = true) and hasClickAction())
        reach(send).performClick()
        shown(FINGERPRINT_NOT_OPENED)
        assertEquals(0, calls.count { it == LeaveSend.APPLY })
        opens = true
        replies[LeaveSend.APPLY] = Reply.NoConnection("timeout", sent = true)
        reach(send).performClick()
        shown("No answer came back")
        opens = false
        reach(compose.onNode(hasText("Try again", substring = true) and hasClickAction())).performClick()
        keptPageOnly()
        absent("othing was sent")
        assertEquals(1, calls.count { it == LeaveSend.APPLY })
    }

    /** The answers [ServerHr.ask] gives for both: before any call, and when an earlier try may have arrived. */
    @Test
    fun aRequestNotTakenSaysWhetherAnEarlierTryMayHaveArrived() {
        var asked = 0
        val hr = ServerHr({ _, _, _ -> noAnswer }, { _, _, _ -> asked++; noAnswer }, saveDraft = { false })
        assertEquals(LeaveAnswer(false, ServerHr.NOT_SEALED), hr.ask(dayOff, "req-0000000000000001", "EMP-A"))
        assertEquals(LeaveAnswer(false, UNSENT, lost = true), hr.ask(dayOff, "req-0000000000000001", "EMP-A", again = true))
        assertEquals(0, asked)
        // The page does not repeat this sentence, so it is checked here for a missing connection too.
        val offline = ServerHr({ _, _, _ -> noAnswer }, { _, _, _ -> Reply.NoConnection("no signal") }, saveDraft = { true })
        assertEquals(LeaveAnswer(false, UNSENT, lost = true), offline.ask(dayOff, "req-0000000000000001", "EMP-A", again = true))
    }

    /** Refused as not safe: a first try left nothing behind and frees the form; after a try that may have arrived the sealed copy and its ID stay. */
    @Test
    fun anUnsafeConnectionKeepsARequestThatMayHaveArrived() {
        val id = "req-0000000000000001"
        var sealed: String? = null
        val hr = ServerHr({ _, _, _ -> noAnswer }, { _, _, _ -> Reply.Unsafe("SSLHandshakeException") }, loadDraft = { sealed }, saveDraft = { sealed = it; true })
        assertEquals(LeaveAnswer(false, com.example.erp.core.UNSAFE), hr.ask(dayOff, id, "EMP-A"))
        assertEquals(null, sealed)
        assertEquals(LeaveAnswer(false, com.example.erp.core.UNSAFE, lost = true), hr.ask(dayOff, id, "EMP-A", again = true))
        assertTrue(sealed!!.contains(id))
        // On the page: the third try is still the same request.
        replies[LeaveSend.APPLY] = noAnswer
        show(settings = applyOn)
        fillAndSend()
        shown("No answer came back")
        replies[LeaveSend.APPLY] = Reply.Unsafe("SSLHandshakeException")
        tap("Try again")
        shown(com.example.erp.core.UNSAFE)
        tap("Try again")
        compose.waitUntil(WAIT_MS) { calls.count { it == LeaveSend.APPLY } == 3 }
        assertEquals(1, (0..2).map { payload(it).getString("request_id") }.toSet().size)
    }

    /** Discard forgets the unanswered request on this phone (and in the safe). */
    @Test
    fun discardForgetsTheUnansweredRequest() {
        replies[LeaveSend.APPLY] = Reply.NoConnection("timeout", sent = true)
        show(settings = applyOn)
        fillAndSend()
        tap("Discard")
        assertEquals(null, stored)
        shown("Ask for leave")
        absent(UNSENT)
    }

    /** R1 (LS3): the person's own waiting request is cancelled with the `modified` read and a request ID. */
    @Test
    fun cancelsOwnWaitingRequest() {
        replies[LeaveSend.MINE] = myLeave("""{"name": "LA-1", "employee": "EMP-A", "leave_type": "Casual Leave", "from_date": "2026-12-10", "to_date": "2026-12-11",
            "status": "Open", "docstatus": 0, "total_leave_days": 2.0, "half_day": 0, "modified": "2026-12-01 10:00:00"}""", more = false)
        replies[LeaveSend.CANCEL] = ok("name" to "LA-1", "status" to "Cancelled")
        show(settings = applyOn)
        tap("Casual Leave, 2 days")
        tap("Cancel this request")
        checkLayout("cancel")
        tap("Yes, cancel it")
        shown(ServerHr.CANCELLED)
        val args = sent.single { it.first == LeaveSend.CANCEL }.second
        assertEquals("LA-1", args["name"])
        assertEquals("2026-12-01 10:00:00", args["modified"])
        assertTrue(args["request_id"]!!.isNotEmpty())
    }

    @Test
    fun aRequestDecidedMeanwhileSaysSo() {
        replies[LeaveSend.CANCEL] = Reply.Answer(409, "leave_decided", mapOf("code" to "leave_decided"))
        show(settings = applyOn)
        tap("Casual Leave, 2 days")
        tap("Cancel this request")
        tap("Yes, cancel it")
        shown("This request was decided meanwhile, so it cannot be cancelled here.")
    }

    @Test
    fun anApprovedRequestOffersNoCancel() {
        show(settings = applyOn)
        tap("Sick Leave, 0.5 days")
        shown(LeaveSend.APPROVED_NOT_YOURS)
        absent("Cancel this request")
    }

    private fun myLeave(rows: String, more: Boolean, start: Int = 0) = ok("requests" to "[$rows]", "start" to start.toString(), "limit" to "50", "more" to more.toString())

    /** R5 (LS6): `more` offers "Show older requests", which reads the next page from its `start` and adds it below. */
    @Test
    fun showOlderRequests() {
        fun rows(from: Int, n: Int) = (from until from + n).joinToString(",") {
            val day = today.minusDays(it.toLong() * 3)
            """{"name": "LA-$it", "employee": "EMP-A", "leave_type": "Casual Leave", "from_date": "$day", "to_date": "$day", "status": "Approved", "docstatus": 1, "total_leave_days": 1.0, "half_day": 0}"""
        }
        replies[LeaveSend.MINE] = myLeave(rows(0, 50), more = true)
        show()
        shown("4.5 days left of 12 days.")
        replies[LeaveSend.MINE] = myLeave(rows(50, 3), more = false, start = 50)
        tap("Show older requests")
        compose.waitUntil(WAIT_MS) { sent.any { it.first == LeaveSend.MINE && it.second["start"] == "50" } }
        shown(Format.date(today.minusDays(52L * 3)))
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Show older requests").fetchSemanticsNodes().isEmpty() }
    }

    /**
     * LS7: a server before P237 (by its contract): Frappe HR's own list, the newest page, nothing older offered, and
     * nothing asked for or cancelled even with `leave_apply` on: the off sentence instead.
     */
    @Test
    fun anOlderServerShowsFrappeHrsListAndOffersNoAsking() {
        olderServer()
        show(settings = applyOn)
        shown("Casual Leave, 2 days")
        assertTrue(!calls.contains(LeaveSend.MINE))
        assertTrue(calls.contains(HrRead.REQUESTS))
        absent("Show older requests")
        shown(LEAVE_OFF)
        absent("Ask for leave")
        tap("Casual Leave, 2 days")
        absent("Cancel this request")
    }

    /** LS7: a server without a contract at all is treated as older. */
    @Test
    fun aServerWithoutAContractOffersNoAsking() {
        replies[ServerAttendance.BOOTSTRAP] = ok("employee" to "EMP-A", "user" to "a@example.com")
        show(settings = applyOn)
        shown(LEAVE_OFF)
        absent("Ask for leave")
    }

    @Test
    fun bankDetailsAreMaskedUntilShow() {
        show()
        tap("Pay and bank details")
        shown("Account: •••• 7890")
        shown("Salary package (CTC): hidden")
        absent("001234567890")
        absent("6,00,000")
        tap("Show")
        shown("Account: 001234567890")
        shown("Salary package (CTC): ₹6,00,000.00")
        tap("Hide")
        shown("Account: •••• 7890")
        back()
        tap("Pay and bank details")
        shown("Account: •••• 7890")
        absent("001234567890")
    }

    @Test
    fun payslipsFollowTheirSetting() {
        show(settings = AppSettings.DEFAULTS.with(AppSettings.PAYSLIPS, false)!!)
        shown("Pay and bank details")
        absent("Payslips")
    }

    @Test
    fun damagedAnswersAreUnreadableNeverEmpty() {
        replies[HrRead.BALANCES] = ok("Casual Leave" to """{"balance_leaves": "lots"}""")
        replies[LeaveSend.MINE] = ok("requests" to """[{"name": "LA-9", "employee": "EMP-B", "leave_type": "Casual Leave", "from_date": "2026-12-10", "to_date": "2026-12-10", "total_leave_days": 1}]""", "start" to "0", "more" to "false")
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to "not a list")
        replies[HrRead.HOLIDAYS] = ok("value" to """[{"description": "No date"}]""")
        show()
        shown("Some parts could not be read.")
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(Why.UNREADABLE.sentence).fetchSemanticsNodes().size == 4 }
        absent("No leave is allocated")
        absent("You have no leave requests")
        absent("No check-ins this month")
        absent("No holidays ahead")
        absent("LA-9")
    }

    @Test
    fun someoneElsesPayslipMakesTheListUnreadable() {
        replies[HrRead.LIST] = ok("value" to """[{"name": "SS-1", "employee": "EMP-A", "docstatus": 1, "start_date": "2026-11-01", "net_pay": 1},{"name": "SS-2", "employee": "EMP-B", "docstatus": 1, "start_date": "2026-11-01", "net_pay": 2}]""")
        show()
        tap("Payslips")
        shown(Why.UNREADABLE.sentence)
        absent("Net pay")
    }

    @Test
    fun damagedPayDetailsShowNothing() {
        replies[HrRead.PAY] = ok("employees" to """[{"employee": "EMP-A", "ctc": "a lot", "bank_ac_no": "001234567890"}]""")
        show()
        tap("Pay and bank details")
        shown(Why.UNREADABLE.sentence)
        absent("7890")
    }

    @Test
    fun refusalsSayWhyPartByPart() {
        replies[HrRead.BALANCES] = Reply.Answer(403, "Employee not found")
        replies[HrRead.HOLIDAYS] = Reply.Answer(500)
        replies[HrRead.PAY] = Reply.Answer(404)
        show()
        shown(Why.NOT_ALLOWED.sentence)
        shown(Why.SERVER_FAILED.sentence)
        // The other parts still show.
        shown("Casual Leave, 2 days")
        tap("Pay and bank details")
        shown(Why.NOT_THERE.sentence)
        replies.remove(HrRead.PAY)
        tap("Try again")
        shown("•••• 7890")
    }

    @Test
    fun signedOutAndNoEmployeeRecord() {
        replies[ServerAttendance.BOOTSTRAP] = Reply.Answer(401)
        show()
        shown(Why.SIGNED_OUT.sentence)
        assertEquals(listOf(ServerAttendance.BOOTSTRAP), calls.toList())
        replies[ServerAttendance.BOOTSTRAP] = ok("employee" to null)
        tap("Try again")
        shown("Your account has no employee record")
        // Nothing of anyone is asked for without the person's own employee ID.
        assertEquals(listOf(ServerAttendance.BOOTSTRAP, ServerAttendance.BOOTSTRAP), calls.toList())
    }

    @Test
    fun noConnection() {
        replies[ServerAttendance.BOOTSTRAP] = Reply.NoConnection("timeout")
        show()
        shown(Why.NO_CONNECTION.sentence)
        replies.remove(ServerAttendance.BOOTSTRAP)
        replies[HrRead.LIST] = Reply.NoConnection("timeout")
        passNow()
        tap("Payslips")
        shown(Why.NO_CONNECTION.sentence)
        absent("Net pay")
        back()
        assertEquals(0, left)
        back()
        compose.waitUntil(WAIT_MS) { left == 1 }
    }

    /** b80 (cleanup 3.44b a): the pay and bank details read that hangs ends after the read limit with the no-connection words. */
    @Test
    fun b80_thePayReadThatHangsEndsWithTheNoConnectionWords() {
        OfflineReads.limitMs = 500
        try {
            show()
            hang = java.util.concurrent.CountDownLatch(1)
            tap("Pay and bank details")
            shown(Why.NO_CONNECTION.sentence)
        } finally {
            hang?.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    // ---- Answers matched to the work their call began with (WorkOwner).

    private val phoneApp get() = org.robolectric.RuntimeEnvironment.getApplication()
    private var holder: String? = "a@example.com"

    private fun openBox(key: Byte = 7): OutboxStore {
        Session.open(ByteArray(32) { key })
        phoneApp.getSharedPreferences("lock", 0).edit().putString("wrapped", "key $key").commit() // PhoneLock.keyId
        return OutboxStore.of(phoneApp).also {
            it.user = { holder }
            it.phoneClock = { com.example.erp.core.ClockMark(T0, 50_000, 3) }
            it.keepClock(0)
        }
    }

    /** The outbox, new for this test; left empty and locked after it. */
    private fun withBox(run: (OutboxStore) -> Unit) {
        OutboxStoreTest.newStore()
        holder = "a@example.com"
        try {
            run(openBox())
        } finally {
            OutboxStore.of(phoneApp).forgetMemory()
            Safe.wipe(phoneApp)
            Session.lock()
        }
    }

    /** The stores made anew for [next], with a new key. */
    private fun newStoresFor(next: String) {
        Safe.wipe(phoneApp)
        Session.lock()
        OutboxStore.of(phoneApp).forgetMemory()
        holder = next
        openBox(key = 8)
    }

    private val noAnswer = Reply.NoConnection("SocketTimeoutException", sent = true)

    private val dayOff = com.example.erp.core.LeaveForm("Casual Leave", today, today)

    /** One leave request; [during] runs while its call is on its way, then [reply] comes. */
    private fun leaveCall(box: OutboxStore, draft: Array<String?>, reply: Reply = noAnswer, during: () -> Unit) = ServerHr(
        { _, _, _ -> noAnswer }, { _, _, _ -> during(); reply }, outbox = box, clock = { T0 }, loadDraft = { draft[0].takeIf { Session.isOpen } }, saveDraft = { draft[0] = it; true },
    ).ask(dayOff, "req-0000000000000001", "EMP-A")

    @Test
    fun aLeaveAnswerIsMatchedToTheWorkItBeganWith() {
        for (reply in listOf(noAnswer, ok("name" to "LA-1", "status" to "Open"), Reply.Answer(409, fields = mapOf("code" to "in_progress")), Reply.Answer(401))) {
            // Whoever [holder] names then: nothing is kept.
            for (next in listOf("b@example.com", "a@example.com")) withBox { box ->
                val draft = arrayOf<String?>(null)
                assertThrows(CancellationException::class.java) { leaveCall(box, draft, reply) { newStoresFor(next); draft[0] = "another draft" } }
                assertEquals("$next, $reply", emptyList<com.example.erp.core.Pending>(), box.waiting)
                assertEquals("$next, $reply", "another draft", draft[0])
            }
        }
    }

    @Test
    fun aLeaveAnswerIsMatchedToTheKeyItBeganWith() = withBox { box ->
        // The same person, another key of the lock.
        val draft = arrayOf<String?>(null)
        assertThrows(CancellationException::class.java) {
            leaveCall(box, draft) { Safe.wipe(phoneApp); Session.lock(); openBox(key = 8) }
        }
        assertEquals(emptyList<com.example.erp.core.Pending>(), box.waiting)
    }

    @Test
    fun aCancelAnswerIsMatchedToTheWorkItBeganWith() = withBox { box ->
        val hr = ServerHr({ _, _, _ -> noAnswer }, { _, _, _ -> newStoresFor("b@example.com"); noAnswer }, outbox = box, clock = { T0 })
        val asked = com.example.erp.core.LeaveRequest("LA-1", "EMP-A", "Casual Leave", today, today, java.math.BigDecimal.ONE, com.example.erp.core.LeaveState.OPEN)
        assertThrows(CancellationException::class.java) { hr.cancel(asked, "req-0000000000000002") }
        assertEquals(emptyList<com.example.erp.core.Pending>(), box.waiting)
    }

    /** No change of person, also with a lock and unlock during the call: kept as before, and the sealed copy goes. */
    @Test
    fun aLeaveAnswerThatMatchesIsKept() {
        for (during in listOf({}, { Session.lock(); Session.open(ByteArray(32) { 7 }) })) withBox { box ->
            val draft = arrayOf<String?>(null)
            assertEquals(LeaveAnswer(true, com.example.erp.core.Outbox.KEPT, kept = true), leaveCall(box, draft, during = during))
            assertEquals("a@example.com", box.waiting.single().user)
            assertEquals(null, draft[0])
        }
    }

    /** The app locked, so the phone itself answered "401" and nothing left: the sealed request stays. */
    @Test
    fun aLeaveRequestTheAppsLockStoppedStaysSealed() = withBox { box ->
        val draft = arrayOf<String?>(null)
        val answer = leaveCall(box, draft, Reply.Answer(401)) { Session.lock() }
        assertEquals(LeaveAnswer(false, UNSENT, lost = true), answer)
        assertTrue(draft[0]!!.contains("req-0000000000000001"))
    }

    /** The server's decision on the leave takes the sealed copy, also when the app locked meanwhile. */
    @Test
    fun aLeaveRequestTheServerRefusedGoes() {
        val refused = Reply.Answer(417, "Not enough leave balance.", tookMs = 40, frappe = true)
        for (locks in listOf(false, true)) withBox { box ->
            val draft = arrayOf<String?>(null)
            val answer = leaveCall(box, draft, refused) { if (locks) Session.lock() }
            assertEquals("locked: $locks", false, answer.lost)
            assertEquals("locked: $locks", null, draft[0])
        }
    }

    /** The server's 401, with or without a code, and the sign-in page's redirect decide nothing about the leave: it is kept. */
    @Test
    fun aLeaveRequestIsKeptWhenOnlyTheSignInWasRefused() {
        val replies = listOf(Reply.Answer(401, tookMs = 40), Reply.Answer(401, "Please sign in again.", mapOf("code" to "sign_in_ended"), tookMs = 40), Reply.Answer(302, tookMs = 40))
        for (reply in replies) for (locks in listOf(false, true)) withBox { box ->
            val draft = arrayOf<String?>(null)
            val answer = leaveCall(box, draft, reply) { if (locks) Session.lock() }
            assertEquals("$reply, locked: $locks", if (locks) LeaveAnswer(false, UNSENT, lost = true) else LeaveAnswer(true, com.example.erp.core.Outbox.KEPT, kept = true), answer)
            // Locked: it stays sealed. Open: the outbox has it, and the sealed copy goes.
            assertEquals("$reply, locked: $locks", locks, draft[0]?.contains("req-0000000000000001") == true)
            assertEquals("$reply, locked: $locks", if (locks) 0 else 1, box.waiting.size)
        }
    }

    /** Kept after a 401, open or locked: the server is asked about it before it is sent, and it goes once, under its own request ID. */
    @Test
    fun aLeaveRequestKeptAfterA401IsAskedAboutFirst() {
        for (locks in listOf(false, true)) withBox { box ->
            val id = "req-0000000000000001"
            val draft = arrayOf<String?>(null)
            leaveCall(box, draft, Reply.Answer(401, tookMs = 40)) { if (locks) Session.lock() }
            Session.open(ByteArray(32) { 7 })
            val hr = ServerHr({ _, _, _ -> noAnswer }, outbox = box, clock = { T0 }, loadDraft = { draft[0] }, saveDraft = { draft[0] = it; true })
            assertEquals("locked: it is taken from the sealed copy", locks, hr.adoptUnsent())
            assertEquals(null, draft[0])
            assertEquals(id, box.waiting.single().id)
            val asked = mutableListOf<Pair<String, String?>>()
            val server = com.example.erp.core.Transport { method, args, tracking ->
                asked += method to (if (method == LeaveSend.APPLY) tracking else args["request_id"])
                if (method == LeaveSend.APPLY) ok("name" to "LA-1", "status" to "Open")
                else Reply.Answer(200, fields = mapOf("received" to "false", "state" to "not_received", "keep_days" to "90"))
            }
            box.flush(server, server, com.example.erp.core.Tracer(), now = { T0 }, pause = {})
            assertEquals("locked: $locks", listOf<Pair<String, String?>>(com.example.erp.core.Requests.STATUS to id, LeaveSend.APPLY to id), asked)
            assertEquals(emptyList<com.example.erp.core.Pending>(), box.waiting)
        }
    }

    /** The key's ID is known while locked: a call begun locked is matched by it too. */
    @Test
    fun aCallBegunWhileLockedIsMatchedToItsKey() = withBox { box ->
        Session.lock()
        val hr = ServerHr({ _, _, _ -> noAnswer }, { _, _, _ -> Safe.wipe(phoneApp); openBox(key = 8); noAnswer }, outbox = box, clock = { T0 })
        val asked = com.example.erp.core.LeaveRequest("LA-1", "EMP-A", "Casual Leave", today, today, java.math.BigDecimal.ONE, com.example.erp.core.LeaveState.OPEN)
        assertThrows(CancellationException::class.java) { hr.cancel(asked, "req-0000000000000004") }
        assertEquals(emptyList<com.example.erp.core.Pending>(), box.waiting)
    }

    // ---- A leave request on its way when the app locked, with the phone's real safe.

    private val leaveId = "req-0000000000000041"

    private fun sealed() = Safe(phoneApp).sealed(ServerHr.DRAFT) != null

    /** HR as the app wires it: the leave request sealed in the real safe, the real outbox. */
    private fun safeHr(box: OutboxStore, writer: Transport) = ServerHr(
        writer, writer, outbox = box, lateDays = { 7 }, clock = { T0 }, loadDraft = { Safe(phoneApp).read(ServerHr.DRAFT) },
        saveDraft = { text -> if (text == null) true.also { Safe(phoneApp).remove(ServerHr.DRAFT) } else Safe(phoneApp).put(ServerHr.DRAFT, text) },
    )

    /** Asks for [dayOff]; [during] runs while it is on its way, then [reply] comes. */
    private fun askSafe(box: OutboxStore, reply: Reply, during: () -> Unit) = safeHr(box) { _, _, _ -> during(); reply }.ask(dayOff, leaveId, "EMP-A")

    /** What the outbox sends now, by method; the server has not seen the request. */
    private fun sentByItself(box: OutboxStore): List<String> {
        val seen = mutableListOf<String>()
        val server = Transport { method, args, _ ->
            seen += method
            if (method == LeaveSend.APPLY) assertEquals(leaveId, org.json.JSONObject(args["payload"]!!).getString("request_id"))
            if (method == com.example.erp.core.Requests.STATUS) ok("received" to "false", "state" to "not_received", "keep_days" to "90") else applied
        }
        repeat(2) { box.flush(server, server, com.example.erp.core.Tracer(), now = { T0 }, pause = {}) }
        return seen
    }

    /** Stopped by the lock before it left, refused for its sign-in, or its answer lost: it stays, and goes once after the unlock. */
    @Test
    fun aLeaveRequestOnItsWayAtALockGoesOnceAfterTheUnlock() {
        for (reply in listOf(Reply.Answer(401), Reply.Answer(401, tookMs = 40), noAnswer)) withBox { box ->
            val answer = askSafe(box, reply) { Session.lock() }
            assertEquals("$reply", false, answer.done)
            assertEquals("$reply", true, answer.lost)
            assertTrue("$reply: the sealed request stays", sealed())
            val hr = safeHr(box) { _, _, _ -> throw AssertionError("nothing is sent") }
            assertEquals("locked: nothing moves", false, hr.adoptUnsent())
            Session.open(ByteArray(32) { 7 })
            assertTrue("$reply", hr.adoptUnsent())
            assertEquals("$reply", false, sealed())
            assertEquals("asked first, then sent once", listOf(com.example.erp.core.Requests.STATUS, LeaveSend.APPLY), sentByItself(box))
            assertTrue("$reply", box.waiting.isEmpty())
        }
    }

    /** A request that has left may finish: accepted while locked, nothing is left to send. */
    @Test
    fun aLeaveRequestAcceptedWhileLockedLeavesNothing() = withBox { box ->
        assertTrue(askSafe(box, applied) { Session.lock() }.done)
        assertEquals(false, sealed())
    }

    /** Locked on its way, then another person signs in, before the answer or after it: nothing of it is shown to or sent for them. */
    @Test
    fun aLeaveRequestOnItsWayAtALockIsNothingToTheNextPerson() {
        for (reply in listOf(Reply.Answer(401), Reply.Answer(401, tookMs = 40), noAnswer)) for (answeredFirst in listOf(true, false)) withBox { box ->
            val case = "$reply, answered first: $answeredFirst"
            if (answeredFirst) {
                assertEquals(case, true, askSafe(box, reply) { Session.lock() }.lost)
                assertTrue(case, sealed())
                newStoresFor("b@example.com")
            } else {
                // The call ends as cancelled: its page is told nothing.
                assertThrows(CancellationException::class.java) { askSafe(box, reply) { Session.lock(); newStoresFor("b@example.com") } }
            }
            val hr = safeHr(box) { _, _, _ -> throw AssertionError("nothing is sent") }
            assertEquals(case, false, sealed())
            assertEquals(case, false, hr.adoptUnsent())
            for (employee in listOf("EMP-A", "EMP-B")) assertEquals(case, null, hr.unsent(employee))
            assertTrue(case, box.waiting.isEmpty())
            assertTrue(case, box.told.isEmpty())
            assertEquals(case, emptyList<String>(), sentByItself(box))
        }
    }

    /** Even a sealed request still there under another person (no wipe came between) is neither offered to them nor sent. */
    @Test
    fun aSealedLeaveRequestOfAnotherPersonStaysUnsent() = withBox { box ->
        askSafe(box, Reply.Answer(401)) { Session.lock() }
        Session.open(ByteArray(32) { 7 })
        assertTrue(sealed())
        holder = "b@example.com"
        val hr = safeHr(box) { _, _, _ -> throw AssertionError("nothing is sent") }
        assertEquals(false, hr.adoptUnsent())
        assertEquals(null, hr.unsent("EMP-B"))
        assertEquals(emptyList<String>(), sentByItself(box))
    }

    /** A sign-out's wipe while it is on its way, and nobody signed in: nothing stays, and nothing is said to be kept. */
    @Test
    fun aLeaveRequestOnItsWayAtASignOutIsGone() = withBox { box ->
        assertThrows(CancellationException::class.java) {
            askSafe(box, Reply.Answer(401)) {
                Session.lock()
                Safe.wipe(phoneApp)
                box.forgetMemory()
                holder = null
            }
        }
        assertEquals(false, sealed())
    }

    /** A2: made on a clock the phone does not trust, it does not go by itself: the person is asked. */
    @Test
    fun aLeaveRequestKeptOnAnUntrustedClockAsksThePerson() = withBox { box ->
        box.phoneClock = { com.example.erp.core.ClockMark(T0 + 3_600_000, 110_000, 3) }
        assertEquals(LeaveAnswer(false, UNSENT, lost = true), askSafe(box, Reply.Answer(401)) { Session.lock() })
        Session.open(ByteArray(32) { 7 })
        val hr = safeHr(box) { _, _, _ -> throw AssertionError("nothing is sent") }
        assertEquals(false, hr.adoptUnsent())
        assertEquals(emptyList<String>(), sentByItself(box))
        assertEquals(dayOff to leaveId, hr.unsent("EMP-A"))
        assertEquals("Leave request kept, maybe not sent. Open to send or discard.", UNSENT)
        stored = Safe(phoneApp).read(ServerHr.DRAFT)
        show(settings = applyOn)
        shown(UNSENT)
        tap("Open the request")
        shown("This request is kept on this phone. It may not have been sent, or it may already have arrived. Try again sends exactly the same request;")
    }
}
