// SPDX-License-Identifier: AGPL-3.0-or-later
// Tests of the app-key reference (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigInteger

class CborTest {
    private fun enc(v: Any?) = hex(Cbor.encode(v))

    @Test
    fun `the examples of RFC 8949 appendix A`() {
        val examples = listOf<Pair<Any?, String>>(
            0 to "00", 1 to "01", 10 to "0a", 23 to "17", 24 to "1818", 25 to "1819", 100 to "1864", 1000 to "1903e8",
            1000000 to "1a000f4240", 1000000000000L to "1b000000e8d4a51000", Long.MAX_VALUE to "1b7fffffffffffffff",
            -1 to "20", -10 to "29", -100 to "3863", -1000 to "3903e7",
            ByteArray(0) to "40", byteArrayOf(1, 2, 3, 4) to "4401020304",
            "" to "60", "a" to "6161", "IETF" to "6449455446", "\"\\" to "62225c", "\u00fc" to "62c3bc", "\u6c34" to "63e6b0b4",
            emptyList<Any>() to "80", listOf(1, 2, 3) to "83010203", listOf(1, listOf(2, 3), listOf(4, 5)) to "8301820203820405",
            (1..25).toList() to "98190102030405060708090a0b0c0d0e0f101112131415161718181819",
            emptyMap<String, Any>() to "a0", mapOf(1 to 2, 3 to 4) to "a201020304",
            mapOf("a" to 1, "b" to listOf(2, 3)) to "a26161016162820203",
            listOf("a", mapOf("b" to "c")) to "826161a161626163",
            false to "f4", true to "f5",
        )
        for ((value, want) in examples) assertEquals(value.toString(), want, enc(value))
    }

    @Test
    fun `lengths at the head boundaries`() {
        assertEquals("57", enc(ByteArray(23)).take(2))
        assertEquals("5818", enc(ByteArray(24)).take(4))
        assertEquals("58ff", enc(ByteArray(255)).take(4))
        assertEquals("590100", enc(ByteArray(256)).take(6))
        assertEquals("5a00010000", enc(ByteArray(65536)).take(10))
        assertEquals(65536 + 5, Cbor.encode(ByteArray(65536)).size)
    }

    @Test
    fun `maps are written in CTAP2 canonical order whatever order they are given in`() {
        val given = linkedMapOf<Any, Any>(-3 to 5, "authData" to 1, -1 to 3, "fmt" to 4, 1 to 0, 3 to 2, "attStmt" to 6)
        // integers by encoded length then bytes (1, 3, -1, -3), then the texts by length (fmt, attStmt, authData)
        assertEquals("a7" + "0100" + "0302" + "2003" + "2205" + "63666d7404" + "6761747453746d7406" + "68617574684461746101", enc(given))
        assertEquals(enc(mapOf("alg" to 1, "sig" to 2, "x5c" to 3)), enc(linkedMapOf("x5c" to 3, "sig" to 2, "alg" to 1)))
    }

    @Test
    fun `what WebAuthn never needs is refused`() {
        assertThrows(IllegalArgumentException::class.java) { Cbor.encode(1.5) }
        assertThrows(IllegalArgumentException::class.java) { Cbor.encode(null) }
        assertThrows(IllegalArgumentException::class.java) { Cbor.encode(mapOf(listOf(1) to 1)) }
        assertThrows(IllegalArgumentException::class.java) { Cbor.encode(mapOf(1 to 1, 1L to 2)) }
        var deep: Any = 1
        repeat(20) { deep = listOf(deep) }
        assertThrows(IllegalArgumentException::class.java) { Cbor.encode(deep) }
    }

