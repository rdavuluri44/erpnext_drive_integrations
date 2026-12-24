package com.example.erp.core.hybrid

import com.example.erp.core.Asserted
import com.example.erp.core.KeyScope
import java.security.GeneralSecurityException
import java.security.SecureRandom

/** The plain sentences of the own QR route (path table in [Hybrid]). Never a site, a name or a number of the computer's. */
object HybridWords {
    const val NOT_A_CODE = "This is not a computer's sign-in code. On the computer, choose to sign in with a phone, then scan the code it shows."
    const val USED = "This code was already used. Ask the computer for a new code."
    const val BUSY = "Another computer sign-in is already open on this phone. Finish or close it first."
    const val NO_RELAY = "The phone could not reach the sign-in relay. Check the internet connection, then try again with a new code."
    const val STRANGER = "The computer did not prove that it is the one next to you showing the code. Nothing was signed."
    const val DAMAGED = "A damaged message arrived, so the sign-in was stopped. Nothing was signed."
    const val NOT_OUR_SITE = "The computer asked for a site this app does not sign in to. Nothing was signed."
    const val BAD_REQUEST = "The computer's request could not be read, so nothing was signed. Try again with a new code."
    const val COMPUTER_ENDED = "The computer ended the sign-in. Nothing was signed."
    const val TOO_SLOW = "The computer did not answer in time. Start again on the computer and scan its new code."
    const val CANCELLED = "Cancelled. Nothing was signed."
    const val NO_KEY = "This phone holds no sign-in key for this service. Ask your admin how to set up your key on this phone."
    const val SIGNED = "Done. Your answer went to the computer: finish there."
    const val FAULT = "Something went wrong on this phone, so the sign-in was stopped. Try again with a new code."
    const val NO_NEW_KEY = "The computer asked to make a new key. This phone does not make keys for a computer. Nothing was signed."
    const val BLUETOOTH_OFF = "Switch Bluetooth on, then try again."
    const val NO_BLUETOOTH = "This phone cannot announce itself over Bluetooth, so it cannot sign in on a computer."
    const val BLUETOOTH_REFUSED = "Bluetooth is not allowed for this app, so the computer cannot find the phone. Allow \"Nearby devices\" in the app's settings."
    const val ADVERT_FAILED = "This phone could not announce itself over Bluetooth. Switch Bluetooth off and on, then try again with a new code."
}

/** What the computer asks the person to do with their key: only a sign-in ([Sign]; no key is made, H11). Only after H10-H12 passed. */
sealed interface Ask {
    class Sign(val rpId: String, val clientDataHash: ByteArray, val allowed: List<ByteArray>) : Ask
}

/** How the app answered an [Ask]. */
sealed interface Answer {
    class Signed(val asserted: Asserted) : Answer

    /** No key ([Hybrid.STATUS_NO_CREDENTIALS]), cancelled, the chip: the CTAP [status] and the person's [sentence]. */
    class Refused(val status: Int, val sentence: String) : Answer
}

/** How a sign-in ended: [done] when an answer went to the computer. */
class End(val sentence: String, val done: Boolean)

/**
 * What the app does next: [send] these to the relay, start the Bluetooth [advert], ask the person ([ask]), end
 * ([end]: stop the advert and close the tunnel). [note] is the one line for the phone's log: types and numbers only.
 */
class Out(val send: List<ByteArray> = emptyList(), val advert: ByteArray? = null, val ask: Ask? = null, val end: End? = null, val note: String? = null, val answer: Boolean = false)

/**
 * One sign-in on a computer, from the read QR code to the end, as a state machine over bytes: the app moves the bytes
 * (relay, Bluetooth) and asks the fingerprint; every decision is here (path table in [Hybrid]). [scope] is this
 * deployment's own sign-in host and the owner's AAGUID: the only relying party answered (H10). Times are the phone's steady
 * clock in ms.
 * Not thread-safe: the app calls it under one lock.
 */
class Session(private val qr: Hybrid.Qr, private val scope: KeyScope, now: Long, private val random: SecureRandom = SecureRandom()) {
    enum class Phase { CONNECTING, ANNOUNCING, CONNECTED, ASKING, ANSWERED, ENDED }

