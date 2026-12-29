package com.example.erp.core

import java.security.KeyPairGenerator
import java.security.interfaces.ECPublicKey
import java.security.spec.ECGenParameterSpec
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test


/** Addresses are written from parts, so no host stands in the source as a link (repository rule). */
private const val WEB = "https:" + "//"
private const val PLAIN = "http:" + "//"

/**
 * One test per row of the path table in AuthFlow.kt (FL rows). The answers are shaped from the owner's contract (d6097fb,
 * sections 2 to 4) and authentik's flow API as plain values: numbers stay numbers (`alg` -7), base64url stays text.
 */
class AuthFlowTest {
    private val host = "sso.example.com"
    private val b64 = WebAuthn::b64url
    private val challenge = ByteArray(32) { (it * 7).toByte() }
    private val handle = ByteArray(32) { 9 }
    private val held = ByteArray(32) { 3 }

    private fun registration(vararg change: Pair<String, Any?>): Map<String, Any?> = mapOf(
        "component" to "ak-stage-authenticator-webauthn",
        "registration" to mapOf(
            "rp" to mapOf("id" to host, "name" to "Sign-in"),
            "user" to mapOf("id" to b64(handle), "name" to "name@example.com", "displayName" to "Name"),
            "challenge" to b64(challenge),
            "pubKeyCredParams" to listOf(mapOf("type" to "public-key", "alg" to -7), mapOf("type" to "public-key", "alg" to -257)),
            "timeout" to 60000,
            "excludeCredentials" to listOf(mapOf("id" to b64(held), "type" to "public-key")),
            "authenticatorSelection" to mapOf("residentKey" to "required", "userVerification" to "required"),
            "attestation" to "direct",
        ) + change,
    )

    private fun created(): Created {
        val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
        val clientData = WebAuthn.clientData(WebAuthn.CREATE, challenge, "https://$host")
        val id = ByteArray(32) { 5 }
        return Created(id, clientData, WebAuthn.registrationData(host, KeyScope.of(host)!!.aaguid, id, pair.public as ECPublicKey), byteArrayOf(1, 2), listOf(byteArrayOf(4)))
    }

    @Test
    fun fl1_theExecutorAddressCarriesTheQueryEncodedOnce() {
        assertEquals("https://$host/api/v3/flows/executor/erp-mobile-enrollment/?query=itoken%3Dabc-1", AuthFlow.executor("https://$host", "erp-mobile-enrollment", AuthFlow.invitationQuery(Invitation("abc-1"))))
        assertEquals("https://$host/api/v3/flows/executor/sign-in/?query=next%3D%252Fapplication%252Fo%252Fauthorize%252F", AuthFlow.executor("https://$host", "sign-in", "next=%2Fapplication%2Fo%2Fauthorize%2F"))
        for (bad in listOf("", "../x", "a/b", "A", "a b")) assertNull(bad, AuthFlow.executor("https://$host", bad, ""))
    }

    @Test
    fun fl2_theRegistrationIsReadStrictly() {
        val stage = AuthFlow.stage(registration()) as Stage.Register
        assertEquals(host, stage.rpId)
        assertArrayEquals(handle, stage.userHandle)
        assertEquals("name@example.com", stage.userName)
        assertArrayEquals(challenge, stage.challenge)
        assertEquals(listOf(-7L, -257L), stage.algorithms)
        assertArrayEquals(held, stage.excluded.single())
        assertTrue("no excludeCredentials is none", (AuthFlow.stage(registration("excludeCredentials" to null)) as Stage.Register).excluded.isEmpty())
        assertEquals("an algorithm as text is ignored", listOf(-7L), (AuthFlow.stage(registration("pubKeyCredParams" to listOf(mapOf("alg" to "-7"), mapOf("alg" to -7)))) as Stage.Register).algorithms)
        assertEquals("an empty list is WebAuthn's default", emptyList<Long>(), (AuthFlow.stage(registration("pubKeyCredParams" to emptyList<Any>())) as Stage.Register).algorithms)
        for (bad in listOf("challenge" to 12, "user" to mapOf("id" to b64(handle)), "rp" to null,
            "excludeCredentials" to listOf(mapOf("id" to "a+b-")), "pubKeyCredParams" to "ES256", "user" to mapOf("id" to "", "name" to "x"))) {
            assertEquals(bad.first, "ak-stage-authenticator-webauthn", (AuthFlow.stage(registration(bad)) as Stage.Unreadable).component)
        }
    }

