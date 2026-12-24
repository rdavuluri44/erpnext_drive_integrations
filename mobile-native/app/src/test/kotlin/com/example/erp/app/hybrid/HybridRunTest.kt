package com.example.erp.app.hybrid

import android.os.Looper
import android.content.Context
import com.example.erp.app.AppKey
import com.example.erp.app.AskFingerprint
import com.example.erp.app.KeyOutcome
import com.example.erp.app.SoftChip
import com.example.erp.core.Asserted
import com.example.erp.core.CreateRequest
import com.example.erp.core.Created
import com.example.erp.core.GetRequest
import com.example.erp.core.KeyScope
import com.example.erp.core.hybrid.Channel
import com.example.erp.core.hybrid.Hybrid
import com.example.erp.core.hybrid.HybridWords
import com.example.erp.core.hybrid.Noise
import java.io.DataInputStream
import java.io.InputStream
import java.io.OutputStream
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import java.time.Duration
import java.util.Base64
import java.util.Collections
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import org.junit.After
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/**
 * One sign-in on a computer on the phone's side ([HybridRun]) against a pretend relay on this computer and a simulated
 * computer (the core's own initiator): the whole sign-in, a request to make a key refused before any fingerprint, a refusal whose write failed still ending the sign-in, one
 * sign-in at a time and the gate opening again, Back during a stuck connect or a stalled write ending at once, the
 * connect's and the sign-in's hard time limits, not a code. The key, the Bluetooth advert and the clock are pretend;
 * the camera and the phone are never touched.
 *
 * Time limits: Robolectric's main looper belongs to the test thread, so JUnit's `timeout` (another thread) is not
 * used; instead every wait here is bounded ([waitFor] 10 s, the relay's socket 10 s, joins and latches 5-10 s).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class HybridRunTest {
    private val site = "login.example.org"
    private val scope = KeyScope.of(site)!!
    private val runs = mutableListOf<HybridRun>()

    @After
    fun stopAll() {
        runs.forEach { it.stop() }
        waitFor { true }
        com.example.erp.core.hybrid.Gate.leave() // a failed test must not leave the gate shut for the next
    }

    /** Lets the main thread run what was posted, until [done] holds (10 s at most). */
    private fun waitFor(done: () -> Boolean) {
        val until = System.currentTimeMillis() + 10_000
        while (System.currentTimeMillis() < until) {
            shadowOf(Looper.getMainLooper()).idle()
            if (done()) return
            Thread.sleep(20)
        }
        shadowOf(Looper.getMainLooper()).idle()
        assertTrue("waited 10 s", done())
    }

    // ---- the simulated computer ------------------------------------------------------------------------------

    private class Computer {
        val identity = Hybrid.newKeyPair()
        val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }
        private val ephemeral = Hybrid.newKeyPair()
        private lateinit var noise: Noise
        lateinit var channel: Channel

        /** The QR code's asked kind (key 5), or none. */
        var kind: String? = null

        /** The QR code, CBOR written by hand: map(2) {0: compressed point, 1: secret}, map(3) with 5: [kind]. */
        val qrText: String
            get() {
                val key = identity.public as ECPublicKey
                val x = Hybrid.uncompressed(key).copyOfRange(1, 33)
                val asked = kind?.let { byteArrayOf(5, (0x60 + it.length).toByte()) + it.toByteArray() } ?: ByteArray(0)
                val data = byteArrayOf(if (kind == null) 0xa2.toByte() else 0xa3.toByte(), 0, 0x58, 33, if (key.w.affineY.testBit(0)) 3 else 2) + x +
                    byteArrayOf(1, 0x50) + secret + asked
                val tail = intArrayOf(0, 3, 5, 8, 10, 13, 15)
                return "FIDO:/" + data.toList().chunked(7).joinToString("") { chunk ->
                    val n = java.nio.ByteBuffer.wrap((chunk + List(8 - chunk.size) { 0.toByte() }).toByteArray()).order(java.nio.ByteOrder.LITTLE_ENDIAN).long
                    n.toString().padStart(if (chunk.size == 7) 17 else tail[chunk.size], '0')
                }
            }

        fun hear(advert: ByteArray): ByteArray {
            val plain = Hybrid.readAdvert(Hybrid.eidKey(secret), advert)!!
            noise = Noise(identity.public as ECPublicKey, Hybrid.psk(secret, plain))
            return noise.start(ephemeral)
        }

        fun finish(answer: ByteArray) {
            channel = noise.finish(answer, ephemeral, identity.private)
        }
    }

    private fun text(s: String) = byteArrayOf((0x60 + s.length).toByte()) + s.toByteArray()

    /** getAssertion {1: rpId, 2: hash}. */
    private fun signRequest(rpId: String = site) = byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte(), 0xa2.toByte(), 1) + text(rpId) + byteArrayOf(2, 0x58, 32) + ByteArray(32) { 8 }

    /** makeCredential {1: hash, 2: {id}, 3: {id}, 4: [{alg: -7, type}]}. */
    private fun makeRequest() = byteArrayOf(1, Hybrid.CMD_MAKE_CREDENTIAL.toByte(), 0xa4.toByte(), 1, 0x58, 32) + ByteArray(32) { 6 } +
        byteArrayOf(2, 0xa1.toByte()) + text("id") + text(site) + byteArrayOf(3, 0xa1.toByte()) + text("id") + byteArrayOf(0x41, 5) +
        byteArrayOf(4, 0x81.toByte(), 0xa2.toByte()) + text("alg") + byteArrayOf(0x26) + text("type") + text("public-key")

    // ---- the pretend relay -----------------------------------------------------------------------------------

    private class Relay(val answers: Boolean = true) : AutoCloseable {
        val server = ServerSocket(0, 1, InetAddress.getLoopbackAddress())
        @Volatile
        var socket: Socket? = null
        lateinit var input: DataInputStream
        lateinit var output: OutputStream

        /** Accepts the phone and answers its upgrade (or never does, [answers] false). */
        fun accept() {
            server.soTimeout = 10_000 // no wait without a limit
            val s = server.accept().also { socket = it }
            s.soTimeout = 10_000
            input = DataInputStream(s.getInputStream())
            output = s.getOutputStream()
            val lines = mutableListOf<String>()
            val line = StringBuilder()
            while (true) {
                val c = input.read()
                if (c < 0) return
                if (c == '\n'.code) {
                    if (line.toString() == "\r") break
                    lines += line.toString().trimEnd('\r')
                    line.setLength(0)
                } else line.append(c.toChar())
            }
            if (!answers) return
            val key = lines.first { it.startsWith("Sec-WebSocket-Key: ") }.removePrefix("Sec-WebSocket-Key: ")
            val accept = Base64.getEncoder().encodeToString(MessageDigest.getInstance("SHA-1").digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").toByteArray()))
            output.write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: $accept\r\n" +
                "Sec-WebSocket-Protocol: fido.cable\r\nX-Cable-Routing-Id: 0a0b0c\r\n\r\n").toByteArray())
        }

        fun send(payload: ByteArray) {
            val head = if (payload.size < 126) byteArrayOf(0x82.toByte(), payload.size.toByte()) else byteArrayOf(0x82.toByte(), 126, (payload.size shr 8).toByte(), payload.size.toByte())
            output.write(head + payload)
            output.flush()
        }

        /** The next binary message from the phone, unmasked. */
        fun receive(): ByteArray {
            while (true) {
                val first = input.readUnsignedByte()
                val second = input.readUnsignedByte()
                val length = when (val low = second and 0x7f) {
                    126 -> input.readUnsignedShort()
                    127 -> input.readLong().toInt()
                    else -> low
                }
                val mask = ByteArray(4).also { input.readFully(it) }
                val payload = ByteArray(length).also { input.readFully(it) }
                if (first and 0x0f == 2) return ByteArray(length) { (payload[it].toInt() xor mask[it % 4].toInt()).toByte() }
            }
        }

        override fun close() {
            socket?.close()
            server.close()
        }
    }

    /**
     * The phone's socket as the run sees it, but once [stalled] is set every write blocks until the socket is cut (a
     * relay that stopped reading, with the send buffers full); [stalling] is counted down when a write first stalls.
     */
    private class Stalling(private val raw: Socket) : Socket() {
        @Volatile
        var stalled = false
        val stalling = CountDownLatch(1)

        /** Set: the next read ends with a fault that is not an IOException (a bug in the reading code). */
        @Volatile
        var faulty = false

        override fun getInputStream(): InputStream = object : InputStream() {
            private val real = raw.getInputStream()

            override fun read(): Int = real.read().also { check(!faulty) { "a pretend fault while reading" } }

            override fun read(b: ByteArray, off: Int, len: Int): Int = real.read(b, off, len).also { check(!faulty) { "a pretend fault while reading" } }
        }

        override fun getOutputStream(): OutputStream = object : OutputStream() {
            private val real = raw.getOutputStream()

            override fun write(b: Int) = write(byteArrayOf(b.toByte()), 0, 1)

            override fun write(b: ByteArray, off: Int, len: Int) {
                if (stalled) {
                    stalling.countDown()
                    val until = System.currentTimeMillis() + 15_000 // never without a limit
                    while (!raw.isClosed && System.currentTimeMillis() < until) Thread.sleep(20)
                    throw SocketException("the socket was cut during a stalled write")
                }
                real.write(b, off, len)
            }

            override fun flush() = real.flush()
        }

        override fun setSoTimeout(timeout: Int) = raw.setSoTimeout(timeout)

        override fun close() = raw.close()

        override fun isClosed(): Boolean = raw.isClosed
    }

    private class Pretend(val relay: Relay, val faultyConnect: Boolean = false) {
        val states: MutableList<RunState> = Collections.synchronizedList(mutableListOf())
        @Volatile
        var advert: ByteArray? = null
        @Volatile
        var raw: Socket? = null
        @Volatile
        var socket: Stalling? = null
        @Volatile
        var clock = 1_000L // the phone's steady clock, in ms; the tests move it
        @Volatile
        var promptsClosed = 0
        @Volatile
        var fingerprintsAsked = 0
        var holdSign = false // the sign-in question stays open until the test answers [signDone]
        var signDone: ((KeyOutcome<Asserted>) -> Unit)? = null
        val parts = RunParts(
            sign = { _: GetRequest, done ->
                fingerprintsAsked++
                if (holdSign) signDone = done else done(KeyOutcome.Done(Asserted(ByteArray(16) { 4 }, null, ByteArray(37), byteArrayOf(9), byteArrayOf(2))))
            },
            relay = { raw, path ->
                check(!faultyConnect) { "a pretend fault while connecting" }
                raw.connect(InetSocketAddress(InetAddress.getLoopbackAddress(), relay.server.localPort), 5_000)
                this.raw = raw
                RelaySocket.open(Stalling(raw).also { socket = it }, "relay.test", path)
            },
            announce = { data, _ -> advert = data; {} },
            closePrompt = { promptsClosed++ },
            now = { clock },
        )

        fun ended(): RunState.Ended? = states.toList().filterIsInstance<RunState.Ended>().firstOrNull()
    }

    private fun start(computer: Computer, pretend: Pretend, parts: RunParts = pretend.parts): HybridRun? =
        HybridRun.start(scope, computer.qrText, parts) { pretend.states += it }?.also { runs += it }

    /** Up to the agreed channel: the relay answers, the computer hears the advert and shakes hands. */
    private fun connected(computer: Computer, pretend: Pretend, parts: RunParts = pretend.parts) {
        val accepted = Thread { pretend.relay.accept() }.apply { isDaemon = true }.also { it.start() }
        assertNotNull(start(computer, pretend, parts))
        accepted.join(5_000)
        waitFor { pretend.advert != null }
        pretend.relay.send(computer.hear(pretend.advert!!))
        computer.finish(pretend.relay.receive())
        computer.channel.open(pretend.relay.receive()) // the post-handshake message
    }

    @Test
    fun aWholeSignInEndsDoneAfterTheComputersShutdown() {
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            connected(computer, pretend)
            relay.send(computer.channel.seal(signRequest()))
            // The fingerprint question runs on the main thread: let it run before reading the answer.
            waitFor { RunState.Answered in pretend.states }
            val answer = computer.channel.open(relay.receive())
            assertEquals(1, answer[0].toInt())
            assertEquals(Hybrid.STATUS_OK, answer[1].toInt())
            relay.send(computer.channel.seal(byteArrayOf(Hybrid.FRAME_SHUTDOWN.toByte())))
            waitFor { pretend.ended() != null }
            assertTrue(pretend.ended()!!.done)
            assertEquals(HybridWords.SIGNED, pretend.ended()!!.sentence)
            assertEquals(1, pretend.fingerprintsAsked)
        }
    }

    @Test
    fun aRequestToMakeAKeyIsRefusedBeforeAnyFingerprintAndEndsTheSignIn() { // B1, H11
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            connected(computer, pretend)
            relay.send(computer.channel.seal(makeRequest()))
            // The computer gets CTAP "invalid command" (0x01), nothing else.
            assertArrayEquals(byteArrayOf(Hybrid.FRAME_CTAP.toByte(), Hybrid.STATUS_INVALID_COMMAND.toByte()), computer.channel.open(relay.receive()))
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.NO_NEW_KEY, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
            assertEquals("no fingerprint asked", 0, pretend.fingerprintsAsked)
            assertFalse(RunState.Fingerprint in pretend.states)
            assertTrue(pretend.raw!!.isClosed)
        }
        Relay(answers = false).use { other -> // the gate is open: a second sign-in starts
            val second = Pretend(other)
            Thread { other.accept() }.apply { isDaemon = true }.start()
            assertNotNull(start(Computer(), second))
        }
    }

    @Test
    fun aRefusalWhoseWriteFailsStillEndsTheSignInAndOpensTheGate() { // B1
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            connected(computer, pretend)
            pretend.raw!!.shutdownOutput() // the tunnel dies before the refusal can be written
            relay.send(computer.channel.seal(signRequest(rpId = "other.example.org"))) // H10: refused without a fingerprint
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.NOT_OUR_SITE, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
            assertTrue(pretend.raw!!.isClosed)
        }
        // The gate is open: a second sign-in starts (before the fix it stayed shut until the app restarted).
        Relay(answers = false).use { other ->
            val second = Pretend(other)
            Thread { other.accept() }.apply { isDaemon = true }.start()
            assertNotNull(start(Computer(), second))
            assertNull(second.ended())
        }
    }

    @Test
    fun aFaultWhileConnectingEndsTheSignInAndOpensTheGate() {
        Relay().use { relay ->
            val pretend = Pretend(relay, faultyConnect = true) // not an IOException: without its catch the thread dies and nothing ends
            assertNotNull(start(Computer(), pretend))
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.FAULT, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
        }
        Relay(answers = false).use { other -> // the gate is open: a second sign-in starts
            val second = Pretend(other)
            Thread { other.accept() }.apply { isDaemon = true }.start()
            assertNotNull(start(Computer(), second))
            assertNull(second.ended())
        }
    }

    @Test
    fun aFaultWhileReadingEndsTheSignIn() {
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            connected(computer, pretend)
            pretend.socket!!.faulty = true
            relay.send(byteArrayOf(1)) // wakes the reading thread, whose read then faults
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.FAULT, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
            assertTrue(pretend.raw!!.isClosed)
        }
    }

    /** Up to the open fingerprint question of a sign-in (get-assertion) request. */
    private fun asking(computer: Computer, pretend: Pretend) {
        connected(computer, pretend)
        pretend.holdSign = true
        pretend.relay.send(computer.channel.seal(signRequest()))
        waitFor { pretend.signDone != null }
    }

    @Test
    fun backClosesAnOpenSignInQuestion() {
        Relay().use { relay ->
            val pretend = Pretend(relay)
            asking(Computer(), pretend)
            runs.last().stop()
            waitFor { pretend.ended() != null }
            assertEquals(1, pretend.promptsClosed)
            assertEquals(HybridWords.CANCELLED, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
        }
    }

    @Test
    fun theSessionLimitClosesAnOpenSignInQuestion() {
        Relay().use { relay ->
            val pretend = Pretend(relay)
            asking(Computer(), pretend)
            pretend.clock += Hybrid.SESSION_MS // the question itself has no limit; the whole sign-in has
            waitFor { pretend.ended() != null }
            assertEquals(1, pretend.promptsClosed)
            assertEquals(HybridWords.TOO_SLOW, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
        }
    }

    @Test
    fun theConnectHasItsTimeLimitThroughTheRun() { // S2: the 20 s connect
        Relay(answers = false).use { relay -> // the relay takes the connection and never answers its upgrade
            val pretend = Pretend(relay)
            val accepted = Thread { relay.accept() }.apply { isDaemon = true }.also { it.start() }
            assertNotNull(start(Computer(), pretend))
            accepted.join(5_000)
            waitFor { pretend.raw != null }
            pretend.clock += Hybrid.CONNECT_MS - 1
            Thread.sleep(1_500) // more than one of the session's checks
            shadowOf(Looper.getMainLooper()).idle()
            assertNull(pretend.ended())
            pretend.clock += 1
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.TOO_SLOW, pretend.ended()!!.sentence)
            assertTrue("the stuck connect was cut", pretend.raw!!.isClosed)
        }
    }

    /** Up to a write that stalls: the relay stopped reading while the phone answers its getInfo. */
    private fun stalled(computer: Computer, pretend: Pretend) {
        connected(computer, pretend)
        pretend.socket!!.stalled = true
        pretend.relay.send(computer.channel.seal(byteArrayOf(Hybrid.FRAME_CTAP.toByte(), Hybrid.CMD_GET_INFO.toByte())))
        assertTrue("the write stalled", pretend.socket!!.stalling.await(10, TimeUnit.SECONDS))
    }

    @Test
    fun backCutsAStalledWriteWithinASecond() { // S2
        Relay().use { relay ->
            val pretend = Pretend(relay)
            stalled(Computer(), pretend)
            runs.last().stop()
            shadowOf(Looper.getMainLooper()).idle()
            assertNull(pretend.ended()) // the worker is held by the write; Back waits its one second
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1_000))
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.CANCELLED, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
            assertTrue(pretend.raw!!.isClosed)
        }
    }

    @Test
    fun theHardEndCutsAStalledWrite() { // S2: the sign-in's last limit, whatever the worker is doing
        Relay().use { relay ->
            val pretend = Pretend(relay)
            stalled(Computer(), pretend)
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(Hybrid.SESSION_MS + Hybrid.AFTER_ANSWER_MS - 1))
            assertNull(pretend.ended())
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(1))
            waitFor { pretend.ended() != null }
            assertEquals(HybridWords.TOO_SLOW, pretend.ended()!!.sentence)
            assertFalse(pretend.ended()!!.done)
            assertTrue(pretend.raw!!.isClosed)
        }
    }

    @Test
    fun oneSignInAtATimeBackEndsAStuckConnectAtOnceAndTheGateOpensAgain() {
        Relay(answers = false).use { relay -> // the relay takes the connection and never answers its upgrade
            val first = Pretend(relay)
            val accepted = Thread { relay.accept() }.apply { isDaemon = true }.also { it.start() }
            val run = start(Computer(), first)
            assertNotNull(run)
            accepted.join(5_000)
            // A second code while the first is open: refused, the first goes on.
            val second = Pretend(relay)
            assertNull(start(Computer(), second))
            waitFor { second.ended() != null }
            assertEquals(HybridWords.BUSY, second.ended()!!.sentence)
            assertNull(first.ended())
            // Back: ended within a second or two, not after the connect's own time limit.
            val asked = System.currentTimeMillis()
            run!!.stop()
            waitFor { first.ended() != null }
            assertTrue("Back took ${System.currentTimeMillis() - asked} ms", System.currentTimeMillis() - asked < 3_000)
            assertEquals(HybridWords.CANCELLED, first.ended()!!.sentence)
            // The gate is open again for a new code.
            Relay(answers = false).use { other ->
                val third = Pretend(other)
                Thread { other.accept() }.apply { isDaemon = true }.start()
                assertNotNull(start(Computer(), third))
            }
        }
    }

    /**
     * The owner's P173 counter (AppKey PK34): the route signs with the app's real key ([RunParts] made from an [AppKey], here on
     * a software chip), so a computer's sign-in carries an even counter above 0, read by the computer in the answer's
     * authenticator data (bytes 33-36, big-endian). A tablet never gets here: the route is not offered on one
     * ([HybridRoute.why], K15c).
     */
    @Test
    fun aComputerSignInUsesAnEvenCounter() {
        val app = RuntimeEnvironment.getApplication()
        app.getSharedPreferences(AppKey.FILE, Context.MODE_PRIVATE).edit().clear().commit()
        java.io.File(app.noBackupFilesDir, AppKey.COUNTERS).delete()
        val key = AppKey(app, SoftChip(), lockReady = { true }, owner = { null }, scope = { scope })
        val touch: AskFingerprint = { _, signature, done, onMatch -> done(onMatch(signature)) }
        var made: KeyOutcome<Created>? = null
        key.makeCredential(CreateRequest.own(scope, site, "https://$site", ByteArray(32) { 1 }, byteArrayOf(1), listOf(-7L), emptyList())!!, touch) { made = it }
        assertTrue(key.confirmed((made as KeyOutcome.Done).value.credentialId))
        Relay().use { relay ->
            val computer = Computer()
            val pretend = Pretend(relay)
            val parts = RunParts(key, touch, relay = pretend.parts.relay, announce = pretend.parts.announce, now = pretend.parts.now)
            connected(computer, pretend, parts)
            relay.send(computer.channel.seal(signRequest()))
            waitFor { RunState.Answered in pretend.states }
            val answer = computer.channel.open(relay.receive())
            // The answer is a CTAP map; key 2 is the 37-byte authenticator data: 0x02, then a byte string of 37 (0x58 0x25).
            val at = answer.toList().windowed(3).indexOf(listOf(2.toByte(), 0x58.toByte(), 37.toByte()))
            assertTrue("authenticator data in the answer", at > 0)
            val counter = ByteBuffer.wrap(answer, at + 3 + 33, 4).int.toLong() and 0xffffffffL
            assertEquals("the first even number above the start", 2L, counter)
        }
    }

    /** Parts that count what a run touches; nothing here connects anywhere. */
    private class Counting(clock: () -> Long = { 1_000L }, threads: Boolean = true, relayWaits: Boolean = false, startError: Throwable? = null) {
        val states: MutableList<RunState> = Collections.synchronizedList(mutableListOf())
        @Volatile
        var relays = 0
        @Volatile
        var adverts = 0
        val parts = RunParts(
            sign = { _: GetRequest, _ -> error("no fingerprint is asked here") },
            relay = { _, _ ->
                relays++
                if (relayWaits) Thread.sleep(5_000) // a relay that has not answered yet: the run stays open
                throw java.io.IOException("no relay in this test")
            },
            announce = { _, _ -> adverts++; {} },
            now = clock,
            startThread = { work, name ->
                startError?.let { throw it }
                check(threads) { "a pretend fault starting a thread" }
                Thread(work, name).apply { isDaemon = true }.start()
            },
        )

        fun ended() = states.filterIsInstance<RunState.Ended>().lastOrNull()
    }

    @Test
    fun aCodeAskingToMakeAKeyIsRefusedBeforeTheRelayOrTheAdvert() { // H24, owner's K11 review point 3
        val counting = Counting()
        val maker = Computer().apply { kind = "mc" }
        assertNull(HybridRun.start(scope, maker.qrText, counting.parts) { counting.states += it })
        val only = counting.states.single() as RunState.Ended // no "Connecting" first
        assertEquals(HybridWords.NO_NEW_KEY, only.sentence)
        assertFalse(only.done)
        Thread.sleep(200)
        assertEquals(0, counting.relays)
        assertEquals(0, counting.adverts)
        // The gate stayed open, and "ga" or no kind is a sign-in.
        for (kind in listOf("ga", null)) {
            val signIn = Counting()
            val run = HybridRun.start(scope, Computer().apply { this.kind = kind }.qrText, signIn.parts) { signIn.states += it }
            assertNotNull(run)
            runs += run!!
            assertEquals(RunState.Connecting, signIn.states.first())
            waitFor { signIn.ended() != null } // the pretend relay refuses: the run ends and the gate opens
        }
    }

    @Test
    fun aFaultWhileStartingOpensTheGateAgain() { // owner's K11 review: try/finally around starting
        val broken = Counting(clock = { error("a pretend fault while starting") })
        assertNull(HybridRun.start(scope, Computer().qrText, broken.parts) { broken.states += it })
        assertEquals(HybridWords.FAULT, broken.ended()!!.sentence)
        assertFalse(broken.ended()!!.done)
        assertEquals(0, broken.relays)
        // The gate is open: the next sign-in starts.
        val next = Counting()
        val run = HybridRun.start(scope, Computer().qrText, next.parts) { next.states += it }
        assertNotNull(run)
        runs += run!!
        assertEquals(RunState.Connecting, next.states.first())
    }

    @Test
    fun aFaultInsideBeginAbandonsTheRunAndOpensTheGate() { // Opus review of b130: the abandon path itself
        var clock = 1_000L // the broken run's own clock, moved below
        val broken = Counting(clock = { clock }, threads = false) // begin() has scheduled its checks when the connect thread fails to start
        assertNull(HybridRun.start(scope, Computer().qrText, broken.parts) { broken.states += it })
        assertEquals(HybridWords.FAULT, broken.ended()!!.sentence)
        // Past every time limit of the broken run: were its checks still scheduled (abandon() broken), it would end
        // with "did not answer in time" and open the gate under the newer sign-in.
        clock += Hybrid.SESSION_MS + Hybrid.CONNECT_MS
        val before = broken.states.size
        val next = Counting(relayWaits = true)
        val run = HybridRun.start(scope, Computer().qrText, next.parts) { next.states += it }
        assertNotNull("the gate is open again", run)
        runs += run!!
        // The abandoned run's checks never run again: nothing of it ends later and opens the newer sign-in's gate.
        Thread.sleep(2_500)
        shadowOf(Looper.getMainLooper()).idle()
        assertEquals(before, broken.states.size)
        assertNull("the newer sign-in is still open", next.ended())
        assertEquals(HybridWords.BUSY, com.example.erp.core.hybrid.Gate.enter(com.example.erp.core.hybrid.Hybrid.parseQr(Computer().qrText)))
    }

    @Test
    fun outOfMemoryWhileStartingOpensTheGateAndIsThrownOn() { // Opus review of P322: Thread.start() without resources
        val broken = Counting(startError = OutOfMemoryError("a pretend thread that cannot start"))
        val qr = com.example.erp.core.hybrid.Hybrid.parseQr(Computer().qrText)
        val thrown = runCatching { HybridRun.start(scope, qr, broken.parts) { broken.states += it } }.exceptionOrNull()
        assertTrue("the error is not swallowed", thrown is OutOfMemoryError)
        assertTrue("the code's secret is wiped", qr.secret.all { it == 0.toByte() })
        assertTrue("no end is posted for an Error", broken.states.none { it is RunState.Ended })
        val next = Counting(relayWaits = true)
        val run = HybridRun.start(scope, Computer().qrText, next.parts) { next.states += it }
        assertNotNull("the gate is open again", run)
        runs += run!!
    }

    @Test
    fun startRefusesWhileTheRouteIsOff() { // owner's agent, review of P322: start() checks the switch, not only the screen
        assertFalse(HybridRoute.ON)
        val activity = org.robolectric.Robolectric.buildActivity(androidx.fragment.app.FragmentActivity::class.java).setup().get()
        val states = mutableListOf<RunState>()
        assertNull(HybridRun.start(activity, scope, Computer().qrText) { states += it })
        assertEquals(com.example.erp.app.COMPUTER_LATER, (states.single() as RunState.Ended).sentence)
    }

    @Test
    fun theRouteIsOffUnlessTheBuildSwitchesItOn() { // owner's K11 review point 1: a per-build setting, off by default
        assertEquals(com.example.erp.app.BuildConfig.QR_ROUTE, HybridRoute.ON)
        assertFalse("tests run on a build without -PerpQrRoute=on", com.example.erp.app.BuildConfig.QR_ROUTE)
    }

    @Test
    fun anythingButASignInCodeEndsAtOnce() {
        Relay().use { relay ->
            val pretend = Pretend(relay)
            assertNull(HybridRun.start(scope, "https-free text", pretend.parts) { pretend.states += it })
            assertEquals(HybridWords.NOT_A_CODE, pretend.ended()!!.sentence)
        }
    }
}
