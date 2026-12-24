package com.example.erp.core

import java.io.ByteArrayOutputStream
import java.math.BigInteger
import java.security.MessageDigest
import java.security.interfaces.ECPublicKey
import java.util.Base64

/**
 * The app's own sign-in key (P82, the owner 2 Dec 2026): the WebAuthn bytes (Level 3; a Level 2 server reads them the same
 * way) that are the same whichever route the owner chooses, a passkey provider for the browser or the app doing the
 * passkey step itself. The key is made and used in the phone's chip (the app's `AppKey`); here are only the bytes
 * around it, so they are tested on any computer. The AAGUID and the relying party are always inputs (the owner's contract
 * and the private settings), never written here.
 *
 * Aligned with the owner's P82 trial app (`mobile/trials/passkey-android`, `WebAuthn.kt`, decided 26 Nov): the same byte
 * formats, flags, credential-ID size and signed bytes, and its test vectors pass here too (`WebAuthnTest`). Two
 * differences, both stricter: map keys are sorted into canonical order instead of kept as given (the same bytes for
 * every structure here), and the client data the app writes itself follows the spec's serialisation exactly.
 *
 * The client data comes one of three ways, so every route fits: the app writes it itself ([CreateRequest.own]: the
 * app signing in for itself); a caller whose origin Android verified hands its hash ([CreateRequest.supplied]: the
 * phone's browser or Google Play services through the passkey service on Android 14+); or the computer's browser
 * hands its hash through the app's own QR route ([CreateRequest.fromHybrid], where the browser checks its own origin
 * and Bluetooth proves nearness). Verifying the caller is the route's job (the trial's `Caller.kt`), before a request
 * is built; a missing verification can never pass as the QR case, because that case has its own factory.
 *
 * Every request is for one relying party only, this deployment's own sign-in host ([KeyScope], a private setting):
 * P82 keys exist for our sign-in service and nothing else.
 *
 * Path table (one test per row in `WebAuthnTest`; the app's rows PK15-PK24 are in `AppKey`):
 *
 * | Row  | Way in | Result |
 * |:--|:--|:--|
 * | PK1  | relying-party ID not a lower-case host name with a dot (scheme, path, port, upper case, empty label, an IP, a bare ending) | refused: no request |
 * | PK2  | where the app writes the client data: an origin other than exactly `https://<sign-in host>` (the contract: authentik compares it with its own address and refuses an Android app origin); a verified caller's: not https on that host or below it, or an explicit port 443 or 0 (one trailing "/" is dropped first) | refused |
 * | PK3  | challenge shorter than 16 or longer than 1024 bytes | refused |
 * | PK4  | user handle empty or longer than 64 bytes | refused |
 * | PK5  | AAGUID missing, not 8-4-4-4-12 hex, or all zero | refused; a good one is its 16 bytes in order |
 * | PK6  | client data the app writes | exactly type, challenge (base64url), origin, crossOrigin false, in that order, escaped as the spec says |
 * | PK7  | a hash handed by a verified caller (`supplied`, an origin required) or by the computer's browser (`fromHybrid`) | used as it is when it is 32 bytes and the origin may use the relying party; no client data is invented |
 * | PK8  | authenticator data when the key is made | rpIdHash, flags UP UV AT (BE, BS, ED off), counter 0, AAGUID, ID length, ID, COSE key |
 * | PK9  | the public key | COSE EC2, alg -7, P-256, x and y 32 bytes each, canonical order; any other curve refused |
 * | PK10 | attestation object | canonical CBOR: fmt `android-key`, attStmt {alg -7, sig, x5c leaf first}, authData; no chain refused |
 * | PK11 | the signatures | verify over authData followed by the client data's hash, when made and at sign-in |
 * | PK12 | authenticator data at sign-in | rpIdHash, flags UP UV only, the counter as given (P173: 1 to 2^32-1, big-endian), nothing more |
 * | PK13 | the server names which keys it takes | a key it does not name is not used; no names: any key of that relying party |
 * | PK14 | credential ID | 16 to 1023 bytes, else refused |
 * | PK25 | a relying party other than this deployment's sign-in host, on any route; no sign-in host set | refused: no request |
 * | PK26 | the key kinds the server takes (`pubKeyCredParams`) and the keys it already holds (`excludeCredentials`) | carried in the request; the app refuses without ES256 (-7) and when it holds an excluded key |
 * | PK27 | the owner's AAGUID | written once, in [KeyScope.AAGUID], and parses to its 16 bytes |
 *
 * The counter is 0 when the key is made. At sign-in it tells the route (the owner's P173, contract section 3): odd when the
 * app signs itself in on this phone, even for a computer through the phone, growing at every sign-in; the app keeps
 * it per key (`AppKey`). It proves the route only because it is inside the signed bytes, not that the key is unique.
 */