    /** authentik 2026.8 (stages/authenticator_webauthn/stage.py) through py_webauthn 3's options_to_json_dict, as sent. */
    private fun authentik(vararg change: Pair<String, Any?>): Map<String, Any?> = mapOf(
        "component" to "ak-stage-authenticator-webauthn",
        "pending_user" to "name", "pending_user_avatar" to "data:", "flow_info" to mapOf("title" to "Sign-up", "layout" to "stacked"),
        "registration" to mapOf(
            "rp" to mapOf("name" to "Sign-in", "id" to host),
            // user.uid: a SHA-256 hex digest, as UTF-8: 64 bytes.
            "user" to mapOf("id" to b64(uid.toByteArray(Charsets.UTF_8)), "name" to "name", "displayName" to "Name"),
            "challenge" to b64(ByteArray(64) { it.toByte() }),
            "pubKeyCredParams" to listOf(-8, -7, -36, -37, -38, -39, -257, -258, -259).map { mapOf("type" to "public-key", "alg" to it) },
            "timeout" to 60000,
            "excludeCredentials" to listOf(mapOf("id" to b64(held), "type" to "public-key", "transports" to listOf("internal"))),
            "authenticatorSelection" to mapOf("authenticatorAttachment" to "platform", "residentKey" to "preferred", "requireResidentKey" to false, "userVerification" to "required"),
            "attestation" to "direct", "hints" to listOf("client-device"),
        ) + change.toMap(),
    )
    private val uid = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"

    private fun readAuthentik(vararg change: Pair<String, Any?>) = AuthFlow.stage(authentik(*change))

    @Test
    fun fl2_authentiksRealRegistrationIsRead() {
        val stage = readAuthentik() as Stage.Register
        assertArrayEquals("the uid's 64 bytes", uid.toByteArray(Charsets.UTF_8), stage.userHandle)
        assertEquals(64, stage.challenge.size)
        assertEquals(b64(ByteArray(64) { it.toByte() }), stage.challengeText)
        assertEquals(listOf(-8L, -7L, -36L, -37L, -38L, -39L, -257L, -258L, -259L), stage.algorithms)
        assertArrayEquals("extra fields of an excluded key ignored", held, stage.excluded.single())
        assertTrue("no excludeCredentials at all", (readAuthentik("excludeCredentials" to null) as Stage.Register).excluded.isEmpty())
    }

    @Test
    fun fl2_userIdAndKeyIdsAreReadInAnyBase64() {
        val std = java.util.Base64.getEncoder()
        val odd = ByteArray(62) { (250 - it).toByte() } // has '+' / '/' in standard base64 and padding
        for (form in listOf(b64(odd), b64(odd) + "=", std.encodeToString(odd), std.withoutPadding().encodeToString(odd))) {
            val user = mapOf("id" to form, "name" to "name")
            assertArrayEquals(form, odd, (readAuthentik("user" to user) as Stage.Register).userHandle)
            assertArrayEquals(form, odd, (readAuthentik("excludeCredentials" to listOf(mapOf("id" to form, "type" to "public-key"))) as Stage.Register).excluded.single())
        }
        assertArrayEquals("64 bytes is WebAuthn's most", ByteArray(64) { 1 }, (readAuthentik("user" to mapOf("id" to b64(ByteArray(64) { 1 }), "name" to "n")) as Stage.Register).userHandle)
    }

