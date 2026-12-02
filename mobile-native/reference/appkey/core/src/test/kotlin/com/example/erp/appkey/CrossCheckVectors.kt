// SPDX-License-Identifier: AGPL-3.0-or-later
// The cross-check's Kotlin half (P82). Written by the owner's AI agent (Claude).
package com.example.erp.appkey

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File
import java.nio.file.Files

/*
 * Builds registrations and sign-ins with this reference's own code (Enrolment, OwnSignIn, OtherDeviceSigner) against
 * a permissive pretend sign-in service that only records what the app sends, and writes them with the fake root to
 * `vectors.json` in a folder given on the command line. crosscheck/cross_check.py then feeds them to the sign-in
 * service's own checker (app_keys.py) with that fake root as its only trusted root, as test_app_keys.py does.
 *
 * The folder is a temporary one outside the repository; the fake root is made fresh at every run and never stored
 * anywhere else. No real profile can name it.
 */
object CrossCheckVectors {
    private const val BASE = "https://$TEST_RP"

    /** Records the app's POST bodies; answers each stage so the flow goes on. */
    private class RecordingService(private val registrationChallenge: String) : Http {
        val posts = ArrayList<Map<String, Any?>>()
        var assertionChallenge = ""
        var state = ""

        override fun send(request: HttpRequest): HttpResponse {
            val path = java.net.URI(request.url).path
            if (path == "/application/o/authorize/" && request.url.contains("response_type")) {
                state = queryOf(request.url).getValue("state")
                return redirectTo("/if/flow/default-authentication-flow/?next=%2F")
            }
            if (path == "/application/o/authorize/") return redirectTo("${HTTPS}erp.example.test/signed-in?code=C&state=$state")
            if (path == "/application/o/token/") return json(200, mapOf("access_token" to "A", "token_type" to "Bearer"))
            if (request.method == "GET") {
                return if (path.contains("enrollment")) {
                    json(200, mapOf("component" to "ak-stage-authenticator-webauthn", "registration" to mapOf(
                        "rp" to mapOf("id" to TEST_RP), "user" to mapOf("id" to "dXNlci0x", "name" to "person"),
                        "challenge" to registrationChallenge, "pubKeyCredParams" to listOf(mapOf("alg" to -7)), "attestation" to "direct",
                    )))
                } else {
                    json(200, mapOf("component" to "ak-stage-identification"))
                }
            }
            val body = request.jsonBody()
            posts.add(body)
            return when (body["component"]) {
                "ak-stage-authenticator-webauthn" -> json(200, mapOf("component" to "ak-stage-prompt"))
                "ak-stage-prompt" -> json(200, mapOf("component" to "xak-flow-redirect", "to" to "/"))
                "ak-stage-identification" -> {
                    assertionChallenge = B64Url.encode(randomBytes(32))
                    json(200, mapOf("component" to "ak-stage-authenticator-validate", "device_challenges" to listOf(mapOf(
                        "device_class" to "webauthn", "challenge" to mapOf("challenge" to assertionChallenge, "rpId" to TEST_RP),
                    ))))
                }
                "ak-stage-authenticator-validate" -> json(200, mapOf("component" to "xak-flow-redirect", "to" to "/application/o/authorize/?x=1"))
                else -> error("unexpected")
            }
        }
    }

    private class Case(val name: String, val expect: String, val kd: KdOptions, val flow: EnrolmentFlow = EnrolmentFlow.PHONE)

    private val cases = listOf(
        Case("genuine phone key (TEE)", "ok", KdOptions()),
        Case("StrongBox, the app ID in the hardware list", "ok", KdOptions(securityLevel = 2, appIdInHardware = true)),
        Case("tablet key", "ok", KdOptions(), EnrolmentFlow.TABLET),
        Case("PIN or password may unlock it", "biometric-not-required", KdOptions(authType = 1)),
        Case("unlocked for a while after the biometric", "biometric-not-required", KdOptions(authTimeout = 300)),
        Case("another app's key", "wrong-app", KdOptions(packages = listOf("com.example.copy"))),
        Case("another signing key", "wrong-signing-key", KdOptions(digests = listOf("ab".repeat(32)))),
        Case("unlocked bootloader", "bootloader-unlocked", KdOptions(locked = false)),
        Case("software key", "not-secure-hardware", KdOptions(securityLevel = 0)),
        Case("imported key", "key-imported", KdOptions(origin = 2)),
    )

