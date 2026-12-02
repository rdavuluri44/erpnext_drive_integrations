// SPDX-License-Identifier: AGPL-3.0-or-later
// Reference implementation for ERP Mobile's own passkey (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import java.math.BigInteger
import java.net.URI
import java.security.MessageDigest
import java.security.SecureRandom
import java.security.interfaces.ECPublicKey
import java.util.Base64

/*
 * The WebAuthn objects ERP Mobile builds itself, exactly as the sign-in service's contract asks
 * (integrations/authentik/app-keys/CONTRACT.md, sections 1 to 3). The app is its own WebAuthn client and
 * authenticator: it writes the client data, the authenticator data and the attestation object, and the key in
 * Android Keystore signs them after the person's strong biometric. Nothing here touches Android, so every byte is
 * tested on the JVM and cross-checked against the server's own checker (crosscheck/cross_check.py).
 */

/** ERP Mobile's AAGUID (CONTRACT.md section 1; fixed). */
const val APP_AAGUID = "3afe8bda-553a-4a9d-bf07-f7a98be90bd6"

/** COSE algorithm ES256 (ECDSA P-256 with SHA-256). */
const val COSE_ES256 = -7

object B64Url {
    private val encoder = Base64.getUrlEncoder().withoutPadding()
    private val decoder = Base64.getUrlDecoder()
    private val ALPHABET = Regex("[A-Za-z0-9_-]*")

    fun encode(data: ByteArray): String = encoder.encodeToString(data)

    /** Accepts base64url with or without padding; refuses anything else (standard base64 included). */
    fun decode(text: String): ByteArray {
        val bare = text.trimEnd('=')
        require(ALPHABET.matches(bare)) { "not base64url" }
        return decoder.decode(bare)
    }

    fun isBare(text: String): Boolean = text.isNotEmpty() && ALPHABET.matches(text)
}

internal fun sha256(data: ByteArray): ByteArray = MessageDigest.getInstance("SHA-256").digest(data)

internal fun randomBytes(n: Int): ByteArray = ByteArray(n).also { SecureRandom().nextBytes(it) }

/**
 * The sign-in service the app is built for: its address comes from the app's own configuration only, never from a
 * link, an answer or the person (CONTRACT.md 5.6). Its host is the relying party ID, and `https://<host>` is the
 * origin the app writes into every client data it builds itself (CONTRACT.md section 3, "Origin and relying party").
 */
class SignInService(address: String) {
    val origin: String
    val rpId: String

    init {
        val uri = runCatching { URI(address.trimEnd('/')) }.getOrNull()
        require(uri != null && uri.scheme == "https" && uri.rawUserInfo == null && uri.rawQuery == null &&
            uri.rawFragment == null && uri.rawPath.isNullOrEmpty()) { "the sign-in address is https://<host> and nothing else" }
        val host = uri.host
        require(host != null && HOST.matches(host)) { "the sign-in host is lower-case letters, digits, dots and dashes" }
        rpId = host
        // A default port is not written: the browser and the service leave it out of an origin too.
        origin = if (uri.port == -1 || uri.port == 443) "https://$host" else "https://$host:${uri.port}"
    }

    fun url(path: String): String {
        require(path.startsWith("/") && !path.startsWith("//")) { "a path on the sign-in service" }
        return origin + path
    }

    /** True when [address] (absolute, or a path) points at this service and nowhere else. */
    fun owns(address: String): Boolean {
        if (address.startsWith("/") && !address.startsWith("//")) return true
        val uri = runCatching { URI(address) }.getOrNull() ?: return false
        if (uri.scheme != "https" || uri.rawUserInfo != null || uri.host != rpId) return false
        val port = if (uri.port == -1) 443 else uri.port
        val ours = runCatching { URI(origin).port }.getOrDefault(-1).let { if (it == -1) 443 else it }
        return port == ours
    }

