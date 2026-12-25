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
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.ApprovedDays
import com.example.erp.core.Attendance
import com.example.erp.core.DayWords
import com.example.erp.core.Exceptions
import com.example.erp.core.Format
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Part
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

/** P24 (core ApprovedDays): HR finds an approved day by site and date and cancels it with one fingerprint, against a pretend server. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ApprovedDaysScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Call(val method: String, val args: Map<String, String?>, val id: String)

    private val listed = CopyOnWriteArrayList<Map<String, String?>>()
    private val sent = CopyOnWriteArrayList<Call>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private val today = LocalDate.now()

    @Volatile
    private var on = true

    @Volatile
    private var sites = listOf("S-1" to "Site A", "S-2" to "Site B")

    @Volatile
    private var refused = false

    @Volatile
    private var empty = false

    /** What the pretend server says of a row's shift; empty: an older server without the field. */
    @Volatile
    private var shift: (Int) -> String = { "\"shift\": \"Day Shift\", " }

    /** The first two days are one worker's, on one date. */
    @Volatile
    private var twin = false

    private val reader = Transport { method, args, _ ->
        when {
            method != ApprovedDays.LIST -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            empty -> Reply.Answer(200, fields = mapOf("more" to "false", "days" to "[]"))
            refused -> Reply.Answer(403, "no", mapOf("code" to "not_allowed"))
            else -> {
                listed += args
                val start = args["start"]!!.toInt()
                val end = minOf(21, start + args["limit"]!!.toInt())
                Reply.Answer(200, fields = mapOf("more" to (end < 21).toString(), "days" to "[" + (start + 1..end).joinToString(",") {
                    """{"name": "FAE-$it", "revision": 3, "employee": "HR-EMP-${if (twin && it == 2) 1 else it}", "employee_name": "Worker %02d", ${shift(it)}"site": "qndsirq6it", "site_label": "Site A", "attendance_date": "${args["day"]}", "state": "Approved"}""".format(if (twin && it == 2) 1 else it)
                } + "]"))
            }
        }
    }
    private val writer = Transport { method, args, id ->
        sent += Call(method, args, id)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("name" to args["name"], "state" to "Cancelled", "revision" to "4", "attendance" to "ATT-1", "attendance_record" to if (args["what"] == "half_day") "ATT-2" else null))
    }
    private val server = ServerHrPeople(reader, ServerAdminLists(reader, writer, Tracer(), openSms = { _, _ -> true }), cancelDayOn = { on },
        sites = { Part.Shown(Attendance.teamSites(mapOf("sites" to sites.map { (name, label) -> mapOf("name" to name, "label" to label, "may_request_team" to true, "shifts" to emptyList<Any>(), "assets" to emptyList<Any>()) }))!!) })
    private var view: android.view.View? = null

    @Before
    fun forget() = AdminListIds.clear()

    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        view = LocalView.current
        ErpTheme(palette) { HrPeopleScreen(server, onLeave = {}, onInbox = null, onExceptions = null, sign = { what, done -> signed += what; done(true, null) }) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun tap(text: String) {
        waitFor(text)
        reach(compose.onNode(hasText(text, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun layout(where: String) {
        val min = with(compose.onRoot().fetchSemanticsNode().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) assertTrue("$where: a tap target is too small", node.size.height >= min - 1)
        assertTrue("$where: kept off screenshots", (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0)
    }

    private fun openDay() {
        show()
        tap(ApprovedDays.TITLE)
        tap("Site A")
        tap("Worker 01")
    }

    private fun fill(what: String = "The worker was not there") {
        tap(ApprovedDays.CANCEL_BUTTON)
        tap(what)
        tap("Phone or app problem")
        reach(compose.onNode(hasSetTextAction())).performTextInput("Wrong worker marked")
        compose.waitForIdle()
    }

    private fun walk(palette: Palette) {
        show(palette)
        tap(ApprovedDays.TITLE)
        shown("Site B")
        layout("sites")
        tap("Site A")
        shown("Worker 01")
        shown("Approved")
        layout("list")
        tap("Worker 01")
        layout("day")
        tap(ApprovedDays.CANCEL_BUTTON)
        for (text in listOf(ApprovedDays.CANCEL_TITLE, ApprovedDays.CANCEL_MEANS, ApprovedDays.WHAT_QUESTION, Exceptions.QUESTION, ApprovedDays.REASON_LABEL, ApprovedDays.CONFIRM, ApprovedDays.KEEP)) shown(text)
        layout("cancel")
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test
    fun theListIsOfOneSiteAndDate_pagedAndNeverPastToday() {
        show()
        tap(ApprovedDays.TITLE)
        waitFor("Site B")
        assertTrue("nothing is read before the site is chosen", listed.isEmpty())
        tap("Site A")
        shown("Site A \u00b7 ${Format.date(today)}")
        assertEquals(mapOf("day" to today.toString(), "site" to "S-1", "start" to "0", "limit" to "20"), listed.last())
        absent("qndsirq6it")
        absent("HR-EMP-")
        absent("photo of")
        tap("Show more")
        shown("Worker 21")
        assertEquals("20", listed.last()["start"])
        val reads = listed.size
        compose.openCalendar()
        absent("cannot be marked") // HR's marking page says it; here a day is looked up
        compose.assertBlocked(today.plusDays(1), open = today, today = today)
        absent("cannot be marked")
        compose.closeCalendar()
        assertEquals("not past today", reads, listed.size)
        val picked = today.minusDays(3)
        compose.pickDays(today, picked)
        compose.waitUntil(WAIT_MS) { listed.last()["day"] == picked.toString() && listed.last()["start"] == "0" }
        tap(DayWords.YESTERDAY)
        compose.waitUntil(WAIT_MS) { listed.last()["day"] == today.minusDays(1).toString() && listed.last()["start"] == "0" }
        absent("Worker 21")
        compose.onNodeWithContentDescription("Back").performClick()
        shown("Site B")
    }

    @Test
    fun aCancelIsSignedOnceWithItsRevision_andTheListReadAgain() {
        openDay()
        shown("Employee number: HR-EMP-1")
        tap(ApprovedDays.CANCEL_BUTTON)
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.WHAT_NEEDED)
        tap("The worker was not there")
        tap(ApprovedDays.CONFIRM)
        shown(Exceptions.CAUSE_NEEDED)
        tap("Phone or app problem")
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.REASON_NEEDED)
        assertTrue(signed.isEmpty() && sent.isEmpty())
        reach(compose.onNode(hasSetTextAction())).performTextInput("Wrong worker marked")
        compose.waitForIdle()
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.DONE)
        val call = sent.single()
        assertEquals(ApprovedDays.CANCEL, call.method)
        assertEquals(mapOf("name" to "FAE-1", "what" to "not_there", "cause" to "Technical", "reason" to "Wrong worker marked", "revision" to "3", "request_id" to call.id), call.args)
        assertEquals("Cancel this day: Worker 01, ${Format.date(today)}, Site A. Shift: Day Shift. The worker was not there. Why: Phone or app problem. Reason: Wrong worker marked", signed.single())
        val reads = listed.size
        tap("Back to the list")
        compose.waitUntil(WAIT_MS) { listed.size > reads }
    }

    /** One worker, one date, two shifts: the second is opened, asked about by its shift and sent by its own entry; the first is not touched. */
    @Test
    fun ofTwoShiftsOnOneDateTheOneTappedIsCancelled() {
        twin = true
        shift = { if (it == 2) "\"shift\": \"Night Shift\", " else "\"shift\": \"Day Shift\", " }
        show()
        tap(ApprovedDays.TITLE)
        tap("Site A")
        shown("${Format.date(today)} \u00b7 Shift: Day Shift")
        tap("${Format.date(today)} \u00b7 Shift: Night Shift")
        shown("Shift: Night Shift")
        absent("Shift: Day Shift")
        fill()
        shown("Shift: Night Shift")
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.DONE)
        assertEquals("FAE-2", sent.single().args["name"])
        assertEquals("Cancel this day: Worker 01, ${Format.date(today)}, Site A. Shift: Night Shift. The worker was not there. Why: Phone or app problem. Reason: Wrong worker marked", signed.single())
    }

    @Test
    fun aDayWithoutAShiftSaysSo() {
        shift = { "\"shift\": null, " }
        openDay()
        shown("No shift recorded")
    }

    @Test
    fun aServerWithoutTheShiftIsNotTakenForNoShift_andTheCancelWorks() {
        shift = { "" }
        openDay()
        shown("Site A \u00b7 ${Format.date(today)}")
        absent("hift")
        fill()
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.DONE)
        assertEquals("FAE-1", sent.single().args["name"])
        assertTrue("Site A. The worker was not there." in signed.single())
    }

    @Test
    fun halfADaySaysSo() {
        openDay()
        fill("The worker worked half a day")
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.DONE_HALF)
        assertEquals("half_day", sent.single().args["what"])
    }

    @Test
    fun aRefusalIsSaidInTheServersAgreedWords() {
        val changed = "This day changed after you opened it. Open it again."
        answers += Reply.Answer(409, changed, mapOf("code" to "changed"))
        openDay()
        fill()
        tap(ApprovedDays.CONFIRM)
        shown(changed)
        absent(ApprovedDays.CONFIRM)
        tap("Read the list again")
        shown("Worker 01")
    }

    /** The phone's clock is ahead: nothing came too late and nothing was cancelled, so the server's sentence about the clock. */
    @Test
    fun aClockThatIsAheadIsSaidAsThat_andOnlyThen() {
        val clock = "The phone's clock is ahead. Check the date and time, then do it again."
        answers += Reply.Answer(417, clock, mapOf("code" to "signature_expired", "reason" to "clock_ahead"))
        answers += Reply.Answer(417, "server words", mapOf("code" to "signature_expired"))
        openDay()
        fill()
        tap(ApprovedDays.CONFIRM)
        shown(clock)
        absent(ApprovedDays.LATE)
        // The form is still there; a new fingerprint, a new request.
        tap(ApprovedDays.CONFIRM)
        shown(ApprovedDays.LATE)
        assertEquals(2, signed.size)
        assertEquals(2, sent.map { it.id }.toSet().size)
    }

    /** HR's own day and days a leave changed are left out of the list, so it does not say that there are none. */
    @Test
    fun anEmptyDateSaysNoneToCancel() {
        empty = true
        show()
        tap(ApprovedDays.TITLE)
        tap("Site A")
        shown("No approved days to cancel at this site on this date.")
    }

    @Test
    fun keepTheDaySendsNothing() {
        openDay()
        tap(ApprovedDays.CANCEL_BUTTON)
        tap(ApprovedDays.KEEP)
        shown(ApprovedDays.CANCEL_BUTTON)
        assertTrue(signed.isEmpty() && sent.isEmpty())
    }

    /** SD13: a cancel whose answer was lost waits in the outbox with its one signature: said on the day, no button. */
    @Test
    fun aKeptCancelIsNotOfferedAgain() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            answers += Reply.NoConnection("timeout", sent = true, kept = true)
            openDay()
            fill()
            tap(ApprovedDays.CONFIRM)
            waitFor("Saved on this phone, made at ")
            assertTrue(box.keepDecision(sent[0].method, sent[0].args, sent[0].args["request_id"]!!, "eyJ1Ijoi.MEUCIQ"))
            compose.waitForIdle()
            tap("Back to the list")
            tap("Worker 01")
            shown("Saved on this phone, made at ")
            absent(ApprovedDays.CANCEL_BUTTON)
            assertEquals(1, signed.size)
            assertEquals(1, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun notOfferedByAServerWithoutIt() {
        on = false
        show()
        waitFor("Search")
        absent(ApprovedDays.TITLE)
    }

    @Test
    fun oneSiteGoesStraightToItsList() {
        sites = sites.take(1)
        show()
        tap(ApprovedDays.TITLE)
        shown("Worker 01")
        assertEquals("S-1", listed.last()["site"])
    }

    /** Also a project manager who is HR somewhere: the server refuses them, so the sentence does not say "you do no HR work". */
    @Test
    fun noSiteSaysSo() {
        sites = emptyList()
        show()
        tap(ApprovedDays.TITLE)
        shown("You cannot cancel approved days at any site. If this is wrong, ask the admin.")
        assertTrue(listed.isEmpty())
    }

    @Test
    fun aRefusedListSaysWhyNeverNoDays() {
        refused = true
        show()
        tap(ApprovedDays.TITLE)
        tap("Site A")
        shown(com.example.erp.core.Why.NOT_ALLOWED.sentence)
        absent(ApprovedDays.EMPTY)
    }
}
