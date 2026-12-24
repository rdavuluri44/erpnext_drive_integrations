package com.example.erp.core.hybrid

import com.example.erp.core.Asserted
import com.example.erp.core.Cbor
import com.example.erp.core.KeyScope
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.KeyPair
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertSame
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** The own QR route: the owner's trial's `HybridTest`, ported, and one test per row H1-H23 of the path table in [Hybrid]. */
class HybridTest {
    private fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }
    private fun unhex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    /** The computer's side of the QR encoding, written independently of the decoder under test (the trial's). */
    private fun bytesToDigits(data: ByteArray): String {
        val tail = intArrayOf(0, 3, 5, 8, 10, 13, 15)
        return data.toList().chunked(7).joinToString("") { chunk ->
            val number = ByteBuffer.wrap((chunk + List(8 - chunk.size) { 0.toByte() }).toByteArray()).order(ByteOrder.LITTLE_ENDIAN).long
            number.toString().padStart(if (chunk.size == 7) 17 else tail[chunk.size], '0')
        }
    }

    private fun compressed(key: ECPublicKey) = byteArrayOf(if (key.w.affineY.testBit(0)) 3 else 2) + Hybrid.uncompressed(key).copyOfRange(1, 33)

    private val site = "login.example.org"
    private val scope = KeyScope.of(site)!!
    private val aaguid = scope.aaguid

    /**
     * A simulated computer: makes a QR code, hears the phone's advert, runs the handshake and sends CTAP requests,
     * as the computer's browser does (CTAP 2.2 section 11.5).
     */
    private inner class Computer {
        val identity: KeyPair = Hybrid.newKeyPair()
        val secret = ByteArray(16).also { SecureRandom().nextBytes(it) }
        val qrText = "FIDO:/" + bytesToDigits(Cbor.encode(mapOf(0L to compressed(identity.public as ECPublicKey), 1L to secret, 2L to 2L, 3L to 1_790_000_000L, 5L to "ga")))
        lateinit var channel: Channel
        private lateinit var noise: Noise
        val ephemeral = Hybrid.newKeyPair()

        /** Hears the advert; null when it is not this code's. */
        fun hear(advert: ByteArray): ByteArray? {
            val plain = Hybrid.readAdvert(Hybrid.eidKey(secret), advert) ?: return null
            noise = Noise(identity.public as ECPublicKey, Hybrid.psk(secret, plain))
            return noise.start(ephemeral)
        }

        fun finish(answer: ByteArray, greeting: ByteArray): Map<*, *> {
            channel = noise.finish(answer, ephemeral, identity.private)
            return CborIn.decode(channel.open(greeting)) as Map<*, *>
        }

        fun ctap(command: Int, parameters: Map<Long, Any> = emptyMap()) =
            channel.seal(byteArrayOf(1, command.toByte()) + if (parameters.isEmpty()) ByteArray(0) else Cbor.encode(parameters))

        fun read(sealed: ByteArray): ByteArray = channel.open(sealed)
    }

    private fun signRequest(rpId: String = site, allow: List<ByteArray> = emptyList()): Map<Long, Any> =
        mapOf(1L to rpId, 2L to ByteArray(32) { 8 }, 3L to allow.map { mapOf("id" to it, "type" to "public-key") })

    /** getAssertion with options {"up": [up]}: the core writer takes no true or false, so the map is written by hand. */
    private fun signWithUp(up: Boolean): ByteArray =
        byteArrayOf(0xa3.toByte()) + Cbor.encode(1L) + Cbor.encode(site) + Cbor.encode(2L) + Cbor.encode(ByteArray(32) { 8 }) +
            Cbor.encode(5L) + byteArrayOf(0xa1.toByte()) + Cbor.encode("up") + byteArrayOf(if (up) 0xf5.toByte() else 0xf4.toByte())

    private fun makeRequest(rpId: String = site, algorithms: List<Long> = listOf(-7L, -257L)): Map<Long, Any> = mapOf(
        1L to ByteArray(32) { 6 },
        2L to mapOf("id" to rpId, "name" to "Example"),
        3L to mapOf("id" to byteArrayOf(5, 5), "name" to "user@example.org"),
        4L to algorithms.map { mapOf("alg" to it, "type" to "public-key") },
        5L to listOf(mapOf("id" to ByteArray(16) { 4 }, "type" to "public-key")),
    )

    /** A phone session up to the agreed channel, with the clock at [clock]. */
    private inner class Pair2(val computer: Computer = Computer(), var clock: Long = 1_000L) {
        val qr = Hybrid.parseQr(computer.qrText)
        val session = Session(qr, scope, clock)
        val advert: ByteArray = session.opened(byteArrayOf(0xa, 0xb, 0xc), clock).advert!!

        fun handshake(): Map<*, *> {
            val out = session.received(computer.hear(advert)!!, clock)
            assertNull(out.end)
            return computer.finish(out.send[0], out.send[1])
        }
    }

    // ---- the trial's tests, ported ------------------------------------------------------------------------------

    @Test(timeout = 30_000)
    fun hkdfMatchesTheStandardExample() { // RFC 5869, test case 1
        val out = Hybrid.hkdf(ByteArray(22) { 0x0b }, unhex("000102030405060708090a0b0c"), unhex("f0f1f2f3f4f5f6f7f8f9"), 42)
        assertEquals("3cb25f25faacd57a90434f64d0362f2a2d2d0a90cf1a5a4c5db02d56ecc4c5bf34007208d5b887185865", hex(out))
    }

    @Test(timeout = 30_000)
    fun hkdfWithLongInputsMatchesTheStandardExample() { // RFC 5869, test case 2 (80-byte key, salt and info; 82 bytes out)
        val out = Hybrid.hkdf(ByteArray(80) { it.toByte() }, ByteArray(80) { (0x60 + it).toByte() }, ByteArray(80) { (0xb0 + it).toByte() }, 82)
        assertEquals(
            "b11e398dc80327a1c8e7f78c596a49344f012eda2d4efad8a050cc4c19afa97c59045a99cac7827271cb41c65e590e09" +
                "da3275600c2f09b8367793a9aca3db71cc30c58179ec3e87c14c01d5c1f3434f1d87",
            hex(out),
        )
    }

    @Test(timeout = 30_000)
    fun hkdfWithoutSaltMatchesTheStandardExample() { // RFC 5869, test case 3 (no salt, no info): the purposes' empty salt
        val out = Hybrid.hkdf(ByteArray(22) { 0x0b }, ByteArray(0), ByteArray(0), 42)
        assertEquals("8da4e775a563c18f715f802a063c5a31b8a11f5c5ee1879ec3454e5f3c738d2d9d201395faa4b61a96c8", hex(out))
    }

    @Test(timeout = 30_000)
    fun cborReaderRoundTripsAndRefusesBrokenInput() {
        val value = mapOf(0L to byteArrayOf(1, 2), 1L to "text", 2L to listOf(1L, -7L, 300L))
        val back = CborIn.decode(Cbor.encode(value)) as Map<*, *>
        assertArrayEquals(byteArrayOf(1, 2), back[0L] as ByteArray)
        assertEquals("text", back[1L])
        assertEquals(listOf(1L, -7L, 300L), back[2L])
        assertEquals(false, CborIn.decode(unhex("f4")))
        assertEquals(true, CborIn.decode(unhex("f5")))
        assertNull(CborIn.decode(unhex("f6")))
        for (broken in listOf(
            "4401", // 4 bytes promised, 1 given
            "0000", // extra bytes
            "9b7fffffffffffffff", // impossible list size
            "5b000000010000000100", // a length above 2^31 must not shrink to 1
            "a201010102", // the same key twice
            "a1410001", // bytes as a map key
            "5f", // indefinite length
            "c0", // a tag
            "fa3f800000", // a float
            "62c328", // not UTF-8
            "1bffffffffffffffff", // above the largest Long
        )) assertThrows(broken, IllegalArgumentException::class.java) { CborIn.decode(unhex(broken)) }
        assertThrows(IllegalArgumentException::class.java) { CborIn.decode(ByteArray(20) { 0x81.toByte() }) } // nested too deep
    }

    @Test(timeout = 30_000)
    fun qrCodeIsReadBackExactly() {
        val computer = Computer()
        val qr = Hybrid.parseQr(computer.qrText)
        assertEquals((computer.identity.public as ECPublicKey).w, qr.peerKey.w)
        assertArrayEquals(computer.secret, qr.secret)
        assertEquals("ga", qr.requestType)
        assertEquals(qr.peerKey.w, Hybrid.parseQr("fido:/" + computer.qrText.substring(6)).peerKey.w)
    }

    @Test(timeout = 30_000)
    fun digitsCoverEveryTailLength() {
        for (size in 0..20) {
            val data = ByteArray(size) { (200 + it).toByte() }
            assertArrayEquals(data, Hybrid.digitsToBytes(bytesToDigits(data)))
        }
    }

    @Test(timeout = 30_000)
    fun bothPointFormsGiveTheSameKey() {
        repeat(8) {
            val key = Hybrid.newKeyPair().public as ECPublicKey
            assertEquals(key.w, Hybrid.decompress(compressed(key)).w)
            assertEquals(key.w, Hybrid.fromUncompressed(Hybrid.uncompressed(key)).w)
        }
    }

    @Test(timeout = 30_000)
    fun pointsThatAreNotOnTheCurveAreRefused() {
        val good = Hybrid.uncompressed(Hybrid.newKeyPair().public as ECPublicKey)
        Hybrid.fromUncompressed(good)
        val bad = good.clone().also { it[64] = (it[64].toInt() xor 1).toByte() } // y changed by one bit
        assertThrows(IllegalArgumentException::class.java) { Hybrid.fromUncompressed(bad) }
        assertThrows(IllegalArgumentException::class.java) { Hybrid.fromUncompressed(byteArrayOf(4) + ByteArray(64) { 0xff.toByte() }) } // above the prime
        assertThrows(IllegalArgumentException::class.java) { Hybrid.fromUncompressed(byteArrayOf(4) + ByteArray(64)) } // (0, 0)
        assertThrows(IllegalArgumentException::class.java) { Hybrid.decompress(byteArrayOf(2) + ByteArray(32) { 0xff.toByte() }) }
        assertThrows(IllegalArgumentException::class.java) { Hybrid.decompress(ByteArray(33)) }
    }

    @Test(timeout = 30_000)
    fun channelGivesEveryMessageItsOwnNonceAlsoFromManyThreads() {
        val a = Channel(read = ByteArray(32) { 1 }, write = ByteArray(32) { 2 })
        val sealed = java.util.Collections.synchronizedList(mutableListOf<ByteArray>())
        val threads = List(8) { Thread { repeat(200) { sealed += a.seal(ByteArray(0)) } } }
        threads.forEach(Thread::start)
        threads.forEach { it.join(10_000) }
        assertTrue("every thread finished within 10 s", threads.none { it.isAlive })
        // The same empty message under the same key: equal bytes would mean a nonce was used twice.
        assertEquals(1600, sealed.map { hex(it) }.toSet().size)
    }

    @Test(timeout = 30_000)
    fun channelPadsAsTheStandardSays() {
        val write = ByteArray(32) { 2 }
        val phone = Channel(read = ByteArray(32) { 1 }, write = write)
        val computer = Channel(read = write, write = ByteArray(32) { 1 })
        // 32 - (n mod 32) bytes are added, the last says how many zero bytes come before it; a full block gets a whole one.
        for (n in listOf(0, 1, 31, 32, 33)) {
            val sealed = phone.seal(ByteArray(n) { 7 })
            assertEquals((n / 32 + 1) * 32 + 16, sealed.size)
            assertArrayEquals(ByteArray(n) { 7 }, computer.open(sealed))
        }
    }

    @Test(timeout = 30_000)
    fun advertIsOnlyReadableWithTheQrSecret() {
        val key = Hybrid.eidKey(ByteArray(16) { 1 })
        val plain = Hybrid.advertPlaintext(ByteArray(10) { 9 }, byteArrayOf(0xa, 0xb, 0xc))
        assertEquals(16, plain.size)
        assertEquals("0a0b0c0000", hex(plain.copyOfRange(11, 16)))
        val advert = Hybrid.advert(key, plain)
        assertEquals(20, advert.size)
        assertArrayEquals(plain, Hybrid.readAdvert(key, advert))
        assertNull(Hybrid.readAdvert(Hybrid.eidKey(ByteArray(16) { 2 }), advert))
        assertEquals("0001", hex(Hybrid.advertPlaintext(ByteArray(10), ByteArray(3), 256).copyOfRange(14, 16)))
    }

    @Test(timeout = 30_000)
    fun theAdvertFromFixedPartsIsTheExpectedBytesAndReadsBack() {
        // Fixed parts: the QR secret 00..0f, the nonce 10..19, the routing ID 0a0b0c, relay 0. The expected bytes were
        // computed outside this code (Python's hmac for HKDF and the 4-byte tag, OpenSSL's AES-256-ECB for the block).
        val secret = ByteArray(16) { it.toByte() }
        val eid = Hybrid.eidKey(secret)
        assertEquals(
            "d06e92859fa9afce38139c04dae7f64196acfdb9a28dffb326f3a8f2cc0788e228bd73c3484f2f7de169d9b087c30e6f409e70bc86f5d65e03d762b4b0df2af7",
            hex(eid),
        )
        val plain = Hybrid.advertPlaintext(ByteArray(10) { (0x10 + it).toByte() }, byteArrayOf(0xa, 0xb, 0xc))
        assertEquals("00101112131415161718190a0b0c0000", hex(plain))
        val advert = Hybrid.advert(eid, plain)
        assertEquals("c9dd95d4acc8e27dcba51855b6268e07cdb877a3", hex(advert))
        assertArrayEquals(plain, Hybrid.readAdvert(eid, advert))
        // L1: the same secret's tunnel, in Chromium's upper-case hex.
        assertEquals("/cable/new/DE1D8150B45F03349B2B00A52E2E893E", Hybrid.tunnelPath(secret))
    }

    @Test(timeout = 30_000)
    fun relayAndTunnelFollowTheStandard() {
        assertEquals(0, Hybrid.RELAY)
        assertEquals("cable.ua5v.com", Hybrid.RELAY_HOST) // the standard's relay number 0
        val secret = ByteArray(16) { 3 }
        assertEquals("/cable/new/" + hex(Hybrid.tunnelId(secret)).uppercase(), Hybrid.tunnelPath(secret)) // L1
        assertEquals(16, Hybrid.tunnelId(secret).size)
        assertArrayEquals(byteArrayOf(0x0a, 0x0b, 0x0c), Hybrid.routingId("0A0b0c"))
        for (bad in listOf(null, "", "0a0b", "0a0b0c0d", "0a0b0g")) assertNull(bad, Hybrid.routingId(bad))
    }

    @Test(timeout = 30_000)
    fun handshakeGivesBothSidesTheSameChannelAndRejectsAStranger() {
        val computerStatic = Hybrid.newKeyPair()
        val secret = ByteArray(16) { 5 }
        val psk = Hybrid.psk(secret, Hybrid.advertPlaintext(ByteArray(10) { 3 }, ByteArray(3) { 1 }))
        val staticKey = computerStatic.public as ECPublicKey
        val computer = Noise(staticKey, psk)
        val computerEphemeral = Hybrid.newKeyPair()
        val (answer, phoneChannel) = Noise(staticKey, psk).respond(computer.start(computerEphemeral), staticKey)
        val computerChannel = computer.finish(answer, computerEphemeral, computerStatic.private)
        val request = byteArrayOf(1, 2) + ByteArray(40) { it.toByte() }
        assertArrayEquals(request, phoneChannel.open(computerChannel.seal(request)))
        assertArrayEquals(byteArrayOf(7), computerChannel.open(phoneChannel.seal(byteArrayOf(7))))
        // A computer that saw the QR code but did not hear this phone's advert has another psk.
        val stranger = Noise(staticKey, Hybrid.psk(secret, Hybrid.advertPlaintext(ByteArray(10), ByteArray(3))))
        assertThrows(javax.crypto.AEADBadTagException::class.java) { Noise(staticKey, psk).respond(stranger.start(Hybrid.newKeyPair()), staticKey) }
        // A replayed message does not open twice: the counter moved on.
        val once = computerChannel.seal(byteArrayOf(1))
        phoneChannel.open(once)
        assertThrows(javax.crypto.AEADBadTagException::class.java) { phoneChannel.open(once) }
    }

    /**
     * Owner's K11 review, point 2: a computer with the right psk (it heard the advert) but without the QR code's private
     * key cannot open the phone's answer, and no frame it seals with the keys it gets is accepted by the phone.
     */
    @Test(timeout = 30_000)
    fun withoutTheQrPrivateKeyTheAnswerDoesNotOpenAndNoFrameIsAccepted() {
        val p = Pair2()
        val out = p.session.received(p.computer.hear(p.advert)!!, p.clock)
        assertNull(out.end)
        val (answer, greeting) = out.send
        val psk = Hybrid.psk(p.computer.secret, Hybrid.readAdvert(Hybrid.eidKey(p.computer.secret), p.advert)!!)
        val qrKey = p.computer.identity.public as ECPublicKey
        val wrongStatic = Hybrid.newKeyPair().private
        fun attacker() = Noise(qrKey, psk).also { it.start(p.computer.ephemeral) }
        assertThrows(javax.crypto.AEADBadTagException::class.java) { attacker().finish(answer, p.computer.ephemeral, wrongStatic) }
        // Going on anyway with the keys it got: it cannot read the phone's greeting, and the phone accepts nothing from it.
        val channel = attacker().finish(answer, p.computer.ephemeral, wrongStatic, checkAnswer = false)
        assertThrows(javax.crypto.AEADBadTagException::class.java) { channel.open(greeting) }
        val frame = channel.seal(byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(signRequest()))
        val refused = p.session.received(frame, p.clock)
        assertNull("no fingerprint asked", refused.ask)
        assertTrue(refused.send.isEmpty())
        assertEquals(HybridWords.DAMAGED, refused.end!!.sentence)
        assertEquals(Session.Phase.ENDED, p.session.phase)
    }

    /**
     * Owner's K11 review, point 2: one fixed handshake from outside this code. Made with the noiseprotocol library
     * (Python, version 0.3.1, github.com/plizonczyk/noiseprotocol) running Noise_KNpsk0_P256_AESGCM_SHA256 with its
     * own handshake and cipher state, P-256 plugged in through `cryptography` (points sent uncompressed, 65 bytes),
     * prologue 0x01, fixed keys: the computer's static key 01..20, its ephemeral 21..40, the phone's ephemeral 41..60,
     * psk 61..80 (hex, counting up). Chromium's v2_handshake_unittest.cc has no fixed-key vector (only round trips).
     * The phone must answer with exactly the library's second message and get the library's two transport keys.
     * Made again with `mobile-native/tools/noise_vector.py` (pinned versions and the exact P-256 adapter there).
     */
    @Test(timeout = 30_000)
    fun theHandshakeMatchesAnIndependentNoiseLibraryWithFixedKeys() {
        fun private(hexKey: String) = java.security.KeyFactory.getInstance("EC")
            .generatePrivate(java.security.spec.ECPrivateKeySpec(java.math.BigInteger(1, unhex(hexKey)), Hybrid.P256))
        fun pair(pub: ByteArray, priv: String) = KeyPair(Hybrid.fromUncompressed(pub), private(priv))
        val computerStatic = Hybrid.fromUncompressed(unhex(
            "04515c3d6eb9e396b904d3feca7f54fdcd0cc1e997bf375dca515ad0a6c3b4035f4536be3a50f318fbf9a5475902a221502bef0d57e08c53b2cc0a56f17d9f9354"))
        val computerStaticPrivate = "0102030405060708090a0b0c0d0e0f101112131415161718191a1b1c1d1e1f20"
        val computerEphemeralPrivate = "2122232425262728292a2b2c2d2e2f303132333435363738393a3b3c3d3e3f40"
        val phoneEphemeral = pair(unhex(
            "04261efbd3550cf068ef013ed7366ba32f5d6fe557b4b2abce8ade58cba168a55e1788a0b29a56a6abec4084c0c96bd3dcbca6b507f35dbea9e985708479d8bdc9"),
            "4142434445464748494a4b4c4d4e4f505152535455565758595a5b5c5d5e5f60")
        val psk = unhex("6162636465666768696a6b6c6d6e6f707172737475767778797a7b7c7d7e7f80")
        val message1 = unhex(
            "041f140146bfb1b251f84f4ddbe0d4cdcfd77afd984a9520e35794021f8312bb9eec995a08b1fa7704df3dcc0b50a9665263fb7711f95f9f8a449c5096e47c892be5140038b0e6ad6fcd0f713935f8baf3")
        val message2 = "04261efbd3550cf068ef013ed7366ba32f5d6fe557b4b2abce8ade58cba168a55e1788a0b29a56a6abec4084c0c96bd3dcbca6b507f35dbea9e985708479d8bdc909c9160e2afc5ce2245964d1969598ba"
        val computerToPhone = unhex("27cca364689e7dcf1b2eab34e2d95234643fafa30b28a653aa6ffce9317dcd35")
        val phoneToComputer = unhex("89a42e8bcc8b8ce94dd5635b610d9193ee19932a627d11984c613999d75ee923")

        // The computer's side of this code writes the library's first message.
        val computerEphemeral = pair(message1.copyOf(65), computerEphemeralPrivate)
        val computer = Noise(computerStatic, psk)
        assertEquals(hex(message1), hex(computer.start(computerEphemeral)))
        // The phone answers with the library's second message.
        val (answer, phone) = Noise(computerStatic, psk).respond(message1, computerStatic, phoneEphemeral)
        assertEquals(message2, hex(answer))
        // The transport keys are the library's: a frame sealed with each key opens on the right side.
        fun sealWith(key: ByteArray, message: ByteArray): ByteArray = Channel(read = ByteArray(32), write = key.copyOf()).seal(message)
        assertArrayEquals(byteArrayOf(1, 4), phone.open(sealWith(computerToPhone, byteArrayOf(1, 4))))
        val toComputer = phone.seal(byteArrayOf(9))
        assertArrayEquals(byteArrayOf(9), Channel(read = phoneToComputer.copyOf(), write = ByteArray(32)).open(toComputer))
        // And the computer's side of this code agrees.
        val computerChannel = computer.finish(answer, computerEphemeral, private(computerStaticPrivate))
        assertArrayEquals(byteArrayOf(9), computerChannel.open(toComputer))
    }

    @Test(timeout = 30_000)
    fun h24ACodeAskingToMakeAKeyIsRefusedAtScanTime() {
        fun code(kind: String?): Hybrid.Qr {
            val c = Computer()
            val map = mutableMapOf<Long, Any>(0L to compressed(c.identity.public as ECPublicKey), 1L to c.secret)
            if (kind != null) map[5L] = kind
            return Hybrid.parseQr("FIDO:/" + bytesToDigits(Cbor.encode(map)))
        }
        assertNull(code(null).refusal)
        assertNull(code("ga").refusal)
        assertEquals(HybridWords.NO_NEW_KEY, code("mc").refusal)
        assertEquals(HybridWords.NOT_A_CODE, code("dc").refusal)
    }

    // ---- the path table -----------------------------------------------------------------------------------------

    @Test(timeout = 30_000)
    fun h1AnythingButAComputersSignInCodeIsRefused() {
        val c = Computer()
        val digits = c.qrText.substring(6)
        for (bad in listOf(
            "a web address", "FIDO:/12", "FIDO:/99999999999999999", "FIDO:/" + digits + "x", "FIDO:" + digits,
            "FIDO:/" + bytesToDigits(Cbor.encode(listOf(1L))), // not a map
            "FIDO:/" + bytesToDigits(Cbor.encode(mapOf(1L to ByteArray(16)))), // no key
            "FIDO:/" + bytesToDigits(Cbor.encode(mapOf(0L to compressed(c.identity.public as ECPublicKey)))), // no secret
            "FIDO:/" + bytesToDigits(Cbor.encode(mapOf(0L to compressed(c.identity.public as ECPublicKey), 1L to ByteArray(15)))), // short secret
            "FIDO:/" + bytesToDigits(Cbor.encode(mapOf(0L to (byteArrayOf(2) + ByteArray(32) { 0xff.toByte() }), 1L to ByteArray(16)))), // x above the prime
        )) assertThrows(bad, IllegalArgumentException::class.java) { Hybrid.parseQr(bad) }
    }

    @Test(timeout = 30_000)
    fun h2AndH3OneSignInAtATimeAndEachCodeOnce() {
        val first = Hybrid.parseQr(Computer().qrText)
        val second = Hybrid.parseQr(Computer().qrText)
        assertNull(Gate.enter(first))
        assertEquals(HybridWords.BUSY, Gate.enter(second)) // H3: the first goes on
        Gate.leave()
        assertEquals(HybridWords.USED, Gate.enter(first)) // H2
        assertNull(Gate.enter(second))
        Gate.leave()
        assertFalse(first.fingerprint.contains(hex(first.secret)))
    }

    @Test(timeout = 30_000)
    fun h4NoRoutingIdNoAdvert() {
        for (routing in listOf(null, ByteArray(2), ByteArray(4))) {
            val out = Session(Hybrid.parseQr(Computer().qrText), scope, 0).opened(routing, 0)
            assertNull(out.advert)
            assertEquals(HybridWords.NO_RELAY, out.end!!.sentence)
        }
    }

    @Test(timeout = 30_000)
    fun h5AStrangerWhoDidNotHearThePhoneIsRefused() {
        val p = Pair2()
        // The same QR code, but an advert of another phone: another psk.
        val other = Hybrid.advert(Hybrid.eidKey(p.computer.secret), Hybrid.advertPlaintext(ByteArray(10), byteArrayOf(0xa, 0xb, 0xc)))
        val out = p.session.received(p.computer.hear(other)!!, p.clock)
        assertEquals(HybridWords.STRANGER, out.end!!.sentence)
        assertTrue(out.send.isEmpty())
        assertEquals(Session.Phase.ENDED, p.session.phase)
    }

    @Test(timeout = 30_000)
    fun h6AShortOrOffCurveHandshakeIsRefused() {
        val p = Pair2()
        val hello = p.computer.hear(p.advert)!!
        assertEquals(HybridWords.STRANGER, Pair2().session.received(hello.copyOf(80), 0).end!!.sentence)
        val offCurve = hello.clone().also { it[64] = (it[64].toInt() xor 1).toByte() }
        assertEquals(HybridWords.STRANGER, p.session.received(offCurve, 0).end!!.sentence)
    }

    @Test(timeout = 30_000)
    fun aFullSignInBetweenASimulatedComputerAndThePhone() {
        val p = Pair2()
        val greeting = p.handshake()
        val info = CborIn.decode(greeting[1L] as ByteArray) as Map<*, *>
        assertEquals(listOf(1L, 3L, 4L, 9L), info.keys.toList()) // canonical order
        assertEquals(listOf("FIDO_2_0"), info[1L]) // S3: nothing of 2.1 is claimed
        assertArrayEquals(aaguid, info[3L] as ByteArray)
        assertEquals(mapOf("rk" to true, "up" to true, "uv" to true), info[4L])
        assertEquals(listOf("internal", "hybrid"), info[9L])
        // H9: getInfo
        val infoOut = p.session.received(p.computer.ctap(Hybrid.CMD_GET_INFO), p.clock)
        assertEquals(0, p.computer.read(infoOut.send.single())[1].toInt())
        // H13: one request, one ask, one answer
        val id = ByteArray(16) { 4 }
        val asked = p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest(allow = listOf(id))), p.clock)
        val ask = asked.ask as Ask.Sign
        assertEquals(site, ask.rpId)
        assertArrayEquals(ByteArray(32) { 8 }, ask.clientDataHash)
        assertArrayEquals(id, ask.allowed.single())
        assertTrue(asked.send.isEmpty())
        val sent = p.session.answered(Answer.Signed(Asserted(id, null, ByteArray(37) { 1 }, byteArrayOf(9, 9), byteArrayOf(2))), p.clock)
        val frame = p.computer.read(sent.send.single())
        assertEquals(1, frame[0].toInt())
        assertEquals(0, frame[1].toInt())
        val map = CborIn.decode(frame.copyOfRange(2, frame.size)) as Map<*, *>
        assertArrayEquals(id, (map[1L] as Map<*, *>)["id"] as ByteArray)
        assertEquals("public-key", (map[1L] as Map<*, *>)["type"])
        assertEquals(37, (map[2L] as ByteArray).size)
        assertArrayEquals(byteArrayOf(9, 9), map[3L] as ByteArray)
        assertArrayEquals(byteArrayOf(2), (map[4L] as Map<*, *>)["id"] as ByteArray)
        // The answer counts as given only once the app wrote it (S1).
        assertTrue(sent.answer)
        assertEquals(Session.Phase.ASKING, p.session.phase)
        assertEquals("answer sent", p.session.sent(p.clock).note)
        assertEquals(Session.Phase.ANSWERED, p.session.phase)
        // H15: the trial's two-byte message (type 1, command 0) after the answer: "invalid command", logged by number only
        val zero = p.session.received(p.computer.channel.seal(byteArrayOf(1, 0)), p.clock)
        assertEquals("frame type 1, command 0, unknown", zero.note)
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_INVALID_COMMAND.toByte()), p.computer.read(zero.send.single()))
        assertNull(zero.end)
        // H18: the computer's shutdown ends it, done
        val end = p.session.received(p.computer.channel.seal(byteArrayOf(0)), p.clock).end!!
        assertTrue(end.done)
        assertEquals(HybridWords.SIGNED, end.sentence)
    }

    @Test(timeout = 30_000)
    fun h11MakeCredentialIsRefusedBeforeAnythingIsAskedAndEndsTheSignIn() { // B1
        // Right after the handshake, with a good request and with no parameters at all: "invalid command", no ask, ended.
        for (parameters in listOf(makeRequest(), emptyMap())) {
            val p = Pair2()
            p.handshake()
            val out = p.session.received(p.computer.ctap(Hybrid.CMD_MAKE_CREDENTIAL, parameters), p.clock)
            assertNull("no fingerprint asked", out.ask)
            assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_INVALID_COMMAND.toByte()), p.computer.read(out.send.single()))
            assertEquals(HybridWords.NO_NEW_KEY, out.end!!.sentence)
            assertFalse(out.end!!.done)
            assertEquals(Session.Phase.ENDED, p.session.phase)
        }
        // While the fingerprint question of a sign-in is open: the same, and the late answer is not sent.
        val q = Pair2()
        q.handshake()
        q.session.received(q.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), q.clock)
        val during = q.session.received(q.computer.ctap(Hybrid.CMD_MAKE_CREDENTIAL, makeRequest()), q.clock)
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_INVALID_COMMAND.toByte()), q.computer.read(during.send.single()))
        assertEquals(HybridWords.NO_NEW_KEY, during.end!!.sentence)
        assertTrue(q.session.answered(Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))), q.clock).send.isEmpty())
        // After the answer went: refused too, but the sign-in stays done (H18).
        val r = Pair2()
        r.handshake()
        r.session.received(r.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), r.clock)
        r.computer.read(r.session.answered(Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))), r.clock).send.single())
        r.session.sent(r.clock)
        val after = r.session.received(r.computer.ctap(Hybrid.CMD_MAKE_CREDENTIAL, makeRequest()), r.clock)
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_INVALID_COMMAND.toByte()), r.computer.read(after.send.single()))
        assertTrue(after.end!!.done)
        assertEquals(HybridWords.SIGNED, after.end!!.sentence)
    }

    @Test(timeout = 30_000)
    fun h7DamagedAndReplayedFramesAreRefused() {
        // damaged
        val p = Pair2()
        p.handshake()
        val good = p.computer.ctap(Hybrid.CMD_GET_INFO)
        val damaged = good.clone().also { it[3] = (it[3].toInt() xor 1).toByte() }
        assertEquals(HybridWords.DAMAGED, p.session.received(damaged, p.clock).end!!.sentence)
        // cut short
        val q = Pair2()
        q.handshake()
        assertEquals(HybridWords.DAMAGED, q.session.received(q.computer.ctap(Hybrid.CMD_GET_INFO).copyOf(20), q.clock).end!!.sentence)
        // replayed
        val r = Pair2()
        r.handshake()
        val once = r.computer.ctap(Hybrid.CMD_GET_INFO)
        assertNull(r.session.received(once, r.clock).end)
        assertEquals(HybridWords.DAMAGED, r.session.received(once, r.clock).end!!.sentence)
        // the handshake replayed into the open channel
        val s = Pair2()
        val hello = s.computer.hear(s.advert)!!
        val out = s.session.received(hello, s.clock)
        s.computer.finish(out.send[0], out.send[1])
        assertEquals(HybridWords.DAMAGED, s.session.received(hello, s.clock).end!!.sentence)
    }

    @Test(timeout = 30_000)
    fun aRecordedHandshakeDoesNotOpenANewSignInWithTheSameCode() {
        val p = Pair2()
        val hello = p.computer.hear(p.advert)!!
        // The same code read again (a new session, a new random advert): the recorded first message is a stranger's.
        val again = Session(Hybrid.parseQr(p.computer.qrText), scope, 0)
        again.opened(byteArrayOf(0xa, 0xb, 0xc), 0)
        assertEquals(HybridWords.STRANGER, again.received(hello, 0).end!!.sentence)
    }

    @Test(timeout = 30_000)
    fun h8AnEmptyFrameIsAProtocolError() {
        val p = Pair2()
        p.handshake()
        assertEquals(HybridWords.DAMAGED, p.session.received(p.computer.channel.seal(ByteArray(0)), p.clock).end!!.sentence)
        val q = Pair2()
        q.handshake()
        assertEquals(HybridWords.DAMAGED, q.session.received(q.computer.channel.seal(byteArrayOf(1)), q.clock).end!!.sentence) // CTAP without a command
    }

    @Test(timeout = 30_000)
    fun h10AnotherSiteIsRefusedWithoutAFingerprint() {
        for (rpId in listOf("example.org", "evil.example")) {
            val p = Pair2()
            p.handshake()
            val out = p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest(rpId = rpId)), p.clock)
            assertNull(out.ask)
            assertEquals(HybridWords.NOT_OUR_SITE, out.end!!.sentence)
            assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_OPERATION_DENIED.toByte()), p.computer.read(out.send.single()))
        }
    }

    @Test(timeout = 30_000)
    fun h12DamagedOrIncompleteRequestsAreRefused() {
        val cases = listOf(
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte(), 0x44) to Hybrid.STATUS_INVALID_CBOR, // cut short
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(listOf(1L)) to Hybrid.STATUS_INVALID_CBOR, // not a map
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(mapOf(1L to site)) to Hybrid.STATUS_MISSING_PARAMETER, // no hash
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(mapOf(1L to site, 2L to ByteArray(31))) to Hybrid.STATUS_INVALID_CBOR, // short hash
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(mapOf(1L to 5L, 2L to ByteArray(32))) to Hybrid.STATUS_INVALID_CBOR, // rpId a number
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + signWithUp(false) to Hybrid.STATUS_INVALID_OPTION, // S2: "up" false
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(signRequest() + (5L to mapOf("up" to 1L))) to Hybrid.STATUS_INVALID_CBOR, // "up" not true or false
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(signRequest() + (5L to 1L)) to Hybrid.STATUS_INVALID_CBOR, // options not a map
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(signRequest() + (3L to listOf(mapOf("id" to ByteArray(16))))) to Hybrid.STATUS_MISSING_PARAMETER, // an entry without a type
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(signRequest(allow = listOf(ByteArray(0)))) to Hybrid.STATUS_INVALID_CBOR, // empty credential ID
            byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + Cbor.encode(signRequest(allow = listOf(ByteArray(1024)))) to Hybrid.STATUS_INVALID_CBOR, // credential ID too long
        )
        for ((frame, status) in cases) {
            val p = Pair2()
            p.handshake()
            val out = p.session.received(p.computer.channel.seal(frame), p.clock)
            assertNull(out.ask)
            assertEquals(HybridWords.BAD_REQUEST, out.end!!.sentence)
            assertArrayEquals(byteArrayOf(1, status.toByte()), p.computer.read(out.send.single()))
        }
    }

    @Test(timeout = 30_000)
    fun s2UpTrueOrNoUpIsAnsweredAsUsual() {
        val p = Pair2()
        p.handshake()
        assertNotNull(p.session.received(p.computer.channel.seal(byteArrayOf(1, Hybrid.CMD_GET_ASSERTION.toByte()) + signWithUp(true)), p.clock).ask)
    }

    @Test(timeout = 30_000)
    fun h14OneCredentialRequestPerSignIn() {
        val p = Pair2()
        p.handshake()
        assertNotNull(p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), p.clock).ask)
        val second = p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), p.clock)
        assertNull(second.ask)
        assertNull(second.end) // the first stands
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_OPERATION_DENIED.toByte()), p.computer.read(second.send.single()))
        assertEquals(Session.Phase.ASKING, p.session.phase)
    }

    @Test(timeout = 30_000)
    fun h15UnknownCommandsAreAnsweredInvalidAndLoggedByNumber() {
        val p = Pair2()
        p.handshake()
        for (command in listOf(0, 6, 7, 0x0a, 0x41)) {
            val out = p.session.received(p.computer.ctap(command), p.clock)
            assertEquals("frame type 1, command $command, unknown", out.note)
            assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_INVALID_COMMAND.toByte()), p.computer.read(out.send.single()))
        }
        assertEquals(Session.Phase.CONNECTED, p.session.phase)
    }

    @Test(timeout = 30_000)
    fun h16UpdateAndNewerTypesAreIgnoredByType() {
        val p = Pair2()
        p.handshake()
        for (type in listOf(2, 3, 200)) {
            val out = p.session.received(p.computer.channel.seal(byteArrayOf(type.toByte(), 0xa1.toByte(), 1, 0xa0.toByte())), p.clock)
            assertEquals("frame type $type ignored", out.note)
            assertTrue(out.send.isEmpty())
            assertNull(out.end)
        }
    }

    @Test(timeout = 30_000)
    fun h17ShutdownBeforeTheAnswerSignsNothing() {
        val p = Pair2()
        p.handshake()
        p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), p.clock)
        val end = p.session.received(p.computer.channel.seal(byteArrayOf(0)), p.clock).end!!
        assertFalse(end.done)
        assertEquals(HybridWords.COMPUTER_ENDED, end.sentence)
        // The fingerprint answer arriving later is not sent.
        val late = p.session.answered(Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))), p.clock)
        assertTrue(late.send.isEmpty())
    }

    @Test(timeout = 30_000)
    fun h18TheEndAfterTheAnswerIsDone() {
        fun answered(): Pair2 = Pair2().also {
            it.handshake()
            it.session.received(it.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), it.clock)
            it.session.answered(Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))), it.clock)
            it.session.sent(it.clock)
        }
        assertTrue(answered().session.closed().end!!.done)
        // Leaving the screen or a phone fault after the answer: done, never "nothing signed" (the key is the person's).
        assertTrue(answered().session.stop().end!!.done)
        assertTrue(answered().session.failed(HybridWords.ADVERT_FAILED, "test").end!!.done)
        // The sign-in's own limit no longer applies once the answer went (an answer in its last seconds).
        val late = Pair2(clock = 0)
        late.handshake()
        late.session.received(late.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), 0)
        late.session.answered(Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))), Hybrid.SESSION_MS - 1)
        late.session.sent(Hybrid.SESSION_MS - 1)
        assertNull(late.session.check(Hybrid.SESSION_MS + 5).end)
        assertTrue(late.session.check(Hybrid.SESSION_MS - 1 + Hybrid.AFTER_ANSWER_MS).end!!.done)
        val q = answered()
        assertNull(q.session.check(q.clock + Hybrid.AFTER_ANSWER_MS - 1).end)
        assertTrue(q.session.check(q.clock + Hybrid.AFTER_ANSWER_MS).end!!.done)
        assertFalse(Pair2().session.closed().end!!.done)
    }

    @Test(timeout = 30_000)
    fun h19RefusalsGoToTheComputerAndThePerson() {
        val p = Pair2()
        p.handshake()
        p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), p.clock)
        val out = p.session.answered(Answer.Refused(Hybrid.STATUS_NO_CREDENTIALS, HybridWords.NO_KEY), p.clock)
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_NO_CREDENTIALS.toByte()), p.computer.read(out.send.single()))
        assertEquals(HybridWords.NO_KEY, out.end!!.sentence)
        assertFalse(out.end!!.done)
        // The end is kept, so an app whose refusal could not be written still knows how the sign-in ended (B1).
        assertSame(out.end, p.session.ending)
        assertNull(p.session.closed().end)
    }

    @Test(timeout = 30_000)
    fun h13AnAnswerCountsOnlyOnceItWasSent() {
        val signed = Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2)))
        // The write failed before `sent`: the relay closing ends it as not answered, so a made key is discarded.
        val p = Pair2()
        p.handshake()
        p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), p.clock)
        assertTrue(p.session.answered(signed, p.clock).answer)
        val end = p.session.closed().end!!
        assertFalse(end.done)
        assertEquals(HybridWords.COMPUTER_ENDED, end.sentence)
        assertNull(p.session.sent(p.clock).end) // after the end: nothing
        assertEquals(Session.Phase.ENDED, p.session.phase)
        // While the answer is being written, a second answer and `sent` without an answer are nothing.
        val q = Pair2()
        q.handshake()
        q.session.received(q.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), q.clock)
        assertTrue(q.session.sent(q.clock).note == null && q.session.phase == Session.Phase.ASKING)
        q.session.answered(signed, q.clock)
        assertTrue(q.session.answered(signed, q.clock).send.isEmpty())
        assertEquals(Session.Phase.ASKING, q.session.phase)
        q.session.sent(q.clock)
        assertTrue(q.session.closed().end!!.done)
    }

    @Test(timeout = 30_000)
    fun h20EveryWaitHasItsTimeLimit() {
        // the relay
        val relay = Session(Hybrid.parseQr(Computer().qrText), scope, 0)
        assertNull(relay.check(Hybrid.CONNECT_MS - 1).end)
        assertEquals(HybridWords.TOO_SLOW, relay.check(Hybrid.CONNECT_MS).end!!.sentence)
        // the computer's first message
        val p = Pair2(clock = 0)
        assertNull(p.session.check(Hybrid.HANDSHAKE_MS - 1).end)
        assertEquals(HybridWords.TOO_SLOW, p.session.check(Hybrid.HANDSHAKE_MS).end!!.sentence)
        // its request
        val q = Pair2(clock = 0)
        q.handshake()
        assertEquals(HybridWords.TOO_SLOW, q.session.check(Hybrid.REQUEST_MS).end!!.sentence)
        // the whole sign-in, also while the fingerprint question is open
        val r = Pair2(clock = 0)
        r.handshake()
        r.session.received(r.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), 0)
        assertNull(r.session.check(Hybrid.SESSION_MS - 1).end)
        assertEquals(HybridWords.TOO_SLOW, r.session.check(Hybrid.SESSION_MS).end!!.sentence)
        assertTrue(r.session.answered(Answer.Signed(Asserted(ByteArray(16), null, ByteArray(37), byteArrayOf(1), byteArrayOf(2))), Hybrid.SESSION_MS).send.isEmpty())
    }

    @Test(timeout = 30_000)
    fun h21MoreMessagesThanASignInNeedsEndIt() {
        val p = Pair2()
        p.handshake()
        var end: End? = null
        repeat(Hybrid.MAX_MESSAGES) { if (end == null) end = p.session.received(p.computer.ctap(Hybrid.CMD_GET_INFO), p.clock).end }
        assertEquals(HybridWords.DAMAGED, end!!.sentence)
        val big = Pair2()
        assertEquals(HybridWords.DAMAGED, big.session.received(ByteArray(Hybrid.MAX_MESSAGE_BYTES + 1), 0).end!!.sentence)
    }

    @Test(timeout = 30_000)
    fun h22CredentialEntriesOfAnotherTypeAreSkipped() { // L2
        val id = ByteArray(16) { 4 }
        val list = listOf(mapOf("id" to ByteArray(2000), "type" to "future-key"), mapOf("id" to id, "type" to "public-key"))
        val p = Pair2()
        p.handshake()
        val ask = p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest() + (3L to list)), p.clock).ask as Ask.Sign
        assertArrayEquals(id, ask.allowed.single()) // the other type's entry is not read, not even its size
        // Only entries of other types: "no credentials", never "any key" (an empty list).
        val q = Pair2()
        q.handshake()
        val out = q.session.received(q.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest() + (3L to listOf(mapOf("id" to id, "type" to "future-key")))), q.clock)
        assertNull(out.ask)
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_NO_CREDENTIALS.toByte()), q.computer.read(out.send.single()))
        assertEquals(HybridWords.NO_KEY, out.end!!.sentence)
    }

    @Test(timeout = 30_000)
    fun h23TheEndWipesTheSecretsAndAWipedChannelSealsNothing() { // L3
        val p = Pair2()
        p.handshake()
        assertFalse(p.qr.secret.all { it == 0.toByte() })
        p.session.stop()
        assertTrue("the code's secret is zeros", p.qr.secret.all { it == 0.toByte() })
        // Every way to the end goes through the same step: a refusal is still sealed (and opens) before the wipe.
        val q = Pair2()
        q.handshake()
        val out = q.session.received(q.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest(rpId = "example.org")), q.clock)
        assertArrayEquals(byteArrayOf(1, Hybrid.STATUS_OPERATION_DENIED.toByte()), q.computer.read(out.send.single()))
        assertTrue(q.qr.secret.all { it == 0.toByte() })
        // The channel: its keys are zeros afterwards and it refuses to seal or open (never with a zero key).
        val read = ByteArray(32) { 1 }
        val write = ByteArray(32) { 2 }
        val channel = Channel(read, write)
        val sealed = Channel(read = ByteArray(32) { 2 }, write = ByteArray(32) { 1 }).seal(byteArrayOf(1))
        channel.wipe()
        assertTrue(read.all { it == 0.toByte() } && write.all { it == 0.toByte() })
        assertThrows(IllegalStateException::class.java) { channel.seal(byteArrayOf(1)) }
        assertThrows(IllegalStateException::class.java) { channel.open(sealed) }
    }

    @Test(timeout = 30_000)
    fun theWordsNameNoSiteAndTheLogNoteHoldsOnlyTypesAndNumbers() {
        val p = Pair2()
        val notes = mutableListOf<String?>()
        val hello = p.computer.hear(p.advert)!!
        val out = p.session.received(hello, p.clock)
        notes += out.note
        p.computer.finish(out.send[0], out.send[1])
        notes += p.session.received(p.computer.ctap(Hybrid.CMD_GET_ASSERTION, signRequest()), p.clock).note
        notes += p.session.answered(Answer.Refused(Hybrid.STATUS_OPERATION_DENIED, HybridWords.CANCELLED), p.clock).note
        for (note in notes) assertFalse(note, note!!.contains(site) || note.contains("example"))
    }
}