    fun write(dir: File): File {
        val chain = TestChain()
        val service = SignInService(BASE)
        val client = OAuthClient("erp-mobile", "${HTTPS}erp.example.test/signed-in")
        val attestations = ArrayList<Map<String, Any?>>()
        val assertions = ArrayList<Map<String, Any?>>()
        val stores = HashMap<String, Pair<TestAuthenticator, MemoryRecords>>()

        for (case in cases) {
            val auth = TestAuthenticator(chain, case.kd)
            val records = MemoryRecords()
            val challenge = B64Url.encode(randomBytes(32))
            val http = RecordingService(challenge)
            val record = Enrolment(http, service, auth, records).run(Invitation("0b6a3c1e-8d2f-4f5a-9e7b-1c2d3e4f5a6b", case.flow))
            val step2 = http.posts[0].objOrNull("response")!!.objOrNull("response")!!
            val step3 = http.posts[1]
            assertEquals(step2["attestationObject"], step3["app_key_attestation_object"])
            assertEquals(step2["clientDataJSON"], step3["app_key_client_data"])
            attestations.add(linkedMapOf(
                "name" to case.name, "expect" to case.expect, "kind" to record.kind.name.lowercase(), "challenge" to challenge,
                "client_data" to step2["clientDataJSON"], "attestation_object" to step2["attestationObject"],
                "credential_id" to record.credentialId,
            ))
            stores[case.name] = auth to records
        }

        // Sign-ins with the genuine phone key: the app's own (odd) and for a computer (even), mixed.
        val (phoneAuth, phoneRecords) = stores.getValue(cases[0].name)
        val counter = SignCounter(phoneRecords)
        val other = OtherDeviceSigner(phoneAuth, phoneRecords, counter)
        for ((n, route) in listOf(Route.OWN_SIGN_IN, Route.OTHER_DEVICE, Route.OTHER_DEVICE, Route.OWN_SIGN_IN, Route.OWN_SIGN_IN, Route.OTHER_DEVICE).withIndex()) {
            assertions.add(signIn("phone #$n", cases[0].name, KeyKind.PHONE, route, phoneAuth, phoneRecords, counter, other, service, client))
        }
        val (tabletAuth, tabletRecords) = stores.getValue(cases[2].name)
        val tabletCounter = SignCounter(tabletRecords)
        repeat(2) { n ->
            assertions.add(signIn("tablet #$n", cases[2].name, KeyKind.TABLET, Route.OWN_SIGN_IN, tabletAuth, tabletRecords, tabletCounter, null, service, client))
        }

        val out = linkedMapOf<String, Any?>(
            "about" to "made by CrossCheckVectors.kt at run time; the root is a fake made for this run only",
            "rp_id" to TEST_RP, "origin" to BASE, "package" to PACKAGE, "debug_digest" to DEBUG_DIGEST,
            "root_pem" to chain.rootPem, "attestations" to attestations, "assertions" to assertions,
        )
        dir.mkdirs()
        return File(dir, "vectors.json").also { it.writeText(Json.write(out)) }
    }

    private fun signIn(
        name: String, enrolledAs: String, kind: KeyKind, route: Route, auth: TestAuthenticator, records: MemoryRecords,
        counter: SignCounter, other: OtherDeviceSigner?, service: SignInService, client: OAuthClient,
    ): Map<String, Any?> {
        val record = records.read(kind)!!
        return if (route == Route.OWN_SIGN_IN) {
            val http = RecordingService("")
            OwnSignIn(http, service, client, auth, records, counter).run("person", kind)
            val w = http.posts.last().objOrNull("webauthn")!!
            val r = w.objOrNull("response")!!
            linkedMapOf(
                "name" to name, "enrolled_as" to enrolledAs, "kind" to kind.name.lowercase(), "route" to "own", "challenge" to http.assertionChallenge,
                "credential_id" to w["id"], "client_data" to r["clientDataJSON"], "auth_data" to r["authenticatorData"],
                "signature" to r["signature"], "user_handle" to r["userHandle"],
            )
        } else {
            // The computer's browser builds the client data with its own origin, the sign-in host; the app gets its hash.
            val challenge = B64Url.encode(randomBytes(32))
            val clientData = ClientData.get(challenge, service.origin)
            val a = other!!.sign(service.rpId, ClientData.hash(clientData), listOf(record.credentialId))
            linkedMapOf(
                "name" to name, "enrolled_as" to enrolledAs, "kind" to kind.name.lowercase(), "route" to "other", "challenge" to challenge,
                "credential_id" to a.credentialId, "client_data" to B64Url.encode(clientData), "auth_data" to B64Url.encode(a.authData),
                "signature" to B64Url.encode(a.signature), "user_handle" to a.userHandle,
            )
        }
    }

    /** `CrossCheckVectorsKt` entry: `java ... com.example.erp.appkey.CrossCheckVectors <folder>`. */
    @JvmStatic
    fun main(args: Array<String>) {
        require(args.size == 1) { "usage: CrossCheckVectors <folder outside the repository>" }
        println("wrote " + write(File(args[0])))
    }
}

class CrossCheckVectorsTest {
    @Test
    fun `the vectors are made with the reference's own code and hold no fixed root`() {
        val dir = Files.createTempDirectory("appkey-vectors").toFile()
        try {
            val file = CrossCheckVectors.write(dir)
            val v = Json.obj(file.readText())
            assertEquals(10, v.list("attestations").size)
            assertEquals(8, v.list("assertions").size)
            val counts = v.list("assertions").map { a ->
                val ad = B64Url.decode((a as Map<*, *>)["auth_data"] as String)
                java.nio.ByteBuffer.wrap(ad, 33, 4).int.toLong()
            }
            assertEquals(listOf(1L, 2L, 4L, 5L, 7L, 8L, 1L, 3L), counts)
            // A second run makes another root: nothing fixed could ever end up in a profile.
            val again = Json.obj(CrossCheckVectors.write(File(dir, "again")).readText())
            assertTrue(again["root_pem"] != v["root_pem"])
        } finally {
            dir.deleteRecursively()
        }
    }
}
