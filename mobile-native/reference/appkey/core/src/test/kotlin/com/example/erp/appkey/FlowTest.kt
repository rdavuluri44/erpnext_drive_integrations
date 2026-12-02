// SPDX-License-Identifier: AGPL-3.0-or-later
// Tests of the app-key reference (P82) against a pretend sign-in service. Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test
import java.net.URI
import java.net.URLDecoder
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate

private const val BASE = "https://$TEST_RP"
private const val TOKEN = "0b6a3c1e-8d2f-4f5a-9e7b-1c2d3e4f5a6b"
private const val USER_HANDLE = "dXNlci1oYW5kbGUtMQ"

/** The enrolment flow of CONTRACT.md section 2, played by a pretend sign-in service that checks every request. */
class EnrolmentTest {
    private val service = SignInService(BASE)
    private val challenge = B64Url.encode(randomBytes(32))
    private var sentAttestation: String? = null
    private var sentClientData: String? = null
    var rpInOptions = TEST_RP
    var secondAnswer: () -> HttpResponse = { json(200, mapOf("component" to "ak-stage-prompt", "fields" to listOf(mapOf("field_key" to "app_key_attestation_object"), mapOf("field_key" to "app_key_client_data")))) }
    var thirdAnswer: () -> HttpResponse = { json(200, mapOf("component" to "xak-flow-redirect", "to" to "/")) }
    var firstAnswer: (() -> HttpResponse)? = null

    private val http = FakeHttp { r ->
        assertEquals("$BASE/api/v3/flows/executor/erp-mobile-enrollment/?query=itoken%3D$TOKEN", r.url)
        assertEquals("application/json", r.headers["Accept"])
        when {
            r.method == "GET" -> firstAnswer?.invoke() ?: json(
                200,
                mapOf(
                    "component" to "ak-stage-authenticator-webauthn",
                    "registration" to mapOf(
                        "rp" to mapOf("id" to rpInOptions, "name" to "authentik"),
                        "user" to mapOf("id" to USER_HANDLE, "name" to "person", "displayName" to "Person"),
                        "challenge" to challenge,
                        "pubKeyCredParams" to listOf(mapOf("type" to "public-key", "alg" to -7), mapOf("type" to "public-key", "alg" to -257)),
                        "authenticatorSelection" to mapOf("residentKey" to "required", "userVerification" to "required"),
                        "attestation" to "direct",
                    ),
                ),
                cookies = listOf("authentik_session=s1; Path=/; HttpOnly; Secure", "authentik_csrf=c1; Path=/; Secure"),
            )
            r.jsonBody()["component"] == "ak-stage-authenticator-webauthn" -> {
                assertEquals("c1", r.headers["X-authentik-CSRF"])
                assertEquals("authentik_session=s1; authentik_csrf=c1", r.headers["Cookie"])
                assertEquals("application/json", r.headers["Content-Type"])
                checkRegistration(r.jsonBody())
                secondAnswer()
            }
            r.jsonBody()["component"] == "ak-stage-prompt" -> {
                assertEquals("c1", r.headers["X-authentik-CSRF"])
                val body = r.jsonBody()
                assertEquals(setOf("component", "app_key_attestation_object", "app_key_client_data"), body.keys)
                assertEquals(sentAttestation, body["app_key_attestation_object"])
                assertEquals(sentClientData, body["app_key_client_data"])
                thirdAnswer()
            }
            else -> error("unexpected request")
        }
    }