    @Test
    fun `the COSE key is the five fields of EC2 ES256 P-256, 77 bytes`() {
        val key = newP256().public as java.security.interfaces.ECPublicKey
        val cose = CoseKey.ec2(key)
        assertEquals(77, cose.size)
        assertEquals("a5010203262001215820", hex(cose.copyOfRange(0, 10)))
        assertArrayEquals(CoseKey.unsigned32(key.w.affineX), cose.copyOfRange(10, 42))
        assertEquals("225820", hex(cose.copyOfRange(42, 45)))
        assertArrayEquals(CoseKey.unsigned32(key.w.affineY), cose.copyOfRange(45, 77))
        @Suppress("UNCHECKED_CAST")
        val read = CborReader.read(cose) as Map<Any?, Any?>
        assertEquals(listOf(1L, 3L, -1L, -2L, -3L), read.keys.toList())
        assertEquals(2L, read[1L]); assertEquals(-7L, read[3L]); assertEquals(1L, read[-1L])
    }

    @Test
    fun `coordinates are always 32 bytes`() {
        assertEquals(32, CoseKey.unsigned32(BigInteger.ONE).size)
        assertEquals(1.toByte(), CoseKey.unsigned32(BigInteger.ONE)[31])
        val top = BigInteger.ONE.shiftLeft(255) // BigInteger writes 33 bytes with a leading 0
        assertEquals(33, top.toByteArray().size)
        assertArrayEquals(top.toByteArray().copyOfRange(1, 33), CoseKey.unsigned32(top))
        assertThrows(IllegalArgumentException::class.java) { CoseKey.unsigned32(BigInteger.ONE.shiftLeft(256)) }
        assertThrows(IllegalArgumentException::class.java) { CoseKey.unsigned32(BigInteger.ONE.negate()) }
    }

    @Test
    fun `only P-256 keys`() {
        val p384 = java.security.KeyPairGenerator.getInstance("EC").apply { initialize(java.security.spec.ECGenParameterSpec("secp384r1")) }.generateKeyPair()
        assertThrows(IllegalArgumentException::class.java) { CoseKey.ec2(p384.public as java.security.interfaces.ECPublicKey) }
    }
}

class JsonTest {
    @Test
    fun `reads what authentik answers`() {
        val text = """{"component":"ak-stage-authenticator-webauthn","registration":{"rp":{"id":"h","name":"x"},"pubKeyCredParams":[{"alg":-7,"type":"public-key"},{"alg":-257}],"timeout":60000,"n":1.5e3,"ok":true,"none":null,"s":"a\"b\\c\/d\u00e9\n"}}"""
        val v = Json.obj(text)
        val reg = v.objOrNull("registration")!!
        assertEquals("h", reg.objOrNull("rp")!!.text("id"))
        assertEquals(listOf(-7L, -257L), reg.list("pubKeyCredParams").map { (it as Map<*, *>)["alg"] })
        assertEquals(60000L, reg["timeout"])
        assertEquals(1500.0, reg["n"])
        assertEquals(true, reg["ok"])
        assertNull(reg["none"])
        assertEquals("a\"b\\c/d\u00e9\n", reg.text("s"))
    }

    @Test
    fun `writes compact JSON with escapes and keeps the order`() {
        assertEquals("""{"b":1,"a":[true,null,"x\"\\\n\u0001"],"c":{}}""", Json.write(linkedMapOf("b" to 1, "a" to listOf(true, null, "x\"\\\n\u0001"), "c" to emptyMap<String, Any>())))
        val round = linkedMapOf<String, Any?>("k" to "v\u00fc", "n" to -12L, "l" to listOf(1L, 2L))
        assertEquals(round, Json.parse(Json.write(round)))
    }

    @Test
    fun `refuses what is not strict JSON`() {
        for (bad in listOf("", "{", "{\"a\":1,}", "[1,]", "{\"a\":1,\"a\":2}", "01", "1.", "+1", "\"\u0001\"", "{a:1}", "'x'", "[1] 2", "nul", "\"\\x\"", "\"\\u12\"")) {
            assertThrows(bad, Json.Malformed::class.java) { Json.parse(bad) }
        }
        var deep = "1"
        repeat(70) { deep = "[$deep]" }
        assertThrows(Json.Malformed::class.java) { Json.parse(deep) }
    }
}