    private companion object {
        val HOST = Regex("[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
    }
}

/** The client data JSON. Kept as exact bytes: they are hashed into the attestation challenge and the signature. */
object ClientData {
    fun create(challenge: String, origin: String): ByteArray = build("webauthn.create", challenge, origin)

    fun get(challenge: String, origin: String): ByteArray = build("webauthn.get", challenge, origin)

    private fun build(type: String, challenge: String, origin: String): ByteArray {
        // The challenge goes back exactly as received; a base64url text needs no escaping, so its bytes are certain.
        require(B64Url.isBare(challenge)) { "the challenge is base64url as the service sent it" }
        require(origin.startsWith("https://")) { "the origin is the sign-in service's https address" }
        val fields = linkedMapOf<String, Any?>("type" to type, "challenge" to challenge, "origin" to origin, "crossOrigin" to false)
        return Json.write(fields).toByteArray(Charsets.UTF_8)
    }

    fun hash(clientData: ByteArray): ByteArray = sha256(clientData)
}

/** Authenticator data (WebAuthn level 3, 6.1). */
object AuthData {
    const val UP = 0x01
    const val UV = 0x04
    const val BE = 0x08
    const val BS = 0x10
    const val AT = 0x40
    const val ED = 0x80
    const val MAX_COUNT = 0xFFFFFFFFL

    fun rpIdHash(rpId: String): ByteArray = sha256(rpId.toByteArray(Charsets.UTF_8))

    /**
     * For a registration: rp ID hash, flags UP, UV and AT (BE and BS always 0: the key is never synced or exported;
     * no extensions, so no ED), sign count 0, then the attested credential data: AAGUID, credential ID length (2
     * bytes, big-endian), credential ID, COSE public key.
     */
    fun registration(rpId: String, credentialId: ByteArray, coseKey: ByteArray, aaguid: String = APP_AAGUID): ByteArray {
        require(credentialId.size in 16..1023) { "a credential ID has 16 to 1023 bytes (32 recommended)" }
        return rpIdHash(rpId) + byteArrayOf((UP or UV or AT).toByte()) + u32(0) + aaguidBytes(aaguid) +
            byteArrayOf((credentialId.size ushr 8).toByte(), credentialId.size.toByte()) + credentialId + coseKey
    }

    /** For a sign-in: rp ID hash, flags UP and UV (BE, BS 0), and the signature counter (see [CounterRule]). */
    fun assertion(rpId: String, signCount: Long): ByteArray = rpIdHash(rpId) + byteArrayOf((UP or UV).toByte()) + u32(signCount)

    fun u32(n: Long): ByteArray {
        require(n in 0..MAX_COUNT) { "a signature counter is 0 to 2^32 - 1" }
        return byteArrayOf((n ushr 24).toByte(), (n ushr 16).toByte(), (n ushr 8).toByte(), n.toByte())
    }

    fun aaguidBytes(aaguid: String): ByteArray {
        val hex = aaguid.replace("-", "")
        require(hex.length == 32 && hex.all { it in "0123456789abcdef" }) { "an AAGUID is 32 lower-case hex digits" }
        return ByteArray(16) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }
}

/** The credential's public key as COSE_Key EC2 (`{1: 2, 3: -7, -1: 1, -2: x, -3: y}`). */
object CoseKey {
    private val P256_ORDER = BigInteger("FFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551", 16)

    fun ec2(key: ECPublicKey): ByteArray {
        require(key.params.order == P256_ORDER && key.params.curve.field.fieldSize == 256) { "the key is EC P-256" }
        val x = unsigned32(key.w.affineX)
        val y = unsigned32(key.w.affineY)
        return Cbor.encode(mapOf(1 to 2, 3 to COSE_ES256, -1 to 1, -2 to x, -3 to y))
    }

