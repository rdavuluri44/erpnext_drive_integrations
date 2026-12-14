package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SheetReview
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** b72: a whole sheet approved in one signed step (core `SheetReview`) against a pretend server, with made-up data. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class SheetScreenTest {
    @get:Rule
    val compose = createComposeRule()

    private class Call(val method: String, val args: Map<String, String?>)

    private val read = CopyOnWriteArrayList<Call>()
    private val sent = CopyOnWriteArrayList<Call>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private var held: ((Boolean, String?) -> Unit)? = null
    private var hold = false

    /** b77: the fingerprint step fails to open (it throws), after keeping its answer in [held] when [hold] is set too. */
    private var throws = false
    private var backs = 0

    private var sites = """[{"name": "SITE-A", "label": "Site A", "supervisor": false, "approver": true, "verifier": false, "shift_now": null, "assets": [],
        "shifts": [{"name": "SHIFT-DAY", "label": "Day", "start": "08:00", "end": "20:00", "attendance_date": "2026-12-01"}]}]"""

    /** Every warning field the entry page reads, plain, except those [extra] sets (a JSON object has each key once). */
    private fun plain(extra: String) = SheetReview.WARNING_FIELDS.filter { "\"$it\"" !in extra }.joinToString("") { """, "$it": null""" }

    private fun row(name: String, worker: String, mine: Boolean, revision: Int = 2, extra: String = "", warnings: String = plain(extra)) =
        """{"name": "$name", "employee_name": "$worker", "site": "SITE-A", "state": "Submitted", "attendance_date": "2026-12-01", "shift": "SHIFT-DAY",
            "attendance_status": "Present", "revision": $revision, "can_review": $mine$warnings$extra}"""

    @Volatile
    private var sheetReply: Reply? = null

    @Volatile
    private var sheetValue: String? = null

    private val sheet get() = sheetValue ?: "[" + listOf(
        row("FAE-1", "Worker One", true),
        row("FAE-2", "Worker Two", true, 5),
        // MD, option A: a warned entry is never in "Approve all"; it is decided one by one.
        row("FAE-4", "Worker Four", true, 3, """, "verification_flagged": 1, "verification_remarks": "Wrong helmet""""),
        // What this repo's `approvals` sends today: some warning fields are missing.
        row("FAE-3", "Worker Three", false, warnings = """, "location_missing": 0, "face_chosen_by": null"""),
    ).joinToString(",") + "]"

    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("sites" to sites))
            SheetReview.APPROVALS -> sheetReply ?: Reply.Answer(200, fields = mapOf("value" to sheet))
            // R8: no team request waits (a bare 404 would make Inbox's list unreadable, T9).
            com.example.erp.core.TeamDecisions.LIST -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Call(method, args)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("results" to "[]", "request_id" to args["request_id"]))
    }

    private fun results(vararg rows: String) = Reply.Answer(200, fields = mapOf("results" to rows.joinToString(",", "[", "]"), "request_id" to "x"))

    /** The fingerprint's answer: true, or false with this reason. */
    private var refuse: String? = null
    private var open by mutableStateOf(true)
    private var decided = 0
    private val opened = CopyOnWriteArrayList<String>()

    private fun show(until: String = "I have looked at every entry above") {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer()) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                if (open) SheetPage(server, { what, done ->
                    signed += what
                    if (hold) held = done
                    if (throws) throw IllegalStateException("the fingerprint step did not open")
                    if (!hold) done(refuse == null, refuse)
                }, onBack = { backs++ }, onDecided = { decided++ }, onOne = { opened += it })
            }
        }
        waitFor(until)
    }

    private fun waitFor(text: String) = compose.waitUntil(30_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    private fun approveAll() {
        tap("I have looked at every entry above")
        tap("Approve all 2 with your fingerprint")
    }

    @Test
    fun allDoneSendsOnlyMineWithRevisionsAndOneRequestId() {
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        shown("2 to approve together. 1 with a warning to decide one by one. 1 you cannot decide here; they are left out.")
        // The entry page's own warnings; a row without every warning field says they are not all known.
        shown("Flagged by the engineer: Wrong helmet")
        shown(SheetReview.WARNINGS_NOT_KNOWN)
        approveAll()
        waitFor("2 approved.")
        assertEquals(listOf("Approve 2 attendance entries: Site A"), signed)
        val call = sent.single()
        assertEquals(SheetReview.METHOD, call.method)
        assertEquals("""[{"name":"FAE-1","revision":2},{"name":"FAE-2","revision":5}]""", call.args["names"])
        assertEquals("Approve", call.args["decision"])
        assertTrue(call.args["request_id"].orEmpty().length >= 16)
        assertEquals("SITE-A", read.first { it.method == SheetReview.APPROVALS }.args["site"])
    }

    @Test
    fun partialSaysWhichWereDoneAndWhyTheOthersWereNot() {
        answers += results(
            """{"name": "FAE-1", "ok": true, "code": "done"}""",
            """{"name": "FAE-2", "ok": false, "code": "refused", "rule": "attendance_exists", "error": "Attendance exists."}""",
        )
        show()
        approveAll()
        waitFor("1 approved. 1 not approved: see why below.")
        shown("HR attendance for this worker, day and shift already exists.")
        shown("Approved.")
    }

    @Test
    fun refusalCodesOnTheScreenFollowTheCodeNotTheSentence() {
        answers += results(
            """{"name": "FAE-1", "ok": false, "code": "changed", "rule": "changed", "error": "Approved."}""",
            """{"name": "FAE-2", "ok": false, "code": "not_allowed", "error": "Approved."}""",
        )
        show()
        approveAll()
        waitFor("2 not approved: see why below.")
        shown("This changed after you opened it.")
        shown("You may not decide this one.")
        assertEquals(0, compose.onAllNodesWithText("Approved.").fetchSemanticsNodes().size)
    }

    @Test
    fun offlineNothingIsSentAndItSaysSo() {
        answers += Reply.NoConnection("no signal")
        show()
        approveAll()
        waitFor("No connection. Nothing was sent.")
        // Never queued: one try, nothing kept to send later.
        assertEquals(1, sent.size)
    }

    @Test
    fun aLostAnswerIsSentAgainWithTheSameRequestId() {
        answers += Reply.NoConnection("lost", sent = true)
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done"}""", """{"name": "FAE-2", "ok": true, "code": "done"}""")
        show()
        approveAll()
        waitFor("Try again")
        tap("Try again")
        waitFor("2 approved.")
        // Signed again for the resend; the same request.
        assertEquals(2, signed.size)
        assertEquals(2, sent.size)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
    }

    @Test
    fun aDoubleTapSignsAndSendsOnce() {
        hold = true
        show()
        tap("I have looked at every entry above")
        tap("Approve all 2 with your fingerprint")
        tap("Approve all 2 with your fingerprint")
        compose.waitForIdle()
        assertEquals(1, signed.size)
        compose.runOnIdle { held!!(true, null) }
        compose.waitUntil(30_000) { sent.isNotEmpty() }
        compose.waitForIdle()
        assertEquals(1, sent.size)
        assertFalse(compose.onAllNodesWithText("Approve all 2 with your fingerprint").fetchSemanticsNodes().isNotEmpty())
    }

    @Test
    fun aRefusedFingerprintSendsNothingAndSaysWhy() {
        refuse = "Not recognised. 4 tries left."
        show()
        approveAll()
        waitFor("Not recognised. 4 tries left.")
        assertEquals(1, signed.size)
        assertEquals(0, sent.size)
        // The button is offered again.
        refuse = null
        tap("Approve all 2 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
    }

    @Test
    fun thePageClosingWhileTheFingerprintIsAskedSendsNothing() {
        hold = true
        show()
        approveAll()
        compose.waitForIdle()
        open = false
        compose.waitForIdle()
        compose.runOnIdle { held!!(true, null) }
        compose.waitForIdle()
        assertEquals(1, signed.size)
        // b77: this could not fail before (a closed page's sending part is stopped anyway). The answer itself must be
        // dropped: no request ID is ever made for it.
        assertEquals(emptyList<Pair<String, String>>(), InboxIds.under("review_many"))
        assertEquals(0, sent.size)
    }

    @Test
    fun anEmptyOrUnreadableListIsNeverOkAndEachEntrySaysTheAppCannotTell() {
        answers += Reply.Answer(200, fields = mapOf("results" to "not a list", "request_id" to "x"))
        show()
        approveAll()
        waitFor("2 with no answer: the app cannot tell whether they were approved. Read the sheet again.")
        assertEquals(2, compose.onAllNodesWithText(SheetReview.NOT_TOLD, substring = true).fetchSemanticsNodes().size)
        // The list is read again: something may have been done.
        compose.waitUntil(30_000) { decided == 1 }
    }

    @Test
    fun aSheetThatIsNotAllowedOrDamagedIsNotNoConnection() {
        sheetReply = Reply.Answer(403, "Not permitted")
        show(SheetReview.NOT_ALLOWED)
        assertEquals(0, compose.onAllNodesWithText("No connection", substring = true).fetchSemanticsNodes().size)
        sheetReply = Reply.Answer(200, fields = mapOf("value" to """[{"name": "FAE-9"}]"""))
        tap("Read the sheet again")
        waitFor(SheetReview.DAMAGED)
        assertEquals(0, compose.onAllNodesWithText("No connection", substring = true).fetchSemanticsNodes().size)
        sheetReply = Reply.NoConnection("no signal")
        tap("Read the sheet again")
        waitFor(SheetReview.NO_CONNECTION)
    }

    @Test
    fun fortyEntriesWithThreeWarnedSendOnlyTheThirtySeven() {
        sheetValue = "[" + List(40) { i ->
            when (i) {
                3 -> row("FAE-$i", "Worker $i", true, extra = """, "verification_flagged": 1""")
                17 -> row("FAE-$i", "Worker $i", true, extra = """, "location_missing": 1""")
                29 -> row("FAE-$i", "Worker $i", true, warnings = """, "location_missing": 0""")
                else -> row("FAE-$i", "Worker $i", true)
            }
        }.joinToString(",") + "]"
        show()
        shown("37 to approve together. 3 with a warning to decide one by one.")
        tap("I have looked at every entry above")
        tap("Approve all 37 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals(listOf("Approve 37 attendance entries: Site A"), signed)
        val names = sent.single().args["names"].orEmpty()
        assertEquals(37, names.count { it == '{' })
        for (w in listOf("FAE-3\"", "FAE-17\"", "FAE-29\"")) assertFalse(w, w in names)
    }

    @Test
    fun aWarnedEntryOpensOnItsOwnPage() {
        show()
        shown("Decide these one by one")
        shown("Flagged by the engineer: Wrong helmet")
        tap("Open Worker Four")
        assertEquals(listOf("FAE-4"), opened)
        assertEquals(0, sent.size)
    }

    @Test
    fun whenEveryEntryIsWarnedThereIsNoApproveAll() {
        sheetValue = "[" + row("FAE-1", "Worker One", true, warnings = "") + "," + row("FAE-2", "Worker Two", true, extra = """, "other_team_mark": 1""") + "]"
        show("Decide these one by one")
        shown("2 with a warning to decide one by one.")
        assertEquals(0, compose.onAllNodesWithText("Approve all", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText("I have looked at every entry above").fetchSemanticsNodes().size)
    }

    @Test
    fun aFingerprintStepThatFailsToOpenFreesThePageAndSendsNothing() {
        throws = true
        show()
        approveAll()
        waitFor(FINGERPRINT_NOT_OPENED)
        assertEquals(0, sent.size)
        // Freed: the next tap asks again, and that one is sent once.
        throws = false
        tap("Approve all 2 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals(2, signed.size)
    }

    @Test
    fun anAnswerThatComesAfterTheStepFailedSendsNothing() {
        hold = true
        throws = true
        show()
        approveAll()
        waitFor(FINGERPRINT_NOT_OPENED)
        // A late "yes" from the question that failed never sends: no decision goes without its own fingerprint.
        compose.runOnIdle { held!!(true, null) }
        compose.waitForIdle()
        assertEquals(emptyList<Pair<String, String>>(), InboxIds.under("review_many"))
        assertEquals(0, sent.size)
        shown(FINGERPRINT_NOT_OPENED)
    }

    /** b77: a page that goes while its question is open closes it, so the app's "a question is open" never stays set. */
    @Test
    fun thePageGoingClosesItsOpenQuestionOnly() {
        var closes = 0
        FingerprintQuestion.close = { closes++ }
        try {
            hold = true
            show()
            approveAll()
            compose.waitForIdle()
            open = false
            compose.waitForIdle()
            assertEquals(1, closes)
            // Not asking: going away closes nothing.
            hold = false
            open = true
            waitFor("I have looked at every entry above")
            open = false
            compose.waitForIdle()
            assertEquals(1, closes)
        } finally {
            FingerprintQuestion.close = {}
        }
    }

    @Test
    fun aFingerprintQuestionThatNeverAnswersDoesNotHoldThePage() {
        hold = true
        show()
        approveAll()
        compose.waitForIdle()
        assertEquals(1, signed.size)
        // Back works while the question is open; the page then goes and its late answer sends nothing.
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitUntil(30_000) { backs == 1 }
        open = false
        compose.waitForIdle()
        compose.runOnIdle { held!!(true, null) }
        compose.waitForIdle()
        assertEquals(emptyList<Pair<String, String>>(), InboxIds.under("review_many"))
        assertEquals(0, sent.size)
    }

    /** b80 (cleanup 3.52 c): with two sites, "Choose another site" goes back to the choice; with one there is no such button. */
    @Test
    fun withTwoSitesAnotherIsChosenOnThePage() {
        sites = sites.replace("}]}]", """}]}, {"name": "SITE-B", "label": "Site B", "supervisor": false, "approver": true, "verifier": false, "shift_now": null, "assets": [], "shifts": []}]""")
        show(until = "Site B")
        tap("Site A")
        waitFor("I have looked at every entry above")
        tap("Choose another site")
        waitFor("Site B")
        tap("Site B")
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS && it.args["site"] == "SITE-B" } == 1 }
        assertEquals(0, sent.size)
    }

    /** b82: a trouble sentence of Site A (a refused fingerprint) is gone once another site is chosen. */
    @Test
    fun anotherSiteDropsTheFirstSitesTrouble() {
        sites = sites.replace("}]}]", """}]}, {"name": "SITE-B", "label": "Site B", "supervisor": false, "approver": true, "verifier": false, "shift_now": null, "assets": [], "shifts": []}]""")
        refuse = "Not recognised. 4 tries left."
        show(until = "Site B")
        tap("Site A")
        waitFor("I have looked at every entry above")
        approveAll()
        waitFor("Not recognised. 4 tries left.")
        tap("Choose another site")
        waitFor("Site B")
        tap("Site B")
        waitFor("I have looked at every entry above")
        assertEquals(0, compose.onAllNodesWithText("Not recognised", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, sent.size)
    }

    @Test
    fun withOneSiteThereIsNoOtherSiteButton() {
        show()
        assertEquals(0, compose.onAllNodesWithText("Choose another site").fetchSemanticsNodes().size)
    }
}