    @Test
    fun fl2_theChallengeIsSentBackAsReceived() {
        val bytes = ByteArray(32) { (it * 7).toByte() }
        val padded = b64(bytes) + "="
        val stage = readAuthentik("challenge" to padded) as Stage.Register
        assertArrayEquals(bytes, stage.challenge)
        assertEquals(padded, stage.challengeText)
        val json = String(WebAuthn.clientData(WebAuthn.CREATE, stage.challenge, "${WEB}$host", stage.challengeText), Charsets.UTF_8)
        assertTrue("exactly as received", json.contains("\"challenge\":\"$padded\""))
        assertEquals("unpadded unchanged", b64(bytes), (readAuthentik("challenge" to b64(bytes)) as Stage.Register).challengeText)
    }

    @Test
    fun fl2_eachRefusalNamesItsFieldAndShapeOnly() {
        val secret = b64(ByteArray(65) { 7 })
        val cases = listOf(
            arrayOf<Any?>("user", mapOf("id" to secret, "name" to "n"), "registration.user.id: 87 chars, padding no, alphabet base64url"),
            arrayOf<Any?>("user", mapOf("id" to "a+b-", "name" to "n"), "registration.user.id: 4 chars, padding no, alphabet mixed"),
            arrayOf<Any?>("user", mapOf("id" to "AAA=A", "name" to "n"), "registration.user.id: 5 chars, padding no, alphabet other"),
            arrayOf<Any?>("user", mapOf("id" to "AAAAA===", "name" to "n"), "registration.user.id: 8 chars, padding yes, alphabet base64url"),
            arrayOf<Any?>("user", mapOf("id" to b64(handle), "name" to " "), "registration.user.name: 1 chars, padding no, alphabet other"),
            arrayOf<Any?>("challenge", "a+b/c+d/e+f/g+h/i+j/k+l/", "registration.challenge: 24 chars, padding no, alphabet base64"),
            arrayOf<Any?>("challenge", null, "registration.challenge: missing"),
            arrayOf<Any?>("pubKeyCredParams", listOf(mapOf("alg" to "-7"), mapOf("alg" to -7.5)), "registration.pubKeyCredParams: a list of 2"),
            arrayOf<Any?>("excludeCredentials", listOf(mapOf("id" to b64(held)), mapOf("type" to "public-key")), "registration.excludeCredentials[1].id: missing"),
            arrayOf<Any?>("excludeCredentials", mapOf("id" to b64(held)), "registration.excludeCredentials: an object"),
            arrayOf<Any?>("rp", mapOf("name" to "Sign-in"), "registration.rp.id: missing"),
        )
        for ((field, value, why) in cases) {
            val stage = readAuthentik(field as String to value) as Stage.Unreadable
            assertEquals(why.toString(), why, stage.why)
            assertTrue("never a value", !stage.why!!.contains(secret) && !stage.why!!.contains("a+b"))
        }
        assertEquals("registration: missing", (AuthFlow.stage(mapOf("component" to "ak-stage-authenticator-webauthn")) as Stage.Unreadable).why)
        assertNull("other steps carry none", (AuthFlow.stage(mapOf("component" to "ak-stage-captcha")) as Stage.Unreadable).why)
    }

    @Test
    fun fl3_theKeysAnswerIsTheContractsShapeWithTheExactClientData() {
        val made = created()
        @Suppress("UNCHECKED_CAST")
        val body = AuthFlow.registration(made)!!
        assertEquals("ak-stage-authenticator-webauthn", body["component"])
        @Suppress("UNCHECKED_CAST")
        val response = body["response"] as Map<String, Any?>
        assertEquals(b64(made.credentialId), response["id"])
        assertEquals(response["id"], response["rawId"])
        assertEquals("public-key", response["type"])
        assertEquals("platform", response["authenticatorAttachment"])
        assertEquals(emptyMap<String, Any?>(), response["clientExtensionResults"])
        @Suppress("UNCHECKED_CAST")
        val inner = response["response"] as Map<String, Any?>
        assertEquals(b64(made.clientDataJson!!), inner["clientDataJSON"])
        assertEquals(b64(made.attestationObject), inner["attestationObject"])
        assertEquals(listOf("internal"), inner["transports"])
        assertEquals("""{"type":"webauthn.create","challenge":"${b64(challenge)}","origin":"https://$host","crossOrigin":false}""", String(made.clientDataJson!!))
        assertNull("a hash alone cannot be sent here", AuthFlow.registration(Created(made.credentialId, null, made.authenticatorData, made.signature, made.chain)))
    }