object WebAuthn {
    const val CREATE = "webauthn.create"
    const val GET = "webauthn.get"
    const val FORMAT = "android-key"

    /** ES256: ECDSA on P-256 with SHA-256, the only kind of key this app makes. */
    const val ES256 = -7L

    /** User present, user verified, attested key data. Backup-eligible and backed up stay off: the key is never synced. */
    const val FLAGS_MADE: Byte = 0x45

    /** User present and user verified only. */
    const val FLAGS_SIGNED: Byte = 0x05

    private const val HTTPS = "https://"
    private val COUNTER = ByteArray(4)
    private val P256_ORDER = BigInteger("ffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551", 16)

    fun b64url(bytes: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)

    fun sha256(bytes: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(bytes)

    /** PK5: the AAGUID in its usual written form, as the owner's contract and the private setting give it. */
    fun aaguid(text: String?): ByteArray? {
        if (text == null || text.length != 36) return null
        val hex = StringBuilder(32)
        for ((i, c) in text.withIndex()) {
            if (i == 8 || i == 13 || i == 18 || i == 23) {
                if (c != '-') return null
            } else if (c in '0'..'9' || c in 'a'..'f' || c in 'A'..'F') hex.append(c) else return null
        }
        val bytes = ByteArray(16) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
        return bytes.takeIf { b -> b.any { it != 0.toByte() } }
    }

    /**
     * PK1: a host name of lower-case letters, digits and hyphens with at least one dot (a bare ending such as "com" is
     * never a site, as in the trial's `siteMayUse`), not an address of numbers.
     */
    fun rpIdOk(rpId: String): Boolean {
        val labels = rpId.split('.')
        return rpId.length in 1..253 && labels.size >= 2 && labels.last().any { it in 'a'..'z' } && labels.all { label ->
            label.length in 1..63 && label.first() != '-' && label.last() != '-' && label.all { it in 'a'..'z' || it in '0'..'9' || it == '-' }
        }
    }

    /** PK2: where the app writes the client data, the origin is exactly the sign-in host's own (P82 contract, 3). */
    fun ownOriginOk(origin: String, rpId: String): Boolean = rpIdOk(rpId) && origin == HTTPS + rpId

    /**
     * PK2: a verified caller's origin (a website's, never an app's): https on the relying party or below it. Credential
     * Manager may hand it with a trailing "/": one is dropped, never more.
     */
    fun originOk(origin: String, rpId: String): Boolean {
        val web = origin.removeSuffix("/")
        if (!web.startsWith(HTTPS)) return false
        val authority = web.removePrefix(HTTPS)
        val host = authority.substringBefore(':')
        if (':' in authority) {
            val port = authority.substringAfter(':')
            // The spec writes no port for 443, so ":443" (and ":0", or a leading zero) never comes from a real browser.
            if (port.length !in 1..5 || !port.all { it in '0'..'9' } || port.startsWith('0') || port == "443" || port.toInt() > 65535) return false
        }
        return rpIdOk(host) && rpIdOk(rpId) && (host == rpId || host.endsWith(".$rpId"))
    }

    /**
     * PK6: the client data the app writes itself, serialised exactly as WebAuthn Level 3 section 5.8.1.1 says.
     * [challengeText]: the challenge's text as the server sent it (FL2: sent back as received, never re-encoded).
     */
    fun clientData(type: String, challenge: ByteArray, origin: String, challengeText: String = b64url(challenge)): ByteArray =
        ("{\"type\":" + ccd(type) + ",\"challenge\":" + ccd(challengeText) + ",\"origin\":" + ccd(origin) + ",\"crossOrigin\":false}")
            .toByteArray(Charsets.UTF_8)

    /** CCDToString (WebAuthn Level 3 section 5.8.1.2). */
    internal fun ccd(text: String): String = buildString(text.length + 2) {
        append('"')
        var i = 0
        while (i < text.length) {
            val point = text.codePointAt(i)
            when {
                point == 0x22 -> append("\\\"")
                point == 0x5C -> append("\\\\")
                point < 0x20 -> append("\\u").append(Integer.toHexString(point).padStart(4, '0'))
                else -> appendCodePoint(point)
            }
            i += Character.charCount(point)
        }
        append('"')
    }

    /** PK9: the public key as COSE EC2 (RFC 9053), alg ES256, curve P-256. */
    fun coseKey(key: ECPublicKey): ByteArray {
        require(key.params.order == P256_ORDER && key.params.curve.field.fieldSize == 256) { "only P-256 keys" }
        return coseKey(key.w.affineX, key.w.affineY)
    }

    /** The trial's form: EC2 key (1: 2), ES256 (3: -7), curve P-256 (-1: 1), x (-2), y (-3). */
    internal fun coseKey(x: BigInteger, y: BigInteger): ByteArray =
        Cbor.encode(mapOf(1L to 2L, 3L to ES256, -1L to 1L, -2L to fixed32(x), -3L to fixed32(y)))

    /** A curve coordinate as exactly 32 bytes (BigInteger adds a sign byte or drops leading zeros). */
    internal fun fixed32(n: BigInteger): ByteArray {
        require(n.signum() >= 0 && n.bitLength() <= 256) { "not a P-256 coordinate" }
        val bytes = n.toByteArray().let { if (it.size > 32) it.copyOfRange(it.size - 32, it.size) else it }
        return ByteArray(32 - bytes.size) + bytes
    }

    /** PK8, PK14: the authenticator data when the key is made. */
    fun registrationData(rpId: String, aaguid: ByteArray, credentialId: ByteArray, key: ECPublicKey): ByteArray {
        require(aaguid.size == 16 && credentialId.size in 16..1023) { "AAGUID 16 bytes, credential ID 16 to 1023" }
        val length = byteArrayOf((credentialId.size shr 8).toByte(), credentialId.size.toByte())
        return sha256(rpId.toByteArray(Charsets.UTF_8)) + FLAGS_MADE + COUNTER + aaguid + length + credentialId + coseKey(key)
    }

    /** PK12: the authenticator data at sign-in. */
    fun assertionData(rpId: String, counter: Long): ByteArray {
        require(counter in 1..0xFFFFFFFFL) { "a sign-in counter is 1 to 2^32-1" }
        val bytes = ByteArray(4) { (counter ushr (24 - 8 * it)).toByte() }
        return sha256(rpId.toByteArray(Charsets.UTF_8)) + FLAGS_SIGNED + bytes
    }

    /** PK11: what the key signs, both when it is made (the attestation) and at every sign-in. */
    fun signedBytes(authData: ByteArray, clientDataHash: ByteArray): ByteArray {
        require(clientDataHash.size == 32) { "a SHA-256 hash" }
        return authData + clientDataHash
    }

    /** PK10: the attestation object, format `android-key` (WebAuthn Level 3 section 8.4). */
    fun attestationObject(authData: ByteArray, signature: ByteArray, chain: List<ByteArray>): ByteArray {
        require(chain.isNotEmpty() && chain.none { it.isEmpty() } && signature.isNotEmpty()) { "a signature and the attestation chain" }
        return Cbor.encode(mapOf("fmt" to FORMAT, "attStmt" to mapOf("alg" to ES256, "sig" to signature, "x5c" to chain), "authData" to authData))
    }
}

/**
 * Which relying party and AAGUID this build's sign-in keys are for (PK25, PK27): the deployment's own sign-in host,
 * from the private settings, and the owner's AAGUID. Every request is checked against it.
 */
class KeyScope private constructor(val rpId: String, val aaguid: ByteArray) {
    companion object {
        /** The owner's fixed AAGUID for ERP Mobile (P82 contract, 2 Dec 2026; not secret). The one place it is written. */
        const val AAGUID = "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"

        /** Null when no sign-in host is set, or it is not a plain host name: then no key is made or used. */
        fun of(signInHost: String, aaguid: String = AAGUID): KeyScope? {
            val id = WebAuthn.aaguid(aaguid) ?: return null
            return if (WebAuthn.rpIdOk(signInHost)) KeyScope(signInHost, id) else null
        }
    }
}

/**
 * The client data a key signs: [json] when the app wrote it, null when a caller handed only its [hash] (the server
 * then reads the client data from that caller, not from the app).
 */
class ClientData private constructor(val json: ByteArray?, val hash: ByteArray) {
    companion object {
        /** PK2, PK3, PK6: the app writes it (it signs in for itself). */
        internal fun own(type: String, rpId: String, origin: String, challenge: ByteArray, challengeText: String = WebAuthn.b64url(challenge)): ClientData? {
            if (!WebAuthn.ownOriginOk(origin, rpId) || challenge.size !in 16..1024) return null
            // FL2: the text sent back must be the challenge itself (base64url, padded or not).
            val same = try {
                java.util.Base64.getUrlDecoder().decode(challengeText).contentEquals(challenge)
            } catch (e: IllegalArgumentException) {
                false
            }
            if (!same) return null
            return WebAuthn.clientData(type, challenge, origin, challengeText).let { ClientData(it, WebAuthn.sha256(it)) }
        }

        /** PK2, PK7: a caller Android verified hands its hash and its origin, which must be the relying party's. */
        internal fun supplied(rpId: String, verifiedOrigin: String, hash: ByteArray): ClientData? =
            if (WebAuthn.originOk(verifiedOrigin, rpId)) fromHybrid(hash) else null

        /** PK7: the computer's browser on the app's own QR route hands its hash; it checks its origin itself. */
        internal fun fromHybrid(hash: ByteArray): ClientData? = if (hash.size == 32) ClientData(null, hash.copyOf()) else null
    }
}

/**
 * What the server asks for when the person's key is made. Built only through [own], [supplied] or [fromHybrid], so it
 * is always one WebAuthn and P82 allow. [algorithms] are the server's `pubKeyCredParams` algorithms, [excluded] its
 * `excludeCredentials` (PK26).
 */
class CreateRequest private constructor(
    val rpId: String,
    val clientData: ClientData,
    val userHandle: ByteArray,
    val aaguid: ByteArray,
    val algorithms: List<Long>,
    val excluded: List<ByteArray>,
    /** True only for [own]: the app's own enrolment, the one route that may replace the same person's held key (PK32). */
    val enrolment: Boolean,
) {
    /** The server takes the only kind of key this app makes; an empty list means ES256 and RS256 (WebAuthn L3 5.1.3). */
    val takesEs256: Boolean get() = algorithms.isEmpty() || WebAuthn.ES256 in algorithms

    fun excludes(credentialId: ByteArray): Boolean = excluded.any { it.contentEquals(credentialId) }

    companion object {
        /**
         * The app's own enrolment (contract section 2), the app writing the client data; only enrolment builds this, and
         * it alone carries [enrolment]. A passkey-service or QR route uses [supplied] or [fromHybrid] and can never get
         * the re-key of PK32 by accident. Null when any part is not allowed (PK1-PK6, PK25): unreadable, nothing is made.
         */
        fun own(
            scope: KeyScope, rpId: String, origin: String, challenge: ByteArray, userHandle: ByteArray,
            algorithms: List<Long>, excluded: List<ByteArray>, challengeText: String = WebAuthn.b64url(challenge),
        ): CreateRequest? = of(scope, rpId, userHandle, algorithms, excluded, enrolment = true) { ClientData.own(WebAuthn.CREATE, rpId, origin, challenge, challengeText) }

        /** A caller Android verified handed the client data's hash and its origin (PK7). */
        fun supplied(
            scope: KeyScope, rpId: String, verifiedOrigin: String, clientDataHash: ByteArray, userHandle: ByteArray,
            algorithms: List<Long>, excluded: List<ByteArray>,
        ): CreateRequest? = of(scope, rpId, userHandle, algorithms, excluded) { ClientData.supplied(rpId, verifiedOrigin, clientDataHash) }

        /** The computer's browser handed the client data's hash through the app's own QR route (PK7). */
        fun fromHybrid(
            scope: KeyScope, rpId: String, clientDataHash: ByteArray, userHandle: ByteArray,
            algorithms: List<Long>, excluded: List<ByteArray>,
        ): CreateRequest? = of(scope, rpId, userHandle, algorithms, excluded) { ClientData.fromHybrid(clientDataHash) }

        private fun of(
            scope: KeyScope, rpId: String, userHandle: ByteArray, algorithms: List<Long>, excluded: List<ByteArray>, enrolment: Boolean = false,
            clientData: () -> ClientData?,
        ): CreateRequest? {
            if (rpId != scope.rpId || userHandle.size !in 1..64 || excluded.any { it.size !in 1..1023 }) return null
            return CreateRequest(rpId, clientData() ?: return null, userHandle.copyOf(), scope.aaguid.copyOf(), algorithms.toList(), excluded.map { it.copyOf() }, enrolment)
        }
    }
}

/** What the server asks for at sign-in. [allowCredentials] empty: the server takes any key of this relying party. */
class GetRequest private constructor(val rpId: String, val clientData: ClientData, val allowCredentials: List<ByteArray>) {
    /** PK13. */
    fun allows(credentialId: ByteArray): Boolean = allowCredentials.isEmpty() || allowCredentials.any { it.contentEquals(credentialId) }

