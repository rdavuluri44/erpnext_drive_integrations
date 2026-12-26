package com.example.erp.app

import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasClickAction
import androidx.compose.ui.test.hasText
import androidx.compose.ui.test.junit4.v2.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import com.example.erp.core.NumberReceiver
import com.example.erp.core.Palette
import com.example.erp.core.Palettes
import com.example.erp.core.ReceiverNext
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/**
 * The number-check receiver (S6, option A) against a pretend server and a software key in place of the chip: the key
 * made over the server's challenge and registered, each check-in signed over exactly what is sent (checked with the
 * key's public half), the server's time and its request ID; an unknown key set up again once by itself, a challenge
 * that ran out asked again once, a wrong clock, a phone that failed the check, no connection; every look.
 */
@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [35])
class ReceiverScreenTest {
    private companion object {
        const val WAIT_MS = 30_000L
        val CHALLENGE: ByteArray = ByteArray(32) { (it * 7).toByte() }
        const val NOW_MS = 1_764_915_000_123L // 2025-12-05T06:10:00.123Z
    }

    @get:Rule
    val compose = createComposeRule()

    /** A software key in place of the chip; [made] counts the keys made, [challenges] what each was made over. */
    private class SoftKey : ReceiverKey {
        @Volatile
        var pair: KeyPair? = null
        val challenges = CopyOnWriteArrayList<ByteArray>()

        override fun make(challenge: ByteArray): List<ByteArray> {
            challenges += challenge
            pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
            return listOf(pair!!.public.encoded)
        }

        override fun sign(bytes: ByteArray): ByteArray? = pair?.let { Signature.getInstance("SHA256withECDSA").apply { initSign(it.private); update(bytes) }.sign() }

        override fun delete() {
            pair = null
        }
    }

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val key = SoftKey()
    private val sent = CopyOnWriteArrayList<Sent>()
    private val reads = CopyOnWriteArrayList<String>()
    private val writes = ConcurrentLinkedQueue<Reply>()
    private val challenges = ConcurrentLinkedQueue<Reply>()
    private val challenge = Reply.Answer(200, fields = mapOf("challenge" to Base64.getEncoder().encodeToString(CHALLENGE), "expires_in_s" to "600"))
    private fun beat(state: String = "testing") = Reply.Answer(200, fields = mapOf("ok" to "true", "every_s" to "300", "silent_after_s" to "900", "word" to "VERIFY", "state" to state))
    private fun refused(code: String, status: Int = 403) = Reply.Answer(status, fields = mapOf("code" to code))

