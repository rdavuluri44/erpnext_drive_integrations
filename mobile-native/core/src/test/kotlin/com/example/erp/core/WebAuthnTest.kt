package com.example.erp.core

import java.math.BigInteger
import java.security.KeyFactory
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import java.security.spec.ECPoint
import java.security.spec.ECPublicKeySpec
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

/** One test per row of the path table in `WebAuthn.kt` (PK1-PK14, PK25-PK27), the CBOR examples of RFC 8949 appendix A, and the P82 trial's vectors. */
class WebAuthnTest {
    private val rp = "example.com"
    private val web = "https://$rp"
    private val aaguidText = "00112233-4455-6677-8899-aabbccddeeff"
    private val challenge = ByteArray(16) { it.toByte() }
    private val user = byteArrayOf(1, 2, 3)

    private fun p256(): KeyPair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
    private fun hex(text: String): ByteArray = text.replace(" ", "").chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    private fun hexOf(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }
    private val scope = KeyScope.of(rp, aaguidText)!!
    private val es256 = listOf(-7L)
    private val none = emptyList<ByteArray>()

    /** A request made by the app itself; the scope follows a well-formed [rpId] here, so the other rows are tested alone. */
    private fun create(rpId: String = rp, origin: String = web, chall: ByteArray = challenge, handle: ByteArray = user, aaguid: String? = aaguidText): CreateRequest? {
        val own = KeyScope.of(if (WebAuthn.rpIdOk(rpId)) rpId else rp, aaguid ?: return null) ?: return null
        return CreateRequest.own(own, rpId, origin, chall, handle, es256, none)
    }

    @Test
    fun cborMatchesTheExamplesOfRfc8949() {
        val cases = listOf<Pair<Any, String>>(
            0L to "00", 23L to "17", 24L to "1818", 100L to "1864", 256L to "190100", 1000L to "1903e8", 1000000L to "1a000f4240",
            1000000000000L to "1b000000e8d4a51000", -1L to "20", -7L to "26", -10L to "29", -100L to "3863", -1000L to "3903e7",
            ByteArray(0) to "40", hex("01020304") to "4401020304", "" to "60", "a" to "6161", "IETF" to "6449455446",
            "ü" to "62c3bc", emptyList<Any>() to "80", listOf(1L, 2L, 3L) to "83010203",
            mapOf(1L to 2L, 3L to 4L) to "a201020304", mapOf("a" to 1L, "b" to listOf(2L, 3L)) to "a26161016162820203",
        )
        for ((value, expected) in cases) assertEquals("$value", expected, hexOf(Cbor.encode(value)))
        assertEquals("a 24-byte string has a one-byte length", "5818", hexOf(Cbor.encode(ByteArray(24))).take(4))
        assertEquals("a 256-byte string has a two-byte length", "590100", hexOf(Cbor.encode(ByteArray(256))).take(6))
    }

    @Test
    fun cborPutsMapKeysInCanonicalOrderAndRefusesWhatItDoesNotKnow() {
        assertEquals("shorter key first, then byte by byte", "a3616101626262026363636303",
            hexOf(Cbor.encode(mapOf("ccc" to 3L, "a" to 1L, "bb" to 2L))))
        assertEquals("1, 3, -1, -2, -3", "a501010303200121012201",
            hexOf(Cbor.encode(mapOf(-3L to 1L, -2L to 1L, -1L to 1L, 3L to 3L, 1L to 1L))))
        assertRefused { Cbor.encode(mapOf(1 to 1L, 1L to 2L)) } // the same key written twice
        assertRefused { Cbor.encode(1.5) }
        assertRefused { Cbor.encode(true) }
        assertRefused { Cbor.encode(listOf(1L, null)) }
    }

