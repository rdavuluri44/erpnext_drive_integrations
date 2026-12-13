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
        assertEquals("an algorithm as text is not one", emptyList<Long>(), (AuthFlow.stage(registration("pubKeyCredParams" to listOf(mapOf("alg" to "-7")))) as Stage.Register).algorithms)
        for (bad in listOf("challenge" to b64(challenge) + "=", "challenge" to 12, "user" to mapOf("id" to b64(handle)), "rp" to null,
            "excludeCredentials" to listOf(mapOf("id" to "a+b")), "pubKeyCredParams" to "ES256", "user" to mapOf("id" to "", "name" to "x"))) {
            assertEquals(bad.first, Stage.Unreadable("ak-stage-authenticator-webauthn"), AuthFlow.stage(registration(bad)))
        }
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
    fun fl18_theSameSessionsStagesAfterALostConnectionAreReadAsUsual() {
        // The executor asked again answers the stage it is at: each is read as the first time (the app acts in KeyFlow).
        assertEquals(Stage.Prompt, AuthFlow.stage(mapOf("component" to "ak-stage-prompt", "fields" to listOf(mapOf("field_key" to "app_key_attestation_object"), mapOf("field_key" to "app_key_client_data")))))
        assertTrue(AuthFlow.stage(registration()) is Stage.Register)
        assertEquals(Stage.Redirect("/if/user/"), AuthFlow.stage(mapOf("component" to "xak-flow-redirect", "to" to "/if/user/")))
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
        // A user.id that is not canonical base64url cannot round-trip exactly: the registration is unreadable, no key made.
        assertEquals(Stage.Unreadable("ak-stage-authenticator-webauthn"), AuthFlow.stage(registration("user" to mapOf("id" to "$sent=", "name" to "x"))))
    }
}
