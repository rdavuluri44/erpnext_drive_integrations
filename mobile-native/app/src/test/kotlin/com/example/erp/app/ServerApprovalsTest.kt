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
import com.example.erp.core.About
import com.example.erp.core.Approvals
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.WaitingItem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The other approvals (P118) in the real Inbox against a pretend server (rows of the path table in core
 * `OtherApprovals`): every kind opens live, the server's actions are signed with the fingerprint and sent once with one
 * request ID, every answer is said in plain words, a lost answer is asked about and resent with the same ID.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ServerApprovalsTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
    private val signed = mutableListOf<String>()

    /** Set: the fingerprint question stays open until the test answers it. */
    private var holdFingerprint = false
    private var held: ((Boolean, String?) -> Unit)? = null
    private val opened = mutableListOf<WaitingItem>()
    private var signOuts = 0
    private var checkIns = 0

    private class Call(val method: String, val args: Map<String, String?>)

    private val read = java.util.concurrent.CopyOnWriteArrayList<Call>()
    private val sent = java.util.concurrent.CopyOnWriteArrayList<Call>()
    private val answers = java.util.concurrent.ConcurrentLinkedQueue<Reply>()
    private val statuses = java.util.concurrent.ConcurrentLinkedQueue<Reply>()

    /** The kinds, each with its mark, document type and `about` code. */
    private val kinds = listOf(
        Triple("a0000000000000000000000000000000", "Payment Entry", "payment"),
        Triple("b0000000000000000000000000000000", "Purchase Order", "purchase"),
        Triple("c0000000000000000000000000000000", "Leave Application", "leave"),
        Triple("d0000000000000000000000000000000", "Expense Claim", "petty_cash"),
        Triple("e0000000000000000000000000000000", "Stock Entry", "store"),
    )
    private val payment = kinds[0].first

    private fun row(mark: String, doctype: String, about: String?) =
        """{"mark": "$mark", "reason": "approval", "about": ${about?.let { "\"$it\"" } ?: "null"}, "doctype": "$doctype", "docname": "DOC-$about", "waiting_since": "2026-12-02 08:00:00", "deadline": null, "path": "/desk/x/DOC-$about"}"""

    @Volatile
    private var version = "2026-12-01 08:00:00.000001"

    @Volatile
    private var amount: String? = "150000.00"

    @Volatile
    private var state = "Pending"

    /** Set: `approval`'s answer for every document. */
    @Volatile
    private var oneReply: Reply? = null

    private fun fields(doctype: String, about: String?) = mapOf(
        "doctype" to doctype, "name" to "DOC-$about", "path" to "/desk/x/DOC-$about", "about" to about, "title" to "Title of $about", "state" to state,
        "version" to version, "sent_by" to """{"user": "eng@example.com", "name": "A. Example"}""", "since" to "2026-12-02 08:00:00.000001",
        "amount" to amount.takeIf { doctype in setOf("Payment Entry", "Purchase Order", "Expense Claim") }, "currency" to "INR",
        "actions" to """["Approve", "Reject"]""", "own" to "false", "others" to "[]",
    )

    /** b80: set, the list's read waits until the test lets it go. */
    @Volatile
    private var hang: java.util.concurrent.CountDownLatch? = null
    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            Approvals.WAITING -> Reply.Answer(200, fields = mapOf("items" to "[" + kinds.joinToString(",") { row(it.first, it.second, it.third) } + "," +
                row("f0000000000000000000000000000000", "Journal Entry", null) + "]"))
            OtherApprovals.LIST -> Reply.Answer(200, fields = mapOf("items" to "[" + kinds.take(2).joinToString(",") { (mark, doctype, about) ->
                org.json.JSONObject(fields(doctype, about).mapValues { (k, v) -> if (k in setOf("sent_by", "actions", "others")) org.json.JSONTokener(v).nextValue() else v ?: org.json.JSONObject.NULL })
                    .put("mark", mark).toString()
            } + "]", "more" to "false", "next" to null))
            OtherApprovals.ONE -> hang?.await(20, java.util.concurrent.TimeUnit.SECONDS).let { oneReply } ?: kinds.firstOrNull { "DOC-${it.third}" == args["name"] }?.let { Reply.Answer(200, fields = fields(it.second, it.third)) } ?: Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
            Requests.STATUS -> statuses.poll() ?: Reply.Answer(200, fields = mapOf("request_id" to args["request_id"], "received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]"))
            else -> Reply.Answer(404)
        }
    }

    private val writer = Transport { method, args, _ ->
        sent += Call(method, args)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done", "doctype" to args["doctype"], "name" to args["name"], "action" to args["action"], "state" to "Approved", "version" to "v2"))
    }

    private var goTo by mutableStateOf<Place?>(null)
    private var goItem by mutableStateOf<InboxJump?>(null)

    private fun show(attendance: ServerAttendance? = null) {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer()) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, attendance = attendance, inbox = server),
                    { what, done -> signed += what; if (holdFingerprint) held = done else done(true, null) },
                    AlertActions({}, {}, {}, {}, {}, {}), {}, {}, {},
                    goTo = goTo, goItem = goItem, onWent = { goTo = null; goItem = null }, onOpenWeb = { true }, onOpenItem = { opened += it; true },
                    onSignOut = { signOuts++ },
                )
            }
        }
    }

    /** Inbox alone, as the frame draws it, with the ways to My attendance and to signing out (P173). */
    private fun showInbox() {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer()) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                ServerInboxScreen(server, { what, done -> signed += what; done(true, null) }, onOpenItem = { opened += it; true }, onCheckIn = { checkIns++ }, onSignOut = { signOuts++ })
            }
        }
    }

    private fun waitFor(text: String) = try {
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
        // What the screen said instead, so a failure names it.
        val said = mutableListOf<String>()
        fun walk(node: androidx.compose.ui.semantics.SemanticsNode) {
            node.config.getOrElseNullable(androidx.compose.ui.semantics.SemanticsProperties.Text) { null }?.let { said += it.joinToString() }
            node.children.forEach(::walk)
        }
        compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().forEach(::walk)
        throw AssertionError("not shown: $text; shown: $said", e)
    }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    /** b62: the button is waited for first; a list still being read has no row to tap yet. */
    private fun tap(label: String) {
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    }

    private fun shown(text: String) = reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()

    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    /** An alert's tap: Inbox opens that item (the list is read after the tap). */
    private fun jump(mark: String = payment, about: About? = About.PAYMENT) {
        goTo = Place.INBOX
        goItem = InboxJump(mark, about = about)
        compose.waitForIdle()
    }

    /** Shows the app (once per test) and opens [mark]'s item. */
    private fun openItem(mark: String = payment, about: About = About.PAYMENT, first: Boolean = true) {
        if (first) show()
        jump(mark, about)
        waitFor("Title of")
    }

    private fun look() = reach(compose.onNode(hasText("I have looked at everything above", substring = true) and hasClickAction())).performClick()

    private fun approve() {
        look()
        tap("Approve with your fingerprint")
    }

    private fun waitSent(n: Int) = compose.waitUntil(WAIT_MS) { sent.size >= n }

    @Test
    fun p1_p5_theListShowsEachApprovalWithItsDetailsAndIndianMoney() {
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        // The amount first in each row; then the title.
        waitFor("₹1,50,000.00 · Title of payment · From A. Example")
        assertEquals(2, compose.onAllNodesWithText("₹1,50,000.00", substring = true).fetchSemanticsNodes().size)
        shown("Payment to approve")
        shown("Purchase to approve")
        shown("Leave to approve")
        assertEquals(1, read.count { it.method == OtherApprovals.LIST })
        assertEquals(emptyMap<String, String?>(), read.single { it.method == OtherApprovals.LIST }.args)
    }

    @Test
    fun p3_p9_p10_p11_p12_aPaymentIsReadLiveSignedAndDecidedOnce() {
        openItem()
        shown("Title of payment")
        shown("₹1,50,000.00")
        shown("From A. Example")
        assertEquals(mapOf("doctype" to "Payment Entry", "name" to "DOC-payment"), read.last { it.method == OtherApprovals.ONE }.args)
        // Nothing is offered before the person says they looked; then exactly the server's actions.
        absent("with your fingerprint")
        look()
        shown("Approve with your fingerprint")
        shown("Reject with your fingerprint")
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Done: Approve. It is now “Approved”.")
        assertEquals(listOf("Approve payment ₹1,50,000.00: Title of payment"), signed)
        val call = sent.single()
        assertEquals(OtherApprovals.DECIDE, call.method)
        assertEquals("Payment Entry", call.args["doctype"])
        assertEquals("DOC-payment", call.args["name"])
        assertEquals("Approve", call.args["action"])
        assertEquals(version, call.args["version"])
        assertEquals("Pending", call.args["state"])
        assertTrue(Requests.valid(call.args["request_id"]!!))
        // The list is read again.
        compose.waitUntil(WAIT_MS) { read.count { it.method == Approvals.WAITING } >= 2 }
        tap("Back to the list")
        shown("Waiting for me")
    }

    @Test
    fun everyKindOpensOnThePhoneWithItsOwnWords() {
        show()
        for ((mark, doctype, about) in kinds) {
            jump(mark, About.of(about)!!)
            waitFor("Title of $about")
            look()
            tap("Approve with your fingerprint")
            waitSent(1)
            waitFor("Done: Approve.")
            val noun = About.of(about)!!.noun.lowercase()
            assertTrue(signed.last(), signed.last().startsWith("Approve $noun"))
            assertEquals(doctype, sent.single().args["doctype"])
            sent.clear()
            tap("Back to the list")
            waitFor("Waiting for me")
        }
    }

    @Test
    fun p4_anUnknownKindOpensOnTheWebOnly() {
        show()
        jump("f0000000000000000000000000000000", null)
        waitFor("Approval waiting")
        absent("with your fingerprint")
        assertTrue(read.none { it.method == OtherApprovals.ONE })
        // An answer that names a kind the app does not know: the web, never a guess.
        oneReply = Reply.Answer(200, fields = fields("Journal Entry", "loan"))
        jump()
        waitFor("This cannot be decided in the app yet.")
        absent("with your fingerprint")
        // P26: the web is only to look at it (it decides nothing, P173).
        absent("decide it on the web")
        tap("See the document on the web")
        assertEquals("DOC-payment", opened.single().name)
    }

    @Test
    fun p6_aHiddenAmountSaysItIsHiddenNeverZero() {
        amount = null
        openItem()
        shown("Amount hidden from you")
        absent("₹")
        absent("0.00")
        shown("The amount is hidden from you, so this cannot be decided in the app.")
        absent("with your fingerprint")
    }

    @Test
    fun thereIsNoDecideLaterAndBackSendsNothing() {
        openItem()
        look()
        // The MD, 28 Nov: no "Decide later" in the Inbox. Back goes back and sends nothing.
        absent("Decide later")
        // The page scrolled down to the switch: Back is at its top.
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        waitFor("Waiting for me")
        shown("Payment to approve")
        assertEquals(0, sent.size)
        assertEquals(emptyList<String>(), signed)
    }

    @Test
    fun aTitleCannotPoseAsTheAmount() {
        oneReply = Reply.Answer(200, fields = fields("Payment Entry", "payment") + ("title" to "Cement 50 bags\n\n\n\n\n\u202E₹4,500.00"))
        show()
        jump()
        waitFor("Cement 50 bags")
        // One short line, the hidden character gone: it reads as the title it is, under it the real amount.
        shown("Cement 50 bags ₹4,500.00")
        // The real amount is named, and stands above the title.
        shown("Amount: ₹1,50,000.00")
        assertEquals(1, compose.onAllNodesWithText("Cement 50 bags ₹4,500.00").fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText("\n", substring = true).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithText("\u202E", substring = true).fetchSemanticsNodes().size)
        shown("₹1,50,000.00")
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        assertEquals(listOf("Approve payment ₹1,50,000.00: Cement 50 bags ₹4,500.00"), signed)
    }

    @Test
    fun aLateFingerprintForAPageNoLongerShownSendsNothing() {
        holdFingerprint = true
        openItem()
        approve()
        compose.waitUntil(WAIT_MS) { held != null }
        // An alert for another approval is tapped while the question is open: its page takes the place.
        jump(kinds[1].first, About.PURCHASE)
        waitFor("Title of purchase")
        absent("Title of payment")
        // The fingerprint answers afterwards, for the page that is gone.
        held!!(true, null)
        compose.waitForIdle()
        assertEquals("nothing is sent for a page no longer shown", 0, sent.size)
        absent("Sending your decision")
        shown("Title of purchase")
    }

    @Test
    fun p18b_signedOutSaysSignInAgainAndOffersNoTryAgain() {
        answers += Reply.Answer(401, "Please sign in again.")
        openItem()
        approve()
        waitFor("You are signed out. Sign in again")
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        // Reading an item while signed out says the same, without a Try again that could only fail again.
        tap("Back to the list")
        oneReply = Reply.Answer(401)
        tap("Payment to approve")
        waitFor(OtherApprovals.SIGNED_OUT)
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun p18_aReopenedDocumentWithALostAnswerAsksFirstAndTheDoneOneIsNotSentAgain() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "done", "state": "Pending level 2"}}]"""))
        openItem()
        approve()
        waitFor(NO_ANSWER)
        // B1: the decision went through: the document has a new version, and (two levels, both roles) it waits again.
        version = "2026-12-01 09:30:00.000009"
        state = "Pending level 2"
        tap("Back to the list")
        waitFor("Waiting for me")
        tap("Payment to approve")
        waitFor("Done: Approve. It is now “Pending level 2”.")
        assertEquals(sent[0].args["request_id"], read.single { it.method == Requests.STATUS }.args["request_id"])
        assertEquals("nothing is sent again", 1, sent.size)
        absent("with your fingerprint")
        absent("did not reach the company system")
    }

    /** S10, SD6: an approval kept on the phone with its signature says so, and offers no Try again: it sends by itself. */
    @Test
    fun sd6_aKeptApprovalSaysItSendsByItselfWithNoTryAgain() {
        answers += Reply.NoConnection("timeout", sent = true, kept = true)
        openItem()
        approve()
        waitFor(com.example.erp.core.SignedDecision.KEPT)
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        assertEquals(1, sent.size)
    }

    /** S10, SD6: reopened while the outbox still keeps its signed decision: it says so, and no decision is offered again. */
    @Test
    fun sd6_aReopenedApprovalKeptOnThePhoneSaysItSendsByItselfWithNoButtons() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            answers += Reply.NoConnection("timeout", sent = true, kept = true)
            openItem()
            approve()
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            assertTrue(box.keepDecision(OtherApprovals.DECIDE, sent[0].args, sent[0].args["request_id"]!!, "eyJ1Ijoi.MEUCIQ"))
            tap("Back to the list")
            waitFor("Waiting for me")
            tap("Payment to approve")
            waitFor(com.example.erp.core.SignedDecision.KEPT)
            absent("Approve with your fingerprint")
            assertEquals("never sent again from the page", 1, sent.size)
            assertEquals("never asked about: the outbox has it", 0, read.count { it.method == Requests.STATUS })
        } finally {
            box.forget()
            Session.lock()
        }
    }

    @Test
    fun p18c_aReopenedDocumentThatCouldNotBeCheckedIsTriedAgainWithTheSameRequest() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += Reply.Answer(500)
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        waitFor("Waiting for me")
        tap("Payment to approve")
        waitFor(OtherApprovals.CHECK_FAILED)
        absent("did not reach the company system")
        absent("with your fingerprint")
        tap("Try again")
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals("exactly the request first sent, with its ID", sent[0].args, sent[1].args)
        assertEquals(2, read.count { it.method == Requests.STATUS })
    }

    @Test
    fun s5_aTryAgainIsNotSentForADocumentThatMayNoLongerBeDecidedHere() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += Reply.Answer(500)
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        // Read again, its amount is now hidden from the person.
        amount = null
        tap("Payment to approve")
        waitFor(OtherApprovals.CHECK_FAILED)
        tap("Try again")
        waitFor("The amount is hidden from you")
        assertEquals(1, sent.size)
        assertEquals("no fingerprint is asked for what cannot go", 1, signed.size)
    }

    @Test
    fun p18_aReopenedDocumentWithALostAnswerNotDoneIsDecidedAgainWithTheSameId() {
        answers += Reply.NoConnection("timeout", sent = true)
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        waitFor("Waiting for me")
        tap("Payment to approve")
        waitFor("Your earlier decision (Approve) did not reach the company system, or its answer was lost.")
        assertEquals(sent[0].args["request_id"], read.single { it.method == Requests.STATUS }.args["request_id"])
        approve()
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals(sent[0].args, sent[1].args)
    }

    @Test
    fun p24_noCheckInSaysCheckInFirstAndLeadsToIt() {
        answers += Reply.Answer(403, "Check in first.", mapOf("code" to "no_check_in"))
        showInbox()
        tap("Payment to approve")
        waitFor("Title of payment")
        approve()
        waitFor("Check in first: a decision needs today's check-in.")
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        tap("Check in")
        assertEquals(1, checkIns)
        assertEquals(1, sent.size)
    }

    @Test
    fun p24_withoutMyAttendanceTheSentenceSaysWhereToCheckIn() {
        answers += Reply.Answer(403, "Check in first.", mapOf("code" to "no_check_in"))
        // The frame offers no My attendance here (this person has none in the test frame): no button, the place in words.
        openItem()
        approve()
        waitFor("Check in first")
        waitFor(OtherApprovals.CHECK_IN_WHERE)
        assertEquals(0, compose.onAllNodes(hasText("Check in") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun p18c_aLostDecisionOnAnOlderVersionNeverReachedIsDecidedAnew() {
        answers += Reply.NoConnection("timeout", sent = true)
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        // Someone changed the document meanwhile; the server never got the decision.
        version = "2026-12-01 10:00:00.000003"
        tap("Payment to approve")
        waitFor("Your earlier decision (Approve) did not reach the company system. Nothing was decided. Decide again.")
        absent("the same choice is the same request")
        approve()
        waitSent(2)
        waitFor("Done: Approve.")
        assertTrue("a new request on the new version", sent[0].args["request_id"] != sent[1].args["request_id"])
        assertEquals("2026-12-01 10:00:00.000003", sent[1].args["version"])
    }

    @Test
    fun p18c_aLostDecisionRefusedFirstIsSaidAndANewDecisionIsANewRequest() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "own_document"}}]"""))
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        tap("Payment to approve")
        waitFor("Your earlier decision (Approve) was refused at the time: it was your own document. Nothing was decided. Decide again.")
        absent(OtherApprovals.CHECK_FAILED)
        approve()
        waitSent(2)
        assertTrue("a refused request ID is never sent again", sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    /** `request_status`: done, and the decision's first answer was the refusal [code]. */
    private fun refusedFirst(code: String) = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
        "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "$code"}}]"""))

    @Test
    fun p18c_p24_aLostDecisionRefusedForNoCheckInLeadsToCheckIn() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += refusedFirst("no_check_in")
        showInbox()
        // b55: the list is read off the screen's own coroutine: tapped once it is there (failed twice on a busy VM).
        waitFor("Payment to approve")
        tap("Payment to approve")
        waitFor("Title of payment")
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        tap("Payment to approve")
        waitFor("Your earlier decision (Approve) was refused at the time: you had not checked in. Nothing was decided. Decide again.")
        absent("Check in first")
        tap("Check in")
        assertEquals(1, checkIns)
        assertEquals(1, sent.size)
    }

    @Test
    fun p18c_twoLostDecisionsBothRefusedFirstAreBothNewRequests() {
        // Approve, then Reject: both answers lost; the server refused both.
        answers += listOf(Reply.NoConnection("timeout", sent = true), Reply.NoConnection("timeout", sent = true))
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        tap("Payment to approve")
        waitFor("Your earlier decision (Approve) did not reach the company system, or its answer was lost.")
        look()
        tap("Reject with your fingerprint")
        waitSent(2)
        waitFor(NO_ANSWER)
        tap("Back to the list")
        statuses += listOf(refusedFirst("away_today"), refusedFirst("away_today"))
        tap("Payment to approve")
        waitFor("was refused at the time: you were marked absent or on leave. Nothing was decided. Decide again.")
        absent("Sign out")
        // Approve again, refused now (its ID goes); then Reject again on the page read anew.
        answers += Reply.Answer(403, "Not yours.", mapOf("code" to "own_document"))
        approve()
        waitSent(3)
        waitFor("This is your own document.")
        tap("Back to the list")
        tap("Payment to approve")
        waitFor("Title of payment")
        absent("Your earlier decision")
        look()
        tap("Reject with your fingerprint")
        waitSent(4)
        assertEquals(listOf("Approve", "Reject", "Approve", "Reject"), sent.map { it.args["action"] })
        assertEquals("each refused request ID is spent", 4, sent.map { it.args["request_id"] }.toSet().size)
    }

    @Test
    fun p23_phoneOnlySaysThisIsNotTheKeyPhone() {
        answers += Reply.Answer(403, "Only on the key phone.", mapOf("code" to "phone_only"))
        openItem()
        approve()
        waitFor(OtherApprovals.PHONE_ONLY)
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        absent("Sign out")
    }

    @Test
    fun p25_awayTodayAndASuspendedKeyLeadToSigningOut() {
        answers += Reply.Answer(403, "Away today.", mapOf("code" to "away_today"))
        openItem()
        approve()
        waitFor(OtherApprovals.AWAY_TODAY)
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        // B1: one tap asks the one question and signs nobody out; Cancel changes nothing.
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        assertEquals(0, signOuts)
        tap("Cancel")
        absent(SIGN_OUT_QUESTION)
        assertEquals(0, signOuts)
        // The button, then the dialog's own "Sign out".
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        compose.onNode(hasText("Sign out") and hasClickAction() and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isDialog())).performClick()
        assertEquals(1, signOuts)
        absent(SIGN_OUT_QUESTION)
        // A reading refused because the key is suspended: the same way out, with the same question.
        tap("Back to the list")
        oneReply = Reply.Answer(403, fields = mapOf("code" to "key_suspended"))
        tap("Payment to approve")
        waitFor(OtherApprovals.KEY_SUSPENDED)
        tap("Sign out")
        shown(SIGN_OUT_QUESTION)
        assertEquals(1, signOuts)
        compose.onNode(hasText("Sign out") and hasClickAction() and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isDialog())).performClick()
        assertEquals(2, signOuts)
    }

    @Test
    fun p24_throughTheFrameCheckInOpensMyAttendanceUnderMore() {
        answers += Reply.Answer(403, "Check in first.", mapOf("code" to "no_check_in"))
        // The person has My attendance (the frame's wiring: More, then the tool).
        val none = Transport { _, _, _ -> Reply.NoConnection("no attendance server here") }
        show(ServerAttendance(none, none, Tracer()))
        jump()
        waitFor("Title of")
        approve()
        waitFor("Check in first")
        absent(OtherApprovals.CHECK_IN_WHERE)
        tap("Check in")
        // The tool itself, not More's list (whose rows carry the tool's description), and no longer the approval.
        waitFor("My attendance")
        absent("Check in and out at your site")
        absent("Check in first")
        compose.onNode(hasText("More") and androidx.compose.ui.test.isSelected()).assertExists()
    }

    @Test
    fun p18c_p24_withoutMyAttendanceAnEarlierNoCheckInRefusalAddsNoSentence() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += refusedFirst("no_check_in")
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Back to the list")
        tap("Payment to approve")
        waitFor("Your earlier decision (Approve) was refused at the time: you had not checked in.")
        absent(OtherApprovals.CHECK_IN_WHERE)
        assertEquals(0, compose.onAllNodes(hasText("Check in") and hasClickAction()).fetchSemanticsNodes().size)
    }

    @Test
    fun p13_queuedSaysWhatHappensNext() {
        answers += Reply.Answer(200, fields = mapOf("code" to "queued", "state" to "Pending", "next_state" to "Approved"))
        openItem()
        approve()
        waitFor("ERPNext finishes it in the background, and then it becomes “Approved”.")
    }

    @Test
    fun p14_decidedSaysWhoDecidedFirst() {
        answers += Reply.Answer(417, "Someone else decided this first.", mapOf("code" to "decided",
            "now" to """{"state": "Approved", "version": "v9", "decided_by": {"user": "md@example.com", "name": "C. Example"}, "decided_at": "2026-12-02 09:30:00.000000"}"""))
        openItem()
        approve()
        waitFor("Someone else decided this first (C. Example,")
        shown("It is now “Approved”. Nothing was decided by you.")
        absent("Try again")
    }

    @Test
    fun p15_changedIsReadAgainAndAskedAgain() {
        answers += Reply.Answer(417, "This document changed.", mapOf("code" to "changed"))
        openItem()
        val before = read.count { it.method == OtherApprovals.ONE }
        version = "2026-12-01 09:00:00.000002"
        approve()
        waitFor("This changed after you opened it.")
        compose.waitUntil(WAIT_MS) { read.count { it.method == OtherApprovals.ONE } > before }
        waitFor("Title of payment")
        // Asked again: "I have looked" anew, then the new version is sent with a new request ID.
        absent("with your fingerprint")
        approve()
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals("2026-12-01 09:00:00.000002", sent[1].args["version"])
        assertTrue(sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    @Test
    fun p16_busyIsTriedAgainWithTheSameRequestId() {
        answers += Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"))
        openItem()
        approve()
        waitFor("Someone else is deciding this right now.")
        tap("Try again")
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
        assertEquals(sent[0].args, sent[1].args)
    }

    @Test
    fun p18_p20_aLostAnswerIsAskedAboutThenResentWithTheSameId() {
        answers += Reply.NoConnection("timeout", sent = true)
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Try again")
        waitSent(2)
        waitFor("Done: Approve.")
        val id = sent[0].args["request_id"]
        assertEquals(id, sent[1].args["request_id"])
        assertEquals(id, read.single { it.method == Requests.STATUS }.args["request_id"])
        assertEquals(2, signed.size)
    }

    @Test
    fun p19_aLostAnswerThatWasDoneIsNotSentAgain() {
        answers += Reply.NoConnection("timeout", sent = true)
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "done", "state": "Approved", "request_id": "x"}}]"""))
        openItem()
        approve()
        waitFor(NO_ANSWER)
        tap("Try again")
        waitFor("Done: Approve. It is now “Approved”.")
        assertEquals("the first answer stands: nothing is sent again", 1, sent.size)
    }

    @Test
    fun aDamagedAnswerIsUnreadable() {
        // A 200 without its code: it may have been done.
        answers += Reply.Answer(200, fields = mapOf("state" to "Approved"))
        openItem()
        approve()
        waitFor(OtherApprovals.NO_ANSWER_READ)
        reach(compose.onNode(hasText("Try again") and hasClickAction())).assertIsDisplayed()
        // A damaged item: nothing is shown as if it were empty.
        tap("Back to the list")
        oneReply = Reply.Answer(200, fields = fields("Payment Entry", "payment") + ("amount" to "1,50,000"))
        // From the list: a second alert tap for the same item is the frame's (see the report on InboxJump).
        tap("Payment to approve")
        waitFor(OtherApprovals.UNREADABLE)
        absent("with your fingerprint")
    }

    @Test
    fun p17_p21_refusalsAreSaidInPlainWords() {
        answers += Reply.Answer(403, "You cannot approve your own document.", mapOf("code" to "own_document"))
        openItem()
        approve()
        waitFor("This is your own document. Someone else must decide it. Nothing was decided.")
        absent("Try again")
        tap("Back to the list")
        // An item the server will not show.
        oneReply = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        tap("Payment to approve")
        waitFor("You may not open this, or it no longer waits. It may be decided already.")
        absent("with your fingerprint")
        oneReply = Reply.Answer(417, fields = mapOf("code" to "own_screen"))
        tap("Back to the list")
        tap("Payment to approve")
        waitFor("This is decided in its own screen, not here.")
    }

    /** b80 (cleanup 3.44b a): an item read that hangs ends after the read limit with the no-connection words. */
    @Test
    fun b80_anItemReadThatHangsEndsAsNotRead() {
        OfflineReads.limitMs = 500
        try {
            hang = java.util.concurrent.CountDownLatch(1)
            show()
            jump()
            waitFor(OtherApprovals.UNREADABLE)
        } finally {
            hang?.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }
}
