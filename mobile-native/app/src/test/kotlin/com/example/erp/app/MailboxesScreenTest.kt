package com.example.erp.app

import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.isToggleable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.unit.dp
import com.example.erp.core.AppSettings
import com.example.erp.core.ComputerChanges
import com.example.erp.core.Mailboxes
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
import java.time.Instant
import java.time.ZoneId
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * "Mailboxes" against a pretend server: who opens what stands in the agreed words; opening goes step by step and is signed and
 * sent once under one request ID; a refusal is said in words over the list read again; without signal, or from an older list,
 * nothing can be decided; no flag or no call on the server: no row, no page.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class MailboxesScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val SHARED_ROW = "Meena opens accounts@example.com"
        const val LEFT_ROW = "Priya (left): Meena can read it until 27-Mar-27, 10:15."
        const val ASK_READ = "Let Meena read Priya's mailbox?"
        const val REASON = "Reason (5 to 1,000 characters)"
        val ZONE: ZoneId = ZoneId.of("Asia/Kolkata")
        val NOW = Instant.parse("2026-12-27T04:45:00Z").toEpochMilli()
        val UNTIL = Instant.parse("2027-03-27T04:45:00Z").epochSecond
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val shared: Map<String, Any?> = mapOf(
        "id" to "s1", "mailbox" to "accounts@example.com", "kind" to "shared", "whose" to "", "name" to "Meena", "until" to null, "may_decide" to true, "may_extend" to false, "ends_soon" to false,
    )
    private val left = shared + mapOf("id" to "l1", "mailbox" to "priya@example.com", "kind" to "left", "whose" to "Priya", "until" to UNTIL, "may_extend" to true)
    private val accounts: Map<String, Any?> = mapOf("address" to "accounts@example.com", "kind" to "shared", "whose" to "", "left" to false, "takes_no_mail" to false, "successor" to null, "owner_decides" to false, "may_decide" to true)
    private val priya = accounts + mapOf("address" to "priya@example.com", "kind" to "personal", "whose" to "Priya", "left" to true)
    private val ravi = accounts + mapOf("address" to "ravi@example.com", "kind" to "personal", "whose" to "Ravi")
    private val meena: Map<String, Any?> = mapOf("user" to "meena@example.com", "name" to "Meena", "shared" to true, "personal" to true, "owner_may" to false)
    private val asha = meena + mapOf("user" to "asha@example.com", "name" to "Asha")

    /** The caller: the server marks them for nothing. */
    private val anita = meena + mapOf("user" to "anita@example.com", "name" to "Anita", "shared" to false, "personal" to false)

    private fun rows(rows: List<Map<String, Any?>>) = JSONArray(rows.map { row -> JSONObject().apply { row.forEach { (k, v) -> put(k, v ?: JSONObject.NULL) } } }).toString()
    private fun list(
        open: List<Map<String, Any?>> = emptyList(), boxes: List<Map<String, Any?>> = listOf(accounts, priya, ravi), readers: List<Map<String, Any?>> = listOf(anita, asha, meena), hours: String = "24", days: String = "90",
    ): Reply = Reply.Answer(
        200,
        fields = mapOf(
            "code" to "done", "decides" to "hr_head", "hours" to hours, "left_days" to days, "open" to rows(open), "mailboxes" to rows(boxes), "readers" to rows(readers),
            // What this version does not show.
            "new_shared" to """["new@example.com"]""", "changes" to "[]", "messages" to "[]", "no_staff_record" to "[]", "message" to "at_once",
        ),
    )
    private fun refusal(code: String, status: Int = 403) = Reply.Answer(status, code, mapOf("code" to code), frappe = true)
    private val noCall = Reply.Answer(417, "Failed to get method for command x.y with No module named 'x.y'", frappe = true)

    @Volatile
    private var read: Reply = list()

    /** What the list says once something was sent; null: as before. */
    @Volatile
    private var readAfter: Reply? = null
    private val reads = CopyOnWriteArrayList<Map<String, String?>>()
    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val asked = CopyOnWriteArrayList<String>()
    private var gone = 0
    private var view: android.view.View? = null
    private val tracer = Tracer()

    private val writes = ServerAdminLists(
        Transport { _, _, _ -> error("the admin's lists are not read here") },
        Transport { method, args, id ->
            sent += Sent(method, args, id)
            readAfter?.let { read = it }
            val kind = if (args["emergency"] == "1") "emergency" else if ("reason" in args) "left" else "shared"
            answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done", "id" to "n1", "kind" to kind, "until" to if (kind == "shared") null else "$UNTIL"))
        },
        tracer, openSms = { _, _ -> true }, user = { "anita@example.com" },
    )
    private val server = ServerMailboxes(Transport { method, args, _ -> assertEquals(Mailboxes.LIST, method); reads += args; read }, writes, { ZONE }, { NOW })
    private var sign: Sign = { what, done -> asked += what; done(true, null) }

    private fun reset() {
        AdminListIds.clear()
        AdminListIds.sending = false
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    @Before
    fun start() {
        reset()
        Recover.known(true)
    }

    @After
    fun end() = reset()

    private fun open(palette: Palette = Palettes.LIGHT) = compose.setContent {
        view = LocalView.current
        ErpTheme(palette) { MailboxesScreen(server, { what, done -> sign(what, done) }, onLeave = { gone++ }) }
    }

    /** The words as read: a long address carries places where it may go on in the next line (core Mailboxes.address). */
    private fun says(text: String, whole: Boolean = false) = SemanticsMatcher("says \"$text\"") { node ->
        val texts = (node.config.getOrNull(SemanticsProperties.Text).orEmpty() + listOfNotNull(node.config.getOrNull(SemanticsProperties.EditableText))).map { it.text.replace("\u200B", "") }
        texts.any { if (whole) it == text else text in it }
    }
    private fun count(matcher: SemanticsMatcher) = compose.onAllNodes(matcher).fetchSemanticsNodes().size
    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { count(says(text)) > 0 }

    /** A button or a row, by one of its texts, whole. */
    private fun button(label: String) = compose.onNode(says(label, whole = true) and hasClickAction())
    private fun tap(label: String) {
        compose.waitUntil(WAIT_MS) { count(says(label, whole = true) and hasClickAction()) == 1 }
        button(label).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }
    private fun type(text: String, label: String = REASON) {
        waitFor(label)
        compose.onNode(hasText(label) and hasSetTextAction()).also { runCatching { it.performScrollTo() } }.performTextReplacement(text)
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        compose.onAllNodes(says(text))[0].also { runCatching { it.performScrollTo() } }.assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, count(says(text)))
    private fun noButton(text: String) = assertEquals(text, 0, count(says(text, whole = true) and hasClickAction()))
    private fun back() {
        compose.onNodeWithContentDescription("Back").also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    /** From the list to the reason for somebody's mailbox; a row is found by its address, which stands in one mailbox only. */
    private fun choose(title: String, person: String = "Meena") {
        tap("Open a mailbox")
        waitFor("Which mailbox?")
        tap(title)
        waitFor("Who should open it?")
        tap(person)
    }

    /** Up to the question before the fingerprint, for Priya, who has left. */
    private fun question(reason: String = "Her open orders", person: String = "Meena") {
        choose("Priya's mailbox", person)
        waitFor("Priya has left. Why does $person need this mailbox?")
        type(reason)
        tap("Open")
        waitFor("Let $person read Priya's mailbox?")
    }

    private fun settled() = compose.waitUntil(WAIT_MS) { !AdminListIds.sending && count(says("Sending. Wait for the answer.")) == 0 }
    private fun nextTry() {
        settled()
        passNow()
    }

    // ---------- the list ----------

    @Test
    fun whoOpensWhatInTheAgreedWords() {
        val emergency = left + mapOf("id" to "e1", "mailbox" to "ravi@example.com", "kind" to "emergency", "whose" to "Ravi", "until" to Instant.parse("2026-12-28T04:45:00Z").epochSecond, "may_extend" to false)
        val soon = left + mapOf("id" to "l2", "whose" to "Kiran", "mailbox" to "kiran@example.com", "ends_soon" to true)
        read = list(open = listOf(shared, emergency, left, soon))
        open()
        shown(SHARED_ROW)
        shown("Meena reads Ravi's mailbox until 28-Dec-26, 10:15 (emergency)")
        shown(LEFT_ROW)
        shown("Meena can read the mailbox of Kiran, who has left, until 27-Mar-27, 10:15. Extend it if Meena still needs it.")
        assertEquals("a leaver's only", 2, count(says("Extend", whole = true) and hasClickAction()))
        assertEquals(4, count(says("Close", whole = true) and hasClickAction()))
        assertEquals("the list is asked for without any field", emptyMap<String, String?>(), reads.single())
        absent("For:") // an older server names no account
        absent("new@example.com")
        assertEquals("nothing is asked or sent by looking", 0, asked.size + sent.size)
    }

    /** Two readers of the same name: the account under each row, and again before "Extend" and "Close". */
    @Test
    fun twoReadersOfTheSameNameAreToldApart() {
        read = list(open = listOf(left + ("user" to "meena.rao@example.com"), left + mapOf("id" to "l2", "user" to "meena.das@example.com")))
        open()
        shown("For: meena.rao@example.com")
        shown("For: meena.das@example.com")
        fun second(label: String, question: String) {
            compose.onAllNodes(says(label, whole = true) and hasClickAction())[1].performScrollTo().performClick()
            shown(question)
            shown("For: meena.das@example.com")
            absent("meena.rao@example.com")
        }
        second("Extend", "Why does Meena still need this mailbox?")
        tap("Cancel")
        waitFor("For: meena.rao@example.com")
        second("Close", "Close Priya's mailbox for Meena?")
        tap("Close")
        shown("Closed. ")
        assertEquals("l2", sent.single().args["id"])
    }

    @Test
    fun nothingOpen() {
        open()
        shown("Nobody opens another mailbox.")
        button("Open a mailbox").assertIsDisplayed()
    }

    @Test
    fun aDamagedRowIsSaid() {
        read = list(open = listOf(left - "name"))
        open()
        shown("A part of the list could not be read.")
        absent("Nobody opens")
    }

    // ---------- opening ----------

    @Test
    fun aSharedOneIsOpenedWithoutAReason() {
        open()
        choose("Shared mailbox")
        shown("Let Meena open accounts@example.com next to their own mailbox?")
        shown("For: meena@example.com")
        absent("It closes by itself")
        assertEquals("nothing is asked or sent before the last page", 0, asked.size + sent.size)
        readAfter = list(open = listOf(shared))
        tap("Open")
        shown("Done. Meena sees it next to their own mailbox in about a minute.")
        for (end in listOf("until", "It closes")) absent(end)
        assertEquals(listOf("Let Meena open accounts@example.com next to their own mailbox?"), asked)
        assertEquals("looked at once more before the fingerprint", 2, reads.size)
        val one = sent.single()
        assertEquals(Mailboxes.OPEN, one.method)
        // Exactly these fields: the body is made of them alone (core SignedDecision.body), so this is what is signed.
        assertEquals("""{"emergency":"0","mailbox":"accounts@example.com","reader":"meena@example.com","request_id":"${one.id}","successor":"0"}""", SignedDecision.body(one.args))
        tap("Back to the list")
        shown(SHARED_ROW)
        assertEquals(0, gone)
    }

    @Test
    fun aLeaversMailboxWithTheReasonAndWhoTakesOver() {
        open()
        choose("Priya's mailbox")
        shown("It closes by itself on 27-Mar-27.")
        type("Her")
        tap("Open")
        shown("Give a reason of at least five characters, not counting spaces.")
        type("Her open orders")
        val takesOver = "Meena takes over from Priya. People who write to Priya are told Meena's address."
        tap(takesOver)
        tap("Open")
        for (words in listOf(ASK_READ, "Mailbox: priya@example.com", "For: meena@example.com", "Reason: Her open orders", takesOver, "It closes by itself on 27-Mar-27.")) shown(words)
        assertEquals(0, asked.size + sent.size)
        tap("Open")
        shown("Done. Meena sees it next to their own mailbox in about a minute. Meena can read it until 27-Mar-27, 10:15.")
        assertEquals(listOf("$ASK_READ $takesOver Reason: Her open orders"), asked)
        val one = sent.single()
        assertEquals(
            """{"emergency":"0","mailbox":"priya@example.com","reader":"meena@example.com","reason":"Her open orders","request_id":"${one.id}","successor":"1"}""", SignedDecision.body(one.args),
        )
    }

    /** The warning and "It is an emergency" come before the reason; the hours are the list's; nobody takes over. */
    @Test
    fun anEmergencyIsSaidToBeOne() {
        read = list(hours = "6", days = "30")
        open()
        choose("Ravi's mailbox")
        shown("Ravi still works here. Open it only in an emergency. It closes by itself after 6 hours.")
        absent(REASON)
        tap("It is an emergency")
        shown("Why is it an emergency? Ravi will read this reason.")
        absent("takes over")
        type("A customer waits")
        tap("Open")
        shown("Let Meena read Ravi's mailbox?")
        shown("It closes by itself after 6 hours.")
        for (fixed in listOf("24", "90")) absent("$fixed hours")
        tap("Open")
        shown("Done. ")
        assertEquals("1" to "0", sent.single().args["emergency"] to sent.single().args["successor"])
        assertFalse("never sent from here", "hold_back" in sent.single().args)
    }

    @Test
    fun theDaysAreTheLists() {
        read = list(days = "30")
        open()
        choose("Priya's mailbox")
        shown("It closes by itself on 26-Jan-27.")
    }

    @Test
    fun cancelAtAnyStepSendsNothing() {
        open()
        choose("Ravi's mailbox")
        tap("Cancel")
        shown("Nobody opens another mailbox.")
        choose("Ravi's mailbox")
        tap("It is an emergency")
        tap("Cancel")
        shown("Nobody opens another mailbox.")
        question()
        tap("Cancel")
        shown("Nobody opens another mailbox.")
        assertEquals(0, asked.size + sent.size)
    }

    /** Back goes one step back and keeps what was typed. */
    @Test
    fun backGoesOneStepBack() {
        open()
        question()
        back()
        shown("Priya has left. Why does Meena need this mailbox?")
        shown("Her open orders")
        back()
        shown("Who should open it?")
        back()
        shown("Which mailbox?")
        back()
        shown("Nobody opens another mailbox.")
        assertEquals(0, asked.size + sent.size + gone)
    }

    /** The server decides again: its end counts, not the one said before the fingerprint. */
    @Test
    fun theEndSaidIsTheServers() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "id" to "n1", "kind" to "emergency", "until" to "${Instant.parse("2026-12-28T04:45:00Z").epochSecond}"))
        open()
        question()
        shown("It closes by itself on 27-Mar-27.")
        tap("Open")
        shown("Meena can read it until 28-Dec-26, 10:15.")
        absent("27-Mar-27")
    }

    private fun tick(whose: String, person: String = "Meena") = compose.onNode(says("$person takes over from $whose.") and isToggleable())

    /** A reason and the tick belong to one mailbox and one reader; the same choice again keeps them. */
    @Test
    fun anotherMailboxOrReaderStartsWithoutTheReasonAndTheTick() {
        val kiran = priya + mapOf("address" to "kiran@example.com", "whose" to "Kiran")
        read = list(boxes = listOf(priya, kiran))
        open()
        fun written(whose: String, person: String = "Meena") {
            waitFor("$whose has left. Why does $person need this mailbox?")
            type("Her open orders")
            tap("$person takes over from $whose. People who write to $whose are told $person's address.")
            tick(whose, person).assertIsOn()
        }
        fun empty(whose: String, person: String = "Meena") {
            waitFor("$whose has left. Why does $person need this mailbox?")
            absent("Her open orders")
            tick(whose, person).assertIsOff()
        }
        choose("Priya's mailbox")
        written("Priya")
        back()
        tap("Meena")
        shown("Her open orders")
        tick("Priya").assertIsOn()
        // Another mailbox, the same reader.
        back()
        back()
        tap("Kiran's mailbox")
        tap("Meena")
        empty("Kiran")
        // The same mailbox, another reader.
        written("Kiran")
        back()
        tap("Asha")
        empty("Kiran", "Asha")
        assertEquals(0, asked.size + sent.size)
    }

    // ---------- who takes over, as a step of its own ----------

    /** From the list to "Who takes over from Priya?"; nobody has to read her mailbox for it. */
    private fun successor(row: String) {
        tap("Open a mailbox")
        tap("Priya's mailbox")
        tap("Who takes over from Priya?")
        waitFor("Nobody takes over")
        tap(row)
        waitFor("Confirm")
    }

    @Test
    fun whoTakesOverIsNamedAndSignedOnce() {
        open()
        tap("Open a mailbox")
        tap("Priya's mailbox")
        tap("Who takes over from Priya?")
        shown("Nobody takes over")
        absent("Anita")
        type("mee", Mailboxes.SEARCH)
        absent("Asha")
        tap("Meena")
        val line = "People who write to Priya will be told to write to Meena."
        for (words in listOf(line, "Mailbox: priya@example.com", "meena@example.com")) shown(words)
        assertEquals("nothing is asked or sent before it", 0, asked.size + sent.size)
        tap("Confirm")
        shown("Done. $line")
        assertEquals(listOf(line), asked)
        assertEquals("looked at once more before the fingerprint", 2, reads.size)
        val one = sent.single()
        assertEquals(Mailboxes.SUCCESSOR, one.method)
        assertEquals("""{"mailbox":"priya@example.com","request_id":"${one.id}","successor":"meena@example.com"}""", SignedDecision.body(one.args))
        assertFalse("no name or address in the trace", tracer.all().toString().let { "@" in it || "Priya" in it || "Meena" in it })
        tap("Back to the list")
        shown("Nobody opens another mailbox.")
    }

    /** Back and another choice: nothing of the first one is left. */
    @Test
    fun nobodyTakesOver() {
        open()
        successor("Meena")
        back()
        tap("Nobody takes over")
        shown("Nobody takes over")
        for (none in listOf("will be told", "meena@example.com")) absent(none)
        tap("Confirm")
        shown("Done. Nobody takes over.")
        assertEquals(listOf("Who takes over from Priya? Nobody takes over"), asked)
        assertEquals("""{"mailbox":"priya@example.com","request_id":"${sent.single().id}"}""", SignedDecision.body(sent.single().args))
    }

    /** Only for somebody who has left. */
    @Test
    fun whoTakesOverIsNotAskedForOthers() {
        open()
        for (box in listOf("Ravi's mailbox", "Shared mailbox")) {
            tap("Open a mailbox")
            tap(box)
            waitFor("Who should open it?")
            absent("takes over")
            back()
            back()
        }
    }

    @Test
    fun aSuccessorRefusedOrChangedIsSaidInWords() {
        open()
        successor("Meena")
        read = list(readers = listOf(asha))
        tap("Confirm")
        shown("This has changed. Nothing was decided. Look at it again.")
        assertEquals(0, asked.size + sent.size)
        answers += refusal("mailbox_reader_own")
        successor("Asha")
        tap("Confirm")
        shown("This person needs a mailbox of their own first. Nothing was changed.")
        absent("mailbox_reader_own")
        assertTrue("its request ID is not used again", AdminListIds.isEmpty())
    }

    /** One request ID and one fingerprint while the open page asks again. */
    @Test
    fun aLostSuccessorAnswerIsAskedAgainWithTheSameRequestId() {
        answers += Reply.NoConnection("lost", sent = true)
        open()
        successor("Meena")
        tap("Confirm")
        shown("No answer yet. The app asks again by itself.")
        nextTry()
        shown("Done. ")
        assertEquals("one fingerprint, two tries", 1 to 2, asked.size to sent.size)
        assertEquals(1, sent.map { it.id }.toSet().size)
    }

    /** The signed-in person's own mailbox is not in the list, however its address is written. */
    @Test
    fun onesOwnMailboxIsNotThere() {
        read = list(boxes = listOf(accounts, ravi + mapOf("address" to "Anita@Example.com", "whose" to "Anita")))
        open()
        tap("Open a mailbox")
        shown("accounts@example.com")
        absent("Anita")
    }

    /** Only who may be chosen is offered: not the caller, not the mailbox's own person; and both pages can be searched. */
    @Test
    fun bothChoosingPagesCanBeSearched() {
        read = list(boxes = listOf(accounts, priya, ravi + mapOf("may_decide" to false, "owner_decides" to true)))
        open()
        tap("Open a mailbox")
        shown("Only the owner decides about this mailbox.")
        noButton("Ravi's mailbox")
        type("PRIYA", Mailboxes.SEARCH)
        absent("accounts@example.com")
        type("nobody", Mailboxes.SEARCH)
        shown("No mailbox with this name.")
        type("priya@", Mailboxes.SEARCH)
        tap("Priya's mailbox")
        shown("Asha")
        absent("Anita")
        type("mee", Mailboxes.SEARCH)
        absent("Asha")
        type("nobody", Mailboxes.SEARCH)
        shown("No person with this name.")
    }

    @Test
    fun nobodyToChooseIsSaid() {
        read = list(readers = listOf(anita))
        open()
        tap("Open a mailbox")
        tap("Priya's mailbox")
        shown("Nobody can be chosen for this mailbox.")
    }

    // ---------- longer, and closed ----------

    @Test
    fun aLeaversOpeningIsMadeLongerWithAReason() {
        read = list(open = listOf(left))
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "until" to "${Instant.parse("2027-06-25T04:45:00Z").epochSecond}"))
        open()
        tap("Extend")
        shown("Why does Meena still need this mailbox?")
        type("No")
        tap("Extend")
        shown("Give a reason of at least five characters, not counting spaces.")
        assertEquals(0, asked.size + sent.size)
        type("Still open orders")
        tap("Extend")
        shown("Meena can read it until 25-Jun-27, 10:15.")
        val one = sent.single()
        assertEquals(Mailboxes.EXTEND, one.method)
        assertEquals("""{"id":"l1","reason":"Still open orders","request_id":"${one.id}"}""", SignedDecision.body(one.args))
        assertEquals(listOf("Priya's mailbox. Why does Meena still need this mailbox? Reason: Still open orders"), asked)
        tap("Done")
        shown(LEFT_ROW)
    }

    @Test
    fun closingIsSignedToo() {
        read = list(open = listOf(shared))
        open()
        tap("Close")
        shown("Close accounts@example.com for Meena?")
        tap("Cancel")
        shown(SHARED_ROW)
        assertEquals(0, asked.size + sent.size)
        tap("Close")
        waitFor("Close accounts@example.com for Meena?")
        readAfter = list()
        tap("Close")
        shown("Closed. Meena can no longer open it.")
        for (none in listOf("Reason", "null")) absent(none)
        assertEquals(listOf("Close accounts@example.com for Meena?"), asked)
        assertEquals("""{"id":"s1","request_id":"${sent.single().id}"}""", SignedDecision.body(sent.single().args))
        assertEquals(Mailboxes.CLOSE, sent.single().method)
        tap("Back to the list")
        shown("Nobody opens another mailbox.")
    }

    // ---------- refusals ----------

    private fun refused(code: String, words: String) {
        answers += refusal(code)
        open()
        question()
        tap("Open")
        shown(words)
        absent(code)
        compose.waitUntil(WAIT_MS) { reads.size == 3 }
        shown("Nobody opens another mailbox.")
        noButton("Open")
        assertEquals(1, sent.size)
        assertTrue("its request ID is not used again", AdminListIds.isEmpty())
    }

    @Test
    fun refusedAsNotTheHrHead() = refused("mailbox_hr_head_only", "Only the HR Head decides this. Nothing was changed.")

    @Test
    fun refusedAsOpenAlready() = refused("mailbox_open_already", "This mailbox is already open for this person. Nothing was changed.")

    @Test
    fun aCodeNobodyKnowsIsNeverShown() = refused("strange_code", "This could not be done. Nothing was changed.")

    /** Only the time is wrong: the page stays, with a new fingerprint and a new request ID for the next try. */
    @Test
    fun notReadyKeepsThePage() {
        answers += refusal("mailbox_not_ready")
        open()
        question()
        tap("Open")
        shown("This does not work at the moment. Try again in a few minutes. Nothing was changed.")
        absent("mailbox_not_ready")
        settled()
        tap("Open")
        shown("Done. ")
        assertEquals(2 to 2, asked.size to sent.size)
        assertFalse(sent[0].id == sent[1].id)
    }

    /** Whoever may not use the page is told in words, not with a code. */
    @Test
    fun theListRefusedIsSaidInWords() {
        read = refusal("mailbox_two_roles")
        open()
        shown("You are HR Head and administrator. Ask the owner to change one of the two.")
        for (none in listOf("mailbox_two_roles", "Nobody opens", "Nothing was changed")) absent(none)
        noButton("Open a mailbox")
    }

    @Test
    fun onAnotherPhoneItSaysWhere() {
        read = refusal("phone_only")
        open()
        shown("Open this on your key phone.")
    }

    // ---------- sent once, never later ----------

    /** Two taps in the same moment, before the page can draw anything new. */
    @Test
    fun aDoubleTapSendsOnce() {
        open()
        question()
        val tapOnce = button("Open").fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { tapOnce() } }
        shown("Done. ")
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    /** The answer is lost: the same request goes again by itself with no second fingerprint; another person is a new one. */
    @Test
    fun aLostAnswerIsAskedAgainWithTheSameRequestId() {
        repeat(2) { answers += Reply.NoConnection("lost", sent = true) }
        open()
        question()
        tap("Open")
        shown("No answer yet. The app asks again by itself.")
        shown("Reason: Her open orders")
        noButton("Open")
        nextTry()
        compose.waitUntil(WAIT_MS) { sent.size == 2 }
        settled()
        assertEquals("one fingerprint", 1, asked.size)
        assertEquals("one request ID", 1, sent.map { it.id }.toSet().size)
        assertEquals("the same fields", 1, sent.map { it.args }.toSet().size)
        back()
        question(person = "Asha")
        tap("Open")
        shown("Done. ")
        assertEquals("a new fingerprint", 2, asked.size)
        assertFalse("and a new request ID", sent[2].id == sent[0].id)
    }

    /** The first answer was lost, then [reply] refuses: it may have been done, so "Nothing was changed" is said only when the server knows it. */
    private fun refusedAfterALostOne(reply: Reply.Answer, words: String) {
        answers += Reply.NoConnection("lost", sent = true)
        answers += reply
        open()
        question()
        tap("Open")
        shown("No answer yet.")
        nextTry()
        shown(words)
        if (words == Mailboxes.TOO_LATE) for (never in listOf("Nothing was changed", "nothing was saved", "was not found")) absent(never)
        assertEquals("one fingerprint, one request ID", 1 to 1, asked.size to sent.map { it.id }.toSet().size)
    }

    /** Carried out, its answer lost, and now the list is refused too: nobody may read that nothing was changed. */
    @Test
    fun aListRefusedAfterALostOneSaysNothingOfTheChange() {
        readAfter = refusal("signin_service_error")
        refusedAfterALostOne(Reply.Answer(404, null), Mailboxes.TOO_LATE)
        shown("This could not be checked just now. Try again.")
        absent("Nothing was changed")
    }

    @Test
    fun aGateways404AfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(404, null), Mailboxes.TOO_LATE)

    @Test
    fun signedOutAfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(401, null), Mailboxes.TOO_LATE)

    @Test
    fun theSignInPageAfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(302, null), Mailboxes.TOO_LATE)

    @Test
    fun aBare403AfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(403, null), Mailboxes.TOO_LATE)

    @Test
    fun theServersOwnNoAfterALostOneKeepsItsWords() = refusedAfterALostOne(refusal("mailbox_open_already"), "This mailbox is already open for this person. Nothing was changed.")

    @Test
    fun aGateways404WithNothingLostKeepsItsWords() {
        answers += Reply.Answer(404, null)
        open()
        question()
        tap("Open")
        shown(Mailboxes.NOT_FOUND)
    }

    /** The server no longer takes the signature: nothing is sent again from here, and only the list says what became of it. */
    @Test
    fun afterTheSignaturesTimeOnlyTheListIsLeft() {
        read = list(open = listOf(left))
        answers += Reply.NoConnection("lost", sent = true)
        open()
        tap("Extend")
        type("Still open orders")
        tap("Extend")
        shown("No answer yet.")
        val over = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
        Recover.clock = { over }
        nextTry()
        shown(SignedDecision.noAnswer())
        for (none in listOf("Try again", "Extend", "Done")) noButton(none)
        assertEquals(1, sent.size)
        tap("Back to the list")
        shown(LEFT_ROW)
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    // ---------- the second look ----------

    private fun notSigned(now: Reply, words: String) {
        open()
        question()
        read = now
        tap("Open")
        shown(words)
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun backAtWorkAtTheSecondLookSignsNothing() = notSigned(list(boxes = listOf(priya + ("left" to false))), "This has changed. Nothing was decided. Look at it again.")

    @Test
    fun aReaderWhoMayNoLongerSignsNothing() = notSigned(list(readers = listOf(asha)), "This has changed. Nothing was decided. Look at it again.")

    /** "Not allowed" at the second look: the form goes with its words, and the old list never comes back. */
    @Test
    fun refusedAtTheSecondLookTheOldListIsGone() {
        read = list(open = listOf(left))
        notSigned(refusal("mailbox_hr_head_only"), "Only the HR Head decides this.")
        fun gone() {
            for (text in listOf("As of ", LEFT_ROW, ASK_READ, "Her open orders", "mailbox_hr_head_only", "Nothing was changed")) absent(text)
            for (none in listOf("Open", "Open a mailbox", "Extend", "Close")) noButton(none)
        }
        waitFor("Try again")
        assertEquals("the list was read again", 3, reads.size)
        assertEquals("said once", 1, count(says("Only the HR Head decides this.")))
        gone()
        read = Reply.NoConnection("no signal")
        tap("Try again")
        shown(Why.NO_CONNECTION.sentence)
        gone()
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun closedMeanwhileSignsNothing() {
        read = list(open = listOf(shared))
        open()
        tap("Close")
        waitFor("Close accounts@example.com for Meena?")
        read = list()
        tap("Close")
        shown("This mailbox is not open any more.")
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun withoutSignalAtTheSecondLookSignsNothing() {
        notSigned(Reply.NoConnection("no signal"), ComputerChanges.NO_SIGNAL)
        // The signal is back: the same page goes on.
        read = list()
        tap("Open")
        shown("Done. ")
        assertEquals(1, sent.size)
    }

    @Test
    fun aFingerprintNotGivenSendsNothing() {
        sign = { what, done -> asked += what; done(false, null) }
        open()
        question()
        tap("Open")
        shown("Not signed. Nothing was sent.")
        assertEquals(1 to 0, asked.size to sent.size)
    }

    // ---------- without signal ----------

    @Test
    fun withoutSignalNothingIsOffered() {
        read = Reply.NoConnection("no signal")
        open()
        shown(Why.NO_CONNECTION.sentence)
        for (none in listOf("Open a mailbox", "Extend", "Close")) noButton(none)
        read = list()
        passNow()
        shown("Nobody opens another mailbox.")
    }

    /** The list read before stays readable without signal, but nobody decides anything from it. */
    @Test
    fun fromAnOlderListNobodyDecides() {
        read = list(open = listOf(left))
        open()
        tap("Close")
        waitFor("Close Priya's mailbox for Meena?")
        // Done, and the signal goes before the list is read again.
        readAfter = Reply.NoConnection("no signal")
        tap("Close")
        shown("Closed. ")
        tap("Back to the list")
        shown("As of ")
        shown(SignedDecision.NEEDS_SIGNAL)
        shown(LEFT_ROW)
        for (none in listOf("Open a mailbox", "Extend", "Close")) noButton(none)
        assertEquals(1, sent.size)
    }

    // ---------- whose page it is ----------

    /** A server without the call: the page goes at once, with no error line. */
    @Test
    fun withoutTheCallThePageGoes() {
        read = noCall
        open()
        compose.waitUntil(WAIT_MS) { gone > 0 }
        for (text in listOf("Failed", "does not offer", "Try again", "Open a mailbox")) absent(text)
        assertTrue(server.notThere)
        assertEquals(0, asked.size + sent.size)
    }

    /** A gateway's 404 is no word of the ERP that it has no such call. */
    @Test
    fun aGateways404DoesNotTakeThePageAway() {
        read = Reply.Answer(404, null)
        open()
        shown(Why.SERVER_FAILED.sentence)
        absent("Nobody opens")
        assertFalse(server.notThere)
        assertEquals(0, gone)
    }

    /** Under More only for who the server names (core Access.decidesMailboxes), on phone and tablet; gone once the server has no such call. */
    private fun theRowInMore() {
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        var mine by mutableStateOf<ServerMailboxes?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    // The HR part is off: this row does not hang on it.
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, mailboxAccess = mine, settings = AppSettings.DEFAULTS.with(AppSettings.MODULES, listOf("cockpit"))!!),
                    { what, done -> sign(what, done) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        absent(Mailboxes.TITLE)
        assertEquals("nothing is asked without the flag", 0, reads.size)
        mine = server
        compose.waitForIdle()
        shown(Mailboxes.ROW)
        openRow()
        shown("Nobody opens another mailbox.")
        back()
        read = noCall
        openRow()
        compose.waitUntil(WAIT_MS) { server.notThere && count(says(Mailboxes.ROW)) == 0 }
        absent("Try again")
    }

    /** The next start answer no longer names this person: the open page goes, and its row. */
    @Test
    fun theOpenPageGoesWithTheFlag() {
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        var mine by mutableStateOf<ServerMailboxes?>(server)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, mailboxAccess = mine),
                    { what, done -> sign(what, done) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        openRow()
        tap("Open a mailbox")
        waitFor("Which mailbox?")
        mine = null
        compose.waitForIdle()
        for (text in listOf("Which mailbox?", "Priya", Mailboxes.ROW)) absent(text)
        assertEquals(0, asked.size + sent.size)
    }

    private fun openRow() {
        waitFor(Mailboxes.ROW)
        compose.onNode(says(Mailboxes.TITLE) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    @Test
    fun theRowInMoreOnAPhone() = theRowInMore()

    @Test @Config(qualifiers = "w1280dp-h800dp")
    fun theRowInMoreOnATablet() = theRowInMore()

    // ---------- private, and readable ----------

    /** An address is personal data: the trace of a step holds the names of its fields, never what stands in them. */
    @Test
    fun noAddressInTheTrace() {
        answers += refusal("mailbox_open_already")
        open()
        question()
        tap("Open")
        shown("This mailbox is already open for this person. Nothing was changed.")
        assertEquals(1, tracer.all().size)
        assertFalse(tracer.all().toString(), tracer.all().toString().let { "@" in it || "Priya" in it || "orders" in it })
    }

    private fun secure() = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    @Test
    fun noScreenshotAndNoErrorPictureOnAnyOfItsPages() {
        read = list(open = listOf(left))
        var on by mutableStateOf(true)
        val before = PhoneReports.payShown.get()
        compose.setContent {
            view = LocalView.current
            ErpTheme(Palettes.LIGHT) { if (on) MailboxesScreen(server, sign, onLeave = {}) else Text("Another page") }
        }
        fun covered(page: String) = assertTrue(page, secure() && PhoneReports.payShown.get() > before)
        everyPage { covered(it) }
        on = false
        waitFor("Another page")
        assertFalse("only this screen's", secure())
        assertEquals(before, PhoneReports.payShown.get())
    }

    /** Every page in turn, from the list back to the list. */
    private fun everyPage(check: (String) -> Unit) {
        waitFor(LEFT_ROW)
        check("the list")
        tap("Open a mailbox")
        waitFor("Which mailbox?")
        check("which mailbox")
        tap("Priya's mailbox")
        waitFor("Who should open it?")
        check("who")
        tap("Who takes over from Priya?")
        check("who takes over")
        tap("Nobody takes over")
        waitFor("Confirm")
        check("nobody takes over")
        back()
        back()
        tap("Meena")
        type("Her open orders")
        check("the reason")
        tap("Open")
        waitFor(ASK_READ)
        check("the question")
        tap("Cancel")
        tap("Extend")
        waitFor("Why does Meena still")
        check("longer")
        tap("Cancel")
        tap("Close")
        waitFor("Close Priya's mailbox for Meena?")
        check("closing")
        tap("Cancel")
        waitFor(LEFT_ROW)
    }

    private fun targets(palette: Palette) {
        read = list(open = listOf(left))
        open(palette)
        everyPage { page ->
            val min = with(compose.onAllNodes(isRoot()).fetchSemanticsNodes().first().layoutInfo.density) { 48.dp.toPx() }
            for (node in compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()) assertTrue("$page: a tap target is only ${node.size.height} px tall", node.size.height >= min - 1)
        }
    }

    @Test fun targetsLight() = targets(Palettes.LIGHT)

    @Test fun targetsDark() = targets(Palettes.DARK)

    @Test @Config(fontScale = 2.0f, qualifiers = "w320dp-h640dp") fun targetsOutdoorWithTheLargestText() = targets(Palettes.OUTDOOR)
}