    @Test
    fun fl4_thePromptGetsTheSameBytesAgain() {
        val made = created()
        assertEquals(Stage.Prompt, AuthFlow.stage(mapOf("component" to "ak-stage-prompt", "fields" to listOf(mapOf("field_key" to "app_key_attestation_object"), mapOf("field_key" to "app_key_client_data")))))
        assertEquals(Stage.Unreadable("ak-stage-prompt"), AuthFlow.stage(mapOf("component" to "ak-stage-prompt", "fields" to listOf(mapOf("field_key" to "username")))))
        assertEquals("no fields listed: the step", Stage.Prompt, AuthFlow.stage(mapOf("component" to "ak-stage-prompt")))
        assertEquals(mapOf("component" to "ak-stage-prompt", "app_key_attestation_object" to b64(made.attestationObject), "app_key_client_data" to b64(made.clientDataJson!!)), AuthFlow.prompt(made))
    }

    @Test
    fun fl5_theRedirectGivesItsTo() {
        assertEquals(Stage.Redirect("/application/o/authorize/?a=1"), AuthFlow.stage(mapOf("component" to "xak-flow-redirect", "to" to "/application/o/authorize/?a=1")))
        assertEquals(Stage.Unreadable("xak-flow-redirect"), AuthFlow.stage(mapOf("component" to "xak-flow-redirect")))
    }

    @Test
    fun fl6_everyRefusalCodeHasItsSentenceAndItsAction() {
        fun denied(text: String) = (AuthFlow.stage(mapOf("component" to "ak-stage-access-denied", "error_message" to text)) as Stage.Denied).refusal
        assertEquals(FlowRefusal.INVITATION, denied("APP_KEY_INVITATION_REFUSED: the invitation is not single use"))
        assertEquals(FlowRefusal.KEY, denied("APP_KEY_REFUSED: the key did not pass"))
        assertEquals(FlowRefusal.SIGN_IN, denied("APP_KEY_SIGNIN_REFUSED: not an enrolled key"))
        assertEquals(FlowRefusal.PROVIDER, denied("APP_KEY_PROVIDER_REFUSED: deleted"))
        assertEquals(FlowRefusal.INVITE_UNKNOWN, denied("Invalid invite/invite not found"))
        assertEquals(FlowRefusal.NO_KEY, denied("No (allowed) MFA authenticator configured."))
        assertEquals(FlowRefusal.OTHER, denied("Flow does not apply to current user."))
        assertEquals(setOf(FlowRefusal.SIGN_IN, FlowRefusal.NO_KEY), FlowRefusal.entries.filter { it.signUpAgain }.toSet())
        assertEquals(FlowRefusal.SUSPENDED, denied("APP_KEY_SUSPENDED: the person's keys are suspended"))
        assertEquals("Your sign-in is suspended for now. HR will contact you. Your key stays on this phone.", FlowRefusal.SUSPENDED.sentence)
        assertEquals(FlowRefusal.SESSION, denied("APP_KEY_SESSION_REFUSED: ended"))
        // An unknown or used invitation has run out (at most a day, the owner 8804073); the rule's refusal also covers a
        // person who already has a phone key (CONTRACT 5.7 `already-enrolled`, whose reason is not sent): said both.
        assertEquals(EXPIRED_APPROVAL, FlowRefusal.INVITE_UNKNOWN.sentence)
        assertTrue(FlowRefusal.INVITATION.sentence.contains("run out") && FlowRefusal.INVITATION.sentence.contains("already has a phone key"))
        assertTrue("the key is kept", FlowRefusal.SUSPENDED.sentence.contains("stays"))
        assertEquals(FlowRefusal.entries.size, FlowRefusal.entries.map { it.sentence }.toSet().size)
    }

