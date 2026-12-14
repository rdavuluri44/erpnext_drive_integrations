package com.example.erp.app

import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalWindowInfo
import androidx.compose.ui.platform.WindowInfo
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.IntSize
import androidx.compose.ui.unit.dp
import com.example.erp.core.Access
import com.example.erp.core.Exceptions
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SAVED_BEFORE
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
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

/**
 * Attendance exceptions (AD3) against a pretend server: the list with its filters, one exception in words, the review
 * only with `can_review`, "Save, keep open" and "Close it" (asked once more) each signed and sent once with one request
 * ID, "Try again" after a lost answer (the same fields and ID), a repeat, `changed` reading it again, every look,
 * double font, a tablet, and the More row by role.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ExceptionsScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Call(val method: String, val args: Map<String, String?>, val id: String)

    private val read = CopyOnWriteArrayList<Call>()
    private val sent = CopyOnWriteArrayList<Call>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()

    @Volatile
    private var listReply: Reply? = null

    @Volatile
    private var canReview = true

    @Volatile
    private var revision = 1

    /** X16 (R18): the detail's `can_record_day`. */
    @Volatile
    private var recordDay = false

    /** X15 (R17): the pictures asked for, and the bytes answered (null: a refusal with [photoCode]). */
    private val pictures = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    @Volatile
    private var photoBytes: ByteArray? = null
    @Volatile
    private var photoCode: String? = "limit_reached"

    private val rows = """[
        {"name": "FAX-1", "kind": "Rejection", "opened_at": "2026-12-03 09:15:00", "site": "Site A", "entry": "FAE-9", "employee": "EMP-1", "employee_name": "Worker One",
         "attendance_date": "2026-12-02", "captured_by": "sup@example.com", "rejected_by": "pm@example.com", "rejected_at": "2026-12-03 09:15:00", "rejection_remarks": "Not on site.",
         "state": "Open", "cause": null, "action_taken": null, "revision": 1, "can_review": true, "days_open": 4},
        {"name": "FAX-2", "kind": "Supervisor review", "opened_at": "2026-12-08 06:00:00", "site": "Site B", "supervisor": "sup@example.com", "window_from": "2026-12-01",
         "window_to": "2026-12-07", "hand_marks": 6, "team_marks": 50, "hand_mark_percent": 12, "state": "Under review", "revision": 2, "can_review": false, "days_open": 0},
        {"name": "FAX-3", "kind": "No-location review", "opened_at": "2026-12-07 06:00:00", "site": "Site A", "employee": "EMP-2", "employee_name": "Staff Two",
         "window_from": "2026-12-01", "window_to": "2026-12-07", "no_location_check_ins": 3, "state": "Open", "revision": 1, "can_review": true, "days_open": 1}
    ]"""

    private fun detail(name: String?): Reply = when (name) {
        "FAX-1" -> Reply.Answer(200, fields = mapOf(
            "name" to "FAX-1", "kind" to "Rejection", "opened_at" to "2026-12-03 09:15:00", "site" to "Site A", "entry" to "FAE-9", "employee" to "EMP-1",
            "employee_name" to "Worker One", "attendance_date" to "2026-12-02", "captured_by" to "sup@example.com", "rejected_by" to "pm@example.com",
            "rejected_at" to "2026-12-03 09:15:00", "rejection_remarks" to "Not on site.", "state" to "Open", "cause" to null, "action_taken" to null,
            // S4 (NP-11): the people it names, with their role words.
            "captured_by_name" to "Sam", "captured_by_role_word" to "Supervisor", "rejected_by_name" to "Ravi", "rejected_by_role_word" to "Project Manager",
            "revision" to "$revision", "can_review" to "$canReview", "days_open" to "4", "causes" to """["Supervisor", "Process", "Technical", "Other"]""",
            "entry_details" to """{"attendance_status": "Present", "shift": "Day", "check_in_time": "2026-12-02 08:00:00", "location_missing": 1, "has_photo": 1, "verified_by": "eng@example.com"}""",
            "capture_details" to null, "can_record_day" to "$recordDay",
        ))
        "FAX-2" -> Reply.Answer(200, fields = mapOf(
            "name" to "FAX-2", "kind" to "Supervisor review", "opened_at" to "2026-12-08 06:00:00", "site" to "Site B", "supervisor" to "sup@example.com",
            "window_from" to "2026-12-01", "window_to" to "2026-12-07", "hand_marks" to "6", "team_marks" to "50", "hand_mark_percent" to "12", "state" to "Under review",
            "revision" to "2", "can_review" to "false", "days_open" to "0", "causes" to """["Supervisor", "Other"]""", "entry_details" to null, "capture_details" to null,
        ))
        else -> Reply.Answer(404, fields = mapOf("code" to "not_found"))
    }

    private val reader = Transport { method, args, id ->
        read += Call(method, args, id)
        when (method) {
            Exceptions.LIST -> listReply ?: Reply.Answer(200, fields = mapOf("value" to rows))
            Exceptions.DETAIL -> detail(args["name"]).also { pageGate?.await(20, java.util.concurrent.TimeUnit.SECONDS) }
            else -> Reply.Answer(404)
        }
    }
    private val writer = Transport { method, args, id ->
        sent += Call(method, args, id)
        gate?.await(20, java.util.concurrent.TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("name" to "FAX-1", "state" to args["state"], "revision" to "2", "request_id" to args["request_id"]))
    }
    private val server = ServerExceptions(reader, writer, Tracer()) { method, args, refused ->
        pictures += method to args
        photoBytes ?: null.also { refused(Reply.Answer(429, fields = mapOf("code" to photoCode))) }
    }

    /** Set: the server's answer to a review waits until the test lets it go. */
    @Volatile
    private var gate: java.util.concurrent.CountDownLatch? = null

    /** Run right after the fingerprint answered, in the same moment (before the review is launched). */
    private var onSigned: (() -> Unit)? = null
    private var left = 0
    private var backs: androidx.activity.OnBackPressedDispatcher? = null

    /** Set: one exception's page waits until the test lets it go. */
    @Volatile
    private var pageGate: java.util.concurrent.CountDownLatch? = null

    @org.junit.After
    fun letGo() {
        gate?.countDown()
        pageGate?.countDown()
    }

    /** The window's width the screen sees, in dp; null: the real window's. */
    private var windowDp by mutableStateOf<Int?>(null)

    @Before
    fun forget() = ExceptionIds.clear()

    private fun show(palette: Palette = Palettes.LIGHT, open: String? = null) = compose.setContent {
        ErpTheme(palette) {
            val base = LocalWindowInfo.current
            val density = LocalDensity.current
            val window = remember(base, density) {
                object : WindowInfo by base {
                    override val containerSize: IntSize
                        get() = windowDp?.let { IntSize(with(density) { it.dp.roundToPx() }, base.containerSize.height) } ?: base.containerSize
                }
            }
            CompositionLocalProvider(LocalWindowInfo provides window) {
                backs = androidx.activity.compose.LocalOnBackPressedDispatcherOwner.current?.onBackPressedDispatcher
                ExceptionsScreen(server, { what, done -> signed += what; done(true, null); onSigned?.invoke() }, onLeave = { left++ }, open = open)
            }
        }
    }

    private fun texts() = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true).fetchSemanticsNodes()
        .flatMap { it.config[SemanticsProperties.Text].map { t -> t.text } }

    private fun waitFor(text: String) = try {
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
        throw AssertionError("\"$text\" never shown; on screen: ${texts()}", e)
    }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    /** A filter chip (read out as a tab), not a row with the same words. */
    private fun chip(label: String) {
        waitFor(label)
        compose.onNode(hasText(label) and SemanticsMatcher.expectValue(SemanticsProperties.Role, androidx.compose.ui.semantics.Role.Tab)).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun type(text: String) {
        // b62: the field is there only once the entry is read.
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(hasSetTextAction()).performTextInput(text)
    }
    private fun waitSent(n: Int) = compose.waitUntil(WAIT_MS) { sent.size >= n }

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the window's side. */
    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val width = roots.maxOf { it.size.width }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" has no size", node.size.width > 0 && node.size.height > 0)
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= width + 1)
        }
    }

    private fun walk(palette: Palette, wide: Boolean = false) {
        show(palette)
        // Each kind in words, the person (never the supervisor's user ID), the site, how long open, the state in mark and words.
        shown("Day rejected")
        shown("Worker One, Site A, Open 4 days")
        shown("Supervisor review")
        shown("Site B, Opened today")
        shown("No location")
        shown("Staff Two, Site A, Open 1 day")
        shown("Being reviewed")
        absent("sup@example.com")
        if (wide) shown("An exception you open is shown here.")
        checkLayout("${palette.name} / the list")
        tap("Worker One, Site A")
        shown("Worker One: the day of 2 Dec 2026 was rejected on 3 Dec 2026 by Ravi (Project Manager).")
        shown("Marked by Sam (Supervisor).")
        shown("Site: Site A")
        shown("Remarks when rejected: Not on site.")
        shown("Marked: present")
        shown("Recorded without a location")
        shown(Exceptions.SEE_PHOTO)
        absent("on the web")
        shown(Exceptions.LINK_NOT_YET)
        shown("Technical")
        shown("0 of 2,000")
        shown("Save, keep open with your fingerprint")
        absent("pm@example.com")
        absent("eng@example.com")
        checkLayout("${palette.name} / the exception")
        if (!wide) {
            reach(compose.onNodeWithContentDescription("Back")).performClick()
            compose.waitForIdle()
            shown("Staff Two")
        }
    }

    /** X15 (R17): the rejected entry's photo opens in the app, in memory; a refusal is said in words, then it opens. */
    @Test
    fun thePhotoOfARejectedDayOpensInTheApp() {
        show(open = "FAX-1")
        tap(Exceptions.SEE_PHOTO)
        shown(com.example.erp.core.FaceQueue.PHOTO_LIMIT)
        val grey = android.graphics.Bitmap.createBitmap(160, 120, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(android.graphics.Color.GRAY) }
        photoBytes = java.io.ByteArrayOutputStream().also { grey.compress(android.graphics.Bitmap.CompressFormat.JPEG, 80, it) }.toByteArray()
        tap(Exceptions.SEE_PHOTO)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithContentDescription("The photo of this day").fetchSemanticsNodes().isNotEmpty() }
        assertEquals(listOf(Exceptions.ENTRY_PHOTO to mapOf("name" to "FAE-9")), pictures.distinct())
    }

    /** X16 (R18): HR records the worked day with one fingerprint; nothing goes without a status and a reason. */
    @Test
    fun hrRecordsTheWorkedDayWithOneFingerprint() {
        recordDay = true
        show(open = "FAX-1")
        absent(Exceptions.LINK_NOT_YET)
        tap(Exceptions.RECORD_DAY_BUTTON)
        tap("${Exceptions.RECORD_DAY_BUTTON} with your fingerprint")
        shown("Choose Present or Half day.")
        tap("Half day")
        tap("${Exceptions.RECORD_DAY_BUTTON} with your fingerprint")
        shown(Exceptions.DAY_REASON_NEEDED)
        assertTrue(signed.isEmpty())
        compose.onAllNodes(hasSetTextAction())[0].performTextInput("Worked the day; the face was not read")
        compose.waitForIdle()
        tap("${Exceptions.RECORD_DAY_BUTTON} with your fingerprint")
        waitSent(1)
        assertEquals(1, signed.size)
        val call = sent.single()
        assertEquals(Exceptions.RECORD_DAY, call.method)
        assertEquals("Half Day", call.args["status"])
        assertEquals("Worked the day; the face was not read", call.args["reason"])
        assertEquals("1", call.args["revision"])
        assertTrue(call.args["request_id"] != null)
        shown(Exceptions.DAY_RECORDED)
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun atTabletWidth() = walk(Palettes.LIGHT, wide = true)

    @Test
    fun keepOpen_isSignedAndSentOnce_withTheRevisionAndARequestId() {
        show(open = "FAX-1")
        tap("Process")
        type("Spoke to the supervisor.")
        shown("24 of 2,000")
        tap("Save, keep open with your fingerprint")
        waitSent(1)
        waitFor("Saved. It stays open for review.")
        val call = sent.single()
        assertEquals(Exceptions.REVIEW, call.method)
        assertEquals(mapOf("name" to "FAX-1", "state" to "Under review", "cause" to "Process", "action_taken" to "Spoke to the supervisor.", "revision" to "1", "request_id" to call.id), call.args)
        assertEquals(listOf("Save, keep open: Day rejected, Worker One, Site A. Cause: Process."), signed)
        // The exception is read again after the save.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Exceptions.DETAIL } >= 2 }
        assertTrue(ExceptionIds.isEmpty())
    }

    /** Second review of c5a8d859: from the fingerprint's answer until the server's, a second tap and Back do nothing; it is sent once. */
    @Test
    fun whileOnItsWay_aSecondTapAndBackDoNothing() {
        gate = java.util.concurrent.CountDownLatch(1)
        show(open = "FAX-1")
        waitFor("Save, keep open with your fingerprint")
        val save = compose.onNode(hasText("Save, keep open with your fingerprint") and hasClickAction()).fetchSemanticsNode()
        // In the very moment after the fingerprint: the button's action again, and the phone's Back.
        onSigned = {
            onSigned = null
            save.config[SemanticsActions.OnClick].action?.invoke()
            backs!!.onBackPressed()
        }
        tap("Save, keep open with your fingerprint")
        waitSent(1)
        waitFor("Sending. Wait for the answer.")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.runOnUiThread { backs!!.onBackPressed() }
        compose.waitForIdle()
        shown("Sending. Wait for the answer.")
        gate!!.countDown()
        waitFor("Saved. It stays open for review.")
        compose.waitForIdle()
        assertEquals(1, sent.size)
        assertEquals(1, signed.size)
        assertEquals(0, left)
        shown("Day rejected")
    }

    @Test
    fun close_needsACauseAndWhatWasDone_andIsAskedOnceMore() {
        show(open = "FAX-1")
        tap("Close it")
        shown(Exceptions.CAUSE_NEEDED)
        tap("Other")
        tap("Close it")
        shown(Exceptions.ACTION_NEEDED)
        type("Worker was on leave; HR told.")
        tap("Close it")
        shown(Exceptions.CLOSE_FINAL)
        assertTrue(sent.isEmpty())
        tap("Do not close")
        absent(Exceptions.CLOSE_FINAL)
        tap("Close it")
        tap("Close it with your fingerprint")
        waitSent(1)
        waitFor("Closed.")
        assertEquals("Closed", sent.single().args["state"])
        assertEquals("Other", sent.single().args["cause"])
    }

    @Test
    fun noReviewWithoutTheServersCanReview() {
        canReview = false
        show(open = "FAX-1")
        shown("You cannot review this one.")
        absent("Save, keep open")
        absent("Close it")
    }

    @Test
    fun aLostAnswer_tryAgainSendsTheSameFieldsAndId() {
        answers += Reply.NoConnection("timeout", sent = true)
        show(open = "FAX-1")
        tap("Supervisor")
        tap("Save, keep open with your fingerprint")
        waitSent(1)
        waitFor("No answer came back")
        tap("Try again")
        waitSent(2)
        waitFor("Saved. It stays open for review.")
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
    }

    @Test
    fun stillBeingCarriedOut_tryAgainSendsTheSameId() {
        answers += Reply.Answer(409, fields = mapOf("code" to "in_progress"))
        show(open = "FAX-1")
        tap("Save, keep open with your fingerprint")
        waitSent(1)
        waitFor(Requests.sentence("in_progress")!!)
        tap("Try again")
        waitSent(2)
        assertEquals(sent[0].id, sent[1].id)
    }

    @Test
    fun aRepeat_saysItWasDoneOnlyOnce() {
        answers += Reply.Answer(200, fields = mapOf("name" to "FAX-1", "state" to "Under review", "revision" to "2", "repeated" to "true"))
        show(open = "FAX-1")
        tap("Save, keep open with your fingerprint")
        waitFor(SAVED_BEFORE)
    }

    @Test
    fun changed_readsItAgainAndSaysSo_andANewIdIsMadeNextTime() {
        answers += Reply.Answer(417, fields = mapOf("code" to "changed"))
        show(open = "FAX-1")
        waitFor("Save, keep open with your fingerprint")
        // Someone else saved it meanwhile: the next reading has revision 2.
        revision = 2
        tap("Save, keep open with your fingerprint")
        waitSent(1)
        assertEquals("1", sent[0].args["revision"])
        waitFor("This changed after you opened it. It has been read again.")
        compose.waitUntil(WAIT_MS) { read.count { it.method == Exceptions.DETAIL } >= 2 }
        tap("Save, keep open with your fingerprint")
        waitSent(2)
        assertEquals("2", sent[1].args["revision"])
        assertTrue(sent[0].id != sent[1].id)
    }

    @Test
    fun aRefusalByCode_isSaidInPlainWords() {
        answers += Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        show(open = "FAX-1")
        tap("Save, keep open with your fingerprint")
        waitFor(Exceptions.refusal("not_allowed")!!)
    }

    @Test
    fun whatWasDone_over2000_isSaidAndNotSent() {
        show(open = "FAX-1")
        type("a".repeat(2001))
        shown("2,001 of 2,000")
        tap("Save, keep open with your fingerprint")
        shown(Exceptions.ACTION_TOO_LONG)
        assertTrue(sent.isEmpty())
    }

    @Test
    fun theFilters_goToTheServer() {
        show()
        shown("Worker One")
        chip("Closed")
        compose.waitUntil(WAIT_MS) { read.any { it.method == Exceptions.LIST && it.args["state"] == "Closed" } }
        chip("No location")
        compose.waitUntil(WAIT_MS) { read.any { it.method == Exceptions.LIST && it.args["kind"] == "No-location review" && it.args["state"] == "Closed" } }
        // The sites seen can be chosen too.
        chip("Site B")
        compose.waitUntil(WAIT_MS) { read.any { it.method == Exceptions.LIST && it.args["site"] == "Site B" } }
        assertEquals(emptyMap<String, String?>(), read.first { it.method == Exceptions.LIST }.args)
    }

    @Test
    fun aListThatCannotBeRead_saysWhy_andTryAgainReadsIt() {
        listReply = Reply.Answer(200, fields = mapOf("value" to """[{"name": "FAX-1"}]"""))
        show()
        shown(Why.UNREADABLE.sentence)
        listReply = Reply.NoConnection("offline")
        tap("Try again")
        shown(Why.NO_CONNECTION.sentence)
        listReply = Reply.Answer(200, fields = mapOf("value" to "[]"))
        tap("Try again")
        shown("No exceptions here.")
    }

    @Test
    fun aSupervisorReview_inWords_withoutAReview() {
        show(open = "FAX-2")
        shown("The supervisor marked 6 of 50 workers by hand (12 %) between 1 Dec 2026 and 7 Dec 2026.")
        shown("Being reviewed. Opened today")
        shown("You cannot review this one.")
        absent("sup@example.com")
        absent(Exceptions.LINK_NOT_YET)
    }

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    /** R18: the More row by the server's facts: the admin, HR, a project manager; nobody else. */
    @Test
    fun theMoreRow_forTheAdminHrAndAProjectManagerOnly() {
        fun facts(vararg answer: Pair<String, Any?>) = Access.facts(mapOf("user" to "a@example.com", *answer))
        val seeing = listOf(
            facts("manager" to true), facts("employee" to "E1", "hr" to true), facts("employee" to "E2", "hr" to true, "hr_head" to true),
            facts("employee" to "E3", "sites" to listOf(mapOf("name" to "S1", "approver" to true))),
        )
        val notSeeing = listOf(facts("employee" to "E4", "check_in_sites" to listOf(mapOf("name" to "S1"))), facts("employee" to "E5", "sites" to listOf(mapOf("name" to "S1", "supervisor" to true))))
        var who by mutableStateOf(seeing.first())
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    exceptions = if (Access.exceptions(who)) server else null,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, {}, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        for (one in seeing) {
            who = one
            compose.waitForIdle()
            shown(Tool.EXCEPTIONS.title)
        }
        for (one in notSeeing) {
            who = one
            compose.waitForIdle()
            absent(Tool.EXCEPTIONS.title)
        }
        who = seeing.first()
        compose.waitForIdle()
        tap(Tool.EXCEPTIONS.title)
        shown("Worker One")
    }

    /** b80 (cleanup 3.44b a): one exception's page that hangs ends after the read limit with the no-connection words. */
    @Test
    fun b80_aReadThatHangsEndsWithTheNoConnectionWords() {
        OfflineReads.limitMs = 500
        try {
            listReply = Reply.Answer(200, fields = mapOf("value" to rows)).also { pageGate = java.util.concurrent.CountDownLatch(1) }
            show(open = "FAX-1")
            shown(Why.NO_CONNECTION.sentence)
            absent("Not on site.")
        } finally {
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** SD13 (cleanup 3.62 a): opened again while the outbox keeps its signed review: said so, no button. */
    @Test
    fun sd13_anExceptionWhoseReviewTheOutboxKeepsOffersNoButton() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(Exceptions.REVIEW, mapOf("name" to "FAX-1", "state" to "Open", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            show(open = "FAX-1")
            shown(com.example.erp.core.SignedDecision.KEPT)
            absent("with your fingerprint")
            // Opus review 4: the outbox finished it while the page is open: the page is read again.
            val before = read.count { it.method == Exceptions.DETAIL }
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Site").fetchSemanticsNodes(); read.count { it.method == Exceptions.DETAIL } > before } // the fetch lets the screen run
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Opus recheck 3: this page sent it, the outbox kept it, the outbox finished it while the page is open: read again, nothing stale. */
    @Test
    fun sd13_aReviewThisPageSentAndTheOutboxFinishedIsReadAgainWithNothingStale() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            answers += Reply.NoConnection("timeout", sent = true, kept = true)
            show(open = "FAX-1")
            tap("Process")
            type("Spoke to the supervisor.")
            tap("Save, keep open with your fingerprint")
            waitSent(1)
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            assertTrue(box.keepDecision(sent[0].method, sent[0].args, sent[0].args["request_id"]!!, "eyJ1Ijoi.MEUCIQ"))
            absent("with your fingerprint")
            val before = read.count { it.method == Exceptions.DETAIL }
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Site").fetchSemanticsNodes(); read.count { it.method == Exceptions.DETAIL } > before }
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
            absent("Try again")
            assertEquals("never sent again from the page", 1, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** X16 (R18, Opus review): a recorded day whose answer was lost is kept with its one signature, never signed again. */
    @Test
    fun x16_aLostRecordedDayIsKeptAndNotSignedAgain() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            recordDay = true
            answers += Reply.NoConnection("timeout", sent = true, kept = true)
            show(open = "FAX-1")
            tap(Exceptions.RECORD_DAY_BUTTON)
            tap("Present")
            compose.onAllNodes(hasSetTextAction())[0].performTextInput("Worked the day")
            compose.waitForIdle()
            tap("${Exceptions.RECORD_DAY_BUTTON} with your fingerprint")
            waitSent(1)
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            assertEquals(Exceptions.RECORD_DAY, sent[0].method)
            assertTrue(box.keepDecision(sent[0].method, sent[0].args, sent[0].args["request_id"]!!, "eyJ1Ijoi.MEUCIQ"))
            compose.waitForIdle()
            assertEquals(1, signed.size)
            absent("Try again")
            absent("${Exceptions.RECORD_DAY_BUTTON} with your fingerprint")
            assertEquals("never sent again from the page", 1, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** Cleanup 3.64 c: the page's own "Try again" button after a lost answer goes once a held review of this exception ends. */
    @Test
    fun sd13_aHeldReviewThatEndsClearsThePagesOwnTryAgain() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        fun buttons() = compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size
        try {
            answers += Reply.NoConnection("timeout", sent = true)
            show(open = "FAX-1")
            tap("Supervisor")
            tap("Save, keep open with your fingerprint")
            waitSent(1)
            compose.waitUntil(WAIT_MS) { buttons() == 1 }
            assertTrue(box.keepDecision(sent[0].method, sent[0].args, sent[0].args["request_id"]!!, "eyJ1Ijoi.MEUCIQ"))
            compose.waitUntil(WAIT_MS) { buttons() == 0 }
            val before = read.count { it.method == Exceptions.DETAIL }
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Site").fetchSemanticsNodes(); read.count { it.method == Exceptions.DETAIL } > before }
            waitFor("Save, keep open with your fingerprint")
            assertEquals("the page's own Try again is gone", 0, buttons())
            absent(com.example.erp.core.NO_ANSWER)
            assertEquals("never sent again from the page", 1, sent.size)
        } finally {
            box.forget()
            Session.lock()
        }
    }
}
