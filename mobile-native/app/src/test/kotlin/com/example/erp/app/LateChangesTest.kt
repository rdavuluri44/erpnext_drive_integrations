package com.example.erp.app

import android.content.Context
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.height
import com.example.erp.core.AdminLists
import com.example.erp.core.AdminPhone
import com.example.erp.core.ClockMark
import com.example.erp.core.OtherApprovals
import com.example.erp.core.Outbox
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Requests
import com.example.erp.core.SignedDecision
import com.example.erp.core.SlowDown
import com.example.erp.core.Told
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * An admin change the server refuses when it arrives late (core `SignedDecision` SD20 to SD22), in the outbox: sent again
 * only within the server's seconds; after that only `request_status` is asked, and the person is told which change was
 * not made, was made, or could not be checked. "Not made" only when that is certain.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class LateChangesTest {
    private companion object {
        const val T0 = 1_800_000_000_000L
        const val USER = "worker@example.com"
        const val QUESTION = "Block this person now: Worker One. Reason: lost the phone"
        const val NAMED = "Block this person now: Worker One"
        const val NOT_MADE = "Your change was not made: $NAMED. It must reach the company system within 2 minutes. Do it again when there is a connection."
        const val UNKNOWN = "It could not be checked whether this was done: $NAMED. Do it again to be sure: blocking twice does no harm."
        const val MADE = "This was done: $NAMED."
        const val MINUTE = 60_000L
        val BLOCKED = mapOf("user" to USER, "reason" to "lost the phone")

        /** `request_status`'s answer; [first]: the call's own first answer in it, as JSON. */
        fun status(state: String, first: String? = null, method: String = "person_block") = Reply.Answer(200, fields = mapOf(
            "received" to "${state != "not_received"}", "state" to state, "keep_days" to "90",
            "found" to if (first == null) "[]" else """[{"what": "call", "method": "$method", "answer": $first}]""",
        ))
    }

    @get:Rule
    val compose = createComposeRule()
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private var clock = ClockMark(T0, 50_000, 3)
    private val asked = mutableListOf<Long>()

    /** The request ID of the change signed last ([signed] makes a new one: the app remembers the IDs that left). */
    private var id = ""

    private fun box(): OutboxStore = OutboxStore.of(app).also { it.user = { "a@example.com" }; it.phoneClock = { clock }; it.sendIn = { ms -> asked += ms } }

    /** A new process: only what the safe holds, and nothing in memory. */
    private fun newProcess(): OutboxStore {
        OutboxStoreTest.newStore()
        Session.lock()
        Session.open(ByteArray(32) { 7 })
        return box()
    }

    private fun later(ms: Long, boot: Int = clock.boot) { clock = ClockMark(clock.wallMs + ms, if (boot == clock.boot) clock.sinceBootMs + ms else ms, boot) }

    private class Server(val status: Reply, val change: Reply = Reply.Answer(200, fields = mapOf("code" to "done")), val asked: () -> Unit = {}) : Transport {
        val calls = mutableListOf<String>()
        override fun call(method: String, args: Map<String, String?>, trackingId: String): Reply {
            calls += method
            if (method == Requests.STATUS) asked()
            return if (method == Requests.STATUS) status else change
        }
        val sent get() = calls.count { it != Requests.STATUS }
    }

    private fun flush(server: Server) = box().flush(server, server, Tracer(), now = { clock.wallMs }, pause = {})

    /** The person's fingerprint for [QUESTION], the header made, and the first send's answer ([left]: it may have gone out whole). */
    private fun signed(left: Boolean, method: String = AdminLists.BLOCK, fields: Map<String, String?> = BLOCKED, request: String = java.util.UUID.randomUUID().toString()) {
        id = request
        val args = fields + ("request_id" to id)
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        DECISIONS.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), QUESTION)
        val header = DECISIONS.header(method, id, SignedDecision.body(args), "a@example.com", 0, null)!!
        DECISIONS.answered(id, Reply.NoConnection("x", sent = left))
        assertTrue(box().keepDecision(method, args, id, header))
    }

    @Before
    fun open() {
        SettingsInUse.windows = TestWindows.ALL
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        box().forget()
    }

    @After
    fun close() {
        box().forget()
        OutboxStoreTest.newStore()
        Session.lock()
    }

    @Test
    fun withinTheMinutes_itIsSentAgainOnce_andTheRunAfterThemIsAskedFor() {
        signed(left = true)
        assertEquals("2 minutes, not the kind's 24 hours", 2 * MINUTE, box().waiting.single().limitMs)
        assertEquals("a run right after the minutes", listOf(2 * MINUTE + 1_000), asked)
        later(MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals("asked first, then sent", listOf(Requests.STATUS, AdminLists.BLOCK), server.calls)
        assertEquals(Told(id, MADE, ok = true, AdminLists.BLOCK), box().told.single())
        assertTrue(box().waiting.isEmpty())
    }

    @Test
    fun afterTheMinutes_neverSentAgain_aChangeThatNeverLeftThePhoneWasNotMade_alsoWithoutAConnection() {
        signed(left = false)
        later(2 * MINUTE)
        val server = Server(Reply.NoConnection("no signal"))
        flush(server)
        assertEquals("nothing sent, nothing to ask", emptyList<String>(), server.calls)
        assertEquals(Told(id, NOT_MADE, ok = false, AdminLists.BLOCK), box().told.single())
        assertTrue(box().waiting.isEmpty())
        assertNull("done again under the same ID it is signed again", DECISIONS.made(id))
    }

    @Test
    fun afterTheMinutes_madeButItsAnswerWasLost_saysTheCompanySystemHasIt() {
        signed(left = true)
        later(2 * MINUTE)
        val server = Server(status("done", """{"code": "done", "user": "$USER"}"""))
        flush(server)
        assertEquals("only asked", listOf(Requests.STATUS), server.calls)
        assertEquals(MADE, box().told.single().sentence)
    }

    /** N2: the first answer says that a part failed or was left out; an answer without it never says "done". */
    @Test
    fun afterTheMinutes_partlyDone_isSaidSo() {
        val sheet = com.example.erp.core.SheetReview.METHOD
        val names = mapOf("names" to """[{"name": "A"}, {"name": "B"}]""")
        val rows = """[{"name": "A", "ok": true, "code": "done", "state": "Approved"}, {"name": "B", "ok": false, "code": "review_one_by_one"}]"""
        val words = "Sent. 1 worker was not changed. Read the sheet again."
        for ((method, first, said) in listOf(
            Triple(AdminLists.BLOCK, """{"code": "partly"}""", "Only a part of this was done: $NAMED. Do it again: blocking twice does no harm."),
            // A whole sheet by its results per entry (P319, P315, core SheetReview S16).
            Triple(sheet, rows, words),
            Triple(AdminLists.BLOCK, null, "The company system has your change: $NAMED. If you are not sure that it worked, do it again: blocking twice does no harm."),
        )) {
            signed(left = true, method = method, fields = if (method == sheet) names else BLOCKED)
            later(2 * MINUTE)
            flush(Server(status("done", first, method.substringAfterLast('.'))))
            assertEquals(said, box().told.single().sentence)
            box().dismiss(id)
        }
        // The second send's own answer, within the minutes.
        signed(left = false, method = sheet, fields = names)
        flush(Server(status("not_received"), change = Reply.Answer(200, fields = mapOf("results" to rows))))
        assertEquals(words, box().told.single().sentence)
    }

    /** B1 (security review): a send from the change's own page is noted by [OutboxStore.leaving]; also while a run is already asking. */
    @Test
    fun aSendFromAScreen_isNeverCalledNotMade() {
        signed(left = false)
        assertTrue(box().leaving(id))
        assertFalse("noted in the safe before it goes", newProcess().waiting.single().unsent)
        later(2 * MINUTE)
        flush(Server(Reply.NoConnection("no signal")))
        assertTrue("nothing is known without a connection", box().told.isEmpty())
        flush(Server(status("not_received")))
        assertEquals(UNKNOWN, box().told.single().sentence)
        box().dismiss(id)

        signed(left = false)
        flush(Server(status("not_received"), asked = { assertTrue(box().leaving(id)); later(2 * MINUTE) }))
        assertEquals("sent while the outbox was asking", UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun aSendThatCannotBeNoted_isRefused() {
        signed(left = false)
        Session.lock()
        assertFalse(box().leaving(id))
        Session.open(ByteArray(32) { 7 })
        assertTrue(box().waiting.single().unsent)
        assertTrue("nothing kept under this ID: nothing to note", box().leaving("another-request-id"))
        assertTrue(box().waiting.single().unsent)
    }

    /** N5: 20, then 15, then 20 again is three requests, not the first one's answer twice. */
    @Test
    fun onceTold_theSameChangeAgainIsANewRequest() {
        for ((of, clear) in listOf(AdminListIds::of to AdminListIds::clear, NumberCheckIds::of to NumberCheckIds::clear, InboxIds::of to InboxIds::clear)) {
            clear()
            val first = of("a value of 20")
            val other = of("a value of 15")
            signed(left = true, request = first)
            assertEquals("while it waits: the same request", first, of("a value of 20"))
            flush(Server(status("done")))
            org.junit.Assert.assertNotEquals("told: a new one", first, of("a value of 20"))
            assertEquals(other, of("a value of 15"))
            box().dismiss(id)
            clear()
        }
    }

    /** N6: a question that is never answered readably ends once the server has forgotten the ID anyway. */
    @Test
    fun neverAReadableAnswer_endsAfterTheKeepDays() {
        signed(left = true)
        later(89 * com.example.erp.core.Outbox.ONE_DAY_MS)
        flush(Server(Reply.Answer(503)))
        assertEquals(1, box().waiting.size)
        later(com.example.erp.core.Outbox.ONE_DAY_MS)
        flush(Server(Reply.Answer(503)))
        assertEquals(UNKNOWN, box().told.single().sentence)
        assertTrue(box().waiting.isEmpty())
    }

    @Test
    fun afterTheMinutes_notArrivedButItMayHaveLeft_couldNotBeChecked_andNotMadeOnlyOnceNothingCanStillRun() {
        signed(left = true)
        later(2 * MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals("never sent again", 0, server.sent)
        assertEquals(UNKNOWN, box().told.single().sentence)

        box().dismiss(id)
        signed(left = true)
        later(17 * MINUTE)
        flush(server)
        assertEquals("the server's longest run is over", NOT_MADE, box().told.single().sentence)
        assertEquals(0, server.sent)
    }

    /** The server takes a second site of the same name, so a new one is not "open it and look" while the first send may still run. */
    @Test
    fun aNewSite_waitsUntilNothingCanStillRun_andIsAskedAgainByItself() {
        val site = com.example.erp.core.SiteForm(siteName = "Site B")
        fun save(form: com.example.erp.core.SiteForm) = signed(left = true, method = AdminPhone.SAVE_SITE, fields = mapOf("payload" to AdminPhone.payload(form), "reason" to "x"))
        save(site)
        val server = Server(status("not_received"))
        for (minutes in listOf(2L, 14L)) {
            later(minutes * MINUTE)
            asked.clear()
            flush(server)
            assertTrue(box().told.isEmpty())
            assertEquals(id, box().waiting.single().id)
            assertTrue("asked again by itself", asked.isNotEmpty())
        }
        later(MINUTE)
        flush(server)
        assertEquals("the server's longest run is over", NOT_MADE, box().told.single().sentence)
        assertEquals("never sent again", 0, server.sent)
        box().dismiss(id)

        save(site.copy(name = "abc123", modified = "m"))
        later(2 * MINUTE)
        flush(server)
        assertEquals("a second save of a site that exists is refused", "It could not be checked whether this was done: $NAMED. Open it and look. If it is not done, do it again.", box().told.single().sentence)
    }

    /** The outbox finished the change while its page still tried after a "busy", and that last try got no answer: kept again with its name. */
    @Test
    fun keptOnceMore_itStillHasItsName() {
        signed(left = true)
        val first = box().waiting.single()
        flush(Server(status("done", """{"code": "done"}""")))
        assertTrue(box().waiting.isEmpty())
        assertNull("the old signature is used up", DECISIONS.made(id))
        assertTrue(box().keepDecision(first.method, first.args, id, "a.b"))
        val again = box().waiting.single()
        assertEquals(first.about, again.about)
        assertEquals("$NAMED. No answer yet.", com.example.erp.core.SignedDecision.lateLine(again))
        assertFalse("it may have left", again.unsent)
        DECISIONS.forget()
        assertNull("the lock and the sign-out forget it", DECISIONS.what(id))
    }

    @Test
    fun afterTheMinutes_withoutAnAnswerToTheQuestion_itWaitsAndSaysSo_andPromisesNothing() {
        signed(left = true)
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(box()) } }
        compose.onNodeWithText("$NAMED. No answer yet.").assertIsDisplayed()
        compose.runOnIdle { later(2 * MINUTE) }
        for (reply in listOf(Reply.NoConnection("no signal"), Reply.Answer(503), status("in_progress"))) {
            val server = Server(reply)
            flush(server)
            assertEquals("$reply", 0, server.sent)
            assertTrue("$reply", box().told.isEmpty())
            assertEquals(id, box().waiting.single().id)
        }
        compose.onNodeWithText("$NAMED. No answer yet.").assertIsDisplayed()
        compose.onNodeWithText("Saved on this phone", substring = true).assertDoesNotExist()
    }

    /** A server that is busy at the one run after the minutes is asked again by itself, more and more rarely. */
    @Test
    fun afterTheMinutes_aBusyServerIsAskedAgainByItself() {
        for (reply in listOf(Reply.Answer(503), Reply.NoConnection("no answer"), status("in_progress"))) {
            signed(left = true)
            later(2 * MINUTE + 1_000)
            for ((more, wait) in listOf(0L to 5_000L, MINUTE to 61_000L, 60 * MINUTE to 300_000L)) {
                later(more)
                asked.clear()
                flush(Server(reply))
                assertTrue("$reply $wait: $asked", asked.single() in wait * 7 / 10..wait * 13 / 10)
            }
            later(MINUTE, boot = clock.boot + 1)
            asked.clear()
            flush(Server(reply))
            assertTrue("after a restart: $asked", asked.single() >= 200_000)
            box().forget()
        }
    }

    /** S6, S10: a wait the busy server names (Retry-After) holds the question too; when it is over the app asks again by itself. */
    @Test
    fun afterTheMinutes_theWaitTheServerNamesIsKept() {
        val holds = SlowDown { clock.sinceBootMs }
        box().slowDown = holds
        signed(left = true)
        later(2 * MINUTE)
        val busy = Server(Reply.Answer(503), asked = { holds.note(Requests.STATUS, 503, "600", clock.wallMs) })
        flush(busy)
        assertEquals(listOf(Requests.STATUS), busy.calls)
        for ((more, left) in listOf(5_000L to 595_000L, 5 * MINUTE to 295_000L)) {
            later(more)
            asked.clear()
            flush(busy)
            assertEquals("not asked while the wait lasts", 1, busy.calls.size)
            assertEquals("the next run comes when it is over", listOf(left), asked)
            assertEquals(id, box().waiting.single().id)
        }
        later(295_000L)
        flush(Server(status("done", """{"code": "done"}""")))
        assertEquals(MADE, box().told.single().sentence)
    }

    /** S4: passes run only while it can still go through; one whose answer never settles keeps no screen's passes slow. */
    @Test
    fun afterTheMinutes_itStartsNoMorePasses() {
        Recover.reset()
        Recover.known(true)
        try {
            var runs = 0
            signed(left = true)
            compose.setContent { ResendLost(box()) { runs++ } }
            compose.waitForIdle()
            passNow()
            compose.waitForIdle()
            assertEquals("within the minutes", 1, runs)
            compose.runOnIdle { later(2 * MINUTE) }
            flush(Server(Reply.NoConnection("no signal")))
            compose.waitForIdle()
            passNow()
            compose.waitForIdle()
            assertEquals(id, box().waiting.single().id)
            assertEquals("its time is over", 1, runs)
        } finally {
            Recover.reset()
            Recover.clock = android.os.SystemClock::elapsedRealtime
        }
    }

    /** M1: one told line and two that wait, at the largest text on a small phone: half the page stays free, and all can be reached. */
    @Test
    @Config(fontScale = 2.0f, qualifiers = "w360dp-h640dp")
    fun atDoubleFontSize_theLinesLeaveHalfThePage_andEachCanBeReached() {
        signed(left = false)
        later(2 * MINUTE)
        flush(Server(Reply.NoConnection("no signal")))
        signed(left = true)
        signed(left = true, method = AdminLists.LIFT, fields = mapOf("name" to "FFP-1", "reason" to "found again"))
        assertEquals(1 to 2, box().told.size to box().waiting.size)
        var opened = 0
        compose.setContent { ErpTheme(Palettes.LIGHT) { OutboxLines(box(), Modifier.testTag("lines"), opens = { { opened++ } }) } }
        assertTrue(compose.onNodeWithTag("lines").getUnclippedBoundsInRoot().height <= 320.dp)
        compose.onNodeWithText(NOT_MADE).performScrollTo().assertIsDisplayed()
        for (at in 0..1) compose.onAllNodesWithText("$NAMED. No answer yet.")[at].performScrollTo().assertIsDisplayed()
        compose.onNodeWithText("Open").performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(1 to 0, opened to box().told.size)
    }

    @Test
    fun aNewProcessAndARestart_neitherSendItAgainNorForgetIt() {
        signed(left = false)
        newProcess()
        later(2 * MINUTE)
        flush(Server(status("not_received")))
        assertEquals("the new process still knows that it never left", NOT_MADE, box().told.single().sentence)
        assertEquals("told once, kept until read", NOT_MADE, newProcess().told.single().sentence)

        box().dismiss(id)
        signed(left = true)
        newProcess()
        // Restarted at once: the time since boot says nothing any more, so it counts as over.
        later(5_000, boot = 4)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals(0, server.sent)
        assertEquals(UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun aStopInTheMiddleOfTheSecondSend_isNeverCalledNotMade() {
        signed(left = false)
        later(MINUTE)
        // The second send leaves, and its answer is lost: from then on it may have been made.
        flush(Server(status("not_received"), change = Reply.NoConnection("timeout", sent = true)))
        assertFalse(box().waiting.single().unsent)
        newProcess()
        later(MINUTE)
        flush(Server(status("not_received")))
        assertEquals(UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun refusedAsTooLateOnTheSecondSend_certainOnlyWhenItNeverLeftBefore() {
        for (code in listOf("decision_too_old", "signature_expired")) for ((left, words) in listOf(false to NOT_MADE, true to UNKNOWN)) {
                signed(left)
            later(MINUTE)
            flush(Server(status("not_received"), change = Reply.Answer(417, fields = mapOf("code" to code))))
            assertEquals("$code $left", words, box().told.single().sentence)
            box().dismiss(id)
        }
    }

    @Test
    fun thePhonesWallClockMovedNeitherEndsNorLengthensTheMinutes() {
        signed(left = true)
        clock = clock.copy(wallMs = T0 + 24 * 60 * MINUTE)
        val first = Server(status("not_received"), change = Reply.Answer(503))
        flush(first)
        assertTrue("still in its minutes: sent again", first.sent > 0)
        assertTrue(box().told.isEmpty())
        clock = ClockMark(T0 - 24 * 60 * MINUTE, 50_000 + 2 * MINUTE, 3)
        val second = Server(status("not_received"))
        flush(second)
        assertEquals("over: never sent", 0, second.sent)
        assertEquals(UNKNOWN, box().told.single().sentence)
    }

    @Test
    fun theMinutesRunFromTheFingerprint_notFromTheLostAnswer() {
        var since = 1_000L
        val made = Decisions(since = { since })
        val pair = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        made.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), QUESTION)
        made.header(AdminLists.BLOCK, id, "{}", "a@example.com", 0, null)
        since += 45_000
        assertEquals(45_000L, made.ageMs(id))
        assertEquals(QUESTION, made.what(id))
        assertTrue(made.neverLeft(id))
        made.answered(id, Reply.Unsafe("cert"))
        made.answered(id, Reply.NoConnection("no signal"))
        assertTrue(made.neverLeft(id))
        made.answered(id, Reply.Answer(503))
        assertFalse("an answer came: it had left", made.neverLeft(id))
        // Told and done again under the same ID without a connection: the first send still counts.
        made.done(id)
        assertNull(made.made(id))
        assertEquals("the first fingerprint's time stays", 45_000L, made.ageMs(id))
        made.arm(AppKey.Armed(java.security.Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private) }), QUESTION)
        made.header(AdminLists.BLOCK, id, "{}", "a@example.com", 0, null)
        assertFalse(made.neverLeft(id))
    }

    @Test
    fun aDecisionThatMayArriveLate_isKeptAsBefore() {
        signed(left = true, method = OtherApprovals.DECIDE, fields = mapOf("doctype" to "Purchase Order", "name" to "PO-1"))
        val item = box().waiting.single()
        assertEquals(SignedDecision.RESEND_MS, item.limitMs)
        assertNull("its words are not kept", item.about)
        later(60 * MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals(1, server.sent)
        assertEquals(SignedDecision.SENT, box().told.single().sentence)
        assertNull(box().told.single().method)
    }

    @Test
    fun theOpenButtonOpensThePersonOrTheSetting_andTheLineGoes() {
        signed(left = false, method = AdminPhone.USER_ENABLE)
        later(2 * MINUTE)
        flush(Server(Reply.NoConnection("no signal")))
        val opened = mutableListOf<Pair<Tool?, String?>>()
        compose.setContent {
            ErpTheme(Palettes.LIGHT) { OutboxLines(box(), opens = { told -> changeTool(told.method, Tool.entries)?.let { tool -> { opened += tool to told.about } } }) }
        }
        compose.onNodeWithText(NOT_MADE).assertIsDisplayed()
        compose.onNodeWithText("Open").performClick()
        compose.waitForIdle()
        assertEquals(listOf<Pair<Tool?, String?>>(Tool.PEOPLE to USER), opened)
        compose.onNodeWithText(NOT_MADE).assertDoesNotExist()
        assertTrue(box().told.isEmpty())
        for (method in SignedDecision.NO_LATE - com.example.erp.core.SheetReview.METHOD - AdminLists.BLOCK) assertTrue(method, changeTool(method, Tool.entries) != null)
        assertNull("a blocked worker may be in no list: only OK", changeTool(AdminLists.BLOCK, Tool.entries))
        assertNull(changeTool(AdminPhone.SETTING_SET, listOf(Tool.PHONES)))
    }

    @Test
    fun theNameIsOnlyInsideTheOpenApp_neverInTheTraceTheDiskOrTheOutboxesOwnWords() {
        signed(left = false)
        val tracer = Tracer()
        val server = Server(status("not_received"), change = Reply.Answer(503))
        box().flush(server, server, tracer, now = { clock.wallMs }, pause = {})
        assertFalse(tracer.find(id).toString(), tracer.find(id).toString().contains("Worker One"))
        val item = box().waiting.single()
        assertEquals("what the trace and the logs call it", SignedDecision.WHAT, item.what)
        val raw = app.getSharedPreferences(Safe.FILE, Context.MODE_PRIVATE).getString(OutboxStore.NAME, null)!!
        assertFalse("sealed", raw.contains("Worker One"))
        Session.lock()
        assertTrue("locked: nothing shown", box().waiting.isEmpty() && box().told.isEmpty())
        Session.open(ByteArray(32) { 7 })
        // The sign-out question, inside the open app, names it.
        assertEquals("Not sent yet, and erased by signing out: $NAMED.", unsentWords(box().waiting, list = true))
        assertEquals("1 saved on this phone not sent yet. Signing out erases them.", unsentWords(box().waiting, list = false))
        assertFalse(Outbox.line(1).contains("Worker One"))
    }

    @Test
    fun afterASignOut_nothingOfItIsLeft() {
        signed(left = true)
        assertEquals(1, box().forget())
        later(2 * MINUTE)
        val server = Server(status("not_received"))
        flush(server)
        assertEquals(emptyList<String>(), server.calls)
        assertTrue(box().told.isEmpty())
    }
}

/** The outbox holds a change by [method] with [args] while [test] runs; its argument ends it, as an answer would. */
internal fun whileHeld(method: String, args: Map<String, String?>, test: (end: () -> Unit) -> Unit) {
    OutboxStoreTest.newStore()
    Session.open(ByteArray(32) { 7 })
    val box = OutboxStore.of(RuntimeEnvironment.getApplication()).also { it.user = { "a@example.com" } }
    val id = "req-held-0000000001"
    try {
        assertTrue(box.keepDecision(method, args, id, "a.b", unsent = true))
        test { box.remove(id) }
    } finally {
        box.forget()
        OutboxStoreTest.newStore()
        Session.lock()
    }
}

/**
 * A page's own send of a change by [method] is under way ([start] begins it; its answer waits for [gate]), and the outbox
 * keeps the same change and finishes it meanwhile, as after a "busy". [idle] lets the page follow. Then the answer comes.
 */
internal fun finishedWhileSending(method: String, args: Map<String, String?>, gate: java.util.concurrent.CountDownLatch, idle: () -> Unit, start: () -> Unit) = try {
    whileHeld(AdminLists.LIFT, mapOf("name" to "another phone")) { _ ->
        start()
        val box = OutboxStore.of(RuntimeEnvironment.getApplication())
        assertTrue(box.keepDecision(method, args, "req-meanwhile-00001", "a.b"))
        idle()
        box.remove("req-meanwhile-00001")
        idle()
    }
} finally {
    gate.countDown()
}