    private val reader = Transport { method, _, _ -> reads += method; challenges.poll() ?: challenge }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        writes.poll() ?: if (method == NumberReceiver.REGISTER) Reply.Answer(200, fields = mapOf("ok" to "true", "receiver" to "NCR-1")) else beat()
    }
    @Volatile
    private var signInNumber = 1

    @Volatile
    private var stillReceiver = true
    private val rereads = java.util.concurrent.atomic.AtomicInteger()
    private val left = java.util.concurrent.atomic.AtomicInteger()
    private val server = ServerReceiver(reader, writer, key, { NOW_MS }, { "41" to "false" }, { signInNumber }, { rereads.incrementAndGet(); stillReceiver })

    private fun beats() = sent.filter { it.method == NumberReceiver.BEAT }

    /** The check-in's signature checks out with the key's public half over exactly the fields sent. */
    private fun signedRight(one: Sent): Boolean {
        val a = one.args
        val bytes = NumberReceiver.beatBytes(a["battery_pct"], a["charging"], a["request_id"]!!, a["sent_at"]!!)!!
        val raw = Base64.getUrlDecoder().decode(a["signature"]!!)
        return Signature.getInstance("SHA256withECDSA").apply { initVerify(key.pair!!.public); update(bytes) }.verify(raw)
    }

    @Test
    fun theFirstCheckInSetsTheKeyUpThenSignsWhatIsSent() {
        val (said, answer) = server.beat()
        assertTrue(said.words, said.ok)
        assertEquals(NumberReceiver.TESTING, said.words)
        assertEquals(300L, answer!!.everyS)
        assertEquals(listOf(NumberReceiver.CHALLENGE), reads)
        assertTrue(key.challenges.single().contentEquals(CHALLENGE))
        val register = sent.first()
        assertEquals(NumberReceiver.REGISTER, register.method)
        assertEquals("[\"" + Base64.getEncoder().encodeToString(key.pair!!.public.encoded) + "\"]", register.args["chain"])
        val one = beats().single()
        assertEquals(setOf("battery_pct", "charging", "request_id", "sent_at", "signature"), one.args.keys)
        assertEquals(one.id, one.args["request_id"]) // the tracking number is the request ID (never request_id_mismatch)
        assertEquals("2025-12-05T06:10:00Z", one.args["sent_at"]) // the server's time, whole seconds
        assertEquals("41", one.args["battery_pct"])
        assertTrue(signedRight(one))
        // A second check-in: the same key, no new registration, a new request ID.
        assertTrue(server.beat().first.ok)
        assertEquals(1, sent.count { it.method == NumberReceiver.REGISTER })
        assertEquals(2, beats().size)
        assertFalse(beats()[0].id == beats()[1].id)
    }

    @Test
    fun aConfirmedReceiverSaysSo() {
        writes += Reply.Answer(200, fields = mapOf("ok" to "true"))
        writes += beat("confirmed")
        assertEquals(NumberReceiver.ON, server.beat().first.words)
    }

    @Test
    fun anUnknownKeyIsSetUpAgainOnceByItself() {
        key.make(ByteArray(16)) // a key the server does not know
        writes += refused("receiver_signature_bad")
        val (said, _) = server.beat()
        assertTrue(said.ok)
        assertEquals(listOf(NumberReceiver.BEAT, NumberReceiver.REGISTER, NumberReceiver.BEAT), sent.map { it.method })
        assertTrue(signedRight(beats().last()))
        // Refused again after the new key: said, and no third try (no loop).
        sent.clear()
        writes += refused("receiver_key_needed")
        writes += Reply.Answer(200, fields = mapOf("ok" to "true"))
        writes += refused("receiver_key_needed")
        val (again, answer) = server.beat()
        assertFalse(again.ok)
        assertNull(answer)
        assertEquals(ReceiverNext.REGISTER, again.next)
        assertEquals(3, sent.size)
    }

    @Test
    fun aChallengeThatRanOutIsAskedAgainOnce() {
        writes += refused("challenge_expired", 417)
        assertTrue(server.register().ok)
        assertEquals(2, reads.size)
        writes += refused("challenge_expired", 417)
        writes += refused("challenge_expired", 417)
        val said = server.register()
        assertFalse(said.ok)
        assertEquals(4, reads.size) // twice, never more
    }

    @Test
    fun aPhoneThatFailedTheCheckStops() {
        writes += refused("receiver_key_not_attested", 417)
        val said = server.register()
        assertEquals(ReceiverNext.STOP, said.next)
        challenges += Reply.NoConnection("timeout")
        assertEquals(ReceiverNext.LATER, server.register().next)
        challenges += Reply.Answer(200, fields = mapOf("challenge" to "AAAA", "expires_in_s" to "600"))
        assertEquals(ReceiverNext.STOP, server.register().next) // a damaged challenge: nothing is made
        assertEquals(1, key.challenges.size)
    }

    private fun waitFor(text: String) = compose.waitUntil(WAIT_MS) { compose.onAllNodesWithText(text, substring = true).fetchSemanticsNodes().isNotEmpty() }
    private fun shown(text: String) {
        waitFor(text)
        compose.onNodeWithText(text, substring = true).also { runCatching { it.performScrollTo() } }.assertIsDisplayed()
    }

    /** The page of a version that hears the messages: its check-ins are kept for that. */
    private fun show(palette: Palette = Palettes.LIGHT, on: ServerReceiver = server, hears: Boolean = true) =
        compose.setContent { ErpTheme(palette) { ReceiverScreen(on, onLeave = { left.incrementAndGet() }, hears = hears) } }

    /** The page as the app opens it: it cannot hear, so it says so and the server never takes this phone for a working one. */
    @Test
    fun thisVersionSaysItIsNotAvailableAndNeverChecksIn() {
        key.make(ByteArray(16)) // an updated phone that was a working receiver
        compose.setContent { ErpTheme(Palettes.LIGHT) { ReceiverScreen(server, onLeave = { left.incrementAndGet() }) } }
        shown(RECEIVER_TITLE)
        shown(RECEIVER_OFF)
        assertEquals(0, compose.onAllNodesWithText("Checking in.").fetchSemanticsNodes().size)
        Thread.sleep(500) // a check-in would run on another thread
        compose.waitForIdle()
        assertTrue("nothing asked, nothing sent", reads.isEmpty() && sent.isEmpty())
    }

    @Test
    fun onlyTheCountOfWhatWaitsIsShown() {
        ReceiverInbox.canSend = { false }
        ReceiverInbox.now = { 1_000_000L }
        ReceiverInbox.word = { "VERIFY" }
        ReceiverInbox.follow(RuntimeEnvironment.getApplication(), listOf(com.example.erp.core.Grant.NumberReceiver("testing")))
        ReceiverInbox.heard(RuntimeEnvironment.getApplication(), "+919876543210", listOf("VERIFY ABCD2345"))
        try {
            show()
            shown(NumberReceiver.TESTING)
            shown("1 message waits to be handed over.")
            assertEquals(0, compose.onAllNodesWithText("+919876543210", substring = true).fetchSemanticsNodes().size)
            assertEquals(0, compose.onAllNodesWithText("ABCD2345", substring = true).fetchSemanticsNodes().size)
        } finally {
            ReceiverInbox.forget(RuntimeEnvironment.getApplication())
        }
    }

    /** P370 rows 9 and 10: messages that cannot be read are said here and go only after a question. */
    @Test
    fun p370_row10_messagesThatCannotBeReadAreRemovedOnlyAfterAQuestion() {
        val app = RuntimeEnvironment.getApplication()
        ReceiverInbox.canSend = { false }
        Session.open(ByteArray(32) { 5 })
        val safe = Safe(app, "safe-receiver")
        try {
            ReceiverInbox.forget(app)
            safe.put("waiting", "not a list")
            ReceiverInbox.follow(app, listOf(com.example.erp.core.Grant.NumberReceiver("testing")))
            ReceiverInbox.all()
            show()
            shown(NumberReceiver.unreadableWords(hears = true))
            fun tap(label: String) = compose.onNode(hasText(label) and hasClickAction()).also { runCatching { it.performScrollTo() } }.performClick()
            tap("Remove them from this phone")
            shown(NumberReceiver.REMOVE_UNREADABLE)
            assertEquals("asked first", "not a list", safe.get("waiting"))
            tap("Yes, remove them")
            compose.waitForIdle()
            assertNull(safe.sealed("waiting"))
            assertEquals(0, compose.onAllNodesWithText(NumberReceiver.UNREADABLE, substring = true).fetchSemanticsNodes().size)
        } finally {
            ReceiverInbox.forget(app)
            Session.lock()
        }
    }

    /** P370 row 9: this version hears no text messages: it never says that new ones are still handed over. */
    @Test
    fun p370_row9_whileItCannotHearNothingIsSaidOfNewMessages() {
        val app = RuntimeEnvironment.getApplication()
        ReceiverInbox.canSend = { false }
        Session.open(ByteArray(32) { 5 })
        try {
            ReceiverInbox.forget(app)
            Safe(app, "safe-receiver").put("waiting", "not a list")
            ReceiverInbox.follow(app, listOf(com.example.erp.core.Grant.NumberReceiver("testing")))
            ReceiverInbox.all()
            show(hears = false)
            shown(NumberReceiver.UNREADABLE)
            assertEquals(0, compose.onAllNodesWithText("still handed over", substring = true).fetchSemanticsNodes().size)
        } finally {
            ReceiverInbox.forget(app)
            Session.lock()
        }
    }

    private fun checkAgainShown() = compose.onAllNodes(hasText("Check again") and hasClickAction()).fetchSemanticsNodes().isNotEmpty()

    @Test
    fun aKeyStillNotKnownAfterSettingUpWaitsAndTriesAgainByItself() {
        key.make(ByteArray(16))
        writes += refused("receiver_key_needed")
        writes += Reply.Answer(200, fields = mapOf("ok" to "true"))
        writes += refused("receiver_key_needed")
        show()
        shown(NumberReceiver.KEY_AGAIN)
        compose.waitForIdle()
        assertFalse("no human retry", checkAgainShown())
        assertEquals(0, left.get())
    }

    @Test
    fun noLongerAReceiverReadsBootstrapAgainAndLeaves() {
        key.make(ByteArray(16))
        writes += refused("not_allowed")
        stillReceiver = false
        show()
        compose.waitUntil(WAIT_MS) { left.get() == 1 }
        assertEquals(1, rereads.get())
    }

    @Test
    fun stillAReceiverAfterARefusalOffersCheckAgainWhichReadsAgainFirst() {
        key.make(ByteArray(16))
        writes += refused("not_allowed")
        show()
        // "Check again" shows as the refusal lands; `bootstrap` is read just after it, off the main thread: wait for both.
        compose.waitUntil(WAIT_MS) { checkAgainShown() && rereads.get() >= 1 }
        assertEquals(1, rereads.get())
        compose.onNode(hasText("Check again") and hasClickAction()).performClick()
        compose.waitUntil(WAIT_MS) { rereads.get() >= 2 }
        shown(NumberReceiver.TESTING)
        assertEquals(0, left.get())
    }

    @Test
    fun aKeyMadeWhileTheSignInEndedIsDeletedAgain() {
        val wiping = object : ReceiverKey by key {
            override fun make(challenge: ByteArray): List<ByteArray> = key.make(challenge).also { signInNumber = 2 }
        }
        val on = ServerReceiver(reader, writer, wiping, { NOW_MS }, { "41" to "false" }, { signInNumber }, { true })
        val said = on.register()
        assertEquals(ReceiverNext.REREAD, said.next)
        assertNull(key.pair)
        assertTrue(sent.none { it.method == NumberReceiver.REGISTER })
    }

    @Test
    fun twoCheckInsNeverRunTogether() {
        val inFlight = java.util.concurrent.atomic.AtomicInteger()
        val most = java.util.concurrent.atomic.AtomicInteger()
        val slow = Transport { method, args, id ->
            most.accumulateAndGet(inFlight.incrementAndGet(), ::maxOf)
            Thread.sleep(50)
            inFlight.decrementAndGet()
            writer.call(method, args, id)
        }
        val on = ServerReceiver(reader, slow, key, { NOW_MS }, { "41" to "false" }, { signInNumber }, { true })
        val threads = List(4) { Thread { on.beat() } }
        threads.forEach(Thread::start)
        threads.forEach { it.join(20_000) }
        assertEquals(1, most.get())
        assertEquals(1, sent.count { it.method == NumberReceiver.REGISTER }) // one key, made once
    }

    private fun walk(palette: Palette) {
        show(palette)
        shown(RECEIVER_TITLE)
        shown("your other messages never leave the phone")
        shown(NumberReceiver.TESTING)
    }

    @Test fun everyLookLight() = walk(Palettes.LIGHT)

    @Test fun everyLookDark() = walk(Palettes.DARK)

    @Test fun everyLookOutdoor() = walk(Palettes.OUTDOOR)

    @Test @Config(fontScale = 2.0f) fun atDoubleFontSize() = walk(Palettes.LIGHT)

    @Test @Config(qualifiers = "w1100dp-h800dp") fun onATablet() = walk(Palettes.DARK)

    @Test
    fun aWrongClockIsSaidInPlainWords() {
        key.make(ByteArray(16))
        writes += refused("receiver_clock_wrong", 417)
        show()
        shown("switch on automatic date and time")
    }

    @Test
    fun aRefusedPhoneOffersCheckAgain() {
        writes += refused("receiver_key_not_attested", 417)
        show()
        shown("did not pass the company's phone check")
        compose.waitUntil(WAIT_MS) { compose.onAllNodes(hasText("Check again") and hasClickAction()).fetchSemanticsNodes().isNotEmpty() }
    }

    @Test
    fun noConnectionTriesAgainByItself() {
        challenges += Reply.NoConnection("timeout")
        show()
        shown("No connection. " + NumberReceiver.LATER)
        assertEquals(0, compose.onAllNodes(hasText("Check again") and hasClickAction()).fetchSemanticsNodes().size)
    }
}
