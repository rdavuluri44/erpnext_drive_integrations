package com.example.erp.app

import android.content.Context
import com.example.erp.core.Grant
import com.example.erp.core.Heard
import com.example.erp.core.NumberReceiver
import com.example.erp.core.Reply
import com.example.erp.core.Transport
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.CopyOnWriteArrayList
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * The receiver's SMS side (S6 option A, b88): on only by a start answer that lists the receiver and off at every other
 * one and at every wipe; only our message kept, sealed while the app is open; each hand-over
 * signed over exactly what is sent under the message's own request ID, the same ID after no answer, a key set up again
 * and the same message sent again, a refusal no resend mends dropped; a check-in hands over too.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ReceiverInboxTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val sends = java.util.concurrent.atomic.AtomicInteger()

    @Before
    fun quiet() {
        ReceiverInbox.canSend = { false }
        ReceiverInbox.send = { sends.incrementAndGet() }
        ReceiverInbox.now = { 1_000_000L }
        ReceiverInbox.word = { "VERIFY" }
    }

    @After
    fun forget() {
        ReceiverInbox.forget(app)
        Session.lock()
    }

    @Test
    fun itFollowsTheServersAnswersAndEveryWipe() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        assertTrue(ReceiverInbox.on)
        ReceiverInbox.follow(app, emptyList())
        assertFalse(ReceiverInbox.on)
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("confirmed")))
        ReceiverChip.forget(app) // sign-out, another person, the erase
        assertFalse(ReceiverInbox.on)
    }

    @Test
    fun onlyOurMessageIsKeptAndGoesWhenTheGrantGoes() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        // P323: a sign-out that is not finished: ours too is kept for nobody.
        val note = app.getSharedPreferences(Account.WIPING, android.content.Context.MODE_PRIVATE)
        note.edit().putBoolean(Account.WIPE_STARTED, true).commit()
        ReceiverInbox.heard(app, "+919876543210", listOf("VERIFY ABCD", "2345"))
        note.edit().clear().commit()
        assertEquals(0, ReceiverInbox.count)
        ReceiverInbox.heard(app, "+919876543210", listOf("Your bank: verify ABCD2345"))
        ReceiverInbox.heard(app, "+919876543210", listOf("Lunch at one?"))
        assertEquals(0, ReceiverInbox.count)
        ReceiverInbox.heard(app, "+919876543210", listOf("VERIFY ABCD", "2345"))
        assertEquals(1, ReceiverInbox.count)
        val one = ReceiverInbox.all().single()
        assertEquals("VERIFY ABCD2345", one.text)
        assertEquals("1970-01-01T00:16:40Z", one.receivedAt)
        assertEquals(0, sends.get()) // locked: nothing is sent
        ReceiverInbox.follow(app, emptyList())
        assertEquals(0, ReceiverInbox.count)
        assertTrue(ReceiverInbox.all().isEmpty())
    }

    /** P310: the last `keep_s` is stored, so after a restart a message 24 to 72 hours old is not dropped before a check-in answers. */
    @Test
    fun theServersKeepingTimeOutlivesARestart() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 }) // a check-in answers only while the app is open
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        ReceiverInbox.answered(72 * 3_600_000L)
        ReceiverInbox.answeredKeep = null // a restart: nothing answered in this process yet
        ReceiverInbox.now = { 1_000_000L + 30 * 3_600_000L }
        assertEquals(1, ReceiverInbox.all().size) // 30 hours old: kept by the stored 72 hours, not dropped at 24
        ReceiverInbox.answered(2 * 3_600_000L) // a check-in answers 2 hours: that is used
        assertEquals(0, ReceiverInbox.all().size)
    }

    /** P310: after a restart the sealed keeping time is used as it is, also when shorter than 24 hours. */
    @Test
    fun aShorterSealedKeepingTimeIsUsedAfterARestart() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 })
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        ReceiverInbox.answered(2 * 3_600_000L)
        ReceiverInbox.answeredKeep = null // a restart
        ReceiverInbox.now = { 1_000_000L + 3 * 3_600_000L }
        assertEquals(0, ReceiverInbox.all().size) // 3 hours old: dropped at the sealed 2, not kept for 24
    }

    /** P310: a sealed keeping time above the server's 72 hours is read as 72 hours. */
    @Test
    fun aSealedKeepingTimeIsNeverReadAsMoreThan72Hours() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 })
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        ReceiverInbox.answered(200 * 3_600_000L)
        ReceiverInbox.answeredKeep = null // a restart
        ReceiverInbox.now = { 1_000_000L + 73 * 3_600_000L }
        assertEquals(0, ReceiverInbox.all().size) // 73 hours old: dropped at 72, not kept for 200
    }

    /** P370 row 9: a sealed list that cannot be read is never replaced by the next message; the person removes it, then the new ones are sealed. */
    @Test
    fun p370_row9_aListThatCannotBeReadIsNeverReplacedByTheNextMessage() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 })
        val safe = Safe(app, "safe-receiver")
        safe.put("waiting", "not a list")
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        assertEquals("left as it is", "not a list", safe.get("waiting"))
        assertTrue(ReceiverInbox.unreadable)
        assertEquals("the new one still goes", 1, ReceiverInbox.all().size)
        ReceiverInbox.done(ReceiverInbox.all().single())
        assertEquals("nor by its answer", "not a list", safe.get("waiting"))
        assertNull(safe.sealed("waiting-later"))
        ReceiverInbox.heard(app, "+91", listOf("VERIFY WXYZ2345"))
        assertTrue("sealed beside the old list", "WXYZ2345" in safe.get("waiting-later").orEmpty())
        // After a process death (nothing in memory) the new one is found again, and both are named.
        val sealed = listOf("waiting", "waiting-later").associateWith { safe.get(it)!! }
        ReceiverInbox.forget(app)
        assertTrue("a wipe takes both", safe.names().isEmpty())
        safe.put(sealed)
        assertEquals(listOf("VERIFY WXYZ2345"), ReceiverInbox.all().map { it.text })
        assertEquals(listOf("Number-check messages: 1", "Number-check messages that cannot be read"), ReceiverInbox.unsentWords(app))
        ReceiverInbox.dropUnreadable(app)
        assertFalse(ReceiverInbox.unreadable)
        assertTrue("in its own place now", "WXYZ2345" in safe.get("waiting").orEmpty())
        assertNull(safe.sealed("waiting-later"))
    }

    /** P370 row 9: one message of the list cannot be read: the others go; that one is said and stays through every write until the person removes it. */
    @Test
    fun p370_row9_oneMessageThatCannotBeReadIsSaidAndStaysUntilRemoved() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 })
        val safe = Safe(app, "safe-receiver")
        ReceiverInbox.heard(app, "+91", listOf("VERIFY WXYZ2345"))
        val good = safe.get("waiting")!!
        ReceiverInbox.forget(app)
        val bad = "{\"sender\":\"+91\"}"
        safe.put("waiting", "[$bad," + good.drop(1))
        assertEquals(listOf("VERIFY WXYZ2345"), ReceiverInbox.all().map { it.text })
        assertTrue(ReceiverInbox.unreadable)
        assertEquals(listOf("Number-check messages: 1", "Number-check messages that cannot be read"), ReceiverInbox.unsentWords(app))
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        ReceiverInbox.all().forEach(ReceiverInbox::done)
        assertEquals("nothing else waits", "[$bad]", safe.get("waiting"))
        ReceiverInbox.dropUnreadable(app)
        assertFalse(ReceiverInbox.unreadable)
        assertNull(safe.sealed("waiting"))
    }

    /** P370: rows, but none that can be read: unreadable, never empty. */
    @Test
    fun p370_row9_aListOfWhichNoRowCanBeReadIsUnreadable_neverEmpty() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 })
        val safe = Safe(app, "safe-receiver")
        safe.put("waiting", "[{\"sender\":\"+91\"}]")
        assertTrue(ReceiverInbox.all().isEmpty())
        assertTrue(ReceiverInbox.unreadable)
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        assertEquals("[{\"sender\":\"+91\"}]", safe.get("waiting"))
    }

    /** P370: an update made the old list readable again: both lists merge once, and the next write leaves only the normal name. */
    @Test
    fun p370_bothListsReadableAgainMergeOnce() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        Session.open(ByteArray(32) { 5 })
        val safe = Safe(app, "safe-receiver")
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345"))
        val old = safe.get("waiting")!!
        ReceiverInbox.heard(app, "+91", listOf("VERIFY WXYZ2345"))
        val both = safe.get("waiting")!! // holds the first one too, so it stands under both names
        ReceiverInbox.forget(app)
        safe.put(mapOf("waiting" to old, "waiting-later" to both))
        assertEquals(listOf("VERIFY ABCD2345", "VERIFY WXYZ2345"), ReceiverInbox.all().map { it.text })
        assertFalse(ReceiverInbox.unreadable)
        ReceiverInbox.done(ReceiverInbox.all().first())
        assertNull(safe.sealed("waiting-later"))
        assertTrue("WXYZ2345" in safe.get("waiting")!! && "ABCD2345" !in safe.get("waiting")!!)
    }

    @Test
    fun keptSealedWhileTheAppIsOpen() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        ReceiverInbox.heard(app, "+91", listOf("VERIFY ABCD2345")) // locked: memory only
        assertTrue(app.getSharedPreferences("safe-receiver", Context.MODE_PRIVATE).all.isEmpty())
        Session.open(ByteArray(32) { 5 })
        ReceiverInbox.canSend = { true }
        ReceiverInbox.heard(app, "+91", listOf("VERIFY WXYZ2345"))
        assertEquals(2, ReceiverInbox.count)
        assertEquals(1, sends.get())
        val stored = app.getSharedPreferences("safe-receiver", Context.MODE_PRIVATE).all.values.joinToString()
        assertTrue(stored.isNotEmpty())
        assertFalse("sealed, never plain", stored.contains("VERIFY"))
        assertNotNull(Safe(app, "safe-receiver").get("waiting"))
        ReceiverChip.forget(app)
        assertTrue(app.getSharedPreferences("safe-receiver", Context.MODE_PRIVATE).all.isEmpty())
    }

    // ---------- the hand-over ----------

    private class SoftKey : ReceiverKey {
        var pair: KeyPair? = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

        override fun make(challenge: ByteArray): List<ByteArray> {
            pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
            return listOf(pair!!.public.encoded)
        }

        override fun sign(bytes: ByteArray): ByteArray? = pair?.let { Signature.getInstance("SHA256withECDSA").apply { initSign(it.private); update(bytes) }.sign() }

        override fun delete() {
            pair = null
        }
    }

    private class Queue(vararg items: Heard) : HeardQueue {
        val items = CopyOnWriteArrayList(items.toList())
        override fun all(): List<Heard> = items.toList()
        override fun done(item: Heard) {
            items.remove(item)
        }
    }

    private class Sent(val method: String, val args: Map<String, String?>, val id: String)

    private val key = SoftKey()
    private val sent = CopyOnWriteArrayList<Sent>()
    private val writes = ConcurrentLinkedQueue<Reply>()
    private val challenge = Reply.Answer(200, fields = mapOf("challenge" to Base64.getEncoder().encodeToString(ByteArray(32)), "expires_in_s" to "600"))
    private val reader = Transport { _, _, _ -> challenge }
    private val writer = Transport { method, args, id ->
        sent += Sent(method, args, id)
        writes.poll() ?: when (method) {
            NumberReceiver.BEAT -> Reply.Answer(200, fields = mapOf("ok" to "true", "every_s" to "300", "silent_after_s" to "900", "word" to "VERIFY", "state" to "testing"))
            else -> Reply.Answer(200, fields = mapOf("ok" to "true"))
        }
    }
    private val message = Heard("+919876543210", "VERIFY ABCD2345", "2026-12-05T06:10:00Z", "req-handover-0001-abcd", 0)

    private fun receiver(queue: Queue) = ServerReceiver(reader, writer, key, { 0L }, { null to null }, { 1 }, { true }, queue)

    private fun handOvers() = sent.filter { it.method == NumberReceiver.RECEIVE }

    private fun signedRight(one: Sent): Boolean {
        val a = one.args
        val bytes = NumberReceiver.receiveBytes(a["sender"]!!, a["text"]!!, a["received_at"], a["request_id"]!!)!!
        return Signature.getInstance("SHA256withECDSA").apply { initVerify(key.pair!!.public); update(bytes) }.verify(Base64.getUrlDecoder().decode(a["signature"]!!))
    }

    @Test
    fun eachHandOverIsSignedOverWhatIsSentUnderItsOwnId() {
        val queue = Queue(message)
        receiver(queue).handOver()
        val one = handOvers().single()
        assertEquals(mapOf("sender" to message.sender, "text" to message.text, "received_at" to message.receivedAt, "request_id" to message.requestId), one.args - "signature")
        assertEquals(message.requestId, one.id)
        assertTrue(signedRight(one))
        assertTrue(queue.items.isEmpty())
    }

    @Test
    fun noAnswerKeepsItAndTheNextTryUsesTheSameId() {
        val queue = Queue(message)
        writes += Reply.NoConnection("timeout")
        receiver(queue).handOver()
        assertEquals(1, queue.items.size)
        receiver(queue).handOver()
        assertTrue(queue.items.isEmpty())
        assertEquals(listOf(message.requestId, message.requestId), handOvers().map { it.id })
    }

    @Test
    fun anUnknownKeyIsSetUpAgainAndTheSameMessageSentAgain() {
        val queue = Queue(message)
        writes += Reply.Answer(403, fields = mapOf("code" to "receiver_key_needed"))
        receiver(queue).handOver()
        assertEquals(listOf(NumberReceiver.RECEIVE, NumberReceiver.REGISTER, NumberReceiver.RECEIVE), sent.map { it.method })
        assertEquals(listOf(message.requestId, message.requestId), handOvers().map { it.id })
        assertTrue(signedRight(handOvers().last()))
        assertTrue(queue.items.isEmpty())
    }

    @Test
    fun aRefusalNoResendMendsDropsItAndNotAReceiverKeepsIt() {
        val other = message.copy(requestId = "req-handover-0002-abcd", heardMs = 1)
        val queue = Queue(message, other)
        writes += Reply.Answer(417, fields = mapOf("code" to "receiver_signature_needed"))
        writes += Reply.Answer(403, fields = mapOf("code" to "not_allowed"))
        receiver(queue).handOver()
        assertEquals(listOf(other), queue.items.toList())
    }

    @Test
    fun aCheckInHandsOverToo() {
        val queue = Queue(message)
        receiver(queue).beat()
        assertEquals(listOf(NumberReceiver.BEAT, NumberReceiver.RECEIVE), sent.map { it.method })
        assertTrue(queue.items.isEmpty())
    }
}
