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
        shown("Your own key is suspended. Ask HR or the admin.")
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

    // ---------- Fault 15: a list that found no connection is read again by itself, never beside a step or a question ----------

    @Before
    @After
    fun noPassLeft() {
        AdminListIds.sending = false
        Recover.reset()
        Recover.clock = android.os.SystemClock::elapsedRealtime
    }

    private fun passes() = repeat(3) { passNow(); compose.waitForIdle() }
    private val noConnection = Reply.NoConnection("no signal")

    @Test
    fun thePhonesListIsReadAgainWhenTheConnectionReturns() {
        val good = phones
        phones = noConnection
        showPhones()
        shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
        shown(com.example.erp.core.Recovery.BY_ITSELF)
        absent("Try again") // only once the app's own tries slowed down
        compose.runOnIdle { slowNow() }
        shown("Try again")
        assertEquals(1, reads.get())
        phones = good
        passNow()
        shown("Supervisor One")
        absent("Try again")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        assertEquals(2, reads.get())
        // A list that was read is not read again and again.
        passes()
        assertEquals(2, reads.get())
    }

    /** The list shown "as of" its time opens nothing; read again by itself, it opens again. */
    @Test
    fun thePhonesListAsOfItsTimeIsReadAgainAndOpensAgain() {
        val good = phones
        answers += Reply.Answer(417, fields = mapOf("code" to "refused"))
        showPhones()
        tap("Engineer Two")
        reason("Found it in the site office")
        tap("Lift the removal with your fingerprint")
        shown("Read the list again")
        phones = noConnection
        tap("Read the list again")
        shown(", no connection.")
        shown(com.example.erp.core.Recovery.BY_ITSELF)
        phones = good
        passNow()
        // The row is there all the time; it can be tapped only once the list was read again.
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText("Supervisor One", substring = true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
        tap("Supervisor One")
        shown("Remove the face part with your fingerprint")
        absent(", no connection.")
        assertEquals("nothing is ever sent by a reading", 1, sent.size)
    }

    /** The phones list "as of" its time, after a refused step (the only step sent). */
    private fun phonesAsOf(show: Boolean = true) {
        answers += Reply.Answer(417, fields = mapOf("code" to "refused"))
        if (show) showPhones()
        tap("Engineer Two")
        reason("Found it in the site office")
        tap("Lift the removal with your fingerprint")
        shown("Read the list again")
        phones = noConnection
        tap("Read the list again")
        shown(", no connection.")
    }

    private fun phoneOpens() = compose.onAllNodes(hasText("Supervisor One", substring = true) and hasClickAction()).fetchSemanticsNodes().isNotEmpty()

    /** While a pass reads, the list "as of" its time stays drawn and closed; no second pass starts beside a slow reading. */
    @Test
    fun thePhonesListAsOfItsTimeStaysDrawnWhileAPassReadsIt() {
        val good = phones
        phonesAsOf()
        val before = reads.get()
        val first = CountDownLatch(1)
        val second = CountDownLatch(1)
        try {
            for ((round, held) in listOf(first, second).withIndex()) {
                hang = held
                if (round == 1) phones = good
                // Asked until it starts: the pass before may still be putting its answer on the screen.
                compose.waitUntil(WAIT_MS) { passNow(); compose.waitForIdle(); reads.get() > before + round }
                shown(", no connection.")
                shown("Supervisor One")
                absent("Reading the phones.")
                assertTrue("nothing opens meanwhile", !phoneOpens())
                passes()
                assertEquals("one reading at a time", before + round + 1, reads.get())
                held.countDown()
            }
            compose.waitUntil(WAIT_MS) { phoneOpens() }
            absent(", no connection.")
            assertEquals("nothing is ever sent by a reading", 1, sent.size)
        } finally {
            first.countDown()
            second.countDown()
        }
    }

    /** The person's own tap, also while a pass reads: nothing read before is offered until its answer. */
    @Test
    fun aTapOnTryAgainShowsNothingReadBeforeWhileItRuns() {
        val good = phones
        phonesAsOf()
        val before = reads.get()
        val held = CountDownLatch(1)
        hang = held
        phones = good
        try {
            // The pass that is due after the minute, not a return to the front: "Try again" stays beside it.
            compose.runOnIdle { slowNow() }
            Recover.tick(open = true)
            androidx.compose.runtime.snapshots.Snapshot.sendApplyNotifications()
            compose.waitUntil(WAIT_MS) { reads.get() == before + 1 }
            shown("Supervisor One")
            tap("Try again")
            compose.waitUntil(WAIT_MS) { reads.get() == before + 2 }
            shown("Reading the phones.")
            absent("Supervisor One")
            held.countDown()
            compose.waitUntil(WAIT_MS) { phoneOpens() }
        } finally {
            held.countDown()
        }
    }

    /** After a refusal (also one in a 417) or an unsafe connection the list read before it is gone: a later tap without a connection never shows it again. */
    @Test
    fun aRefusalEndsTheListReadBefore() {
        val good = phones
        val refusals = listOf(
            Reply.Answer(403) to com.example.erp.core.Why.NOT_ALLOWED.sentence,
            Reply.Answer(417, fields = mapOf("code" to "refused")) to com.example.erp.core.Why.SERVER_FAILED.sentence,
            Reply.Unsafe("SSLPeerUnverifiedException") to com.example.erp.core.UNSAFE,
        )
        for ((round, refusal) in refusals.withIndex()) {
            if (round > 0) {
                phones = good
                tap("Try again")
                compose.waitUntil(WAIT_MS) { phoneOpens() }
            }
            phonesAsOf(show = round == 0)
            if (round == 0) compose.runOnIdle { slowNow() } // nothing ticks after it: "Try again" stays
            phones = refusal.first
            tap("Try again")
            shown(refusal.second)
            absent("Supervisor One")
            phones = noConnection
            tap("Try again")
            shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
            absent("Supervisor One")
            absent(", no connection.")
        }
    }

    /** A failing server or "wait" is no refusal: the list read before is hidden then, and shown "as of" its time without a connection, closed. */
    @Test
    fun aFailureOrAWaitKeepsTheListReadBefore() {
        phonesAsOf()
        compose.runOnIdle { slowNow() }
        for ((answer, words) in listOf(Reply.Answer(503) to com.example.erp.core.Why.SERVER_FAILED.sentence, Reply.Answer(429) to com.example.erp.core.Recovery.NOT_HELPED)) {
            phones = answer
            tap("Try again")
            shown(words)
            absent("Trying...") // the app's own tries slowed down
            absent("Supervisor One")
            phones = noConnection
            tap("Try again")
            shown(", no connection.")
            shown("Supervisor One")
            assertTrue("closed to every step", !phoneOpens())
        }
        assertEquals("nothing is ever sent by a reading", 1, sent.size)
    }

    /** A pass's own reading that hangs ends at the read limit: the list "as of" its time stays with its line, and the next pass reads again. */
    @Test
    fun aPassThatHangsEndsAtTheReadLimitAndTheNextOneReads() {
        val good = phones
        val held = CountDownLatch(1)
        phonesAsOf()
        val before = reads.get()
        OfflineReads.limitMs = 500
        try {
            hang = held
            compose.waitUntil(WAIT_MS) { passNow(); compose.waitForIdle(); reads.get() > before + 1 }
            shown(", no connection.")
            shown("Supervisor One")
            shown(com.example.erp.core.Recovery.BY_ITSELF)
            phones = good
            hang = null
            compose.waitUntil(WAIT_MS) { passNow(); compose.waitForIdle(); phoneOpens() }
            absent(", no connection.")
        } finally {
            held.countDown()
            OfflineReads.limitMs = OfflineReads.LIMIT_MS
        }
    }

    /** Asked to wait (a 429 without a code): both lists say so and are read again by themselves; no "connection" in the words. */
    @Test
    fun theTwoListsAskedToWaitAreReadAgainByThemselves() {
        val (goodPhones, goodReceivers) = phones to receivers
        var second by mutableStateOf(false)
        phones = Reply.Answer(429)
        receivers = Reply.Answer(429)
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (second) ReceiversScreen(server, { _, done -> done(true, null) }, onLeave = {}) else PhonesScreen(server, { _, done -> done(true, null) }, onLeave = {}) } }
        for ((before, name) in listOf(0 to "Supervisor One", 2 to "Receiver One")) {
            shown(com.example.erp.core.Recovery.BY_ITSELF_SOON)
            assertEquals("said once", 1, compose.onAllNodesWithText(com.example.erp.core.Why.SLOW_DOWN.sentence, substring = true).fetchSemanticsNodes().size)
            absent("connection")
            absent("Try again")
            assertEquals(before + 1, reads.get())
            phones = goodPhones
            if (second) receivers = goodReceivers
            passNow()
            shown(name)
            absent(com.example.erp.core.Why.SLOW_DOWN.sentence)
            assertEquals(before + 2, reads.get())
            compose.runOnUiThread { second = true }
            compose.waitForIdle()
        }
        assertEquals("nothing is ever sent by a reading", 0, sent.size)
    }

    /** A failing server is not told from a refusal here, and a 429 with a code is one: "Try again" alone, and nothing is promised. */
    @Test
    fun aFailureOrARefusalPromisesNothing() {
        phones = Reply.Answer(503)
        showPhones()
        for ((count, next) in listOf(Reply.Answer(417, fields = mapOf("code" to "refused")), Reply.Answer(429, fields = mapOf("code" to "limit")), null).withIndex()) {
            compose.waitUntil(WAIT_MS) { reads.get() == count + 1 }
            shown("Try again")
            absent("Trying...")
            absent(com.example.erp.core.Recovery.BY_ITSELF)
            passes()
            assertEquals(count + 1, reads.get())
            if (next != null) {
                phones = next
                tap("Try again")
            }
        }
    }

    /** A refused certificate or a refusal is not "no connection": only the person's own tap reads again. */
    @Test
    fun aRefusedPhonesListIsNotReadAgainByItself() {
        val good = phones
        phones = Reply.Unsafe("SSLPeerUnverifiedException")
        showPhones()
        shown(com.example.erp.core.UNSAFE)
        passes()
        assertEquals(1, reads.get())
        phones = Reply.Answer(417, fields = mapOf("code" to "phone_only"))
        tap("Try again")
        shown("Open this on your key phone.")
        absent("Trying...")
        absent(com.example.erp.core.Recovery.BY_ITSELF)
        passes()
        assertEquals(2, reads.get())
        phones = good
        tap("Try again")
        shown("Supervisor One")
    }

    @Test
    fun anOpenPhoneIsNotReadAgainByItself_alsoWhileItsFingerprintIsAsked() {
        val questions = CopyOnWriteArrayList<(Boolean, String?) -> Unit>()
        compose.setContent { ErpTheme(Palettes.LIGHT) { PhonesScreen(server, { what, done -> signed += what; questions += done }, onLeave = {}) } }
        tap("Supervisor One")
        reason("Phone lost on site")
        phones = noConnection
        passes()
        shown("Phone lost on site")
        tap("Remove the face part with your fingerprint")
        assertEquals(1, questions.size)
        passes()
        assertEquals(1, reads.get())
        assertEquals(0, sent.size)
        compose.runOnUiThread { questions.single()(true, null) }
        shown("Removed. The phone deletes the workers' faces at its next contact.")
        assertEquals("Phone lost on site", sent.single().args["reason"])
    }

    @Test
    fun theReceiversListIsReadAgainWhenTheConnectionReturns() {
        val good = receivers
        receivers = noConnection
        showReceivers()
        shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
        assertEquals(1, reads.get())
        receivers = good
        passNow()
        shown("Receiver One")
        assertEquals(2, reads.get())
    }

    /** A test message is asked for, not only read: a 429 keeps the words of something sent. */
    @Test
    fun aTestMessageAskedToWaitKeepsItsWords() {
        test = Reply.Answer(429)
        compose.setContent { ErpTheme(Palettes.LIGHT) { ReceiversScreen(server, { _, done -> done(true, null) }, onLeave = {}, hears = true) } }
        tap("Send the test message to Receiver Two")
        shown("Please try again later.")
        absent("Didn't work.")
    }

    /** While a test message is asked for nothing is read by itself; its answer in words then stays through the reading. */
    @Test
    fun theReceiversAnswerStaysWhenTheListIsReadAgain() {
        val held = CountDownLatch(1)
        val asked = AtomicInteger()
        val slow = Transport { method, args, id ->
            // The second test message waits until the test lets it go.
            reader.call(method, args, id).also { if (method == AdminLists.RECEIVER_TEST && asked.incrementAndGet() == 2) held.await(20, TimeUnit.SECONDS) }
        }
        val own = ServerAdminLists(slow, writer, Tracer(), openSms = { _, _ -> true }, user = { me })
        val good = receivers
        val words = "Your messaging app opens with the text ready."
        compose.setContent { ErpTheme(Palettes.LIGHT) { ReceiversScreen(own, { _, done -> done(true, null) }, onLeave = {}, hears = true) } }
        try {
            tap("Send the test message to Receiver Two")
            shown(words)
            tap("Send the test message to Receiver Two")
            compose.waitUntil(WAIT_MS) { asked.get() == 2 }
            receivers = noConnection
            tap("Read again")
            shown(", no connection.")
            absent(com.example.erp.core.Recovery.BY_ITSELF) // not while the test message is asked for
            val before = reads.get()
            receivers = good
            passes()
            assertEquals("not while the test message is asked for", before, reads.get())
            held.countDown()
            shown(words)
            shown(com.example.erp.core.Recovery.BY_ITSELF)
            compose.waitForIdle()
            passNow()
            compose.waitUntil(WAIT_MS) { reads.get() == before + 1 }
            shown("Send the test message to Receiver Two")
            absent(", no connection.")
            shown(words)
            shown("Read again")
        } finally {
            held.countDown()
        }
    }

    @Test
    fun anOpenReceiverStepIsNotReadAgainByItself() {
        showReceivers()
        tap("Switch off Receiver One")
        reason("The phone broke on site")
        receivers = noConnection
        passes()
        shown("The phone broke on site")
        assertEquals(1, reads.get())
    }

    /** A step whose page was left is still on its way: neither list is read by itself meanwhile. */
    @Test
    fun theTwoListsAreNotReadByThemselvesWhileAStepIsOnItsWay() {
        var second by mutableStateOf(false)
        phones = noConnection
        receivers = noConnection
        AdminListIds.sending = true
        compose.setContent { ErpTheme(Palettes.LIGHT) { if (second) ReceiversScreen(server, { _, done -> done(true, null) }, onLeave = {}) else PhonesScreen(server, { _, done -> done(true, null) }, onLeave = {}) } }
        for (count in 1..2) {
            compose.waitUntil(WAIT_MS) { reads.get() == count }
            shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
            shown("Try again")
            absent(com.example.erp.core.Recovery.BY_ITSELF)
            passes()
            assertEquals(count, reads.get())
            compose.runOnUiThread { second = true }
            compose.waitForIdle()
        }
    }

    /** The two lists keep no copy: nothing of a reading is written on the phone, and opened again without a connection they show nothing. */
    @Test
    fun nothingOfTheTwoListsIsKeptOnThePhone() {
        val app = org.robolectric.RuntimeEnvironment.getApplication()
        Safe.wipe(app)
        Session.open(ByteArray(32) { 7 })
        try {
            val copies = KeptCopies(app, { "admin@example.com" }, { 1 }, { true }, { false }, { System.currentTimeMillis() })
            val live = ServerAdminLists(copies.around(reader), writer, Tracer(), openSms = { _, _ -> true }, user = { me })
            var second by mutableStateOf(false)
            compose.setContent { ErpTheme(Palettes.LIGHT) { if (second) ReceiversScreen(live, { _, done -> done(true, null) }, onLeave = {}) else PhonesScreen(live, { _, done -> done(true, null) }, onLeave = {}) } }
            shown("Supervisor One")
            compose.runOnUiThread { second = true }
            shown("Receiver One")
            assertEquals(emptySet<String>(), Safe(app, Safe.COPIES).names())
            phones = noConnection
            compose.runOnUiThread { second = false }
            shown(com.example.erp.core.Why.NO_CONNECTION.sentence)
            absent("Supervisor One")
        } finally {
            Session.lock()
            Safe.wipe(app)
            APP_LANES.clear()
        }
    }
}