    var phase = Phase.CONNECTING
        private set
    private val started = now
    private var since = now
    private var noise: Noise? = null
    private var channel: Channel? = null
    private var messages = 0
    private var asked = false
    private var answering = false

    /** How the sign-in ended, once it has: kept, so an end whose message could not be delivered is never lost. */
    var ending: End? = null
        private set
    private val aaguid = scope.aaguid

    val tunnelPath: String = qr.secret.let { secret -> Hybrid.tunnelPath(secret).also { secret.fill(0) } }

    /** H4: the relay opened the tunnel and named its routing ID (null: none, or not 3 bytes). */
    fun opened(routing: ByteArray?, now: Long): Out {
        if (phase != Phase.CONNECTING) return end(HybridWords.DAMAGED, "relay opened twice")
        if (routing == null || routing.size != 3) return end(HybridWords.NO_RELAY, "relay gave no routing ID")
        val plaintext = Hybrid.advertPlaintext(ByteArray(10).also { random.nextBytes(it) }, routing)
        val secret = qr.secret
        val psk = Hybrid.psk(secret, plaintext)
        val eid = Hybrid.eidKey(secret)
        try {
            noise = Noise(qr.peerKey, psk)
            move(Phase.ANNOUNCING, now)
            return Out(advert = Hybrid.advert(eid, plaintext), note = "relay connected; announcing")
        } finally {
            secret.fill(0) // L3: no copy of the code's secret or a key from it is left behind
            psk.fill(0)
            eid.fill(0)
        }
    }

    /** One message from the relay. */
    fun received(message: ByteArray, now: Long): Out {
        if (phase == Phase.ENDED) return Out()
        if (++messages > Hybrid.MAX_MESSAGES || message.size > Hybrid.MAX_MESSAGE_BYTES) return end(HybridWords.DAMAGED, "too many or too large messages")
        val open = channel
        if (open == null) {
            if (phase != Phase.ANNOUNCING) return end(HybridWords.DAMAGED, "a message before the tunnel")
            val (answer, made) = try {
                noise!!.respond(message, qr.peerKey)
            } catch (e: GeneralSecurityException) {
                return end(HybridWords.STRANGER, "handshake refused")
            } catch (e: IllegalArgumentException) {
                return end(HybridWords.STRANGER, "handshake refused")
            }
            noise?.wipe()
            noise = null
            channel = made
            move(Phase.CONNECTED, now)
            return Out(send = listOf(answer, made.seal(Hybrid.greeting(aaguid))), note = "channel agreed")
        }
        val frame = try {
            open.open(message)
        } catch (e: GeneralSecurityException) {
            return end(HybridWords.DAMAGED, "a frame did not open")
        } catch (e: IllegalArgumentException) {
            return end(HybridWords.DAMAGED, "a frame did not open")
        }
        if (frame.isEmpty()) return end(HybridWords.DAMAGED, "an empty frame")
        val type = frame[0].toInt() and 0xff
        return when (type) {
            Hybrid.FRAME_SHUTDOWN -> if (phase == Phase.ANSWERED) end(HybridWords.SIGNED, "shutdown", done = true) else end(HybridWords.COMPUTER_ENDED, "shutdown before the answer")
            Hybrid.FRAME_CTAP -> if (frame.size < 2) end(HybridWords.DAMAGED, "a CTAP frame without a command") else request(open, frame[1].toInt() and 0xff, frame.copyOfRange(2, frame.size), now)
            else -> Out(note = "frame type $type ignored") // H16: update (2) and anything newer; no linking is offered
        }
    }