    @Test
    fun fl7_authentiksOwnRefusalOfAnAnswerIsItsWords() {
        val again = registration() + ("response_errors" to mapOf("response" to listOf(mapOf("string" to "Registration failed. Please contact your administrator.", "code" to "invalid"))))
        assertEquals(Stage.Rejected("Registration failed. Please contact your administrator."), AuthFlow.stage(again))
        val signIn = mapOf("component" to "ak-stage-authenticator-validate", "response_errors" to mapOf("webauthn" to listOf(mapOf("string" to "Assertion failed"))))
        assertEquals(Stage.Rejected("Assertion failed"), AuthFlow.stage(signIn))
    }

    @Test
    fun fl8_identificationSendsTheUserName() {
        assertEquals(Stage.Identify, AuthFlow.stage(mapOf("component" to "ak-stage-identification", "user_fields" to listOf("username", "email"))))
        assertEquals(mapOf("component" to "ak-stage-identification", "uid_field" to "name@example.com"), AuthFlow.identify("name@example.com"))
    }

    @Test
    fun fl9_theValidateStepsWebauthnChallengeIsRead() {
        val body = mapOf(
            "component" to "ak-stage-authenticator-validate",
            "device_challenges" to listOf(
                mapOf("device_class" to "totp", "device_uid" to "1", "challenge" to emptyMap<String, Any?>()),
                mapOf("device_class" to "webauthn", "device_uid" to "2", "challenge" to mapOf("challenge" to b64(challenge), "rpId" to host, "allowCredentials" to listOf(mapOf("id" to b64(held), "type" to "public-key")), "userVerification" to "required")),
            ),
        )
        val stage = AuthFlow.stage(body) as Stage.Validate
        assertEquals(host, stage.rpId)
        assertArrayEquals(challenge, stage.challenge)
        assertArrayEquals(held, stage.allow.single())
        assertEquals(Stage.Unreadable("ak-stage-authenticator-validate"), AuthFlow.stage(mapOf("component" to "ak-stage-authenticator-validate", "device_challenges" to listOf(mapOf("device_class" to "totp")))))
    }

    @Test
    fun fl10_theSignaturesAnswerIsTheContractsShape() {
        val asserted = Asserted(held, WebAuthn.clientData(WebAuthn.GET, challenge, "https://$host"), WebAuthn.assertionData(host, 1), byteArrayOf(8), handle)
        assertEquals(
            mapOf("component" to "ak-stage-authenticator-validate", "webauthn" to mapOf("id" to b64(held), "rawId" to b64(held), "type" to "public-key",
                "response" to mapOf("clientDataJSON" to b64(asserted.clientDataJson!!), "authenticatorData" to b64(asserted.authenticatorData), "signature" to b64(byteArrayOf(8)), "userHandle" to b64(handle)))),
            AuthFlow.signature(asserted),
        )
    }

    @Test
    fun fl11_anUnknownStepStops() {
        assertEquals(Stage.Unreadable("ak-stage-captcha"), AuthFlow.stage(mapOf("component" to "ak-stage-captcha")))
        assertEquals(Stage.Unreadable(null), AuthFlow.stage(null))
        assertEquals(Stage.Unreadable(null), AuthFlow.stage(mapOf("type" to "native")))
    }

    private val erp = "${WEB}erp.example.com"
    private val sso = "https://$host"
    private val back = "${WEB}erp.example.com/signed-in"
    private fun next(location: String?, status: Int = 302, from: String = "$erp/api/method/frappe.integrations.oauth2.authorize?x=1") =
        AuthFlow.next(from, Page(status, location, null), back, listOf(erp, sso), sso)

