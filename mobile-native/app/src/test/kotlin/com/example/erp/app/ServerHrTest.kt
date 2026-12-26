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
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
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
        saveDraft = { stored = it; true },
    )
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
}