    private fun request(open: Channel, command: Int, parameters: ByteArray, now: Long): Out {
        val note = "frame type 1, command $command"
        if (command == Hybrid.CMD_GET_INFO) return Out(send = listOf(reply(open, byteArrayOf(Hybrid.STATUS_OK.toByte()) + Hybrid.info(aaguid))), note = note)
        // H11: no key is ever made on this route: "invalid command" before anything is read or asked, and the end (after
        // the answer still done, H18).
        if (command == Hybrid.CMD_MAKE_CREDENTIAL) {
            val no = reply(open, byteArrayOf(Hybrid.STATUS_INVALID_COMMAND.toByte()))
            return failed(HybridWords.NO_NEW_KEY, "$note, refused: no key is made here").let { Out(send = listOf(no), end = it.end, note = it.note) }
        }
        if (command != Hybrid.CMD_GET_ASSERTION) {
            return Out(send = listOf(reply(open, byteArrayOf(Hybrid.STATUS_INVALID_COMMAND.toByte()))), note = "$note, unknown") // H15
        }
        if (asked) return Out(send = listOf(reply(open, byteArrayOf(Hybrid.STATUS_OPERATION_DENIED.toByte()))), note = "$note, a second request refused") // H14
        val ask = try {
            Ctap.sign(parameters)
        } catch (e: Ctap.Refused) {
            val words = if (e.status == Hybrid.STATUS_NO_CREDENTIALS) HybridWords.NO_KEY else HybridWords.BAD_REQUEST
            return refuse(open, e.status, words, "$note, request refused (status ${e.status})")
        }
        // H10; the request type checks it again (`fromHybrid`).
        if (ask.rpId != scope.rpId) return refuse(open, Hybrid.STATUS_OPERATION_DENIED, HybridWords.NOT_OUR_SITE, "$note, another site")
        asked = true
        move(Phase.ASKING, now)
        return Out(ask = ask, note = note)
    }

    /**
     * H13, H19: the person's answer to the one [Ask]. A signed answer counts as given only once the app sent it
     * ([sent]); until then the sign-in is still asking, so a failed send ends it as not answered.
     */
    fun answered(answer: Answer, now: Long): Out {
        val open = channel
        if (phase != Phase.ASKING || answering || open == null) return Out(note = "an answer after the end, not sent")
        return when (answer) {
            is Answer.Signed -> {
                answering = true
                Out(send = listOf(reply(open, Hybrid.signInAnswer(answer.asserted))), note = "answer written", answer = true)
            }
            is Answer.Refused -> refuse(open, answer.status, answer.sentence, "refused (status ${answer.status})")
        }
    }

    /** The answer of [answered] left the phone: from now on the computer has it (H18). */
    fun sent(now: Long): Out {
        if (phase != Phase.ASKING || !answering) return Out()
        move(Phase.ANSWERED, now)
        return Out(note = "answer sent")
    }

    /** H18: the relay closed the tunnel. */
    fun closed(): Out = when (phase) {
        Phase.ENDED -> Out()
        Phase.ANSWERED -> end(HybridWords.SIGNED, "relay closed after the answer", done = true)
        Phase.CONNECTING -> end(HybridWords.NO_RELAY, "relay closed")
        else -> end(HybridWords.COMPUTER_ENDED, "relay closed")
    }

    /** H20: called about once a second; ends a sign-in whose time ran out. */
    fun check(now: Long): Out {
        val limit = when (phase) {
            Phase.ENDED -> return Out()
            Phase.CONNECTING -> Hybrid.CONNECT_MS
            Phase.ANNOUNCING -> Hybrid.HANDSHAKE_MS
            Phase.CONNECTED -> Hybrid.REQUEST_MS
            Phase.ASKING -> Long.MAX_VALUE
            // H18: the computer has the answer; only the short wait for its shutdown is left.
            Phase.ANSWERED -> return if (now - since >= Hybrid.AFTER_ANSWER_MS) end(HybridWords.SIGNED, "no shutdown after the answer", done = true) else Out()
        }
        if (now - since >= limit || now - started >= Hybrid.SESSION_MS) return end(HybridWords.TOO_SLOW, "time limit in ${phase.name.lowercase()}")
        return Out()
    }

    /** The person left the screen. */
    fun stop(): Out = failed(HybridWords.CANCELLED, "left by the person")

    /** Something on the phone failed (the Bluetooth advert): ended with [sentence]. After the answer it is done (H18). */
    fun failed(sentence: String, note: String): Out = when (phase) {
        Phase.ENDED -> Out()
        Phase.ANSWERED -> end(HybridWords.SIGNED, "$note after the answer", done = true)
        else -> end(sentence, note)
    }

