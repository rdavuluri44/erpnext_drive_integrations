// SPDX-License-Identifier: AGPL-3.0-or-later
// Test helpers for the app-key reference (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.math.BigInteger
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.PrivateKey
import java.security.PublicKey
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.time.ZoneOffset
import java.time.ZonedDateTime
import java.time.format.DateTimeFormatter
import java.util.Base64

/*
 * Made-up Android key attestations for the tests, generated at run time and never written into the repository: a
 * "fake Google root", an intermediate, and a leaf carrying Android's KeyDescription extension, built exactly as the
 * sign-in service's own test vectors build them (integrations/authentik/app-keys/testvectors.py, `key_description`).
 * The fake root only ever exists in memory or in a temporary folder of the cross-check; no profile names it.
 */

const val DEBUG_DIGEST = "045d3792565b6e46844007c76743bc58cf3bb2f96e7d37cf8fa30751ade2e9ed"
const val PACKAGE = "in.unformat.erp"
const val TEST_RP = "sign-in.example.test"
// Addresses are written as HTTPS + host, so no source line names a host (the app's test_source_names_no_host).
const val HTTPS = "https://"
const val HTTP = "http://"
const val TEST_ORIGIN = "$HTTPS$TEST_RP"
const val FAKE_ROOT_CN = "Fake Google Hardware Attestation Root (tests only)"

/** DER, just enough for certificates and the KeyDescription. */
object Der {
    fun tlv(tag: ByteArray, content: ByteArray): ByteArray {
        val n = content.size
        val length = if (n < 0x80) byteArrayOf(n.toByte()) else {
            val raw = BigInteger.valueOf(n.toLong()).toByteArray().dropWhile { it == 0.toByte() }.toByteArray()
            byteArrayOf((0x80 or raw.size).toByte()) + raw
        }
        return tag + length + content
    }

    fun tlv(tag: Int, content: ByteArray) = tlv(byteArrayOf(tag.toByte()), content)

    fun int(v: Long) = int(BigInteger.valueOf(v))

    fun int(v: BigInteger, tag: Int = 0x02) = tlv(tag, v.toByteArray())

    fun enumerated(v: Long) = int(BigInteger.valueOf(v), 0x0A)

    fun octets(b: ByteArray) = tlv(0x04, b)

    fun seq(vararg items: ByteArray) = tlv(0x30, items.fold(ByteArray(0)) { a, b -> a + b })

    /** SET OF in DER order: the encodings sorted. */
    fun set(vararg items: ByteArray) = tlv(0x31, items.sortedWith(::compareBytes).fold(ByteArray(0)) { a, b -> a + b })

    fun bool(v: Boolean) = tlv(0x01, byteArrayOf(if (v) 0xFF.toByte() else 0))

    fun nul() = tlv(0x05, ByteArray(0))

    fun utf8(s: String) = tlv(0x0C, s.toByteArray(Charsets.UTF_8))

    fun bitString(b: ByteArray) = tlv(0x03, byteArrayOf(0) + b)

    fun oid(dotted: String): ByteArray {
        val parts = dotted.split('.').map { it.toLong() }
        val body = java.io.ByteArrayOutputStream()
        body.write((parts[0] * 40 + parts[1]).toInt())
        for (p in parts.drop(2)) {
            val digits = ArrayList<Int>()
            var v = p
            do { digits.add(0, (v and 0x7F).toInt()); v = v shr 7 } while (v > 0)
            digits.forEachIndexed { i, d -> body.write(if (i < digits.size - 1) d or 0x80 else d) }
        }
        return tlv(0x06, body.toByteArray())
    }

    /** UTCTime up to 2049, GeneralizedTime from 2050 (RFC 5280 4.1.2.5). */
    fun time(t: ZonedDateTime): ByteArray {
        val utc = t.withZoneSameInstant(ZoneOffset.UTC)
        return if (utc.year < 2050) tlv(0x17, utc.format(DateTimeFormatter.ofPattern("yyMMddHHmmss'Z'")).toByteArray())
        else tlv(0x18, utc.format(DateTimeFormatter.ofPattern("yyyyMMddHHmmss'Z'")).toByteArray())
    }

    /** [number] EXPLICIT, context class, constructed; high tag numbers in base 128 (as testvectors.explicit). */
    fun explicit(number: Int, inner: ByteArray): ByteArray {
        if (number < 31) return tlv((0xA0 or number), inner)
        val digits = ArrayList<Int>()
        var n = number
        do { digits.add(0, n and 0x7F); n = n shr 7 } while (n > 0)
        val tag = byteArrayOf(0xBF.toByte()) + ByteArray(digits.size) { i -> (if (i < digits.size - 1) digits[i] or 0x80 else digits[i]).toByte() }
        return tlv(tag, inner)
    }

    fun compareBytes(a: ByteArray, b: ByteArray): Int {
        for (i in 0 until minOf(a.size, b.size)) {
            val d = (a[i].toInt() and 0xFF) - (b[i].toInt() and 0xFF)
            if (d != 0) return d
        }
        return a.size - b.size
    }
}

