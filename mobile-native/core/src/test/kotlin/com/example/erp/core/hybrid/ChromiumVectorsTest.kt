package com.example.erp.core.hybrid

import com.example.erp.core.Cbor
import com.example.erp.core.KeyScope
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.security.interfaces.ECPublicKey
import javax.crypto.AEADBadTagException
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * The own QR route against Chromium's own hybrid code (the computer side every Chrome runs), read from
 * chromium/src at commit 5b8c951ceb15b75f8da4021faeb31cfe63f47d5e (2 Dec 2026), `device/fido/cable/`:
 * `v2_handshake_unittest.cc` (blob 464042bf6582e28790b2f719afc69cf5d67928f7), `v2_handshake.cc` (blob
 * 55ae3854de0017c29597d75e26582465b976070e), `v2_handshake.h` (blob 123ed07a15774992110f07df9a610c3f0d4aa1ea) and
 * `fido_tunnel_device.cc` (blob a4e49123d80ee82d09fa717f91d67026d3ce5052). BSD-style licence; only values and layouts
 * are taken, no code.
 *
 * What Chromium publishes as fixed bytes: the QR digits of 'a', 'b', 255; one compressed point and the QR cases built
 * on it; relay 0's name. It publishes **no** fixed vectors for the key derivation, the advert, the psk or the Noise
 * handshake (its tests there are round trips with random keys), so those are checked here against the layouts its
 * source states (the nonce, the padding, the purposes, the post-handshake message), each with its place.
 */
class ChromiumVectorsTest {
    private fun unhex(text: String) = ByteArray(text.length / 2) { text.substring(it * 2, it * 2 + 2).toInt(16).toByte() }

    /** v2_handshake_unittest.cc, KnownQRs: `kCompressedPoint`. */
    private val point = unhex("03364c15eec34331d2865757421d497e569e1eba6cff9a69d32e90f19e7f6fd15e")

    /** The QR digits: this test file's own encoder (the trial's), checked against Chromium's "16736865" below. */
    private fun digits(data: ByteArray): String {
        val tail = intArrayOf(0, 3, 5, 8, 10, 13, 15)
        return data.toList().chunked(7).joinToString("") { chunk ->
            val n = ByteBuffer.wrap((chunk + List(8 - chunk.size) { 0.toByte() }).toByteArray()).order(ByteOrder.LITTLE_ENDIAN).long
            n.toString().padStart(if (chunk.size == 7) 17 else tail[chunk.size], '0')
        }
    }

    private fun qr(map: Map<Long, Any>): String = "FIDO:/" + digits(Cbor.encode(map))

    @Test(timeout = 30_000)
    fun digitsMatchChromiumsFixedExample() { // v2_handshake_unittest.cc, Digits: BytesToDigits({'a', 'b', 255}) == "16736865"
        assertArrayEquals(byteArrayOf('a'.code.toByte(), 'b'.code.toByte(), 0xff.toByte()), Hybrid.digitsToBytes("16736865"))
        // The same test: non-digits, and "999" (three digits are one byte, 999 > 255) are refused.
        for (bad in listOf("a", "ab", "abc", "999")) assertThrows(bad, IllegalArgumentException::class.java) { Hybrid.digitsToBytes(bad) }
    }