    /** What the service checks of step 2 (authentik's own check and the app-keys rule), done here with the JCA. */
    private fun checkRegistration(body: Map<String, Any?>) {
        val credential = body.objOrNull("response")!!
        assertEquals("public-key", credential["type"])
        assertEquals(credential["id"], credential["rawId"])
        assertEquals("platform", credential["authenticatorAttachment"])
        val response = credential.objOrNull("response")!!
        assertEquals(listOf("internal"), response["transports"])
        sentClientData = response.text("clientDataJSON")
        sentAttestation = response.text("attestationObject")
        val clientData = B64Url.decode(sentClientData!!)
        val cd = Json.obj(String(clientData))
        assertEquals(mapOf("type" to "webauthn.create", "challenge" to challenge, "origin" to BASE, "crossOrigin" to false), cd)
        @Suppress("UNCHECKED_CAST")
        val obj = CborReader.read(B64Url.decode(sentAttestation!!)) as Map<Any?, Any?>
        assertEquals("android-key", obj["fmt"])
        val authData = obj["authData"] as ByteArray
        assertArrayEquals(sha256(TEST_RP.toByteArray()), authData.copyOfRange(0, 32))
        assertEquals(0x45, authData[32].toInt())
        assertEquals("3afe8bda553a4a9dbf07f7a98be90bd6", hex(authData.copyOfRange(37, 53)))
        val idLength = ((authData[53].toInt() and 0xFF) shl 8) or (authData[54].toInt() and 0xFF)
        assertEquals(32, idLength)
        assertEquals(credential["id"], B64Url.encode(authData.copyOfRange(55, 55 + idLength)))
        @Suppress("UNCHECKED_CAST")
        val st = obj["attStmt"] as Map<Any?, Any?>
        assertEquals(-7L, st["alg"])
        val certificates = (st["x5c"] as List<*>).map {
            CertificateFactory.getInstance("X.509").generateCertificate((it as ByteArray).inputStream()) as X509Certificate
        }
        val leaf = certificates[0]
        certificates.zipWithNext().forEach { (child, parent) -> child.verify(parent.publicKey) }
        assertTrue(es256Verify(leaf.publicKey, authData + sha256(clientData), st["sig"] as ByteArray))
        val cose = CborReader.read(authData.copyOfRange(55 + idLength, authData.size)) as Map<*, *>
        val point = (leaf.publicKey as java.security.interfaces.ECPublicKey).w
        assertArrayEquals(CoseKey.unsigned32(point.affineX), cose[-2L] as ByteArray)
        assertArrayEquals(CoseKey.unsigned32(point.affineY), cose[-3L] as ByteArray)
        // The attestation challenge inside the KeyDescription is SHA-256 of these client data bytes.
        val extension = leaf.getExtensionValue("1.3.6.1.4.1.11129.2.1.17")
        assertTrue(hex(extension).contains("0420" + hex(sha256(clientData))))
    }

    private val auth = TestAuthenticator()
    private val records = MemoryRecords()

    private fun enrol() = Enrolment(http, service, auth, records).run(Invitation(TOKEN, EnrolmentFlow.PHONE))

    @Test
    fun `the three steps, then the key is recorded with counter 0`() {
        val record = enrol()
        assertEquals(3, http.requests.size)
        assertEquals(listOf("GET", "POST", "POST"), http.requests.map { it.method })
        assertEquals(KeyKind.PHONE, record.kind)
        assertEquals(USER_HANDLE, record.userHandle)
        assertEquals(TEST_RP, record.rpId)
        assertEquals(0L, record.lastCount)
        assertEquals(record, records.read(KeyKind.PHONE))
        assertEquals(1, auth.signed.size) // one biometric prompt
        assertTrue(auth.deleted.isEmpty())
    }

    @Test
    fun `a re-key replaces the previous key on the phone after the service accepted the new one`() {
        records.write(KeyRecord(KeyKind.PHONE, "appkey-old", "b2xk", "b2xk", TEST_RP, 41))
        val record = enrol()
        assertEquals(listOf("appkey-old"), auth.deleted)
        assertEquals(0L, record.lastCount)
        assertTrue(record.alias != "appkey-old")
    }

    @Test
    fun `another relying party in the options - no key is made`() {
        rpInOptions = "evil.example.test"
        assertThrows(FlowStop.Refused::class.java) { enrol() }
        assertTrue(auth.keys.isEmpty() && auth.challenges.isEmpty())
        assertEquals(1, http.requests.size)
    }