    /** The test vectors of the owner's P82 trial (`mobile/trials/passkey-android`, `WebAuthnTest.kt`): the same bytes here. */
    @Test
    fun theTrialsVectorsGiveTheSameBytes() {
        assertEquals(32, WebAuthn.fixed32(BigInteger.ONE).size)
        assertEquals(1, WebAuthn.fixed32(BigInteger.ONE)[31].toInt())
        val high = BigInteger(1, ByteArray(32) { 0xff.toByte() })
        assertEquals(33, high.toByteArray().size)
        assertArrayEquals(ByteArray(32) { 0xff.toByte() }, WebAuthn.fixed32(high))
        val key = WebAuthn.coseKey(BigInteger.ONE, BigInteger.TWO)
        assertEquals(77, key.size)
        assertEquals("a5010203262001215820", hexOf(key.copyOf(10)))
        assertEquals("225820", hexOf(key.copyOfRange(42, 45)))
        val signIn = WebAuthn.assertionData("example.org", 1)
        assertEquals(37, signIn.size)
        assertArrayEquals(WebAuthn.sha256("example.org".toByteArray()), signIn.copyOf(32))
        assertEquals(0x05, signIn[32].toInt())
        assertEquals(0, signIn[32].toInt() and 0x18)
        val signed = hexOf(WebAuthn.attestationObject(ByteArray(37), byteArrayOf(9), listOf(byteArrayOf(7))))
        assertTrue(signed.startsWith("a363666d746b616e64726f69642d6b6579" + "6761747453746d74a363616c672663736967410963783563814107"))
        assertEquals("__79BA", WebAuthn.b64url(byteArrayOf(-1, -2, -3, 4)))
        // The trial's siteMayUse cases, through the rule that decides for a verified caller here (PK1, PK2).
        val org = KeyScope.of("example.org")!!
        assertNotNull(CreateRequest.supplied(org, "example.org", "https://" + "example.org", ByteArray(32), user, es256, none))
        assertNotNull(CreateRequest.supplied(org, "example.org", "https://" + "login.example.org", ByteArray(32), user, es256, none))
        assertNull(CreateRequest.supplied(org, "example.org", "https://" + "evilexample.org", ByteArray(32), user, es256, none))
        assertNull(CreateRequest.supplied(KeyScope.of("login.example.org")!!, "login.example.org", "https://" + "example.org", ByteArray(32), user, es256, none))
        for (bare in listOf("", "org", ".org")) assertNull(bare, KeyScope.of(bare))
    }

    @Test
    fun pk1RelyingPartyIsALowerCaseHostNameWithADot() {
        for (good in listOf("example.com", "sign-in.example.com", "a1.example")) assertTrue(good, WebAuthn.rpIdOk(good))
        for (bad in listOf("", "com", "localhost", "Example.com", "https://" + "example.com", "example.com/", "example.com:443", "example..com",
            ".example.com", "example.com.", "-a.example.com", "10.0.0.1", "ex ample.com", "exämple.com")) {
            assertTrue(bad, !WebAuthn.rpIdOk(bad))
            assertNull(bad, create(rpId = bad))
            assertNull(bad, GetRequest.fromHybrid(scope, bad, ByteArray(32), emptyList()))
            assertNull(bad, KeyScope.of(bad))
        }
    }

    /** The shared case list, also run against the build's check of erpSignInHost by tests/test_mobile_native.py. */
    @Test
    fun pk1TheSharedHostCasesAgreeWithTheRule() {
        val cases = java.io.File("src/test/resources/sign-in-hosts.txt").readLines(Charsets.UTF_8).filter { it.isNotBlank() && !it.startsWith("#") }
        assertTrue(cases.size > 20)
        for (case in cases) {
            val (verdict, host) = case.split(' ', limit = 2)
            assertEquals(case, verdict == "ok", WebAuthn.rpIdOk(host))
            assertEquals(case, verdict == "ok", KeyScope.of(host) != null)
        }
    }