    @Test(timeout = 30_000)
    fun knownQrCasesAreReadAsChromiumReadsThem() { // v2_handshake_unittest.cc, KnownQRs (secret: 16 zero bytes)
        val secret = ByteArray(16)
        val base = mapOf(0L to point, 1L to secret)
        val key = Hybrid.parseQr(qr(base)).peerKey
        assertTrue(key.w.affineY.testBit(0)) // 0x03: the odd y
        // The whole point, compared: x from the code, y computed outside this code (Python, y = sqrt(x^3 - 3x + b) mod p).
        assertEquals(java.math.BigInteger("364c15eec34331d2865757421d497e569e1eba6cff9a69d32e90f19e7f6fd15e", 16), key.w.affineX)
        assertEquals(java.math.BigInteger("62a369549e704bffe8585a3b4b1e4d19eac60c76fd53243f07c8014c69009ce1", 16), key.w.affineY)
        val valid = listOf(base, base + (2L to 4567L), base + (5L to "ga"), base + (5L to "mc"), base + (5L to "XX"), base + (1000L to 42L))
        for (case in valid) Hybrid.parseQr(qr(case))
        assertEquals("mc", Hybrid.parseQr(qr(base + (5L to "mc"))).requestType)
        val invalid = listOf(
            mapOf(0L to point.copyOf().also { it[it.lastIndex] = (it.last().toInt() xor 3).toByte() }, 1L to secret), // an invalid point
            mapOf(0L to 42L, 1L to secret), // the key not a byte string
            base + (2L to "foo"), // the domain count not a number
            base + (4L to "foo"), // the linking flag not true or false
            base + (5L to 42L), // the request type not text
        )
        for (case in invalid) assertThrows(IllegalArgumentException::class.java) { Hybrid.parseQr(qr(case)) }
        // "Supports linking" true and false (map key 4) are valid too; the core writer takes no true or false, so the
        // boolean is written by hand: map(3) {0: point, 1: secret, 4: true/false}.
        for (flag in listOf(0xf5, 0xf4)) {
            val raw = byteArrayOf(0xa3.toByte()) + Cbor.encode(0L) + Cbor.encode(point) + Cbor.encode(1L) + Cbor.encode(secret) + Cbor.encode(4L) + byteArrayOf(flag.toByte())
            Hybrid.parseQr("FIDO:/" + digits(raw))
        }
    }

    @Test(timeout = 30_000)
    fun theBasePointDecompressesToSec2sG() { // SEC 2 v2, section 2.4.2 (secp256r1): G in compressed form is 03 || Gx
        val g = Hybrid.decompress(unhex("036b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296"))
        assertEquals(java.math.BigInteger("6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296", 16), g.w.affineX)
        assertEquals(java.math.BigInteger("4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5", 16), g.w.affineY)
        assertEquals(g.w, Hybrid.P256.generator) // and it is the platform's own G
        // The other sign is p - Gy.
        assertEquals(Hybrid.PRIME - g.w.affineY, Hybrid.decompress(unhex("026b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296")).w.affineY)
    }

    @Test(timeout = 30_000)
    fun relayZeroAndTheNewTunnelPathAreChromiums() { // v2_handshake_unittest.cc TunnelServerURLs; v2_handshake.cc GetNewTunnelURL
        assertEquals("cable.ua5v.com", Hybrid.RELAY_HOST)
        // L1: Chromium writes the tunnel ID in capitals (base::HexEncode); so does the phone now.
        assertTrue(Regex("/cable/new/[0-9A-F]{32}").matches(Hybrid.tunnelPath(ByteArray(16) { (it * 17).toByte() })))
    }

    @Test(timeout = 30_000)
    fun thePurposesAreChromiumsAsLittleEndianNumbers() { // v2_handshake.h DerivedValueType: kEIDKey 1, kTunnelID 2, kPSK 3; v2_handshake.cc Derive: info = the uint32
        val secret = ByteArray(16) { it.toByte() }
        val advert = ByteArray(16) { (it * 3).toByte() }
        assertArrayEquals(Hybrid.hkdf(secret, ByteArray(0), byteArrayOf(1, 0, 0, 0), 64), Hybrid.eidKey(secret))
        assertArrayEquals(Hybrid.hkdf(secret, ByteArray(0), byteArrayOf(2, 0, 0, 0), 16), Hybrid.tunnelId(secret))
        assertArrayEquals(Hybrid.hkdf(secret, advert, byteArrayOf(3, 0, 0, 0), 32), Hybrid.psk(secret, advert))
    }

    @Test(timeout = 30_000)
    fun theAdvertIsOneAesBlockAndFourBytesOfHmacAsChromiumsEncrypt() { // v2_handshake.cc eid::Encrypt
        val key = ByteArray(64) { it.toByte() }
        val plain = Hybrid.advertPlaintext(ByteArray(10) { 7 }, byteArrayOf(9, 10, 11))
        val advert = Hybrid.advert(key, plain)
        val block = Cipher.getInstance("AES/ECB/NoPadding").apply { init(Cipher.ENCRYPT_MODE, SecretKeySpec(key.copyOf(32), "AES")) }.doFinal(plain)
        assertArrayEquals(block, advert.copyOf(16))
        assertArrayEquals(Hybrid.hmac(key.copyOfRange(32, 64), block).copyOf(4), advert.copyOfRange(16, 20))
    }

