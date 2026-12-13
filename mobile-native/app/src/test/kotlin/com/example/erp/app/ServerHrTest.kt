package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.HrRead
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
 * connection, nothing asked for or cancelled.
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

    private val healthy: Map<String, Reply> = mapOf(
        ServerAttendance.BOOTSTRAP to ok("employee" to "EMP-A", "user" to "a@example.com"),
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

    private val opened = CopyOnWriteArrayList<String>()

    @Volatile
    private var browser = true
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
    private val server = ServerHr(
        Transport { method, args, _ ->
            calls += method
            if (method == HrRead.PAY) hang?.await(20, java.util.concurrent.TimeUnit.SECONDS)
            val reply = replies[method] ?: healthy[method] ?: Reply.Answer(404)
            if (method == HrRead.LIST) onlyAsked(reply, args["fields"]) else reply
        },
        openWeb = { opened += it; browser },
    )
    private var view: android.view.View? = null
    private var settingsNow by mutableStateOf(AppSettings.DEFAULTS)
    private var left = 0

    private fun show(palette: Palette = Palettes.LIGHT, settings: AppSettings = AppSettings.DEFAULTS) {
        settingsNow = settings
        compose.setContent { ErpTheme(palette) { view = LocalView.current; ServerHrScreen(server, onLeave = { left++ }, settings = settingsNow, today = today) } }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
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
        tap("Earlier month")
        shown("November 2026")
        shown("Approved: 1")
        shown("In 08:55, out 18:02.")
        absent("Earlier month")
        tap("Later month")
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
        // Release 1 is read only: nothing is asked for or cancelled here.
        absent("Ask for leave")
        absent("Cancel this request")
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

    @Test
    fun anIncompleteMonthOpensTheCheckInsOnTheWeb() {
        val rows = (0 until HrRead.ATTENDANCE_MOST).joinToString(",") {
            val day = today.minusDays(it.toLong())
            """{"name": "FAE-$it", "site": "Site A", "shift": "Day", "attendance_date": "$day", "state": "Approved", "check_in_time": "$day 09:00:00", "check_out_time": null}"""
        }
        replies[ServerAttendance.MY_ATTENDANCE] = ok("value" to "[$rows]")
        show()
        shown("4.5 days left of 12 days.")
        while (compose.onAllNodes(hasText("Earlier month") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()) tap("Earlier month")
        shown("Older check-ins of this month may be missing here")
        // Two "Open the web": the leave one, then the check-ins one under the month.
        val buttons = compose.onAllNodes(hasText("Open the web") and hasClickAction())
        assertEquals(2, buttons.fetchSemanticsNodes().size)
        buttons[1].also { runCatching { it.performScrollTo() } }.performClick()
        assertEquals(listOf(ATTENDANCE_ON_WEB), opened.toList())
    }

    @Test
    fun theLinesThatNameTheWebOpenItAndSayWhenNoBrowserCan() {
        show()
        tap("Open the web")
        assertEquals(listOf(LEAVE_ON_WEB), opened.toList())
        absent(NO_BROWSER)
        browser = false
        tap("Open the web")
        shown(NO_BROWSER)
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
    fun leaveApplyFromTheServerStillOffersNothingToSend() {
        show(settings = AppSettings.DEFAULTS.with(AppSettings.LEAVE_APPLY, true)!!)
        shown("Casual Leave, 2 days")
        absent("Ask for leave")
        absent("Cancel")
        shown("Leave is asked for on the web desk, not in this app.")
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
        replies[HrRead.REQUESTS] = ok("value" to """[{"name": "LA-9", "employee": "EMP-B", "leave_type": "Casual Leave", "from_date": "2026-12-10", "to_date": "2026-12-10", "total_leave_days": 1}]""")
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
