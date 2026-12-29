package com.example.erp.app

import androidx.compose.material3.Text
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import com.example.erp.core.ComputerChanges
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.PersonalRecords
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import com.example.erp.core.Why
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
 * "Read one personal record" against a pretend server: what is asked, whose record it is and why stand on the page before the
 * fingerprint; the answer is signed and sent once under one request ID; a refusal is said in words and the list is read
 * again; without signal, or from an older list, nothing can be decided; no flag or no call on the server: no row, no page.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class PersonalRecordsScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ROW = "Meena asks. Salary Slip SAL-0001"
        const val YES = "Yes, let Meena read it"
        const val ENDS = "Read only, and only this one record. It ends by itself"
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val asks: Map<String, Any?> = mapOf(
        "name" to "PDC-1", "kind" to "record", "state" to "Waiting", "administrator" to "admin@example.com", "administrator_name" to "Meena", "whose" to "Ravi",
        "reason" to "Bank asks for the slip", "record_type" to "Salary Slip", "record_name" to "SAL-0001", "creation" to "2026-12-27 10:42:07.123456",
    )
    private val runs: Map<String, Any?> = asks + mapOf("name" to "PDC-2", "state" to "Open", "record_name" to "SAL-0002", "ends_at" to "2026-12-27 11:30:00")

    private fun rows(vararg rows: Map<String, Any?>) = JSONArray(rows.map { JSONObject(it) }).toString()
    private fun list(waiting: String = rows(asks), open: String = "[]", minutes: String? = "60"): Reply =
        Reply.Answer(200, fields = mapOf("code" to "done", "waiting" to waiting, "open" to open, "messages" to "[]", "minutes" to minutes))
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
    private var left = 0
    private var view: android.view.View? = null

    private val writes = ServerAdminLists(
        Transport { _, _, _ -> error("the admin's lists are not read here") },
        Transport { method, args, id ->
            sent += Sent(method, args, id)
            readAfter?.let { read = it }
            answers.poll() ?: Reply.Answer(
                200,
                fields = when {
                    method == PersonalRecords.END -> mapOf("code" to "done", "case" to args["case"], "state" to "Ended")
                    args["approve"] == "1" -> mapOf("code" to "done", "case" to args["case"], "state" to "Open", "until" to "2026-12-27T11:30:00.123456")
                    else -> mapOf("code" to "done", "case" to args["case"], "state" to "Refused")
                },
            )
        },
        Tracer(), openSms = { _, _ -> true }, user = { "head@example.com" },
    )
    private val server = ServerPersonalRecords(Transport { method, args, _ -> assertEquals(PersonalRecords.LIST, method); reads += args; read }, writes)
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
        ErpTheme(palette) { PersonalRecordsScreen(server, { what, done -> sign(what, done) }, onLeave = { left++ }) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun button(label: String) = compose.onNode(hasText(label) and hasClickAction())
    private fun tap(label: String) {
        waitFor(label)
        button(label).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        compose.onAllNodesWithText(text, substring = true)[0].also { runCatching { it.performScrollTo() } }.assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun noButton(text: String) = assertEquals(text, 0, compose.onAllNodes(hasText(text, substring = true) and hasClickAction()).fetchSemanticsNodes().size)
    private fun back() {
        compose.onNodeWithContentDescription("Back").also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    /** The question's page, from its row. */
    private fun question() {
        tap(ROW)
        waitFor(YES)
    }

    /** The next automatic try, once the last one is over on the page too. */
    private fun nextTry() {
        settled()
        passNow()
    }
    private fun settled() = compose.waitUntil(WAIT_MS) { !AdminListIds.sending && compose.onAllNodesWithText("Sending. Wait for the answer.").fetchSemanticsNodes().isEmpty() }

    /** Everything stands on the page before the fingerprint; the yes is exactly what is signed, once, and never a "hold back". */
    @Test
    fun theQuestionAsShownIsSignedOnce() {
        open()
        shown(ROW)
        shown("About Ravi. Asked on 27-Dec-26 at 10:42.")
        absent("admin@example.com")
        assertEquals("the list is asked for without any field", emptyMap<String, String?>(), reads.single())
        question()
        for (text in listOf("Meena asks to read this record: Salary Slip SAL-0001.", "This record is about Ravi.", "Why: Bank asks for the slip", "$ENDS after 60 minutes.", YES, "No")) shown(text)
        absent("admin@example.com")
        assertEquals("nothing is asked or sent by looking", 0, asked.size + sent.size)
        tap(YES)
        shown("Done. Meena can read this record until 11:30.")
        assertEquals(listOf("Let Meena read Salary Slip SAL-0001, about Ravi. Reason: Bank asks for the slip"), asked)
        assertEquals("looked at once more before the fingerprint", 2, reads.size)
        val one = sent.single()
        assertEquals(PersonalRecords.DECIDE, one.method)
        // Exactly these fields: the body is made of them alone (core SignedDecision.body), so this is what is signed.
        assertEquals("""{"approve":"1","case":"PDC-1","request_id":"${one.id}"}""", SignedDecision.body(one.args))
        noButton(YES)
        read = list(waiting = "[]")
        tap("Back to the list")
        shown("No request waits for you.")
        assertEquals(0, left)
    }

    @Test
    fun noIsSignedToo() {
        open()
        question()
        tap("No")
        shown("Done. Meena cannot read this record.")
        assertEquals(listOf("Do not let Meena read Salary Slip SAL-0001, about Ravi"), asked)
        assertEquals("""{"approve":"0","case":"PDC-1","request_id":"${sent.single().id}"}""", SignedDecision.body(sent.single().args))
    }

    /** The person will not be told: said on the page before the yes, and in the fingerprint question before the reason. */
    @Test
    fun whoIsNotToldIsSaidBeforeTheYes() {
        read = list(waiting = rows(asks + ("person_is" to "left")))
        open()
        question()
        shown("Ravi has left. They will not be told.")
        tap(YES)
        shown("Done. ")
        assertEquals(listOf("Let Meena read Salary Slip SAL-0001, about Ravi. Ravi has left. They will not be told. Reason: Bank asks for the slip"), asked)
    }

    /** That changed between the page and the fingerprint: nothing is signed. */
    @Test
    fun whoIsNotToldChangedMeanwhile() {
        open()
        question()
        absent("will not be told")
        read = list(waiting = rows(asks + ("person_is" to "left")))
        tap(YES)
        shown(PersonalRecords.CHANGED)
        assertEquals(0, asked.size + sent.size)
    }

    /** No name sent (an older server, or several people): said before the fingerprint, on the page and in its question; no minutes: nothing about them. */
    @Test
    fun withoutANameOrMinutesThePageSaysSo() {
        for (row in listOf(asks - "whose", asks + ("whose" to null))) assertEquals(null, PersonalRecords.read(listOf(row), emptyList<Any>(), null)!!.waiting.single().whose)
        read = list(waiting = rows(asks + ("whose" to null)), minutes = null)
        open()
        shown("Asked on 27-Dec-26 at 10:42.")
        absent("About")
        question()
        shown("This record is about several people, or the name is not shown.")
        shown("$ENDS.")
        absent("minutes")
        absent("null")
        tap(YES)
        shown("Done. ")
        assertEquals(listOf("Let Meena read Salary Slip SAL-0001, name not shown. Reason: Bank asks for the slip"), asked)
    }

    /** The refusal in words over the list read again; the row stands as the server has it now. */
    private fun refused(code: String, words: String, after: Reply?) {
        readAfter = after
        answers += refusal(code)
        open()
        question()
        tap(YES)
        shown(words)
        absent(code)
        compose.waitUntil(WAIT_MS) { reads.size == 3 }
        if (after == null) shown(ROW) else shown("No request waits for you.")
        noButton(YES)
        assertEquals(1, sent.size)
        assertTrue("its request ID is not used again", AdminListIds.isEmpty())
    }

    @Test
    fun refusedAsNotTheHrHead() = refused("hr_head_only", "Only the HR Head can answer this. Nothing was changed.", after = null)

    @Test
    fun refusedAsOnesOwnRequest() = refused("own_request", "You cannot answer your own request. Nothing was changed.", after = null)

    @Test
    fun refusedAsAlreadyEnded() = refused("case_closed", "Somebody has answered this request already, or it is over.", after = list(waiting = "[]"))

    /** The first answer was lost and the second came too late: the yes may stand, so nothing says that it does not. */
    @Test
    fun tooLateAfterALostAnswerNeverSaysThatNothingChanged() {
        answers += Reply.NoConnection("lost", sent = true)
        answers += Reply.Answer(403, "This took too long. Nothing was decided.", mapOf("code" to "signature_expired"), frappe = true)
        open()
        question()
        tap(YES)
        shown("No answer yet.")
        read = list(waiting = "[]", open = rows(runs))
        nextTry()
        shown("The time is over. Look at the list to see what counts now.")
        shown("Allowed")
        for (text in listOf("Nothing was", YES, "Try again")) absent(text)
        assertEquals("one fingerprint", 1 to 2, asked.size to sent.size)
    }

    /** The first answer was lost, then [reply] refuses: the yes may stand, so "Nothing was changed" is said only when the server knows it. */
    private fun refusedAfterALostOne(reply: Reply.Answer, words: String = PersonalRecords.TOO_LATE) {
        answers += Reply.NoConnection("lost", sent = true)
        answers += reply
        open()
        question()
        tap(YES)
        shown("No answer yet.")
        read = list(waiting = "[]", open = rows(runs))
        nextTry()
        shown(words)
        shown("Allowed")
        if (words == PersonalRecords.TOO_LATE) for (never in listOf("Nothing was", "nothing was", "not there any more")) absent(never)
        absent(YES)
        assertEquals("one fingerprint, one request ID", 1 to 1, asked.size to sent.map { it.id }.toSet().size)
    }

    @Test
    fun aGateways404AfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(404, null))

    @Test
    fun signedOutAfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(401, null))

    @Test
    fun theSignInPageAfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(302, null))

    @Test
    fun aBare403AfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(Reply.Answer(403, null))

    /** Given before the server looks at the request ID. */
    @Test
    fun thePhoneRefusedAfterALostOneSaysNothingOfTheChange() = refusedAfterALostOne(refusal("phone_not_confirmed"))

    @Test
    fun theServersOwnNoAfterALostOneKeepsItsWords() = refusedAfterALostOne(refusal("case_closed"), PersonalRecords.CLOSED)

    /** The same for "End it now". */
    @Test
    fun anEndRefusedAfterALostOneSaysNothingOfTheChange() {
        read = list(waiting = "[]", open = rows(runs))
        answers += Reply.NoConnection("lost", sent = true)
        answers += Reply.Answer(401, null)
        open()
        tap("End it now")
        tap("End")
        shown("No answer yet.")
        nextTry()
        shown(PersonalRecords.TOO_LATE)
        for (never in listOf("nothing was saved", "Nothing was", "asks again by itself")) absent(never)
    }

    @Test
    fun aCodeNobodyKnowsIsNeverShown() {
        answers += refusal("strange_code", 417)
        open()
        question()
        tap(YES)
        shown("This could not be done. Nothing was changed.")
        for (text in listOf("strange_code", "Reason:", "null")) absent(text)
    }

    /** Two taps in the same moment, before the page can draw anything new. */
    @Test
    fun aDoubleTapSendsOnce() {
        open()
        question()
        val tapOnce = button(YES).fetchSemanticsNode().config[SemanticsActions.OnClick].action!!
        compose.runOnUiThread { repeat(2) { tapOnce() } }
        shown("Done. ")
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    /** The answer is lost: the same request goes again by itself with no second fingerprint; opened again it is a new one. */
    @Test
    fun aLostAnswerIsAskedAgainWithTheSameRequestId() {
        repeat(2) { answers += Reply.NoConnection("lost", sent = true) }
        open()
        question()
        tap(YES)
        shown("No answer yet. The app asks again by itself.")
        for (text in listOf("Reason:", "null", "not done")) absent(text)
        noButton(YES)
        nextTry()
        compose.waitUntil(WAIT_MS) { sent.size == 2 && !AdminListIds.sending }
        assertEquals("one fingerprint", 1, asked.size)
        assertEquals("one request ID", 1, sent.map { it.id }.toSet().size)
        assertEquals("the same fields", 1, sent.map { it.args }.toSet().size)
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Sending. Wait for the answer.").fetchSemanticsNodes().isEmpty() }
        back()
        question()
        tap(YES)
        shown("Done. ")
        assertEquals("a new fingerprint", 2, asked.size)
        assertFalse("and a new request ID", sent[2].id == sent[0].id)
    }

    /** The server no longer takes the signature: the page stops asking by itself and says to look first. */
    @Test
    fun afterTheSignaturesTimeItNoLongerAsksByItself() {
        answers += Reply.NoConnection("lost", sent = true)
        open()
        question()
        tap(YES)
        shown("No answer yet.")
        val over = Recover.clock() + SettingsInUse.windows.signalSeconds * 1000L
        Recover.clock = { over }
        nextTry()
        shown(SignedDecision.noAnswer())
        absent("asks again by itself")
        nextTry()
        compose.waitForIdle()
        assertEquals("nothing more by itself", 1, sent.size)
        // Nor by a tap: only the list, read again, says what became of it.
        noButton("Try again")
        noButton(YES)
        read = list(waiting = "[]", open = rows(runs))
        tap("Back to the list")
        shown("Allowed")
        assertEquals("one fingerprint, one request", 1 to 1, asked.size to sent.size)
    }

    /** The quiet "Try again" beside the automatic tries, tapped once the time is over: nothing is sent. */
    @Test
    fun aTapAfterTheSignaturesTimeSendsNothing() {
        repeat(20) { answers += Reply.NoConnection("lost", sent = true) }
        var at = Recover.clock()
        Recover.clock = { at }
        fun tick() {
            settled()
            Recover.tick(open = true)
            androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
            compose.waitForIdle()
        }
        open()
        question()
        tap(YES)
        shown("No answer yet.")
        // The fast tries (5, 15 and 60 s) are used up inside the signature's time.
        for (wait in listOf(5_000L, 15_000L, 60_000L)) {
            tick()
            at += wait
            tick()
        }
        tick()
        settled()
        assertTrue("the automatic tries slowed down", Recover.slow)
        waitFor("Try again")
        val before = sent.size
        at += SettingsInUse.windows.signalSeconds * 1000L
        tap("Try again")
        shown(SignedDecision.noAnswer())
        assertEquals(before, sent.size)
        noButton("Try again")
    }

    private fun notSigned(now: Reply, words: String) {
        open()
        question()
        read = now
        tap(YES)
        shown(words)
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun changedAtTheSecondLookSignsNothing() = notSigned(list(waiting = rows(asks + ("reason" to "Another reason"))), "This request has changed. Nothing was decided. Look at it again.")

    @Test
    fun anotherPersonsRecordAtTheSecondLookSignsNothing() = notSigned(list(waiting = rows(asks + ("whose" to "Asha"))), "This request has changed. Nothing was decided. Look at it again.")

    @Test
    fun goneAtTheSecondLookSignsNothing() = run {
        notSigned(list(waiting = "[]"), "This request is not there any more.")
        absent("Nothing was changed")
    }

    @Test
    fun withoutSignalAtTheSecondLookSignsNothing() {
        notSigned(Reply.NoConnection("no signal"), ComputerChanges.NO_SIGNAL)
        // The signal is back: the same page goes on.
        read = list()
        tap(YES)
        shown("Done. ")
        assertEquals(1, sent.size)
    }

    /** Nothing of the list read before the refusal, also when the next reading finds no signal. */
    private fun theOldListIsGone() {
        for (text in listOf("As of ", ROW, "Meena", "Ravi")) absent(text)
        noButton(YES)
    }

    /** "Not allowed" at the second look: the page goes with its words, and the old list never comes back. */
    @Test
    fun refusedAtTheSecondLookTheOldListIsGone() {
        notSigned(refusal("hr_head_only"), Why.NOT_ALLOWED.sentence)
        waitFor("Try again")
        assertEquals("the list was read again", 3, reads.size)
        theOldListIsGone()
        read = Reply.NoConnection("no signal")
        tap("Try again")
        shown(Why.NO_CONNECTION.sentence)
        theOldListIsGone()
        assertEquals(0, asked.size + sent.size)
    }

    /** The signed answer is refused, and the signal goes before the list is read again. */
    @Test
    fun refusedAndThenWithoutSignalTheOldListIsGone() {
        answers += refusal("hr_head_only")
        readAfter = Reply.NoConnection("no signal")
        open()
        question()
        tap(YES)
        shown("Only the HR Head can answer this. Nothing was changed.")
        shown(Why.NO_CONNECTION.sentence)
        theOldListIsGone()
    }

    @Test
    fun aFingerprintNotGivenSendsNothing() {
        sign = { what, done -> asked += what; done(false, null) }
        open()
        question()
        tap(YES)
        shown("Not signed. Nothing was sent.")
        assertEquals(1 to 0, asked.size to sent.size)
        shown(YES)
    }

    @Test
    fun withoutSignalNothingIsOffered() {
        read = Reply.NoConnection("no signal")
        open()
        shown(Why.NO_CONNECTION.sentence)
        absent("Meena")
        read = list()
        passNow()
        shown(ROW)
    }

    /** The list read before stays readable without signal, but nobody decides or ends anything from it. */
    @Test
    fun fromAnOlderListNobodyDecides() {
        read = list(open = rows(runs))
        open()
        shown("Meena can read it until 11:30.")
        shown("End it now")
        question()
        // Answered, and the signal goes before the list is read again.
        readAfter = Reply.NoConnection("no signal")
        tap("No")
        shown("Done. ")
        tap("Back to the list")
        shown("As of ")
        shown(SignedDecision.NEEDS_SIGNAL)
        shown(ROW)
        noButton("Meena asks.")
        noButton("End it now")
        compose.onNode(hasText(ROW)).performClick()
        compose.waitForIdle()
        absent(YES)
        assertEquals(1, sent.size)
    }

    /** Ending only takes something away: asked once, no fingerprint, and never "ended" without an answer. */
    @Test
    fun endItNowNeedsNoFingerprint() {
        read = list(waiting = "[]", open = rows(runs))
        answers += Reply.NoConnection("lost", sent = true)
        open()
        shown("Allowed")
        shown("Salary Slip SAL-0002")
        tap("End it now")
        shown("End it now? Meena can no longer read this record.")
        shown("This record is about Ravi.")
        tap("Cancel")
        assertEquals("cancelled: nothing is sent", 0, sent.size)
        tap("End it now")
        tap("End")
        shown("No answer yet. The app asks again by itself.")
        absent("Ended.")
        nextTry()
        shown("Ended. Meena can no longer read this record.")
        assertEquals("no fingerprint", 0, asked.size)
        assertEquals("one request ID", 1, sent.map { it.id }.toSet().size)
        for (one in sent) assertEquals(PersonalRecords.END to mapOf("case" to "PDC-2", "request_id" to one.id), one.method to one.args)
        read = list(waiting = "[]")
        tap("Back to the list")
        shown("No request waits for you.")
        absent("Allowed")
    }

    @Test
    fun anEndRefusedIsSaidInWords() {
        read = list(waiting = "[]", open = rows(runs))
        answers += refusal("case_unknown")
        open()
        tap("End it now")
        tap("End")
        shown("This request is not there any more, or you cannot end it.")
        absent("case_unknown")
        absent("asks again by itself")
    }

    /** A row that somebody else answers comes without a name: this person cannot end it, so it is not offered. */
    @Test
    fun aRowThatSomebodyElseAnswersCannotBeEnded() {
        read = list(waiting = "[]", open = rows(runs + ("whose" to null)))
        open()
        shown("Meena can read it until 11:30.")
        noButton("End it now")
    }

    /** About several people, so without a name, but the server says that this person may end it. */
    @Test
    fun theServersWordOffersTheEndWithoutAName() {
        read = list(waiting = "[]", open = rows(runs + mapOf("whose" to null, "may_end" to true)))
        open()
        tap("End it now")
        tap("End")
        shown("Ended.")
        assertEquals(PersonalRecords.END, sent.single().method)
    }

    /** A damaged row is said, never "No request waits". */
    @Test
    fun aDamagedRowIsSaid() {
        read = list(waiting = rows(asks - "reason"))
        open()
        shown("A request could not be read.")
        absent("No request waits")
        noButton("Meena asks.")
    }

    /** A gateway's 404 is no word of the ERP that it has no such call: the page stays and says that the list could not be read. */
    @Test
    fun aGateways404DoesNotTakeThePageAway() {
        read = Reply.Answer(404, null)
        open()
        shown(Why.SERVER_FAILED.sentence)
        absent("No request waits")
        assertFalse(server.notThere)
        assertEquals(0, left)
    }

    /** Its alert's tap and its Inbox row open this page, never the page of the other approvals. */
    @Test
    fun theAlertAndTheInboxRowOpenThisPage() {
        inbox(server)
        shown(ROW)
        compose.onNode(hasText(Place.INBOX.label) and isSelectable()).performClick()
        compose.waitForIdle()
        tap(PersonalRecords.TITLE)
        shown(ROW)
        assertEquals("nothing is asked or sent by opening it", 0, asked.size + sent.size)
    }

    /** Rung, but without the page (an older start answer): said in words, nothing to press that leads nowhere. */
    @Test
    fun anAlertWithoutThePageSaysSo() {
        inbox(null)
        shown("Answer this under More, Read one personal record.")
        noButton(YES)
        assertEquals(0, asked.size + sent.size)
    }

    private fun inbox(records: ServerPersonalRecords?) {
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        val mark = "0123456789abcdef0123456789abcdef"
        val waits = Transport { method, _, _ ->
            // Never the page of the other approvals.
            assertFalse(method, method.endsWith(".approval"))
            when (method.substringAfterLast('.')) {
                "waiting" -> Reply.Answer(200, fields = mapOf("items" to """[{"mark": "$mark", "reason": "approval", "doctype": "Personal Data Case", "docname": "PDC-1", "state": "Waiting", "waiting_since": "2026-12-27 10:42:00"}]"""))
                "team_requests" -> Reply.Answer(200, fields = mapOf("value" to "[]"))
                else -> Reply.NoConnection("test")
            }
        }
        val none = Transport { _, _, _ -> Reply.NoConnection("test") }
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, inbox = ServerInbox(waits, none, Tracer()) { null }, personalRecords = records),
                    { what, done -> sign(what, done) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {}, goTo = Place.INBOX, goItem = InboxJump(mark),
                )
            }
        }
    }

    /** A server without the call: the page goes at once, with no error line. */
    @Test
    fun withoutTheCallThePageGoes() {
        read = noCall
        open()
        compose.waitUntil(WAIT_MS) { left > 0 }
        for (text in listOf("Failed", "does not offer", "Try again", "asks")) absent(text)
        assertTrue(server.notThere)
        assertEquals(0, asked.size + sent.size)
    }

    /** The other phone of the person: the list is for the key phone only. */
    @Test
    fun onAnotherPhoneItSaysWhere() {
        read = refusal("phone_only")
        open()
        shown("Open this on your key phone.")
        absent("phone_only")
    }

    /** Under More only for who the server names (core Access.personalRecords), on phone and tablet; gone once the server has no such call. */
    private fun theRowInMore() {
        val phone = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)
        var mine by mutableStateOf<ServerPersonalRecords?>(null)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                AppFrame(
                    FrameState(Palettes.LIGHT, testBuild = false, emptyList(), phone, "Test Phone", "0.1.0", true, true, false, lux = 24f, personalRecords = mine),
                    { what, done -> sign(what, done) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {},
                )
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        absent(PersonalRecords.TITLE)
        assertEquals("nothing is asked without the flag", 0, reads.size)
        mine = server
        compose.waitForIdle()
        shown(PersonalRecords.ROW)
        openRow()
        shown(ROW)
        back()
        read = noCall
        openRow()
        compose.waitUntil(WAIT_MS) { server.notThere && compose.onAllNodesWithText(PersonalRecords.TITLE, substring = true).fetchSemanticsNodes().isEmpty() }
        absent("Try again")
    }

    private fun openRow() {
        waitFor(PersonalRecords.ROW)
        compose.onNode(hasText(PersonalRecords.TITLE, substring = true) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }

    @Test
    fun theRowInMoreOnAPhone() = theRowInMore()

    @Test @Config(qualifiers = "w1280dp-h800dp")
    fun theRowInMoreOnATablet() = theRowInMore()

    private fun secure() = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    @Test
    fun noScreenshotAndNoErrorPictureOnAnyOfItsPages() {
        read = list(open = rows(runs))
        var on by mutableStateOf(true)
        val before = PhoneReports.payShown.get()
        compose.setContent {
            view = LocalView.current
            ErpTheme(Palettes.LIGHT) { if (on) PersonalRecordsScreen(server, sign, onLeave = {}) else Text("Another page") }
        }
        fun covered(page: String) = assertTrue(page, secure() && PhoneReports.payShown.get() > before)
        waitFor(ROW)
        covered("the list")
        question()
        covered("the question")
        back()
        tap("End it now")
        covered("the end")
        on = false
        waitFor("Another page")
        assertFalse("only this screen's", secure())
        assertEquals(before, PhoneReports.payShown.get())
    }

    /** Every tap target is 48 dp or more, on the list, the question and the end. */
    private fun targets(palette: Palette) {
        read = list(open = rows(runs))
        open(palette)
        fun check(page: String) {
            val min = with(compose.onAllNodes(isRoot()).fetchSemanticsNodes().first().layoutInfo.density) { 48.dp.toPx() }
            for (node in compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()) assertTrue("$page: a tap target is only ${node.size.height} px tall", node.size.height >= min - 1)
        }
        waitFor(ROW)
        check("the list")
        question()
        check("the question")
        back()
        tap("End it now")
        check("the end")
    }

    @Test fun targetsLight() = targets(Palettes.LIGHT)

    @Test fun targetsDark() = targets(Palettes.DARK)

    @Test @Config(fontScale = 2.0f, qualifiers = "w320dp-h640dp") fun targetsOutdoorWithTheLargestText() = targets(Palettes.OUTDOOR)
}