    @Test
    fun pk2OriginIsExactlyTheSignInHostsOwnOrAVerifiedWebsitesOn() {
        // Where the app writes the client data (enrolment, its own sign-in): exactly https://<sign-in host> (contract 3).
        assertNotNull(create(origin = web))
        assertNotNull(GetRequest.own(scope, rp, web, challenge, none))
        val apk = "android:apk-key-hash:" + "A".repeat(43)
        for (bad in listOf("https://" + "sign-in.$rp", "https://$rp:8443", "$web/", apk, "http://$rp", "https://" + "not$rp", "")) {
            assertNull(bad, create(origin = bad))
            assertNull(bad, GetRequest.own(scope, rp, bad, challenge, none))
        }
        // A verified caller's origin: https on the relying party or below it, one trailing "/" dropped.
        for (good in listOf(web, "https://" + "sign-in.$rp", "https://$rp:8443", "$web/", "https://" + "sign-in.$rp/")) {
            assertNotNull(good, CreateRequest.supplied(scope, rp, good, ByteArray(32), user, es256, none))
            assertNotNull(good, GetRequest.supplied(scope, rp, good, ByteArray(32), none))
        }
        for (bad in listOf("http://$rp", "https://" + "not$rp", "https://$rp.evil.example", "https://$rp//", "https://$rp:", "https://$rp:123456",
            "https://$rp:443", "https://$rp:0", "https://$rp:08443", "https://$rp:65536", "https://" + "user@$rp", "https://", apk, "android:$rp", "")) {
            assertNull(bad, CreateRequest.supplied(scope, rp, bad, ByteArray(32), user, es256, none))
            assertNull(bad, GetRequest.supplied(scope, rp, bad, ByteArray(32), none))
        }
    }

    @Test
    fun fl2TheChallengeTextMustBeTheChallenge() {
        val text = WebAuthn.b64url(challenge)
        for (good in listOf(text, "$text==")) {
            val json = String(CreateRequest.own(scope, rp, web, challenge, user, es256, none, good)!!.clientData.json!!, Charsets.UTF_8)
            assertTrue(good, json.contains("\"challenge\":\"$good\""))
        }
        val other = WebAuthn.b64url(ByteArray(16) { 9 })
        val std = java.util.Base64.getEncoder().encodeToString(ByteArray(16) { (250 - it).toByte() })
        for (bad in listOf(other, "", "$text=", text.dropLast(1), "$text!", std)) {
            assertNull(bad, CreateRequest.own(scope, rp, web, challenge, user, es256, none, bad))
        }
        assertNull("standard base64 of the right bytes is not base64url", CreateRequest.own(scope, rp, web, ByteArray(16) { (250 - it).toByte() }, user, es256, none, std))
    }

    @Test
    fun pk3ChallengeIs16To1024Bytes() {
        assertNull(create(chall = ByteArray(15)))
        assertNotNull(create(chall = ByteArray(16)))
        assertNotNull(create(chall = ByteArray(1024)))
        assertNull(create(chall = ByteArray(1025)))
        assertNull(GetRequest.own(scope, rp, web, ByteArray(15), emptyList()))
    }

    @Test
    fun pk4UserHandleIs1To64Bytes() {
        assertNull(create(handle = ByteArray(0)))
        assertNotNull(create(handle = ByteArray(64)))
        assertNull(create(handle = ByteArray(65)))
        assertNull(CreateRequest.supplied(scope, rp, web, ByteArray(32), ByteArray(65), es256, none))
    }

    @Test
    fun pk5AaguidIsItsSixteenBytesOrRefused() {
        assertArrayEquals(hex("00112233445566778899aabbccddeeff"), WebAuthn.aaguid(aaguidText))
        assertArrayEquals(hex("00112233445566778899aabbccddeeff"), WebAuthn.aaguid(aaguidText.uppercase()))
        assertArrayEquals(hex("00112233445566778899aabbccddeeff"), create()!!.aaguid)
        for (bad in listOf(null, "", "00000000-0000-0000-0000-000000000000", "0011223344556677-8899-aabbccddeeff",
            "00112233-4455-6677-8899-aabbccddeef", "00112233-4455-6677-8899-aabbccddeefg", "00112233_4455-6677-8899-aabbccddeeff",
            "{0112233-4455-6677-8899-aabbccddeef}")) {
            assertNull("$bad", WebAuthn.aaguid(bad))
            assertNull("$bad", create(aaguid = bad))
            assertNull("$bad", KeyScope.of(rp, bad ?: ""))
        }
    }