/** The fields a phone's KeyDescription can vary in, with the values of a genuine ERP Mobile key as defaults. */
data class KdOptions(
    val securityLevel: Long = 1,
    val origin: Long = 0,
    val purposes: List<Long> = listOf(2),
    val bootState: Long = 0,
    val locked: Boolean = true,
    val authType: Long? = 2,
    val noAuthRequired: Boolean = false,
    val authTimeout: Long? = null,
    val packages: List<String> = listOf(PACKAGE),
    val digests: List<String> = listOf(DEBUG_DIGEST),
    val appIdInHardware: Boolean = false,
)

fun keyDescription(challenge: ByteArray, o: KdOptions = KdOptions()): ByteArray {
    val hardware = mutableListOf(
        Der.explicit(1, Der.set(*o.purposes.map { Der.int(it) }.toTypedArray())),
        Der.explicit(2, Der.int(3)),
        Der.explicit(3, Der.int(256)),
        Der.explicit(10, Der.int(1)),
    )
    if (o.noAuthRequired) hardware.add(Der.explicit(503, Der.nul()))
    o.authType?.let { hardware.add(Der.explicit(504, Der.int(it))) }
    o.authTimeout?.let { hardware.add(Der.explicit(505, Der.int(it))) }
    hardware.add(Der.explicit(702, Der.int(o.origin)))
    hardware.add(Der.explicit(704, Der.seq(Der.octets(ByteArray(32) { 0x11 }), Der.bool(o.locked), Der.enumerated(o.bootState), Der.octets(ByteArray(32) { 0x22 }))))
    val infos = Der.set(*o.packages.map { Der.seq(Der.octets(it.toByteArray()), Der.int(1)) }.toTypedArray())
    val sigs = Der.set(*o.digests.map { d -> Der.octets(ByteArray(32) { d.substring(it * 2, it * 2 + 2).toInt(16).toByte() }) }.toTypedArray())
    val appId = Der.explicit(709, Der.octets(Der.seq(infos, sigs)))
    val software = mutableListOf(Der.explicit(701, Der.int(1700000000000L)))
    if (o.appIdInHardware) hardware.add(appId) else software.add(appId)
    return Der.seq(
        Der.int(300), Der.enumerated(o.securityLevel), Der.int(300), Der.enumerated(o.securityLevel),
        Der.octets(challenge), Der.octets(ByteArray(0)),
        Der.seq(*software.toTypedArray()), Der.seq(*hardware.toTypedArray()),
    )
}