class WebAuthnObjectsTest {
    @Test
    fun `client data is the contract's four fields, compact, in this order`() {
        assertEquals(
            """{"type":"webauthn.create","challenge":"AbC-_9","origin":"${HTTPS}sign-in.example.test","crossOrigin":false}""",
            String(ClientData.create("AbC-_9", TEST_ORIGIN)),
        )
        assertEquals(
            """{"type":"webauthn.get","challenge":"xyz","origin":"${HTTPS}sign-in.example.test","crossOrigin":false}""",
            String(ClientData.get("xyz", TEST_ORIGIN)),
        )
        assertThrows(IllegalArgumentException::class.java) { ClientData.create("a+b/c=", TEST_ORIGIN) } // standard base64
        assertThrows(IllegalArgumentException::class.java) { ClientData.create("", TEST_ORIGIN) }
        assertThrows(IllegalArgumentException::class.java) { ClientData.create("abc", "android:apk-key-hash:x") }
    }

    @Test
    fun `registration authenticator data, byte by byte`() {
        val id = ByteArray(32) { it.toByte() }
        val cose = CoseKey.ec2(newP256().public as java.security.interfaces.ECPublicKey)
        val ad = AuthData.registration(TEST_RP, id, cose)
        assertEquals(32 + 1 + 4 + 16 + 2 + 32 + 77, ad.size)
        assertArrayEquals(sha256(TEST_RP.toByteArray()), ad.copyOfRange(0, 32))
        assertEquals(0x45, ad[32].toInt() and 0xFF) // UP, UV, AT; BE, BS, ED 0
        assertEquals("00000000", hex(ad.copyOfRange(33, 37)))
        assertEquals("3afe8bda553a4a9dbf07f7a98be90bd6", hex(ad.copyOfRange(37, 53)))
        assertEquals("0020", hex(ad.copyOfRange(53, 55)))
        assertArrayEquals(id, ad.copyOfRange(55, 87))
        assertArrayEquals(cose, ad.copyOfRange(87, ad.size))
        assertThrows(IllegalArgumentException::class.java) { AuthData.registration(TEST_RP, ByteArray(15), cose) }
        assertThrows(IllegalArgumentException::class.java) { AuthData.registration(TEST_RP, ByteArray(1024), cose) }
        assertEquals(1023, AuthData.registration(TEST_RP, ByteArray(1023), cose).size - 55 - 77)
    }

    @Test
    fun `assertion authenticator data carries UP and UV and the counter, nothing else`() {
        val ad = AuthData.assertion(TEST_RP, 0x01020304)
        assertEquals(37, ad.size)
        assertArrayEquals(sha256(TEST_RP.toByteArray()), ad.copyOfRange(0, 32))
        assertEquals(0x05, ad[32].toInt())
        assertEquals("01020304", hex(ad.copyOfRange(33, 37)))
        assertEquals("ffffffff", hex(AuthData.assertion(TEST_RP, AuthData.MAX_COUNT).copyOfRange(33, 37)))
        assertThrows(IllegalArgumentException::class.java) { AuthData.assertion(TEST_RP, AuthData.MAX_COUNT + 1) }
        assertThrows(IllegalArgumentException::class.java) { AuthData.assertion(TEST_RP, -1) }
    }

    @Test
    fun `the attestation object is android-key with alg -7, the signature and the whole chain`() {
        val auth = TestAuthenticator()
        val clientData = ClientData.create("Y2hhbGxlbmdl", TEST_ORIGIN)
        val key = auth.createKey(KeyKind.PHONE, ClientData.hash(clientData))
        val ad = AuthData.registration(TEST_RP, Registration.newCredentialId(), CoseKey.ec2(key.publicKey))
        val sig = auth.sign(key.alias, Registration.toSign(ad, clientData))
        val obj = Registration.attestationObject(ad, sig, key.chain)
        @Suppress("UNCHECKED_CAST")
        val read = CborReader.read(obj) as Map<Any?, Any?>
        assertEquals(listOf("fmt", "attStmt", "authData"), read.keys.toList())
        assertEquals("android-key", read["fmt"])
        assertArrayEquals(ad, read["authData"] as ByteArray)
        @Suppress("UNCHECKED_CAST")
        val st = read["attStmt"] as Map<Any?, Any?>
        assertEquals(listOf("alg", "sig", "x5c"), st.keys.toList())
        assertEquals(-7L, st["alg"])
        assertArrayEquals(sig, st["sig"] as ByteArray)
        assertEquals(3, (st["x5c"] as List<*>).size)
        assertArrayEquals(key.chain[0], (st["x5c"] as List<*>)[0] as ByteArray)
        // The signature covers authData followed by SHA-256(clientDataJSON), with the leaf's key.
        assertTrue(es256Verify(key.publicKey, ad + sha256(clientData), sig))
        // The key was made for this registration: its attestation challenge is the client data's hash.
        assertArrayEquals(sha256(clientData), auth.challenges.single())
        assertThrows(IllegalArgumentException::class.java) { Registration.attestationObject(ad, sig, key.chain.take(1)) }
    }

