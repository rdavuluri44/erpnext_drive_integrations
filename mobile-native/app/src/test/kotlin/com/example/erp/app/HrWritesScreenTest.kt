package com.example.erp.app

import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.unit.dp
import com.example.erp.core.DayWords
import com.example.erp.core.DocLists
import com.example.erp.core.Format
import com.example.erp.core.HrRequests
import com.example.erp.core.HrWrites
import com.example.erp.core.MyHr
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.time.LocalDate
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** R29 writes (core HrWrites): HR's work for another person against a pretend server, each a signed decision with a reason. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class HrWritesScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        val REQUESTS = setOf("Compensatory Leave Request", "Attendance Request", "Shift Request", "Shift Assignment")
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()

    @Volatile
    private var own = false

    @Volatile
    private var ownerRecord = false

    @Volatile
    private var marking = true

    @Volatile
    private var waitingDays = false

    @Volatile
    private var hrHead = true

    @Volatile
    private var mayRelink = true

    /** How long the person's leave and attendance take to come, so the rest of their page is there first. */
    @Volatile
    private var listsLateMs = 0L

    private val reader = Transport { method, args, _ ->
        if (args["doctype"] == DocLists.LEAVE || args["doctype"] == DocLists.ATTENDANCE) Thread.sleep(listsLateMs)
        when {
            method == HrWrites.CONTACT -> Reply.Answer(
                200,
                fields = mapOf(
                    "employee" to args["employee"], "employee_name" to "Worker 01", "modified" to "2026-12-10 10:00:00", "own" to own.toString(), "owner_record" to ownerRecord.toString(),
                    "person_to_be_contacted" to "Parent One", "emergency_phone_number" to "", "relation" to "Mother", "current_address" to "Street 1", "permanent_address" to "",
                    "cell_number" to "9000000001", "personal_email" to "",
                    "user_id" to "worker01@x", "link_counts" to "false", "linked_by" to "hr9@x", "may_relink" to mayRelink.toString(), "user_enabled" to "true",
                ),
            )
            method != DocLists.LIST -> Reply.Answer(404)
            args["doctype"] == DocLists.EMPLOYEE -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "HR-EMP-0001", "employee_name": "Worker 01", "department": "Office", "designation": null, "status": "Active"}]"""))
            args["doctype"] == DocLists.LEAVE -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "LA-1", "employee": "HR-EMP-0001", "leave_type": "Casual Leave", "from_date": "2026-12-01", "to_date": "2026-12-02", "total_leave_days": 2, "status": "Approved", "docstatus": 1, "modified": "2026-12-05 09:00:00"}]"""))
            args["doctype"] == DocLists.ATTENDANCE -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "ATT-1", "employee": "HR-EMP-0001", "attendance_date": "2026-12-03", "status": "Present", "modified": "2026-12-03 18:00:00"}]"""))
            args["doctype"] == "Leave Allocation" && waitingDays && args["filters"]!!.contains("\"owner\",\"!=\",\"hr2@x\"") -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "LAL-1", "employee": "HR-EMP-0002", "employee_name": "Worker 02", "leave_type": "Casual Leave", "new_leaves_allocated": 12.0, "from_date": "2027-01-01", "to_date": "2027-12-31", "owner": "hr1@x", "modified": "2026-12-14 09:00:00", "docstatus": 0}]"""))
            args["doctype"] == "Leave Allocation" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            args["doctype"] == "Leave Type" -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "Casual Leave"}, {"name": "Sick Leave"}]"""))
            args["doctype"] == "Shift Type" -> Reply.Answer(200, fields = mapOf("value" to """[{"name": "Day Shift"}]"""))
            args["doctype"] in REQUESTS -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            else -> Reply.Answer(404)
        }
    }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("name" to "DOC-2", "status" to args["status"], "employee" to args["employee"], "docstatus" to "2", "already" to "false"))
    }

    @Volatile
    private var on = true

    @Volatile
    private var requests = false
    private val server = ServerHrPeople(reader, ServerAdminLists(reader, writer, Tracer(), openSms = { _, _ -> true }), writesOn = { on }, requestsOn = { requests }, markOn = { marking }, hrHead = { hrHead }, me = { "hr2@x" })
    private val sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> signed += what; done(true, null) }
    private var view: android.view.View? = null

    @Before
    fun forget() = AdminListIds.clear()

    private fun show() = compose.setContent {
        view = LocalView.current
        ErpTheme(Palettes.LIGHT) { HrPeopleScreen(server, onLeave = {}, onInbox = null, onExceptions = null, sign = sign) }
    }

    private fun count(text: String) = compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size

    /** Never while a list is being read: rows that come between the scroll and the click push the button off the screen, and the click is lost. */
    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { count("Reading.") == 0 && count(text) > 0 }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, count(text))
    private fun type(label: String, text: String) {
        reach(compose.onNode(hasSetTextAction() and hasText(label, substring = true))).performTextInput(text)
        compose.waitForIdle()
    }
    private fun writes() = sent.filter { it.id.isNotEmpty() }
    private fun secure(): Boolean = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0
    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) assertTrue("$where: a tap target is too small", node.size.height >= min - 1)
    }

    private fun openPerson() {
        show()
        tap("Worker 01")
        shown("Contact details")
    }

    @Test
    fun markADay_signedOnceWithItsReason() {
        openPerson()
        assertTrue("people's records are kept off screenshots", secure())
        shown("Street 1")
        checkLayout("person")
        tap("Mark a day")
        val day = LocalDate.now().minusDays(3)
        compose.pickDays(LocalDate.now(), day)
        tap("Absent")
        type("Your reason", "Phoned in sick")
        checkLayout("mark")
        tap("Mark with your fingerprint")
        shown("Day marked: Absent.")
        val mark = writes().single()
        assertEquals(HrWrites.MARK, mark.method)
        assertEquals(mapOf("employee" to "HR-EMP-0001", "attendance_date" to day.toString(), "status" to "Absent", "reason" to "Phoned in sick", "request_id" to mark.id), mark.args)
        assertTrue(signed.single().startsWith("Mark "))
        absent("web")
        absent("computer")
    }

    @Test
    fun cancelAnApprovedLeave_withTheModifiedRead() {
        openPerson()
        tap("Casual Leave")
        shown("This leave was decided.")
        type("Your reason", "Came to work after all")
        tap("Cancel this leave with your fingerprint")
        shown("Leave cancelled.")
        val cancel = writes().single()
        assertEquals(HrWrites.LEAVE_CANCEL, cancel.method)
        assertEquals("2026-12-05 09:00:00", cancel.args["modified"])
        assertEquals("LA-1", cancel.args["name"])
    }

    @Test
    fun leaveForThem_theKindsAreReadAndThePayloadSent() {
        openPerson()
        tap("Ask for leave for them")
        tap("Sick Leave")
        val today = LocalDate.now()
        compose.pickDays(today, today.plusDays(1), today.plusDays(3))
        type("Your reason", "No phone, asked at the office")
        tap("Ask with your fingerprint")
        shown("It waits for their leave approver.")
        val ask = writes().single()
        assertEquals(HrWrites.LEAVE_APPLY, ask.method)
        assertTrue(ask.args["payload"]!!.startsWith("""{"leave_type":"Sick Leave","from_date":"${today.plusDays(1)}","to_date":"${today.plusDays(3)}","""))
        assertEquals("HR-EMP-0001", ask.args["employee"])
    }

    /** P314: the days of an on-duty request on the calendar: none ahead of today, and a new range leaves the half day alone. */
    @Test
    fun onDutyDays_onTheCalendarWithAHalfDay() {
        requests = true
        openPerson()
        tap("Ask for on-duty or work-from-home days")
        tap("On duty (working away from the office)")
        val today = LocalDate.now()
        compose.openCalendar()
        compose.assertBlocked(today.plusDays(1), today, today)
        shown(HrRequests.NOT_FUTURE)
        compose.closeCalendar()
        compose.pickDays(today, today.minusDays(3), today.minusDays(1))
        tap("Half day")
        shown(DayWords.WHICH_DAY)
        // The half day stays where it was (the first day), now outside the days: never moved without a word.
        compose.pickDays(today, today.minusDays(2), today.minusDays(1))
        type("Your reason", "Site visit for the client")
        checkLayout("on duty")
        tap("Ask with your fingerprint")
        shown(HrRequests.HALF_DAY)
        assertTrue(writes().isEmpty())
        tap(DayWords.halfDayChips(today.minusDays(2), today.minusDays(1))!!.last().first)
        tap("Ask with your fingerprint")
        compose.waitUntil(WAIT_MS) { writes().isNotEmpty() }
        val ask = writes().single()
        assertEquals(HrRequests.MAKE, ask.method)
        val payload = org.json.JSONObject(ask.args["payload"]!!)
        assertEquals(listOf("${today.minusDays(2)}", "${today.minusDays(1)}", "${today.minusDays(1)}"), listOf("from_date", "to_date", "half_day_date").map(payload::getString))
        assertTrue(signed.last(), signed.last().contains(", ${MyHr.span(today.minusDays(2), today.minusDays(1))}, half day ${Format.date(today.minusDays(1))}. Reason: "))
    }

    /** P314: a shift without a last day picks one day, also ahead of today; "Has a last day" makes it a range. */
    @Test
    fun aShift_oneDayOrARange() {
        requests = true
        openPerson()
        tap("Give a shift")
        tap("Day Shift")
        val today = LocalDate.now()
        absent("Last day")
        compose.pickDays(today, today.plusDays(4))
        shown(DayWords.day(today.plusDays(4), today))
        tap("Has a last day")
        compose.pickDays(today, today.plusDays(4), today.plusDays(9))
        type("Your reason", "Night work ends")
        checkLayout("shift")
        tap("Ask with your fingerprint")
        compose.waitUntil(WAIT_MS) { writes().isNotEmpty() }
        val payload = org.json.JSONObject(writes().single().args["payload"]!!)
        assertEquals(listOf("${today.plusDays(4)}", "${today.plusDays(9)}"), listOf("start_date", "end_date").map(payload::getString))
        assertTrue(signed.last(), signed.last().contains(", ${MyHr.span(today.plusDays(4), today.plusDays(9))}. Reason: "))
    }

    @Test
    fun contactDetails_onlyWhatChanged() {
        openPerson()
        tap("Change contact details")
        shown("Bank and pay are not changed here.")
        reach(compose.onNode(hasSetTextAction() and hasText("Address now", substring = true))).performTextReplacement("Street 2")
        compose.waitForIdle()
        type("Your reason", "Moved house")
        tap("Save with your fingerprint")
        shown("Contact details saved.")
        val save = writes().single()
        assertEquals(HrWrites.CONTACT_SAVE, save.method)
        assertEquals("""{"current_address":"Street 2"}""", save.args["values"])
        assertEquals("2026-12-10 10:00:00", save.args["modified"])
    }

    @Test
    fun linkAgain_onlyForTheHrHead_signedWithAReason() {
        listsLateMs = 500 // the button is the last of the page, under both lists
        openPerson()
        absent("Reading.")
        tap("Link to this user again")
        shown("A staff record counts for HR's requests only when the HR Head or the admin linked it")
        shown("worker01@x")  // the account the HR Head confirms (review of 4e59b676, point 1)
        shown("Counts now: no")
        shown("hr9@x")
        shown("Account: enabled")
        shown("Other staff records of this account")
        type("Your reason", "Link checked at the office")
        tap("Link again with your fingerprint")
        shown("Link set again.")
        val link = writes().single()
        assertEquals(HrWrites.RELINK, link.method)
        assertEquals(listOf("HR-EMP-0001", "2026-12-10 10:00:00", "worker01@x", "Link checked at the office"), listOf(link.args["employee"], link.args["modified"], link.args["user_id"], link.args["reason"]))
    }

    @Test
    fun linkAgain_notOfferedWhenTheServerSaysNo() {
        mayRelink = false
        openPerson()
        shown("Change contact details")
        absent("Link to this user again")
    }

    @Test
    fun aFieldWorkersDay_isRefusedInWords() {
        answers += Reply.Answer(403, fields = mapOf("code" to "field_managed"))
        openPerson()
        tap("Present")
        tap("Absent")
        type("Your reason", "Wrong status")
        tap("Correct with your fingerprint")
        shown("Use Attendance problems.")
    }

    @Test
    fun ownRecord_orAServerWithoutTheCalls_offersNoWrite() {
        own = true
        openPerson()
        shown(HrWrites.OWN)
        absent("Mark a day")
        absent("Change contact details")
        assertTrue(writes().isEmpty())
    }

    @Test
    fun markingSwitchedOffByTheOwner_hidesMarkAndCorrect() {
        marking = false
        openPerson()
        shown("Give leave days")
        absent("Mark a day")
        shown("Present")
        assertEquals("an attendance row opens nothing while the switch is off", 0, compose.onAllNodes(hasText("Present", substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        assertTrue(writes().isEmpty())
    }

    @Test
    fun leaveDays_signedWithKindPeriodAndDays() {
        answers += Reply.Answer(200, fields = mapOf("name" to "LAL-1", "new_leaves_allocated" to "12.0", "leave_type" to "Sick Leave", "made_offline_at" to "2026-12-14 08:05"))
        openPerson()
        tap("Give leave days")
        tap("Sick Leave")
        val today = LocalDate.now()
        compose.pickDays(today, today.plusDays(10), today.plusDays(40))
        type("Days to give", "12")
        type("Your reason", "New year balance")
        tap("Give with your fingerprint")
        shown("Leave days given: 12 days of Sick Leave. Made offline at 2026-12-14 08:05.")
        val give = writes().single()
        assertEquals(HrWrites.ALLOCATE, give.method)
        assertTrue(give.args["payload"]!!.startsWith("""{"leave_type":"Sick Leave","from_date":"${today.plusDays(10)}","to_date":"${today.plusDays(40)}","""))
        assertTrue(give.args["payload"]!!.endsWith(""""new_leaves_allocated":"12"}"""))
        assertTrue(signed.single().startsWith("Give 12 days of Sick Leave"))
    }

    @Test
    fun aNewMobile_saysTheNumberCheckIsNeeded() {
        answers += Reply.Answer(200, fields = mapOf("employee" to "HR-EMP-0001", "number_check_needed" to "true"))
        openPerson()
        tap("Change contact details")
        reach(compose.onNode(hasSetTextAction() and hasText("Mobile number", substring = true))).performTextReplacement("+91 98765 43210")
        compose.waitForIdle()
        type("Your reason", "New phone")
        tap("Save with your fingerprint")
        shown("Verify my number")
        assertEquals("""{"cell_number":"+91 98765 43210"}""", writes().single().args["values"])
    }

    @Test
    fun aTakenMobile_isRefusedInWords() {
        answers += Reply.Answer(417, fields = mapOf("code" to "mobile_taken"))
        openPerson()
        tap("Change contact details")
        reach(compose.onNode(hasSetTextAction() and hasText("Mobile number", substring = true))).performTextReplacement("9000000009")
        compose.waitForIdle()
        type("Your reason", "New phone")
        tap("Save with your fingerprint")
        shown("One number belongs to one person.")
    }

    @Test
    fun theOwnersRecord_offersNoWrite() {
        ownerRecord = true
        openPerson()
        shown(HrWrites.OWNER)
        absent("Give leave days")
        absent("Change contact details")
        assertTrue(writes().isEmpty())
    }

    @Test
    fun leaveDaysWaiting_aSecondHrManagerApprovesThem() {
        waitingDays = true
        answers += Reply.Answer(200, fields = mapOf("name" to "LAL-1", "decision" to "approve", "docstatus" to "1"))
        show()
        shown("Leave days waiting for a second HR manager")
        tap("Worker 02: 12 days of Casual Leave")
        shown("The one who asked for them cannot approve them.")
        type("Your reason", "Checked the balance")
        checkLayout("second approver")
        tap("Approve with your fingerprint")
        shown("Leave days approved. They count now.")
        val decide = writes().single()
        assertEquals(HrWrites.DECIDE_ALLOCATION, decide.method)
        assertEquals(mapOf("name" to "LAL-1", "decision" to "approve", "modified" to "2026-12-14 09:00:00", "reason" to "Checked the balance", "request_id" to decide.id), decide.args)
        assertTrue(signed.single().startsWith("Approve Worker 02: 12 days of Casual Leave"))
    }

    @Test
    fun leaveDaysWaiting_onlyForAnHrManager() {
        waitingDays = true
        hrHead = false
        show()
        shown("Worker 01")
        absent("Leave days waiting for a second HR manager")
    }

    @Test
    fun leaveDaysWaiting_theMakerIsToldInThisPagesWords() {
        waitingDays = true
        answers += Reply.Answer(403, fields = mapOf("code" to "raised_by_you"))
        show()
        tap("Worker 02: 12 days of Casual Leave")
        type("Your reason", "Checked the balance")
        tap("Approve with your fingerprint")
        shown("You asked for these leave days, so another HR manager approves them.")
    }

    @Test
    fun noLeaveDaysWaiting_noSection() {
        show()
        shown("Worker 01")
        absent("Leave days waiting for a second HR manager")
    }

    @Test
    fun aServerWithoutTheCalls_staysReadOnly() {
        on = false
        show()
        tap("Worker 01")
        shown("Casual Leave")
        absent("Mark a day")
        absent("Contact details")
    }
}
