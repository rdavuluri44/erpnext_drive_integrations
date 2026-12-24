package com.example.erp.core.hybrid

import com.example.erp.core.Asserted
import com.example.erp.core.Cbor
import com.example.erp.core.WebAuthn
import java.math.BigInteger
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.charset.CharacterCodingException
import java.nio.charset.CodingErrorAction
import java.security.GeneralSecurityException
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import javax.crypto.Cipher
import javax.crypto.KeyAgreement
import javax.crypto.Mac
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * The own QR route (P82; owner 26 Nov 2026: "a separate, removable part, retired when no phone below Android 14 is
 * left"): the phone side of the FIDO hybrid transport (CTAP 2.2 section 11.5, earlier caBLE v2). A computer's browser
 * shows a QR code; the phone reads it, opens a tunnel at the relay, announces itself over Bluetooth, agrees an
 * encrypted channel with the computer and answers one getAssertion after one fingerprint match. No key is ever made on
 * this route (makeCredential is refused before anything is asked, H11).
 * The two protections the owner kept: the Bluetooth nearness check (the channel's shared secret comes from the
 * advert, so only a computer that heard this phone can talk to it) and the browser's own origin check (the computer's
 * browser writes the client data and hands only its hash, `ClientData.supplied` without an origin).
 *
 * Ported from the owner's P82 trial (`mobile/trials/passkey-android`, `Hybrid.kt`, `HybridActivity.kt`, run on the Samsung
 * on Android 13 against Chrome on Windows, 26 Nov). Written from the public standard; microG GmsCore's
 * play-services-fido (Apache-2.0) was the trial's reference for the layouts; no file copied.
 *
 * Pure Kotlin, so every row is tested on a computer (`HybridTest`). The crypto is the platform's (`javax.crypto`,
 * `java.security`): ECDH P-256, AES-256-GCM, AES-256 for the one advert block, HMAC-SHA256, SHA-256. Hand-written
 * here, as protocol glue on top of those: HKDF (RFC 5869, two HMAC steps; the platform has none before Android 14),
 * the Noise KNpsk0 steps, the decompression of the QR code's point with an explicit on-curve check, the QR digits,
 * a strict CBOR reader, and the CTAP2 layouts.
 *
 * Nothing here is removable piecemeal: the app drops the route by `HybridRoute.ON` (app `hybrid/`), and nothing outside
 * `hybrid` packages uses what is in them.
 *
 * Path table (one test per row in `HybridTest`):
 *
 * | Row | Way in | Result |
 * |:--|:--|:--|
 * | H1  | text not `FIDO:/` and digits, digits out of range, not a CBOR map, no key or secret, wrong sizes, a point not on the curve | refused before anything opens: "not a sign-in code" |
 * | H2  | the same code a second time in this app run | refused: "already used" |
 * | H3  | a second sign-in while one is open | refused: "another is open"; the first goes on |
 * | H4  | the relay gives no 3-byte routing ID | ended: the relay's sentence; nothing announced |
 * | H5  | the computer's first message from a computer that did not hear this phone's advert (a stranger: another psk) | ended: "did not prove"; nothing answered |
 * | H6  | the first message not 81 bytes, or its point not on the curve | ended as H5 |
 * | H7  | after the handshake a damaged, cut or replayed frame | ended: "damaged"; nothing signed |
 * | H8  | an empty frame | ended as H7 (the standard: a protocol error) |
 * | H9  | getInfo | answered, any time before the end |
 * | H10 | getAssertion for a site other than this deployment's sign-in host (`KeyScope`) | CTAP "operation denied", ended: "not our site"; no fingerprint asked |
 * | H11 | makeCredential (command 1), at any point | CTAP "invalid command" before anything is read, ended: "does not make keys for a computer"; no fingerprint asked, no key made |
 * | H12 | a request whose CBOR is damaged or lacks a required field; option "up" false (S2) | CTAP "invalid CBOR" / "missing parameter" / "invalid option", ended |
 * | H13 | a good request | one ask for one fingerprint match; the answer sealed and counted as given only once it was sent (a failed send: not answered); nothing else is asked in this sign-in |
 * | H14 | a second getAssertion in the same sign-in | CTAP "operation denied"; the first stands |
 * | H15 | an unknown CTAP command, among them command 0 after the answer (the trial's two-byte message) | CTAP "invalid command"; logged as its type and command number only |
 * | H16 | an update message (type 2) or any other type | ignored, logged as its type only (no linking is offered) |
 * | H17 | shutdown (type 0) before the answer | ended: "the computer ended it"; nothing signed |
 * | H18 | after the answer: shutdown, the relay closed, the after-answer time passing, the person leaving, a phone fault | ended: done (the computer has the answer); the sign-in's own time limit no longer applies |
 * | H19 | fingerprint cancelled, no key here, chip trouble | the matching CTAP status sent, ended with the plain sentence |
 * | H20 | a time limit passing: the relay, the computer's first message, its request, the whole sign-in | ended: "did not answer in time" |
 * | H21 | more messages than a sign-in needs | ended as H7 |
 * | H22 | credential-list entries whose type is not "public-key" (L2) | skipped; a list of only such entries: CTAP "no credentials", ended: "no key here" |
 * | H23 | any end (L3) | the code's secret, the handshake's keys and the channel's keys filled with zeros; nothing is sealed afterwards |
 * | H24 | a code whose kind is "mc" (make a key), or a kind other than "ga" | refused at scan time ("no new key" / "not a sign-in code"); no relay, no advert |
 */
object Hybrid {
    /** The standard's relay number 0, run by Google (owner, 26 Nov 2026: this relay until the route is retired). */
    const val RELAY = 0
    const val RELAY_HOST = "cable.ua5v.com"

    /** The FIDO service number the advert is sent under (16-bit 0xFFF9 in the Bluetooth base number). */
    const val SERVICE_UUID = "0000fff9-0000-1000-8000-00805f9b34fb"
    const val SUBPROTOCOL = "fido.cable"

    // Time limits (H20). The relay answers within a second in the trial; the computer's handshake came 3 s after the scan.
    const val CONNECT_MS = 20_000L
    const val HANDSHAKE_MS = 60_000L
    const val REQUEST_MS = 60_000L
    const val SESSION_MS = 180_000L

    /** How long the tunnel is kept after the answer, for the computer's shutdown. */
    const val AFTER_ANSWER_MS = 10_000L

    /** H21: a sign-in takes about five messages from the computer. */
    const val MAX_MESSAGES = 32
    const val MAX_MESSAGE_BYTES = 65_536

    private const val HMAC = "HmacSHA256"
    internal val PRIME = BigInteger("ffffffff00000001000000000000000000000000ffffffffffffffffffffffff", 16)
    private val THREE = BigInteger.valueOf(3)
    private val TWO = BigInteger.valueOf(2)

    /** The platform's own P-256 parameters (a key made once), so no curve constant but the prime is written here. */
    internal val P256: ECParameterSpec by lazy { (newKeyPair().public as ECPublicKey).params }

    /** What the computer's QR code says: its key for this sign-in, the one-time secret, and the asked kind ("ga", "mc"). */
    class Qr internal constructor(val peerKey: ECPublicKey, secret: ByteArray, val requestType: String?) {
        private val bytes = secret.copyOf()
        val secret: ByteArray get() = bytes.copyOf()

        /**
         * H24 (owner's K11 review, 17 Dec 2026): why this code is refused at scan time, before any relay connection or
         * advert, or null for a sign-in (no kind, or "ga"). "mc" asks to make a key, which this route never does.
         */
        val refusal: String? get() = when (requestType) {
            null, "ga" -> null
            "mc" -> HybridWords.NO_NEW_KEY
            else -> HybridWords.NOT_A_CODE
        }

        /** L3: called when the sign-in ends. */
        fun wipe() = bytes.fill(0)

        /** What [Gate] remembers of a used code: never the secret itself. */
        val fingerprint: String get() = WebAuthn.b64url(WebAuthn.sha256(bytes))
    }

    // ---- QR code (H1) --------------------------------------------------------------------------------------------

    /** "FIDO:/" then digits: every 17 digits are 7 bytes (a little-endian number); a shorter tail holds fewer. */
    fun digitsToBytes(digits: String): ByteArray {
        val tail = intArrayOf(0, 3, 5, 8, 10, 13, 15)
        val extra = tail.indexOf(digits.length % 17)
        require(extra >= 0 && digits.length <= 4096 && digits.all { it in '0'..'9' }) { "not a sign-in QR code" }
        val out = ByteArray(digits.length / 17 * 7 + extra)
        var at = 0
        for (chunk in digits.chunked(17)) {
            val size = if (chunk.length == 17) 7 else extra
            val bytes = ByteBuffer.allocate(8).order(ByteOrder.LITTLE_ENDIAN).putLong(chunk.toLong()).array()
            require(bytes.drop(size).all { it == 0.toByte() }) { "QR digits out of range" }
            bytes.copyInto(out, at, 0, size)
            at += size
        }
        return out
    }

    /** H1. Throws [IllegalArgumentException] for anything that is not a computer's sign-in code. */
    fun parseQr(text: String): Qr {
        require(text.startsWith("FIDO:/", ignoreCase = true)) { "not a sign-in QR code" }
        val map = CborIn.decode(digitsToBytes(text.substring(6))) as? Map<*, *> ?: throw IllegalArgumentException("QR content is not a map")
        val key = map[0L] as? ByteArray ?: throw IllegalArgumentException("QR has no key")
        val secret = map[1L] as? ByteArray ?: throw IllegalArgumentException("QR has no secret")
        require(secret.size == 16) { "QR secret has the wrong size" }
        // As Chromium's parser (`qr::Parse`, its KnownQRs cases): the known optional fields must have their type.
        require(map[2L] == null || map[2L] is Long) { "QR domain count is not a number" }
        require(map[4L] == null || map[4L] is Boolean) { "QR linking flag is not true or false" }
        require(map[5L] == null || map[5L] is String) { "QR request type is not text" }
        return Qr(decompress(key), secret, map[5L] as String?)
    }

    // ---- points --------------------------------------------------------------------------------------------------

    /** A 33-byte compressed P-256 point to a key: y = sqrt(x^3 - 3x + b) mod p (p = 3 mod 4), its sign from the first byte. */
    fun decompress(point: ByteArray): ECPublicKey {
        require(point.size == 33 && (point[0] == 2.toByte() || point[0] == 3.toByte())) { "not a compressed P-256 point" }
        val x = BigInteger(1, point.copyOfRange(1, 33))
        require(x < PRIME) { "point is not on the curve" }
        val square = rhs(x)
        var y = square.modPow(PRIME.add(BigInteger.ONE).shiftRight(2), PRIME)
        require(y.modPow(TWO, PRIME) == square) { "point is not on the curve" }
        if (y.testBit(0) != (point[0] == 3.toByte())) y = PRIME.subtract(y).mod(PRIME)
        return key(x, y)
    }

    private fun rhs(x: BigInteger): BigInteger = x.modPow(THREE, PRIME).subtract(x.multiply(THREE)).add(P256.curve.b).mod(PRIME)

    /** True only for a real point of P-256, checked here and never left to the platform. */
    fun onCurve(x: BigInteger, y: BigInteger): Boolean =
        x.signum() >= 0 && y.signum() >= 0 && x < PRIME && y < PRIME && y.modPow(TWO, PRIME) == rhs(x)

    private fun key(x: BigInteger, y: BigInteger): ECPublicKey {
        require(onCurve(x, y)) { "point is not on the curve" }
        return KeyFactory.getInstance("EC").generatePublic(ECPublicKeySpec(ECPoint(x, y), P256)) as ECPublicKey
    }

    /** The 65-byte form 04 | x | y. */
    fun uncompressed(key: ECPublicKey): ByteArray = byteArrayOf(4) + fixed32(key.w.affineX) + fixed32(key.w.affineY)

    fun fromUncompressed(bytes: ByteArray): ECPublicKey {
        require(bytes.size == 65 && bytes[0] == 4.toByte()) { "not an uncompressed P-256 point" }
        return key(BigInteger(1, bytes.copyOfRange(1, 33)), BigInteger(1, bytes.copyOfRange(33, 65)))
    }

    private fun fixed32(n: BigInteger): ByteArray {
        val bytes = n.toByteArray().let { if (it.size > 32) it.copyOfRange(it.size - 32, it.size) else it }
        return ByteArray(32 - bytes.size) + bytes
    }

    fun newKeyPair(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

    internal fun sharedSecret(mine: PrivateKey, theirs: ECPublicKey): ByteArray =
        KeyAgreement.getInstance("ECDH").apply { init(mine); doPhase(theirs, true) }.generateSecret()

    // ---- key derivation ------------------------------------------------------------------------------------------

    internal fun hmac(key: ByteArray, vararg parts: ByteArray): ByteArray =
        Mac.getInstance(HMAC).apply { init(SecretKeySpec(key, HMAC)); parts.forEach { update(it) } }.doFinal()

    /** HKDF-SHA256 (RFC 5869): extract with the salt (32 zero bytes when empty), then expand. */
    fun hkdf(secret: ByteArray, salt: ByteArray, info: ByteArray, length: Int): ByteArray {
        require(length in 1..255 * 32)
        val prk = hmac(if (salt.isEmpty()) ByteArray(32) else salt, secret)
        var block = ByteArray(0)
        var out = ByteArray(0)
        var counter = 1
        while (out.size < length) {
            block = hmac(prk, block, info, byteArrayOf(counter++.toByte()))
            out += block
        }
        return out.copyOf(length)
    }

    /** The standard's purposes, written as 4 little-endian bytes: 1 the advert key, 2 the tunnel ID, 3 the psk. */
    private fun derive(secret: ByteArray, salt: ByteArray, purpose: Int, length: Int) = hkdf(secret, salt, byteArrayOf(purpose.toByte(), 0, 0, 0), length)

    fun eidKey(qrSecret: ByteArray) = derive(qrSecret, ByteArray(0), 1, 64)
    fun tunnelId(qrSecret: ByteArray) = derive(qrSecret, ByteArray(0), 2, 16)
    fun psk(qrSecret: ByteArray, advertPlaintext: ByteArray) = derive(qrSecret, advertPlaintext, 3, 32)

    /** The relay's address for a new tunnel: `/cable/new/<tunnel ID in upper-case hex>` (L1: Chromium's `base::HexEncode`). */
    fun tunnelPath(qrSecret: ByteArray): String = tunnelId(qrSecret).let { id -> "/cable/new/" + id.joinToString("") { "%02X".format(it) }.also { id.fill(0) } }

    /** The routing ID from the relay's `X-Cable-Routing-Id` header: exactly 3 bytes in hex, else null (H4). */
    fun routingId(header: String?): ByteArray? {
        if (header == null || header.length != 6 || !header.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) return null
        return ByteArray(3) { header.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }

    // ---- Bluetooth advert ----------------------------------------------------------------------------------------

    /** The 16 bytes inside the advert: flags 0, a 10-byte random nonce, the tunnel's 3-byte routing ID, the relay's number. */
    fun advertPlaintext(nonce: ByteArray, routingId: ByteArray, relayId: Int = RELAY): ByteArray {
        require(nonce.size == 10 && routingId.size == 3 && relayId in 0..0xffff)
        return byteArrayOf(0) + nonce + routingId + byteArrayOf(relayId.toByte(), (relayId shr 8).toByte())
    }

    private fun block(mode: Int, eidKey: ByteArray, data: ByteArray): ByteArray =
        Cipher.getInstance("AES/ECB/NoPadding").apply { init(mode, SecretKeySpec(eidKey.copyOf(32), "AES")) }.doFinal(data)

    /** The 20 advertised bytes: the plaintext as one AES-256 block, and 4 bytes of HMAC so the computer finds its own. */
    fun advert(eidKey: ByteArray, plaintext: ByteArray): ByteArray {
        require(eidKey.size == 64 && plaintext.size == 16)
        val sealed = block(Cipher.ENCRYPT_MODE, eidKey, plaintext)
        return sealed + hmac(eidKey.copyOfRange(32, 64), sealed).copyOf(4)
    }

    /** What the computer does with an advert it hears (the computer's side, for the tests): null when it is not for this QR code. */
    fun readAdvert(eidKey: ByteArray, advert: ByteArray): ByteArray? {
        if (advert.size != 20) return null
        val sealed = advert.copyOf(16)
        if (!MessageDigest.isEqual(hmac(eidKey.copyOfRange(32, 64), sealed).copyOf(4), advert.copyOfRange(16, 20))) return null
        return block(Cipher.DECRYPT_MODE, eidKey, sealed).takeIf { it[0] == 0.toByte() }
    }

    // ---- CTAP2 inside the channel --------------------------------------------------------------------------------

    const val FRAME_SHUTDOWN = 0
    const val FRAME_CTAP = 1
    const val FRAME_UPDATE = 2
    const val CMD_MAKE_CREDENTIAL = 1
    const val CMD_GET_ASSERTION = 2
    const val CMD_GET_INFO = 4
    const val STATUS_OK = 0x00
    const val STATUS_INVALID_COMMAND = 0x01
    const val STATUS_INVALID_CBOR = 0x12
    const val STATUS_MISSING_PARAMETER = 0x14
    const val STATUS_OPERATION_DENIED = 0x27
    const val STATUS_INVALID_OPTION = 0x2c
    const val STATUS_NO_CREDENTIALS = 0x2e

    /** getInfo's options {"rk": true, "up": true, "uv": true}, canonical: the core writer takes no true or false. */
    private val OPTIONS = byteArrayOf(0xa3.toByte(), 0x62, 0x72, 0x6b, 0xf5.toByte(), 0x62, 0x75, 0x70, 0xf5.toByte(), 0x62, 0x75, 0x76, 0xf5.toByte())

    /**
     * "Who are you" (the trial's, with the owner's AAGUID): 1 versions (S3: only "FIDO_2_0", nothing of 2.1 is claimed), 3 AAGUID, 4 options (keys on the device, the person
     * verified by the phone), 9 transports; a map of 4 in canonical key order.
     */
    fun info(aaguid: ByteArray): ByteArray =
        byteArrayOf(0xa4.toByte()) + Cbor.encode(1L) + Cbor.encode(listOf("FIDO_2_0")) + Cbor.encode(3L) + Cbor.encode(aaguid) +
            Cbor.encode(4L) + OPTIONS + Cbor.encode(9L) + Cbor.encode(listOf("internal", "hybrid"))

    /** The first message after the handshake (no type byte, the standard's post-handshake message): key 1, getInfo. */
    fun greeting(aaguid: ByteArray): ByteArray = Cbor.encode(mapOf(1L to info(aaguid)))

    /** A sign-in's answer (1 credential, 2 authData, 3 signature, 4 user). */
    fun signInAnswer(signed: Asserted): ByteArray =
        byteArrayOf(STATUS_OK.toByte()) + Cbor.encode(
            mapOf(
                1L to mapOf("id" to signed.credentialId, "type" to "public-key"),
                2L to signed.authenticatorData,
                3L to signed.signature,
                4L to mapOf("id" to signed.userHandle),
            ),
        )
}

/**
 * The Noise handshake KNpsk0 with P-256, AES-256-GCM and SHA-256 (CTAP 2.2 section 11.5). The computer starts (its
 * static key is in the QR code); the phone answers. The psk comes from the advert, so only a computer that heard this
 * phone gets a channel. Every key here is used once (each mixKey starts a new key), so the nonce stays 0.
 */
class Noise(peerStatic: ECPublicKey, psk: ByteArray) {
    private var hash: ByteArray = "Noise_KNpsk0_P256_AESGCM_SHA256".toByteArray(Charsets.US_ASCII).copyOf(32)
    private var chain: ByteArray = hash.copyOf()
    private var key = ByteArray(32)

    init {
        mixHash(byteArrayOf(1)) // prologue: the QR code's holder starts
        mixHash(Hybrid.uncompressed(peerStatic))
        val (c, h, k) = expand(psk, 3)
        chain = c
        mixHash(h)
        key = k
    }

    private fun mixHash(data: ByteArray) {
        hash = WebAuthn.sha256(hash + data)
    }

    private fun expand(material: ByteArray, count: Int): List<ByteArray> {
        val prk = Hybrid.hmac(chain, material)
        var block = ByteArray(0)
        return (1..count).map { n -> Hybrid.hmac(prk, block, byteArrayOf(n.toByte())).also { block = it } }
    }

    private fun mixKey(material: ByteArray) = expand(material, 2).let {
        chain = it[0]
        key = it[1]
    }

    /** L3: the handshake's secrets, filled with zeros once the channel is agreed or the sign-in ends. */
    fun wipe() {
        hash.fill(0)
        chain.fill(0)
        key.fill(0)
    }

    private fun gcm(mode: Int, data: ByteArray): ByteArray =
        Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(mode, SecretKeySpec(key, "AES"), GCMParameterSpec(128, ByteArray(12)))
            updateAAD(hash)
        }.doFinal(data)

    /**
     * H5, H6: reads the computer's first message (its ephemeral point and an empty sealed payload, 81 bytes) and
     * writes the phone's answer. Throws [GeneralSecurityException] or [IllegalArgumentException] for a stranger.
     */
    fun respond(message: ByteArray, peerStatic: ECPublicKey, phone: KeyPair = Hybrid.newKeyPair()): Pair<ByteArray, Channel> {
        require(message.size == 65 + 16) { "the handshake message has the wrong size" }
        val theirs = message.copyOf(65)
        val theirKey = Hybrid.fromUncompressed(theirs)
        mixHash(theirs)
        mixKey(theirs)
        val sealed = message.copyOfRange(65, message.size)
        gcm(Cipher.DECRYPT_MODE, sealed) // fails unless the computer knows the QR secret and heard the advert
        mixHash(sealed)

        val mine = Hybrid.uncompressed(phone.public as ECPublicKey)
        mixHash(mine)
        mixKey(mine)
        Hybrid.sharedSecret(phone.private, theirKey).let { mixKey(it); it.fill(0) } // ee
        Hybrid.sharedSecret(phone.private, peerStatic).let { mixKey(it); it.fill(0) } // se
        val answer = gcm(Cipher.ENCRYPT_MODE, ByteArray(0))
        mixHash(answer)
        val keys = expand(ByteArray(0), 2)
        return (mine + answer) to Channel(read = keys[0], write = keys[1])
    }

    /** The computer's side (the initiator), for the tests' simulated computer only; the phone never starts a handshake. */
    fun start(computer: KeyPair): ByteArray {
        val mine = Hybrid.uncompressed(computer.public as ECPublicKey)
        mixHash(mine)
        mixKey(mine)
        val sealed = gcm(Cipher.ENCRYPT_MODE, ByteArray(0))
        mixHash(sealed)
        return mine + sealed
    }

    fun finish(answer: ByteArray, computer: KeyPair, computerStatic: PrivateKey): Channel = finish(answer, computer, computerStatic, checkAnswer = true)

    /** For the tests only (internal: not seen outside core): the attacker goes on with the keys it got even when the answer did not open. */
    internal fun finish(answer: ByteArray, computer: KeyPair, computerStatic: PrivateKey, checkAnswer: Boolean): Channel {
        val theirs = answer.copyOf(65)
        mixHash(theirs)
        mixKey(theirs)
        mixKey(Hybrid.sharedSecret(computer.private, Hybrid.fromUncompressed(theirs)))
        mixKey(Hybrid.sharedSecret(computerStatic, Hybrid.fromUncompressed(theirs)))
        if (checkAnswer) gcm(Cipher.DECRYPT_MODE, answer.copyOfRange(65, answer.size))
        val keys = expand(ByteArray(0), 2)
        return Channel(read = keys[1], write = keys[0])
    }
}

/**
 * After the handshake: each message padded to a multiple of 32 bytes (the last byte says how many zero bytes come
 * before it) and sealed with AES-256-GCM, the nonce a per-direction counter, big-endian in the last 4 of 12 bytes.
 * A replayed or reordered message fails (H7): the counter has moved on.
 */
class Channel(read: ByteArray, write: ByteArray) {
    // Owned, not copied: the channel's only copy of each key is the one [wipe] fills.
    private val readKey = read
    private val writeKey = write
    private var readCount = 0
    private var writeCount = 0
    private var wiped = false

    private fun cipher(mode: Int, key: ByteArray, count: Int) = Cipher.getInstance("AES/GCM/NoPadding").apply {
        check(!wiped) { "channel ended" }
        init(mode, SecretKeySpec(key, "AES"), GCMParameterSpec(128, ByteBuffer.allocate(12).putInt(8, count).array()))
    }

    /** L3: the keys filled with zeros; the channel refuses everything afterwards (never a zero key). */
    @Synchronized
    fun wipe() {
        wiped = true
        readKey.fill(0)
        writeKey.fill(0)
    }

    /** Locked: a counter used twice would repeat an AES-GCM nonce. */
    @Synchronized
    fun seal(message: ByteArray): ByteArray {
        check(writeCount < LIMIT) { "channel used up" }
        val padding = 32 - message.size % 32
        val padded = message.copyOf(message.size + padding).also { it[it.lastIndex] = (padding - 1).toByte() }
        return cipher(Cipher.ENCRYPT_MODE, writeKey, writeCount++).doFinal(padded)
    }

    /** Throws [GeneralSecurityException] for a damaged, replayed or foreign message, [IllegalArgumentException] for bad padding. */
    @Synchronized
    fun open(sealed: ByteArray): ByteArray {
        check(readCount < LIMIT) { "channel used up" }
        val padded = cipher(Cipher.DECRYPT_MODE, readKey, readCount).doFinal(sealed)
        readCount++ // only after it opened: a forged message does not move the counter
        require(padded.isNotEmpty()) { "an empty message" }
        val padding = (padded.last().toInt() and 0xff) + 1
        require(padding <= padded.size) { "bad padding" }
        return padded.copyOf(padded.size - padding)
    }

    private companion object {
        /** The standard ends a channel at 2^24 messages; a sign-in needs a handful. */
        const val LIMIT = 1 shl 24
    }
}

/**
 * A strict CBOR reader (RFC 8949) for what a computer sends: whole numbers as Long, byte and text strings (valid
 * UTF-8), arrays, maps with number or text keys (no key twice), true, false, null. Definite lengths only, at most 8
 * deep, nothing left over; a length is never trusted beyond the bytes there. Anything else is refused.
 */
internal object CborIn {
    fun decode(bytes: ByteArray): Any? = Reader(bytes).run { value(0).also { require(at == bytes.size) { "CBOR: extra bytes" } } }

    private class Reader(val bytes: ByteArray) {
        var at = 0

        private fun take(n: Int): ByteArray {
            require(n >= 0 && n <= bytes.size - at) { "CBOR: cut short" }
            return bytes.copyOfRange(at, at + n).also { at += n }
        }

        private fun length(low: Int): Long = when {
            low < 24 -> low.toLong()
            low == 24 -> take(1)[0].toLong() and 0xff
            low == 25 -> ByteBuffer.wrap(take(2)).short.toLong() and 0xffff
            low == 26 -> ByteBuffer.wrap(take(4)).int.toLong() and 0xffffffffL
            low == 27 -> ByteBuffer.wrap(take(8)).long.also { require(it >= 0) { "CBOR: number too large" } }
            else -> throw IllegalArgumentException("CBOR: indefinite or reserved length")
        }

        /** A length or count never exceeds the bytes left; checked before it becomes an Int. */
        private fun count(low: Int): Int = length(low).also { require(it <= bytes.size - at) { "CBOR: impossible length" } }.toInt()

        private fun text(raw: ByteArray): String = try {
            Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
                .decode(ByteBuffer.wrap(raw)).toString()
        } catch (e: CharacterCodingException) {
            throw IllegalArgumentException("CBOR: text is not UTF-8", e)
        }

        fun value(depth: Int): Any? {
            require(depth < 8) { "CBOR: nested too deep" }
            val first = take(1)[0].toInt() and 0xff
            val low = first and 31
            return when (first shr 5) {
                0 -> length(low)
                1 -> -1 - length(low)
                2 -> take(count(low))
                3 -> text(take(count(low)))
                4 -> List(count(low)) { value(depth + 1) }
                5 -> LinkedHashMap<Any?, Any?>().apply {
                    repeat(count(low)) {
                        val key = value(depth + 1)
                        require(key is Long || key is String) { "CBOR: unsupported map key" }
                        require(!containsKey(key)) { "CBOR: a key twice" }
                        put(key, value(depth + 1))
                    }
                }
                else -> when (first) {
                    0xf4 -> false
                    0xf5 -> true
                    0xf6 -> null
                    else -> throw IllegalArgumentException("CBOR: unsupported type")
                }
            }
        }
    }
}
