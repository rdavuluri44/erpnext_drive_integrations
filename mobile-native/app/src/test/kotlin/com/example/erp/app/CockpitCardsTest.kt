package com.example.erp.app

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasContentDescription
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.onRoot
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.erp.core.Cockpit
import com.example.erp.core.DocLists
import com.example.erp.core.Lead
import com.example.erp.core.NumberCard
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** Cockpit's figures against a pretend server (`cockpit_cards`, then each card's call), shaped as HttpTransport gives them. */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class CockpitCardsTest {
    private companion object {
        const val WAIT_MS = 30_000L

        /** [facts]: what the server says about the card's list (core Cockpit K9), as JSON with a comma after each; none: an older server. */
        fun card(name: String, doctype: String, status: String, currency: String = "", function: String = "Count", facts: String = "") = """{$facts"name": "$name", "label": "$name", "type": "Document Type", "function": "$function",
            "currency": "$currency", "money": ${currency.isNotEmpty()}, "color": "", "show_percentage_stats": false, "call": "${Cockpit.GET_RESULT}",
            "args": {"doc": {"name": "$name", "document_type": "$doctype", "function": "$function", "aggregate_function_based_on": null, "parent_document_type": null},
            "filters": [["$doctype", "status", "=", "$status", false]]}}"""
    }

    @get:Rule
    val compose = createComposeRule()

    /** The network state another test left behind changes the words of a failed reading. */
    @Before
    fun fresh() = Recover.reset()

    private val calls = CopyOnWriteArrayList<Pair<String, Map<String, String?>>>()
    private val figures = ConcurrentHashMap<String, Reply>()

    /** R20: the cards whose list was asked for (CockpitFigures' onList). */
    private val listed = CopyOnWriteArrayList<String>()

    /** R20: `get_list`'s answer for a card's list (DocLists): 21 rows in all, served from `limit_start`; null: [rowsReply]. */
    @Volatile
    private var rowsReply: Reply? = null

    private fun rows(args: Map<String, String?>): Reply = rowsReply ?: run {
        val start = args["limit_start"]!!.toInt()
        val end = minOf(21, start + args["limit_page_length"]!!.toInt())
        Reply.Answer(200, fields = mapOf("value" to "[" + (start + 1..end).joinToString(",") { """{"name": "LA-%04d", "docstatus": 1, "modified": "2026-12-01 08:00:00"}""".format(it) } + "]"))
    }

    /** Set: the card list is held back until the test lets it go (the figures are still loading). */
    @Volatile
    private var held: java.util.concurrent.CountDownLatch? = null

    @Volatile
    private var list: Reply = Reply.Answer(
        200,
        fields = mapOf(
            "cards" to "[${card("Leave applications waiting", "Leave Application", "Open", facts = """"submittable": true, "code_names": false, """)}, ${card("Paid this month", "Payment Entry", "Submitted", "INR", "Sum")}]",
            "skipped" to """[{"name": "Old report", "reason": "report_card"}]""",
        ),
    )

    private val server = ServerCockpit(
        Transport { method, args, _ ->
            calls += method to args
            lanes += OfflineReads.inBackground
            if (method == Cockpit.CARDS) {
                held?.await(WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)
                list
            } else if (method == DocLists.LIST) rows(args)
            else figures[JSONObject(args["doc"]!!).getString("name")] ?: Reply.Answer(500)
        },
    )

    private var quiet: Boolean? = null

    /** b80: whether each call was a background read (lane 3). */
    private val lanes = java.util.concurrent.CopyOnWriteArrayList<Boolean>()

    /** The figures' block on a scrolling page, as Cockpit's page holds it under the attendance cards. */
    private fun show(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) {
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(Look.Gap)) { CockpitFigures(server, onQuiet = { quiet = it }, onList = { listed += it.label }) }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onNodeWithText(text, substring = true)).assertIsDisplayed()
    }
    /** b62: a card's words come with the list, its figure after its own reading: wait for the figure's description. */
    private fun figure(description: String) {
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasContentDescription(description)).fetchSemanticsNodes().isNotEmpty() }
        // b76 (b62 review): exactly one row says it, never two.
        assertEquals(description, 1, compose.onAllNodes(hasContentDescription(description)).fetchSemanticsNodes().size)
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)

    private fun healthy() {
        figures["Leave applications waiting"] = Reply.Answer(200, fields = mapOf("value" to "4"))
        figures["Paid this month"] = Reply.Answer(200, fields = mapOf("value" to "1234567.89"))
    }

    private fun walk(palette: Palette) {
        healthy()
        show(palette)
        shown("₹12,34,567.89")
        shown("Leave applications waiting.")
        absent("web")
        shown("1 of your cards cannot be shown on the phone. Your admin can see why.")
        val root = compose.onRoot().fetchSemanticsNode()
        val min = with(root.layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) assertTrue("${palette.name}: a tap target is too small", node.size.height >= min - 1)
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun onATablet() = walk(Palettes.DARK)

    @Test
    fun eachFigureIsReadAsThePersonWithTheCardsOwnArgumentsAndOpensItsListInTheApp() {
        healthy()
        show()
        shown("₹12,34,567.89")
        val read = calls.filter { it.first == Cockpit.GET_RESULT }
        assertEquals(2, read.size)
        // A good card calls exactly ERPNext's get_result, and nothing else is called (second review nit 1).
        assertEquals(listOf(Cockpit.CARDS, Cockpit.GET_RESULT, Cockpit.GET_RESULT), calls.map { it.first })
        val doc = JSONObject(read[0].second["doc"]!!)
        assertEquals("Leave Application", doc.getString("document_type"))
        assertTrue(doc.isNull("aggregate_function_based_on"))
        assertEquals("""[["Leave Application","status","=","Open",false]]""", read[0].second["filters"])
        // R20: the tap asks for the card's list in the app, never a browser.
        figure("4. Leave applications waiting. Opens its list.")
        reach(compose.onNode(hasText("4") and hasClickAction())).performClick()
        assertEquals(listOf("Leave applications waiting"), listed.toList())
    }

    /** R20 (core DocLists L1 to L3): a card's list in the app: its type with the card's own filters, paged; a row opens the whole document. */
    @Test
    fun aCardsListIsReadWithItsOwnFiltersPagedAndARowOpensTheWholeDocument() {
        val card = NumberCard("Paid this month", "Paid this month", "INR", true, "Sum", Cockpit.GET_RESULT, emptyMap(), "Payment Entry", listOf(listOf("Payment Entry", "posting_date", "Timespan", "this month", false)), opensApproval = true, codeNames = false)
        val documents = CopyOnWriteArrayList<Map<String, String?>>()
        val approvals = ServerApprovals(Transport { method, args, _ -> if (method == com.example.erp.core.ApprovalDocument.READ) documents += args; Reply.Answer(404) }, Transport { _, _, _ -> Reply.Answer(404) }, com.example.erp.core.Tracer())
        var back = 0
        compose.setContent { ErpTheme(Palettes.LIGHT) { CardListScreen(server, card, approvals, { _, done -> done(true, null) }, onBack = { back++ }) } }
        shown("LA-0001")
        val asked = calls.first { it.first == DocLists.LIST }.second
        assertEquals("Payment Entry", asked["doctype"])
        // Exactly the figure's filters: the list never shows more than the figure counts.
        assertEquals("""[["Payment Entry","posting_date","Timespan","this month",false]]""", asked["filters"])
        assertEquals("0", asked["limit_start"])
        absent("LA-0021")
        assertEquals("P388: any kind of document: in no picture the app takes by itself", 1, PhoneReports.payShown.get())
        reach(compose.onNode(hasText("Show more") and hasClickAction())).performClick()
        shown("LA-0021")
        assertEquals("20", calls.last { it.first == DocLists.LIST }.second["limit_start"])
        absent("Show more")
        absent("web")
        reach(compose.onNode(hasText("LA-0002") and hasClickAction())).performClick()
        compose.waitUntil(WAIT_MS) { documents.isNotEmpty() }
        assertEquals("LA-0002", documents.single()["name"])
        assertEquals("Payment Entry", documents.single()["doctype"])
    }

    /** One row in the list of [card], with a pretend approval service; answers the documents it was asked for. */
    private fun showList(card: NumberCard, row: String): List<Map<String, String?>> {
        rowsReply = Reply.Answer(200, fields = mapOf("value" to "[$row]"))
        val documents = CopyOnWriteArrayList<Map<String, String?>>()
        val approvals = ServerApprovals(Transport { method, args, _ -> if (method == com.example.erp.core.ApprovalDocument.READ) documents += args; Reply.Answer(404) }, Transport { _, _, _ -> Reply.Answer(404) }, com.example.erp.core.Tracer())
        compose.setContent { ErpTheme(Palettes.LIGHT) { CardListScreen(server, card, approvals, { _, done -> done(true, null) }, onBack = {}) } }
        return documents
    }

    /** The row says [heading], is no button, and a tap on it asks for no document. */
    private fun plain(heading: String, documents: List<Map<String, String?>>) {
        shown(heading)
        assertEquals(0, compose.onAllNodes(hasText(heading, substring = true) and hasClickAction()).fetchSemanticsNodes().size)
        compose.onNodeWithText(heading, substring = true).performClick()
        compose.waitForIdle()
        assertTrue(documents.isEmpty())
        absent("Draft")
        absent("Submitted")
    }

    /** An admin alert has no approval steps: its title as plain text, no arrow, no tap, no document asked for. */
    @Test
    fun aRowWithoutApprovalStepsIsPlainText() {
        val card = NumberCard("Open admin alerts", "Open admin alerts", null, false, "Count", Cockpit.GET_RESULT, emptyMap(), "System Alert", emptyList<Any?>(), titleField = "title")
        val documents = showList(card, """{"name": "a1b2c3", "docstatus": 0, "modified": "2026-12-26 10:42:00", "title": "Disk nearly full"}""")
        plain("Disk nearly full", documents)
        absent("a1b2c3")
        // The heading says what the list is; the system's own word for it is not shown.
        absent("System Alert")
    }

    /** An older server says nothing about the list: never "opens". */
    @Test
    fun anOlderServerWithoutTheFieldGivesPlainText() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[${card("Paid this month", "Payment Entry", "Submitted", "INR", "Sum")}]", "skipped" to "[]"))
        val old = (server.cards() as com.example.erp.core.Part.Shown).value.cards.single()
        val documents = showList(old, """{"name": "PAY-0001", "docstatus": 1, "modified": "2026-12-26 10:42:00"}""")
        plain("Paid this month, 26-Dec-26, 10:42", documents)
        absent("PAY-0001")
    }

    /** A document opened from a figure has no approval to go back to: only the arrow at the top, which returns to the list. */
    @Test
    fun aFigureListsDocumentHasNoBackToTheApproval() {
        val card = NumberCard("Paid this month", "Paid this month", "INR", true, "Sum", Cockpit.GET_RESULT, emptyMap(), "Payment Entry", emptyList<Any?>(), opensApproval = true, codeNames = false)
        val documents = showList(card, """{"name": "PAY-0001", "docstatus": 1, "modified": "2026-12-26 10:42:00"}""")
        shown("PAY-0001")
        compose.onNode(hasText("PAY-0001") and hasClickAction()).performClick()
        shown("Reference: PAY-0001")
        compose.waitUntil(WAIT_MS) { documents.isNotEmpty() }
        absent("Back to the approval")
        reach(compose.onNode(hasContentDescription("Back") and hasClickAction())).performClick()
        shown("Paid this month")
        absent("Reference: PAY-0001")
    }

    /** A card's list that cannot be read is said, never "nothing in this list". */
    @Test
    fun aCardsListThatCannotBeReadIsNeverEmpty() {
        rowsReply = Reply.Answer(500)
        val card = NumberCard("Paid", "Paid", null, false, "Count", Cockpit.GET_RESULT, emptyMap(), "Payment Entry", emptyList<Any?>())
        compose.setContent { ErpTheme(Palettes.LIGHT) { CardListScreen(server, card, null, { _, done -> done(true, null) }, onBack = {}) } }
        shown("Didn't work.")
        // P412: the short text stands alone.
        absent(Why.SERVER_FAILED.sentence)
        absent("Nothing in this list now.")
    }

    /** R22: the admin sees each skipped card with why, in words; anyone else is told the admin can see why. */
    @Test
    fun theAdminSeesWhyEachCardIsNotShown() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to """[{"name": "Old report", "reason": "report_card"}, {"name": "Script card", "reason": "dynamic_filters"}]"""))
        compose.setContent { ErpTheme(Palettes.LIGHT) { CockpitFigures(server, admin = true) } }
        shown("2 of your cards cannot be shown on the phone. Why:")
        shown("Old report: it is a report card, which the phone cannot read.")
        shown("Script card: its filters are worked out by a script, which the phone cannot run.")
        absent("web")
    }

    /** The test server's shape (5 Dec): a Count card carrying a currency. The count is a plain number, never ₹; with Inbox open it leads there. */
    @Test
    fun anAttendanceCountWithACurrencyIsACountAndOpensInbox() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[${card("Attendance waiting for approval", "Field Attendance Entry", "Submitted", "INR")}, ${card("Attendance waiting for the engineer", "Field Attendance Entry", "Pending Verification", "INR")}]", "skipped" to "[]"))
        figures["Attendance waiting for approval"] = Reply.Answer(200, fields = mapOf("value" to "2"))
        figures["Attendance waiting for the engineer"] = Reply.Answer(200, fields = mapOf("value" to "0"))
        val led = CopyOnWriteArrayList<Lead>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { CockpitFigures(server, open = setOf(Lead.INBOX), onLead = { led += it }) } }
        // The delta of 5 Dec: the chevron shows the row leads somewhere; "Opens Inbox" is for the screen reader; a zero is one quiet line.
        shown("Attendance waiting for approval.")
        absent("Attendance waiting for approval. Opens Inbox.")
        figure("2. Attendance waiting for approval. Opens Inbox.")
        // B1: a zero is its own quiet row in the admin's words, and still leads where its card leads.
        shown("Attendance waiting for the engineer: 0")
        compose.onNode(hasText("Attendance waiting for the engineer: 0") and hasClickAction()).performClick()
        assertEquals(listOf(Lead.INBOX), led.toList())
        led.clear()
        absent("₹")
        absent("web")
        compose.onNode(hasText("2") and hasClickAction()).performClick()
        assertEquals(listOf(Lead.INBOX), led.toList())
        assertTrue(listed.isEmpty())
    }

    /** B1: zeros are never rewritten: two with the same tail, "Awaiting …", a label in another script, money; each is a 48 dp row that opens its own route. */
    @Test
    fun everyZeroIsItsOwnQuietRowInTheAdminsWordsWithItsRoute() {
        val names = listOf("Attendance waiting for approval", "Leave waiting for approval", "Awaiting materials", "उपस्थिति लंबित")
        list = Reply.Answer(200, fields = mapOf("cards" to "[" + (names.map { card(it, "Leave Application", "Open") } + card("Paid today", "Payment Entry", "Paid", "INR", function = "Sum")).joinToString(",") + "]", "skipped" to "[]"))
        for (name in names + "Paid today") figures[name] = Reply.Answer(200, fields = mapOf("value" to "0"))
        show()
        for (name in names) shown("$name: 0")
        shown("Paid today: ₹0.00")
        absent("Nothing ")
        absent("Reading…")
        // R20: a zero opens its list in the app too; never the web.
        absent("web")
        val min = 48 * compose.density.density
        for (row in compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()) assertTrue("a zero row is too small", row.size.height >= min - 1)
        reach(compose.onNode(hasText("Awaiting materials: 0", substring = true) and hasClickAction())).performClick()
        reach(compose.onNode(hasText("Paid today: ₹0.00", substring = true) and hasClickAction())).performClick()
        assertEquals(listOf("Awaiting materials", "Paid today"), listed.toList())
    }

    /** A figure above zero keeps its full row, with "Opens Inbox." for the screen reader (the icon's rule is core K7, `CockpitTest`). */
    @Test
    fun aNonZeroFigureKeepsItsFullRow() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[${card("Attendance waiting for the engineer", "Field Attendance Entry", "Pending Verification", "INR")}]", "skipped" to "[]"))
        figures["Attendance waiting for the engineer"] = Reply.Answer(200, fields = mapOf("value" to "3"))
        compose.setContent { ErpTheme(Palettes.LIGHT) { CockpitFigures(server, open = setOf(Lead.INBOX)) } }
        shown("Attendance waiting for the engineer.")
        figure("3. Attendance waiting for the engineer. Opens Inbox.")
        absent(": 3")
    }

    /** N19: a Presence Incident card leads to the Away-day incidents tool when the person has it; no browser opens. */
    @Test
    fun anIncidentCardOpensTheAwayDayIncidentsTool() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[${card("Incidents open", "Presence Incident", "Open")}]", "skipped" to "[]"))
        figures["Incidents open"] = Reply.Answer(200, fields = mapOf("value" to "3"))
        val led = CopyOnWriteArrayList<Lead>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { CockpitFigures(server, open = setOf(Lead.PRESENCE), onLead = { led += it }) } }
        shown("Incidents open.")
        figure("3. Incidents open. Opens Away-day incidents.")
        absent("web")
        compose.onNode(hasText("3") and hasClickAction()).performClick()
        assertEquals(listOf(Lead.PRESENCE), led.toList())
        assertTrue(listed.isEmpty())
    }

    /** Without Inbox (the person has no such place), the same card shows its figure only: no generic list that leads nowhere, never the web. */
    @Test
    fun anAttendanceCountWithoutInboxShowsTheFigureOnly() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[${card("Attendance waiting for approval", "Field Attendance Entry", "Submitted", "INR")}]", "skipped" to "[]"))
        figures["Attendance waiting for approval"] = Reply.Answer(200, fields = mapOf("value" to "2"))
        show()
        figure("2. Attendance waiting for approval. ${Cockpit.NO_LIST}")
        absent("₹")
        absent("Opens Inbox")
        absent("web")
        // No working tap: the row is drawn switched off, with no chevron.
        assertEquals(0, compose.onAllNodes(hasText("2") and hasClickAction() and androidx.compose.ui.test.isEnabled()).fetchSemanticsNodes().size)
        assertTrue(listed.isEmpty())
    }

    @Test
    fun oneFigureThatCannotBeReadNeverBlanksTheOthersAndIsNeverZero() {
        figures["Leave applications waiting"] = Reply.Answer(200, fields = mapOf("value" to "many"))
        figures["Paid this month"] = Reply.Answer(200, fields = mapOf("value" to "1000"))
        show()
        shown("₹1,000.00")
        shown(Why.UNREADABLE.sentence)
        shown("Not read")
        compose.onNode(hasText("Read the figures again") and hasClickAction()).performClick()
        shown("₹1,000.00")
    }

    /** b80 (cleanup 3.50 a): the first read is a background one (lane 3); "Read the figures again" is the person's (lane 2). */
    @Test
    fun readTheFiguresAgainIsThePersonsTap() {
        figures["Leave applications waiting"] = Reply.Answer(200, fields = mapOf("value" to "many"))
        figures["Paid this month"] = Reply.Answer(200, fields = mapOf("value" to "1000"))
        show()
        shown("Not read")
        // The button shows once one figure is missing, while the next may still be on its way (lane 3): the whole first
        // read (the list and both figures) is waited for, so none of its calls is counted after the tap (batch 10).
        shown("₹1,000.00")
        compose.waitForIdle()
        val first = lanes.size
        assertEquals("the list and both figures", 3, first)
        assertTrue("the first read is lane 3", lanes.all { it })
        compose.onNode(hasText("Read the figures again") and hasClickAction()).performClick()
        compose.waitUntil(WAIT_MS) { lanes.size >= first * 2 }
        assertTrue("the tapped read is lane 2", lanes.drop(first).none { it })
    }

    @Test
    fun aDamagedListIsUnreadableNeverNothingForYou() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[{\"label\": \"no name\"}]", "skipped" to "[]"))
        show()
        shown(Why.UNREADABLE.sentence)
        absent("No figures are set up for you")
        assertEquals(listOf(Cockpit.CARDS), calls.map { it.first })
    }

    @Test
    fun aFigureCardNamingAnotherCallIsNeverCalled() {
        val bad = NumberCard("x", "x", null, false, "Count", "frappe.client.get_list", mapOf("doctype" to "User"), "User", emptyList<Any?>())
        assertEquals(com.example.erp.core.Part.Missing(Why.NOT_ALLOWED), server.figure(bad))
        assertTrue(calls.isEmpty())
    }

    /** Cockpit's one page with quiet attendance (nothing to show from it, all read) and the figures under it (S2). */
    private fun cockpitPage() {
        val boot = Reply.Answer(200, fields = mapOf("employee" to "EMP-A", "user" to "a@example.com", "check_in_sites" to "[]", "sites" to "[]", "server_now" to "2026-12-02 10:00:00"))
        val attendance = ServerAttendance(
            { method, _, _ -> if (method == ServerAttendance.BOOTSTRAP) boot else Reply.Answer(200, fields = mapOf("value" to "[]")) },
            { _, _, _ -> Reply.Answer(404) }, com.example.erp.core.Tracer(),
        )
        compose.setContent { ErpTheme(Palettes.LIGHT) { ServerCockpitScreen(attendance, onOpen = {}, open = emptySet(), figures = server) } }
    }

    @Test
    fun nothingIsWaitingIsNeverSaidWhileTheFiguresLoad() {
        held = java.util.concurrent.CountDownLatch(1)
        cockpitPage()
        shown("Reading your figures.")
        absent("Nothing is waiting")
        // b62: the figures are set before the list is let go; the list's reading asks for them at once, on its own thread.
        healthy()
        held!!.countDown()
        shown("₹12,34,567.89")
    }

    @Test
    fun nothingIsWaitingIsNeverSaidBesideFigures() {
        healthy()
        cockpitPage()
        shown("₹12,34,567.89")
        absent("Nothing is waiting")
    }

    @Test
    fun nothingIsWaitingOnlyWhenTheFiguresWereReadAndThereAreNone() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        cockpitPage()
        shown("No figures are set up for you.")
        shown("Nothing is waiting for you today.")
    }

    @Test
    fun hiddenCardsKeepNothingIsWaitingUnsaid() {
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to """[{"name": "Old report", "reason": "report_card"}]"""))
        cockpitPage()
        shown("1 of your cards cannot be shown on the phone.")
        absent("Nothing is waiting")
    }

    @Test
    fun refusalsNoConnectionAndNoCards() {
        list = Reply.Answer(403, fields = mapOf("code" to "not_available"))
        show()
        shown(Why.SWITCHED_OFF.sentence)
        list = Reply.NoConnection("timeout")
        compose.waitForIdle()
        val before = lanes.size
        compose.onNode(hasText("Try again") and hasClickAction()).performClick()
        shown(Why.NO_CONNECTION.sentence)
        // b82: the missing list's "Try again" (MissingRead's tap) is the person's read, lane 2; no pass ran in between.
        assertTrue("the tap read something", lanes.size > before)
        assertTrue("the tapped read is lane 2", lanes.drop(before).none { it })
        list = Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        passNow()
        shown(Why.NOT_ALLOWED.sentence)
        list = Reply.Answer(401)
        compose.onNode(hasText("Try again") and hasClickAction()).performClick()
        shown(Why.SIGNED_OUT.sentence)
        list = Reply.Answer(200, fields = mapOf("cards" to "[]", "skipped" to "[]"))
        compose.onNode(hasText("Try again") and hasClickAction()).performClick()
        shown("No figures are set up for you.")
        compose.waitUntil(WAIT_MS) { quiet == true }
    }

    @Test
    fun aRealBuildShowsCockpitAndHrOnlyWithTheServers() {
        healthy()
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        val hr = ServerHr({ _, _, _ -> Reply.Answer(404) })
        val attendance = ServerAttendance({ _, _, _ -> Reply.Answer(404) }, { _, _, _ -> Reply.Answer(404) }, com.example.erp.core.Tracer())
        var signedIn by mutableStateOf(false)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, cockpit = server.takeIf { signedIn }, hr = hr.takeIf { signedIn }, attendance = attendance.takeIf { signedIn }),
                    { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        // Nobody signed in: no Cockpit, no HR, and nothing made up.
        assertEquals(0, compose.onAllNodes(hasText("Cockpit") and isSelectable()).fetchSemanticsNodes().size)
        compose.onNode(hasText("More") and isSelectable()).performClick()
        absent("Your leave, attendance by month")
        signedIn = true
        compose.onNode(hasText("Cockpit") and isSelectable()).performClick()
        // One page: the attendance cards (here unreadable, so never "nothing is waiting") and the figures under them.
        shown("₹12,34,567.89")
        absent("Nothing is waiting")
        // R20: a figure's tap opens its list inside the frame; Back returns to Cockpit.
        reach(compose.onNode(hasText("4") and hasClickAction())).performClick()
        shown("LA-0001")
        compose.onNode(hasContentDescription("Back") and hasClickAction()).performClick()
        shown("₹12,34,567.89")
        compose.onNode(hasText("More") and isSelectable()).performClick()
        reach(compose.onNode(hasText("HR") and hasClickAction())).performClick()
        shown(Why.NOT_THERE.sentence)
    }
}