fun newP256(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()

fun es256(key: PrivateKey, data: ByteArray): ByteArray = Signature.getInstance("SHA256withECDSA").run {
    initSign(key)
    update(data)
    sign()
}

fun es256Verify(key: PublicKey, data: ByteArray, signature: ByteArray): Boolean = Signature.getInstance("SHA256withECDSA").run {
    initVerify(key)
    update(data)
    verify(signature)
}

/** A fake root, an intermediate under it, and leaves for new keys, as X.509 v3 DER. */
class TestChain {
    private val rootKeys = newP256()
    private val interKeys = newP256()
    private val start: ZonedDateTime = ZonedDateTime.now(ZoneOffset.UTC).minusDays(1).withNano(0)
    val root: ByteArray = cert(FAKE_ROOT_CN, FAKE_ROOT_CN, rootKeys.public, rootKeys.private, start.plusDays(3650), ca = true)
    val intermediate: ByteArray = cert("Fake attestation intermediate", FAKE_ROOT_CN, interKeys.public, rootKeys.private, start.plusDays(3650), ca = true)

    val rootPem: String
        get() = "-----BEGIN CERTIFICATE-----\n" + Base64.getMimeEncoder(64, "\n".toByteArray()).encodeToString(root) + "\n-----END CERTIFICATE-----\n"

    fun leaf(key: PublicKey, extension: ByteArray): ByteArray =
        cert("Android Keystore Key", "Fake attestation intermediate", key, interKeys.private, start.plusDays(36500), ca = false, extension = extension)

    private fun cert(subject: String, issuer: String, key: PublicKey, signer: PrivateKey, notAfter: ZonedDateTime, ca: Boolean, extension: ByteArray? = null): ByteArray {
        val ecdsaSha256 = Der.seq(Der.oid("1.2.840.10045.4.3.2"))
        val extensions = mutableListOf<ByteArray>()
        if (ca) extensions.add(Der.seq(Der.oid("2.5.29.19"), Der.bool(true), Der.octets(Der.seq(Der.bool(true)))))
        if (extension != null) extensions.add(Der.seq(Der.oid("1.3.6.1.4.1.11129.2.1.17"), Der.octets(extension)))
        val tbs = Der.seq(
            Der.explicit(0, Der.int(2)),
            Der.int(BigInteger(1, randomBytes(16)).setBit(120)),
            ecdsaSha256,
            name(issuer),
            Der.seq(Der.time(start), Der.time(notAfter)),
            name(subject),
            key.encoded, // SubjectPublicKeyInfo, DER, as the JCA gives it
            Der.explicit(3, Der.seq(*extensions.toTypedArray())),
        )
        return Der.seq(tbs, ecdsaSha256, Der.bitString(es256(signer, tbs)))
    }

    private fun name(cn: String) = Der.seq(Der.set(Der.seq(Der.oid("2.5.4.3"), Der.utf8(cn))))
}

/**
 * The phone's Keystore and biometric prompt, played in software: keys made in the JCA, leaves made by [TestChain]
 * with the KeyDescription of [kd] and the challenge the reference asked for. Records every signature.
 */
class TestAuthenticator(val chain: TestChain = TestChain(), var kd: KdOptions = KdOptions()) : Authenticator {
    val keys = LinkedHashMap<String, KeyPair>()
    val deleted = ArrayList<String>()
    val signed = ArrayList<Pair<String, ByteArray>>()
    var challenges = ArrayList<ByteArray>()
    private var made = 0

    override fun createKey(kind: KeyKind, attestationChallenge: ByteArray): NewKey {
        val pair = newP256()
        val alias = "appkey-" + kind.name.lowercase() + "-" + (++made)
        keys[alias] = pair
        challenges.add(attestationChallenge)
        val leaf = chain.leaf(pair.public, keyDescription(attestationChallenge, kd))
        return NewKey(alias, pair.public as ECPublicKey, listOf(leaf, chain.intermediate, chain.root))
    }

    override fun sign(alias: String, data: ByteArray): ByteArray {
        val pair = keys[alias] ?: error("no key $alias")
        signed.add(alias to data)
        return es256(pair.private, data)
    }

    override fun deleteKey(alias: String) {
        deleted.add(alias)
        keys.remove(alias)
    }
}

class MemoryRecords : KeyRecordStore {
    val records = LinkedHashMap<KeyKind, KeyRecord>()
    val writes = ArrayList<KeyRecord>()

    @Synchronized
    override fun read(kind: KeyKind): KeyRecord? = records[kind]

    @Synchronized
    override fun write(record: KeyRecord) {
        writes.add(record)
        records[record.kind] = record
    }

    @Synchronized
    override fun delete(kind: KeyKind) {
        records.remove(kind)
    }
}

/** A pretend server: answers by a handler; keeps every request. */
class FakeHttp(private val handler: (HttpRequest) -> HttpResponse) : Http {
    val requests = ArrayList<HttpRequest>()

    override fun send(request: HttpRequest): HttpResponse {
        requests.add(request)
        return handler(request)
    }
}

fun json(status: Int, body: Any?, cookies: List<String> = emptyList()): HttpResponse =
    HttpResponse(status, mapOf("content-type" to listOf("application/json")) + (if (cookies.isEmpty()) emptyMap() else mapOf("set-cookie" to cookies)), Json.write(body).toByteArray())

fun redirectTo(location: String, cookies: List<String> = emptyList()): HttpResponse =
    HttpResponse(302, mapOf("location" to listOf(location)) + (if (cookies.isEmpty()) emptyMap() else mapOf("set-cookie" to cookies)))

@Suppress("UNCHECKED_CAST")
fun HttpRequest.jsonBody(): Map<String, Any?> = Json.obj(body!!.toString(Charsets.UTF_8))

/** A CBOR reader for the tests (definite lengths), to take apart what [Cbor] wrote. */
object CborReader {
    fun read(data: ByteArray): Any? {
        val (v, end) = item(data, 0)
        require(end == data.size) { "bytes after the item" }
        return v
    }

    fun item(d: ByteArray, start: Int): Pair<Any?, Int> {
        var i = start
        val first = d[i++].toInt() and 0xFF
        val major = first shr 5
        val info = first and 31
        var n: Long = when {
            info < 24 -> info.toLong()
            info in 24..27 -> {
                val size = 1 shl (info - 24)
                var v = 0L
                repeat(size) { v = (v shl 8) or (d[i++].toLong() and 0xFF) }
                v
            }
            else -> error("indefinite or reserved")
        }
        return when (major) {
            0 -> n to i
            1 -> (-1 - n) to i
            2 -> d.copyOfRange(i, i + n.toInt()) to (i + n.toInt())
            3 -> String(d, i, n.toInt(), Charsets.UTF_8) to (i + n.toInt())
            4 -> {
                val out = ArrayList<Any?>()
                repeat(n.toInt()) { val (v, e) = item(d, i); out.add(v); i = e }
                out to i
            }
            5 -> {
                val out = LinkedHashMap<Any?, Any?>()
                while (n-- > 0) {
                    val (k, e) = item(d, i)
                    val (v, e2) = item(d, e)
                    out[k] = v
                    i = e2
                }
                out to i
            }
            7 -> when (info) { 20 -> false to i; 21 -> true to i; 22 -> null to i; else -> error("simple $info") }
            else -> error("major $major")
        }
    }
}

fun hex(b: ByteArray) = b.joinToString("") { "%02x".format(it) }

fun unhex(s: String) = ByteArray(s.length / 2) { s.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