    @Test
    fun fl12_theReturnIsHandedToTheSignInsOwnCheck() {
        val hop = next("${WEB}erp.example.com/signed-in?code=c1&state=s1") as Hop.Back
        assertEquals("${WEB}erp.example.com/signed-in?code=c1&state=s1", hop.link)
        assertTrue("relative to where it came from", next("/signed-in?code=c1&state=s1") is Hop.Back)
        assertTrue(!hop.toString().contains("c1"))
    }

    @Test
    fun fl13_aFlowPageGoesThroughTheExecutor() {
        assertEquals(Hop.Flow("default-authentication-flow", "next=%2Fapplication%2Fo%2Fauthorize%2F%3Fclient_id%3Dx"), next("$sso/if/flow/default-authentication-flow/?next=%2Fapplication%2Fo%2Fauthorize%2F%3Fclient_id%3Dx"))
        assertEquals(Hop.Flow("sign-in", ""), next("/if/flow/sign-in/", from = "$sso/application/o/authorize/?a=1"))
        assertEquals("a flow page on the ERP is just a page", Hop.Go("$erp/if/flow/x/"), next("$erp/if/flow/x/"))
        assertTrue(next("$sso/if/flow/a/b/") is Hop.Stop)
    }

    @Test
    fun fl14_aStepOnTheTwoHostsIsFollowedByTheAppItself() {
        assertEquals(Hop.Go("$sso/application/o/authorize/?client_id=x"), next("$sso/application/o/authorize/?client_id=x"))
        assertEquals(Hop.Go("$erp/login?redirect-to=%2Fx"), next("/login?redirect-to=%2Fx"))
    }

    @Test
    fun fl15_anythingElseStops() {
        for (bad in listOf("${WEB}evil.example.com/x", "${PLAIN}erp.example.com/x", "${WEB}erp.example.com:8443/x", "${WEB}user@erp.example.com/x",
            "${WEB}erp.example.com/x#frag", "${WEB}erp.example.com/signed-in#code=1", "javascript:alert(1)", "%%")) {
            assertTrue(bad, next(bad) is Hop.Stop)
        }
        assertEquals(Hop.Stop(AuthFlow.NOT_BACK), next(null))
        assertEquals(Hop.Stop(AuthFlow.NOT_BACK), next("$erp/x", status = 200))
    }

    @Test
    fun fl16_theStepsHaveALimit() {
        assertTrue(AuthFlow.MOST_HOPS in 8..32)
        assertTrue(AuthFlow.TOO_MANY.isNotBlank())
    }

    @Test
    fun fl17_aConsentStepIsAnsweredWithItsToken() {
        assertEquals(Stage.Consent("t-1"), AuthFlow.stage(mapOf("component" to "ak-stage-consent", "token" to "t-1", "permissions" to emptyList<Any>())))
        assertEquals(mapOf("component" to "ak-stage-consent", "token" to "t-1"), AuthFlow.consent("t-1"))
        assertEquals(mapOf("component" to "ak-stage-consent"), AuthFlow.consent(null))
    }

