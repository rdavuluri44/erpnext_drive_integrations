package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assert
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithTag
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import com.example.erp.core.About
import com.example.erp.core.ApprovalDocument
import com.example.erp.core.Approvals
import com.example.erp.core.NO_ANSWER
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SignedDecision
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

    /** Null: the server left the currency out (the person may not read it). */
    @Volatile
    private var currency: String? = "INR"

    /** b132 (review): the server's `intents` (JSON), or none. */
    private var intents: String? = null

    /** The server's `actions` (JSON). */
    private var actions = """["Approve", "Reject"]"""

    /** What the documents are for (`project_label`, `party_label`, ...), as the server sends one item; none: an older server. */
    @Volatile
    private var context: Map<String, String?> = emptyMap()

    /** Set: `approval`'s answer for every document. */
    @Volatile
    private var oneReply: Reply? = null

    private fun fields(doctype: String, about: String?) = mapOf(
        "doctype" to doctype, "name" to "DOC-$about", "path" to "/desk/x/DOC-$about", "about" to about, "title" to "Title of $about", "state" to state,
        "version" to version, "sent_by" to """{"user": "eng@example.com", "name": "A. Example"}""", "since" to "2026-12-02 08:00:00.000001",
        "amount" to amount.takeIf { doctype in setOf("Payment Entry", "Purchase Order", "Expense Claim") }, "currency" to currency,
        "actions" to actions, "own" to "false", "others" to "[]", "intents" to intents,
    ) + context

    /** b80: set, the list's read waits until the test lets it go. */
    @Volatile
    private var hang: java.util.concurrent.CountDownLatch? = null

    /** Set: `request_status` waits until the test lets it go. */
    @Volatile
    private var statusHang: java.util.concurrent.CountDownLatch? = null
    private val reader = Transport { method, args, _ ->
        read += Call(method, args)
        when (method) {
            Approvals.WAITING -> Reply.Answer(200, fields = mapOf("items" to "[" + kinds.joinToString(",") { row(it.first, it.second, it.third) } + "," +
                row("f0000000000000000000000000000000", "Journal Entry", null) + "]"))
            OtherApprovals.LIST -> Reply.Answer(200, fields = mapOf("items" to "[" + kinds.take(2).joinToString(",") { (mark, doctype, about) ->
                org.json.JSONObject(fields(doctype, about).mapValues { (k, v) -> if (k in setOf("sent_by", "actions", "others", "intents", "project_labels") && v != null) org.json.JSONTokener(v).nextValue() else v ?: org.json.JSONObject.NULL })
                    .put("mark", mark).toString()
            } + "]", "more" to "false", "next" to null))
            OtherApprovals.ONE -> hang?.await(20, java.util.concurrent.TimeUnit.SECONDS).let { oneReply } ?: kinds.firstOrNull { "DOC-${it.third}" == args["name"] }?.let { Reply.Answer(200, fields = fields(it.second, it.third)) } ?: Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
            ApprovalDocument.READ -> documentReply ?: Reply.Answer(200, fields = document(args["doctype"]!!, args["name"]!!))
            Requests.STATUS -> statusHang?.await(20, java.util.concurrent.TimeUnit.SECONDS).let { statuses.poll() } ?: Reply.Answer(200, fields = mapOf("request_id" to args["request_id"], "received" to "false", "state" to "not_received", "keep_days" to "90", "found" to "[]"))
            // R8: no team request waits (a bare 404 would make Inbox's list unreadable, T9).
            com.example.erp.core.TeamDecisions.LIST -> Reply.Answer(200, fields = mapOf("value" to "[]"))
            else -> Reply.Answer(404)
        }
    }

    /** R11: `approval_document`'s answer as the transport hands it on (top values as text, lists as JSON text). */
    @Volatile
    private var docstatus = 1

    private fun document(doctype: String, name: String) = mapOf(
        "doctype" to doctype, "name" to name, "title" to "Title of payment", "state" to state, "docstatus" to docstatus.toString(), "version" to version,
        "amount" to "150000.00", "currency" to "INR", "money" to "true", "amended_from" to null,
        "fields" to org.json.JSONArray(listOf(mapOf("field" to "party", "label" to "Supplier", "type" to "Link", "value" to "Supplier A"),
            mapOf("field" to "paid_amount", "label" to "Paid Amount", "type" to "Currency", "value" to "150000.00"))).toString(),
        "tables" to org.json.JSONArray(listOf(mapOf("field" to "items", "label" to "Items", "type" to "Table", "more" to false,
            "columns" to listOf(mapOf("field" to "item_name", "label" to "Item Name", "type" to "Data"), mapOf("field" to "rate", "label" to "Rate", "type" to "Currency"),
                mapOf("field" to "amount", "label" to "Amount", "type" to "Currency")),
            "rows" to listOf(mapOf("item_name" to "Cement 50 kg", "rate" to "1500.50", "amount" to "150050.00"))))).toString(),
        "attachments" to org.json.JSONArray(attachments.map { (file, bytes) -> mapOf("name" to file, "file_name" to file, "file_url" to "/private/files/$file", "size" to bytes.size, "private" to true) } +
            listOfNotNull(bigFile?.let { mapOf("name" to "plan.pdf", "file_name" to "plan.pdf", "file_url" to "/private/files/plan.pdf", "size" to it, "private" to true) })).toString(),
    )

    /** A document is only ever shown unlocked, and a file fetched while locked never stays (DF14). */
    @org.junit.Before
    fun unlocked() {
        Recover.reset()
        Session.open(ByteArray(32) { 7 })
    }

    @org.junit.After
    fun locked() {
        Session.lock()
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    /** Set: one more attachment, "plan.pdf", of this size (not fetched in these tests). */
    @Volatile
    private var bigFile: Int? = null

    /** Set: `approval_document`'s answer for every document. */
    @Volatile
    private var documentReply: Reply? = null

    /** R11: a real picture (Android's own PNG), and a file that only says it is one. */
    private val png = java.io.ByteArrayOutputStream().also { android.graphics.Bitmap.createBitmap(4, 4, android.graphics.Bitmap.Config.ARGB_8888).compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
    private val attachments = listOf("bill.png" to png, "fake.png" to "not a picture".toByteArray(), "rates.xlsx" to ByteArray(10))
    private val fetched = java.util.concurrent.CopyOnWriteArrayList<Pair<Map<String, String?>, java.io.File>>()
    /** Set: `download_file`'s answer instead of the file. */
    @Volatile
    private var fetchRefused: Fetched? = null

    /** Set: the download waits here until the test lets it go. */
    @Volatile
    private var fetchHang: java.util.concurrent.CountDownLatch? = null
    private val fetcher = FileFetch { method, args, part, size, _, _ ->
        assertEquals(ApprovalDocument.FETCH, method)
        fetchRefused?.let { return@FileFetch it }
        fetchHang?.await(20, java.util.concurrent.TimeUnit.SECONDS)
        val bytes = attachments.single { "/private/files/${it.first}" == args["file_url"] }.second
        assertEquals(bytes.size.toLong(), size)
        part.writeBytes(bytes)
        fetched += args to part
        Fetched.Whole
    }

    /** What the outbox does with a send before the page gets its answer ([BusyFirst]). */
    @Volatile
    private var beforeAnswer: (String, Map<String, String?>) -> Unit = { _, _ -> }
    private val writer = Transport { method, args, _ ->
        sent += Call(method, args)
        beforeAnswer(method, args)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done", "doctype" to args["doctype"], "name" to args["name"], "action" to args["action"], "state" to "Approved", "version" to "v2"))
    }

    private var goTo by mutableStateOf<Place?>(null)
    private var goItem by mutableStateOf<InboxJump?>(null)

    private fun show(attendance: ServerAttendance? = null) {
        InboxIds.clear()
        val server = ServerInbox(reader, writer, Tracer(), fetcher) { null }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, attendance = attendance, inbox = server),
                    { what, done -> signed += what; if (holdFingerprint) held = done else done(true, null) },
                    AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                    goTo = goTo, goItem = goItem, onWent = { goTo = null; goItem = null },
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
                ServerInboxScreen(server, { what, done -> signed += what; done(true, null) }, onCheckIn = { checkIns++ }, onSignOut = { signOuts++ })
            }
        }
    }

    private fun waitFor(text: String) = until(text) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }

    private fun until(what: String, there: () -> Boolean) = try {
        compose.waitUntil(WAIT_MS, there)
    } catch (e: androidx.compose.ui.test.ComposeTimeoutException) {
        // What the screen said instead, so a failure names it.
        val said = mutableListOf<String>()
        fun walk(node: androidx.compose.ui.semantics.SemanticsNode) {
            node.config.getOrElseNullable(androidx.compose.ui.semantics.SemanticsProperties.Text) { null }?.let { said += it.joinToString() }
            node.children.forEach(::walk)
        }
        compose.onAllNodes(androidx.compose.ui.test.isRoot()).fetchSemanticsNodes().forEach(::walk)
        // GitHub's log prints one line number and no message: the caller's, not this helper's.
        throw AssertionError("not shown: $what; shown: $said", e).apply { stackTrace = stackTrace.dropWhile { it.methodName in setOf("until", "waitFor", "tap", "shownInListReadAgain") }.toTypedArray() }
    }

    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }

    /** b62: the button is waited for first; a list still being read has no row to tap yet. */
    private fun tap(label: String) {
        until("$label, to tap") { compose.onAllNodes(hasText(label) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNode(hasText(label) and hasClickAction())).performClick()
    }

    /** Waited for first, as in [tap]: on a busy machine the page is still being drawn. */
    private fun shown(text: String) {
        until("$text, to read") { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }

    /** [text] in Inbox's list just after a decision: the list is read again beside it, and its new rows push [text] out of view between the scroll and the look; so both again until then. */
    private fun shownInListReadAgain(text: String) = until("$text, in view") { runCatching { shown(text) }.isSuccess }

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

    /** Waited for first: Inbox's own row says "Title of" too, so [openItem] can be back before the item is drawn. */
    private fun look() {
        val tick = hasText("I have looked at everything above", substring = true) and hasClickAction()
        until("the tick of \"I have looked\"") { compose.onAllNodes(tick).fetchSemanticsNodes().isNotEmpty() }
        reach(compose.onNode(tick)).performClick()
    }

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
        // b132: the amount on its own first line of each row; the title and the sender under it.
        waitFor("Title of payment · From A. Example")
        assertEquals("the amount, on its own line, in the payment row and the purchase row", 2, compose.onAllNodesWithText("₹1,50,000.00").fetchSemanticsNodes().size)
        shown("Payment to approve")
        shown("Purchase to approve")
        shown("Leave to approve")
        assertEquals(1, read.count { it.method == OtherApprovals.LIST })
        assertEquals(emptyMap<String, String?>(), read.single { it.method == OtherApprovals.LIST }.args)
    }

    /** P27 to P29: the row says what it is for above its title; the page under the title and in the card. */
    @Test
    fun p27_p29_theRowAndThePageSayWhatTheDocumentIsFor() {
        context = mapOf("project" to "PRJ-1", "project_label" to "Bypass", "project_count" to "1", "project_labels" to "[]", "site" to "h4sh", "site_label" to "Site A",
            "department" to "Stores", "cost_center" to "Plant", "party_label" to "Road Office", "due_at" to null)
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Bypass · Stores · Road Office\nTitle of payment · From A. Example")
        absent("Project: ") // the row has the bare name
        absent("(some lines)")
        jump()
        waitFor("Party: Road Office")
        for (line in listOf("Project: Bypass", "Site: Site A", "Department: Stores", "Cost centre: Plant", "Party: Road Office")) reach(compose.onNodeWithText(line)).assertIsDisplayed()
        for (never in listOf("PRJ-1", "h4sh", "Multiple projects", "Not tied to a project")) absent(never)
        approve()
        waitSent(1)
        assertEquals("the question is the one it always was", listOf("Approve payment ₹1,50,000.00: Title of payment"), signed)
        assertEquals("no name is sent back", setOf("doctype", "name", "action", "version", "state", "request_id"), sent.single().args.keys)
    }

    /** P29b: one project and cost centre that are not for every line: said in the row and on the page. */
    @Test
    fun p29b_aDocumentOnlyPartlyForAProjectSaysSo() {
        context = mapOf("project_label" to "Bypass", "project_count" to "1", "project_partial" to "true", "cost_center" to "Plant", "cost_center_partial" to "true")
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Bypass (some lines)\nTitle of payment")
        jump()
        waitFor("Cost centre: Plant (some lines)")
        reach(compose.onNodeWithText("Project: Bypass (some lines)")).assertIsDisplayed()
    }

    @Test
    fun p27_severalProjectsAreCountedInTheRowAndNamedOnThePage() {
        context = mapOf("project_label" to null, "project_count" to "2", "project_labels" to """["Bypass", "Canal"]""")
        show()
        goTo = Place.INBOX
        compose.waitForIdle()
        waitFor("Multiple projects (2)\nTitle of payment")
        jump()
        waitFor("Project: Canal")
        reach(compose.onNodeWithText("Multiple projects (2)")).assertIsDisplayed()
        shown("Project: Bypass")
    }

    @Test
    fun p28_notTiedToAProjectIsSaidOnlyWhenTheServerCountedNone() {
        context = mapOf("project_count" to "0", "project_labels" to "[]")
        openItem()
        waitFor("Its lines, taxes and attachments")
        reach(compose.onNodeWithText("Not tied to a project")).assertIsDisplayed()
    }

    /** P28, P30: a hidden project, a type with no place for one (leave), an older server and a damaged field: no project line at all. */
    @Test
    fun p28_p30_nothingIsSaidWhereTheServerDidNotSay() {
        show()
        val nothing = listOf<Map<String, String?>>(
            emptyMap(),
            mapOf("project" to null, "project_label" to null, "project_count" to null, "project_labels" to "[]"),
            mapOf("project_count" to "1", "project_label" to null),
            mapOf("project_count" to "many", "project_labels" to "7", "site_label" to "", "party_label" to null),
        )
        for ((i, sends) in nothing.withIndex()) {
            context = sends
            jump(kinds[i].first, About.of(kinds[i].third))
            waitFor("Title of ${kinds[i].third}")
            waitFor("Reference: DOC-${kinds[i].third}")
            for (never in listOf("Not tied to a project", "Multiple projects", "Project: ", "Site: ", "Department: ", "Cost centre: ", "Party: ")) absent(never)
        }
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
        shown("Needs you now")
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
            waitFor("Needs you now")
        }
    }

    /** R12: a workflow document of any other kind (no `about`) opens, is read live and decided with the same signed call. */
    @Test
    fun r12_anyOtherWorkflowDocumentIsDecidedInTheApp() {
        show()
        oneReply = Reply.Answer(200, fields = fields("Task", null) + ("money" to "false"))
        jump("f0000000000000000000000000000000", null)
        waitFor("Document: Task")
        assertTrue(read.any { it.method == OtherApprovals.ONE && it.args["doctype"] == "Journal Entry" })
        look()
        tap("Approve with your fingerprint")
        waitSent(1)
        waitFor("Done: Approve.")
        assertTrue(signed.last(), signed.last().startsWith("Approve task (no amount)"))
        assertEquals("Task", sent.single().args["doctype"])
        absent("on the web")
    }

    @Test
    fun p4_anUnknownKindCodeIsNotDecidedAndNeverPointsToTheWeb() {
        show()
        // An answer that names a kind the app does not know: never a guess, never the web.
        oneReply = Reply.Answer(200, fields = fields("Journal Entry", "loan"))
        jump()
        waitFor(OtherApprovals.NOT_KNOWN)
        absent("with your fingerprint")
        // P26, R11: nothing sends anyone to the web; the whole document opens in the app.
        absent("on the web")
        tap("Show the whole document")
        waitFor("Supplier: Supplier A")
        assertTrue(opened.isEmpty())
    }

    /** R11 (core ApprovalDocument D1 to D9): the whole document, its lines and attachments, in the app; then the decision as before. */
    @Test
    fun r11_theWholeDocumentWithItsLinesAndAttachmentsOpensInTheAppBeforeDeciding() {
        openItem()
        absent("on the web")
        tap("Show the whole document")
        waitFor("Supplier: Supplier A")
        assertEquals(mapOf("doctype" to "Payment Entry", "name" to "DOC-payment"), read.last { it.method == ApprovalDocument.READ }.args)
        shown("Paid Amount: 1,50,000.00")
        shown("Amount: ₹1,50,000.00") // the document page names it so
        shown("Now: Submitted · Pending")
        absent("Amounts in")
        // Not cancelled: no corrected copy offered.
        absent("Make a corrected copy")
        shown("Items (1)")
        shown("Cement 50 kg")
        shown("Rate: 1,500.50")
        shown("Amount: 1,50,050.00")
        // D8: another kind of file is named, never opened or handed on.
        shown(ApprovalDocument.NOT_SHOWN)
        // A picture opens inside the app; Close deletes it.
        tap("Open bill.png · " + com.example.erp.core.DriveFiles.size(png.size.toLong()))
        waitFor("Close")
        val (args, file) = fetched.single()
        assertEquals(mapOf("file_url" to "/private/files/bill.png"), args)
        tap("Close")
        waitFor("Supplier: Supplier A")
        compose.waitUntil(WAIT_MS) { file.parentFile?.exists() == false }
        // A file that is not what its name says is not shown, and does not stay.
        tap("Open fake.png · 1 KB")
        waitFor(ApprovalDocument.NOT_WHAT_IT_SAYS)
        assertTrue(fetched.last().second.parentFile?.exists() == false)
        // Back to the approval; the decision is as before, signed once.
        tap("Back to the approval")
        waitFor("I have looked at everything above")
        approve()
        waitSent(1)
        assertEquals(listOf("Approve payment ₹1,50,000.00: Title of payment"), signed)
    }

    /** R11, D8 (Opus, 13 Dec): an open attachment lives only under the sweep's folder: lock and sign-out delete it. */
    @Test
    fun r11_anOpenAttachmentGoesAtLockAndSignOut() {
        openItem()
        tap("Show the whole document")
        tap("Open bill.png · " + com.example.erp.core.DriveFiles.size(png.size.toLong()))
        waitFor("Close")
        val file = fetched.single().second
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.content.Context>()
        assertTrue(file.canonicalPath.startsWith(DriveOpen.root(context).canonicalPath + java.io.File.separator))
        assertTrue(file.exists())
        // What the lock (DriveOpen.sweepAtLock) and every sign-out and wipe (forgetServerFiles) run.
        forgetServerFiles(context)
        assertTrue(!file.exists() && file.parentFile?.exists() == false)
    }

    /** R11, D8: a viewer still reading when the lock's sweep comes never makes the file again ([ReadOnlyOpen]). */
    @Test
    fun r11_readingASweptAttachmentNeverMakesItAgain() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.content.Context>()
        val swept = java.io.File(DriveOpen.folder(DriveOpen.root(context)), "bill.png")
        assertEquals(null, picture(swept, 4096))
        assertTrue("a read made the file", !swept.exists())
    }

    /** R11, D8: an attachment that comes after the lock's one sweep does not stay (as DF14 in ServerFilesTest). */
    @Test
    fun r11_anAttachmentFetchedAfterTheLocksSweepDoesNotStay() {
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.content.Context>()
        val doc = com.example.erp.core.DocFile("bill.png", "/private/files/bill.png", png.size.toLong(), com.example.erp.core.DriveView.PICTURE)
        Session.lock()
        DriveOpen.sweep(context)
        val got = ServerApprovals(reader, writer, Tracer(), fetcher).fetch(doc, DriveOpen.root(context))
        assertEquals("the file came whole, after the sweep", 1, fetched.size)
        assertTrue(DriveOpen.root(context).walkTopDown().none { it.isFile })
        assertEquals(com.example.erp.core.DriveFiles.LOST, (got as com.example.erp.core.DriveGot.No).sentence)
    }

    /** R11, D8: leaving the page while a file still comes leaves no file behind. */
    @Test
    fun r11_leavingDuringADownloadLeavesNoFile() {
        val gate = java.util.concurrent.CountDownLatch(1)
        fetchHang = gate
        openItem()
        tap("Show the whole document")
        tap("Open bill.png · " + com.example.erp.core.DriveFiles.size(png.size.toLong()))
        waitFor("Fetching the attachment.")
        tap("Back to the approval")
        waitFor("I have looked at everything above")
        gate.countDown()
        compose.waitUntil(WAIT_MS) { fetched.isNotEmpty() }
        compose.waitUntil(WAIT_MS) { fetched.single().second.parentFile?.exists() == false }
        absent("Close")
    }

    /** R11, D8: a refusal of `download_file` says why, and keeps nothing. */
    @Test
    fun r11_aRefusedDownloadSaysWhy() {
        openItem()
        tap("Show the whole document")
        val label = "Open bill.png · " + com.example.erp.core.DriveFiles.size(png.size.toLong())
        waitFor("Supplier: Supplier A")
        fetchRefused = Fetched.Refused(401, null)
        tap(label)
        waitFor(com.example.erp.core.DriveFiles.SIGNED_OUT)
        fetchRefused = Fetched.Refused(403, null)
        tap(label)
        waitFor(ApprovalDocument.FILE_NOT_ALLOWED)
        absent("Close")
        val context = androidx.test.core.app.ApplicationProvider.getApplicationContext<android.content.Context>()
        assertTrue(DriveOpen.root(context).listFiles().isNullOrEmpty())
    }

    /** P6b (Opus, 13 Dec): an amount without its currency is never shown as rupees and is never decided. */
    @Test
    fun p6b_anAmountWithoutItsCurrencyIsNotDecided() {
        currency = null
        openItem()
        shown("Currency not sent")
        shown(OtherApprovals.CURRENCY_MISSING)
        absent("₹")
        absent("with your fingerprint")
    }

    /** R11, D6b: a document too large for the phone says so, with no Try again that cannot help. */
    @Test
    fun r11_aDocumentTooLargeSaysSo() {
        documentReply = Reply.Answer(413, fields = mapOf("code" to ApprovalDocument.TOO_LARGE_CODE))
        openItem()
        tap("Show the whole document")
        waitFor(ApprovalDocument.TOO_LARGE)
        absent("Try again")
    }

    /** The document page alone, as an approval opens it; [metered]: the phone is on mobile data. */
    private fun showDocument(metered: Boolean = false, sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> signed += what; done(true, null) }) {
        InboxIds.clear()
        val server = ServerApprovals(reader, writer, Tracer(), fetcher)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                DocumentPage(server, "Payment Entry", "DOC-payment", "Payment to approve", sign, onBack = {}, metered = { metered })
            }
        }
    }

    /** P388 (the owner's review of #562): an approval, its whole document and a list row with an amount are in no picture the app takes by itself. */
    @Test
    fun p388_approvalsWithAmountsAreInNoPictureTakenByItself() {
        openItem()
        assertEquals("the approval", 1, PhoneReports.payShown.get())
        tap("Show the whole document")
        waitFor("Back to the approval")
        assertEquals("its document, over it", 2, PhoneReports.payShown.get())
        tap("Back to the approval")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        waitFor("Title of payment · From A. Example")
        compose.waitForIdle()
        assertEquals("the two rows with an amount", 2, PhoneReports.payShown.get())
    }

    /** R11, D7 (DF19, Opus recheck): a large attachment on mobile data is asked about first; Cancel fetches nothing. */
    @Test
    fun r11_aLargeAttachmentOnMobileDataIsAskedAboutFirst() {
        bigFile = 21_000_000
        showDocument(metered = true)
        tap("Open plan.pdf · 21.0 MB")
        waitFor(com.example.erp.core.DriveFiles.dataQuestion(21_000_000))
        tap("Cancel")
        compose.waitForIdle()
        absent(com.example.erp.core.DriveFiles.dataQuestion(21_000_000))
        assertTrue(fetched.isEmpty())
        // A small one is not asked about, even on mobile data.
        tap("Open bill.png · " + com.example.erp.core.DriveFiles.size(png.size.toLong()))
        waitFor("Close")
        assertEquals(1, fetched.size)
    }

    /** R15, SD13 (Opus recheck): reopened while the outbox keeps its signed corrected copy: said so, no form, no Try again. */
    @Test
    fun r15_aCorrectedCopyTheOutboxKeepsIsSaidWithoutAForm() {
        docstatus = 2
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(ApprovalDocument.AMEND, mapOf("doctype" to "Payment Entry", "name" to "DOC-payment", "version" to version, "reason" to "wrong rate", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            showDocument()
            waitFor("Now: Cancelled")
            shown(ApprovalDocument.KEPT)
            absent("Make a corrected copy with your fingerprint")
            absent("Try again")
            // The outbox finished it while the page is open: read again, the kept line gone, nothing stale.
            val before = read.count { it.method == ApprovalDocument.READ }
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Now").fetchSemanticsNodes(); read.count { it.method == ApprovalDocument.READ } > before }
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(ApprovalDocument.KEPT, substring = true).fetchSemanticsNodes().isEmpty() }
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** R15, SD6 (Opus confirm): reopened without signal while the outbox keeps its corrected copy: the kept line still shows. */
    @Test
    fun r15_aKeptCorrectedCopyIsSaidEvenWhenTheDocumentCannotBeRead() {
        documentReply = Reply.NoConnection("timeout")
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(ApprovalDocument.AMEND, mapOf("doctype" to "Payment Entry", "name" to "DOC-payment", "version" to version, "reason" to "wrong rate", "request_id" to "req-2"), "req-2", "eyJ1Ijoi.MEUCIQ"))
            showDocument()
            waitFor(ApprovalDocument.UNREADABLE)
            shown(ApprovalDocument.KEPT)
            absent("Make a corrected copy with your fingerprint")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** R11, D6: a document the person may not read, or that cannot be read, is said, with Try again where it helps. */
    @Test
    fun r11_aDocumentThatCannotBeReadIsSaid() {
        documentReply = Reply.Answer(403)
        openItem()
        tap("Show the whole document")
        waitFor("You may not open this, or it no longer waits.")
        documentReply = Reply.NoConnection("timeout")
        tap("Back to the approval")
        tap("Show the whole document")
        waitFor(ApprovalDocument.UNREADABLE)
        shown(com.example.erp.core.Recovery.BY_ITSELF)
        absent("Try again") // the app reads it again by itself; the button comes once its own tries have slowed down
        var tries = 0
        while (!Recover.slow && tries++ < 10) {
            val at = Recover.clock() + 20_000
            Recover.clock = { at }
            Recover.tick(open = true)
            androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
            waitFor(ApprovalDocument.UNREADABLE)
            compose.waitForIdle()
        }
        assertTrue(Recover.slow)
        waitFor("Try again")
        documentReply = null
        tap("Try again")
        waitFor("Supplier: Supplier A")
    }

    private fun documentReads() = read.count { it.method == ApprovalDocument.READ }

    /** Three passes with the connection back, each with the time a reading would need to go out: none does. */
    private fun noReadingByItself(why: String) {
        val before = documentReads()
        repeat(3) { passNow(); compose.waitForIdle(); Thread.sleep(100) }
        assertEquals(why, before, documentReads())
    }

    /** P2 D5: without a connection at first, the whole document is read again without a tap once it is back; then no more. */
    @Test
    fun theWholeDocumentIsReadAgainWhenTheConnectionReturns() {
        documentReply = Reply.NoConnection("timeout")
        showDocument()
        waitFor(ApprovalDocument.UNREADABLE)
        documentReply = null
        passNow()
        waitFor("Supplier: Supplier A")
        noReadingByItself("the document stands there: nothing is read")
    }

    /** The table agreed on 28 Dec 2026: a server that asked to wait is not "no connection"; it is read again shortly, by itself. */
    @Test
    fun aBusyServersWholeDocumentIsReadAgainShortly() {
        documentReply = Reply.Answer(429)
        showDocument()
        waitFor(com.example.erp.core.Why.SLOW_DOWN.sentence)
        shown(com.example.erp.core.Recovery.BY_ITSELF_SOON)
        absent("no connection")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        absent("Try again")
        documentReply = null
        passNow()
        waitFor("Supplier: Supplier A")
    }

    /** A server that failed says only the short text, never "no connection", and is read again by itself. */
    @Test
    fun aFailingServersWholeDocumentSaysTheShortText() {
        documentReply = Reply.Answer(500)
        showDocument()
        waitFor(com.example.erp.core.Recovery.byItself(com.example.erp.core.Why.SERVER_FAILED))
        absent(com.example.erp.core.Why.SERVER_FAILED.sentence)
        absent("no connection")
        assertEquals(0, compose.onAllNodes(hasText("Try again") and hasClickAction()).fetchSemanticsNodes().size)
        documentReply = null
        passNow()
        waitFor("Supplier: Supplier A")
    }

    /** P2 D5: a refusal is not asked again by itself, also one that keeps its "Try again". */
    @Test
    fun aRefusedWholeDocumentIsNotReadByItself() {
        documentReply = Reply.Answer(403)
        showDocument()
        waitFor("You may not open this, or it no longer waits.")
        absent("Trying...")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        absent("Try again")
        noReadingByItself("refused")
    }

    @Test
    fun aRefusalWithTryAgainIsNotReadByItself() {
        documentReply = Reply.Answer(417, fields = mapOf("code" to "some_refusal"))
        showDocument()
        waitFor(ApprovalDocument.UNREADABLE)
        shown("Try again")
        absent("Trying...")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        noReadingByItself("refused")
    }

    /** P2 D5: while the outbox holds the signed corrected copy, the page is not read by a pass; it is once the hold ends. */
    @Test
    fun anUnreadDocumentIsNotReadByItselfWhileItsCorrectedCopyIsHeld() {
        documentReply = Reply.NoConnection("timeout")
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
        try {
            assertTrue(box.keepDecision(ApprovalDocument.AMEND, mapOf("doctype" to "Payment Entry", "name" to "DOC-payment", "version" to version, "reason" to "wrong rate", "request_id" to "req-3"), "req-3", "eyJ1Ijoi.MEUCIQ"))
            showDocument()
            waitFor(ApprovalDocument.UNREADABLE)
            shown(ApprovalDocument.KEPT)
            absent("Trying...")
            absent(com.example.erp.core.Recovery.BY_ITSELF)
            documentReply = null
            noReadingByItself("held")
            box.forget()
            waitFor("Supplier: Supplier A")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /**
     * P2 D5: a document that stands there is not read by a pass while its corrected copy is asked or sent. This does not
     * prove the page's own `!asking && !sending`: a copy is only asked from a document that was read, and every reading anew
     * comes after its final answer or the hold's end, so "not read" and "asked or sent" never stand together. It is a safety.
     */
    @Test
    fun aDocumentThatWasReadIsNotReadAgainWhileItsCorrectedCopyIsAskedOrSent() {
        docstatus = 2
        val finger = java.util.concurrent.atomic.AtomicReference<((Boolean, String?) -> Unit)?>()
        val sending = java.util.concurrent.CountDownLatch(1)
        beforeAnswer = { _, _ -> sending.await(20, java.util.concurrent.TimeUnit.SECONDS) }
        try {
            showDocument(sign = { _, done -> finger.set(done) })
            waitFor("Now: Cancelled")
            compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("wrong rate")
            tap("Make a corrected copy with your fingerprint")
            compose.waitUntil(WAIT_MS) { finger.get() != null }
            noReadingByItself("asked")
            compose.runOnIdle { finger.get()!!(true, null) }
            waitSent(1)
            noReadingByItself("being sent")
        } finally {
            sending.countDown()
        }
    }

    /** R15 (core ApprovalDocument D9, D10): a cancelled document's corrected copy: a reason, one fingerprint, one request ID. */
    @Test
    fun r15_aCancelledDocumentGetsACorrectedCopySignedOnce() {
        docstatus = 2
        openItem()
        tap("Show the whole document")
        waitFor("Now: Cancelled")
        // Without a reason nothing is asked or sent.
        tap("Make a corrected copy with your fingerprint")
        waitFor(ApprovalDocument.REASON_SHORT)
        assertTrue(signed.isEmpty())
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("wrong rate")
        answers += Reply.NoConnection("timeout", sent = true)
        tap("Make a corrected copy with your fingerprint")
        waitSent(1)
        assertEquals(listOf("Make a corrected copy of DOC-payment: Title of payment. Reason: wrong rate"), signed)
        val call = sent.single()
        assertEquals(ApprovalDocument.AMEND, call.method)
        assertEquals(mapOf("doctype" to "Payment Entry", "name" to "DOC-payment", "version" to version, "reason" to "wrong rate"), call.args - "request_id")
        // The answer was lost: Try again sends the same request with the same ID.
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "doctype" to "Payment Entry", "name" to "DOC-payment-1", "amended_from" to "DOC-payment", "state" to "Draft", "version" to "v2"))
        tap("Try again")
        waitSent(2)
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
        waitFor("Done: the corrected copy DOC-payment-1 is made as a draft.")
        absent("on the web")
    }

    /** The copy was made, then the document was asked to wait: "Didn't work." would be taken for the copy. */
    @Test
    fun aDocumentThatMustWaitNeverReadsAsAFailedCorrectedCopy() {
        docstatus = 2
        showDocument()
        waitFor("Now: Cancelled")
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("wrong rate")
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "doctype" to "Payment Entry", "name" to "DOC-payment-1", "amended_from" to "DOC-payment", "state" to "Draft", "version" to "v2"))
        documentReply = Reply.Answer(429)
        tap("Make a corrected copy with your fingerprint")
        waitFor("Done: the corrected copy DOC-payment-1 is made as a draft.")
        waitFor("Please try again later.")
        absent("Didn't work.")
    }

    /** R15, D10: a corrected copy made earlier is named; nothing new is made. */
    @Test
    fun r15_anAmendmentMadeEarlierIsNamed() {
        docstatus = 2
        openItem()
        tap("Show the whole document")
        waitFor("Now: Cancelled")
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("wrong rate")
        answers += Reply.Answer(417, fields = mapOf("code" to "already_amended", "amended" to "DOC-payment-1"))
        tap("Make a corrected copy with your fingerprint")
        waitFor("A corrected copy was made already: DOC-payment-1. Nothing new was made.")
        assertEquals(1, sent.size)
    }

    @Test
    fun p6_aHiddenAmountSaysItIsHiddenNeverZero() {
        amount = null
        openItem()
        shown("Amount hidden from you")
        absent("₹")
        absent("0.00")
        shown(OtherApprovals.AMOUNT_MISSING)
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
        waitFor("Needs you now")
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
        reach(compose.onNodeWithText("Amount: ₹1,50,000.00")).assertIsDisplayed() // main's words, in its own block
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
        waitFor("Needs you now")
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
            waitFor("Needs you now")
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
        waitFor("Needs you now")
        tap("Payment to approve")
        waitFor(OtherApprovals.CHECK_FAILED)
        absent("did not reach the company system")
        absent("with your fingerprint")
        // b137: asked again by itself; the server never got it: only then the person's Try again.
        waitFor(com.example.erp.core.Recovery.NOT_RECEIVED)
        tap("Try again")
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals("exactly the request first sent, with its ID", sent[0].args, sent[1].args)
        assertEquals(3, read.count { it.method == Requests.STATUS })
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
        waitFor(com.example.erp.core.Recovery.NOT_RECEIVED)
        tap("Try again")
        waitFor(OtherApprovals.AMOUNT_MISSING)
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
        waitFor("Needs you now")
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

    /** The dialog's "Sign out", once it has read what waits. */
    private fun signOutInDialog() {
        val button = hasText("Sign out") and androidx.compose.ui.test.isEnabled() and hasClickAction() and androidx.compose.ui.test.hasAnyAncestor(androidx.compose.ui.test.isDialog())
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(button).fetchSemanticsNodes().isNotEmpty() }
        compose.onNode(button).performClick()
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
        signOutInDialog()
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
        signOutInDialog()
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
        // P319 (owner's review): not kept here (no outbox in this test): never a "Try again"; the page sends the same
        // request again by itself at the app's next pass, with no new fingerprint.
        absent("Try again")
        assertEquals(1, sent.size)
        passNow()
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals(sent[0].args["request_id"], sent[1].args["request_id"])
        assertEquals(sent[0].args, sent[1].args)
        assertEquals("one fingerprint for both sends", 1, signed.size)
    }

    /** P319 (Opus review): a busy payment is not kept and never sent again by itself; the page reads it again and the person decides again there. */
    @Test
    fun p16_aBusyPaymentIsDecidedAgainOnThePageNeverByItself() {
        answers += Reply.Answer(409, SignedDecision.BUSY_NOT_KEPT, mapOf("code" to SignedDecision.BUSY_NOT_KEPT_CODE))
        openItem()
        val before = read.count { it.method == OtherApprovals.ONE }
        approve()
        waitFor(SignedDecision.BUSY_NOT_KEPT)
        compose.waitUntil(WAIT_MS) { read.count { it.method == OtherApprovals.ONE } > before }
        waitFor("Title of payment")
        shown(SignedDecision.BUSY_NOT_KEPT)
        compose.waitForIdle()
        passNow()
        compose.waitForIdle()
        assertEquals("never sent again by itself", 1, sent.size)
        assertEquals(1, signed.size)
        // Asked again: "I have looked" anew, then a new fingerprint and a new request.
        absent("with your fingerprint")
        approve()
        waitSent(2)
        waitFor("Done: Approve.")
        assertEquals(2, signed.size)
        assertTrue(sent[0].args["request_id"] != sent[1].args["request_id"])
    }

    /**
     * A payment approved and answered busy, up to the frame in which its second read starts. That read is held by the
     * answered latch, and no frame is drawn from here on until the test lets the clock run again.
     */
    private fun busyThenReadingAgain(): java.util.concurrent.CountDownLatch {
        answers += Reply.Answer(409, SignedDecision.BUSY_NOT_KEPT, mapOf("code" to SignedDecision.BUSY_NOT_KEPT_CODE))
        openItem()
        look()
        waitFor("Approve with your fingerprint")
        val button = reach(compose.onNode(hasText("Approve with your fingerprint") and hasClickAction()))
        compose.waitForIdle()
        val gate = java.util.concurrent.CountDownLatch(1)
        hang = gate
        val before = read.count { it.method == OtherApprovals.ONE }
        compose.mainClock.autoAdvance = false
        button.performClick()
        repeat(500) {
            compose.mainClock.advanceTimeByFrame()
            // Time for the calls' own threads, so the frame that starts the read is the last one drawn.
            Thread.sleep(20)
            if (read.count { it.method == OtherApprovals.ONE } > before) return gate
        }
        throw AssertionError("never read again")
    }

    /** From the first frame after the busy answer the item read before is gone: nothing can be tapped on it. */
    @Test
    fun p16_theItemReadBeforeIsGoneFromTheFirstFrameAfterTheBusyAnswer() {
        val gate = busyThenReadingAgain()
        try {
            absent("Title of payment")
            absent("with your fingerprint")
        } finally {
            gate.countDown()
        }
    }

    /** The second read ends before the next frame is drawn, with the same version: "I have looked" is off all the same. */
    @Test
    fun p16_iHaveLookedIsAskedAnewHoweverQuicklyTheItemIsReadAgain() {
        busyThenReadingAgain().countDown()
        // The page's steps after the read, each on its own thread and back, with no frame between them.
        repeat(20) {
            Thread.sleep(10)
            compose.mainClock.scheduler.runCurrent()
        }
        compose.mainClock.autoAdvance = true
        waitFor(SignedDecision.BUSY_NOT_KEPT)
        compose.waitForIdle()
        shown("Title of payment")
        absent("with your fingerprint")
        assertEquals(1, sent.size)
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
        waitFor(com.example.erp.core.Recovery.NOT_RECEIVED)
        reach(compose.onNode(hasText("Try again") and hasClickAction())).assertIsDisplayed()
        // A damaged item: nothing is shown as if it were empty.
        tap("Back to the list")
        oneReply = Reply.Answer(200, fields = fields("Payment Entry", "payment") + ("amount" to "1,50,000"))
        // From the list: a second alert tap for the same item is the frame's (see the report on InboxJump).
        tap("Payment to approve")
        waitFor(OtherApprovals.UNREADABLE)
        absent("with your fingerprint")
    }

    /** b137 (G5): an answer that cannot be read is checked by itself: `request_status` says done, its first answer stands, no tap. */
    @Test
    fun anUnreadableAnswerIsCheckedBySelfAndItsFirstAnswerShown() {
        answers += Reply.Answer(200, fields = mapOf("state" to "Approved"))
        val done = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "done", "state": "Approved", "request_id": "x"}}]"""))
        statuses += done
        statuses += done
        openItem()
        approve()
        waitFor("Done: Approve. It is now “Approved”.")
        absent("Try again")
        assertEquals("nothing sent again", 1, sent.size)
        assertEquals("asked about the same request", sent[0].args["request_id"], read.first { it.method == Requests.STATUS }.args["request_id"])
    }

    /** Opus b137 (4): arrived, but its first answer cannot be read either: stuck, so "Try again" (the same request) is offered. */
    @Test
    fun anArrivedDecisionWhoseFirstAnswerIsUnreadableOffersTryAgain() {
        answers += Reply.Answer(200, fields = mapOf("state" to "Approved"))
        val doneUnread = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90", "found" to "[]"))
        statuses += doneUnread
        statuses += doneUnread
        openItem()
        approve()
        waitFor("Try again")
        assertEquals("nothing sent again by itself", 1, sent.size)
        tap("Try again")
        compose.waitUntil(WAIT_MS) { sent.size >= 2 }
        assertEquals("the same request", sent[0].args["request_id"], sent[1].args["request_id"])
    }

    /**
     * The app's own seconds (its watcher's tick), one at every look, until `request_status` was asked [n] times. Not one
     * forced pass: "Checking by itself" shows from the first ask on, and a pass while that ask is on its way asks nothing.
     * "Try again" is never offered meanwhile, also after an answer that says the server is still at it.
     */
    private fun secondsUntilAsked(n: Int) = compose.waitUntil(WAIT_MS) {
        val at = Recover.clock() + 1_000
        Recover.clock = { at }
        Recover.tick(open = true)
        androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
        absent("Try again")
        read.count { it.method == Requests.STATUS } >= n
    }

    /** b137 (G5): still being carried out: "Checking by itself", no button, then done at the next recovery pass. */
    @Test
    fun anUnreadableAnswerStillRunningIsAskedAgainAtThePass() {
        answers += Reply.Answer(200, fields = mapOf("state" to "Approved"))
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress", "keep_days" to "90", "found" to "[]"))
        openItem()
        approve()
        waitFor(com.example.erp.core.Recovery.ASKING)
        absent("Try again")
        val done = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "done", "state": "Approved", "request_id": "x"}}]"""))
        statuses += done
        statuses += done
        secondsUntilAsked(2)
        waitFor("Done: Approve.")
        assertEquals(1, sent.size)
    }

    /** A pass that comes while the first check is still on its way asks nothing twice, and the app asks again by itself later. */
    @Test
    fun aPassDuringTheFirstCheckIsNotTheLastOne() {
        answers += Reply.Answer(200, fields = mapOf("state" to "Approved"))
        statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "in_progress", "keep_days" to "90", "found" to "[]"))
        val done = Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
            "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "done", "state": "Approved", "request_id": "x"}}]"""))
        statuses += done
        statuses += done
        val gate = java.util.concurrent.CountDownLatch(1)
        statusHang = gate
        try {
            openItem()
            approve()
            waitFor(com.example.erp.core.Recovery.ASKING)
            compose.waitUntil(WAIT_MS) { read.any { it.method == Requests.STATUS } }
            passNow()
            compose.waitForIdle()
            // The checks run on the IO threads, which take their work in order: a second one started by the pass is almost certainly counted by now.
            kotlinx.coroutines.runBlocking(kotlinx.coroutines.Dispatchers.IO) {}
            assertEquals("the pass asks nothing while the first check is on its way", 1, read.count { it.method == Requests.STATUS })
        } finally {
            gate.countDown()
        }
        secondsUntilAsked(2)
        waitFor("Done: Approve.")
        assertEquals("the first check, the one after it, and the reading of the first answer", 3, read.count { it.method == Requests.STATUS })
        assertEquals(1, sent.size)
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

    /** b129: on a payment's page the look and the server's actions are at the foot, on screen; a decision done is in "Done today". */
    @Test
    fun b129_thePaymentsDecisionsAreInTheBar_andADecisionDoneIsInDoneToday() {
        openItem()
        absent("with your fingerprint")
        compose.onNode(hasText("I have looked at everything above") and hasClickAction()).assertIsDisplayed().performClick()
        compose.onNode(hasText("Approve with your fingerprint") and hasClickAction()).assertIsDisplayed()
        // Not offered by this frame (no reminders given): no reminder on the page.
        absent(AlertCenter.remindLabel())
        compose.onNode(hasText("Approve with your fingerprint") and hasClickAction()).performClick()
        waitSent(1)
        waitFor("Done: Approve.")
        tap("Back to the list")
        waitFor("Done today")
        // No `intents` from the server: the action's own name and a neutral mark, never a tick read from the label.
        shownInListReadAgain("Approve: done ")
        absent("Reject with your fingerprint")
    }

    /** Opus review of P320: "Done today" takes its mark from the server's `intents`: a negative "Decline" is a cross, "Decline: done". */
    @Test
    fun p320_aNegativeIntentOnDeclineIsDoneWithTheCross() {
        actions = """["Approve", "Decline"]"""
        intents = """{"Approve": "positive", "Decline": "negative"}"""
        openItem()
        look()
        compose.onNode(hasText("Decline with your fingerprint") and hasClickAction()).performScrollTo().performClick()
        waitSent(1)
        tap("Back to the list")
        waitFor("Done today")
        shownInListReadAgain("Decline: done ")
        assertEquals(false, InboxIds.doneToday(java.time.LocalDateTime.now()).single().ok)
    }

    /** Review of 628e1cdd (7): a button's look never comes from its words. Without the server's `intents` every action is the same outlined button. */
    @Test
    fun b132_actionButtonsLookAlikeWithoutIntents() {
        openItem()
        look() // the buttons come after the tick
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithTag(ACTION_PLAIN).fetchSemanticsNodes().size == 2 }
        assertEquals(0, compose.onAllNodesWithTag(ACTION_PRIMARY).fetchSemanticsNodes().size + compose.onAllNodesWithTag(ACTION_DANGER).fetchSemanticsNodes().size)
        shown("Reject with your fingerprint")
        shown("Approve with your fingerprint")
    }

    /** Review of 628e1cdd (7): with `intents`, positive is the primary button and negative the outlined danger one. */
    @Test
    fun b132_intentsPickThePrimaryAndTheDangerLook() {
        intents = """{"Approve": "positive", "Reject": "negative"}"""
        openItem()
        look()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithTag(ACTION_PRIMARY).fetchSemanticsNodes().size == 1 }
        assertEquals(1, compose.onAllNodesWithTag(ACTION_DANGER).fetchSemanticsNodes().size)
        assertEquals(0, compose.onAllNodesWithTag(ACTION_PLAIN).fetchSemanticsNodes().size)
        compose.onAllNodesWithTag(ACTION_PRIMARY)[0].assert(hasText("Approve with your fingerprint", substring = true))
    }

    /** R15: the page's own corrected copy, held by the outbox for a moment after a `busy`: its result stays, with no second form. */
    @Test
    fun r15_aCorrectedCopyAnsweredBusyFirstStillSaysItsResult() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        docstatus = 2
        showDocument()
        waitFor("Now: Cancelled")
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("wrong rate")
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "doctype" to "Payment Entry", "name" to "DOC-payment-1", "amended_from" to "DOC-payment", "state" to "Draft", "version" to "v2"))
        tap("Make a corrected copy with your fingerprint")
        busy.finish()
        waitFor("Done: the corrected copy DOC-payment-1 is made as a draft.")
        waitFor("Now: Cancelled")
        absent("Make a corrected copy with your fingerprint")
        assertEquals(1, sent.size)
        // A later hold that ends still reads the page again.
        val before = read.count { it.method == ApprovalDocument.READ }
        busy.laterHold(sent[0].method, sent[0].args)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Now").fetchSemanticsNodes(); read.count { it.method == ApprovalDocument.READ } > before }
        absent("Done: the corrected copy")
    }

    /** R15: the page's own answer is "kept", but the outbox finished it before the page was drawn with the hold: read again, once. */
    @Test
    fun r15_aKeptCorrectedCopyTheOutboxFinishedUnseenIsReadAgain() = BusyFirst(compose).use { busy ->
        beforeAnswer = busy::sending
        docstatus = 2
        showDocument()
        waitFor("Now: Cancelled")
        compose.onNode(androidx.compose.ui.test.hasSetTextAction()).performTextInput("wrong rate")
        answers += Reply.NoConnection("timeout", sent = true, kept = true)
        val before = read.count { it.method == ApprovalDocument.READ }
        tap("Make a corrected copy with your fingerprint")
        busy.finish()
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Now").fetchSemanticsNodes(); read.count { it.method == ApprovalDocument.READ } > before }
        waitFor("Now: Cancelled")
        absent(ApprovalDocument.KEPT)
        assertEquals("read again once", before + 1, read.count { it.method == ApprovalDocument.READ })
        assertEquals(1, sent.size)
    }

    /** P320 with P319: a `busy` decision the page sends again by itself is in "Done today" once, with the intent it was first sent with. */
    @Test
    fun p320_aBusyDecisionThePageSentAgainIsInDoneTodayOnce() {
        intents = """{"Approve": "positive", "Reject": "negative"}"""
        answers += Reply.Answer(409, "Someone else is deciding this right now.", mapOf("code" to "busy"))
        openItem()
        approve()
        waitFor("Someone else is deciding this right now.")
        assertEquals("not done yet", 0, InboxIds.doneToday(java.time.LocalDateTime.now()).size)
        passNow()
        waitFor("Done: Approve.")
        val done = InboxIds.doneToday(java.time.LocalDateTime.now()).single()
        assertEquals("Approved" to true, done.word to done.ok)
    }

    /** P320 with b137: a decision whose first answer the page found by its own check is in "Done today", with its intent. */
    @Test
    fun p320_anAnswerFoundByThePagesOwnCheckIsInDoneToday() {
        intents = """{"Approve": "positive", "Reject": "negative"}"""
        answers += Reply.Answer(200, fields = mapOf("state" to "Approved"))
        repeat(2) {
            statuses += Reply.Answer(200, fields = mapOf("received" to "true", "state" to "done", "keep_days" to "90",
                "found" to """[{"what": "call", "method": "approval_decide", "answer": {"code": "done", "state": "Approved", "request_id": "x"}}]"""))
        }
        openItem()
        approve()
        waitFor("Done: Approve. It is now “Approved”.")
        assertEquals("sent once", 1, sent.size)
        val done = InboxIds.doneToday(java.time.LocalDateTime.now()).single()
        assertEquals("Approved" to true, done.word to done.ok)
    }
}
