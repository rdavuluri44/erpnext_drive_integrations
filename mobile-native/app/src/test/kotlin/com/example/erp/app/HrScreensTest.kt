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
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.Format
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import java.time.LocalDate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** HR against its stand-in: every view in every look and at double font, every button leads somewhere, refusals say why. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class HrScreensTest {
    @get:Rule
    val compose = createComposeRule()

    /** A Monday; the stand-in's holidays are the Sundays. */
    private val today = LocalDate.of(2026, 11, 30)
    private val signed = mutableListOf<String>()
    private var fingerprintMatches = true
    private var left = 0

    /** Most tests follow the signed path: the fingerprint on one's own requests switched on (B33; off by default). */
    // Asking for leave is Release 2 (off by default, walk R14); these tests show its form with the setting on.
    private val leaveOn = AppSettings.DEFAULTS.with(AppSettings.LEAVE_APPLY, true)!!
    private val fingerprintOn = leaveOn.with(AppSettings.OWN_REQUEST_FINGERPRINT, true)!!

    /** The settings the screen follows; a test may change them while the screen is shown. */
    private var settingsNow by mutableStateOf(fingerprintOn)

    private fun show(palette: Palette = Palettes.LIGHT, settings: AppSettings = fingerprintOn) {
        settingsNow = settings
        compose.setContent {
            ErpTheme(palette) {
                HrPreviewScreen(
                    sign = { what, done -> signed += what; done(fingerprintMatches, if (fingerprintMatches) null else "Not recognised. 4 tries left.") },
                    onLeave = { left++ },
                    today = today,
                    draft = HrDraft(),
                    settings = settingsNow,
                )
            }
        }
    }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun heading(text: String) = reach(compose.onNode(hasText(text) and !hasClickAction())).assertIsDisplayed()
    private fun back() = reach(compose.onNodeWithContentDescription("Back")).performClick()

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the screen's side. */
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
            assertTrue("$where: \"$words\" has no size", node.size.width > 0 && node.size.height > 0)
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= root.size.width + 1)
        }
    }

    /** Opens every view from the home and comes back by its own way back. */
    private fun walk(palette: Palette) {
        show(palette)
        val name = palette.name
        heading("HR")
        shown("4.5 days left of 12 days.")
        shown("Present: ")
        shown("Festival")
        checkLayout("$name / HR home")
        // The stand-in's signal switch changes the look of the page, and back.
        tap("Signal: on (stand-in)")
        shown("No connection. This is the last copy.")
        checkLayout("$name / HR home offline")
        tap("Signal: off (stand-in)")

        tap("Ask for leave")
        heading("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        compose.pickDays(today, today, today.plusDays(1))
        tap("Half day")
        shown(com.example.erp.core.DayWords.WHICH_DAY)
        checkLayout("$name / leave form")
        tap("Do not send")
        heading("HR")

        tap("Ask for leave")
        back()
        heading("HR")

        for (request in listOf("Casual Leave, 2 days", "Sick Leave, 2 days", "Casual Leave, 0.5 days", "Earned Leave, 3 days")) {
            tap(request)
            heading(request.substringBefore(","))
            checkLayout("$name / request $request")
            back()
            heading("HR")
        }
        tap("Casual Leave, 2 days")
        tap("Cancel this request")
        heading("Cancel this request?")
        checkLayout("$name / cancel")
        tap("Keep the request")
        tap("Cancel this request")
        back()
        heading("Casual Leave")
        back()

        tap("Payslips")
        heading("Payslips")
        assertEquals("P388: in no picture the app takes by itself", 1, PhoneReports.payShown.get())
        checkLayout("$name / payslips")
        reach(compose.onNodeWithContentDescription("Show the net pay for October 2026")).performClick()
        checkLayout("$name / payslip shown")
        back()
        heading("HR")
        assertEquals(0, PhoneReports.payShown.get())

        val before = left
        back()
        assertEquals("the home's back leads out of HR", before + 1, left)
    }

    @Test fun everyViewLight() = walk(Palettes.LIGHT)

    @Test fun everyViewDark() = walk(Palettes.DARK)

    @Test fun everyViewOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun everyViewAtDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f) fun everyViewOutdoorAtDoubleFontSize() = walk(Palettes.OUTDOOR)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun everyViewOnATablet() = walk(Palettes.DARK)

    @Test
    fun aRefusedLeaveShowsItsSentenceAndCannotBeSent() {
        show()
        tap("Ask for leave")
        shown("Choose the kind of leave.")
        absent("Send with your fingerprint")
        tap("Earned Leave, 0 days left")
        shown("Not enough Earned Leave left: you have 0 days, this asks for 1 day.")
        absent("Send with your fingerprint")
        tap("Casual Leave, 4.5 days left")
        // The open request of 10 and 11 December (P314: a last day before the first cannot be chosen any more).
        compose.pickDays(today, LocalDate.of(2026, 12, 10), LocalDate.of(2026, 12, 11))
        shown("You already asked for leave on some of these days (10-Dec-26 to 11-Dec-26, waiting).")
        absent("Send with your fingerprint")
        compose.pickDays(today, LocalDate.of(2026, 12, 4))
        // 4 December is a Friday: one day, allowed.
        shown("This asks for 1 day of Casual Leave.")
        tap("Send with your fingerprint")
        shown("Sent.")
        assertEquals(listOf("Ask for 1 day of Casual Leave: 04-Dec-26"), signed)
    }

    @Test
    fun aNewRangeLeavesTheHalfDayAloneAndItsSentenceSpeaks() {
        show()
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        compose.pickDays(today, today, today.plusDays(1))
        tap("Half day")
        absent("Choose which day is the half day.")
        // The half day stays where it was (the first day), now outside the leave: never moved without a word.
        compose.pickDays(today, today.plusDays(2), today.plusDays(3))
        shown("Choose which day is the half day. It must be one of the leave days.")
        absent("Send with your fingerprint")
        // What the fingerprint is asked for names the half day by its date (owner, 24 December 2026).
        compose.pickDays(today, today, today.plusDays(1))
        tap("Send with your fingerprint")
        shown("Sent.")
        assertTrue(signed.single(), signed.single().endsWith(", half day ${Format.date(today)}"))
    }

    @Test
    fun aRefusalByTheServerSaysItsSentenceAndNothingShowsAsSent() {
        show()
        tap("Ask for leave")
        tap("Sick Leave, 6 days left")
        compose.pickDays(today, today, today.plusDays(3))
        shown("This asks for 4 days of Sick Leave.")
        tap("Send with your fingerprint")
        shown("Sick Leave of more than 3 days needs a doctor's note. Give it to HR first.")
        absent("Sent.")
        heading("Ask for leave")
    }

    @Test
    fun aLeaveIsSentOnlyAfterTheFingerprintAndTheServersAnswer() {
        show()
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        compose.pickDays(today, today.plusDays(2))
        // A missed fingerprint sends nothing.
        fingerprintMatches = false
        tap("Send with your fingerprint")
        shown("Not recognised. 4 tries left.")
        absent("Sent.")
        // Without a connection nothing is offered to sign, and the form stays as it was.
        fingerprintMatches = true
        tap("Signal: on (stand-in)")
        absent("Send with your fingerprint")
        shown("No connection: you can send it when you have signal.")
        heading("Ask for leave")
        tap("Signal: off (stand-in)")
        tap("Send with your fingerprint")
        shown("Sent. Your leave approver decides it")
        assertEquals(List(2) { "Ask for 1 day of Casual Leave: 02-Dec-26" }, signed)
        tap("Back to HR")
        heading("HR")
        // The new request is in My requests, waiting.
        tap("Casual Leave, 1 day")
        shown("02-Dec-26")
        shown("Waiting for your leave approver.")
    }

    @Test
    fun cancellingAnOpenRequestAsksFirstIsSignedAndOnlyOpenOnesCanBeCancelled() {
        show()
        tap("Sick Leave, 2 days")
        shown("Approved.")
        absent("Cancel this request")
        shown("Approved leave can only be cancelled by your leave approver or HR.")
        back()
        tap("Casual Leave, 0.5 days")
        absent("Cancel this request")
        back()
        tap("Casual Leave, 2 days")
        shown("Waiting for your leave approver.")
        tap("Cancel this request")
        assertEquals(emptyList<String>(), signed)
        // Without a connection there is nothing to sign.
        tap("Signal: on (stand-in)")
        absent("Yes, cancel it with your fingerprint")
        shown("No connection: you can cancel it when you have signal.")
        tap("Signal: off (stand-in)")
        tap("Yes, cancel it with your fingerprint")
        shown("Cancelled. Your leave approver no longer has it.")
        assertEquals(listOf("Cancel leave request: Casual Leave, 10-Dec-26 to 11-Dec-26"), signed)
        tap("Back to HR")
        tap("Casual Leave, 2 days")
        shown("Cancelled.")
        absent("Cancel this request")
    }

    @Test
    fun aPayslipsAmountShowsOnlyAfterShowAndIsHiddenAgainAfterLeaving() {
        show()
        absent("52,500.00")
        tap("Payslips")
        absent("52,500.00")
        absent("48,750.50")
        reach(compose.onNodeWithContentDescription("Show the net pay for October 2026")).performClick()
        shown("Net pay ₹52,500.00")
        absent("48,750.50")
        reach(compose.onNodeWithContentDescription("Hide the net pay for October 2026")).performClick()
        absent("52,500.00")
        reach(compose.onNodeWithContentDescription("Show the net pay for August 2026")).performClick()
        shown("Net pay ₹48,750.50")
        back()
        tap("Payslips")
        absent("48,750.50")
    }

    private val oneType = com.example.erp.core.HrFacts(
        me = "EMP-A", types = listOf(com.example.erp.core.LeaveType("Casual Leave", java.math.BigDecimal("4.5"))),
        requests = emptyList(), checkIns = emptyList(), holidays = emptyList(), payslips = emptyList(), online = true,
    )

    /** Two taps on Send before the screen redraws: the fingerprint is asked once, or (without it) one request goes. */
    private fun doubleTapSend(settings: AppSettings, label: String): Pair<List<String>, List<String>> {
        val asked = mutableListOf<String>()
        val sent = mutableListOf<String>()
        // Neither answers: the fingerprint question stays open, or the request stays on its way.
        val actions = HrActions(sign = { what, _ -> asked += what }, save = { id, _, _, _, _, _ -> sent += id })
        compose.setContent { ErpTheme(Palettes.LIGHT) { HrScreen(oneType, today, actions, onLeave = {}, draft = HrDraft(), settings = settings) } }
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        val send = reach(compose.onNode(hasText(label) and hasClickAction())).fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { send() } }
        compose.waitForIdle()
        return asked to sent
    }

    @Test
    fun aDoubleTapOnSendWithTheFingerprintAsksOnce() {
        val (asked, sent) = doubleTapSend(fingerprintOn, "Send with your fingerprint")
        assertEquals(1, asked.size)
        assertEquals(0, sent.size)
        // Nothing is sent yet, so nothing says "Sending"; the button stays, switched off.
        absent("Sending.")
        compose.onNode(hasText("Send with your fingerprint") and hasClickAction()).assertIsNotEnabled()
    }

    /** Second review, 30 Nov: the first tap is answered at once and the draft moves on; the second sends nothing. */
    @Test
    fun aDoubleTapOnSendAnsweredAtOnceSendsOnce() {
        val sent = mutableListOf<String>()
        val saver = com.example.erp.core.Saver(com.example.erp.core.Tracer()) { _, _, _ -> com.example.erp.core.Reply.Answer(200) }
        val actions = HrActions(sign = { _, done -> done(true, null) }, save = { id, action, method, args, kinds, done -> sent += id; done(saver.save(id, action, method, args, kinds)) })
        compose.setContent { ErpTheme(Palettes.LIGHT) { HrScreen(oneType, today, actions, onLeave = {}, draft = HrDraft(), settings = leaveOn) } }
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        val send = reach(compose.onNode(hasText("Send") and hasClickAction())).fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { send() } }
        compose.waitForIdle()
        assertEquals("one leave request", 1, sent.size)
        shown("Sent.")
    }

    /** Second review, 30 Nov: a cancelled fingerprint on "Try again" uses up no time; the next tap asks again. */
    @Test
    fun aCancelledFingerprintOnTryAgainLetsTheNextTapThrough() {
        val sent = mutableListOf<String>()
        val answers = ArrayDeque(listOf<com.example.erp.core.Reply>(com.example.erp.core.Reply.NoConnection("test"), com.example.erp.core.Reply.Answer(200)))
        val saver = com.example.erp.core.Saver(com.example.erp.core.Tracer()) { _, _, _ -> answers.removeFirst() }
        val asked = mutableListOf<String>()
        val actions = HrActions(
            sign = { what, done -> asked += what; done(fingerprintMatches, if (fingerprintMatches) null else "Not signed.") },
            save = { id, action, method, args, kinds, done -> sent += id; done(saver.save(id, action, method, args, kinds)) },
        )
        compose.setContent { ErpTheme(Palettes.LIGHT) { HrScreen(oneType, today, actions, onLeave = {}, draft = HrDraft(), settings = fingerprintOn) } }
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        fingerprintMatches = false
        tap("Try again with your fingerprint")
        shown("Not signed.")
        fingerprintMatches = true
        tap("Try again with your fingerprint") // at once after the cancelled one
        shown("Sent.")
        assertEquals(3, asked.size)
        assertEquals(2, sent.size)
    }

    @Test
    fun aDoubleTapOnSendWithoutTheFingerprintSendsOnce() {
        val (asked, sent) = doubleTapSend(leaveOn, "Send")
        assertEquals(0, asked.size)
        assertEquals(1, sent.size)
    }

    /** Review, 30 Nov: the second tap of a double tap on Send lands on "Try again" once the answer is lost; it sends nothing. */
    @Test
    fun aTapOnTryAgainRightAfterTheLostAnswerSendsNothing() {
        val sent = mutableListOf<String>()
        val answers = ArrayDeque(listOf<com.example.erp.core.Reply>(com.example.erp.core.Reply.NoConnection("test"), com.example.erp.core.Reply.Answer(200)))
        val saver = com.example.erp.core.Saver(com.example.erp.core.Tracer()) { _, _, _ -> answers.removeFirst() }
        val actions = HrActions(
            sign = { what, done -> signed += what; done(true, null) },
            save = { id, action, method, args, kinds, done -> sent += id; done(saver.save(id, action, method, args, kinds)) },
        )
        compose.setContent { ErpTheme(Palettes.LIGHT) { HrScreen(oneType, today, actions, onLeave = {}, draft = HrDraft(), settings = fingerprintOn) } }
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        tap("Try again with your fingerprint") // at once: the same double tap
        assertEquals("only the first send", 1, sent.size)
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        shown("Sent.")
        assertEquals(2, sent.size)
        assertEquals(sent[0], sent[1])
    }

    @Test
    fun aRetryKeepsItsRequestIdAlsoAfterLeavingHrAndTheNextRequestGetsANewOne() {
        val facts = com.example.erp.core.HrFacts(
            me = "EMP-A", types = listOf(com.example.erp.core.LeaveType("Casual Leave", java.math.BigDecimal("4.5"))),
            requests = listOf(com.example.erp.core.LeaveRequest("LA-open", "EMP-A", "Casual Leave", today.plusDays(10), today.plusDays(11), java.math.BigDecimal(2), com.example.erp.core.LeaveState.OPEN)),
            checkIns = emptyList(), holidays = emptyList(), payslips = emptyList(), online = true,
        )
        val sent = mutableListOf<Pair<String, String>>()
        val answers = ArrayDeque(listOf<com.example.erp.core.Reply>(
            com.example.erp.core.Reply.NoConnection("test"), com.example.erp.core.Reply.Answer(200), com.example.erp.core.Reply.Answer(200),
            com.example.erp.core.Reply.NoConnection("test"), com.example.erp.core.Reply.Answer(200),
        ))
        val saver = com.example.erp.core.Saver(com.example.erp.core.Tracer()) { _, _, _ -> answers.removeFirst() }
        val actions = HrActions(
            sign = { what, done -> signed += what; done(true, null) },
            save = { id, action, method, args, kinds, done -> sent += method.substringAfterLast('.') to id; done(saver.save(id, action, method, args, kinds)) },
        )
        // Held outside HR, as the frame holds it; HR itself leaves the screen when the person goes back to More.
        val draft = HrDraft()
        var inHr by androidx.compose.runtime.mutableStateOf(true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (inHr) HrScreen(facts, today, actions, onLeave = { inHr = false }, draft = draft, settings = fingerprintOn) } }
        fun leaveAndComeBack() {
            back()
            compose.waitForIdle()
            assertEquals(false, inHr)
            inHr = true
            compose.waitForIdle()
            heading("HR")
        }

        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        shown("No connection. Nothing was sent.")
        back()
        leaveAndComeBack()
        // The unanswered request is still there, locked, and the retry carries the same ID.
        tap("Ask for leave")
        shown("This asked for 1 day.")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        shown("Sent.")
        tap("Back to HR")
        tap("Ask for leave")
        shown("Choose the kind of leave.")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        shown("Sent.")
        tap("Back to HR")

        tap("Casual Leave, 2 days")
        tap("Cancel this request")
        tap("Yes, cancel it with your fingerprint")
        shown("No connection. Nothing was sent.")
        // The button says what the sentence says (review, 1 Dec).
        shown("Try again with your fingerprint")
        absent("Yes, cancel it")
        back()
        back()
        leaveAndComeBack()
        tap("Casual Leave, 2 days")
        tap("Cancel this request")
        tap("Yes, cancel it with your fingerprint")
        shown("Cancelled.")

        assertEquals(listOf("leave_apply", "leave_apply", "leave_apply", "leave_cancel", "leave_cancel"), sent.map { it.first })
        val ids = sent.map { it.second }
        assertEquals("a retry is the same request", ids[0], ids[1])
        assertTrue("the next request is a new one", ids[2] != ids[0])
        assertEquals("a cancel retried is the same cancel", ids[3], ids[4])
        assertEquals(3, ids.toSet().size)
    }

    private val hrFacts = com.example.erp.core.HrFacts(
        me = "EMP-A", types = listOf(com.example.erp.core.LeaveType("Casual Leave", java.math.BigDecimal("4.5"))),
        requests = emptyList(), checkIns = emptyList(), holidays = emptyList(), payslips = emptyList(), online = true,
    )

    /** HR on its own, with a pretend server that gives these answers in turn; records each send's ID. */
    private fun showScripted(vararg replies: com.example.erp.core.Reply): MutableList<String> {
        val ids = mutableListOf<String>()
        val answers = ArrayDeque(replies.toList())
        val saver = com.example.erp.core.Saver(com.example.erp.core.Tracer()) { _, _, _ -> answers.removeFirst() }
        val actions = HrActions(
            sign = { what, done -> signed += what; done(true, null) },
            save = { id, action, method, args, kinds, done -> ids += id; done(saver.save(id, action, method, args, kinds)) },
        )
        compose.setContent { ErpTheme(Palettes.LIGHT) { HrScreen(hrFacts, today, actions, onLeave = {}, draft = HrDraft(), settings = fingerprintOn) } }
        return ids
    }

    @Test
    fun afterASendWithoutAnAnswerTheRequestIsLockedAndOnlyTriedAgainOrDiscarded() {
        val noAnswer = com.example.erp.core.Reply.NoConnection("test")
        val ids = showScripted(noAnswer, com.example.erp.core.Reply.Answer(200), noAnswer, com.example.erp.core.Reply.Answer(200))
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        shown("No connection. Nothing was sent.")
        // Nothing can be changed any more: no kinds, no dates, no half day, no reason, no "Send" and no "Do not send".
        for (gone in listOf("Casual Leave, 4.5 days left", com.example.erp.core.DayWords.PICK_A_DAY, "Half day", "Reason (optional)", "Send with your fingerprint", "Do not send")) absent(gone)
        shown("It may not have been sent, or it may already have arrived")
        shown("check My requests")
        checkLayout("unanswered request")
        // Leaving and opening it again keeps it locked.
        back()
        tap("Ask for leave")
        shown("This asked for 1 day.")
        org.robolectric.shadows.ShadowSystemClock.advanceBy(java.time.Duration.ofSeconds(3)) // past the retry gap
        tap("Try again with your fingerprint")
        shown("Sent.")
        assertEquals(ids[0], ids[1])

        // Again without an answer, then discarded: it says plainly what that means, and the next request is a new one.
        tap("Back to HR")
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        tap("Discard")
        shown("Discarded on this phone. The first request may already have arrived: check My requests before you ask again.")
        tap("Back to HR")
        tap("Ask for leave")
        shown("Choose the kind of leave.")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        shown("Sent.")
        assertEquals(4, ids.size)
        assertTrue(ids[2] != ids[0])
        assertTrue("after Discard the request is a new one", ids[3] != ids[2])
    }

    @Test
    fun aRefusalByTheServerIsAnAnswerSoTheFormCanBeChangedAgain() {
        val ids = showScripted(com.example.erp.core.Reply.Answer(417, message = "Leave cannot be applied for these dates."), com.example.erp.core.Reply.Answer(200))
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        tap("Send with your fingerprint")
        shown("Leave cannot be applied for these dates.")
        compose.pickDays(today, today.plusDays(1))
        tap("Send with your fingerprint")
        shown("Sent.")
        // A refused ID is not used up on the server, so it may be sent again.
        assertEquals(ids[0], ids[1])
    }

    @Test
    fun clearingTheDraftAtSignOutEmptiesTheFormAndEveryId() {
        var n = 0
        val draft = HrDraft { "req_test_id_number_${n++}" }
        draft.form = com.example.erp.core.LeaveForm("Casual Leave", today, today, reason = "Family function")
        val first = draft.requestId
        val cancel = draft.cancelId("LA-1")
        assertEquals(cancel, draft.cancelId("LA-1"))
        draft.noAnswer()
        // Locked: a change is ignored.
        draft.form = null
        assertEquals("Family function", draft.form?.reason)
        draft.clear()
        assertEquals(null, draft.form)
        assertEquals(false, draft.unanswered)
        assertTrue(draft.requestId != first)
        assertTrue(draft.cancelId("LA-1") != cancel)
        // And it can be filled again.
        draft.form = com.example.erp.core.LeaveForm("Casual Leave")
        assertEquals("Casual Leave", draft.form?.type)
    }

    @Test
    fun byDefaultOnesOwnRequestIsSentWithoutTheFingerprintAndWithItWhenTheSettingSaysSo() {
        show(settings = leaveOn)
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        absent("Send with your fingerprint")
        tap("Send")
        shown("Sent.")
        assertEquals("no fingerprint for one's own request by default (B33)", emptyList<String>(), signed)
        tap("Back to HR")
        tap("Casual Leave, 2 days")
        tap("Cancel this request")
        tap("Yes, cancel it")
        shown("Cancelled.")
        assertEquals(emptyList<String>(), signed)
        tap("Back to HR")

        settingsNow = fingerprintOn
        compose.waitForIdle()
        tap("Ask for leave")
        tap("Casual Leave, 4.5 days left")
        // Tomorrow: today already has the request sent above.
        tap(com.example.erp.core.DayWords.TOMORROW)
        tap("Send with your fingerprint")
        assertEquals(1, signed.size)
        assertTrue(signed[0], signed[0].startsWith("Ask for 1 day of Casual Leave"))
    }

    @Test
    fun askingForLeaveAndPayslipsFollowTheirSettings() {
        // Walk R14: asking for leave is Release 2, so it is off by default (B32); no "Ask for leave" is promised.
        show(settings = AppSettings.DEFAULTS.with(AppSettings.PAYSLIPS, false)!!)
        heading("HR")
        absent("Ask for leave")
        shown(LEAVE_OFF)
        absent("web")
        absent("Payslips")
        // The rest stays.
        shown("4.5 days left of 12 days.")
        shown("Festival")
    }

    @Test
    fun aCheckInNotYetApprovedIsShownAsWaitingOrAsPresentAsTheSettingSays() {
        show(settings = AppSettings.DEFAULTS)
        shown("Waiting for approval: 1")
        val waiting = compose.onNodeWithText("Present: ", substring = true).fetchSemanticsNode().config[SemanticsProperties.Text].joinToString()
        settingsNow = AppSettings.DEFAULTS.with(AppSettings.ATTENDANCE_UNAPPROVED, "present")!!
        compose.waitForIdle()
        absent("Waiting for approval")
        val present = compose.onNodeWithText("Present: ", substring = true).fetchSemanticsNode().config[SemanticsProperties.Text].joinToString()
        assertEquals(waiting.substringAfter("Present: ").substringBefore(" ").toInt() + 1, present.substringAfter("Present: ").substringBefore(" ").toInt())
    }
}
