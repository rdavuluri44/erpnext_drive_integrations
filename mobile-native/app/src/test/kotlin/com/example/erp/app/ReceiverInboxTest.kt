package com.example.erp.app

import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager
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
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

/**
 * The receiver's SMS side (S6 option A, b88): the listener switched on only by a start answer that lists the receiver
 * and off at every other one and at every wipe; only our message kept, sealed while the app is open; each hand-over
 * signed over exactly what is sent under the message's own request ID, the same ID after no answer, a key set up again
 * and the same message sent again, a refusal no resend mends dropped; a check-in hands over too.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class ReceiverInboxTest {
    private val app: Context get() = RuntimeEnvironment.getApplication()
    private val listener get() = app.packageManager.getComponentEnabledSetting(ComponentName(app, SmsIn::class.java))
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
    fun theListenerFollowsTheServersAnswersAndEveryWipe() {
        assertFalse(listener == PackageManager.COMPONENT_ENABLED_STATE_ENABLED) // off from the install
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
        assertEquals(PackageManager.COMPONENT_ENABLED_STATE_ENABLED, listener)
        assertTrue(ReceiverInbox.on)
        ReceiverInbox.follow(app, emptyList())
        assertEquals(PackageManager.COMPONENT_ENABLED_STATE_DISABLED, listener)
        assertFalse(ReceiverInbox.on)
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("confirmed")))
        ReceiverChip.forget(app) // sign-out, another person, the erase
        assertEquals(PackageManager.COMPONENT_ENABLED_STATE_DISABLED, listener)
    }

    @Test
    fun onlyOurMessageIsKeptAndGoesWhenTheGrantGoes() {
        ReceiverInbox.follow(app, listOf(Grant.NumberReceiver("testing")))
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
