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
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasSetTextAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.isRoot
import androidx.compose.ui.test.isSelectable
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performTextInput
import androidx.compose.ui.unit.dp
import com.example.erp.core.Access
import com.example.erp.core.AdminLists
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.Reply
import com.example.erp.core.Tracer
import com.example.erp.core.Transport
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * Admin: Phones and Number-check receivers (AD5, AD6) against a pretend server: every look, a step signed with the
 * fingerprint and sent once under one request ID, Try again with the same fields and ID, refusals by their code, the
 * list kept "as of" a time without signal, only the number's last four digits, the test message opening the
 * messaging app, and the Admin rows in More for the admin only (R17).
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class AdminListsScreensTest {
    private companion object {
        const val WAIT_MS = 30_000L
    }

    @get:Rule
    val compose = createComposeRule()

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val sent = CopyOnWriteArrayList<Sent>()
    private val answers = ConcurrentLinkedQueue<Reply>()
    private val signed = CopyOnWriteArrayList<String>()
    private val reads = AtomicInteger()
    private val sms = CopyOnWriteArrayList<Pair<String, String>>()

    @Volatile
    private var gate: CountDownLatch? = null

    @Volatile
    private var phones: Reply = Reply.Answer(
        200,
        fields = mapOf(
            "items" to """[{"name": "FFP-1", "user": "sup@example.com", "full_name": "Supervisor One", "state": "Active", "face_granted": true, "attested_at": "2026-12-01 09:00:00",
                "last_contact": "2026-12-01 10:42:00", "revoked_at": null, "revoked_by": null, "revoked_reason": null, "revoked_kind": null, "lifted": false, "lifted_by": null, "lifted_at": null, "lift_reason": null},
                {"name": "FFP-2", "user": "eng@example.com", "full_name": "Engineer Two", "state": "Revoked", "face_granted": false, "attested_at": "2026-11-20 09:00:00",
                "last_contact": "2026-11-30 08:00:00", "revoked_at": "2026-11-30 09:00:00", "revoked_by": "admin@example.com", "revoked_by_name": "Asha", "revoked_by_role_word": "Admin", "user_role_word": "Engineer", "revoked_reason": "Phone lost on site", "revoked_kind": "manual", "lifted": false, "lifted_by": null, "lifted_at": null, "lift_reason": null}]""",
            "count" to "2",
        ),
    )

    @Volatile
    private var receivers: Reply = Reply.Answer(
        200,
        fields = mapOf(
            "items" to """[{"name": "NCR-1", "user": "rec@example.com", "full_name": "Receiver One", "number": "xxxxxxxx4321", "enabled": true, "silent": false, "state": "Confirmed",
                "battery_pct": 45, "charging": true, "last_heard": "2026-12-01 10:40:00", "last_used_at": null},
                {"name": "NCR-2", "user": "rec2@example.com", "full_name": "Receiver Two", "number": "xxxxxxxx7777", "enabled": true, "silent": true, "state": "Waiting for its test message",
                "battery_pct": null, "charging": null, "last_heard": null, "last_used_at": null},
                {"name": "NCR-3", "user": "rec3@example.com", "full_name": "Receiver Three", "number": "xxxxxxxx5555", "enabled": false, "silent": false, "state": "Confirmed",
                "battery_pct": null, "charging": null, "last_heard": null, "last_used_at": null}]""",
            "count" to "3", "limit" to "5", "silent_after_s" to "1800",
        ),
    )

    @Volatile
    private var test: Reply = Reply.Answer(200, fields = mapOf("to" to "+919000007777", "text" to "VERIFY AB12CD34"))

    /** b80: set, the list's read waits until the test lets it go. */
    @Volatile
    private var hang: java.util.concurrent.CountDownLatch? = null
    private val reader = Transport { method, args, _ ->
        reads.incrementAndGet()
        when (method) {
            AdminLists.PHONES -> phones.also { hang?.await(20, java.util.concurrent.TimeUnit.SECONDS) }
            AdminLists.RECEIVERS -> receivers
            AdminLists.RECEIVER_TEST -> test.also { sent += Sent(method, args, "") }
            else -> Reply.Answer(404)
        }
    }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        gate?.await(20, TimeUnit.SECONDS)
        answers.poll() ?: Reply.Answer(200, fields = mapOf("phone" to args["name"], "state" to "Revoked"))
    }
    @Volatile
    private var me: String? = "admin@example.com"

    @Volatile
    private var fingerprint = true

    private val server = ServerAdminLists(reader, writer, Tracer(), openSms = { to, text -> sms += to to text; true }, user = { me })

    @Before
    fun forget() = AdminListIds.clear()

    @After
    fun letGo() {
        gate?.countDown()
    }

    private fun showPhones(palette: Palette = Palettes.LIGHT) = compose.setContent {
        ErpTheme(palette) { PhonesScreen(server, { what, done -> signed += what; done(fingerprint, if (fingerprint) null else "Not recognised.") }, onLeave = {}) }
    }

    /** [hears] true: the page of a version that hears the messages, whose steps are kept for it. */
    private fun showReceivers(palette: Palette = Palettes.LIGHT, hears: Boolean = true) = compose.setContent {
        ErpTheme(palette) { ReceiversScreen(server, { what, done -> signed += what; done(fingerprint, if (fingerprint) null else "Not recognised.") }, onLeave = {}, hears = hears) }
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun reach(node: SemanticsNodeInteraction) = node.also { runCatching { it.performScrollTo() } }
    private fun tap(label: String) {
        waitFor(label)
        reach(compose.onNode(hasText(label, substring = true) and hasClickAction())).performClick()
        compose.waitForIdle()
    }
    private fun shown(text: String) {
        waitFor(text)
        reach(compose.onAllNodesWithText(text, substring = true)[0]).assertIsDisplayed()
    }
    private fun absent(text: String) = assertEquals(text, 0, compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().size)
    private fun reason(text: String) = compose.onNode(hasSetTextAction()).performTextInput(text)

    /** Everything that can be tapped is at least 48 dp tall, and no text reaches past the window's side. */
    private fun checkLayout(where: String) {
        val roots = compose.onAllNodes(isRoot()).fetchSemanticsNodes()
        val min = with(roots.first().layoutInfo.density) { 48.dp.toPx() }
        val tappable = SemanticsMatcher("can be tapped") { it.config.getOrNull(SemanticsActions.OnClick) != null }
        for (node in compose.onAllNodes(tappable).fetchSemanticsNodes()) {
            assertTrue("$where: a tap target is only ${node.size.height} px tall (needs $min)", node.size.height >= min - 1)
        }
        val width = roots.maxOf { it.size.width }
        val text = SemanticsMatcher("has text") { it.config.getOrNull(SemanticsProperties.Text) != null }
        for (node in compose.onAllNodes(text).fetchSemanticsNodes()) {
            val words = node.config[SemanticsProperties.Text].joinToString()
            assertTrue("$where: \"$words\" runs off the side", node.boundsInRoot.left >= -1 && node.boundsInRoot.right <= width + 1)
        }
    }

    private fun walkPhones(palette: Palette) {
        showPhones(palette)
        shown("Supervisor One")
        shown("Face part on")
        shown("Face part removed")
        shown("Last contact: 01-Dec")
        absent("@example.com")
        checkLayout("${palette.name} / phones")
        // S4 (NM-1): the person and who removed it with their role words; Supervisor One's row has none: the name alone.
        shown("Engineer Two (Engineer)")
        tap("Engineer Two")
        shown("Removed: 30-Nov")
        shown("by Asha (Admin)")
        shown("Removed by HR or the admin. Reason: Phone lost on site.")
        shown("Lift the removal with your fingerprint")
        absent("Remove the face part")
        checkLayout("${palette.name} / a removed phone")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitForIdle()
        tap("Supervisor One")
        shown(AdminLists.REMOVE_WARNING)
        shown("Remove the face part with your fingerprint")
        absent("Lift the removal")
        checkLayout("${palette.name} / a phone in use")
    }

    private fun walkReceivers(palette: Palette) {
        showReceivers(palette)
        shown("1 of 5 receiver phone is in use.")
        shown("Receiver One")
        shown("Number ending 4321")
        shown("Battery 45 %, charging")
        shown("In use")
        shown("Testing: send the test message")
        shown("Send the test message to Receiver Two")
        absent("Send the test message to Receiver One")
        shown("Silent: no check-in for over 30 minutes.")
        shown("Switch off Receiver One")
        shown("Switch on Receiver Three again")
        absent("Switch off Receiver Three")
        absent("90000")
        absent("@example.com")
        checkLayout("${palette.name} / receivers")
        tap("Add a receiver phone")
        shown("Number of the SIM in their phone")
        checkLayout("${palette.name} / add a receiver")
    }

    @Test fun phonesLight() = walkPhones(Palettes.LIGHT)

    @Test fun phonesDark() = walkPhones(Palettes.DARK)

    @Test fun phonesOutdoor() = walkPhones(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun phonesAtDoubleFontSize() = walkPhones(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun phonesOnATablet() = walkPhones(Palettes.LIGHT)

    @Test fun receiversLight() = walkReceivers(Palettes.LIGHT)

    @Test fun receiversDark() = walkReceivers(Palettes.DARK)

    @Test fun receiversOutdoor() = walkReceivers(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun receiversAtDoubleFontSize() = walkReceivers(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun receiversOnATablet() = walkReceivers(Palettes.LIGHT)

    @Test
    fun removeIsSignedAndSentOnce_withItsReasonAndRequestId() {
        showPhones()
        tap("Supervisor One")
        reason("Phone lost on site")
        tap("Remove the face part with your fingerprint")
        shown("Removed. The phone deletes the workers' faces at its next contact.")
        val one = sent.single()
        assertEquals(AdminLists.REMOVE, one.method)
        assertEquals(mapOf("name" to "FFP-1", "reason" to "Phone lost on site", "request_id" to one.id), one.args)
        assertEquals("Remove the face part: Supervisor One. Reason: Phone lost on site", signed.single())
    }

    @Test
    fun aShortReasonIsNotSent() {
        showPhones()
        tap("Engineer Two")
        reason("Found")
        shown("Give a reason of at least ten characters.")
        tap("Lift the removal with your fingerprint")
        assertEquals(0, sent.size)
        assertEquals(0, signed.size)
    }

    @Test
    fun aLostAnswerOffersTryAgain_withTheSameFieldsAndId() {
        answers += Reply.NoConnection("timeout", sent = true)
        showPhones()
        tap("Engineer Two")
        reason("Found it in the site office")
        tap("Lift the removal with your fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        shown("Reason: Found it in the site office")
        assertEquals(0, compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().size)
        tap("Try again")
        shown("Lifted. The person can register this phone again.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
        assertEquals(AdminLists.LIFT, sent[0].method)
    }

    @Test
    fun aRepeatSaysItWasDoneOnce() {
        answers += Reply.Answer(200, fields = mapOf("phone" to "FFP-1", "state" to "Revoked", "repeated" to "true"))
        showPhones()
        tap("Supervisor One")
        reason("Phone lost on site")
        tap("Remove the face part with your fingerprint")
        shown("Saved. The company system already had this request, so it was done only once.")
    }

    @Test
    fun refusalsByTheirCode_aLiftNotPossibleReadsTheListAgain() {
        answers += Reply.Answer(417, fields = mapOf("code" to "no_check_in"))
        answers += Reply.Answer(417, fields = mapOf("code" to "refused"))
        showPhones()
        tap("Engineer Two")
        reason("Found it in the site office")
        tap("Lift the removal with your fingerprint")
        shown("Check in for today first, then do this.")
        // The ID of a refused step is not kept: the next try is a new request.
        tap("Lift the removal with your fingerprint")
        shown("This phone's face part is not removed now. Read the list again.")
        assertTrue(sent[0].id != sent[1].id)
        val before = reads.get()
        tap("Read the list again")
        compose.waitUntil(WAIT_MS) { reads.get() > before }
        shown("Supervisor One")
    }

    @Test
    fun withoutSignal_theListReadBeforeIsShownAsOfItsTime_andOpensNothing() {
        answers += Reply.Answer(417, fields = mapOf("code" to "refused"))
        showPhones()
        tap("Engineer Two")
        reason("Found it in the site office")
        tap("Lift the removal with your fingerprint")
        shown("Read the list again")
        phones = Reply.NoConnection("offline")
        tap("Read the list again")
        shown(", no connection.")
        shown("Supervisor One")
        // Kept from before: shown, but no phone opens until the list is read again.
        assertEquals(0, compose.onAllNodes(hasText("Supervisor One") and hasClickAction()).fetchSemanticsNodes().size)
    }

    /** The list was read; then a reading gets [answer], and the one after it finds no signal. */
    private fun answeredThenWithoutSignal(answer: Reply) {
        answers += Reply.Answer(417, fields = mapOf("code" to "refused"))
        showPhones()
        tap("Engineer Two")
        reason("Found it in the site office")
        tap("Lift the removal with your fingerprint")
        shown("Read the list again")
        phones = answer
        tap("Read the list again")
        waitFor("Try again")
        absent("Supervisor One")
        phones = Reply.NoConnection("offline")
        tap("Try again")
    }

    /** The shared rememberListed: after "not allowed" the list read before is not shown again. */
    @Test
    fun afterARefusal_theListReadBeforeNeverComesBack() {
        answeredThenWithoutSignal(Reply.Answer(403, fields = mapOf("code" to "not_allowed")))
        shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
        for (text in listOf("As of ", "Supervisor One", "Engineer Two")) absent(text)
    }

    /** A failure of the company system is no refusal: the list read before still helps, to look at. */
    @Test
    fun afterAFailure_theListReadBeforeIsStillShownWithoutSignal() {
        answeredThenWithoutSignal(Reply.Answer(500))
        shown("As of ")
        shown("Supervisor One")
    }

    private val blockDone = Reply.Answer(
        200,
        fields = mapOf("code" to "done", "user" to "sup@example.com", "steps" to """{"face_phones": {"outcome": "done", "phones": ["FFP-1"]}, "phone_key": {"outcome": "done"}, "sessions": {"outcome": "done", "ended_here": true}}"""),
    )

    @Test
    fun blockThisPersonNow_isSignedAndSentOnce_andEachStepIsSaid() {
        answers += blockDone
        showPhones()
        tap("Supervisor One")
        tap("Block this person now")
        shown(AdminLists.BLOCK_WARNING)
        checkLayout("block")
        reason("Left the company today")
        tap("Block Supervisor One now with your fingerprint")
        shown("Blocked. Each step is listed below.")
        shown("Their phone key is stopped.")
        shown("They are signed out everywhere.")
        val one = sent.single()
        assertEquals(AdminLists.BLOCK, one.method)
        assertEquals(mapOf("user" to "sup@example.com", "reason" to "Left the company today", "request_id" to one.id), one.args)
        assertEquals("Block this person now: Supervisor One. Reason: Left the company today", signed.single())
        absent("@example.com")
    }

    @Test
    fun aPartlyDoneBlockSaysWhatFailed() {
        answers += Reply.Answer(200, fields = mapOf("code" to "partly", "user" to "sup@example.com", "steps" to """{"face_phones": {"outcome": "nothing_to_do", "phones": []}, "phone_key": {"outcome": "failed", "code": "signin_service_error"}, "sessions": {"outcome": "done", "ended_here": true}}"""))
        showPhones()
        tap("Supervisor One")
        tap("Block this person now")
        reason("Left the company today")
        tap("Block Supervisor One now with your fingerprint")
        shown("Partly done. See what failed below.")
        shown("None of their phones had the face part.")
        shown("Their phone key could not be stopped")
    }

    @Test
    fun theLastAdminIsNotBlocked_andAShortReasonIsNotSent() {
        answers += Reply.Answer(417, fields = mapOf("code" to "last_admin"))
        showPhones()
        tap("Supervisor One")
        tap("Block this person now")
        reason("abcd")
        shown(com.example.erp.core.Presence.REASON_SHORT)
        tap("Block Supervisor One now with your fingerprint")
        assertEquals(0, sent.size)
        reason(" more")
        tap("Block Supervisor One now with your fingerprint")
        shown("They are the last admin with the app. Add another admin first.")
        tap("Do not block")
        shown("Remove the face part with your fingerprint")
    }

    private val blockPartly = Reply.Answer(
        200,
        fields = mapOf("code" to "partly", "user" to "sup@example.com", "steps" to """{"face_phones": {"outcome": "nothing_to_do", "phones": []}, "phone_key": {"outcome": "failed", "code": "signin_service_error"}, "sessions": {"outcome": "done", "ended_here": true}}"""),
    )

    private fun startBlock() {
        tap("Supervisor One")
        tap("Block this person now")
        reason("Left the company today")
        tap("Block Supervisor One now with your fingerprint")
    }

    /** Review B1: a repeated answer of a partly done block says it was partly done, never "Saved". */
    @Test
    fun aRepeatedPartlyDoneBlock_saysPartlyDoneFirst() {
        answers += Reply.Answer(200, fields = blockPartly.fields + ("repeated" to "true"))
        showPhones()
        startBlock()
        shown("Partly done. It was sent only once. See what failed below.")
        absent("Saved")
    }

    /** Review M1: a bare 404 (no code) is a phone no longer there: read the list again, no same button. */
    @Test
    fun aBare404_readsTheListAgain() {
        answers += Reply.Answer(404)
        showPhones()
        tap("Supervisor One")
        reason("Phone lost on site")
        tap("Remove the face part with your fingerprint")
        shown("This phone is no longer in the list. Read the list again.")
        shown("Read the list again")
        absent("Remove the face part with your fingerprint")
    }

    /** Review S1: one's own phone offers no block. */
    @Test
    fun ownPhone_offersNoBlock() {
        me = "sup@example.com"
        showPhones()
        tap("Supervisor One")
        shown("Remove the face part with your fingerprint")
        absent("Block this person now")
    }

    @Test
    fun aRefusedFingerprint_sendsNothing() {
        fingerprint = false
        showPhones()
        startBlock()
        shown("Not recognised.")
        assertEquals(0, sent.size)
    }

    @Test
    fun aBlockWithoutAnswer_triesAgainWithTheSameIdAndFields() {
        answers += Reply.NoConnection("timeout", sent = true)
        answers += blockDone
        showPhones()
        startBlock()
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        tap("Try again")
        shown("Blocked. Each step is listed below.")
        assertEquals(2, sent.size)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(sent[0].id, sent[1].id)
    }

    /** SD6: a block whose answer was lost says the same as on People: no promise that it is sent, no form, no Try again. */
    @Test
    fun aKeptBlock_saysNoAnswerYet_andOffersNoForm() {
        answers += Reply.NoConnection("lost", sent = true, kept = true)
        showPhones()
        startBlock()
        shown(com.example.erp.core.SignedDecision.noAnswer())
        shown("Back to the list")
        absent("by itself")
        absent("with your fingerprint")
        absent("Try again")
        assertEquals(1, sent.size)
    }

    /** SD13: the phone opened again while the outbox keeps the block of its person: said so, no form; another person's phone as before. */
    @Test
    fun aPhoneWhoseBlockTheOutboxKeeps_offersNoForm() {
        OutboxStoreTest.newStore()
        Session.open(ByteArray(32) { 7 })
        val box = OutboxStore.of(org.robolectric.RuntimeEnvironment.getApplication()).also { it.user = { "admin@example.com" } }
        try {
            assertTrue(box.keepDecision(AdminLists.BLOCK, mapOf("user" to "sup@example.com", "reason" to "Left the company today", "request_id" to "req-1"), "req-1", "eyJ1Ijoi.MEUCIQ"))
            showPhones()
            tap("Supervisor One")
            shown(com.example.erp.core.SignedDecision.noAnswer())
            absent("with your fingerprint")
            absent("Block this person now")
            // The outbox closed it while the page is open: the list is read again and nothing is held any more.
            box.forget()
            compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(com.example.erp.core.SignedDecision.noAnswer(), substring = true).fetchSemanticsNodes().isEmpty() }
            tap("Engineer Two")
            shown("Block this person now")
        } finally {
            box.forget()
            Session.lock()
        }
    }

    /** A presence refusal may come as 401 with its code: the code's sentence, not "signed out". */
    @Test
    fun presenceCodesOnA401_sayTheirSentence() {
        answers += Reply.Answer(401, fields = mapOf("code" to "key_suspended"))
        answers += Reply.Answer(401, fields = mapOf("code" to "away_today"))
        showPhones()
        startBlock()
        shown("Your sign-in key is suspended. HR will contact you.")
        tap("Block Supervisor One now with your fingerprint")
        shown("You are absent or on leave today, so you cannot do this.")
    }

    /** Main's certificate refusal: the lists and the steps say so, and no Try again repeats the same request. */
    @Test
    fun aConnectionRefusedAsNotSafe_saysSo_andOffersNoTryAgainOfTheSameRequest() {
        answers += Reply.Unsafe("SSLHandshakeException")
        showPhones()
        tap("Supervisor One")
        reason("Phone lost on site")
        tap("Remove the face part with your fingerprint")
        shown(com.example.erp.core.UNSAFE)
        absent("Try again")
        shown("Remove the face part with your fingerprint")
    }

    @Test
    fun aListRefusedAsNotSafe_saysTheClockSentence() {
        receivers = Reply.Unsafe("CertificateExpiredException", clock = true)
        showReceivers()
        shown(com.example.erp.core.CLOCK_WRONG)
    }

    @Test
    fun theTestMessageOpensTheMessagingApp_thenReadAgain() {
        showReceivers()
        tap("Send the test message to Receiver Two")
        shown("Your messaging app opens with the text ready.")
        assertEquals(listOf("+919000007777" to "VERIFY AB12CD34"), sms.toList())
        assertEquals(mapOf("receiver" to "NCR-2"), sent.single().args)
        val before = reads.get()
        tap("Read again")
        compose.waitUntil(WAIT_MS) { reads.get() > before }
    }

    /** This version hears no number checks: the page says so, promises nothing and offers only Switch off, which still works. */
    @Test
    fun whileTheAppCannotHear_onlySwitchOffIsOffered() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "receiver" to "NCR-1", "number" to "xxxxxxxx4321", "enabled" to "false", "state" to "confirmed"))
        showReceivers(hears = false)
        shown(RECEIVER_OFF)
        shown("Switch off Receiver Two")
        shown("Receiver Three")
        for (gone in listOf("Add a receiver phone", "Send the test message", "send the test message", "Switch on Receiver", "in use", "In use", "Silent", "Phones that receive")) absent(gone)
        checkLayout("receivers, cannot hear")
        tap("Switch off Receiver One")
        shown("Its number is no longer given to people.")
        absent("It stops receiving")
        absent("switch it on again")
        reason("No number checks now")
        tap("Switch off the receiver with your fingerprint")
        shown("Switched off.")
        assertEquals(AdminLists.RECEIVER_REMOVE, sent.single().method)
    }

    /** S6 (MD-2): a new receiver, signed with the fingerprint and sent once with its reason and request ID. */
    @Test
    fun addAReceiver_isSignedAndSentOnce() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "receiver" to "NCR-4", "number" to "xxxxxxxx2345", "enabled" to "true", "state" to "testing"))
        showReceivers()
        tap("Add a receiver phone")
        val fields = compose.onAllNodes(hasSetTextAction())
        reach(fields[0]).performTextInput("new@example.com")
        reach(fields[1]).performTextInput("+91 90000 12345")
        tap("Add the receiver with your fingerprint")
        shown(com.example.erp.core.Presence.REASON_SHORT)
        assertEquals(0, sent.size)
        reach(fields[2]).performTextInput("A second receiver for the site")
        tap("Add the receiver with your fingerprint")
        shown("Added. It waits for its test message: send it from the list. Number ending 2345.")
        val one = sent.single()
        assertEquals(AdminLists.RECEIVER_ADD, one.method)
        assertEquals(mapOf("user" to "new@example.com", "number" to "+91 90000 12345", "reason" to "A second receiver for the site", "request_id" to one.id), one.args)
        assertEquals("Add the receiver: new@example.com. Number ending 2345. Reason: A second receiver for the site", signed.single())
        absent("90000")
    }

    /** S6 (MD-2): switch off, with Try again under the same ID after a lost answer, and a refusal by its code. */
    @Test
    fun switchOffAReceiver_triesAgainWithTheSameId_andARefusalSaysItsSentence() {
        answers += Reply.NoConnection("timeout", sent = true)
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "receiver" to "NCR-1", "number" to "xxxxxxxx4321", "enabled" to "false", "state" to "confirmed"))
        showReceivers()
        tap("Switch off Receiver One")
        reason("The phone broke on site")
        tap("Switch off the receiver with your fingerprint")
        compose.waitUntil(WAIT_MS) { sent.size == 1 }
        tap("Try again")
        shown("Switched off. It no longer receives number checks. Number ending 4321.")
        assertEquals(2, sent.size)
        assertEquals(mapOf("receiver" to "NCR-1", "reason" to "The phone broke on site", "request_id" to sent[0].id), sent[0].args)
        assertEquals(sent[0].args, sent[1].args)
        assertEquals(AdminLists.RECEIVER_REMOVE, sent[0].method)
    }

    @Test
    fun switchOnAgain_sendsTheRowsOwnPerson_andTheLimitIsSaid() {
        answers += Reply.Answer(417, fields = mapOf("code" to "receiver_limit"))
        showReceivers()
        tap("Switch on Receiver Three again")
        val fields = compose.onAllNodes(hasSetTextAction())
        reach(fields[0]).performTextInput("+919000005555")
        reach(fields[1]).performTextInput("Back from repair")
        tap("Switch on with your fingerprint")
        shown("The most receiver phones are already set up. Switch one off first.")
        assertEquals("rec3@example.com", sent.single().args["user"])
        assertEquals("Switch on: Receiver Three. Number ending 5555. Reason: Back from repair", signed.single())
        absent("Add the receiver")
    }

    @Test
    fun switchOnAgain_saysSwitchedOn() {
        answers += Reply.Answer(200, fields = mapOf("code" to "done", "receiver" to "NCR-3", "number" to "xxxxxxxx5555", "enabled" to "true", "state" to "testing"))
        showReceivers()
        tap("Switch on Receiver Three again")
        val fields = compose.onAllNodes(hasSetTextAction())
        reach(fields[0]).performTextInput("+919000005555")
        reach(fields[1]).performTextInput("Back from repair")
        tap("Switch on with your fingerprint")
        shown("Switched on.")
        absent("Added.")
    }

    /** Review 4: the address is capped at 254 characters, the number at 20. */
    @Test
    fun theFieldsAreCapped() {
        showReceivers()
        tap("Add a receiver phone")
        val fields = compose.onAllNodes(hasSetTextAction())
        reach(fields[0]).performTextInput("a".repeat(300))
        reach(fields[1]).performTextInput("1".repeat(30))
        val texts = compose.onAllNodes(hasSetTextAction()).fetchSemanticsNodes().map { it.config.getOrNull(SemanticsProperties.EditableText)?.text.orEmpty() }
        assertEquals(254, texts[0].length)
        assertEquals(20, texts[1].length)
    }

    @Test
    fun aConfirmedReceiverRefusesTheTestMessage() {
        test = Reply.Answer(417, fields = mapOf("code" to "receiver_confirmed"))
        showReceivers()
        tap("Send the test message to Receiver Two")
        shown("This receiver is already in use. Read the list again.")
        assertEquals(0, sms.size)
    }

    @Test
    fun numberChecksSwitchedOff_andNotOnTheKeyPhone() {
        receivers = Reply.Answer(417, fields = mapOf("code" to "not_available"))
        showReceivers()
        shown("Number checks are not switched on.")
        receivers = Reply.Answer(417, fields = mapOf("code" to "phone_only"))
        tap("Try again")
        shown("Open this on your key phone.")
    }

    @Test
    fun nobodyInUse_saysNobodyCanVerify() {
        receivers = Reply.Answer(200, fields = mapOf("items" to "[]", "count" to "0", "limit" to "5"))
        showReceivers()
        shown(AdminLists.NOBODY_CAN_VERIFY)
    }

    private val phoneCheck = PhoneCheck(listOf(PhoneLine(StatusKind.OK, R.drawable.ic_fingerprint, "Fingerprint sensor", "Ready to use.")), usable = true)

    /** R17: Phones and Number-check receivers under More, group Admin, for the admin only. */
    @Test
    fun theAdminRowsInMore_forTheAdminOnly() {
        fun facts(vararg answer: Pair<String, Any?>) = Access.facts(mapOf("user" to "a@example.com", *answer))
        val admin = facts("manager" to true)
        val pm = facts("employee" to "E1", "sites" to listOf(mapOf("name" to "S1", "approver" to true)))
        val hrHead = facts("employee" to "E2", "hr" to true, "hr_head" to true)
        var who by mutableStateOf(admin)
        compose.setContent {
            ErpTheme(Palettes.LIGHT) {
                val state = FrameState(
                    Palettes.LIGHT, testBuild = false, emptyList(), phoneCheck, "Test Phone", "0.1.0", true, true, false, lux = 24f,
                    adminLists = if (Access.adminLists(who)) server else null,
                )
                AppFrame(state, { _, done -> done(true, null) }, AlertActions({}, {}, {}, {}, { false }, {}), {}, {}, {})
            }
        }
        compose.onNode(hasText("More") and isSelectable()).performClick()
        compose.waitForIdle()
        shown(Tool.PHONES.title)
        shown(Tool.RECEIVERS.title)
        tap(Tool.RECEIVERS.title)
        shown("Number ending 4321")
        shown(RECEIVER_OFF) // as the app opens it: it cannot hear
        absent("Add a receiver phone")
        reach(compose.onNodeWithContentDescription("Back")).performClick()
        compose.waitForIdle()
        compose.waitForIdle()
        for (other in listOf(pm, hrHead)) {
            who = other
            compose.waitForIdle()
            absent(Tool.PHONES.title)
            absent(Tool.RECEIVERS.title)
        }
    }

    /** b80 (cleanup 3.44b a): the phones list that hangs ends after the read limit with the no-connection words. */
    @Test
    fun b80_thePhonesListThatHangsEndsWithTheNoConnectionWords() {
        OfflineReads.limitMs = 500
        try {
            hang = java.util.concurrent.CountDownLatch(1)
            showPhones()
            shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
            absent("Supervisor One")
        } finally {
            hang?.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** SD13, SD22 (B1): while the outbox keeps a step on this person or phone, its page has no button; then the list is read again. */
    @Test
    fun aHeldStep_leavesNoButtonOnThatPhonesPage() {
        var phone by mutableStateOf("FFP-1")
        whileHeld(AdminLists.BLOCK, mapOf("user" to "sup@example.com", "reason" to "lost")) { end ->
            compose.setContent { ErpTheme(Palettes.LIGHT) { androidx.compose.runtime.key(phone) { PhonesScreen(server, { what, done -> signed += what; done(true, null) }, onLeave = {}, open = phone) } } }
            waitFor(com.example.erp.core.SignedDecision.noAnswer())
            absent("Block this person now")
            absent("with your fingerprint")
            phone = "FFP-2"
            shown("Block this person now")
            phone = "FFP-1"
            waitFor(com.example.erp.core.SignedDecision.noAnswer())
            end()
            shown("Phones that hold workers' faces")
            tap("Supervisor One")
            shown("Block this person now")
        }
        assertTrue(signed.isEmpty())
    }

    /** SD22: the outbox finishes a kept step while its page still sends it: the page stays and reads its own answer. */
    @Test
    fun theOutboxFinishesAStepWhileItsPageSends_theAnswerIsStillRead() {
        val answer = CountDownLatch(1).also { gate = it }
        showPhones()
        finishedWhileSending(AdminLists.LIFT, mapOf("name" to "FFP-2"), answer, compose::waitForIdle) {
            tap("Engineer Two")
            reason("Found it in the site office")
            tap("Lift the removal with your fingerprint")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
        }
        shown("Lifted. The person can register this phone again.")
    }

    @Test
    fun theOutboxFinishesAReceiverStepWhileItsPageSends_theAnswerIsStillRead() {
        val answer = CountDownLatch(1).also { gate = it }
        answers += Reply.Answer(200, fields = mapOf("code" to "done"))
        showReceivers()
        finishedWhileSending(AdminLists.RECEIVER_REMOVE, mapOf("receiver" to "NCR-1"), answer, compose::waitForIdle) {
            tap("Switch off Receiver One")
            reason("Phone given back to office")
            tap("Switch off the receiver with your fingerprint")
            compose.waitUntil(WAIT_MS) { sent.size == 1 }
        }
        shown("Switched off. It no longer receives number checks.")
    }
}