    @Test
    fun `an unknown or used invitation stops before any key`() {
        firstAnswer = { json(200, mapOf("component" to "ak-stage-access-denied", "error_message" to "Invalid invite/invite not found")) }
        val stop = assertThrows(FlowStop.Denied::class.java) { enrol() }
        assertNull(stop.code)
        assertEquals("Invalid invite/invite not found", stop.text)
        assertTrue(auth.challenges.isEmpty())
    }

    @Test
    fun `the rule refuses the key - it is deleted and nothing is recorded`() {
        thirdAnswer = { json(200, mapOf("component" to "ak-stage-access-denied", "error_message" to "APP_KEY_REFUSED: This key was not made by ERP Mobile.")) }
        val stop = assertThrows(FlowStop.Denied::class.java) { enrol() }
        assertEquals(RefusalCode.APP_KEY_REFUSED, stop.code)
        assertEquals("This key was not made by ERP Mobile.", stop.text)
        assertEquals(1, auth.deleted.size)
        assertNull(records.read(KeyKind.PHONE))
    }

    @Test
    fun `authentik refuses at its own step - the key is deleted`() {
        secondAnswer = { json(200, mapOf("component" to "ak-stage-authenticator-webauthn", "response_errors" to mapOf("response" to listOf(mapOf("string" to "Registration failed. Please contact your administrator.", "code" to "invalid"))))) }
        val stop = assertThrows(FlowStop.AskedAgain::class.java) { enrol() }
        assertEquals(listOf("Registration failed. Please contact your administrator."), stop.errors)
        assertEquals(1, auth.deleted.size)
        assertNull(records.read(KeyKind.PHONE))
    }

    @Test
    fun `the invitation's refusal codes are read`() {
        thirdAnswer = { json(200, mapOf("component" to "ak-stage-access-denied", "error_message" to "APP_KEY_INVITATION_REFUSED: Ask your administrator.")) }
        assertEquals(RefusalCode.APP_KEY_INVITATION_REFUSED, assertThrows(FlowStop.Denied::class.java) { enrol() }.code)
    }

    @Test
    fun `no answer from the service - nothing is kept`() {
        secondAnswer = { HttpResponse(502, emptyMap(), "<html>".toByteArray()) }
        assertThrows(FlowStop.NoAnswer::class.java) { enrol() }
        assertNull(records.read(KeyKind.PHONE))
        assertEquals(1, auth.deleted.size)
    }
}

/** 3a: the app signs itself in (CONTRACT.md section 3a), and 3b: it signs for a computer. */
class SignInTest {
    private val service = SignInService(BASE)
    private val client = OAuthClient("erp-mobile", "${HTTPS}erp.example.test/signed-in")
    private val auth = TestAuthenticator()
    private val records = MemoryRecords()
    private val counter = SignCounter(records)
    private val key = auth.createKey(KeyKind.PHONE, ByteArray(32))
    private val credentialId = B64Url.encode(randomBytes(32))
    private val flowQuery = "next=%2Fapplication%2Fo%2Fauthorize%2F%3Fclient_id%3Derp-mobile%26state%3Dx"
    private val challenge = B64Url.encode(randomBytes(32))
    private var state: String? = null
    private var codeChallenge: String? = null
    var allow = listOf(credentialId)
    var validateAnswer: (() -> HttpResponse)? = null
    var finalLocation: (String) -> String = { s -> "${HTTPS}erp.example.test/signed-in?code=CODE1&state=$s" }
    var signedCount = -1L

    init {
        records.write(KeyRecord(KeyKind.PHONE, key.alias, credentialId, USER_HANDLE, TEST_RP, 6))
    }