    companion object {
        fun own(scope: KeyScope, rpId: String, origin: String, challenge: ByteArray, allowCredentials: List<ByteArray>): GetRequest? =
            of(scope, rpId, allowCredentials) { ClientData.own(WebAuthn.GET, rpId, origin, challenge) }

        fun supplied(scope: KeyScope, rpId: String, verifiedOrigin: String, clientDataHash: ByteArray, allowCredentials: List<ByteArray>): GetRequest? =
            of(scope, rpId, allowCredentials) { ClientData.supplied(rpId, verifiedOrigin, clientDataHash) }

        fun fromHybrid(scope: KeyScope, rpId: String, clientDataHash: ByteArray, allowCredentials: List<ByteArray>): GetRequest? =
            of(scope, rpId, allowCredentials) { ClientData.fromHybrid(clientDataHash) }

        private fun of(scope: KeyScope, rpId: String, allowCredentials: List<ByteArray>, clientData: () -> ClientData?): GetRequest? {
            if (rpId != scope.rpId || allowCredentials.any { it.size !in 1..1023 }) return null
            return GetRequest(rpId, clientData() ?: return null, allowCredentials.map { it.copyOf() })
        }
    }
}

/**
 * The made key, as the server receives it. [clientDataJson] is null when a verified caller wrote the client data.
 * [attestationObject] holds [authenticatorData], [signature] and [chain].
 */
class Created(
    val credentialId: ByteArray,
    val clientDataJson: ByteArray?,
    val authenticatorData: ByteArray,
    val signature: ByteArray,
    val chain: List<ByteArray>,
) {
    val attestationObject: ByteArray = WebAuthn.attestationObject(authenticatorData, signature, chain)
}

/**
 * b122: the signature and leaf-key checks of py_webauthn's `verify_android_key` (its ECDSA check is OpenSSL's, strict
 * DER), redone on the phone over the very bytes sent; the chain and extension checks are not redone here. Facts only:
 * three true/false answers and three lengths, never a value. [verifies]: [Created.signature] verifies over authData ||
 * the client data's hash with x5c[0]'s public key and ES256. [sameKey]: x5c[0]'s public key is the COSE key in
 * authData. [strictDer]: the signature is canonical DER (minimal, positive integers, nothing after).
 * `AppKey.makeCredential` sends no attestation that fails it (b122: Samsung StrongBox, about half the tries refused).
 */
class AttestationCheck private constructor(
    val verifies: Boolean, val sameKey: Boolean, val strictDer: Boolean, val authDataBytes: Int, val clientDataBytes: Int, val attestationBytes: Int,
) {
    /** All three hold: the server's signature and leaf-key checks pass on these bytes. */
    val passes: Boolean get() = verifies && sameKey && strictDer

    /** The one log line: fixed words, lengths and true/false only. */
    fun line(): String = "key check: authData=$authDataBytes clientData=$clientDataBytes attestation=$attestationBytes verifies=$verifies sameKey=$sameKey strictDer=$strictDer"

    companion object {
        /** [clientDataHash]: the hash the key signed (the client data's when the app wrote it; a caller's otherwise). */
        fun of(created: Created, clientDataHash: ByteArray? = created.clientDataJson?.let(WebAuthn::sha256)): AttestationCheck {
            val leaf = try {
                java.security.cert.CertificateFactory.getInstance("X.509").generateCertificate(created.chain.first().inputStream()).publicKey
            } catch (e: Exception) { // an unreadable leaf is a fact too (false, false), never a crash of the enrolment
                null
            }
            val verifies = leaf != null && clientDataHash != null && try {
                java.security.Signature.getInstance("SHA256withECDSA").run {
                    initVerify(leaf)
                    update(WebAuthn.signedBytes(created.authenticatorData, clientDataHash))
                    verify(created.signature)
                }
            } catch (e: Exception) {
                false
            }
            val sameKey = (leaf as? ECPublicKey)?.let { key -> runCatching { WebAuthn.coseKey(key) }.getOrNull() }
                ?.contentEquals(coseKeyIn(created.authenticatorData)) == true
            val strict = canonical(created.signature)?.contentEquals(created.signature) == true
            return AttestationCheck(verifies, sameKey, strict, created.authenticatorData.size, created.clientDataJson?.size ?: 0, created.attestationObject.size)
        }

        /** The COSE key of registration authData (PK8): after rpIdHash, flags, counter, AAGUID, the ID length and the ID. */
        private fun coseKeyIn(authData: ByteArray): ByteArray? {
            if (authData.size < 55) return null
            val start = 55 + (((authData[53].toInt() and 0xFF) shl 8) or (authData[54].toInt() and 0xFF))
            return if (start < authData.size) authData.copyOfRange(start, authData.size) else null
        }

        /**
         * The same r and s as canonical DER (SEQUENCE { INTEGER r, INTEGER s }, minimal positive integers), read leniently:
         * a long-form length, needless leading zeros, or a missing 0x00 before a high bit (r and s are never negative, so
         * the bytes are read as unsigned). Lossless: the values do not change. Null when it is not two integers of
         * 1 to 256 bits with nothing after.
         */
        fun canonical(sig: ByteArray): ByteArray? {
            var at = 0
            fun length(): Int? {
                if (at >= sig.size) return null
                val first = sig[at++].toInt() and 0xFF
                if (first < 0x80) return first
                if (first != 0x81 || at >= sig.size) return null
                return sig[at++].toInt() and 0xFF
            }
            if (sig.isEmpty() || sig[at++] != 0x30.toByte()) return null
            if (length() != sig.size - at) return null
            val values = List(2) {
                if (at >= sig.size || sig[at++] != 0x02.toByte()) return null
                val n = length() ?: return null
                if (n < 1 || at + n > sig.size) return null
                java.math.BigInteger(1, sig.copyOfRange(at, at + n)).also { at += n }
            }
            if (at != sig.size || values.any { it.signum() <= 0 || it.bitLength() > 256 }) return null
            val body = values.fold(ByteArray(0)) { all, v -> v.toByteArray().let { all + byteArrayOf(0x02, it.size.toByte()) + it } }
            return byteArrayOf(0x30, body.size.toByte()) + body
        }
    }
}

/** One sign-in, as the server receives it. [clientDataJson] is null when a verified caller wrote the client data. */
class Asserted(
    val credentialId: ByteArray,
    val clientDataJson: ByteArray?,
    val authenticatorData: ByteArray,
    val signature: ByteArray,
    val userHandle: ByteArray,
)

/**
 * A minimal, strict CBOR encoder (RFC 8949) for exactly the WebAuthn structures above: whole numbers, byte and text
 * strings, arrays and maps; the shortest head for every length, definite lengths only, map keys in CTAP2 canonical
 * order (shorter encoded key first, then byte by byte), a repeated key refused. Anything else is refused.
 */
internal object Cbor {
    fun encode(value: Any): ByteArray = ByteArrayOutputStream().also { write(it, value) }.toByteArray()