    @Test
    fun pk6ClientDataIsExactlyTheSpecsSerialisation() {
        val expected = "{\"type\":\"webauthn.create\",\"challenge\":\"AAECAwQFBgcICQoLDA0ODw\",\"origin\":\"$web\",\"crossOrigin\":false}"
        assertEquals(expected, String(WebAuthn.clientData(WebAuthn.CREATE, challenge, web), Charsets.UTF_8))
        val made = create()!!.clientData
        assertEquals(expected, String(made.json!!, Charsets.UTF_8))
        assertArrayEquals(WebAuthn.sha256(made.json!!), made.hash)
        assertEquals("{\"type\":\"webauthn.get\",\"challenge\":\"-_8\",\"origin\":\"$web\",\"crossOrigin\":false}",
            String(WebAuthn.clientData(WebAuthn.GET, byteArrayOf(-5, -1), web), Charsets.UTF_8))
        assertTrue(String(GetRequest.own(scope, rp, web, challenge, emptyList())!!.clientData.json!!, Charsets.UTF_8).startsWith("{\"type\":\"webauthn.get\""))
        // CCDToString: quote and backslash escaped, controls as \u and four lower-case hex digits, the rest as it is.
        assertEquals("\"a\\\"b\\\\c\\u000a\\u001f\u007fé😀\"", WebAuthn.ccd("a\"b\\c\n\u001f\u007fé😀"))
    }

    @Test
    fun pk7AHashFromAVerifiedCallerIsUsedAsItIs() {
        val hash = ByteArray(32) { 4 }
        val browser = CreateRequest.supplied(scope, rp, "https://" + "sign-in.$rp", hash, user, es256, none)!!
        assertNull("no client data is invented", browser.clientData.json)
        assertArrayEquals(hash, browser.clientData.hash)
        hash[0] = 9
        assertEquals("kept as it was given", 4, browser.clientData.hash[0].toInt())
        // The own QR route has its own factory: a missing verification can never pass as the QR case.
        val computer = GetRequest.fromHybrid(scope, rp, hash, emptyList())!!
        assertNull(computer.clientData.json)
        assertArrayEquals(hash, computer.clientData.hash)
        assertNotNull(CreateRequest.fromHybrid(scope, rp, hash, user, es256, none))
        for (size in listOf(31, 33)) {
            assertNull(GetRequest.supplied(scope, rp, web, ByteArray(size), emptyList()))
            assertNull(GetRequest.fromHybrid(scope, rp, ByteArray(size), emptyList()))
        }
        assertNull("another website's verified browser", GetRequest.supplied(scope, rp, "https://" + "other.example", hash, emptyList()))
        assertRefused { WebAuthn.signedBytes(ByteArray(37), ByteArray(31)) }
    }

    @Test
    fun pk8AuthenticatorDataWhenMadeHasTheSpecsLayout() {
        val key = p256().public as ECPublicKey
        val id = ByteArray(16) { (it + 1).toByte() }
        val data = WebAuthn.registrationData(rp, create()!!.aaguid, id, key)
        assertEquals("a379a6f6eeafb9a55e378c118034e2751e682fab9f2d30ab13d2125586ce1947", hexOf(data.copyOfRange(0, 32)))
        val flags = data[32].toInt()
        assertEquals("UP", 0x01, flags and 0x01)
        assertEquals("UV", 0x04, flags and 0x04)
        assertEquals("BE off: never backed up", 0, flags and 0x08)
        assertEquals("BS off", 0, flags and 0x10)
        assertEquals("AT", 0x40, flags and 0x40)
        assertEquals("ED off: no extensions", 0, flags and 0x80)
        assertEquals("the counter is 0", "00000000", hexOf(data.copyOfRange(33, 37)))
        assertEquals(aaguidText.replace("-", ""), hexOf(data.copyOfRange(37, 53)))
        assertEquals("the ID's length, two bytes, big-endian", "0010", hexOf(data.copyOfRange(53, 55)))
        assertArrayEquals(id, data.copyOfRange(55, 71))
        assertArrayEquals(WebAuthn.coseKey(key), data.copyOfRange(71, data.size))
        assertEquals(37 + 16 + 2 + 16 + 77, data.size)
    }