    @Test
    fun fl19_aBodyless302IsFollowedOnlyToTheSameExecutor() {
        val base = "${WEB}$host"
        val at = "$base/api/v3/flows/executor/erp-mobile-enrollment/?query=itoken%3Dabc"
        // authentik's stage_ok: redirect_with_qs to the executor, relative, the same query.
        assertEquals(at, AuthFlow.executorRedirect(at, "/api/v3/flows/executor/erp-mobile-enrollment/?query=itoken%3Dabc", base))
        assertEquals(at, AuthFlow.executorRedirect(at, at, base))
        for (bad in listOf(null, "/if/user/", "/api/v3/flows/executor/other/?query=x", "${WEB}evil.example.com/api/v3/flows/executor/erp-mobile-enrollment/",
            "${PLAIN}$host/api/v3/flows/executor/erp-mobile-enrollment/", "${WEB}$host:8443/api/v3/flows/executor/erp-mobile-enrollment/",
            "${WEB}x@$host/api/v3/flows/executor/erp-mobile-enrollment/", "/api/v3/flows/executor/erp-mobile-enrollment/#f", "${WEB}[bad",
            "", "   ", "//evil.example/api/v3/flows/executor/erp-mobile-enrollment/",
            "/api/v3/flows/executor/%2e%2e/", "/api/v3/flows/executor/erp-mobile-enrollment%2F", "/api/v3/flows/executor/erp%2Fmobile-enrollment/",
            "${WEB}$host/api/v3/flows/executor/x/../erp-mobile-enrollment/", "${WEB}$host/api/v3/flows/executor/erp-mobile-enrollment/../erp-mobile-enrollment/",
            "${WEB}${host.uppercase()}/api/v3/flows/executor/erp-mobile-enrollment/", "/api/v3/flows/executor\\erp-mobile-enrollment/",
            "${WEB}$host:443/api/v3/flows/executor/erp-mobile-enrollment/")) {
            assertNull(bad, AuthFlow.executorRedirect(at, bad, base))
        }
        assertEquals("a relative ../ that resolves back to the same path is followed", "$base/api/v3/flows/executor/erp-mobile-enrollment/",
            AuthFlow.executorRedirect(at, "../erp-mobile-enrollment/", base))
        assertNull("only from an executor", AuthFlow.executorRedirect("$base/if/flow/x/", "/if/flow/x/", base))
    }

    @Test
    fun fl18_theSameSessionsStagesAfterALostConnectionAreReadAsUsual() {
        // The executor asked again answers the stage it is at: each is read as the first time (the app acts in KeyFlow).
        assertEquals(Stage.Prompt, AuthFlow.stage(mapOf("component" to "ak-stage-prompt", "fields" to listOf(mapOf("field_key" to "app_key_attestation_object"), mapOf("field_key" to "app_key_client_data")))))
        assertTrue(AuthFlow.stage(registration()) is Stage.Register)
        assertEquals(Stage.Redirect("/if/user/"), AuthFlow.stage(mapOf("component" to "xak-flow-redirect", "to" to "/if/user/")))
    }