    @Test
    fun `the answers have the contract's shape`() {
        val a = Registration.answer(byteArrayOf(1, 2, 3), "c".toByteArray(), "o".toByteArray())
        assertEquals(
            """{"component":"ak-stage-authenticator-webauthn","response":{"id":"AQID","rawId":"AQID","type":"public-key","response":{"clientDataJSON":"Yw","attestationObject":"bw","transports":["internal"]},"authenticatorAttachment":"platform","clientExtensionResults":{}}}""",
            Json.write(a),
        )
        assertEquals(
            """{"component":"ak-stage-prompt","app_key_attestation_object":"bw","app_key_client_data":"Yw"}""",
            Json.write(Registration.secondAnswer("c".toByteArray(), "o".toByteArray())),
        )
        assertEquals(
            """{"component":"ak-stage-authenticator-validate","webauthn":{"id":"AQID","rawId":"AQID","type":"public-key","response":{"clientDataJSON":"Yw","authenticatorData":"YQ","signature":"cw","userHandle":"dQ"}}}""",
            Json.write(Assertion.answer("AQID", "c".toByteArray(), "a".toByteArray(), "s".toByteArray(), "dQ")),
        )
    }

    @Test
    fun `the sign-in service is https and a host, nothing else`() {
        val s = SignInService("${HTTPS}sign-in.example.test/")
        assertEquals("sign-in.example.test", s.rpId)
        assertEquals("${HTTPS}sign-in.example.test", s.origin)
        assertEquals("${HTTPS}sign-in.example.test", SignInService("${HTTPS}sign-in.example.test:443").origin)
        assertEquals("${HTTPS}sign-in.example.test:8443", SignInService("${HTTPS}sign-in.example.test:8443").origin)
        for (bad in listOf("${HTTP}sign-in.example.test", "${HTTPS}sign-in.example.test/path", "${HTTPS}u@sign-in.example.test", "${HTTPS}Sign-In.example.test", "${HTTPS}sign-in.example.test?x=1", "${HTTPS}localhost", "sign-in.example.test")) {
            assertThrows(bad, IllegalArgumentException::class.java) { SignInService(bad) }
        }
        assertTrue(s.owns("/application/o/authorize/?a=b"))
        assertTrue(s.owns("${HTTPS}sign-in.example.test/if/flow/x/"))
        assertEquals(false, s.owns("//evil.example.test/x"))
        assertEquals(false, s.owns("${HTTPS}evil.example.test/"))
        assertEquals(false, s.owns("${HTTPS}sign-in.example.test.evil.example.test/"))
        assertEquals(false, s.owns("${HTTP}sign-in.example.test/"))
        assertEquals(false, s.owns("${HTTPS}sign-in.example.test:8443/"))
    }

    @Test
    fun `base64url only`() {
        assertEquals("_-8", B64Url.encode(byteArrayOf(0xFF.toByte(), 0xEF.toByte())))
        assertArrayEquals(byteArrayOf(0xFF.toByte(), 0xEF.toByte()), B64Url.decode("_-8"))
        assertArrayEquals(byteArrayOf(0xFF.toByte(), 0xEF.toByte()), B64Url.decode("_-8="))
        assertThrows(IllegalArgumentException::class.java) { B64Url.decode("/+8") }
    }
}