    @Test
    fun pk9ThePublicKeyIsCanonicalCoseEc2P256() {
        val key = p256().public as ECPublicKey
        val cose = WebAuthn.coseKey(key)
        assertEquals("a5010203262001215820", hexOf(cose.copyOfRange(0, 10)))
        assertEquals("225820", hexOf(cose.copyOfRange(42, 45)))
        assertEquals(77, cose.size)
        @Suppress("UNCHECKED_CAST")
        val map = CborReader(cose).readAll() as Map<Any, Any>
        assertEquals(listOf<Any>(1L, 3L, -1L, -2L, -3L), map.keys.toList())
        assertEquals(2L, map[1L])
        assertEquals(-7L, map[3L])
        assertEquals(1L, map[-1L])
        assertEquals(key, keyOf(cose))
        // A coordinate with leading zero bytes still takes 32 bytes.
        val small = generateSequence { p256().public as ECPublicKey }.take(5000).first { it.w.affineX.bitLength() <= 248 }
        assertEquals(small, keyOf(WebAuthn.coseKey(small)))
        val p384 = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp384r1")) }.generateKeyPair().public as ECPublicKey
        assertRefused { WebAuthn.coseKey(p384) }
    }

    @Test
    fun pk10AttestationObjectIsCanonicalAndroidKey() {
        val data = WebAuthn.registrationData(rp, create()!!.aaguid, ByteArray(16) { 7 }, p256().public as ECPublicKey)
        val chain = listOf(byteArrayOf(1, 1), byteArrayOf(2, 2, 2))
        val obj = WebAuthn.attestationObject(data, byteArrayOf(9, 9), chain)
        assertEquals(
            "a3" + "63666d74" + "6b616e64726f69642d6b6579" + "6761747453746d74" +
                "a3" + "63616c67" + "26" + "63736967" + "420909" + "63783563" + "82" + "420101" + "43020202" +
                "686175746844617461" + "5894" + hexOf(data),
            hexOf(obj),
        )
        @Suppress("UNCHECKED_CAST")
        val map = CborReader(obj).readAll() as Map<Any, Any>
        assertEquals(listOf<Any>("fmt", "attStmt", "authData"), map.keys.toList())
        assertEquals("android-key", map["fmt"])
        assertArrayEquals(data, map["authData"] as ByteArray)
        assertRefused { WebAuthn.attestationObject(data, byteArrayOf(9), emptyList()) }
        assertRefused { WebAuthn.attestationObject(data, byteArrayOf(9), listOf(ByteArray(0))) }
        assertRefused { WebAuthn.attestationObject(data, ByteArray(0), chain) }
    }

    @Test
    fun pk11TheSignaturesVerifyWithJavasOwnCheck() {
        val pair = p256()
        val request = create()!!
        // When made: the attestation's signature, with the key read back from the attestation object itself.
        val hash = request.clientData.hash
        val id = ByteArray(16) { 3 }
        val data = WebAuthn.registrationData(request.rpId, request.aaguid, id, pair.public as ECPublicKey)
        val made = Created(id, request.clientData.json, data, sign(pair, WebAuthn.signedBytes(data, hash)), listOf(byteArrayOf(1)))
        @Suppress("UNCHECKED_CAST")
        val obj = CborReader(made.attestationObject).readAll() as Map<Any, Any>
        @Suppress("UNCHECKED_CAST")
        val statement = obj["attStmt"] as Map<Any, Any>
        val authData = obj["authData"] as ByteArray
        val key = keyOf(authData.copyOfRange(55 + 16, authData.size))
        assertTrue(verify(key, authData + WebAuthn.sha256(made.clientDataJson!!), statement["sig"] as ByteArray))
        assertTrue("a changed client data fails", !verify(key, authData + WebAuthn.sha256(made.clientDataJson!! + 0), statement["sig"] as ByteArray))
        // At sign-in.
        val get = GetRequest.own(scope, rp, web, ByteArray(32) { 5 }, emptyList())!!
        val signed = WebAuthn.assertionData(get.rpId, 1)
        assertTrue(verify(key, signed + WebAuthn.sha256(get.clientData.json!!), sign(pair, WebAuthn.signedBytes(signed, get.clientData.hash))))
    }