    /** A coordinate as exactly 32 bytes, big-endian, padded on the left (BigInteger adds or drops leading zeros). */
    fun unsigned32(n: BigInteger): ByteArray {
        require(n.signum() >= 0 && n.bitLength() <= 256) { "a P-256 coordinate" }
        val raw = n.toByteArray()
        val bare = if (raw.size > 32) raw.copyOfRange(raw.size - 32, raw.size) else raw
        return ByteArray(32 - bare.size) + bare
    }
}

/** The registration (CONTRACT.md section 2, step 2). */
object Registration {
    /** 32 random bytes, as the contract recommends. */
    fun newCredentialId(): ByteArray = randomBytes(32)

    /** What the key signs: the authenticator data followed by SHA-256 of the client data. */
    fun toSign(authData: ByteArray, clientData: ByteArray): ByteArray = authData + ClientData.hash(clientData)

    /**
     * The attestation object in the `android-key` format: `{"fmt": "android-key", "attStmt": {"alg": -7, "sig":
     * <signature>, "x5c": [<the Keystore chain, leaf first, DER>]}, "authData": <authenticator data>}`.
     * [signature] is the DER-encoded ECDSA signature the Keystore returns (as WebAuthn wants it for ES256).
     */
    fun attestationObject(authData: ByteArray, signature: ByteArray, chain: List<ByteArray>): ByteArray {
        // The service needs at least the leaf and the certificate that signed it; Keystore returns the full chain.
        require(chain.size in 2..10) { "the Keystore chain: the leaf first, then its issuers (2 to 10 certificates)" }
        val statement = mapOf("alg" to COSE_ES256, "sig" to signature, "x5c" to chain)
        return Cbor.encode(mapOf("fmt" to "android-key", "attStmt" to statement, "authData" to authData))
    }

    /** The answer to `ak-stage-authenticator-webauthn` (step 2). */
    fun answer(credentialId: ByteArray, clientData: ByteArray, attestationObject: ByteArray): Map<String, Any?> {
        val id = B64Url.encode(credentialId)
        return linkedMapOf(
            "component" to "ak-stage-authenticator-webauthn",
            "response" to linkedMapOf(
                "id" to id,
                "rawId" to id,
                "type" to "public-key",
                "response" to linkedMapOf(
                    "clientDataJSON" to B64Url.encode(clientData),
                    "attestationObject" to B64Url.encode(attestationObject),
                    "transports" to listOf("internal"),
                ),
                "authenticatorAttachment" to "platform",
                "clientExtensionResults" to emptyMap<String, Any?>(),
            ),
        )
    }

    /** The answer to the second attestation step, `ak-stage-prompt` (step 3): the same two objects again. */
    fun secondAnswer(clientData: ByteArray, attestationObject: ByteArray): Map<String, Any?> = linkedMapOf(
        "component" to "ak-stage-prompt",
        "app_key_attestation_object" to B64Url.encode(attestationObject),
        "app_key_client_data" to B64Url.encode(clientData),
    )
}

/** A sign-in's assertion (CONTRACT.md section 3). */
object Assertion {
    fun toSign(authData: ByteArray, clientDataHash: ByteArray): ByteArray {
        require(clientDataHash.size == 32) { "SHA-256 of the client data" }
        return authData + clientDataHash
    }

    /** The answer to `ak-stage-authenticator-validate` (3a, step 3). [userHandle] is the `user.id` kept at enrolment. */
    fun answer(credentialId: String, clientData: ByteArray, authData: ByteArray, signature: ByteArray, userHandle: String): Map<String, Any?> =
        linkedMapOf(
            "component" to "ak-stage-authenticator-validate",
            "webauthn" to linkedMapOf(
                "id" to credentialId,
                "rawId" to credentialId,
                "type" to "public-key",
                "response" to linkedMapOf(
                    "clientDataJSON" to B64Url.encode(clientData),
                    "authenticatorData" to B64Url.encode(authData),
                    "signature" to B64Url.encode(signature),
                    "userHandle" to userHandle,
                ),
            ),
        )
}