    private val http = FakeHttp { r ->
        val uri = URI(r.url)
        assertEquals(TEST_RP, uri.host)
        when {
            uri.path == "/application/o/authorize/" && uri.rawQuery.contains("response_type") -> {
                val q = queryOf(r.url)
                assertEquals(setOf("client_id", "response_type", "redirect_uri", "scope", "state", "code_challenge", "code_challenge_method"), q.keys)
                assertEquals("erp-mobile", q["client_id"]); assertEquals("code", q["response_type"])
                assertEquals("openid email profile", q["scope"]); assertTrue(uri.rawQuery.contains("scope=openid%20email%20profile"))
                assertEquals("S256", q["code_challenge_method"]); assertEquals(client.redirectUri, q["redirect_uri"])
                state = q["state"]; codeChallenge = q["code_challenge"]
                assertNull(r.headers["Cookie"])
                redirectTo("/if/flow/default-authentication-flow/?$flowQuery", listOf("authentik_session=s9; Path=/"))
            }
            uri.path == "/api/v3/flows/executor/default-authentication-flow/" -> {
                assertEquals(flowQuery, URLDecoder.decode(uri.rawQuery.removePrefix("query="), "UTF-8"))
                assertTrue(r.headers["Cookie"]!!.contains("authentik_session=s9"))
                if (r.method == "GET") return@FakeHttp json(200, mapOf("component" to "ak-stage-identification", "user_fields" to listOf("username")), listOf("authentik_csrf=k2; Path=/"))
                assertEquals("k2", r.headers["X-authentik-CSRF"])
                val body = r.jsonBody()
                when (body["component"]) {
                    "ak-stage-identification" -> {
                        assertEquals("person", body["uid_field"])
                        json(200, mapOf("component" to "ak-stage-authenticator-validate", "device_challenges" to listOf(
                            mapOf("device_class" to "totp", "device_uid" to "9", "challenge" to emptyMap<String, Any>()),
                            mapOf("device_class" to "webauthn", "device_uid" to "1", "challenge" to mapOf(
                                "challenge" to challenge, "rpId" to TEST_RP, "timeout" to 60000,
                                "allowCredentials" to allow.map { mapOf("id" to it, "type" to "public-key") },
                                "userVerification" to "required",
                            )),
                        )))
                    }
                    "ak-stage-authenticator-validate" -> {
                        val w = body.objOrNull("webauthn")!!
                        assertEquals(credentialId, w["id"]); assertEquals(credentialId, w["rawId"]); assertEquals("public-key", w["type"])
                        val resp = w.objOrNull("response")!!
                        assertEquals(USER_HANDLE, resp["userHandle"])
                        val clientData = B64Url.decode(resp.text("clientDataJSON")!!)
                        assertEquals(mapOf("type" to "webauthn.get", "challenge" to challenge, "origin" to BASE, "crossOrigin" to false), Json.obj(String(clientData)))
                        val ad = B64Url.decode(resp.text("authenticatorData")!!)
                        assertEquals(37, ad.size)
                        assertArrayEquals(sha256(TEST_RP.toByteArray()), ad.copyOfRange(0, 32))
                        assertEquals(0x05, ad[32].toInt())
                        signedCount = java.nio.ByteBuffer.wrap(ad, 33, 4).int.toLong() and 0xFFFFFFFFL
                        assertTrue(es256Verify(key.publicKey, ad + sha256(clientData), B64Url.decode(resp.text("signature")!!)))
                        validateAnswer?.invoke() ?: json(200, mapOf("component" to "xak-flow-redirect", "to" to "/application/o/authorize/?client_id=erp-mobile&state=x"))
                    }
                    else -> error("unexpected stage")
                }
            }
            uri.path == "/application/o/authorize/" -> {
                assertTrue(r.headers["Cookie"]!!.contains("authentik_session=s9"))
                redirectTo(finalLocation(state!!))
            }
            uri.path == "/application/o/token/" -> {
                assertEquals("application/x-www-form-urlencoded", r.headers["Content-Type"])
                val form = queryOf("${HTTPS}x.example.test/?" + String(r.body!!))
                assertEquals("authorization_code", form["grant_type"]); assertEquals("CODE1", form["code"])
                assertEquals(client.redirectUri, form["redirect_uri"]); assertEquals("erp-mobile", form["client_id"])
                assertEquals(codeChallenge, B64Url.encode(sha256(form["code_verifier"]!!.toByteArray())))
                json(200, mapOf("access_token" to "AT", "token_type" to "Bearer", "expires_in" to 300, "refresh_token" to "RT", "id_token" to "IT"))
            }
            else -> error("unexpected address ${uri.path}")
        }
    }