    @Test
    fun pk12AuthenticatorDataAtSignInIsHashFlagsAndCounterOnly() {
        assertEquals("a379a6f6eeafb9a55e378c118034e2751e682fab9f2d30ab13d2125586ce1947" + "05" + "00000001", hexOf(WebAuthn.assertionData(rp, 1)))
        // P173: the counter, big-endian; 0 and above 2^32-1 are never sent.
        assertEquals("01020304", hexOf(WebAuthn.assertionData(rp, 0x01020304).copyOfRange(33, 37)))
        assertEquals("ffffffff", hexOf(WebAuthn.assertionData(rp, 0xFFFFFFFFL).copyOfRange(33, 37)))
        for (bad in listOf(0L, -1L, 0x100000000L)) assertThrows(IllegalArgumentException::class.java) { WebAuthn.assertionData(rp, bad) }
    }

    @Test
    fun pk13OnlyAKeyTheServerNamesIsUsed() {
        val mine = ByteArray(16) { 1 }
        val other = ByteArray(16) { 2 }
        assertTrue(GetRequest.own(scope, rp, web, challenge, emptyList())!!.allows(mine))
        assertTrue(GetRequest.own(scope, rp, web, challenge, listOf(other, mine))!!.allows(mine))
        assertTrue(!GetRequest.own(scope, rp, web, challenge, listOf(other))!!.allows(mine))
    }

    @Test
    fun pk14CredentialIdIs16To1023Bytes() {
        val key = p256().public as ECPublicKey
        val aaguid = create()!!.aaguid
        assertRefused { WebAuthn.registrationData(rp, aaguid, ByteArray(15), key) }
        assertEquals(37 + 16 + 2 + 1023 + 77, WebAuthn.registrationData(rp, aaguid, ByteArray(1023), key).size)
        assertEquals("1023 is 03ff", "03ff", hexOf(WebAuthn.registrationData(rp, aaguid, ByteArray(1023), key).copyOfRange(53, 55)))
        assertRefused { WebAuthn.registrationData(rp, aaguid, ByteArray(1024), key) }
        assertNull(GetRequest.own(scope, rp, web, challenge, listOf(ByteArray(1024))))
        assertNull(GetRequest.own(scope, rp, web, challenge, listOf(ByteArray(0))))
    }

    @Test
    fun pk25OnlyThisDeploymentsSignInHostOnEveryRoute() {
        val other = "other.example"
        assertNull(CreateRequest.own(scope, other, "https://$other", challenge, user, es256, none))
        assertNull(CreateRequest.supplied(scope, other, "https://$other", ByteArray(32), user, es256, none))
        assertNull(CreateRequest.fromHybrid(scope, other, ByteArray(32), user, es256, none))
        assertNull(GetRequest.own(scope, other, "https://$other", challenge, none))
        assertNull(GetRequest.supplied(scope, other, "https://$other", ByteArray(32), none))
        assertNull("the QR route too", GetRequest.fromHybrid(scope, other, ByteArray(32), none))
        assertNull("a parent of the sign-in host is another relying party", GetRequest.fromHybrid(KeyScope.of("sign-in.$rp")!!, rp, ByteArray(32), none))
        assertNull("no sign-in host set", KeyScope.of(""))
        assertEquals(rp, scope.rpId)
    }

    @Test
    fun pk26TheServersKeyKindsAndHeldKeysAreCarried() {
        val held = ByteArray(16) { 6 }
        val request = CreateRequest.own(scope, rp, web, challenge, user, listOf(-8L, -7L, -257L), listOf(held))!!
        assertTrue(request.takesEs256)
        assertTrue(request.excludes(held))
        assertTrue(!request.excludes(ByteArray(16) { 7 }))
        assertTrue(!CreateRequest.own(scope, rp, web, challenge, user, listOf(-257L), none)!!.takesEs256)
        assertTrue("an empty list means ES256 and RS256", CreateRequest.fromHybrid(scope, rp, ByteArray(32), user, emptyList(), none)!!.takesEs256)
        assertNull(CreateRequest.own(scope, rp, web, challenge, user, es256, listOf(ByteArray(1024))))
    }