    /** v2_handshake.cc ConstructNonce: 8 zero bytes, then the counter as a big-endian uint32. */
    private fun chromiumNonce(counter: Int) = ByteArray(8) + ByteBuffer.allocate(4).order(ByteOrder.BIG_ENDIAN).putInt(counter).array()

    @Test(timeout = 30_000)
    fun theChannelsNonceAndPaddingAreChromiumsCrypter() { // v2_handshake.cc Crypter::Encrypt / Decrypt
        val write = ByteArray(32) { 2 }
        val phone = Channel(read = ByteArray(32) { 1 }, write = write)
        for (counter in 0..257) {
            val message = ByteArray(counter % 40) { 5 }
            val sealed = phone.seal(message)
            val plain = Cipher.getInstance("AES/GCM/NoPadding")
                .apply { init(Cipher.DECRYPT_MODE, SecretKeySpec(write, "AES"), GCMParameterSpec(128, chromiumNonce(counter))) }.doFinal(sealed)
            // Padding: up to a multiple of 32 bytes; zeros, and the last byte the number of zeros before it.
            assertEquals(0, plain.size % 32)
            val zeros = plain.last().toInt() and 0xff
            assertEquals(plain.size - 1 - zeros, message.size)
            assertArrayEquals(message, plain.copyOf(message.size))
            assertTrue(plain.copyOfRange(message.size, plain.size - 1).all { it == 0.toByte() })
        }
    }

    @Test(timeout = 30_000)
    fun aMessageThatDoesNotOpenDoesNotMoveTheReadCounter() { // v2_handshake.cc Crypter::Decrypt: ++read_sequence_num_ only after Open
        val key = ByteArray(32) { 3 }
        val phone = Channel(read = key, write = ByteArray(32))
        fun chromiumSeal(counter: Int, padded: ByteArray) = Cipher.getInstance("AES/GCM/NoPadding")
            .apply { init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, chromiumNonce(counter))) }.doFinal(padded)
        val padded = ByteArray(32).also { it[0] = 1; it[1] = 4; it[31] = 29 } // "01 04" (CTAP getInfo) and 29 zeros
        assertThrows(AEADBadTagException::class.java) { phone.open(ByteArray(48)) }
        assertArrayEquals(byteArrayOf(1, 4), phone.open(chromiumSeal(0, padded)))
        assertArrayEquals(byteArrayOf(1, 4), phone.open(chromiumSeal(1, padded)))
    }

    @Test(timeout = 30_000)
    fun thePostHandshakeMessageIsRevisionOneAsChromiumReadsIt() { // fido_tunnel_device.cc kWaitingForPostHandshakeMessage
        // Chromium reads it as plain CBOR first (revision 1; padded means revision 0), a map whose key 1 is the getInfo
        // answer as a byte string without its status byte (Chromium adds kSuccess itself when asked for getInfo).
        val aaguid = KeyScope.of("login.example.org")!!.aaguid
        val greeting = CborIn.decode(Hybrid.greeting(aaguid)) as Map<*, *>
        val info = greeting[1L] as ByteArray
        assertEquals(0xa4, info[0].toInt() and 0xff) // a map of 4, not a status byte
        assertTrue(CborIn.decode(info) is Map<*, *>)
    }

    @Test(timeout = 30_000)
    fun theComputersHandshakeBuiltAsChromiumBuildsItOpensHere() { // v2_handshake.cc HandshakeInitiator::BuildInitialMessage (KNpsk0)
        // Chromium's initiator: prologue {1}, the QR's static point, MixKeyAndHash(psk), its ephemeral point mixed into the
        // hash and the key, then an empty sealed payload: 65 + 16 bytes. The tests' computer ([Noise.start]) does exactly
        // that; this pins the size and that the phone answers with its own point and a sealed empty payload.
        val static = Hybrid.newKeyPair()
        val psk = ByteArray(32) { 9 }
        val hello = Noise(static.public as ECPublicKey, psk).start(Hybrid.newKeyPair())
        assertEquals(65 + 16, hello.size)
        assertEquals(4, hello[0].toInt())
        val (answer, _) = Noise(static.public as ECPublicKey, psk).respond(hello, static.public as ECPublicKey)
        assertEquals(65 + 16, answer.size)
        assertEquals(4, answer[0].toInt())
    }
}