    private fun signIn() = OwnSignIn(http, service, client, auth, records, counter).run("person")

    @Test
    fun `authorize, identification, the passkey with an odd counter, the code, the tokens`() {
        val tokens = signIn()
        assertEquals("AT", tokens.accessToken)
        assertEquals(7L, signedCount) // the next odd number above the stored 6
        assertEquals(7L, records.read(KeyKind.PHONE)!!.lastCount)
        assertEquals(1, auth.signed.size)
        assertEquals(6, http.requests.size)
        assertEquals("TokenAnswer(access_token, token_type, expires_in, refresh_token, id_token)", tokens.toString())
    }

    @Test
    fun `a return with another state is refused, no token exchange`() {
        finalLocation = { "${HTTPS}erp.example.test/signed-in?code=CODE1&state=other" }
        assertThrows(FlowStop.Refused::class.java) { signIn() }
        assertTrue(http.requests.none { it.url.contains("/token/") })
    }

    @Test
    fun `a redirect off the sign-in service is refused`() {
        finalLocation = { "${HTTPS}evil.example.test/steal" }
        assertThrows(FlowStop.Refused::class.java) { signIn() }
    }

    @Test
    fun `a suspended person - the code is read, the key is kept`() {
        validateAnswer = { json(200, mapOf("component" to "ak-stage-access-denied", "error_message" to "APP_KEY_SUSPENDED: Ask HR.")) }
        assertEquals(RefusalCode.APP_KEY_SUSPENDED, assertThrows(FlowStop.Denied::class.java) { signIn() }.code)
        assertTrue(auth.deleted.isEmpty())
    }

    @Test
    fun `authentik's own refusal of the assertion`() {
        validateAnswer = { json(200, mapOf("component" to "ak-stage-authenticator-validate", "response_errors" to mapOf("webauthn" to listOf(mapOf("string" to "Assertion failed"))))) }
        assertEquals(listOf("Assertion failed"), assertThrows(FlowStop.AskedAgain::class.java) { signIn() }.errors)
    }

    @Test
    fun `a challenge for other keys - refused before the counter moves or the prompt shows`() {
        allow = listOf("b3RoZXI")
        assertThrows(FlowStop.Refused::class.java) { signIn() }
        assertEquals(6L, records.read(KeyKind.PHONE)!!.lastCount)
        assertTrue(auth.signed.isEmpty())
    }

    @Test
    fun `no key on the phone - nothing is sent`() {
        records.delete(KeyKind.PHONE)
        assertThrows(FlowStop.Refused::class.java) { signIn() }
        assertTrue(http.requests.isEmpty())
    }

    @Test
    fun `3b - signing for a computer uses an even counter and the browser's client data hash`() {
        val signer = OtherDeviceSigner(auth, records, counter)
        val hash = sha256("the computer's client data".toByteArray())
        val a = signer.sign(TEST_RP, hash, listOf(credentialId))
        assertEquals("00000008", hex(a.authData.copyOfRange(33, 37)))
        assertEquals(0x05, a.authData[32].toInt())
        assertTrue(es256Verify(key.publicKey, a.authData + hash, a.signature))
        assertEquals(USER_HANDLE, a.userHandle)
        // the app's own sign-in after it: odd again, above
        assertEquals(9L, counter.reserve(KeyKind.PHONE, Route.OWN_SIGN_IN))
        assertThrows(FlowStop.Refused::class.java) { signer.sign("evil.example.test", hash) }
    }
}