    private fun reply(open: Channel, answer: ByteArray) = open.seal(byteArrayOf(Hybrid.FRAME_CTAP.toByte()) + answer)

    /** The refusal is sealed before [end] wipes the channel's keys. */
    private fun refuse(open: Channel, status: Int, sentence: String, note: String): Out {
        val no = reply(open, byteArrayOf(status.toByte()))
        return end(sentence, note).let { Out(send = listOf(no), end = it.end, note = it.note) }
    }

    private fun move(next: Phase, now: Long) {
        phase = next
        since = now
    }

    /** L3: the end wipes the code's secret, the handshake's keys and the channel's keys; nothing is sealed after it. */
    private fun end(sentence: String, note: String, done: Boolean = false): Out {
        phase = Phase.ENDED
        channel?.wipe()
        channel = null
        noise?.wipe()
        noise = null
        qr.wipe()
        return End(sentence, done).let { ending = it; Out(end = it, note = note) }
    }
}

/** CTAP2 requests read strictly (H12): a missing or wrong field is a [Refused] with its CTAP status. */
internal object Ctap {
    class Refused(val status: Int) : Exception()

    private fun map(parameters: ByteArray): Map<*, *> = try {
        CborIn.decode(parameters) as? Map<*, *>
    } catch (e: IllegalArgumentException) {
        null
    } ?: throw Refused(Hybrid.STATUS_INVALID_CBOR)

    private inline fun <reified T> need(value: Any?): T = when (value) {
        null -> throw Refused(Hybrid.STATUS_MISSING_PARAMETER)
        is T -> value
        else -> throw Refused(Hybrid.STATUS_INVALID_CBOR)
    }

    private fun hash(value: Any?): ByteArray = need<ByteArray>(value).also { if (it.size != 32) throw Refused(Hybrid.STATUS_INVALID_CBOR) }

    /**
     * A list of credential descriptors ({id, type}); absent is empty. L2: an entry of another type than "public-key" is
     * skipped (the standard: unknown types are ignored); a list with entries none of which is a "public-key" one is
     * "no credentials", never read as "any key".
     */
    private fun ids(value: Any?): List<ByteArray> {
        if (value == null) return emptyList()
        val items = need<List<*>>(value)
        val ids = items.mapNotNull { item ->
            val entry = need<Map<*, *>>(item)
            if (need<String>(entry["type"]) != "public-key") return@mapNotNull null
            need<ByteArray>(entry["id"]).also { if (it.size !in 1..1023) throw Refused(Hybrid.STATUS_INVALID_CBOR) }
        }
        if (ids.isEmpty() && items.isNotEmpty()) throw Refused(Hybrid.STATUS_NO_CREDENTIALS)
        return ids
    }

    /** getAssertion: 1 rpId, 2 clientDataHash, 3 allowList, 5 options. S2: "up" false (no presence check) is refused. */
    fun sign(parameters: ByteArray): Ask.Sign {
        val map = map(parameters)
        val options = map[5L]?.let { need<Map<*, *>>(it) }
        if (options != null && options["up"] != null && need<Boolean>(options["up"]) == false) throw Refused(Hybrid.STATUS_INVALID_OPTION)
        return Ask.Sign(need(map[1L]), hash(map[2L]), ids(map[3L]))
    }
}

/**
 * H2, H3: one sign-in at a time on this phone, and a code only once in this app run (only a hash of each used code is
 * kept, in memory; the last 64).
 */
object Gate {
    private var open = false
    private val used = ArrayDeque<String>()

    /** Null when this code may start; else the refusal's sentence. */
    @Synchronized
    fun enter(qr: Hybrid.Qr): String? {
        if (open) return HybridWords.BUSY
        if (qr.fingerprint in used) return HybridWords.USED
        used.addLast(qr.fingerprint)
        if (used.size > 64) used.removeFirst()
        open = true
        return null
    }

    @Synchronized
    fun leave() {
        open = false
    }
}