    private fun write(out: ByteArrayOutputStream, value: Any) {
        when (value) {
            is Long -> if (value >= 0) head(out, 0, value) else head(out, 1, -1 - value)
            is Int -> write(out, value.toLong())
            is ByteArray -> {
                head(out, 2, value.size.toLong())
                out.write(value)
            }
            is String -> value.toByteArray(Charsets.UTF_8).let {
                head(out, 3, it.size.toLong())
                out.write(it)
            }
            is List<*> -> {
                head(out, 4, value.size.toLong())
                for (item in value) write(out, requireNotNull(item) { "no empty values in CBOR here" })
            }
            is Map<*, *> -> {
                val entries = value.entries.map { (key, item) ->
                    encode(requireNotNull(key) { "no empty keys" }) to requireNotNull(item) { "no empty values in CBOR here" }
                }.sortedWith { a, b -> canonical(a.first, b.first) }
                require(entries.zipWithNext().none { (a, b) -> a.first.contentEquals(b.first) }) { "a key twice" }
                head(out, 5, entries.size.toLong())
                for ((key, item) in entries) {
                    out.write(key)
                    write(out, item)
                }
            }
            else -> throw IllegalArgumentException("not a WebAuthn CBOR value: ${value::class.java.simpleName}")
        }
    }

    internal fun canonical(a: ByteArray, b: ByteArray): Int {
        if (a.size != b.size) return a.size - b.size
        for (i in a.indices) if (a[i] != b[i]) return (a[i].toInt() and 0xFF) - (b[i].toInt() and 0xFF)
        return 0
    }

    private fun head(out: ByteArrayOutputStream, major: Int, n: Long) {
        val m = major shl 5
        // The additional information 24, 25, 26, 27 says 1, 2, 4, 8 bytes follow.
        val (info, size) = when {
            n < 24 -> n.toInt() to 0
            n < 0x100 -> 24 to 1
            n < 0x10000 -> 25 to 2
            n < 0x100000000L -> 26 to 4
            else -> 27 to 8
        }
        out.write(m or info)
        for (shift in (size - 1) downTo 0) out.write((n ushr (8 * shift)).toInt() and 0xFF)
    }
}