    @Test
    fun fl21_theConsentValueIsReadOnlyFromThisAttemptsOwnPage() {
        // The page as the pinned template writes it (tests/test_chat_mas_templates.py holds the two together).
        val sample = java.io.File("src/test/resources/consent-page.html").readText(Charsets.UTF_8)
        val base = "${WEB}chat-auth.example.invalid"
        val at = "$base/consent/01KBCONSENT0000000000000AA"
        val state = "c3RhdGUtb2YtdGhpcy1vbmU"
        val csrf = "Zm9ybS12YWx1ZS1vZi10aGUtY29uc2VudC1wYWdlLTE"
        val open = """<form method="POST" class="cpd-form-root" id="cloud-continue">"""
        val input = """<input type="hidden" name="csrf" value="$csrf" />"""
        fun read(html: String? = sample, place: String = at, status: Int = 200, mine: String = state, name: String = "name") =
            AuthFlow.consentCsrf(place, Page(status, null, null, html), base, ConsentFor(mine, name))
        /** The sample with [from] (which must stand in it) replaced once. */
        fun with(from: String, to: String): String = sample.also { assertTrue(from, from in it) }.replaceFirst(from, to)
        assertEquals(csrf, read())
        assertEquals("a base with a slash at its end", csrf, AuthFlow.consentCsrf(at, Page(200, null, null, sample), "$base/", ConsentFor(state, "name")))
        // Whose consent it is: another attempt's page, another person's, or nothing to compare with.
        for (other in listOf("c3RhdGUtb2YtdGhlLW90aGVy", state.dropLast(1), state.drop(1), "", "c3Rh", "$state\"")) assertNull(other, read(mine = other))
        assertNull("the state elsewhere on the page is not the cancel link's", read(with("state=$state", "x=$state")))
        for (other in listOf("other", "nam", "ame", "", " ")) assertNull(other, read(name = other))
        // Where it stands.
        for (other in listOf(
            "${WEB}sso.example.invalid/consent/01KBCONSENT0000000000000AA", "${PLAIN}chat-auth.example.invalid/consent/01KBCONSENT0000000000000AA",
            "$base.evil.example/consent/01KBCONSENT0000000000000AA", "$base:444/consent/01KBCONSENT0000000000000AA", "$base/device/01KBCONSENT0000000000000AA",
            "$base/consent/01KBCONSENT0000000000000A", "$base/consent/01KBCONSENT0000000000000AAA", "$at/", "$at?x=1", "$at#x", "$base/x/consent/01KBCONSENT0000000000000AA",
        )) assertNull(other, read(place = other))
        // What came: only a 200 page.
        for (status in listOf(201, 303, 403, 500)) assertNull("$status", read(status = status))
        assertNull("no page", read(html = null))
        // Its form: one, a POST with no address, one hidden csrf and nothing else.
        assertNull("a refusal page has only the logout form", read(with(open, """<form method="POST" action="/logout">""")))
        assertNull("two such forms", read(with(open, "$open</form>$open")))
        assertNull("two, the other written differently", read(with("<body>", "<body><form id='cloud-continue'></form>")))
        assertNull("an address of its own", read(with(open, open.dropLast(1) + """ action="/x">""")))
        assertNull("a GET", read(with(open, open.replace("POST", "GET"))))
        assertNull("only an id that starts so", read(with(open, open.replace("cloud-continue", "cloud-continue-2"))))
        assertNull("never the logout form's value", read(with(input, "")))
        assertNull("a second field", read(with(input, """$input<input type="checkbox" name="all" />""")))
        assertNull("a field the person would see", read(with(input, input.replace("hidden", "text"))))
        assertNull("another field", read(with(input, input.replace("name=\"csrf\"", "name=\"token\""))))
        for (bad in listOf("", "a&amp;b=c", "a b", "a%20b")) assertNull(bad, read(with(input, input.replace(csrf, bad))))
        assertNull("cut short", read(sample.replace("</form>", "")))
        assertNull("a form inside the form", read(with(input, "$input<form>")))
        // Nothing of it is ever printed.
        assertEquals("ConsentFor(…)", ConsentFor(state, "name").toString())
        assertEquals("Page(200)", Page(200, null, null, sample).toString())
    }

    @Test
    fun fl10_theUserHandleIsTheEnrolmentsUserIdExactly() {
        // K16c (the owner, #225 7344414754): the gate refuses a missing or different userHandle.
        val sent = "AAECAwQFBgcICQoLDA0ODxAREhMUFRYXGBkaGxwdHh8"
        val made = AuthFlow.stage(registration("user" to mapOf("id" to sent, "name" to "name@example.com"))) as Stage.Register
        val asserted = Asserted(held, WebAuthn.clientData(WebAuthn.GET, challenge, "${WEB}$host"), WebAuthn.assertionData(host, 1), byteArrayOf(8), made.userHandle)
        @Suppress("UNCHECKED_CAST")
        val response = (AuthFlow.signature(asserted)!!["webauthn"] as Map<String, Any?>)["response"] as Map<String, Any?>
        assertEquals("exactly as received", sent, response["userHandle"])
        assertNull("never sent without one", AuthFlow.signature(Asserted(held, asserted.clientDataJson, asserted.authenticatorData, byteArrayOf(8), ByteArray(0))))
        // A padded user.id is read too; its bytes are the handle, sent back in the canonical form (authentik never pads).
        assertArrayEquals(made.userHandle, (AuthFlow.stage(registration("user" to mapOf("id" to "$sent=", "name" to "x"))) as Stage.Register).userHandle)
    }
}