    @Test
    fun pk27SirsAaguidIsWrittenOnceAndParses() {
        assertEquals("3afe8bda-553a-4a9d-bf07-f7a98be90bd6", KeyScope.AAGUID)
        assertEquals("3afe8bda553a4a9dbf07f7a98be90bd6", hexOf(KeyScope.of(rp)!!.aaguid))
        assertEquals("3afe8bda553a4a9dbf07f7a98be90bd6", hexOf(CreateRequest.own(KeyScope.of(rp)!!, rp, web, challenge, user, es256, none)!!.aaguid))
        // Written nowhere else in the app's code.
        val sources = java.io.File("src/main/kotlin").walk().filter { it.extension == "kt" } +
            java.io.File("../app/src/main/kotlin").walk().filter { it.extension == "kt" }
        assertEquals(listOf("WebAuthn.kt"), sources.filter { "3afe8bda" in it.readText() }.map { it.name }.toList())
    }

    private fun sign(pair: KeyPair, bytes: ByteArray): ByteArray =
        Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(bytes) }.sign()

    private fun verify(key: ECPublicKey, bytes: ByteArray, signature: ByteArray): Boolean =
        Signature.getInstance("SHA256withECDSA").apply { initVerify(key); update(bytes) }.verify(signature)

    /** The public key back from its COSE form, the way a server reads it. */
    private fun keyOf(cose: ByteArray): ECPublicKey {
        @Suppress("UNCHECKED_CAST")
        val map = CborReader(cose).readAll() as Map<Any, Any>
        val x = map[-2L] as ByteArray
        val y = map[-3L] as ByteArray
        assertEquals(32, x.size)
        assertEquals(32, y.size)
        val params = (p256().public as ECPublicKey).params
        return KeyFactory.getInstance("EC").generatePublic(ECPublicKeySpec(ECPoint(BigInteger(1, x), BigInteger(1, y)), params)) as ECPublicKey
    }

    private fun assertRefused(block: () -> Unit) {
        try {
            block()
        } catch (e: IllegalArgumentException) {
            return
        }
        throw AssertionError("expected a refusal")
    }
}

/**
 * A strict CBOR reader, for the tests only (the app writes CBOR, it never reads it): the shortest head for every
 * number, definite lengths, map keys in canonical order, nothing left over.
 */
internal class CborReader(private val bytes: ByteArray) {
    private var at = 0

    fun readAll(): Any = read().also { assertEquals("nothing left over", bytes.size, at) }

    private fun take(n: Long): ByteArray = bytes.copyOfRange(at, (at + n).toInt()).also { at += n.toInt() }

    private fun number(size: Int, least: Long): Long {
        var n = 0L
        repeat(size) { n = (n shl 8) or (bytes[at++].toLong() and 0xFF) }
        assertTrue("the shortest head", n >= least)
        return n
    }

    private fun read(): Any {
        val first = bytes[at++].toInt() and 0xFF
        val info = first and 31
        val n = when (info) {
            in 0..23 -> info.toLong()
            24 -> number(1, 24)
            25 -> number(2, 0x100)
            26 -> number(4, 0x10000)
            27 -> number(8, 0x100000000L)
            else -> throw AssertionError("indefinite or reserved length")
        }
        return when (first shr 5) {
            0 -> n
            1 -> -1 - n
            2 -> take(n)
            3 -> String(take(n), Charsets.UTF_8)
            4 -> List(n.toInt()) { read() }
            5 -> {
                val map = LinkedHashMap<Any, Any>()
                var last: ByteArray? = null
                repeat(n.toInt()) {
                    val start = at
                    val key = read()
                    val keyBytes = bytes.copyOfRange(start, at)
                    last?.let { assertTrue("canonical key order", Cbor.canonical(it, keyBytes) < 0) }
                    last = keyBytes
                    map[key] = read()
                }
                map
            }
            else -> throw AssertionError("not a WebAuthn CBOR type")
        }
    }
}
