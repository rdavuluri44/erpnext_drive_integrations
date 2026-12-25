package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasScrollAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performSemanticsAction
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Approvals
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

/** b72, P315: a whole sheet decided in one signed step (core `SheetReview`) against a pretend server, with made-up data. */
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

    /** Site B's sheet, when set; and a gate that holds Site A's readings until it opens. */
    @Volatile
    private var siteB: String? = null

    @Volatile
    private var gateA: java.util.concurrent.CountDownLatch? = null

    private val sheet get() = sheetValue ?: "[" + listOf(
        row("FAE-1", "Worker One", true),
        row("FAE-2", "Worker Two", true, 5),
        // P332: a warned entry is rejected here or approved on its own page, never approved in the step.
        row("FAE-4", "Worker Four", true, 3, """, "verification_flagged": 1, "verification_remarks": "Wrong helmet""""),
        // What this repo's `approvals` sends today: some warning fields are missing.
        row("FAE-3", "Worker Three", false, warnings = """, "location_missing": 0, "face_chosen_by": null"""),
    ).joinToString(",") + "]"

    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            ServerAttendance.BOOTSTRAP -> Reply.Answer(200, fields = mapOf("sites" to sites))
            SheetReview.APPROVALS -> {
                if (args["site"] == "SITE-A") gateA?.await(30, java.util.concurrent.TimeUnit.SECONDS)
                val b = siteB?.takeIf { args["site"] == "SITE-B" }
                sheetReply ?: Reply.Answer(200, fields = mapOf("value" to (b ?: sheet)))
            }
            // R8: no team request waits (a bare 404 would make Inbox's list unreadable, T9).
            com.example.erp.core.TeamDecisions.LIST -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            // P319: a lost answer is asked about: the request never arrived.
            com.example.erp.core.Requests.STATUS -> {
                if (read.count { it.method == method } > 1) gateFirst?.await(30, java.util.concurrent.TimeUnit.SECONDS)
                status ?: Reply.Answer(200, fields = mapOf("request_id" to args["request_id"], "received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]"))
            }
            else -> Reply.Answer(404)
        }
    }

    /** P319: what `request_status` answers; null: never received. */
    @Volatile
    private var status: Reply? = null

    /** P319: set, the reading of a lost step's first answer (the second `request_status`) waits here. */
    @Volatile
    private var gateFirst: java.util.concurrent.CountDownLatch? = null

    /** P319: set, a send waits here for its answer. */
    @Volatile
    private var gate: java.util.concurrent.CountDownLatch? = null

    private val writer = Transport { method, args, _ ->
        sent += Call(method, args)
        gate?.await(30, java.util.concurrent.TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("results" to "[]", "request_id" to args["request_id"]))
    }

    private fun results(vararg rows: String) = Reply.Answer(200, fields = mapOf("results" to rows.joinToString(",", "[", "]"), "request_id" to "x"))

    /** The fingerprint's answer: true, or false with this reason. */
    private var refuse: String? = null
    private var open by mutableStateOf(true)
    private var decided = 0
    private val opened = CopyOnWriteArrayList<String>()
    private val choices = SheetHeld()

    /** Back from a worker's own page: the sheet comes on the screen again and reads anew. */
    private fun backToTheSheet() {
        // As in the app, where Back is on the worker's page: the sheet has left the screen first.
        compose.waitUntil(30_000) { compose.onAllNodesWithText("Approve a site's attendance").fetchSemanticsNodes().isEmpty() }
        val reads = read.count { it.method == SheetReview.APPROVALS }
        open = true
        // Set from the test, not by a tap: Compose learns of it only here. The wait below asks nothing of the screen, so without
        // this line the sheet is never drawn again and never reads.
        compose.waitForIdle()
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS } > reads }
        waitFor("Look at these first")
    }

    private fun show(until: String = "Ready to approve") {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer()) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                if (open) SheetPage(server, choices, { what, done ->
                    signed += what
                    if (hold) held = done
                    if (throws) throw IllegalStateException("the fingerprint step did not open")
                    if (!hold) done(refuse == null, refuse)
                }, onBack = { backs++ }, onDecided = { decided++ }, onOne = {
                    opened += it
                    open = false // as Inbox does: the worker's own page takes the sheet off the screen
                })
            }
        }
        waitFor(until)
    }

    private fun waitFor(text: String) = compose.waitUntil(30_000) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) = reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    /** One exact button (the [index]-th of several with these words, warned rows first). */
    private fun press(label: String, index: Int = 0) {
        val node = compose.onAllNodes(hasText(label) and hasClickAction())[index]
        reach(node).performClick()
        compose.waitForIdle()
    }

    /** S22: the list scrolled to its end. */
    private fun toEnd() {
        val lists = compose.onAllNodes(hasScrollAction())
        for (i in lists.fetchSemanticsNodes().indices) lists[i].performSemanticsAction(SemanticsActions.ScrollBy) { it(0f, 1_000_000f) }
        compose.waitForIdle()
    }

    private fun button(label: String) = compose.onNode(hasText(label) and hasClickAction())

    /** The usual sheet: the end seen, then the main button; Worker Four (warned) is left alone and not sent. */
    private fun approveAll() {
        toEnd()
        tap("Approve 2 with your fingerprint")
    }

    private fun none(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    @Test
    fun allDoneSendsEachWithItsDecisionAndOneRequestId() {
        answers += results(
            """{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""",
        )
        show()
        shown("2 ready")
        shown("1 to look at")
        shown("Look at these first")
        // The entry page's own warnings; a row I may not decide says so.
        shown("Flagged by the engineer: Wrong helmet")
        shown("You cannot decide this one here.")
        // P332: why there is no Approve, and the way to the worker's own page.
        shown(SheetReview.ON_ITS_OWN_PLAIN)
        shown("Open Worker Four")
        none("Not chosen yet")
        assertEquals(0, compose.onAllNodes(hasText("Approve") and hasClickAction()).fetchSemanticsNodes().size)
        approveAll()
        waitFor("Done: 2 approved.")
        // S19: the warned worker still waits: said, with the way to the own page.
        shown("1 to approve on its own: open it below.")
        assertEquals(listOf("Site A: approve 2"), signed)
        val call = sent.single()
        assertEquals(SheetReview.METHOD, call.method)
        assertEquals(
            """[{"name":"FAE-1","revision":2,"decision":"Approve"},{"name":"FAE-2","revision":5,"decision":"Approve"}]""",
            call.args["names"],
        )
        assertFalse("decision" in call.args)
        assertTrue(call.args["request_id"].orEmpty().length >= 16)
        assertEquals("SITE-A", read.first { it.method == SheetReview.APPROVALS }.args["site"])
        shown("Back to the Inbox")
        tap("Open Worker Four")
        assertEquals(listOf("FAE-4"), opened)
    }

    /** P315: a Reject button per row; Undo puts it back; the question names the rejected workers. */
    @Test
    fun rejectInTheRowUndoAndTheQuestionNamesTheRejected() {
        answers += results(
            """{"name": "FAE-1", "ok": true, "code": "done", "state": "Rejected"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""",
            """{"name": "FAE-4", "ok": false, "code": "changed", "decided_by_name": "Lead One", "decided_at": "2026-12-01 09:05:00"}""",
        )
        show()
        press("Reject", 1) // Worker One, a ready row
        shown("Will be rejected")
        shown(SheetReview.REJECT_FINAL)
        press("Undo")
        none("Will be rejected")
        none(SheetReview.REJECT_FINAL)
        press("Reject", 1)
        press("Reject", 0) // Worker Four, the warned row
        toEnd()
        tap("Approve 1, reject 2, with your fingerprint")
        waitFor("Done: 1 approved, 1 rejected.")
        shown("1 not decided: see why below.")
        assertEquals(listOf("Site A: approve 1, reject 2 (Worker One, Worker Four)"), signed)
        assertEquals(
            """[{"name":"FAE-1","revision":2,"decision":"Reject"},{"name":"FAE-2","revision":5,"decision":"Approve"},{"name":"FAE-4","revision":3,"decision":"Reject"}]""",
            sent.single().args["names"],
        )
        shown("Rejected.")
        shown("Already decided by Lead One on")
    }

    /** S12, S22 (owner, 20 Dec 2026): the button waits, saying why, until the end was seen; no warned one is ever sent as approved. */
    @Test
    fun fortyEntriesTheButtonWaitsWithItsReasonsInWords() {
        sheetValue = "[" + List(40) { i ->
            when (i) {
                3 -> row("FAE-$i", "Worker $i", true, extra = """, "verification_flagged": 1""")
                17 -> row("FAE-$i", "Worker $i", true, extra = """, "location_missing": 1""")
                29 -> row("FAE-$i", "Worker $i", true, warnings = """, "location_missing": 0""")
                else -> row("FAE-$i", "Worker $i", true)
            }
        }.joinToString(",") + "]"
        show()
        shown("37 ready")
        shown("2 to look at")
        shown(SheetReview.SCROLL_FIRST)
        none("Choose Approve or Reject")
        button("Approve 37 with your fingerprint").assertIsNotEnabled()
        toEnd()
        none(SheetReview.SCROLL_FIRST)
        button("Approve 37 with your fingerprint").assertIsEnabled()
        tap("Approve 37 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals(listOf("Site A: approve 37"), signed)
        val names = sent.single().args["names"].orEmpty()
        assertEquals(37, names.count { it == '{' })
        // Two with a warning, and one whose warnings could not all be read: approved on their own page, never sent here.
        for (n in listOf(3, 17, 29)) assertFalse("FAE-$n", "\"FAE-$n\"" in names)
    }

    @Test
    fun partialSaysWhichWereDoneAndWhyTheOthersWereNot() {
        answers += results(
            """{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""",
            """{"name": "FAE-2", "ok": false, "code": "refused", "rule": "attendance_exists", "error": "Attendance exists."}""",
        )
        show()
        approveAll()
        waitFor("Done: 1 approved.")
        shown("1 not decided: see why below.")
        shown("HR attendance for this worker, day and shift already exists.")
        assertEquals(1, compose.onAllNodesWithText("Approved.").fetchSemanticsNodes().size)
    }

    @Test
    fun refusalCodesOnTheScreenFollowTheCodeNotTheSentence() {
        answers += results(
            """{"name": "FAE-1", "ok": false, "code": "changed", "rule": "changed", "error": "Approved."}""",
            """{"name": "FAE-2", "ok": false, "code": "not_allowed", "error": "Approved."}""",
        )
        show()
        approveAll()
        waitFor("2 not decided: see why below.")
        none("Done:")
        shown("This changed after you opened it.")
        assertEquals(1, compose.onAllNodesWithText("You may not decide this one.", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText("Approved.").fetchSemanticsNodes().size)
    }

    /** The owner's agent, 20 Dec 2026: the site goes with the list; workers of another site refuse it whole, said in words. */
    @Test
    fun aListWithAnotherSitesWorkerIsRefusedInWords() {
        answers += Reply.Answer(417, "This list has workers from another site.", mapOf("code" to "mixed_sites"))
        show()
        approveAll()
        waitFor(SheetReview.MIXED_SITES)
        assertEquals("SITE-A", sent.single().args["site"])
        none("Approved.")
        none("Try again")
        // In the sentence and on its button.
        button("Read the sheet again").assertExists()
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
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        approveAll()
        waitFor("Try again")
        tap("Try again")
        waitFor("Done: 2 approved.")
        // Signed again for the resend; the same request.
        assertEquals(2, signed.size)
        assertEquals(2, sent.size)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
        assertEquals(sent[0].args["names"], sent[1].args["names"])
    }

    /** P319 (Opus review): a busy sheet the phone could not keep goes again by itself from the page: the same request, no new fingerprint. */
    @Test
    fun aBusySheetIsSentAgainByThePageItself() {
        answers += Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"))
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        approveAll()
        waitFor(com.example.erp.core.SignedDecision.BUSY_AGAIN)
        assertEquals(0, compose.onAllNodesWithText("Try again").fetchSemanticsNodes().size)
        compose.waitForIdle()
        assertEquals("nothing before the app's pass", 1, sent.size)
        passNow()
        waitFor("2 approved.")
        assertEquals(2, sent.size)
        assertEquals("the same request", sent[0].args, sent[1].args)
        assertEquals("one fingerprint", 1, signed.size)
    }

    /** P319 (Opus): while the page sends a busy sheet again, its answer comes first: the sheet cannot be read again meanwhile. */
    @Test
    fun theSheetIsNotReadAgainWhileItIsBeingSent() {
        answers += Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"))
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        approveAll()
        waitFor(com.example.erp.core.SignedDecision.BUSY_AGAIN)
        shown("Read the sheet again")
        val answer = java.util.concurrent.CountDownLatch(1)
        gate = answer
        try {
            passNow()
            compose.waitUntil(30_000) { sent.size == 2 }
            compose.waitForIdle()
            assertEquals(0, compose.onAllNodesWithText("Read the sheet again").fetchSemanticsNodes().size)
        } finally {
            answer.countDown()
        }
        waitFor("2 approved.")
        shown("Read the sheet again")
    }

    private fun lostSheetThatArrived(found: String) {
        answers += Reply.NoConnection("lost", sent = true)
        status = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90", "found" to found))
        show()
        approveAll()
    }

    /** P319 (Opus): a lost sheet answer that had arrived still says, entry by entry, what was approved and what was not. */
    @Test
    fun aLostSheetThatArrivedShowsItsResultPerEntry() {
        lostSheetThatArrived("""[{"what": "call", "method": "review_many", "answer": [{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"},
            {"name": "FAE-2", "ok": false, "code": "review_one_by_one", "rule": "review_one_by_one", "skipped": true}]}]""")
        waitFor("Done: 1 approved.")
        shown("2 to approve on their own: open each below.") // Worker Two, and Worker Four, left alone (S19)
        shown("Open Worker Two")
        assertEquals("nothing sent again", 1, sent.size)
        compose.waitUntil(30_000) { decided == 1 }
    }

    /** P319 (Opus): without a first answer that can be read it says only that it arrived. */
    @Test
    fun aLostSheetThatArrivedWithoutAReadableAnswerSaysSo() {
        lostSheetThatArrived("[]")
        waitFor(com.example.erp.core.Approvals.ARRIVED)
        compose.waitForIdle()
        assertEquals(1, sent.size)
        assertEquals(0, compose.onAllNodesWithText("Try again").fetchSemanticsNodes().size)
        shown("Read the sheet again")
    }

    /** Review of 01efc87d9: the late first answer of Site A's lost step is never shown under Site B, chosen meanwhile. */
    @Test
    fun aLateFirstAnswerOfTheFirstSiteIsNeverShownForTheNext() {
        sites = twoSites
        siteB = "[" + row("FAE-B1", "Worker Bee", true) + "]"
        answers += Reply.NoConnection("lost", sent = true)
        status = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90", "found" to """[{"what": "call", "method": "review_many", "answer": [
            {"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}, {"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}]}]"""))
        val first = java.util.concurrent.CountDownLatch(1)
        gateFirst = first
        try {
            show(until = "Site B")
            tap("Site A")
            waitFor("Ready to approve")
            approveAll()
            compose.waitUntil(30_000) { read.count { it.method == com.example.erp.core.Requests.STATUS } == 2 }
            tap("Read the sheet again")
            waitFor("Ready to approve")
            tap("Choose another site")
            waitFor("Choose a site")
            tap("Site B")
            waitFor("Worker Bee")
        } finally {
            first.countDown()
        }
        compose.waitUntil(30_000) { decided == 1 } // the Inbox behind it is still read again
        compose.waitForIdle()
        none("Done:")
        none("to approve on")
        shown("Worker Bee")
        button("Approve 1 with your fingerprint").assertExists()
    }

    /** Review of 01efc87d9: a kept step belongs to the outbox with its ID; signed again after that one ended, it is a new request. */
    @Test
    fun aKeptStepSignedAgainAfterItEndedIsANewRequest() {
        answers += Reply.NoConnection("no signal", kept = true)
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        approveAll()
        // This page's phone holds nothing (any more): the refused step ended, and the page reads the sheet again by itself.
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS } == 2 }
        waitFor("Ready to approve")
        none(com.example.erp.core.SignedDecision.noAnswer())
        assertEquals("the outbox has it", emptyList<Pair<String, String>>(), InboxIds.under("review_many"))
        approveAll()
        waitFor("Done: 2 approved.")
        assertEquals(2, signed.size)
        assertEquals("the same decisions", sent[0].args["names"], sent[1].args["names"])
        assertTrue("a new request", sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    /** SD21: right after sending without an answer: the sentence, and the way back as on the other pages. */
    @Test
    fun aSheetJustSentWithoutAnAnswer_hasTheWayBack() = whileHeld(com.example.erp.core.AdminLists.LIFT, mapOf("name" to "another change")) { _ ->
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        show()
        approveAll()
        compose.waitUntil(30_000) { sent.size == 1 }
        val kept = sent.single()
        assertTrue(OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).keepDecision(SheetReview.METHOD, kept.args, kept.args["request_id"]!!, "a.b"))
        waitFor("Back to the Inbox")
        assertEquals(1, compose.onAllNodesWithText(com.example.erp.core.SignedDecision.noAnswer()).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText("Read the sheet again").fetchSemanticsNodes().size)
        tap("Back to the Inbox")
    }

    /** P319 (Opus): a server that sets attendance to 0 hours: a busy sheet is not kept and never sent again by itself; it is read again. */
    @Test
    fun aBusySheetOfAKindWithNoHoursIsNeverSentAgainByItself() {
        answers += Reply.Answer(409, com.example.erp.core.SignedDecision.BUSY_NOT_KEPT, mapOf("code" to com.example.erp.core.SignedDecision.BUSY_NOT_KEPT_CODE))
        show()
        approveAll()
        waitFor(com.example.erp.core.SignedDecision.BUSY_NOT_KEPT)
        assertEquals(0, compose.onAllNodesWithText("Try again").fetchSemanticsNodes().size)
        passNow()
        compose.waitForIdle()
        assertEquals(1, sent.size)
        tap("Read the sheet again")
        waitFor("Ready to approve")
        approveAll()
        compose.waitUntil(30_000) { sent.size == 2 }
        assertEquals("a new fingerprint", 2, signed.size)
        assertTrue("a new request", sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    @Test
    fun aDoubleTapSignsAndSendsOnce() {
        hold = true
        show()
        toEnd()
        tap("Approve 2 with your fingerprint")
        tap("Approve 2 with your fingerprint")
        compose.waitForIdle()
        assertEquals(1, signed.size)
        compose.runOnIdle { held!!(true, null) }
        compose.waitUntil(30_000) { sent.isNotEmpty() }
        compose.waitForIdle()
        assertEquals(1, sent.size)
        assertFalse(compose.onAllNodesWithText("Approve 2 with your fingerprint").fetchSemanticsNodes().isNotEmpty())
    }

    @Test
    fun aRefusedFingerprintSendsNothingSaysWhyAndKeepsTheChoices() {
        refuse = "Not recognised. 4 tries left."
        show()
        press("Reject", 1)
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        waitFor("Not recognised. 4 tries left.")
        shown(SheetReview.CHOICES_KEPT)
        assertEquals(1, signed.size)
        assertEquals(0, sent.size)
        // The choices stay; the button is offered again.
        shown("Will be rejected")
        refuse = null
        tap("Approve 1, reject 1, with your fingerprint")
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
        // b77: the answer itself must be dropped: no request ID is ever made for it.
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

    /** P332: a warned worker is approved on the own page only, opened from the row; opening it decides and sends nothing. */
    @Test
    fun aWarnedWorkerOpensOnItsOwnPageAndIsNeverApprovedInTheStep() {
        show()
        tap("Open Worker Four")
        assertEquals(listOf("FAE-4"), opened)
        assertEquals(0, signed.size)
        assertEquals(0, sent.size)
        backToTheSheet()
        approveAll()
        compose.waitUntil(30_000) { sent.size == 1 }
        assertFalse("FAE-4" in sent.single().args["names"].orEmpty())
    }

    /** P215, P313: the server approves these only on their own: their own page, never in the step. */
    @Test
    fun outsideEveryZoneOrCheckedOutAwayOpensOnItsOwnPage() {
        sheetValue = "[" + listOf(
            row("FAE-1", "Worker One", true),
            row("FAE-5", "Worker Five", true, extra = """, "outside_zones": 1"""),
            row("FAE-6", "Worker Six", true, extra = """, "checkout_outside_fence": 1"""),
        ).joinToString(",") + "]"
        show()
        shown("Approve these on their own page")
        shown("The company system approves these one at a time.")
        tap("Open Worker Six")
        assertEquals(listOf("FAE-6"), opened)
        open = true
        waitFor("Ready to approve")
        toEnd()
        tap("Approve 1 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals("""[{"name":"FAE-1","revision":2,"decision":"Approve"}]""", sent.single().args["names"])
    }

    /** S18: a Reject the server did not do stays chosen when the sheet is read again; the worker never reads "Will be approved". */
    @Test
    fun aRejectTheServerRefusedStaysChosen() {
        answers += results("""{"name": "FAE-1", "ok": false, "code": "refused", "rule": "not_ready"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        press("Reject", 1)
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        waitFor("1 not decided: see why below.")
        tap("Read the sheet again")
        waitFor("Ready to approve")
        shown("Will be rejected")
    }

    /** S19: a Reject whose entry changed is not sent and, after the step, never told as one to approve; its page opens from there. */
    @Test
    fun aChangedRejectIsNotAnApprovalAfterTheStep() {
        answers += results("""{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        press("Reject", 1)
        tap("Open Worker Four")
        sheetValue = sheet.replace(row("FAE-1", "Worker One", true), row("FAE-1", "Worker One", true, 3))
        backToTheSheet()
        shown(Approvals.CHANGED)
        // Only Worker Four's card asks for an approval.
        assertEquals(1, compose.onAllNodesWithText(SheetReview.ON_ITS_OWN_PLAIN).fetchSemanticsNodes().size)
        toEnd()
        tap("Approve 1 with your fingerprint")
        waitFor("1 not decided: see why below.")
        shown("1 to approve on its own: open it below.")
        shown(Approvals.CHANGED)
        assertEquals(1, compose.onAllNodesWithText(SheetReview.ON_ITS_OWN_PLAIN).fetchSemanticsNodes().size)
        tap("Open Worker One")
        assertEquals(listOf("FAE-4", "FAE-1"), opened)
    }

    /** S20: someone else decided the rejected worker: named with the sentence, until the next step was answered. */
    @Test
    fun aRejectedWorkerWhoLeftTheListIsNamedUntilTheNextStep() {
        show()
        press("Reject", 1)
        tap("Open Worker Four")
        sheetValue = sheet.replace(row("FAE-1", "Worker One", true) + ",", "")
        backToTheSheet()
        shown("Worker One")
        shown(Approvals.CHANGED)
        toEnd()
        tap("Approve 1 with your fingerprint")
        waitFor("Read the sheet again")
        tap("Read the sheet again")
        waitFor("Ready to approve")
        none(Approvals.CHANGED)
        none("Worker One")
    }

    /** S20: after a lost answer the entry may be gone by this person's own Reject: never "nothing was decided". */
    @Test
    fun aRejectSentWithoutAnAnswerIsNotCalledSomeoneElses() {
        answers += Reply.NoConnection("timeout", sent = true)
        show()
        press("Reject", 1)
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        waitFor("Try again")
        sheetValue = "[" + row("FAE-4", "Worker Four", true, 3, """, "verification_flagged": 1""") + "]"
        tap("Read the sheet again")
        waitFor("Look at these first")
        none(Approvals.CHANGED)
    }

    /** S20: an alert opened its page while the step was on its way: its answer is not seen, and its own Reject is never "nothing was decided". */
    @Test
    fun aRejectWhoseAnswerWasNotSeenIsNotCalledSomeoneElses() {
        val gate = java.util.concurrent.CountDownLatch(1)
        this.gate = gate
        show()
        press("Reject", 1)
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        // The first reading comes before the server is through: still listed. The next one no longer has the worker.
        for (left in listOf(sheet, sheet.replace(row("FAE-1", "Worker One", true) + ",", ""))) {
            open = false
            sheetValue = left
            backToTheSheet()
            none(Approvals.CHANGED)
            gate.countDown()
        }
        none("Worker One")
    }

    /** S20: the step was refused whole, so nothing was decided: a rejected worker gone from the list later is still named. */
    @Test
    fun aRejectOfARefusedStepIsStillNamed() {
        answers += Reply.Answer(417, "This list has workers from another site.", mapOf("code" to "mixed_sites"))
        show()
        press("Reject", 1)
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        waitFor(SheetReview.MIXED_SITES)
        sheetValue = sheet.replace(row("FAE-1", "Worker One", true) + ",", "")
        press("Read the sheet again")
        waitFor("Ready to approve")
        shown("Worker One")
        shown(Approvals.CHANGED)
    }

    /** The phone's own outbox for one test, open and empty. */
    private fun withOutbox(block: (OutboxStore) -> Unit) {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "pm@example.com" } }
        try {
            block(box)
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /**
     * S21: Worker One, who has no warning, rejected from the Inbox's list without signal; the sheet is open and was seen
     * to its end; then the server refuses for good and the phone stops keeping it. Never "Will be approved".
     */
    @Test
    fun aKeptRejectOfACleanWorkerThatEndsIsNotApprovedByTheStep() = withOutbox { box ->
        assertTrue(box.keepDecision(Approvals.REVIEW, mapOf("name" to "FAE-1", "decision" to "Reject", "revision" to "2", "request_id" to "req-0"), "req-0", "eyJ1Ijoi.MEUCIQ"))
        show()
        shown(com.example.erp.core.SignedDecision.KEPT)
        toEnd()
        button("Approve 1 with your fingerprint").assertIsEnabled()
        box.forget() // no new reading of the sheet
        compose.waitUntil(30_000) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.KEPT).fetchSemanticsNodes().isEmpty() }
        assertEquals(1, compose.onAllNodesWithText("Will be approved").fetchSemanticsNodes().size)
        assertEquals(2, compose.onAllNodesWithText(SheetReview.ON_ITS_OWN_PLAIN).fetchSemanticsNodes().size)
        toEnd()
        tap("Approve 1 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals("""[{"name":"FAE-2","revision":5,"decision":"Approve"}]""", sent.single().args["names"])
    }

    /** S21: this site's whole step is still kept: said, nothing to decide; once it ended the list is read again and its Reject is no approval. */
    @Test
    fun aStepKeptOnThePhoneOffersNoButtonUntilItEnded() = withOutbox { box ->
        val names = """[{"name":"FAE-1","revision":2,"decision":"Reject"},{"name":"FAE-2","revision":5,"decision":"Approve"}]"""
        assertTrue(box.keepDecision(SheetReview.METHOD, mapOf("names" to names, "site" to "SITE-A", "request_id" to "req-0"), "req-0", "eyJ1Ijoi.MEUCIQ"))
        show(until = com.example.erp.core.SignedDecision.noAnswer())
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS } == 1 }
        compose.waitForIdle()
        none("Will be")
        none("with your fingerprint")
        none("Back to the Inbox") // only right after sending (SD21)
        box.forget()
        waitFor("Ready to approve")
        assertEquals(2, read.count { it.method == SheetReview.APPROVALS })
        assertEquals(1, compose.onAllNodesWithText("Will be approved").fetchSemanticsNodes().size)
        toEnd()
        button("Approve 1 with your fingerprint").assertIsEnabled()
    }

    @Test
    fun whenEveryEntryIsWarnedThereIsNothingToSendUntilOneIsRejected() {
        sheetValue = "[" + row("FAE-1", "Worker One", true, extra = """, "location_missing": 1""") + "," + row("FAE-2", "Worker Two", true, extra = """, "other_team_mark": 1""") + "]"
        show("Look at these first")
        none("ready")
        none("with your fingerprint")
        press("Reject")
        press("Reject")
        toEnd()
        tap("Reject 2 with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals(listOf("Site A: reject 2 (Worker One, Worker Two)"), signed)
    }

    /** P315 (owner): a photo flag per row; the photo only on request; it never changes a choice. */
    @Test
    fun aRowWithAPhotoShowsItOnRequest() {
        sheetValue = "[" + row("FAE-1", "Worker One", true, extra = """, "has_photo": 1""") + "," + row("FAE-2", "Worker Two", true) + "]"
        show()
        assertEquals(1, compose.onAllNodesWithText("Show the photo").fetchSemanticsNodes().size)
        tap("Show the photo")
        // The pretend server has no picture: asked, and said in words.
        waitFor("The photo could not be loaded.")
        none("Will be rejected")
        assertEquals(2, compose.onAllNodesWithText("Will be approved").fetchSemanticsNodes().size)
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
        tap("Approve 2 with your fingerprint")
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
            waitFor("Ready to approve")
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

    /** Review of 1e3313e56: a lost answer to a mixed sheet is sent again unchanged, with the same request ID. */
    @Test
    fun aLostAnswerToAMixedSheetIsSentAgainTheSame() {
        answers += Reply.NoConnection("lost", sent = true)
        answers += results(
            """{"name": "FAE-1", "ok": true, "code": "done", "state": "Rejected"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""",
            """{"name": "FAE-4", "ok": true, "code": "done", "state": "Rejected"}""",
        )
        show()
        press("Reject", 1) // Worker One, a ready row
        press("Reject", 0) // Worker Four, the warned row
        toEnd()
        tap("Approve 1, reject 2, with your fingerprint")
        waitFor("Try again")
        tap("Try again")
        waitFor("Done: 1 approved, 2 rejected.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
        assertEquals(
            """[{"name":"FAE-1","revision":2,"decision":"Reject"},{"name":"FAE-2","revision":5,"decision":"Approve"},{"name":"FAE-4","revision":3,"decision":"Reject"}]""",
            sent[1].args["names"],
        )
        assertEquals(sent[0].args["names"], sent[1].args["names"])
    }

    /** S17, S20 (P319 with P315): a lost step that had arrived says each decision's own result; its Reject is never called someone else's. */
    @Test
    fun aLostMixedStepThatArrivedSaysBothResults() {
        answers += Reply.NoConnection("lost", sent = true)
        status = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90", "found" to """[{"what": "call", "method": "review_many", "answer": [
            {"name": "FAE-1", "ok": true, "code": "done", "state": "Rejected"}, {"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}]}]"""))
        show()
        press("Reject", 1)
        toEnd()
        sheetValue = sheet.replace(row("FAE-1", "Worker One", true) + ",", "").replace(row("FAE-2", "Worker Two", true, 5) + ",", "")
        tap("Approve 1, reject 1, with your fingerprint")
        waitFor("Done: 1 approved, 1 rejected.")
        shown("Rejected.")
        assertEquals("nothing sent again", 1, sent.size)
        press("Read the sheet again")
        waitFor("Look at these first")
        none(Approvals.CHANGED)
        none("Worker One")
    }

    /** SD17 with S21: a busy step is kept while it is sent; the list read again meanwhile no longer has its workers, the answer still names them. */
    @Test
    fun aStepKeptWhileItIsSentStillNamesItsWorkers() = withOutbox { box ->
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Rejected"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        val answer = java.util.concurrent.CountDownLatch(1)
        gate = answer
        try {
            show()
            press("Reject", 1)
            toEnd()
            tap("Approve 1, reject 1, with your fingerprint")
            compose.waitUntil(30_000) { sent.size == 1 }
            val args = sent.single().args
            assertTrue(box.keepDecision(SheetReview.METHOD, args, args["request_id"]!!, "eyJ1Ijoi.MEUCIQ"))
            compose.waitForIdle()
            none(com.example.erp.core.SignedDecision.noAnswer()) // its own answer comes first (SD22)
            sheetValue = "[" + row("FAE-4", "Worker Four", true, 3, """, "verification_flagged": 1""") + "]"
            box.forget()
            compose.waitForIdle()
            assertEquals("not read again while it is sent", 1, read.count { it.method == SheetReview.APPROVALS })
        } finally {
            answer.countDown()
        }
        waitFor("Done: 1 approved, 1 rejected.")
        shown("Worker One")
        shown("Worker Two")
        none("FAE-1")
        none(Approvals.CHANGED)
    }

    private val twoSites get() = sites.replace("}]}]", """}]}, {"name": "SITE-B", "label": "Site B", "supervisor": false, "approver": true, "verifier": false, "shift_now": null, "assets": [], "shifts": []}]""")

    /** b80 (cleanup 3.52 c): with two sites, "Choose another site" goes back to the choice; with one there is no such button. */
    @Test
    fun withTwoSitesAnotherIsChosenOnThePage() {
        sites = twoSites
        show(until = "Site B")
        shown("Choose a site")
        tap("Site A")
        waitFor("Ready to approve")
        tap("Choose another site")
        waitFor("Site B")
        tap("Site B")
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS && it.args["site"] == "SITE-B" } == 1 }
        assertEquals(0, sent.size)
    }

    /** S18: a choice belongs to its site: another site starts with nothing chosen, also for entries that look the same. */
    @Test
    fun anotherSiteDropsTheChoices() {
        sites = twoSites
        show(until = "Site B")
        tap("Site A")
        waitFor("Ready to approve")
        press("Reject", 1)
        shown("Will be rejected")
        tap("Choose another site")
        waitFor("Site B")
        tap("Site B")
        waitFor("Ready to approve")
        none("Will be rejected")
    }

    /** P315: after the answer, the next site is one tap away. */
    @Test
    fun afterTheAnswerTheNextSiteOpens() {
        sites = twoSites
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show(until = "Site B")
        tap("Site A")
        waitFor("Ready to approve")
        approveAll()
        waitFor("Next: Site B")
        tap("Next: Site B")
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS && it.args["site"] == "SITE-B" } == 1 }
    }

    /** b82: a trouble sentence of Site A (a refused fingerprint) is gone once another site is chosen. */
    @Test
    fun anotherSiteDropsTheFirstSitesTrouble() {
        sites = twoSites
        refuse = "Not recognised. 4 tries left."
        show(until = "Site B")
        tap("Site A")
        waitFor("Ready to approve")
        approveAll()
        waitFor("Not recognised. 4 tries left.")
        tap("Choose another site")
        waitFor("Site B")
        tap("Site B")
        waitFor("Ready to approve")
        assertEquals(0, compose.onAllNodesWithText("Not recognised", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, sent.size)
    }

    /** QC4: after the answer the sheet is read again by itself, once; "Read the sheet again" then shows it at once. */
    @Test
    fun afterTheAnswerTheSheetIsReadAgainByItself() {
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        approveAll()
        waitFor("Done: 2 approved.")
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS } == 2 }
        tap("Read the sheet again")
        waitFor("Ready to approve")
        assertEquals(2, read.count { it.method == SheetReview.APPROVALS })
    }

    /** Review of 1e3313e56: Site A's slow reading after its answer is never shown under Site B. */
    @Test
    fun aLateReadingOfTheFirstSiteIsNeverShownForTheNext() {
        sites = twoSites
        siteB = "[" + row("FAE-B1", "Worker Bee", true) + "]"
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        answers += results("""{"name": "FAE-B1", "ok": true, "code": "done", "state": "Approved"}""")
        show(until = "Site B")
        tap("Site A")
        waitFor("Ready to approve")
        val gate = java.util.concurrent.CountDownLatch(1)
        gateA = gate
        approveAll()
        waitFor("Next: Site B")
        // Site A's reading after the answer is on its way and held.
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS && it.args["site"] == "SITE-A" } == 2 }
        tap("Next: Site B")
        waitFor("Worker Bee")
        toEnd()
        tap("Approve 1 with your fingerprint")
        waitFor("Done: 1 approved.")
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS && it.args["site"] == "SITE-B" } == 2 }
        gate.countDown()
        compose.waitForIdle()
        Thread.sleep(500)
        compose.waitForIdle()
        tap("Read the sheet again")
        waitFor("Ready to approve")
        shown("Worker Bee")
        none("Worker One")
        assertEquals(listOf("Site A: approve 2", "Site B: approve 1"), signed)
    }

    /** QC4: when that reading fails, the old answer stays and "Read the sheet again" reads. */
    @Test
    fun aFailedReadingAfterTheAnswerLeavesTheButtonToRead() {
        answers += results("""{"name": "FAE-1", "ok": true, "code": "done", "state": "Approved"}""", """{"name": "FAE-2", "ok": true, "code": "done", "state": "Approved"}""")
        show()
        sheetReply = Reply.NoConnection("no signal")
        approveAll()
        waitFor("Done: 2 approved.")
        compose.waitUntil(30_000) { read.count { it.method == SheetReview.APPROVALS } == 2 }
        shown("Done: 2 approved.")
        sheetReply = null
        tap("Read the sheet again")
        waitFor("Ready to approve")
        assertEquals(3, read.count { it.method == SheetReview.APPROVALS })
    }

    /** Tablets from 840 dp: the list at the left, the chosen worker's details and buttons at the right. */
    @Test
    @Config(sdk = [35], qualifiers = "w1000dp-h800dp")
    fun onATabletTheChosenWorkerShowsAtTheRight() {
        show()
        // The first worker with a warning is shown at the right, with its buttons, once: Reject and its own page, no Approve.
        assertEquals(1, compose.onAllNodes(hasText("Open Worker Four") and hasClickAction()).fetchSemanticsNodes().size)
        assertEquals(1, compose.onAllNodes(hasText("Reject") and hasClickAction()).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodes(hasText("Approve") and hasClickAction()).fetchSemanticsNodes().size)
        tap("Worker One")
        press("Reject")
        // In the list and at the right.
        assertEquals(2, compose.onAllNodesWithText("Will be rejected").fetchSemanticsNodes().size)
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals(listOf("Site A: approve 1, reject 1 (Worker One)"), signed)
    }

    /** S18 with the two panes: a Reject stays when a warned worker's own page was opened and left. */
    @Test
    @Config(sdk = [35], qualifiers = "w1000dp-h800dp")
    fun onATabletTheRejectStaysAfterAnotherWorkersPage() {
        show()
        tap("Worker One")
        press("Reject")
        tap("Worker Four")
        tap("Open Worker Four")
        assertEquals(listOf("FAE-4"), opened)
        backToTheSheet()
        shown("Will be rejected")
        toEnd()
        tap("Approve 1, reject 1, with your fingerprint")
        compose.waitUntil(30_000) { sent.size == 1 }
        assertEquals(listOf("Site A: approve 1, reject 1 (Worker One)"), signed)
    }

    @Test
    fun withOneSiteThereIsNoOtherSiteButton() {
        show()
        assertEquals(0, compose.onAllNodesWithText("Choose another site").fetchSemanticsNodes().size)
    }
}
