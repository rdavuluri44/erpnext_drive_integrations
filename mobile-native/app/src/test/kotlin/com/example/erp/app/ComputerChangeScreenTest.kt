package com.example.erp.app

import androidx.compose.foundation.layout.Column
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
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.dp
import com.example.erp.app.hybrid.QrWords
import com.example.erp.core.AdminPhone
import com.example.erp.core.ComputerChanges
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.SignedDecision
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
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
 * P364: the admin's settings change started on a computer, against a pretend server and a pretend camera (the reader
 * hands on what the test taps): what is shown is what is signed, once, with one request ID; without signal nothing is
 * signed; a lost answer is asked again by itself; another person's change shows no value; "Not me" stops it.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ComputerChangeScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        const val ID = "abcDEF0123456789_-abcd"
        const val CODE = "ERP-CHANGE:1:$ID"
        const val SIGN_IN = "FIDO:/36159648052019362517504260955290002947359204206924906679436391951748420183462729101113390517755152194814879776992034464160019135683026"
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val shownChange = mapOf(
        "change" to ID, "page" to "app", "key" to "late_after", "label" to "Late after (minutes)", "default" to "10", "range" to "0 to 120", "before" to "15", "value" to "20",
        "reason" to "Traffic in the rains", "started_at" to "2026-12-24 10:42:07", "computer_signed_in_at" to "2026-12-24 09:12:00", "expires_in_s" to "280",
    )

    @Volatile
    private var read: Reply = Reply.Answer(200, fields = shownChange)
    private val reads = CopyOnWriteArrayList<Map<String, String?>>()
    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val asked = CopyOnWriteArrayList<String>()
    private var left = 0
    private var onScreen by mutableStateOf(true)
    private val decisions = Decisions()
    private val headers = CopyOnWriteArrayList<String?>()
    private var sessions = 0
    private var view: android.view.View? = null

    private val server = ServerAdminLists(
        Transport { method, args, _ -> assertEquals(ComputerChanges.READ, method); reads += args; ticking(read) },
        Transport { method, args, id -> sent += Sent(method, args, id); headers += decisions.header(method, id, SignedDecision.body(args), "me@example.com", 0, null); answers.poll() ?: Reply.Answer(200, fields = mapOf("code" to "done", "value" to args["value"])) },
        Tracer(), openSms = { _, _ -> true }, user = { "me@example.com" },
    )
    private var sign: (String, (Boolean, String?) -> Unit) -> Unit = { what, done -> asked += what; done(true, null) }

    /** The code's time runs: every reading has some seconds less. */
    private fun ticking(reply: Reply) = if (reply is Reply.Answer && "expires_in_s" in reply.fields) reply.copy(fields = reply.fields + ("expires_in_s" to "${281 - reads.size}")) else reply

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

    private fun open(palette: Palette = Palettes.LIGHT, withSessions: Boolean = true) {
        compose.setContent {
            view = LocalView.current
            ErpTheme(palette) {
                if (onScreen) ComputerChangeScreen(server, { what, done -> sign(what, done) }, onLeave = { left++ }, onSessions = if (withSessions) ({ sessions++ }) else null) { onRead ->
                    Column {
                        Text("Pretend camera")
                        OutlineButton("Read the change", { onRead(CODE) })
                        OutlineButton("Read a sign-in", { onRead(SIGN_IN) })
                        OutlineButton("Give up", { onRead(null) })
                    }
                }
            }
        }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun tap(label: String) {
        waitFor(label)
        compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        compose.onAllNodesWithText(text, substring = true)[0].also { runCatching { it.performScrollTo() } }.assertIsDisplayed()
    }
    /** The next automatic try, once the last one is over on the page too. */
    private fun nextTry() {
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Sending. Wait for the answer.").fetchSemanticsNodes().isEmpty() }
        passNow()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun scan() { tap("Read the change"); waitFor(ComputerChanges.QUESTION) }
    private fun saves() = sent.filter { it.method == AdminPhone.SETTING_SET }

    @Test
    fun theChangeAsShownIsSignedOnce() {
        open()
        scan()
        assertEquals(mapOf("change" to ID), reads.single())
        for (text in listOf(
            "Change this setting?", "Late after (minutes)", "Now", "15", "After", "20", "Reason typed on the computer: Traffic in the rains",
            "You started this at 10:42 on the computer where you signed in at 09:12. If this was not you, tap Not me.", "Confirm with fingerprint", "Not me",
        )) shown(text)
        assertEquals("nothing is asked or sent by looking", 0, asked.size + sent.size)
        tap("Confirm with fingerprint")
        shown("Saved. Late after (minutes): 15 -> 20.")
        assertEquals(listOf("Change Late after (minutes): 15 -> 20. Reason: Traffic in the rains"), asked)
        val one = sent.single()
        assertEquals(AdminPhone.SETTING_SET, one.method)
        // Exactly these fields: the body is made of them alone (core SignedDecision.body), so this is what is signed.
        assertEquals(
            """{"before":"15","computer_request":"$ID","key":"late_after","page":"app","reason":"Traffic in the rains","request_id":"${one.id}","value":"20"}""",
            SignedDecision.body(one.args),
        )
        absent("Confirm with fingerprint")
        absent("Try again")
        tap("Back")
        assertEquals(1, left)
    }

    @Test
    fun aSignInCodeIsRefusedAndNothingIsRead() {
        open()
        tap("Read a sign-in")
        shown("This is not a code for a change. On the computer, open the settings page and press Show the code.")
        assertEquals(0, reads.size + sent.size)
        tap("Scan a new code")
        shown("Pretend camera")
        tap("Give up")
        assertEquals(1, left)
    }

    @Test
    fun anotherPersonsChangeShowsNoValue() {
        read = Reply.Answer(403, "x", mapOf("code" to "change_not_yours", "label" to "Late after (minutes)", "value" to "20"))
        open()
        tap("Read the change")
        shown("Another person's account started this change. You cannot confirm it. Nothing was changed.")
        for (hidden in listOf("Late after", "20", "Confirm with fingerprint", "Not me")) absent(hidden)
        assertEquals(0, sent.size)
    }

    @Test
    fun aCodeThatIsGoneLeadsToANewOne() {
        read = Reply.Answer(417, "x", mapOf("code" to "change_gone"))
        open()
        tap("Read the change")
        shown("This code does not work any more. Nothing new was changed. Show a new code on the computer.")
        absent("Try again")
        read = Reply.Answer(200, fields = shownChange)
        tap("Scan a new code")
        scan()
    }

    /** Gone or changed between the reading and the fingerprint: looked at once more first, so nothing is signed. */
    @Test
    fun goneBeforeTheFingerprintSignsNothing() {
        open()
        scan()
        read = Reply.Answer(417, "x", mapOf("code" to "computer_signed_out"))
        tap("Confirm with fingerprint")
        shown("The computer was signed out, so nothing was changed. Sign in there and start again.")
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun anAnswerThatDiffersFromTheOneShownSignsNothing() {
        open()
        scan()
        read = Reply.Answer(200, fields = shownChange + ("value" to "90"))
        tap("Confirm with fingerprint")
        shown("It was changed by someone else since you opened it, so nothing was saved. Open it again and decide again.")
        assertEquals(0, asked.size + sent.size)
    }

    @Test
    fun withoutSignalNothingIsSigned() {
        open()
        scan()
        read = Reply.NoConnection("no signal")
        tap("Confirm with fingerprint")
        shown("This needs signal. Nothing was changed. Do it again where there is signal.")
        assertEquals(0, asked.size + sent.size)
        // The signal is back: the same page goes on.
        read = Reply.Answer(200, fields = shownChange)
        tap("Confirm with fingerprint")
        shown("Saved. ")
        assertEquals(1, sent.size)
    }

    @Test
    fun withoutSignalAtTheScanItIsReadByItselfLater() {
        read = Reply.NoConnection("no signal")
        open()
        tap("Read the change")
        shown("This needs signal. Nothing was changed. Do it again where there is signal.")
        read = Reply.Answer(200, fields = shownChange)
        passNow()
        shown("Change this setting?")
    }

    /** Asked to wait (a 429 without a code): the page says that it tries; after a tap on Confirm the words of a save stay. */
    @Test
    fun askedToWaitItSaysThatItTries_andAfterConfirmASavesWords() {
        read = Reply.Answer(429)
        open()
        tap("Read the change")
        shown("Didn't work. Trying...")
        read = Reply.Answer(200, fields = shownChange)
        passNow()
        shown("Change this setting?")
        read = Reply.Answer(429)
        tap("Confirm with fingerprint")
        shown("Please try again later.")
        absent("Didn't work.")
        assertEquals(0, sent.size)
    }

    /** P412: a server that failed says only the short text while the page tries again by itself. */
    @Test
    fun aServerThatFailedSaysOnlyTheShortText() {
        read = Reply.Answer(500)
        open()
        tap("Read the change")
        shown("Didn't work. Trying...")
        absent("could not answer just now")
        read = Reply.Answer(200, fields = shownChange)
        passNow()
        shown("Change this setting?")
    }

    @Test
    fun aFingerprintNotGivenSendsNothing() {
        sign = { what, done -> asked += what; done(false, null) }
        open()
        scan()
        tap("Confirm with fingerprint")
        shown("Not signed. Nothing was sent.")
        assertEquals(0, sent.size)
        shown("Confirm with fingerprint")
    }

    /** The answer is lost, then the server is still at it: the same request goes again by itself, with no second fingerprint. */
    @Test
    fun aLostAnswerIsAskedAgainWithTheSameRequestId() {
        answers += Reply.NoConnection("lost", sent = true)
        answers += Reply.Answer(409, "x", mapOf("code" to "in_progress"))
        open()
        scan()
        tap("Confirm with fingerprint")
        shown("No answer yet. The app asks again by itself. The computer also shows if it was saved.")
        absent("Confirm with fingerprint")
        absent("Not me")
        for (times in 2..3) {
            nextTry()
            compose.waitUntil(WAIT_MS) { saves().size == times && !AdminListIds.sending }
        }
        shown("Saved. ")
        assertEquals("one fingerprint", 1, asked.size)
        assertEquals("one request ID", 1, saves().map { it.id }.toSet().size)
        assertEquals("the same fields", 1, saves().map { it.args }.toSet().size)
    }

    /** Left without an answer and scanned again: a new request with its own fingerprint, never the first one's signature. */
    @Test
    fun theSameCodeScannedAgainIsANewRequest() {
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(256) }.generateKeyPair()
        sign = { what, done ->
            asked += what
            decisions.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), what)
            done(true, null)
        }
        answers += Reply.NoConnection("lost", sent = false)
        answers += Reply.NoConnection("lost", sent = false)
        open()
        scan()
        tap("Confirm with fingerprint")
        shown("No answer yet.")
        nextTry()
        compose.waitUntil(WAIT_MS) { saves().size == 2 && !AdminListIds.sending }
        assertEquals("the open page: one ID and one signature", 1 to 1, saves().map { it.id }.toSet().size to headers.toSet().size)
        assertEquals("the first signature is used up", null, decisions.armedFor())
        onScreen = false
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("No answer yet.", substring = true).fetchSemanticsNodes().isEmpty() }
        onScreen = true
        scan()
        tap("Confirm with fingerprint")
        shown("Saved. ")
        assertEquals("one new fingerprint", 2, asked.size)
        assertEquals(3, saves().size)
        assertFalse("a new request ID", saves()[2].id == saves()[0].id)
        assertTrue("signed anew", headers[2] != null && headers[2] != headers[0])
    }

    /** The code's time is over and no answer came: it no longer asks by itself; the person still can, with the same request. */
    @Test
    fun afterTheCodesTimeItNoLongerAsksByItself() {
        repeat(2) { answers += Reply.NoConnection("lost", sent = true) }
        open()
        scan()
        tap("Confirm with fingerprint")
        shown("No answer yet.")
        nextTry()
        compose.waitUntil(WAIT_MS) { saves().size == 2 && !AdminListIds.sending }
        compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText("Sending. Wait for the answer.").fetchSemanticsNodes().isEmpty() }
        val over = Recover.clock() + 280_000
        Recover.clock = { over }
        nextTry()
        shown("Try again")
        shown("No answer yet. Look on the computer if it was saved, or tap Try again.")
        absent("asks again by itself")
        nextTry()
        compose.waitForIdle()
        assertEquals("nothing more by itself", 2, saves().size)
        answers += Reply.NoConnection("lost", sent = true)
        tap("Try again")
        compose.waitUntil(WAIT_MS) { saves().size == 3 && !AdminListIds.sending }
        shown("No answer yet. Look on the computer if it was saved, or tap Try again.")
        absent("asks again by itself")
        nextTry()
        compose.waitForIdle()
        assertEquals("still nothing by itself", 3, saves().size)
        tap("Try again")
        shown("Saved. ")
        assertEquals("the same request", 1, saves().map { it.id }.toSet().size)
        assertEquals("one fingerprint", 1, asked.size)
    }

    @Test
    fun aDefaultOfSeveralItemsIsReadable() {
        read = Reply.Answer(200, fields = shownChange + mapOf("key" to "modules", "label" to "Modules shown in the app", "default" to """["tasks","my_day"]""", "before" to "tasks", "value" to ""))
        open()
        scan()
        shown("Default (tasks, my_day)")
        absent("[")
        tap("Confirm with fingerprint")
        shown("Saved. Modules shown in the app: tasks -> Default (tasks, my_day).")
        assertEquals("", saves().single().args["value"])
    }

    /** It first arrives after its time: the server refuses it, and its own sentence is shown, not an approval's. */
    @Test
    fun aFirstArrivalTooLateShowsTheServersSentence() {
        answers += Reply.NoConnection("lost", sent = false)
        answers += Reply.Answer(417, "This was approved some time ago. Open it again and decide again.", mapOf("code" to "decision_too_old"))
        open()
        scan()
        tap("Confirm with fingerprint")
        shown("No answer yet.")
        nextTry()
        shown("This was approved some time ago. Open it again and decide again.")
        shown("Scan a new code")
        assertTrue("its request ID is not used again", AdminListIds.isEmpty())
    }

    @Test
    fun notMeStopsItAndLeadsToTheOtherSignIns() {
        open()
        scan()
        tap("Not me")
        shown("Stopped. Nothing was changed. Someone may be using your computer sign-in.")
        val stop = sent.single()
        assertEquals(ComputerChanges.STOP, stop.method)
        assertEquals(mapOf("change" to ID, "request_id" to stop.id), stop.args)
        assertEquals("a stop needs no fingerprint", 0, asked.size)
        tap("End all other sign-ins")
        assertEquals(1, sessions)
    }

    @Test
    fun notMeWithoutAnAnswerGoesAgainByItself() {
        answers += Reply.NoConnection("lost", sent = true)
        open(withSessions = false)
        scan()
        tap("Not me")
        shown("No answer yet. The app asks again by itself.")
        absent("End all other sign-ins")
        nextTry()
        shown("Stopped. Nothing was changed.")
        assertEquals(2, sent.size)
        assertEquals("one request ID", 1, sent.map { it.id }.toSet().size)
    }

    private fun secure() = (view!!.context as android.app.Activity).window.attributes.flags and android.view.WindowManager.LayoutParams.FLAG_SECURE != 0

    @Test
    fun noScreenshotOnAnyOfItsPages() {
        var on by mutableStateOf(true)
        compose.setContent {
            view = LocalView.current
            ErpTheme(Palettes.LIGHT) {
                if (on) ComputerChangeScreen(server, sign, onLeave = {}, onSessions = null) { onRead -> OutlineButton("Read the change", { onRead(CODE) }) }
                else Text("Another page")
            }
        }
        waitFor("Read the change")
        assertTrue("the camera's page", secure())
        scan()
        assertTrue("the change", secure())
        tap("Not me")
        shown("Stopped.")
        assertTrue("Not me", secure())
        on = false
        waitFor("Another page")
        assertFalse("only this screen's", secure())
    }

    /** No line of [text] ends inside a word, and nothing of it is cut. */
    private fun wholeWords(text: String) {
        val nodes = compose.onAllNodes(SemanticsMatcher("says $text") { node -> node.config.getOrNull(SemanticsProperties.Text)?.any { it.text == text } == true }, useUnmergedTree = true).fetchSemanticsNodes()
        assertTrue(text, nodes.isNotEmpty())
        for (node in nodes) {
            val laid = mutableListOf<TextLayoutResult>()
            node.config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(laid)
            val layout = laid.single()
            // The layout asked for here is laid out at the full width it may take, so the lines themselves are compared.
            assertFalse("$text is cut", layout.didOverflowHeight || (0 until layout.lineCount).any { layout.getLineRight(it) > node.size.width + 1 })
            assertTrue("$text is smaller than 15 sp", layout.layoutInput.style.fontSize.value >= 15f)
            for (line in 0 until layout.lineCount - 1) assertTrue(
                "\"$text\" is broken inside a word after \"${text.take(layout.getLineEnd(line))}\"", text[layout.getLineEnd(line) - 1].isWhitespace(),
            )
        }
    }

    private fun smallScreen(palette: Palette, before: String = "administrator\nnotifications", value: String = "Administrator telecommunications") {
        val name = "Notification telecommunications confirmation (minutes)"
        read = Reply.Answer(200, fields = shownChange + mapOf("label" to name, "before" to before, "value" to value))
        open(palette)
        scan()
        shown(name)
        for (text in listOf(name, before, value, ComputerChanges.QUESTION, ComputerChanges.CONFIRM, ComputerChanges.NOT_ME)) wholeWords(text)
        for (text in listOf("Reason typed", "You started this", ComputerChanges.CONFIRM, ComputerChanges.NOT_ME)) shown(text)
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        for (node in compose.onAllNodes(hasClickAction()).fetchSemanticsNodes()) assertTrue("a tap target is only ${node.size.height} px tall", node.size.height >= min - 1)
        tap(ComputerChanges.CONFIRM)
        shown("Saved. ")
    }

    @Test @Config(fontScale = 2.0f, qualifiers = "w320dp-h640dp")
    fun smallScreenWithTheLargestText() = smallScreen(Palettes.LIGHT)

    @Test @Config(fontScale = 2.0f, qualifiers = "w320dp-h640dp")
    fun smallScreenWithTheLargestTextOutdoor() = smallScreen(Palettes.OUTDOOR)

    @Test @Config(qualifiers = "w320dp-h640dp")
    fun smallScreenWithNormalText() = smallScreen(Palettes.DARK, "15", "Administrators")

    /** The row only for the admin, on their key phone, on a server that has it; it opens the camera for this code only. */
    @Test
    fun theRowInMore() {
        var lists by mutableStateOf<ServerAdminLists?>(server)
        var has by mutableStateOf(true)
        var key by mutableStateOf(true)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), PhoneCheck(emptyList(), usable = true), "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    adminLists = lists, adminPhone = true, computerChange = has, holdsKey = key,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        shown("Confirm a change from the computer")
        key = false
        compose.waitForIdle()
        absent("Confirm a change from the computer")
        key = true
        has = false
        compose.waitForIdle()
        absent("Confirm a change from the computer")
        has = true
        lists = null
        compose.waitForIdle()
        absent("Confirm a change from the computer")
        lists = server
        waitFor("Confirm a change from the computer")
        compose.onNode(hasText("Confirm a change from the computer") and hasClickAction()).performScrollTo().performClick()
        shown(QrWords.ASKING)
    }
}
